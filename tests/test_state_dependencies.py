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
