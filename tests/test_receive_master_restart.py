"""Reject retired upload preflights before touching any receiving state."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from jigong_master_restart import OLD_JIGONG_MASTERS
from receive_master_handoff import main


class ReceiveRestartTests(unittest.TestCase):
    def invoke(self,root,digest,rate):
        args=['receive_master_handoff','--root',str(root),'--episode','S03E02',
              '--sha256',digest,'--bytes','123','--expected-duration','60',
              '--expected-frame-rate',rate,'--partial-info']
        with patch.object(sys,'argv',args),contextlib.redirect_stdout(io.StringIO()):main()

    def test_old_sha_rejects_even_a_native25_claim_before_creating_incoming(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with self.assertRaisesRegex(ValueError,'Superseded'):
                self.invoke(root,OLD_JIGONG_MASTERS['S03E02'],'25/1')
            self.assertFalse((root/'post').exists())

    def test_new30_upload_preflight_cannot_create_partial_or_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with self.assertRaisesRegex(ValueError,'native25'):self.invoke(root,'a'*64,'30/1')
            self.assertFalse((root/'post').exists())

    def test_new25_only_reaches_normal_missing_partial_gate(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with self.assertRaises(SystemExit) as error:self.invoke(root,'a'*64,'25/1')
            self.assertEqual(error.exception.code,44)
            self.assertFalse((root/'post/handoffs').exists())


if __name__=='__main__':unittest.main()

class ReceivePacketClockTests(unittest.TestCase):
    def test_tail_gap_blocks_publication_even_when_nominal_fps_and_samples_look_normal(self):
        import json,hashlib
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);incoming=root/'post/incoming';incoming.mkdir(parents=True)
            partial=incoming/'S03E20.clean-master.mov.uploading';partial.write_bytes(b'synthetic metadata/clock ordering fixture')
            digest=hashlib.sha256(partial.read_bytes()).hexdigest()
            probe={'streams':[dict(codec_type='video',codec_name='hevc',profile='Main 10',pix_fmt='yuv420p10le',width=1920,height=1080,r_frame_rate='25/1',avg_frame_rate='25/1'),dict(codec_type='audio',codec_name='pcm_s24le',sample_rate='48000',channels=2)],'format':{'duration':'60'}}
            args=['receive','--root',str(root),'--episode','S03E20','--sha256',digest,'--bytes',str(partial.stat().st_size),'--expected-duration','60','--finalize']
            with patch.object(sys,'argv',args),patch('receive_master_handoff.subprocess.check_output',return_value=json.dumps(probe)),patch('frame_clock.verify',side_effect=ValueError('tail packet gap')),patch('receive_master_handoff.subprocess.run') as decode:
                with self.assertRaisesRegex(ValueError,'tail packet gap'):main()
                decode.assert_not_called()
            self.assertTrue(partial.is_file())
            self.assertFalse((incoming/'S03E20.clean-master.mov').exists())
            self.assertFalse((root/'post/handoffs/S03E20.master-received.json').exists())
