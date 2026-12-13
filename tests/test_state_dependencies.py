from pathlib import Path
import json
import sys
import tempfile
import unicodedata
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import application_state as state
import application_workspace as workspace
import workspace_setup


class StateDependenciesTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / 'workspace'
        workspace_setup.apply_setup(self.root, 'local', 'season', 'disabled', 'disabled', False)
        self.app = Path(workspace.apply_application(self.root, '회사', '개발', 'R1')['application'])
        self.draft = self.app / '02_작성중/01_본문.md'
        self.draft.write_text('확인한 본문', encoding='utf-8')
        state.select(self.app, 'essay', str(self.draft), '채택')
        self.rules = self.app / '01_공고_JD/자소서_규칙.json'

    def effective(self):
        return state.status_view(self.app)['stages']['writing']['effective_status']

    def test_unicode_role_accepts_existing_nfd_and_rejects_wrong_location(self):
        directory = self.app / unicodedata.normalize('NFD', '02_작성중')
        directory.mkdir(exist_ok=True)
        path = directory / '02_본문.md'
        path.write_text('본문', encoding='utf-8')
        state.select(self.app, 'essay', str(path), 'NFD 경로')
        self.assertEqual(state.current(self.app, 'essay').read_text(encoding='utf-8'), '본문')
        for invalid in (self.app / '01_공고_JD/잘못된.md', self.root / '밖.md', directory / '없는.md'):
            if invalid.name != '없는.md':
                invalid.write_text('본문', encoding='utf-8')
            with self.subTest(path=invalid), self.assertRaises(ValueError):
                state.artifact_path(self.app, 'essay', str(invalid))

    def test_submission_receipt_alone_leaves_the_application_pending(self):
        def view():
            return state.status_view(self.app)['submission_archive']

        self.assertEqual(view(), 'not_submitted')
        folder = self.app / '99_최종제출'
        folder.mkdir(exist_ok=True)
        proof = folder / '접수증.pdf'
        proof.write_bytes(b'%PDF-1.7\nreceipt\n%%EOF\n')
        with self.assertRaises(ValueError):
            state.archive_submission(self.app, str(proof), 'print', '제출 전 미리보기')
        for status in ('confirmed', 'evidence_saved'):
            state.stage(self.app, 'submission', status, '접수 완료 확인')
            self.assertEqual(view(), 'pending')
            before = state.load(self.app)
            with self.assertRaises(ValueError):
                state.archive_submission(self.app, str(proof), 'receipt', '접수 확인')
            self.assertEqual(state.load(self.app), before)

    def test_archive_requires_local_pdf_and_review(self):
        state.stage(self.app, 'submission', 'confirmed', '공식 제출 내역 확인')
        folder = self.app / '99_최종제출'
        folder.mkdir(exist_ok=True)
        body = b'%PDF-1.4\napplication\n%%EOF'
        for target, data in [(self.root / 'other.pdf', body), (self.draft.parent / 'preview.pdf', body),
                             (folder / 'missing.pdf', None), (folder / 'truncated.pdf', b'%PDF-1.4'),
                             (folder / 'bad.pdf', b'completion text'), (folder / 'capture.png', body)]:
            if data is not None:
                target.write_bytes(data)
            with self.subTest(path=target), self.assertRaises(ValueError):
                state.archive_submission(self.app, str(target), 'download', '제출 내역 대조')
        valid = folder / 'actual.pdf'
        valid.write_bytes(body)
        with self.assertRaises(ValueError):
            state.archive_submission(self.app, str(valid), 'download', ' ')
        self.assertEqual(state.status_view(self.app)['submission_archive'], 'pending')

    def test_archived_form_is_independent_from_drafts_and_rechecked_on_resume(self):
        confirmed = state.stage(self.app, 'submission', 'confirmed', '제출 확인')
        folder = self.app / '99_최종제출'
        folder.mkdir(exist_ok=True)
        actual = folder / 'submitted.pdf'
        actual.write_bytes(b'%PDF-1.7\nfirst\n%%EOF')
        path = str(actual.relative_to(self.app))
        record = state.archive_submission(self.app, path, 'print', '지원 내역과 첨부·자소서 대조')
        stored = state.load(self.app)
        self.assertEqual(record['source'], 'print')
        self.assertEqual(stored['stages']['submission']['checked_at'], confirmed['checked_at'])
        self.assertEqual(stored['history'][-1]['previous'], confirmed)
        state.archive_submission(self.app, str(actual), 'print', '같은 파일 확인')
        self.assertEqual(state.load(self.app), stored)
        self.draft.write_text('제출 뒤 바뀐 작성본', encoding='utf-8')
        self.assertEqual(state.status_view(self.app)['submission_archive'], 'saved')
        actual.write_bytes(b'%PDF-1.7\nchanged\n%%EOF')
        self.assertEqual(state.status_view(self.app)['submission_archive'], 'needs_review')
        actual.unlink()
        self.assertEqual(state.status_view(self.app)['submission_archive'], 'needs_review')
        self.assertEqual(state.load(self.app), stored)
        state.stage(self.app, 'submission', 'confirmed', '재제출 확인')
        self.assertEqual(state.status_view(self.app)['submission_archive'], 'pending')
        self.assertEqual(state.load(self.app)['history'][-1]['previous']['application_pdf'], record)
        other = folder / 'new.pdf'
        other.write_bytes(b'%PDF-1.7\nupdated\n%%EOF')
        state.archive_submission(self.app, str(other), 'download', '새 제출 건과 전문 대조')
        self.assertEqual(state.status_view(self.app)['submission_archive'], 'saved')

    def test_rule_addition_change_deletion_and_submission_independence(self):
        state.stage(self.app, 'submission', 'confirmed', '실제 제출 확인')
        state.sync(self.app, 'notion', 'verified', '메타데이터 재조회', 'application')
        state.stage(self.app, 'writing', 'valid_draft', '규칙 없음 확인')
        self.assertEqual(self.effective(), 'valid_draft')
        self.rules.write_text('{"1":{"max":1000}}', encoding='utf-8')
        self.assertEqual(self.effective(), 'needs_review')
        state.stage(self.app, 'writing', 'valid_draft', '규칙 재검토')
        self.assertEqual(self.effective(), 'valid_draft')
        self.rules.write_text('{"1":{"max":1}}', encoding='utf-8')
        self.assertEqual(self.effective(), 'needs_review')
        state.stage(self.app, 'writing', 'partial_draft', '새 규칙 검토')
        self.rules.unlink()
        self.assertEqual(self.effective(), 'needs_review')
        self.assertEqual(state.load(self.app)['stages']['submission']['status'], 'confirmed')
        self.assertTrue(state.sync_verified(self.app, 'notion', 'application'))

    def test_legacy_rule_dependency_requires_review_without_rewriting_history(self):
        state.stage(self.app, 'writing', 'valid_draft', '과거 검토')
        old = state.load(self.app)
        old['stages']['writing'].pop('validation_inputs')
        state.save(self.app, old)
        self.assertEqual(self.effective(), 'valid_draft')
        self.rules.write_text('{}', encoding='utf-8')
        before = (self.app / state.STATE).read_bytes()
        self.assertEqual(self.effective(), 'needs_review')
        self.assertEqual(before, (self.app / state.STATE).read_bytes())

    def test_archived_identity_is_reused_without_restoring_and_new_key_is_separate(self):
        archive = self.app.parent / unicodedata.normalize('NFD', '_지원 안 함')
        archive.mkdir()
        archived = self.app.rename(archive / self.app.name)
        for explicit_new in (False, True):
            result = workspace.apply_application(self.root, '회사', '개발', 'R1', new_application=explicit_new)
            self.assertEqual(Path(result['application']), archived)
            self.assertEqual(result['status'], 'already-configured')
            self.assertFalse(self.app.exists())
        with self.assertRaises(workspace.ApplicationError):
            workspace.application_plan(self.root, '회사', '개발', 'R2')
        separate = workspace.apply_application(self.root, '회사', '개발', 'R2', new_application=True)
        self.assertNotEqual(Path(separate['application']), archived)
        self.assertTrue((archived / workspace.APPLICATION_MARKER).is_file())


if __name__ == '__main__':
    unittest.main()
