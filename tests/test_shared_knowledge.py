from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
import unicodedata
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'workspace_setup.py'
SPEC = importlib.util.spec_from_file_location('shared_workspace_setup', SCRIPT)
assert SPEC and SPEC.loader
setup = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(setup)


class SharedKnowledgeTest(unittest.TestCase):
    def make_workspace(self, parent):
        root = (parent / '취업').resolve()
        setup.apply_setup(root, 'local', '2026 하반기', 'disabled', 'disabled', False)
        return root

    def configure(self, root, wiki, mapping):
        wiki.mkdir(exist_ok=True)
        (wiki / 'index.json').write_text(json.dumps({'schema_version': 1, 'materials': mapping}), encoding='utf-8')
        marker = root / setup.MARKER
        config = json.loads(marker.read_text(encoding='utf-8'))
        config.update(knowledge_root='../Wiki', knowledge_index='index.json')
        marker.write_text(json.dumps(config), encoding='utf-8')

    def test_legacy_workspace_still_reads_common_material(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_workspace(Path(tmp))
            value = setup.resolve_material(root, '경력_프로젝트_소재.md')
            self.assertEqual(Path(value['path']), root / '공통자료/경력_프로젝트_소재.md')
            self.assertEqual(setup.discovery(root)['knowledge']['root'], str(root))

    def test_external_wiki_reads_current_file_and_preserves_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp); root = self.make_workspace(parent); wiki = (parent / 'Wiki').resolve()
            self.configure(root, wiki, {'경험.md': '프로젝트/경험.md'})
            f = wiki / '프로젝트/경험.md'; f.parent.mkdir(); f.write_text('처음 사실', encoding='utf-8')
            first = setup.resolve_material(root, unicodedata.normalize('NFD', '경험.md'))
            f.write_text('새로 확인된 사실', encoding='utf-8')
            second = setup.resolve_material(root, '경험.md')
            self.assertEqual(first, second)
            self.assertEqual(Path(second['path']).read_text(encoding='utf-8'), '새로 확인된 사실')
            found = setup.discovery(root / '2026 하반기')
            self.assertEqual(found['workspace_root'], str(root))
            self.assertEqual(found['knowledge']['root'], str(wiki))

    def test_missing_wiki_does_not_fall_back_to_old_facts(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp); root = self.make_workspace(parent); wiki = (parent / 'Wiki').resolve()
            self.configure(root, wiki, {})
            (wiki / 'index.json').unlink(); wiki.rmdir()
            with self.assertRaises(setup.SetupError): setup.discovery(root)
            with self.assertRaises(setup.SetupError): setup.resolve_material(root, '경력_프로젝트_소재.md')

    def test_index_cannot_escape_shared_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp); root = self.make_workspace(parent); wiki = (parent / 'Wiki').resolve()
            outside = parent / 'outside.md'; outside.write_text('outside')
            for target in ('../outside.md', str(outside)):
                self.configure(root, wiki, {'경험.md': target})
                with self.assertRaises(setup.SetupError): setup.resolve_material(root, '경험.md')
            self.configure(root, wiki, {'경험.md': 'alias.md'})
            (wiki / 'alias.md').symlink_to(outside)
            with self.assertRaises(setup.SetupError): setup.resolve_material(root, '경험.md')

    def test_invalid_or_unknown_index_entries_do_not_fall_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp); root = self.make_workspace(parent); wiki = (parent / 'Wiki').resolve()
            self.configure(root, wiki, {'경험.md': 4})
            with self.assertRaises(setup.SetupError): setup.resolve_material(root, '경험.md')
            with self.assertRaises(setup.SetupError): setup.resolve_material(root, '경력_프로젝트_소재.md')
            with self.assertRaises(setup.SetupError): setup.resolve_material(root, '../outside.md')


if __name__ == '__main__':
    unittest.main()
