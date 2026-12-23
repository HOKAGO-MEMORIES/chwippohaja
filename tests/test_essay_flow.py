"""Exercise actual files, the delivery CLI, and both kinds of writing status."""

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import application_state as state
import essay_check as checks
import essay_flow as flow
from essay_fixtures import checkpoint
from test_essay_quality import plan_v2, review_v2
from validate_essay_checkpoint import validate


class EssayFlowTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        system_temp = tempfile.TemporaryDirectory()
        self.addCleanup(system_temp.cleanup)
        override = patch.object(flow.scratch.tempfile, "gettempdir", return_value=system_temp.name)
        override.start()
        self.addCleanup(override.stop)
        self.app = Path(temp.name).resolve() / "시즌" / "회사"
        self.jd = self.app / "01_공고_JD"
        self.work = self.app / "02_작성중"
        self.jd.mkdir(parents=True)
        self.work.mkdir()
        (self.jd / ".application.json").write_text("{}", encoding="utf-8")
        self.source = self.jd / "근거.md"
        self.source.write_text("악기 바코드 조회로 번호 입력 생략. 회원 유지.", encoding="utf-8")
        self.prompts = self.jd / "문항.md"
        self.prompt = "무엇을 개선했습니까?"
        self.prompts.write_text(self.prompt, encoding="utf-8")
        self.rules = self.jd / "자소서_규칙.json"
        self.rules.write_text('{"1":{"max":300}}', encoding="utf-8")
        self.plan = self.work / "01_작성설계.md"
        self.draft = self.work / "02_자소서.md"
        self.p = plan_v2()
        self.p.update(schema_version=3, reader_rubric_required=True, sources={
            "facts.md#F1": {"file": "01_공고_JD/근거.md", "quote": "악기 바코드 조회"},
            "F2": {"file": "01_공고_JD/근거.md", "quote": "회원 유지"}})
        self.q = self.p["questions"][0]
        self.q["prompt_evidence"] = {self.q["subquestions"][0]: {"scope": "other", "quote": self.prompt}}
        self.q.update(prompt=self.prompt, writing_requirements={"nominal_heading_required": False,
                      "company_application_required": False, "basis": "개선 경험을 묻는다."},
                      selection={"mode": "compare", "recent": "이전에는 회원 유지 경험을 썼다.",
                                 "reason": "반납 때 번호를 입력하는 절차가 사라져 전후 차이가 뚜렷하다.",
                                 "candidates": [{"event": "악기 바코드 조회", "source": "facts.md#F1"},
                                                {"event": "회원 유지", "source": "F2"}]})
        self.d = review_v2()
        self.d.update(schema_version=3, document_status="final_candidate", reader_rubric_required=True)
        self.review = self.d["questions"][0]["reader_review"]
        self.line = "악기 바코드로 대여 기록을 찾도록 바꿨습니다."
        self.review["memorable_line"] = self.line
        self.review["outcome_quote"] = self.line
        self.d["questions"][0]["answer_evidence"][0]["scope"] = "바코드가 있는 악기를 반납할 때만 번호 입력이 필요 없었다."
        self.runfile = flow.location(self.draft)[1]
        self.save()

    def save(self, tail=""):
        self.plan.write_text(checkpoint(self.p), encoding="utf-8")
        self.draft.write_text(self.prompt + "\n```text question=1\n[번호 재입력 제거]\n"
                              + self.line + tail + "\n```\n" + checkpoint(self.d), encoding="utf-8")

    def start(self, previous=None):
        flow.inventory(self.draft)
        flow.prepare(self.draft, self.plan, self.prompts, previous)

    def response(self, batch, findings=None, verdict="pass"):
        prose = batch["questions"][0]["answer"].splitlines()[-1]
        return {"packet": batch["packet"], "reader": "독자", "context": "packet_only",
                "results": {"1": {"answer": self.review["summary"]["direct_answer"],
                                  "ending": {"quote": prose, "effect": "덜면 작업 변경이 빠진다.", "finding": None,
                                             "closure": {"kind": "impact", "quote": self.line,
                                                         "reason": "직원이 반납된 악기의 번호를 직접 입력할 필요가 없어졌다."}},
                                  "quote": self.line, "verdict": verdict, "findings": findings or []}}}

    def read_again(self):
        batch = flow.packet(self.draft, "작성자")
        number = len(flow.read(self.runfile)["rounds"])
        flow.record(self.draft, dict(self.response(batch), reader=f"새 독자 {number}"))

    def fact_response(self, batch):
        return {"packet": batch["packet"], "reviewer": "사실 검증자", "context": "independent",
                "results": {"1": {"checks": {"1": {"source_quote": "악기 바코드 조회",
                    "reason": "악기 바코드로 대여 기록을 조회한 내용이 일치한다.", "status": "supported",
                    "counterexample": "새 악기를 등록할 때도 번호 입력이 사라졌다는 표현은 없다."}}, "missing": []}}}

    def send_facts(self, response):
        path = Path(flow.workdir(self.draft)["workdir"]) / "fact-review1.json"
        flow.write(path, response)
        return flow.facts(self.draft, path)

    def audit(self):
        return self.send_facts(self.fact_response(flow.facts(self.draft)))

    def check(self, final=True, ok=True, extra=()):
        cmd = ["--plan", str(self.plan), "--draft", str(self.draft),
               "--require-final-candidate" if final else "--body-only", *extra]
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc = checks.main(cmd)
        result = json.loads(out.getvalue())
        self.assertEqual(rc, 0 if ok else 2, result)
        return result

    def finish(self):
        self.read_again()
        self.check(False)
        self.audit()
        return self.check()["receipt"]

    def test_ending_is_the_last_sentence_with_a_decision_on_this_question(self):
        self.save(" 이제 직원이 번호 입력을 생략합니다.")
        self.start()
        batch = flow.packet(self.draft, "작성자")
        response = self.response(batch)
        result = response["results"]["1"]
        ending = result.pop("ending")
        last = dict(ending, quote="이제 직원이 번호 입력을 생략합니다.")
        before = self.runfile.read_bytes()
        for bad in (None, {}, dict(last, quote=self.line), dict(last, effect=" "),
                    dict(last, finding="D-없음"), dict(last, quote="입력을 생략합니다.")):
            result["ending"] = bad
            with self.assertRaises(ValueError):
                flow.record(self.draft, response)
            self.assertEqual(before, self.runfile.read_bytes())
        result["ending"] = last
        flow.record(self.draft, response)
        self.check(False)
        self.audit()
        self.check()

    def test_necessary_last_line_does_not_replace_closure(self):
        self.save(" 재시험에서 오류가 없었습니다.")
        self.start()
        batch = flow.packet(self.draft, "작성자")
        response = self.response(batch)
        ending = response["results"]["1"]["ending"]
        ending.update(quote="재시험에서 오류가 없었습니다.", effect="덜면 재시험 결과가 사라진다.")
        valid = ending.pop("closure")
        before = self.runfile.read_bytes()
        for bad in (None, {}, dict(valid, kind="other"), dict(valid, reason=ending["effect"]),
                    dict(valid, reason=self.line), dict(valid, quote="[번호 재입력 제거]"),
                    dict(valid, quote="바꿨습니다."), dict(valid, quote="운영자가 혼자 처리했다."),
                    dict(valid, kind="requested", quote=self.prompt)):
            ending["closure"] = bad
            with self.subTest(closure=bad), self.assertRaises(ValueError):
                flow.record(self.draft, response)
            self.assertEqual(before, self.runfile.read_bytes())
        # A previous sentence can carry meaning. A separate final moral is unnecessary.
        ending["closure"] = dict(valid, kind="insight", reason="재고 관리용 바코드를 반납에도 쓸 수 있다는 판단이 드러난다.")
        self.assertEqual(flow.record(self.draft, response)["revise"], [])

    def test_missing_closure_needs_blocking_finding_and_reread(self):
        self.start()
        batch = flow.packet(self.draft, "작성자")
        issue = {"id": "D-1", "quote": self.line, "level": "recommended", "route": "writing",
                 "problem": "조회 방식만 알 수 있고 현장 담당자에게 어떤 차이가 생겼는지 읽히지 않는다."}
        response = self.response(batch, [issue], "revise")
        result = response["results"]["1"]
        ending = result["ending"]
        ending["closure"] = {"kind": "missing", "quote": None, "reason": "담당자가 무엇을 할 수 있는지 빠졌다."}
        with self.assertRaises(ValueError):
            flow.record(self.draft, response)
        ending["finding"] = issue["id"]
        result["verdict"] = "pass"
        for level in ("optional", "recommended"):
            issue["level"] = level
            with self.assertRaises(ValueError):
                flow.record(self.draft, response)
        result["verdict"] = "revise"
        self.assertEqual(flow.record(self.draft, response)["revise"], ["1"])
        self.check(False)
        with self.assertRaisesRegex(ValueError, "재독"):
            flow.facts(self.draft)
        self.assertIn("재독", str(self.check(ok=False)))

    def test_result_alone_requires_matching_request_and_no_reflection(self):
        self.prompt = "같은 부하로 재시험한 결과만 적어 주세요."
        self.q.update(prompt=self.prompt)
        self.prompts.write_text(self.prompt, encoding="utf-8")
        row = next(iter(self.q["prompt_evidence"].values()))
        row["quote"] = self.prompt
        req = self.q["writing_requirements"]
        for value in ("", None, "누구에게 어떤 변화가 생겼나요?"):
            req["result_only_quote"] = value
            self.assertIn("result_only_quote", str(validate(self.p, for_writing=True)))
        req["result_only_quote"] = "재시험한 결과만 적어 주세요"
        self.q["reflection_required"] = True
        self.assertIn("result_only_quote", str(validate(self.p, for_writing=True)))
        self.q["reflection_required"] = False
        self.line = "같은 부하로 다시 시험했을 때 오류가 없었습니다."
        self.review.update(outcome_quote=self.line, memorable_line=self.line)
        self.save()
        self.start()
        packet = flow.packet(self.draft, "작성자")
        self.assertNotIn("result_only_quote", str(packet))
        response = self.response(packet)
        closure = response["results"]["1"]["ending"]["closure"]
        closure.update(kind="requested", reason="질문이 동일 조건에서 측정한 결과로 범위를 한정한다.")
        for bad in ("같은 부하로", "원문에 없는 결과만 묻는 질문"):
            closure.update(quote=bad)
            with self.assertRaisesRegex(ValueError, "result_only_quote"):
                flow.record(self.draft, response)
        closure.update(quote=self.prompt)
        flow.record(self.draft, response)

    def test_pre_upgrade_review_is_readable_but_an_unsealed_draft_needs_a_new_read(self):
        self.start()
        self.read_again()
        self.check(False)
        run = flow.read(self.runfile)
        old = run["rounds"][-1]
        old["review_version"] = 2
        old.pop("experiences")
        old["review"]["results"]["1"]["ending"].pop("closure")
        flow.write(self.runfile, run)
        self.assertEqual(flow.history(run), {})
        with self.assertRaisesRegex(ValueError, "packet"):
            flow.facts(self.draft)
        self.assertIn("packet", str(self.check(ok=False)))
        self.read_again()
        self.audit()
        self.check()

    def test_outcome_and_source_scope_are_review_notes_not_required_prose(self):
        self.start()
        self.read_again()
        self.check(False)
        for bad in (None, "[번호 재입력 제거]", "찾도록 바꿨습니다.", "미확인 결과입니다."):
            self.review["outcome_quote"] = bad
            self.save()
            self.assertIn("outcome_quote", str(self.check(ok=False)))
        self.review["outcome_quote"] = self.line
        link = self.d["questions"][0]["answer_evidence"][0]
        scope = link.pop("scope")
        self.save()
        self.assertIn("scope", str(self.check(ok=False)))
        link["scope"] = scope
        self.save()
        self.audit()
        self.check()

    def test_no_experience_has_no_extra_result_or_scope_requirement(self):
        self.q["experience_question"] = self.d["questions"][0]["experience_question"] = False
        self.q.pop("selection")
        self.review.pop("outcome_quote")
        self.d["questions"][0]["answer_evidence"][0].pop("scope")
        self.save()
        flow.prepare(self.draft, self.plan, self.prompts)
        response = self.response(flow.packet(self.draft, "작성자"))
        response["results"]["1"]["ending"].pop("closure")
        flow.record(self.draft, response)
        self.check(False)
        self.audit()
        self.check()

    def test_original_packet_can_be_reviewed_before_registering_a_plan_change(self):
        self.start()
        batch = flow.packet(self.draft, "작성자")
        self.q["writing_brief"]["outcome"] = "담당자가 악기 번호를 다시 입력하지 않아도 된다."
        self.save()
        flow.record(self.draft, self.response(batch))
        flow.prepare(self.draft, self.plan, self.prompts, reason="반납 절차에 생긴 변화를 명시")
        with self.assertRaisesRegex(ValueError, "다시 읽히세요"):
            flow.facts(self.draft)

    def test_old_pending_packet_requires_current_response(self):
        self.start()
        batch = flow.packet(self.draft, "작성자")
        run = flow.read(self.runfile)
        run["rounds"][-1].pop("experiences")
        flow.write(self.runfile, run)
        response = self.response(batch)
        response["results"]["1"]["ending"].pop("closure")
        with self.assertRaisesRegex(ValueError, "closure"):
            flow.record(self.draft, response)
        self.assertEqual(flow.packet(self.draft, "작성자"), batch)
        flow.record(self.draft, self.response(batch))

    def test_impact_can_be_the_result_sentence_itself(self):
        self.line = "직원은 바코드를 스캔해 악기 번호를 다시 입력하지 않고도 반납을 처리할 수 있었습니다."
        self.save()
        self.start()
        response = self.response(flow.packet(self.draft, "작성자"))
        ending = response["results"]["1"]["ending"]
        self.assertEqual(ending["closure"]["quote"], ending["quote"])
        self.assertEqual(flow.record(self.draft, response)["revise"], [])

    def test_only_this_drafts_scratch_is_cleaned_after_success(self):
        saved = self.runfile.parent / "기존" / "reader1.log"
        saved.parent.mkdir(parents=True)
        saved.write_bytes(b"prior")
        root = Path(flow.inventory(self.draft)["workdir"])
        other = self.work / "다른원고.md"
        otherdir = Path(flow.workdir(other)["workdir"])
        self.assertNotEqual(root, otherdir)
        self.assertTrue((root / "inventory.json").is_file())
        self.start()
        self.read_again()
        self.assertEqual(flow.read(root / "packet1.json"), flow.read(self.runfile)["rounds"][0]["input"])
        self.check(False)
        self.assertTrue(root.is_dir())
        extra = saved.parent / "05_신규작성_독자입력1.json"
        extra.write_bytes(b"temporary")
        note = saved.parent / "기관근거.md"
        note.write_bytes(b"source")
        self.audit()
        self.assertIn("임시 출력", str(self.check(ok=False)))
        self.assertEqual(extra.read_bytes(), b"temporary")
        self.assertTrue(root.is_dir())
        extra.unlink()
        receipt = self.check()["receipt"]
        self.assertFalse(root.exists())
        self.assertTrue(otherdir.exists())
        self.assertEqual(saved.read_bytes(), b"prior")
        self.assertEqual(note.read_bytes(), b"source")
        record = flow.read(self.runfile)
        self.assertNotIn("scratch", record)
        self.assertNotIn("prior_traces", record)
        self.assertEqual(flow.verify(self.draft), receipt)
        with self.assertRaises(ValueError):
            flow.workdir(self.draft)

    def test_named_source_is_preserved_even_if_its_basename_matches_an_output(self):
        flow.workdir(self.draft)
        source = self.runfile.parent / "집필자료.md"
        source.write_bytes(self.source.read_bytes())
        self.p["sources"]["facts.md#F1"]["file"] = "03_검토기록/집필자료.md"
        self.save()
        self.start()
        self.finish()
        self.assertEqual(source.read_bytes(), self.source.read_bytes())

    def test_workdir_can_resume_and_rejects_cross_draft_or_forged_cleanup(self):
        self.start()
        root = Path(flow.workdir(self.draft)["workdir"])
        run = flow.read(self.runfile)
        with self.assertRaises(ValueError):
            flow.scratch.remove(self.work / "다른원고.md", run)
        with self.assertRaises(ValueError):
            flow.scratch.remove(self.draft, {"scratch": "../other"})
        self.assertTrue(root.exists())
        flow.scratch.remove(self.draft, run)  # simulate OS eviction, disk record still has its token
        new = Path(flow.workdir(self.draft)["workdir"])
        self.assertNotEqual(root, new)
        for _ in range(2):
            self.assertTrue(flow.workdir(self.draft, clean=True)["cleaned"])
        self.assertFalse(new.exists())
        self.finish()

    def test_write_or_cleanup_failure_keeps_recovery_information(self):
        self.start()
        root = Path(flow.workdir(self.draft)["workdir"])
        self.read_again()
        self.check(False)
        self.audit()
        before = self.runfile.read_bytes()
        for owner, name in ((flow, "write"), (flow.scratch, "remove")):
            with patch.object(owner, name, side_effect=OSError("test failure")):
                with self.assertRaises(OSError):
                    flow.verify(self.draft, seal=True)
            self.assertEqual(self.runfile.read_bytes(), before)
            self.assertTrue(root.exists())
        self.check()
        self.assertFalse(root.exists())

    def test_cli_refuses_external_and_linked_reader_output(self):
        self.start()
        batch = flow.packet(self.draft, "작성자")
        root = Path(flow.workdir(self.draft)["workdir"])
        outside = self.runfile.parent / "외부응답.json"
        flow.write(outside, self.response(batch))
        before = self.runfile.read_bytes()

        def reject(path):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                code = flow.main(["review", "--draft", str(self.draft), "--input", str(path)])
            self.assertEqual(code, 2)
            self.assertIn("workdir", out.getvalue())
            self.assertEqual(before, self.runfile.read_bytes())

        reject(outside)
        try:
            (root / "reader.json").symlink_to(outside)
        except OSError:
            self.skipTest("symlinks unavailable")
        reject(root / "reader.json")
        flow.workdir(self.draft, clean=True)
        self.assertTrue(outside.exists())

    def test_prompt_evidence_blocks_relabelled_personal_strength(self):
        self.q.update(question_type="직무 강점", prompt="본인의 경쟁력과 그 이유를 사례로 소개하세요.")
        task = self.q["subquestions"][0] = "차별화된 경쟁력"
        self.q["evidence_map"][0]["subquestion"] = task
        self.q["writing_requirements"]["company_application_required"] = True
        row = {"quote": "본인의 경쟁력", "scope": "personal"}
        self.q["prompt_evidence"] = {task: row}
        errors = lambda: " ".join(validate(self.p, for_writing=True))
        self.assertIn("분류", errors())
        row["scope"] = "fit"
        self.assertIn("관련성", errors())
        row["quote"] = "직무 적합성"
        self.assertIn("원문과 다릅니다", errors())
        self.q["question_type"] = "개인 강점"
        row.update(scope="personal", quote="본인의 경쟁력")
        self.assertIn("개인 강점", errors())
        self.q["writing_requirements"]["company_application_required"] = False
        self.assertEqual(errors(), "")
        self.q["prompt_evidence"].clear()
        self.assertIn("prompt_evidence", errors())

    def test_scope_addition_requires_grounded_instruction(self):
        self.q["subquestions"].append("입사 후 기여")
        self.q["evidence_map"].append(dict(self.q["evidence_map"][0], subquestion="입사 후 기여"))
        self.q["writing_requirements"]["company_application_required"] = True
        row = {"quote": "입사 후 활용 방법을 포함해 주세요.", "scope": "application", "source": "지시"}
        self.q["prompt_evidence"]["입사 후 기여"] = row
        self.assertIn("추가 지시", str(validate(self.p, for_writing=True)))
        self.p["sources"]["지시"] = {"file": "03_검토기록/작성방향.md", "quote": row["quote"]}
        self.save()
        with self.assertRaises(ValueError):
            self.start()
        (self.runfile.parent / "작성방향.md").write_text(row["quote"], encoding="utf-8")
        self.start()

    def test_independent_review_and_counterexample_required(self):
        self.start()
        self.read_again()
        self.check(False)
        self.assertIn("독립 사실 검증", str(self.check(ok=False)))
        batch = flow.facts(self.draft)
        self.assertNotIn("reader_review", json.dumps(batch))
        response = self.fact_response(batch)
        before = self.runfile.read_bytes()
        for invalid in (dict(response, context="shared"), dict(response, reviewer="작성자"),
                        dict(response, reviewer=" 새 독자 1 "), dict(response, packet="이전"),
                        dict(response, results={})):
            with self.assertRaises(ValueError):
                self.send_facts(invalid)
        for field, value in (("counterexample", " "), ("source_quote", "회원 유지"),
                             ("status", "pass"), ("reason", "")):
            bad = self.fact_response(batch)
            bad["results"]["1"]["checks"]["1"][field] = value
            with self.assertRaises(ValueError):
                self.send_facts(bad)
        response["results"]["1"]["checks"].clear()
        with self.assertRaises(ValueError):
            self.send_facts(response)
        self.assertEqual(flow.read(self.runfile), json.loads(before))
        self.assertTrue(self.send_facts(self.fact_response(batch))["clear"])
        self.check()

    def test_mismatch_blocks_until_rechecked_and_preserves_objection(self):
        self.start()
        self.read_again()
        self.check(False)
        batch = flow.facts(self.draft)
        response = self.fact_response(batch)
        response["results"]["1"]["checks"]["1"].update(status="mismatch", reason="변경한 대상이 빠짐")
        self.assertFalse(self.send_facts(response)["clear"])
        self.assertIn("변경한 대상", str(self.check(ok=False)))
        with self.assertRaises(ValueError):
            flow.facts(self.draft)
        self.save(" 악기 반납에만 적용했습니다.")
        with self.assertRaises(ValueError):
            flow.facts(self.draft)
        self.read_again()
        self.check(False)
        self.assertIn("사실 검증 입력", str(self.check(ok=False)))
        batch2 = flow.facts(self.draft)
        with self.assertRaises(ValueError):
            self.send_facts(response)
        self.send_facts(dict(self.fact_response(batch2), reviewer="새 검증자"))
        self.check()
        self.assertEqual(flow.read(self.runfile)["fact_reviews"][0]["review"], response)

    def test_additional_unmapped_claim_or_uncertainty_blocks(self):
        self.start()
        self.read_again()
        self.check(False)
        response = self.fact_response(flow.facts(self.draft))
        result = response["results"]["1"]
        result["checks"]["1"]["status"] = "uncertain"
        result["missing"] = [{"quote": self.line, "reason": "확인할 범위가 남음"}]
        self.assertEqual(len(self.send_facts(response)["issues"]), 2)
        self.assertIn("미해결 사실", str(self.check(ok=False)))

    def test_source_context_and_unrelated_edits(self):
        self.source = self.jd / "프로젝트" / "예제" / "소재" / "조건.md"
        self.source.parent.mkdir(parents=True)
        self.source.write_text("악기 반납에만 해당. 악기 바코드 조회. 회원 유지.", encoding="utf-8")
        self.p["sources"]["facts.md#F1"]["file"] = self.source.relative_to(self.app).as_posix()
        self.save()
        self.start()
        self.read_again()
        self.check(False)
        batch = flow.facts(self.draft)
        self.assertIn("악기 반납에만", batch["questions"]["1"]["claims"]["1"]["excerpt"])
        response = self.fact_response(batch)
        response["results"]["1"]["checks"]["1"]["source_quote"] = "악기 반납에만 해당."
        self.send_facts(response)
        receipt = self.check()["receipt"]
        self.source.write_text("추가 기록. 악기 반납에만 해당. 악기 바코드 조회.", encoding="utf-8")
        self.assertEqual(flow.verify(self.draft), receipt)
        self.source.write_text("악기 바코드 조회.", encoding="utf-8")
        with self.assertRaises(ValueError):
            flow.verify(self.draft)

    def test_pre_audit_receipt_with_reader_context_stays_read_only(self):
        self.start()
        self.read_again()
        self.check(False)
        run = flow.read(self.runfile)
        self.q.pop("prompt_evidence")
        self.save()
        run["snapshot"]["plan"] = flow.file_digest(self.plan)
        run["body_check"] = flow.digest([run["snapshot"], flow.bodies(self.draft, self.p)])
        flow.scratch.remove(self.draft, run)
        run.pop("prior_traces")
        run["seal"] = flow.digest([flow.file_digest(self.draft), run])
        flow.write(self.runfile, run)
        before = self.runfile.read_bytes()
        self.assertFalse(checks.check_plan(self.plan)["valid"])
        self.assertEqual(flow.verify(self.draft), run["seal"])
        with self.assertRaises(ValueError):
            flow.facts(self.draft)
        self.assertEqual(before, self.runfile.read_bytes())

    def test_current_fit_exception_and_independent_review(self):
        self.prompt = self.q["prompt"] = "지원 업무에 필요한 경험을 쓰되 당시의 행동만 적으세요."
        self.prompts.write_text(self.prompt, encoding="utf-8")
        self.q["question_type"] = "직무 적합성"
        self.q["prompt_evidence"] = {self.q["subquestions"][0]: {"scope": "fit", "quote": "지원 업무에 필요한 경험"}}
        self.q["writing_requirements"]["application_exception"] = {"source": "문항", "quote": "사례에 한정"}
        self.assertIn("업무 연결 예외", str(validate(self.p, for_writing=True)))
        self.q["writing_requirements"]["application_exception"] = {"source": "문항", "quote": "당시의 행동만 적으세요."}
        self.save()
        self.start()
        self.finish()

    def test_candidate_comparison_and_exceptions(self):
        selection = self.q["selection"]
        with self.assertRaises(ValueError):
            flow.prepare(self.draft, self.plan, self.prompts)
        for field in ("recent", "reason", "candidates"):
            value = selection.pop(field)
            self.assertTrue(validate(self.p))
            selection[field] = value
        selection["candidates"][1]["event"] = "악기 바코드 조회"
        self.assertTrue(validate(self.p))
        selection["candidates"].pop()
        self.assertTrue(validate(self.p))
        for mode in ("fixed", "single", "retain"):
            selection["mode"] = mode
            self.assertFalse(validate(self.p))
        self.save()
        with self.assertRaises(ValueError):
            self.start()
        self.q.pop("selection")
        self.assertTrue(validate(self.p))
        self.q["experience_question"] = False
        self.assertFalse(validate(self.p))

    def test_sources_and_question_are_grounded(self):
        self.prompts.write_text("다른 문항", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.start()
        self.prompts.write_text(self.prompt, encoding="utf-8")
        self.source.write_text("없는 원문", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.start()
        self.source.unlink()
        with self.assertRaises((OSError, ValueError)):
            self.start()

    def test_question_before_body_and_no_rule_override(self):
        self.start()
        self.draft.write_text(self.draft.read_text(encoding="utf-8").replace(self.prompt, "다른 질문"),
                              encoding="utf-8")
        with self.assertRaises(ValueError):
            flow.packet(self.draft, "작성자")
        self.save()
        self.check(False, False, ["--limit", "1:0:500"])
        self.rules.write_text('{"1":{"max":10}}', encoding="utf-8")
        self.check(False, False)
        flow.prepare(self.draft, self.plan, self.prompts, reason="규칙 변경")
        self.check(False, False)

    def test_no_limit_is_explicit_and_no_number_required(self):
        self.rules.unlink()
        with self.assertRaises(ValueError):
            self.start()
        self.q["limit_basis"] = "기업 자유 양식으로 상한 미표시"
        self.save()
        self.start()
        self.finish()

    def test_same_context_label_and_reader_packet(self):
        self.start()
        batch = flow.packet(self.draft, "작성자")
        self.assertEqual(set(batch), {"packet", "questions"})
        self.assertNotIn("선택", json.dumps(batch, ensure_ascii=False))
        self.assertEqual(flow.packet(self.draft, "작성자"), batch)
        for key, value in (("reader", "작성자"), ("packet", "잘못된 회차"), ("results", {})):
            response = self.response(batch)
            response[key] = value
            with self.assertRaises(ValueError):
                flow.record(self.draft, response)
        flow.record(self.draft, self.response(batch))
        with self.assertRaises(ValueError):
            flow.record(self.draft, self.response(batch))
        with self.assertRaises(ValueError):
            flow.packet(self.draft, "작성자")
        self.save(" 이제 바로 반납합니다.")
        packet = flow.packet(self.draft, "독자", fallback="하위 작업 불가, 같은 맥락의 재독")
        result = flow.record(self.draft, dict(self.response(packet), context="shared"))
        self.assertEqual(result["context"], "shared")
        self.check(False)
        self.audit()
        self.check()

    def test_review_requires_context_and_records_unexpected_exposure(self):
        self.start()
        batch = flow.packet(self.draft, "작성자")
        response = self.response(batch)
        del response["context"]
        before = self.runfile.read_bytes()
        for bad in (response, dict(response, context=""), dict(response, context=False),
                    dict(response, context="shared"), dict(response, context="shared", context_reason=" "),
                    dict(response, context="packet_only", context_reason="설계를 받음")):
            with self.assertRaisesRegex(ValueError, "context"):
                flow.record(self.draft, bad)
            self.assertEqual(before, self.runfile.read_bytes())
        exposed = dict(response, context="shared", context_reason="이전 검토 의견을 전달받음")
        path = Path(flow.workdir(self.draft)["workdir"]) / "독자.json"
        path.write_text(json.dumps(exposed), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = flow.main(["review", "--draft", str(self.draft), "--input", str(path)])
        self.assertEqual(code, 0, out.getvalue())
        self.assertEqual(json.loads(out.getvalue())["context"], "shared")
        last = flow.read(self.runfile)["rounds"][-1]
        self.assertEqual(last["review"], exposed)
        self.assertEqual(last["fallback"], exposed["context_reason"])
        self.check(False)
        self.audit()
        self.check()

    def test_editor_disclosure_takes_precedence_and_reused_reader_is_not_fresh(self):
        self.start()
        first = flow.packet(self.draft, "작성자", fallback="이전 의견이 요청에 포함됨")
        self.assertEqual(flow.record(self.draft, self.response(first))["context"], "shared")
        self.save(" 직원이 바코드를 읽습니다.")
        second = flow.packet(self.draft, "다음 작성자")
        for reader in (" 독자 ", "작성자"):
            with self.assertRaisesRegex(ValueError, "shared"):
                flow.record(self.draft, dict(self.response(second), reader=reader))
        result = flow.record(self.draft, dict(self.response(second), reader="다른 독자"))
        self.assertEqual(result["context"], "packet_only")

    def test_legacy_review_remains_readable_but_new_round_requires_disclosure(self):
        self.start()
        self.read_again()
        run = flow.read(self.runfile)
        old = run["rounds"][0]
        old.pop("review_version")
        old["review"]["results"]["1"].pop("ending")
        old.pop("context")
        old["review"].pop("context")
        flow.write(self.runfile, run)
        self.assertEqual(flow.history(run), {})
        self.save(" 직원이 바코드를 읽습니다.")
        packet = flow.packet(self.draft, "작성자")
        response = self.response(packet)
        del response["context"]
        with self.assertRaisesRegex(ValueError, "context"):
            flow.record(self.draft, response)
        self.assertEqual(flow.record(self.draft, dict(response, context="packet_only"))["context"], "packet_only")
        self.check(False)
        self.audit()
        self.check()

    def test_old_scope_applies_only_to_approved_archives(self):
        self.q["question_type"] = "직무 적합성"
        self.save()
        self.assertFalse(checks.check_plan(self.plan)["valid"])
        old = {"rounds": [{"review": {"reader": "독자"}}]}
        self.assertFalse(flow.archived_scope(old))
        old["seal"] = "이전 검사"
        self.assertTrue(flow.archived_scope(old))
        self.assertFalse(checks.validate_checkpoint_file(self.plan, "pre_draft", for_writing=True,
                                                        legacy_scope=flow.archived_scope(old))[1])
        old["rounds"][0]["context"] = "shared"
        self.assertFalse(flow.archived_scope(old))

    def test_personal_strength_needs_no_application(self):
        self.prompt = self.q["prompt"] = "본인의 경쟁력을 한 가지 제시하고 그 이유를 사례로 설명하세요."
        self.q["prompt_evidence"] = {self.q["subquestions"][0]: {"scope": "personal", "quote": self.prompt}}
        self.prompts.write_text(self.prompt, encoding="utf-8")
        requirements = self.q["writing_requirements"]
        self.q["question_type"] = "개인 강점"
        requirements["company_application_required"] = True
        self.save()
        with self.assertRaisesRegex(ValueError, "개인 강점"):
            self.start()
        requirements["company_application_required"] = False
        self.save()
        self.start()
        self.finish()

    def test_job_fit_accepts_a_present_tense_link_without_future_plan(self):
        self.prompt = self.q["prompt"] = "운영 업무에 적합한 이유를 관련 경험으로 설명하세요."
        self.q["prompt_evidence"] = {self.q["subquestions"][0]: {"scope": "fit", "quote": self.prompt}}
        self.prompts.write_text(self.prompt, encoding="utf-8")
        self.q["question_type"] = "직무 적합성"
        self.q["writing_requirements"]["company_application_required"] = True
        link = "대여 업무에서는 대장에 적힌 번호와 실물을 정확히 대조하는 일이 중요합니다."
        self.save(" " + link)
        self.start()
        self.read_again()
        self.check(False)
        self.assertIn("경험과 직무", str(self.check(ok=False)))
        self.review["application_quote"] = link
        self.save(" " + link)
        self.audit()
        self.check()

    def test_explicit_application_overrides_strength_in_a_compound_question(self):
        self.prompt = self.q["prompt"] = "강점을 바탕으로 직무 적합성과 입사 후 기여 방법을 설명하세요."
        self.prompts.write_text(self.prompt, encoding="utf-8")
        self.q["question_type"] = "개인 강점"
        self.q["subquestions"] = ["직무 적합성", "입사 후 기여"]
        self.q["prompt_evidence"] = {"직무 적합성": {"scope": "fit", "quote": "직무 적합성"},
                                     "입사 후 기여": {"scope": "application", "quote": "입사 후 기여 방법"}}
        self.q["evidence_map"] = [dict(self.q["evidence_map"][0], subquestion=label)
                                  for label in self.q["subquestions"]]
        self.save()
        self.assertTrue(any("직무 활용" in error for error in validate(self.p, for_writing=True)))
        req = self.q["writing_requirements"]
        req["company_application_required"] = True
        action = "입사 후에는 바코드를 활용해 비품 대장에서 물품을 찾는 시간을 줄이겠습니다."
        self.save(" " + action)
        self.start()
        self.read_again()
        self.check(False)
        self.assertIn("입사 후 맡을 일", str(self.check(ok=False)))
        self.review["application_quote"] = action
        self.save(" " + action)
        self.audit()
        self.check()

    def test_reviewer_cannot_be_silently_overruled(self):
        self.start()
        batch = flow.packet(self.draft, "작성자")
        item = {"id": "D-1", "level": "recommended", "quote": self.line,
                "problem": "누구의 일이 줄었는지 흐림", "route": "writing"}
        with self.assertRaises(ValueError):
            flow.record(self.draft, self.response(batch, [item]))
        response = self.response(batch, [item], "revise")
        response["results"]["1"]["ending"]["finding"] = item["id"]
        flow.record(self.draft, response)
        self.check(False)
        self.check(ok=False)
        reread = flow.packet(self.draft, "작성자")
        with self.assertRaises(ValueError):
            flow.record(self.draft, self.response(reread))
        flow.record(self.draft, dict(self.response(reread), reader="다른독자"))
        self.check(ok=False)
        self.review["choices"] = [{"id": "D-1", "decision": "keep", "suggestion": item["problem"],
                                   "reason": "기존 유지", "recheck_quote": self.line}]
        self.save()
        self.assertIn("선택 사항", str(self.check(ok=False)))
        self.review["choices"] = []
        self.review["issues"] = [dict(item, decision="fix", status="resolved",
                                     resolution="직원이 하던 일을 밝혔다.", recheck_quote=self.line)]
        self.d["revision"].update(issue_ids=["D-1"], resolved_issues=["D-1"])
        self.save()
        self.check(ok=False)
        self.save(" 이제 직원이 악기 바코드를 읽습니다.")
        self.check(False)
        self.check(ok=False)
        self.read_again()
        self.audit()
        self.check()

    def test_no_feedback_or_no_precheck_or_different_plan(self):
        self.start()
        self.check(ok=False)
        self.read_again()
        self.check(ok=False)
        self.check(False)
        self.plan = self.work / "12_다른설계.md"
        self.save()
        self.check(ok=False)
        self.plan = self.work / "01_작성설계.md"
        self.review["summary"]["direct_answer"] = "다르게 바꾼 평가"
        self.save()
        self.check(ok=False)

    def test_old_revision_and_recurrence(self):
        before = self.work / "00_원고.md"
        before.write_text("```text question=1\n다른 내용\n```\n" +
                          checkpoint({"questions": [{"id": "1", "reader_review": {
                              "issues": [{"id": "R7", "status": "resolved"}]}}]}), encoding="utf-8")
        self.start(before)
        self.read_again()
        self.check(False)
        self.check(ok=False)
        self.d["revision"]["previous_version"] = before.name
        self.save()
        self.check(ok=False)
        self.d["questions"][0]["regression"] = {"checked": ["R7"], "reason": "수정 효과 유지", "quote": self.line}
        self.save()
        self.audit()
        self.check()
        before.write_text("기준 판본 변경", encoding="utf-8")
        self.check(ok=False)

    def test_verification_is_specific_to_application_and_revision(self):
        self.start()
        receipt = self.finish()
        self.assertEqual(self.check()["receipt"], receipt)
        state.select(self.app, "essay", str(self.draft), "사용자 채택")
        state.stage(self.app, "writing", "final_candidate", "검사")
        state.stage(self.app, "submission", "confirmed", "사용자 제출 확인")
        originals = {p: p.read_bytes() for p in [self.prompts, self.plan, self.draft, self.rules,
                                                self.runfile, self.source]}
        for path, content in originals.items():
            with self.subTest(path=path.name):
                path.write_bytes(b"{}" if path == self.runfile else b"changed")
                self.assertEqual(state.status_view(self.app)["stages"]["writing"]["effective_status"], "needs_review")
                with self.assertRaises(ValueError):
                    state.stage(self.app, "writing", "final_candidate", "점검")
                path.write_bytes(content)
        self.source.write_text("악기 바코드 조회로 번호 입력 생략. 회원 유지. 다른 새 경험.", encoding="utf-8")
        view = state.status_view(self.app)
        self.assertEqual(view["stages"]["writing"]["effective_status"], "final_candidate")
        self.assertEqual(view["stages"]["submission"]["status"], "confirmed")

    def test_application_rechecks_linked_essay_and_preserves_submission(self):
        self.start()
        self.finish()
        state.select(self.app, "essay", str(self.draft), "채택")
        form = self.work / "03_지원서.md"
        schema = self.jd / "필드.md"
        schema.write_text("구조 확인: 완료\n자소서 문항: 있음\n## 공식 필드\n"
                          "| 섹션·행 | 필드 | 필수 여부 | 종류 |\n|---|---|---|---|\n", encoding="utf-8")
        form.write_text("공식 구조: [필드](<../01_공고_JD/필드.md>)\n채택 자소서: [원고](<02_자소서.md>)\n"
                        "## 입력 계획\n| 섹션·행 | 필드 | 입력값 | 상태 | 담당 | 근거 |\n"
                        "|---|---|---|---|---|---|\n", encoding="utf-8")
        state.select(self.app, "application", str(form), "채택")
        state.stage(self.app, "writing", "final_candidate", "지원서 확인", "application")
        self.runfile.unlink()
        self.assertEqual(state.check_form(self.app)["status"], "needs_review")
        self.assertEqual(state.status_view(self.app)["stages"]["writing"]["effective_status"], "needs_review")
        with self.assertRaises(ValueError):
            state.stage(self.app, "writing", "final_candidate", "추가 확인", "application")

    def test_repeated_opinion_on_identical_text_stops(self):
        self.start()
        for n in range(2):
            batch = flow.packet(self.draft, "작성자")
            item = {"id": f"D-{n}", "level": "fatal", "quote": self.line,
                    "problem": "핵심 행동 누락", "route": "design"}
            response = self.response(batch, [item], "revise")
            flow.record(self.draft, dict(response, reader=f"독자-{n}"))
        with self.assertRaisesRegex(ValueError, "반복"):
            flow.packet(self.draft, "작성자")
        self.q["selection"]["reason"] = "새 자료에 나온 선택을 설명한다."
        self.save()
        flow.prepare(self.draft, self.plan, self.prompts, reason="본인 역할과 질문 요구를 다시 대조했다.")
        self.read_again()
        self.check(False)
        self.assertIn("D-0", str(self.check(ok=False)))

    def test_new_question_text_requires_fresh_packet(self):
        self.start()
        self.read_again()
        self.prompts.write_text(self.prompt + "\n다른 조건", encoding="utf-8")
        self.check(False, False)
        flow.prepare(self.draft, self.plan, self.prompts, reason="원문 변경")
        self.check(False)
        self.check(ok=False)

    def test_explicit_limit_and_fixed_selection(self):
        self.rules.unlink()
        self.q["selection"] = {"mode": "fixed", "reason": "지정 경험",
                               "candidates": self.q["selection"]["candidates"][:1]}
        self.save()
        flow.prepare(self.draft, self.plan, self.prompts, limits=[checks.parse_limit("1:0:100")])
        self.finish()

    def test_no_duplicate_delivery_for_identical_body(self):
        before = self.work / "00_원고.md"
        before.write_bytes(self.draft.read_bytes())
        self.d["revision"]["previous_version"] = before.name
        self.save()
        self.start(before)
        self.read_again()
        self.check(False)
        self.assertIn("기존 판본", str(self.check(ok=False)))
        flow.prepare(self.draft, self.plan, self.prompts, before, reason="새 검증 규격으로 이관")
        self.audit()
        self.check()

    def test_optional_advice_requires_an_actual_choice(self):
        self.start()
        batch = flow.packet(self.draft, "작성자")
        suggestion = {"id": "D-A", "level": "optional", "route": "edit",
                      "quote": self.line, "problem": "반납 표현 변경"}
        flow.record(self.draft, self.response(batch, [suggestion]))
        self.check(False)
        self.check(ok=False)
        self.review["choices"] = [{"id": "D-A", "suggestion": suggestion["problem"], "decision": "keep",
                                   "reason": "기술의 의미가 분명하다.", "recheck_quote": self.line}]
        self.save()
        self.audit()
        self.check()

    def test_inventory_shows_index_headings_and_other_company_usage(self):
        root = self.app.parent.parent
        marker = root / ".chwippohaja"
        marker.mkdir()
        config = flow.workspace.config_for("local", "시즌", "disabled", "disabled")
        config["knowledge_index"] = "index.json"
        wiki = root / "wiki"
        wiki.mkdir()
        config["knowledge_root"] = "wiki"
        (marker / "workspace.json").write_text(json.dumps(config), encoding="utf-8")
        (wiki / "index.json").write_text(json.dumps({"schema_version": 1, "materials": {
            "새소재.md": "원고.md"}}), encoding="utf-8")
        (wiki / "원고.md").write_text("## 신규 사건\n회원 유지", encoding="utf-8")
        other = self.app.parent / "다른회사"
        for directory in ("01_공고_JD", "03_검토기록"):
            (other / directory).mkdir(parents=True, exist_ok=True)
        (other / "01_공고_JD/.application.json").write_text("{}", encoding="utf-8")
        (other / "03_검토기록/01_작성설계.md").write_bytes(self.plan.read_bytes())
        self.p["sources"]["F2"]["file"] = "material:새소재.md"
        self.save()
        result = flow.inventory(self.draft)
        self.assertIn("신규 사건", result["materials"]["새소재.md"])
        self.assertTrue(any(flow.normalize(row[0]) == "다른회사" and row[-1] == "악기 바코드 조회"
                            for row in result["recent_plans"]))
        flow.prepare(self.draft, self.plan, self.prompts)
        self.finish()

    def configure_materials(self, policy):
        root = self.app.parent.parent
        marker = root / flow.workspace.MARKER
        marker.parent.mkdir(exist_ok=True)
        wiki = root / "wiki"
        wiki.mkdir(exist_ok=True)
        cfg = flow.workspace.config_for("local", "시즌", "disabled", "disabled")
        cfg.update(knowledge_index="index.json", knowledge_root="wiki")
        flow.write(marker, cfg)
        flow.write(wiki / "index.json", {"schema_version": 1,
                   "materials": {"이전.md": "원문.md", "별칭.md": "원문.md", "소재.md": "현재.md"},
                   "essay_policy": policy})
        (wiki / "원문.md").write_text("## 보관\n회원 유지", encoding="utf-8")
        (wiki / "현재.md").write_text("## 유지할 소재\n악기 바코드 조회", encoding="utf-8")
        return root

    def test_excluded_alias_and_knowledge_path_cannot_enter_a_new_plan(self):
        root = self.configure_materials({"excluded": ["이전.md"]})
        inventory = flow.inventory(self.draft)
        self.assertEqual(inventory["material_status"], "ready")
        self.assertEqual(inventory["materials"], {"소재.md": ["유지할 소재"]})
        self.assertEqual(inventory["excluded_count"], 1)
        self.assertTrue(Path(flow.workspace.resolve_material(root, "별칭.md")["path"]).is_file())
        for name in ["material:이전.md", "material:별칭.md", "knowledge:원문.md"]:
            self.p["sources"]["F2"]["file"] = name
            self.save()
            with self.assertRaisesRegex(ValueError, "과거 기록"):
                flow.prepare(self.draft, self.plan, self.prompts)

    def test_unconfigured_and_empty_inventory_allow_designated_originals(self):
        self.assertEqual(flow.inventory(self.draft)["material_status"], "no_workspace")
        self.configure_materials({"excluded": ["이전.md", "소재.md"]})
        self.assertEqual(flow.inventory(self.draft)["material_status"], "empty")
        self.start()
        self.finish()

    def test_policy_cannot_redirect_to_arbitrary_files(self):
        for policy in [{"excluded": ["없는자료.md"]}, {"avoid": ["목록"]}, {"exclude": []}]:
            self.configure_materials(policy)
            with self.assertRaises(flow.workspace.SetupError):
                flow.inventory(self.draft)

    def test_preference_applies_to_answers_and_honours_explicit_terms_only(self):
        self.configure_materials({"avoid": {"“": '"', "”": '"', "구명칭": "새 명칭"}})
        self.save(" ‘서비스’와 “구명칭”을 고쳤습니다.")
        self.start()
        with self.assertRaisesRegex(ValueError, "표기"):
            flow.packet(self.draft, "작성자")
        self.assertIn("구명칭", str(self.check(False, ok=False)["errors"]))
        self.assertIn("표기", str(self.check(ok=False)["errors"]))
        with self.assertRaisesRegex(ValueError, "출처"):
            checks.validate_rules({"1": {"preserve_terms": ["‘서비스’"]}}, ["1"])
        rule = {"1": {"source": "회사 지정 표기", "preserve_terms": ["‘서비스’", "“구명칭”"]}}
        flow.check_terms(self.app, {"1": "‘서비스’와 “구명칭”"}, rule)
        with self.assertRaisesRegex(ValueError, "표기"):
            flow.check_terms(self.app, {"1": "‘서비스’와 “구명칭” 및 구명칭"}, rule)
        with self.assertRaisesRegex(ValueError, "다른 구절"):
            flow.check_terms(self.app, {"1": "‘서비스’"}, rule)

    def test_wiki_drift_is_reported_separately_without_rewriting_receipt(self):
        root = self.configure_materials({})
        self.p["sources"]["facts.md#F1"]["file"] = "material:소재.md"
        self.p["sources"]["F2"]["file"] = "knowledge:원문.md"
        self.save()
        self.start()
        receipt = self.finish()
        original = self.runfile.read_bytes()
        state.select(self.app, "essay", str(self.draft), "채택")
        state.stage(self.app, "writing", "final_candidate", "검사")
        source = root / "wiki/현재.md"
        source.write_text("악기의 바코드를 읽었다.", encoding="utf-8")
        change = {"source": "facts.md#F1", "questions": ["1"], "status": "quote_changed"}
        result = self.check()
        self.assertEqual(result["receipt"], receipt)
        self.assertEqual(result["material_changes"], [change])
        record = state.status_view(self.app)["stages"]["writing"]
        self.assertEqual(record["effective_status"], "final_candidate")
        self.assertEqual(record["material_changes"], [change])
        with self.assertRaisesRegex(ValueError, "발췌"):
            flow.verify_sources(self.app, self.p)
        source.unlink()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(flow.main(["source-status", "--draft", str(self.draft)]), 0)
        self.assertEqual(json.loads(out.getvalue())["material_changes"], [dict(change, status="unavailable")])
        self.assertEqual(original, self.runfile.read_bytes())
        self.plan.write_text("다른 설계", encoding="utf-8")
        with self.assertRaises(ValueError):
            flow.verify(self.draft)

    def test_archived_wiki_context_and_verifier_quote_are_both_protected(self):
        root = self.configure_materials({})
        source = root / "wiki/프로젝트/사례/소재/조건.md"
        source.parent.mkdir(parents=True)
        source.write_text("악기 반납에만 해당. 악기 바코드 조회.", encoding="utf-8")
        self.p["sources"]["facts.md#F1"]["file"] = "knowledge:프로젝트/사례/소재/조건.md"
        self.save()
        self.start()
        self.read_again()
        self.check(False)
        response = self.fact_response(flow.facts(self.draft))
        response["results"]["1"]["checks"]["1"]["source_quote"] = "악기 반납에만 해당."
        self.send_facts(response)
        receipt = self.check()["receipt"]
        source.write_text("악기 바코드 조회.", encoding="utf-8")
        changes = []
        self.assertEqual(flow.verify(self.draft, changes=changes), receipt)
        self.assertEqual(changes[0]["status"], "quote_changed")
        run = flow.read(self.runfile)
        run["fact_reviews"][-1]["review"]["results"]["1"]["checks"]["1"]["source_quote"] = "악기 바코드 조회"
        flow.write(self.runfile, run)
        with self.assertRaisesRegex(ValueError, "검토 기록"):
            flow.verify(self.draft)

    def test_unsealed_wiki_drift_blocks_completion(self):
        root = self.configure_materials({})
        self.p["sources"]["facts.md#F1"]["file"] = "material:소재.md"
        self.save()
        self.start()
        self.read_again()
        self.check(False)
        self.audit()
        (root / "wiki/현재.md").write_text("달라진 원문", encoding="utf-8")
        self.assertIn("발췌", str(self.check(ok=False)))
        self.assertNotIn("seal", flow.read(self.runfile))

    def test_scoped_project_terms_with_variants_and_official_exception(self):
        scoped = [{"anchors": ["EDU", "예제팀", "Sample-App"],
                   "avoid": {"공통 프로젝트": "1차 프로젝트", "특화 프로젝트": "2차 프로젝트",
                             "자율 프로젝트": "3차 프로젝트"}}]
        self.configure_materials({"contextual": scoped})
        self.assertEqual(flow.inventory(self.draft)["contextual"], scoped)
        for phrase in ("EDU 2학기 공통 프로젝트", "edu의 특화   프로젝트", "EDU 기업연계 자율프로젝트",
                       "특화 프로젝트인 Sample-App에서", "예제팀의 공통\n프로젝트"):
            with self.subTest(phrase=phrase), self.assertRaisesRegex(ValueError, "표기"):
                flow.check_terms(self.app, {"1": phrase}, {})
        for phrase in ("고객사 특화 프로젝트", "EDU에서 고객사 특화 프로젝트를 진행했다.",
                       "다른 기관 자율 프로젝트", "EDU 2학기 2차 프로젝트", "REEDU 특화 프로젝트"):
            flow.check_terms(self.app, {"1": phrase}, {})
        rule = {"1": {"source": "증서상 명칭", "preserve_terms": ["EDU 특화 프로젝트 우수상"]}}
        flow.check_terms(self.app, {"1": "EDU 특화 프로젝트 우수상"}, rule)
        with self.assertRaisesRegex(ValueError, "표기"):
            flow.check_terms(self.app, {"1": "EDU 특화 프로젝트 우수상. EDU 자율 프로젝트"}, rule)
        self.save(" EDU 2학기 공통 프로젝트")
        self.start()
        with self.assertRaisesRegex(ValueError, "표기"):
            flow.packet(self.draft, "작성자")
        self.assertIn("표기", str(self.check(False, ok=False)))

    def test_contextual_policy_rejects_missing_anchors_and_invalid_rules(self):
        for scoped in ({}, [{}], [{"anchors": [], "avoid": {"구": "신"}}],
                       [{"anchors": ["학교"], "avoid": {"구": " "}}]):
            self.configure_materials({"contextual": scoped})
            with self.assertRaises(flow.workspace.SetupError):
                flow.inventory(self.draft)

    def test_receipt_survives_later_archive_or_preference_changes(self):
        root = self.configure_materials({})
        self.p["sources"]["F2"]["file"] = "material:이전.md"
        self.save()
        self.start()
        receipt = self.finish()
        self.configure_materials({"excluded": ["이전.md"], "avoid": {"바코드": "식별 부호"}})
        self.assertEqual(receipt, flow.verified(self.draft))
        self.assertEqual(receipt, self.check()["receipt"])
        self.assertEqual(flow.workspace.verify_update(root, root / "wiki/현재.md", ["악기 바코드 조회"]), 1)
        for path, term in [("원문.md", "회원 유지"), ("현재.md", "없는 대목"), ("현재.md", " ")]:
            with self.assertRaises(flow.workspace.SetupError):
                flow.workspace.verify_update(root, root / "wiki" / path, [term])
        (root / "wiki/현재.md").write_text("중복 중복", encoding="utf-8")
        with self.assertRaisesRegex(flow.workspace.SetupError, "중복"):
            flow.workspace.verify_update(root, root / "wiki/현재.md", ["중복"])
