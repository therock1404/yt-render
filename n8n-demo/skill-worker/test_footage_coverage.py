import random
import unittest
import tempfile
import json
from pathlib import Path
from footage_coverage import assess, make_segments, inventory


class CoverageTests(unittest.TestCase):
    def test_shared_clips_remain_available_for_later_narrow_pool(self):
        durations = dict(zip('abcdefghij', [20, 30, 30, 20, 30, 30, 30, 25, 20, 25]))
        scenes = [{'start': 0, 'end': 240, 'files': list('dchajgfi')},
                  {'start': 240, 'end': 420, 'files': list('chajd')},
                  {'start': 420, 'end': 660, 'files': list('cejagh')}]
        segments = make_segments(scenes, durations, 660, random.Random(13))
        position, previous, ends, used, per_scene = 0, None, {}, {}, {}
        for name, _, seconds in segments:
            index = next(i for i, scene in enumerate(scenes) if scene['start'] <= position < scene['end'])
            self.assertNotEqual(name, previous)
            self.assertGreaterEqual(position - ends.get(name, -100000), 90)
            used[name] = used.get(name, 0) + 1
            per_scene[index, name] = per_scene.get((index, name), 0) + 1
            self.assertLessEqual(used[name], 6)
            self.assertLessEqual(per_scene[index, name], 3)
            position += seconds
            ends[name], previous = position, name
        self.assertEqual(position, 660)

    def test_nested_stock_catalog_requires_per_file_source_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stock = root / 'kênh 1/assets/reusable_backgrounds/pexels'
            stock.mkdir(parents=True)
            (stock / 'usable.mp4').write_bytes(b'fixture')
            (stock / 'unknown.mp4').write_bytes(b'fixture')
            (stock / 'SOURCES.md').write_text('## usable.mp4\nCreator: fixture\nhttps://www.pexels.com/video/123/\n', encoding='utf-8')
            work = root / 'work'
            work.mkdir()
            catalog = json.loads(inventory({'work': str(work)}, root).read_text(encoding='utf-8'))
            self.assertEqual(catalog['count'], 1)
            self.assertTrue(catalog['clips'][0]['path'].endswith('usable.mp4'))

    def test_first_narrow_batch_reports_specific_gap(self):
        scenes = [{'start': 0, 'end': 4000, 'summary': 'Family and business', 'files': ['nail.mp4']}]
        report = assess(scenes, {'nail.mp4': 15})
        self.assertFalse(report['sufficient'])
        self.assertGreater(report['gaps'][0]['additional_unique_seconds'], 1000)

    def test_relevant_pool_can_cover_without_all_unique_runtime(self):
        durations = {f'{i}.mp4': 20 for i in range(8)}
        scenes = [{'start': 0, 'end': 400, 'files': list(durations)}]
        self.assertTrue(assess(scenes, durations)['sufficient'])
        segments = make_segments(scenes, durations, 400, random.Random(13))
        self.assertEqual(sum(s[2] for s in segments), 400)
        ends, counts, position, last = {}, {}, 0, None
        for name, _, seconds in segments:
            self.assertNotEqual(name, last)
            if name in ends:
                self.assertGreaterEqual(position - ends[name], 90)
            counts[name] = counts.get(name, 0) + 1
            self.assertLessEqual(counts[name], 3)
            position += seconds
            ends[name], last = position, name

    def test_scheduler_does_not_hide_exhaustion_with_infinite_repeats(self):
        with self.assertRaisesRegex(ValueError, 'more varied footage'):
            make_segments([{'start': 0, 'end': 400, 'files': ['one.mp4']}], {'one.mp4': 20}, 400, random.Random(1))
