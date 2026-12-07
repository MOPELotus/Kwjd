import json
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from subtitle_review_scope import require_episode,review_policy

class ScopeTests(unittest.TestCase):
    def test_legacy_does_not_expand(self):
        with tempfile.TemporaryDirectory() as directory:
            require_episode(directory,'S03E14')
            with self.assertRaises(ValueError):require_episode(directory,'S03E20')
    def test_independent_story_cannot_review_jigong(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/'.kwjd';p.mkdir();marker=p/'subtitle-review-project.json'
            marker.write_text(json.dumps(dict(project='wutou-s03',episodes=['S03E20','S03E21'])))
            require_episode(directory,'S03E20');require_episode(directory,'S03E21')
            with self.assertRaises(ValueError):require_episode(directory,'S03E14')
            self.assertEqual(review_policy(directory)['policy'],'focused-v1')
            marker.write_text(json.dumps(dict(project='wutou-s03',episodes=['S03E20','S03E22'])))
            with self.assertRaises(ValueError):require_episode(directory,'S03E22')
