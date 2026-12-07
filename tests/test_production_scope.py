import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from production_scope import bound_project,validate_root,worker_root,REPO
from run_fixed_post import select_project,serial_gate,WaitInput
from jigong_quality import master_identity


class IndependentProductionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);(self.root/'.kwjd').mkdir()
        self.profile=REPO/'config/projects/wutou-s03.json'
        self.marker=self.root/'.kwjd/production-project.json'
        self.marker.write_text(json.dumps(dict(schema_version=1,project_id='kwjd-wutou-s03',
            profile='config/projects/wutou-s03.json')))

    def test_disjoint_story_selection_preserves_jigong_and_rejects_unknown(self):
        self.assertEqual(select_project(REPO,'S03E02').name,'jigong-s03.json')
        self.assertEqual(select_project(REPO,'S03E20'),self.profile)
        self.assertEqual(select_project(REPO,'S03E21'),self.profile)
        with self.assertRaisesRegex(ValueError,'admitted'):select_project(REPO,'S03E19')

    def test_worker_requires_exact_private_root_binding(self):
        with patch.dict(os.environ,{'KWJD_DATA_ROOT':str(self.root)}):
            self.assertEqual(worker_root(self.profile),self.root)
        self.marker.unlink()
        with self.assertRaisesRegex(ValueError,'explicitly bound'):validate_root(self.root,self.profile)

    def test_profile_or_story_mismatch_cannot_attach_to_root(self):
        data=json.loads(self.marker.read_text());data['project_id']='kwjd-jigong-s03'
        self.marker.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError,'identity'):bound_project(self.root)

    def test_independent_first_chapter_does_not_require_e19_but_second_requires_real_e20_qc(self):
        (self.root/'post/jobs').mkdir(parents=True)
        serial_gate(self.root,'S03E20')
        with self.assertRaisesRegex(WaitInput,'finish first'):serial_gate(self.root,'S03E21')
        (self.root/'post/jobs/S03E20.json').write_text(json.dumps(dict(state='READY')))
        with patch('jigong_quality.verify_quality',side_effect=ValueError('actual QC absent')):
            with self.assertRaisesRegex(ValueError,'actual QC absent'):serial_gate(self.root,'S03E21')

    def test_new_story_quality_needs_actual_native25_receipt_and_rejects_jigong(self):
        path=self.root/'post/handoffs/S03E20.master-received.json';path.parent.mkdir(parents=True)
        data=dict(episode='S03E20',transfer_verified=True,sha256='a'*64,bytes=100,master_frame_rate='25/1')
        path.write_text(json.dumps(data));self.assertEqual(master_identity(self.root,'S03E20'),'a'*64)
        data['master_frame_rate']='30/1';path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError,'native25'):master_identity(self.root,'S03E20')
        with self.assertRaisesRegex(ValueError,'outside'):master_identity(self.root,'S03E02')

if __name__=='__main__':unittest.main()
