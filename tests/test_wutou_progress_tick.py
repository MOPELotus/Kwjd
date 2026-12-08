import json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from wutou_progress_tick import observe
class IndependentProgressTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
 def put(self,path,value):
  p=self.root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value))
 def test_normal_thermal_wait_does_not_wake_models(self):
  self.put('post/jobs/S03E20.json',dict(state='WAIT_GPU',master_sha256='a'*64))
  self.assertEqual(observe(self.root,['S03E20','S03E21'])['events'],[])
 def test_ready_is_only_a_request_for_actual_qc_not_approval(self):
  self.put('post/jobs/S03E20.json',dict(state='READY'))
  self.put('post/reports/S03E20.json',dict(sha256='a'*64))
  d=observe(self.root,['S03E20','S03E21']);self.assertEqual(d['events'][0]['kind'],'FINAL_READY_REQUIRES_ACTUAL_QC_AND_PUBLICATION')
  self.assertFalse(d['episodes']['S03E20']['quality_record_present'])
  self.assertFalse((self.root/'post/reports/S03E20.quality.json').exists())
 def test_unpublished_previous_final_cannot_signal_serial_next(self):
  self.put('post/jobs/S03E20.json',dict(state='READY'));self.put('post/reports/S03E20.json',dict(sha256='a'*64))
  self.put('post/handoffs/S03E20.cloud-final.json',dict(server_quality_checked=True,sha256='b'*64))
  self.put('output/ass/S03E21.ass.ready.json',{});self.put('post/handoffs/S03E21.master-received.json',dict(transfer_verified=True))
  self.assertNotIn('FOLLOWING_EPISODE_REQUIRES_SERIAL_SUBMISSION',[e['kind']for e in observe(self.root,['S03E20','S03E21'])['events']])
 def test_already_viewed_sample_does_not_queue_again_during_activation(self):
  trial=self.root/'post/reports/calibration/actual';trial.mkdir(parents=True)
  (trial/'result.json').write_text(json.dumps(dict(technical_checked=True,sha256='a'*64)))
  self.put('.kwjd/wutou-post-task.json',dict(fullchain_trial=str(trial),fullchain_visual_review_complete=True))
  self.assertEqual(observe(self.root,['S03E20','S03E21'])['events'],[])
 def test_finished_repair_requests_actual_review_without_approving_it(self):
  path=self.root/'post/reports/repair/status.json'
  self.put('.kwjd/wutou-post-task.json',dict(e21_repair_status=str(path)))
  self.put('post/reports/repair/status.json',dict(
   state='CANDIDATE_TECHNICALLY_VERIFIED_REQUIRES_ACTUAL_ROOT_VISUAL_QC',sha256='a'*64))
  d=observe(self.root,['S03E20','S03E21'])
  self.assertEqual(d['events'][0]['kind'],'REPAIRED_CANDIDATE_REQUIRES_ACTUAL_QC_AND_PUBLICATION')
  self.assertFalse(d['episodes']['S03E21']['quality_record_present'])
  self.put('post/handoffs/S03E21.cloud-final.json',dict(sha256='a'*64))
  self.assertEqual(observe(self.root,['S03E20','S03E21'])['events'],[])

if __name__=='__main__':unittest.main()
