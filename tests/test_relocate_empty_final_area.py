import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from relocate_empty_final_area import relocate


class EmptyFinalRelocationTests(unittest.TestCase):
    def setup_root(self, directory):
        root = Path(directory)
        for name in ['post/jobs', 'post/backend', '.kwjd', 'old-final/empty', 'volume/cache']:
            (root / name).mkdir(parents=True)
        (root / 'post/final').symlink_to(root / 'old-final')
        config = dict(schema_version=1, areas=dict(final=str(root / 'old-final'),
                                                  cache=str(root / 'volume/cache')))
        (root / '.kwjd/storage.json').write_text(json.dumps(config))
        return root, root / 'volume/native25-final-next'

    def test_relocation_preserves_old_directory_and_path_guard(self):
        with tempfile.TemporaryDirectory() as directory:
            root, destination = self.setup_root(directory)
            result = relocate(root, destination)
            self.assertEqual(result['state'], 'COMPLETE_EMPTY_FINAL_AREA_RELOCATED')
            self.assertEqual((root / 'post/final').resolve(), destination)
            self.assertTrue((root / 'old-final/empty').is_dir())
            self.assertTrue((destination / 'empty').is_dir())
            self.assertEqual(json.loads((root / '.kwjd/storage.json').read_text())['areas']['final'], str(destination))

    def test_files_and_active_jobs_refused(self):
        for reason in ['media', 'active']:
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as directory:
                root, destination = self.setup_root(directory)
                if reason == 'media':
                    (root / 'old-final/keep.mkv').write_bytes(b'retained')
                else:
                    (root / 'post/jobs/S03E10.json').write_text(json.dumps(dict(state='ENHANCING')))
                with self.assertRaises(ValueError):
                    relocate(root, destination)
                self.assertEqual((root / 'post/final').resolve(), root / 'old-final')
                self.assertFalse(destination.exists())

    def test_only_completed_release_journals_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            root, destination = self.setup_root(directory)
            relative = Path('.enhancement-staging/S03E09') / ('a'*16+'-'+'b'*16) / '.enhancement.concat.mkv.release-test/receipt.json'
            journal = root / 'old-final' / relative
            journal.parent.mkdir(parents=True)
            data = dict(status='isolation_intent', sha256='c'*64,
                        original_path=str(root/'post/final'/relative.parent.parent/'enhancement.concat.mkv'))
            journal.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                relocate(root, destination)
            data['status']='released';journal.write_text(json.dumps(data))
            original_bytes=journal.read_bytes()
            relocate(root, destination)
            self.assertEqual((destination/relative).read_bytes(),original_bytes)
            self.assertEqual(journal.read_bytes(),original_bytes)

    def test_low_space_and_conflicting_declarations_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root, destination = self.setup_root(directory)
            with patch('relocate_empty_final_area.shutil.disk_usage') as usage:
                usage.return_value.free = 5 * 2**30 - 1
                with self.assertRaises(ValueError):
                    relocate(root, destination)
            (root / 'post/backend/storage.json').write_text(json.dumps(dict(schema_version=1, zones=dict(final=str(root / 'other'), cache=str(root / 'volume/cache')))))
            with self.assertRaises(ValueError):
                relocate(root, destination)
            self.assertFalse(destination.exists())

    def test_path_guard_failure_restores_original_link_and_declaration(self):
        with tempfile.TemporaryDirectory() as directory:
            root, destination = self.setup_root(directory)
            before = (root / '.kwjd/storage.json').read_text()
            with patch('relocate_empty_final_area.artifact_path', side_effect=ValueError('guard')):
                with self.assertRaises(ValueError):
                    relocate(root, destination)
            self.assertEqual((root / 'post/final').resolve(), root / 'old-final')
            self.assertEqual(json.loads((root / '.kwjd/storage.json').read_text()), json.loads(before))


if __name__ == '__main__':
    unittest.main()
