import hashlib
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import relocate_inactive_incoming as m


class IncomingTests(unittest.TestCase):
    def fixture(self,directory):
        root=Path(directory)/'project';post=root/'post';other=Path(directory)/'owned'
        for p in [post/'jobs',post/'incoming',post/'reports',post/'handoffs',root/'.kwjd',other/'cache']:p.mkdir(parents=True,exist_ok=True)
        ep='S03E11';master=post/'incoming'/f'{ep}.clean-master.mov';master.write_bytes(b'verified native25');digest=hashlib.sha256(master.read_bytes()).hexdigest()
        (post/'handoffs'/f'{ep}.master-received.json').write_text(json.dumps(dict(episode=ep,transfer_verified=True,master_frame_rate='25/1',sha256=digest,bytes=master.stat().st_size)))
        (root/'.kwjd/queued-master-storage.json').write_text(json.dumps(dict(episodes={ep:dict(master_handoff_verified=True,expected_master_sha256=digest,expected_master_bytes=master.stat().st_size)})))
        (root/'.kwjd/storage.json').write_text(json.dumps(dict(schema_version=1,areas=dict(cache=str(other/'cache')))))
        return root,master,other/'native25-incoming-test'

    def test_exact_master_keeps_public_path_and_releases_only_verified_old_copy(self):
        with tempfile.TemporaryDirectory() as d:
            root,master,dest=self.fixture(d)
            with patch.object(m.shutil,'disk_usage',return_value=SimpleNamespace(free=9*2**30)):
                result=m.relocate(root,'S03E11',dest)
            self.assertEqual(result['state'],'EXACT_INCOMING_RELOCATED')
            self.assertTrue(master.parent.is_symlink());self.assertEqual(master.read_bytes(),b'verified native25')
            self.assertFalse((Path(result['retired_directory'])/master.name).exists())
            self.assertEqual(json.loads((root/'.kwjd/storage.json').read_text())['areas']['incoming'],str(dest))

    def test_active_job_unknown_file_bad_sha_and_low_space_preserve_original(self):
        for kind in ['active','foreign','sha','space']:
            with self.subTest(kind=kind),tempfile.TemporaryDirectory() as d:
                root,master,dest=self.fixture(d)
                if kind=='active':(root/'post/jobs/S03E11.json').write_text('{"state":"ENHANCING"}')
                if kind=='foreign':(master.parent/'unknown.mov').write_bytes(b'preserve')
                if kind=='sha':master.write_bytes(b'new invalid replacement')
                with patch.object(m.shutil,'disk_usage',return_value=SimpleNamespace(free=(5 if kind=='space' else 9)*2**30)):
                    with self.assertRaises(ValueError):m.relocate(root,'S03E11',dest)
                self.assertTrue(master.is_file());self.assertFalse(master.parent.is_symlink());self.assertFalse(dest.exists())

    def test_copy_failure_never_switches_or_releases_source(self):
        with tempfile.TemporaryDirectory() as d:
            root,master,dest=self.fixture(d)
            with patch.object(m.shutil,'disk_usage',return_value=SimpleNamespace(free=9*2**30)),patch.object(m.shutil,'copytree',side_effect=OSError('interrupted')):
                with self.assertRaises(OSError):m.relocate(root,'S03E11',dest)
            self.assertEqual(master.read_bytes(),b'verified native25');self.assertFalse(master.parent.is_symlink())

    def test_area_links_and_undeclared_destination_refused(self):
        with tempfile.TemporaryDirectory() as d:
            root,master,dest=self.fixture(d)
            with self.assertRaises(ValueError):m.relocate(root,'S03E11',Path(d)/'foreign')
            self.assertTrue(master.exists())
