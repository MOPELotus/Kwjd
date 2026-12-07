import hashlib,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from jigong_style_preview import received_master

class ReceivedPreviewGateTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        (self.root/'.kwjd').mkdir();(self.root/'.kwjd/production-project.json').write_text(json.dumps(dict(
            schema_version=1,project_id='kwjd-wutou-s03',profile='config/projects/wutou-s03.json')))
        self.master=self.root/'post/incoming/S03E20.clean-master.mov';self.master.parent.mkdir(parents=True);self.master.write_bytes(b'preview gate fixture, not real video')
        self.receipt=self.root/'post/handoffs/S03E20.master-received.json';self.receipt.parent.mkdir()
        self.data=dict(episode='S03E20',transfer_verified=True,remote_sampled_decode_verified=True,
            master_frame_rate='25/1',bytes=self.master.stat().st_size,sha256=hashlib.sha256(self.master.read_bytes()).hexdigest())
        self.save()
    def save(self):self.receipt.write_text(json.dumps(self.data))
    def test_changed_master_or_partial_receipt_never_admits_preview(self):
        self.data['transfer_verified']=False;self.save()
        with self.assertRaisesRegex(ValueError,'receipt'):received_master(self.root,'S03E20')
        self.data['transfer_verified']=True;self.save();self.master.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'receipt'):received_master(self.root,'S03E20')
    def test_missing_actual_subtitle_review_does_not_admit_preview(self):
        with patch('subtitle_review_supervisor.validate_episode',return_value=False):
            with self.assertRaisesRegex(ValueError,'sealed'):received_master(self.root,'S03E20')
    def test_independent_root_cannot_preview_jigong_receipts(self):
        with self.assertRaisesRegex(ValueError,'scope'):received_master(self.root,'S03E02')
if __name__=='__main__':unittest.main()
