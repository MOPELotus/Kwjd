import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import jigong_receipt_cleanup as m


class ReceiptCleanupTests(unittest.TestCase):
    def fixture(self,d):
        root=Path(d)
        for area in ['post/reports','post/managed-S03E02','post/managed-S03E10','.kwjd']: (root/area).mkdir(parents=True)
        for ep in ['S03E02','S03E10']:(root/f'post/managed-{ep}/progress.json').write_text(json.dumps(dict(active_episode='S03E11',stage='E11_PROCESSING')))
        (root/'.kwjd/queued-master-storage.json').write_text(json.dumps(dict(episodes={'S03E10':{},'S03E11':dict(state='ENHANCING')})))
        return root

    def test_busy_sole_worker_is_checkpointed_without_mutation(self):
        with tempfile.TemporaryDirectory() as d:
            root=self.fixture(d);before=(root/'post/managed-S03E02/progress.json').read_bytes()
            with patch.object(m,'delivery_step',side_effect=ValueError('Worker is active; cleanup refused')):
                result=m.step(root,'S03E10')
            self.assertEqual(result['stage'],'WAIT_SOLE_WORKER_IDLE_QUEUE_LOCK')
            self.assertEqual((root/'post/managed-S03E02/progress.json').read_bytes(),before)

    def test_success_updates_only_delivered_episode_preserving_active_scope(self):
        with tempfile.TemporaryDirectory() as d:
            root=self.fixture(d)
            with patch.object(m,'delivery_step',return_value=dict(stage='DELIVERED_AND_GENERATED_ARTIFACTS_CLEANED')):m.step(root,'S03E10')
            v=json.loads((root/'post/managed-S03E02/progress.json').read_text());self.assertEqual(v['active_episode'],'S03E11');self.assertEqual(v['stage'],'E11_PROCESSING');self.assertTrue(v['ninth_episode_cloud_cleaned'])
            v=json.loads((root/'.kwjd/queued-master-storage.json').read_text());self.assertEqual(v['episodes']['S03E11']['state'],'ENHANCING');self.assertTrue(v['episodes']['S03E10']['cloud_generated_media_cleaned'])

    def test_mismatch_errors_are_not_treated_as_retryable_waits(self):
        with tempfile.TemporaryDirectory() as d:
            root=self.fixture(d)
            with patch.object(m,'delivery_step',side_effect=ValueError('SHA mismatch')):
                with self.assertRaisesRegex(ValueError,'SHA mismatch'):m.step(root,'S03E10')
            self.assertEqual(json.loads((root/'post/reports/S03E10.delivery-cleanup-status.json').read_text())['state'],'NEEDS_ATTENTION')

    def test_explicit_hold_or_missing_receipt_never_marks_delivered(self):
        for stage in ['WAIT_MEDIA_DEPENDENCY_HOLD','WAIT_DELIVERY','WAIT_WINDOWS_CLEANUP']:
            with self.subTest(stage=stage),tempfile.TemporaryDirectory() as d:
                root=self.fixture(d)
                with patch.object(m,'delivery_step',return_value=dict(stage=stage)):self.assertEqual(m.step(root,'S03E10')['stage'],stage)
                self.assertNotIn('cloud_generated_media_cleaned',json.loads((root/'.kwjd/queued-master-storage.json').read_text())['episodes']['S03E10'])
