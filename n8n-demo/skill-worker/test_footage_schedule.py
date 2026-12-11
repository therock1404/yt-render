import tempfile
import unittest
from pathlib import Path
from unittest import mock

import footage_coverage
import footage_select


def clips(count):
    return [{'uri': f'library://{i}.mp4', 'duration': 40.0, 'tags': ['rain']} for i in range(count)]


PLAN = {'scene_beats': [{'start': 0, 'end': 600, 'summary': '', 'stock_keywords': ['rain']}]}


class Scheduling(unittest.TestCase):
    def select(self, count):
        full = mock.Mock(side_effect=footage_coverage.make_segments)
        with tempfile.TemporaryDirectory() as work, mock.patch.object(footage_coverage, 'make_segments', full):
            try:
                return footage_select.select({'work': work}, PLAN, clips(count)), full
            except ValueError:
                return None, full

    def test_alternative_schedules_are_not_tried_while_clips_can_be_added(self):
        report, full = self.select(30)
        self.assertTrue(report['feasible'])
        self.assertEqual(full.call_count, 0)

    def test_alternative_schedules_are_tried_once_before_reporting_a_shortage(self):
        report, full = self.select(2)
        self.assertIsNone(report)
        self.assertEqual(full.call_count, 1)


if __name__ == '__main__':
    unittest.main()
