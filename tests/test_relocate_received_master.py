import sys,json,tempfile,unittest,fcntl
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from relocate_received_master import allowed_root,require_inactive,relocation_lease,relocated_paths
from jigong_progress_tick import additional_master_observations
class RelocationGuards(unittest.TestCase):
 def test_only_declared_root_or_episode_specific_alternate(self):
  with tempfile.TemporaryDirectory() as directory:
   base=Path(directory);root=base/'project';(root/'.kwjd').mkdir(parents=True)
   cache=base/'media/cache';cache.mkdir(parents=True)
   (root/'.kwjd/storage.json').write_text(json.dumps({'areas':{'cache':str(cache)}}))
   self.assertTrue(allowed_root(root,root,'S03E08'))
   self.assertTrue(allowed_root(root,cache.parent/'S03E08-receive','S03E08'))
   self.assertFalse(allowed_root(root,cache.parent/'S03E09-receive','S03E08'))
   self.assertFalse(allowed_root(root,base/'foreign','S03E08'))
 def test_relocated_paths_remain_compatible_with_original_timer(self):
  with tempfile.TemporaryDirectory() as directory:
   root=Path(directory);ep='S03E08';destination=root/'alternate'
   paths=relocated_paths(destination,ep);receipt=Path(paths['staged_real_handoff']);receipt.parent.mkdir(parents=True);receipt.write_text('{}')
   (root/'.kwjd').mkdir();(root/'.kwjd/queued-master-storage.json').write_text(json.dumps({'episodes':{ep:paths}}))
   p=root/'post'/('managed-'+ep);p.mkdir(parents=True);(p/'progress.json').write_text(json.dumps({'master_handoff_verified':True}))
   result=additional_master_observations(root)
   self.assertTrue(result[0]['handoff_present']);self.assertTrue(result[0]['master_verified'])
 def test_submission_cannot_race_master_relocation(self):
  with tempfile.TemporaryDirectory() as directory:
   root=Path(directory);(root/'.kwjd').mkdir();(root/'post').mkdir()
   with (root/'post/.fixed-submit.lock').open('a') as submit:
    fcntl.flock(submit,fcntl.LOCK_EX|fcntl.LOCK_NB)
    with self.assertRaises(BlockingIOError),relocation_lease(root):pass
   with relocation_lease(root):
    with self.assertRaises(BlockingIOError),relocation_lease(root):pass
   with relocation_lease(root):pass
 def test_active_or_finished_job_master_never_relocates(self):
  require_inactive(None);require_inactive({'state':'SUPERSEDED_WAIT_NATIVE25_MASTER'})
  for state in ['QUEUED','ENHANCING','WAIT_GPU','READY','FAILED']:
   with self.subTest(state=state),self.assertRaises(ValueError):require_inactive({'state':state})
if __name__=='__main__':unittest.main()
