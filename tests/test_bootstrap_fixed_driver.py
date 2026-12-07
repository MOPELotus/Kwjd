import json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import bootstrap_fixed_trt as m
class DriverRebuildTests(unittest.TestCase):
 def test_current_driver_mismatch_cannot_return_old_asset_reuse(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);(root/'backend').mkdir();profile=root/'backend/runtime.trt.json';profile.write_text('{}')
   with patch.object(m,'versions',return_value={'torch':'2.6.0+cu126'}),patch.object(m.subprocess,'check_output',return_value='Tesla T10, 580.196.07, 7.5, 50, 15000'),patch.object(m,'validate_assets',return_value=('engine','model',{'driver_version':'580.178.04'})),patch.object(m,'check_space',side_effect=RuntimeError('entered fresh build gate')):
    with self.assertRaisesRegex(RuntimeError,'fresh build gate'):m.rebuild(root,root/'master.mov')
   self.assertEqual(profile.read_text(),'{}')
if __name__=='__main__':unittest.main()
