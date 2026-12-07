import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from verify_lossless_master_prefix import compare_packets
class PrefixTests(unittest.TestCase):
 def fixture(self):return [dict(pts=p,dts=i,duration=512,flags='___',data_hash='SHA256:'+str(p))for i,p in enumerate([0,1536,512,1024,3072])]
 def test_complete_decode_order_prefix_keeps_b_frame_reordering(self):
  original=self.fixture();self.assertEqual(compare_packets(original,original[:4]),original[4:])
 def test_modified_payload_or_timestamp_cannot_pass(self):
  original=self.fixture();new=[dict(x)for x in original[:4]];new[1]['data_hash']='SHA256:changed'
  with self.assertRaisesRegex(ValueError,'differ'):compare_packets(original,new)
  new=[dict(x)for x in original[:4]];new[1]['pts']=1024
  with self.assertRaisesRegex(ValueError,'differ'):compare_packets(original,new)
 def test_no_truncation_or_absent_payload_hash_is_not_proof(self):
  original=self.fixture()
  with self.assertRaises(ValueError):compare_packets(original,original)
  original[0].pop('data_hash')
  with self.assertRaisesRegex(ValueError,'SHA256'):compare_packets(original,original[:4])
if __name__=='__main__':unittest.main()
