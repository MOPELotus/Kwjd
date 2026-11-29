import sys,unittest,tempfile
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from stage_native_segment_repair import replacement_bounds,unchanged_packets,candidate_destination_allowed,require_copy_space,retire_verified_parts
class RepairProofTests(unittest.TestCase):
 def test_staging_parts_need_exact_downstream_payload_and_owned_regular_files(self):
  with tempfile.TemporaryDirectory() as directory:
   area=Path(directory);part=area/'suffix.mkv';video=area/'video.mkv'
   part.write_bytes(b'old suffix');video.write_bytes(b'complete video')
   with patch('stage_native_segment_repair.packets',return_value=[{'data_hash':'wrong'}]):
    with self.assertRaises(ValueError):retire_verified_parts(area,[part],video,['expected'],'parts')
   self.assertTrue(part.exists())
   with patch('stage_native_segment_repair.packets',return_value=[{'data_hash':'expected'}]):
    self.assertEqual(retire_verified_parts(area,[part],video,['expected'],'parts')['state'],'COMPLETE')
    self.assertFalse(part.exists());self.assertTrue(video.exists())
    part.symlink_to(video)
    with self.assertRaises(ValueError):retire_verified_parts(area,[part],video,['expected'],'linked')
    with self.assertRaises(ValueError):retire_verified_parts(area,[video],video,['expected'],'self')
 def test_owned_candidate_locations_and_copy_reserve(self):
  with tempfile.TemporaryDirectory() as directory:
   p=Path(directory)/'post';(p/'final').mkdir(parents=True);(p/'cache/scratch').mkdir(parents=True)
   self.assertTrue(candidate_destination_allowed(p/'final/E.candidate.mkv',p))
   self.assertTrue(candidate_destination_allowed(p/'cache/scratch/E.candidate.mkv',p))
   self.assertFalse(candidate_destination_allowed(p/'cache/E.candidate.mkv',p))
   self.assertFalse(candidate_destination_allowed(p/'final/E.final.mkv',p))
   link=p/'final/linked.candidate.mkv';link.symlink_to(p/'cache/scratch/E.candidate.mkv');self.assertFalse(candidate_destination_allowed(link,p))
  with patch('stage_native_segment_repair.shutil.disk_usage') as usage:
   usage.return_value.free=5*2**30+100
   require_copy_space('.',100)
   with self.assertRaises(ValueError):require_copy_space('.',101)
 def test_bad_bounds_refused(self):
  for first,count,total in [(755,250,206031),(750,125,206031),(750,250,2400)]:
   with self.assertRaises(ValueError):replacement_bounds(first,count,total)
  self.assertEqual(replacement_bounds(750,250,206031),(1800,600))
  self.assertEqual(replacement_bounds(0,250,206031),(0,600))
 def test_every_nonpatch_packet_must_stay_exact(self):
  original=['a','b','c','d','e'];patch=['x','y'];candidate=['a','x','y','d','e']
  self.assertTrue(unchanged_packets(original,patch,candidate,1,2)['unchanged_outside_replacement'])
  for bad in [['A','x','y','d','e'],['a','x','y','D','e'],['a','x','c','d','e'],['a','x','y','d']]:
   with self.assertRaises(ValueError):unchanged_packets(original,patch,bad,1,2)
if __name__=='__main__':unittest.main()
