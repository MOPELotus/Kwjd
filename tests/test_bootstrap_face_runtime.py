import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import bootstrap_face_runtime as m


class RuntimeBudgetTests(unittest.TestCase):
    def run_case(self, *, env=True, weight=True, free_gib=6, packages_match=True, shared=False):
        with tempfile.TemporaryDirectory() as directory:
            post=Path(directory)
            if shared:
                (post/'shared/bin').mkdir(parents=True)
                (post/'face-venv').symlink_to(post/'shared',target_is_directory=True)
            elif env:(post/'face-venv/bin').mkdir(parents=True)
            weights=post/'tools/face-candidates/weights';weights.mkdir(parents=True)
            if weight:(weights/'model.pth').write_bytes(b'pinned')
            expected={'torch':'pinned'}
            actual=expected if packages_match else {'torch':'wrong'}
            with patch.object(sys,'argv',['bootstrap','--post',str(post)]), \
                 patch.object(m,'ASSETS',{'model.pth':('https://example.invalid',hashlib.sha256(b'pinned').hexdigest())}), \
                 patch.object(m,'locked_packages',return_value=expected), \
                 patch.object(m.shutil,'disk_usage',return_value=SimpleNamespace(free=free_gib*2**30)), \
                 patch.object(m.subprocess,'check_output',return_value=json.dumps(actual)), \
                 patch.object(m.subprocess,'run') as mutate:
                m.main()
                mutate.assert_not_called()
                self.assertTrue((post/'reports/face-runtime-rebuild.json').is_file())

    def test_complete_verified_installation_reuses_below_seven_gib(self):
        self.run_case()

    def test_missing_assets_still_need_download_budget(self):
        with self.assertRaisesRegex(RuntimeError,'recovery budget'):
            self.run_case(weight=False)

    def test_missing_environment_keeps_full_rebuild_budget(self):
        with self.assertRaisesRegex(RuntimeError,'recovery budget'):
            self.run_case(env=False)

    def test_actual_package_mismatch_keeps_reinstall_budget(self):
        with self.assertRaisesRegex(RuntimeError,'reinstall headroom'):
            self.run_case(packages_match=False)

    def test_five_gib_floor_is_preserved_for_existing_installation(self):
        with self.assertRaisesRegex(RuntimeError,'reserve'):
            self.run_case(free_gib=5)

    def test_changed_shared_environment_is_never_reinstalled(self):
        with self.assertRaisesRegex(RuntimeError,'without installing'):
            self.run_case(packages_match=False,shared=True,free_gib=100)

    def test_matching_shared_environment_is_verified_and_reused(self):
        self.run_case(shared=True)
