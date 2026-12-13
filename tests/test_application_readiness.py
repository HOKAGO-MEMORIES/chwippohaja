import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import application_state as state


class ApplicationReadinessTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        folder = self.root / "01_공고_JD"
        folder.mkdir()
        (folder / ".application.json").write_text("{}", encoding="utf-8")
        drafts = self.root / "02_작성중"
        drafts.mkdir()
        self.schema = folder / "양식(개발).md"
        self.draft = drafts / "02_입력 계획.md"
        self.essay = drafts / "01_자소서.md"
        self.schema_header = (
            "구조 확인: 완료\n자소서 문항: 없음\n\n## 공식 필드\n\n"
            "| 섹션·행 | 필드 | 필수 여부 | 종류 |\n| --- | --- | --- | --- |\n"
        )
        self.plan_header = (
            "공식 구조: [항목](<../01_공고_JD/양식(개발).md>)\n\n## 입력 계획\n\n"
            "| 섹션·행 | 필드 | 입력값 | 상태 | 담당 | 근거 |\n| --- | --- | --- | --- | --- | --- |\n"
        )
        self.required = "| 활동 | 설명 | 필수 | 입력 |\n"
        self.answer = "| 활동 | 설명 | 장비 A\\|B 점검 | 확정 | 코덱스 | 활동 기록 |\n"

    def documents(self, schema="", plan="", essay=False):
        self.schema.write_text(self.schema_header.replace("문항: 없음", "문항: 있음" if essay else "문항: 없음")
                               + self.required + schema, encoding="utf-8")
        essay_line = "채택 자소서: [작성본](<01_자소서.md>)\n" if essay else ""
        self.draft.write_text(essay_line + self.plan_header + self.answer + plan, encoding="utf-8")
        state.select(self.root, "application", str(self.draft), "모의 채택")

    def final(self):
        return state.stage(self.root, "writing", "final_candidate", "점검", "application")

    def test_required_change_invalidates_final_and_keeps_submission_history(self):
        self.documents()
        self.assertEqual(self.final()["scope"], "application")
        state.stage(self.root, "submission", "confirmed", "사용자 확인")
        with self.schema.open("a", encoding="utf-8") as out:
            out.write("| 자격 | 발급기관 | 필수 | 입력 |\n")
        view = state.status_view(self.root)
        self.assertEqual(view["stages"]["writing"]["effective_status"], "needs_review")
        self.assertEqual(view["stages"]["submission"]["status"], "confirmed")
        self.assertIn("자격 / 발급기관", " ".join(view["form_readiness"]["issues"]))
        with self.assertRaises(ValueError):
            self.final()

    def test_required_tbd_empty_false_exemption_and_partial_inventory(self):
        for value, status in [("", "TBD"), ("", "확정"), ("TBD", "확정"), ("", "해당 없음")]:
            with self.subTest(status=status, value=value):
                self.documents("| 자격 | 번호 | 필수 | 입력 |\n",
                               f"| 자격 | 번호 | {value} | {status} | 코덱스 | 근거 |\n")
                with self.assertRaises(ValueError):
                    self.final()
        self.documents()
        self.schema.write_text(self.schema.read_text(encoding="utf-8").replace("구조 확인: 완료", "구조 확인: 부분"), encoding="utf-8")
        self.assertEqual(state.check_form(self.root)["status"], "needs_review")

    def test_direct_optional_and_conditional_fields_and_private_values(self):
        schema = "| 기본 | 주소 | 필수 | 입력 |\n| 선택 | 언어 | 선택 | 입력 |\n| 병역 | 사유 | 조건부 | 입력 |\n"
        skip = "| 병역 | 사유 | | 해당 없음 | 사용자 | 비활성 선택 확인 |\n"
        manual = "| 기본 | 주소 | | 사용자 직접 입력 | 사용자 | |\n"
        self.documents(schema, manual + skip)
        self.assertEqual(state.check_form(self.root)["manual"], ["기본 / 주소"])
        self.assertEqual(state.check_form(self.root)["status"], "awaiting_user")
        with self.assertRaises(ValueError):
            self.final()
        self.documents(schema, manual.replace("주소 | |", "주소 | 유출금지용테스트 |") + skip)
        result = state.check_form(self.root)
        self.assertEqual(result["status"], "needs_review")
        self.assertNotIn("유출금지용테스트", json.dumps(result, ensure_ascii=False))
        self.documents(schema, "| 기본 | 주소 | | 직접 입력 확인 | 사용자 | 해당 화면 입력 확인 |\n" + skip)
        self.final()

    def test_agent_fills_evidence_numbers_and_omits_unrelated_optional_certificate(self):
        schema = ("| 자격 1 | 등록번호 | 조건부 | 입력 |\n"
                  "| 어학 1 | 등록번호 | 조건부 | 입력 |\n"
                  "| 자격 2 | 자격명 | 선택 | 입력 |\n"
                  "| 증빙 | 통합 증빙 | 필수 | 첨부 |\n")
        plan = ("| 자격 1 | 등록번호 | 00-TEST-CERT | 확정 | 코덱스 | 채택 자격증 대조 |\n"
                "| 어학 1 | 등록번호 | 01-TEST-LANG | 확정 | 코덱스 | 성적표와 시험별 안내 대조 |\n"
                "| 자격 2 | 자격명 | | 해당 없음 | 코덱스 | 허용 직무 밖의 선택 자격 |\n"
                "| 증빙 | 통합 증빙 | 증빙.pdf | 확정 | 코덱스 | 필수 서류와 기재한 자격 사본 |\n")
        (self.draft.parent / "증빙.pdf").write_bytes(b"fixture")
        self.documents(schema, plan)
        result = state.check_form(self.root)
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["manual"], [])
        self.assertNotIn("00-TEST-CERT", json.dumps(result))
        self.assertNotIn("01-TEST-LANG", json.dumps(result))
        self.assertEqual(len(result["inputs"]["attachments"]), 1)
        self.final()
        self.documents(schema, plan.replace("01-TEST-LANG | 확정", " | TBD"))
        self.assertEqual(state.check_form(self.root)["status"], "needs_review")

    def test_only_unresolved_mandatory_consent_needs_handoff(self):
        schema = ("| 선택 | 활동 | 선택 | 입력 |\n"
                  "| 기본 | 본인 동의 | 필수 | 입력 |\n")
        plan = ("| 선택 | 활동 | | TBD | 코덱스 | 증빙 부족으로 생략 |\n"
                "| 기본 | 본인 동의 | | 사용자 직접 입력 | 사용자 | 본인 판단 |\n")
        self.documents(schema, plan)
        result = state.check_form(self.root)
        self.assertEqual(result["status"], "awaiting_user")
        self.assertEqual(result["manual"], ["기본 / 본인 동의"])
        self.documents(schema, plan.replace("사용자 직접 입력", "직접 입력 확인"))
        self.assertEqual(state.check_form(self.root)["status"], "ready")

    def test_attachment_content_and_presence_are_dependencies(self):
        proof = self.draft.parent / "모의 사본.pdf"
        self.documents("| 증빙 | 수료증 | 필수 | 첨부 |\n",
                       "| 증빙 | 수료증 | 모의 사본.pdf | 확정 | 코덱스 | 대상 파일 대조 |\n")
        for data in (None, b""):
            if data is not None:
                proof.write_bytes(data)
            with self.assertRaises(ValueError):
                self.final()
        proof.write_bytes(b"sample one")
        self.final()
        proof.write_bytes(b"sample two")
        self.assertEqual(state.status_view(self.root)["stages"]["writing"]["effective_status"], "needs_review")

    def test_pair_mismatch_reported_even_after_old_stage_is_cleared(self):
        self.essay.write_text("첫 작성본", encoding="utf-8")
        state.select(self.root, "essay", str(self.essay), "첫 버전")
        self.documents(essay=True)
        self.final()
        new = self.essay.with_name("03_자소서.md")
        new.write_text("새 작성본", encoding="utf-8")
        state.select(self.root, "essay", str(new), "새 채택")
        record = state.status_view(self.root)["form_readiness"]
        self.assertEqual(record["essay_pair"], {"linked": self.essay.name, "selected": new.name})
        self.assertEqual(record["status"], "needs_review")
        with self.assertRaises(ValueError):
            self.final()
        self.assertEqual(state.stage(self.root, "writing", "final_candidate", "자소서만 검토", "essay")["scope"], "essay")
        previous = self.draft.read_bytes()
        revised = self.draft.with_name("04_지원서.md")
        revised.write_text(previous.decode().replace(self.essay.name, new.name), encoding="utf-8")
        self.assertEqual(state.check_form(self.root, str(revised))["status"], "ready")
        self.assertEqual(state.current(self.root, "application"), self.draft)
        self.assertEqual(self.draft.read_bytes(), previous)

    def test_old_application_cannot_reuse_historical_unscoped_final(self):
        self.documents()
        self.final()
        old = state.load(self.root)
        del old["stages"]["writing"]["scope"], old["stages"]["writing"]["form_inputs"]
        state.save(self.root, old)
        before = (self.root / state.STATE).read_bytes()
        self.assertEqual(state.status_view(self.root)["stages"]["writing"]["effective_status"], "needs_review")
        self.assertEqual((self.root / state.STATE).read_bytes(), before)
        self.draft.write_text("이전 자유양식", encoding="utf-8")
        state.select(self.root, "application", str(self.draft), "기존 작업본")
        with self.assertRaises(ValueError):
            self.final()

    def test_windows_line_endings_duplicate_keys_and_schema_outside_application(self):
        self.documents()
        original = self.schema.read_text(encoding="utf-8")
        self.schema.write_bytes(original.replace("\n", "\r\n").encode("utf-8-sig"))
        self.assertEqual(state.check_form(self.root)["status"], "ready")
        self.schema.write_text(original + self.required, encoding="utf-8")
        self.assertEqual(state.check_form(self.root)["status"], "needs_review")
        wrong = self.draft.parent / "양식(개발).md"
        wrong.write_text(original, encoding="utf-8")
        self.draft.write_text(self.plan_header.replace("../01_공고_JD/", "") + self.answer, encoding="utf-8")
        self.assertEqual(state.check_form(self.root, str(self.draft))["status"], "needs_review")

    def test_no_essay_form_remains_ready_on_unrelated_essay_changes(self):
        self.documents()
        self.final()
        self.essay.write_text("별도 자소서", encoding="utf-8")
        state.select(self.root, "essay", str(self.essay), "별도 작업")
        (self.schema.parent / "자소서_규칙.json").write_text("{}", encoding="utf-8")
        self.assertEqual(state.status_view(self.root)["stages"]["writing"]["effective_status"], "final_candidate")

    def test_same_file_cannot_serve_as_both_application_and_essay(self):
        self.documents(essay=True)
        self.draft.write_text(self.draft.read_text(encoding="utf-8").replace(self.essay.name, self.draft.name), encoding="utf-8")
        state.select(self.root, "essay", str(self.draft), "잘못 지정한 파일")
        self.assertEqual(state.check_form(self.root, str(self.draft))["status"], "needs_review")

    def test_wrong_scope_and_cli_preview_do_not_adopt_a_draft(self):
        self.essay.write_text("자소서", encoding="utf-8")
        state.select(self.root, "essay", str(self.essay), "채택")
        self.assertEqual(state.check_form(self.root)["status"], "not_selected")
        with self.assertRaises(ValueError):
            self.final()
        self.assertEqual(state.stage(self.root, "writing", "final_candidate", "자소서 점검")["scope"], "essay")
        self.draft.write_text("자유양식", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            code = state.main(["check-form", "--application", str(self.root), "--file", str(self.draft)])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(output.getvalue())["status"], "needs_review")
        self.assertIsNone(state.current(self.root, "application"))
