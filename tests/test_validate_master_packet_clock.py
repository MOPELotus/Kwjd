import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from validate_master import packet_clock_check


class MasterPacketClockTests(unittest.TestCase):
    def test_complete_reordered_group_is_accepted(self):
        video = {'time_base': '1/12800', 'nb_frames': '4'}
        result = packet_clock_check(video, [{'pts': x} for x in [0, 1536, 512, 1024]])
        self.assertEqual(result['packets'], 4)

    def test_truncated_reorder_group_fails_despite_nominal_fps(self):
        video = {'time_base': '1/12800', 'nb_frames': '4'}
        with self.assertRaisesRegex(ValueError, 'Non-CFR packet PTS'):
            packet_clock_check(video, [{'pts': x} for x in [0, 512, 1024, 2560]])

    def test_duplicate_pts_and_nonzero_start_are_rejected(self):
        for pts in ([0, 512, 512], [512, 1024]):
            with self.subTest(pts=pts), self.assertRaises(ValueError):
                packet_clock_check({'time_base': '1/12800'}, [{'pts': x} for x in pts])


if __name__ == '__main__':
    unittest.main()
