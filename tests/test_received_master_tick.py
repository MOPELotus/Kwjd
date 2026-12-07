import json,sys,tempfile,unittest,hashlib
from pathlib import Path
from unittest.mock import patch
from subprocess import CompletedProcess
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from received_master_tick import tick
THREAD='12345678-1234-1234-1234-123456789abc'
class MasterEventTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
  (self.root/'.kwjd').mkdir();(self.root/'.kwjd/production-project.json').write_text(json.dumps(dict(schema_version=1,project_id='kwjd-wutou-s03',profile='config/projects/wutou-s03.json')))
 def receive(self):
  master=self.root/'post/incoming/S03E20.clean-master.mov';master.parent.mkdir(parents=True);master.write_bytes(b'event fixture')
  receipt=self.root/'post/handoffs/S03E20.master-received.json';receipt.parent.mkdir();receipt.write_text(json.dumps(dict(episode='S03E20',sha256=hashlib.sha256(master.read_bytes()).hexdigest(),bytes=master.stat().st_size,transfer_verified=True,remote_sampled_decode_verified=True,master_frame_rate='25/1')))
  return master
 def test_no_new_receipt_does_not_read_quota_or_queue(self):
  with patch('received_master_tick.quota') as quota,patch('received_master_tick.subprocess.run') as run:
   self.assertEqual(tick(self.root,THREAD,True)['state'],'WAIT_NEW_MASTER');quota.assert_not_called();run.assert_not_called()
 def test_low_or_unknown_quota_keeps_pending_without_queue(self):
  self.receive()
  with patch('received_master_tick.quota',return_value=4),patch('received_master_tick.subprocess.run') as run:
   self.assertEqual(tick(self.root,THREAD,True)['state'],'WAIT_QUOTA_AT_LEAST_5');run.assert_not_called()
  with patch('received_master_tick.quota',side_effect=ValueError('offline')),patch('received_master_tick.subprocess.run') as run:
   self.assertEqual(tick(self.root,THREAD,True)['state'],'WAIT_REAL_QUOTA_READ');run.assert_not_called()
 def test_same_receipt_notifies_original_root_once(self):
  self.receive()
  with patch('received_master_tick.quota',return_value=50),patch('received_master_tick.subprocess.run',return_value=CompletedProcess([],0,'queued','')) as run:
   self.assertEqual(tick(self.root,THREAD,True)['state'],'EXISTING_ROOT_NOTIFIED')
   self.assertEqual(tick(self.root,THREAD,True)['state'],'WAIT_NEW_MASTER');self.assertEqual(run.call_count,1)
 def test_changed_media_cannot_emit_verified_arrival(self):
  master=self.receive();master.write_bytes(b'changed bytes')
  with self.assertRaises(ValueError):tick(self.root,THREAD,True)
if __name__=='__main__':unittest.main()
