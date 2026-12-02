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

# Same-volume staging must not duplicate gigabytes solely to change public roots.
from unittest.mock import patch
from types import SimpleNamespace
import hashlib
import relocate_received_master as relocation

class SameVolumeRelocation(unittest.TestCase):
 def fixture(self,folder):
  base=Path(folder);root=base/'project';ep='S03E12';alternate=base/'volume'/f'{ep}-receive';cache=base/'volume/cache'
  for p in [root/'.kwjd',root/'post/jobs',root/'post/reports',root/f'post/managed-{ep}',root/'post/incoming',cache,alternate/'post/incoming',alternate/'post/handoffs']:p.mkdir(parents=True,exist_ok=True)
  source=alternate/f'post/incoming/{ep}.clean-master.mov';source.write_bytes(b'verified native25 master');digest=hashlib.sha256(source.read_bytes()).hexdigest()
  receipt=alternate/f'post/handoffs/{ep}.master-received.json';receipt.write_text(json.dumps(dict(episode=ep,sha256=digest,bytes=source.stat().st_size,transfer_verified=True,master_frame_rate='25/1')))
  entry=dict(master_handoff_verified=True,staged_canonical_master=str(source),staged_real_handoff=str(receipt),expected_master_sha256=digest,expected_master_bytes=source.stat().st_size,expected_native_frames=25,expected_duration_seconds=1)
  (root/'.kwjd/queued-master-storage.json').write_text(json.dumps(dict(episodes={ep:entry})));(root/'.kwjd/storage.json').write_text(json.dumps(dict(areas=dict(cache=str(cache)))));(root/f'post/managed-{ep}/progress.json').write_text('{}')
  media=dict(streams=[dict(codec_type='video',codec_name='hevc',profile='Main 10',pix_fmt='yuv420p10le',width=1920,height=1080),dict(codec_type='audio',codec_name='pcm_s24le',sample_rate='48000',channels=2)],format=dict(duration='1'))
  return root,source,digest,media
 def perform(self,root,digest,media,free=6*2**30,clock_sha=None):
  with patch.object(relocation,'enforce'),patch.object(relocation,'verify',return_value=dict(master_sha256=clock_sha or digest,input_packets=25)),patch.object(relocation.subprocess,'check_output',return_value=json.dumps(media)),patch.object(relocation.subprocess,'run'),patch.object(relocation.shutil,'disk_usage',return_value=SimpleNamespace(free=free)),patch.object(relocation,'incoming_budget',side_effect=AssertionError('same-volume operation must not reserve/copy full media')):
   return relocation.relocate(root,'S03E12',root,True)
 def test_verified_same_volume_move_keeps_inode_without_full_copy(self):
  with tempfile.TemporaryDirectory() as d:
   root,source,digest,media=self.fixture(d);inode=source.stat().st_ino;result=self.perform(root,digest,media);target=root/'post/incoming/S03E12.clean-master.mov'
   self.assertEqual(target.stat().st_ino,inode);self.assertEqual(target.stat().st_nlink,1);self.assertFalse(source.exists());self.assertEqual(result['transfer_method'],'verified_same_filesystem_link');self.assertTrue(result['sampled_av_decode_passed'])
 def test_wrong_clock_and_low_reserve_never_publish_or_release(self):
  for case in ['clock','reserve']:
   with self.subTest(case=case),tempfile.TemporaryDirectory() as d:
    root,source,digest,media=self.fixture(d)
    with self.assertRaises((ValueError,RuntimeError)):self.perform(root,digest,media,free=5*2**30 if case=='reserve' else 6*2**30,clock_sha='0'*64 if case=='clock' else None)
    self.assertTrue(source.exists());self.assertFalse((root/'post/incoming/S03E12.clean-master.mov').exists())
 def test_interrupted_copy_is_retained_for_explicit_recovery(self):
  with tempfile.TemporaryDirectory() as d:
   root,source,digest,media=self.fixture(d);partial=root/'post/incoming/S03E12.clean-master.mov.relocating';partial.write_bytes(b'incomplete')
   with self.assertRaises(FileExistsError):self.perform(root,digest,media)
   self.assertTrue(source.exists());self.assertEqual(partial.read_bytes(),b'incomplete')

if __name__=='__main__':unittest.main()
