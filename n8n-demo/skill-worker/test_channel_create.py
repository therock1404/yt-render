import tempfile
import unittest
from pathlib import Path
from unittest import mock

import channel_create as cc

META = {'source_title': 'Life Stories', 'source_channel_id': 'UC' + 'a' * 22, 'source_handle': '@LifeStories',
        'about': 'Stories', 'recent_titles': ['a', 'b']}


def ask_ok(prompt, schema, answer, log):
    answer.write_text('{"title": "Chuyện Nhà Mình", "description": "Mô tả kênh."}', encoding='utf-8')


def ask_fail(prompt, schema, answer, log):
    raise RuntimeError('quota')


class ChannelCreateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / 'kênh 12').mkdir()
        self.patches = [mock.patch.object(cc, 'CHANNELS', root), mock.patch.object(cc, 'WORK', root / 'work'),
                        mock.patch.object(cc, 'existing_names', lambda: ['Chuyện Nhà Mình']),
                        mock.patch('channel_registry.load', lambda: ({'channels': [{'slot': 3, 'name': 'x'}]}, 'v'))]
        for patch in self.patches:
            patch.start()
        self.root = root
        cc.RECENT.clear()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()
        self.tmp.cleanup()

    def test_normalize(self):
        self.assertEqual(cc.normalize('@abc_def'), ('https://www.youtube.com/@abc_def', '@abc_def'))
        self.assertEqual(cc.normalize('youtube.com/@abc/videos')[0], 'https://www.youtube.com/@abc')
        self.assertEqual(cc.normalize('https://www.youtube.com/channel/UC' + 'x' * 22)[1], '')
        encoded = 'https://www.youtube.com/@Tu%E1%BB%95iGi%C3%A0T%E1%BB%B1Ch%E1%BB%A7-y7p'
        self.assertEqual(cc.normalize(encoded)[1], '@TuổiGiàTựChủ-y7p')
        self.assertEqual(cc.normalize('@Tu%E1%BB%95iGi%C3%A0')[1], '@TuổiGià')
        for bad in ('', 'hello world', 'https://example.com/@abc', 'https://www.youtube.com/watch?v=abcdefghijk'):
            with self.assertRaises(cc.InvalidSource):
                cc.normalize(bad)

    def test_valid_line_creates_next_slot_and_folders_even_if_duplicate(self):
        first = cc.create('@LifeStories', fetch=lambda u: META, ask=ask_ok)
        second = cc.create('@LifeStories', fetch=lambda u: META, ask=ask_ok)
        self.assertEqual(first['row']['channel_slot'], 'kênh 13')
        self.assertEqual(second['row']['channel_slot'], 'kênh 14')
        self.assertTrue((self.root / 'kênh 14/assets/source_library').is_dir())
        self.assertNotEqual(first['row']['channel_name'], second['row']['channel_name'])

    def test_missing_channel_is_invalid_and_creates_nothing(self):
        def gone(url):
            raise cc.InvalidSource('gone')
        result = cc.create('@Nobody', fetch=gone, ask=ask_ok)
        self.assertEqual(result['status'], 'invalid')
        self.assertFalse((self.root / 'kênh 13').exists())

    def test_transient_error_and_ai_failure_still_create(self):
        def flaky(url):
            raise RuntimeError('timeout')
        result = cc.create('@LifeStories', fetch=flaky, ask=ask_fail)
        self.assertEqual(result['status'], 'ready')
        self.assertEqual(result['row']['source_channel_id'], '')
        self.assertEqual(result['row']['channel_name'], 'LifeStories')
        self.assertEqual(len(result['notes']), 2)

    def test_release_only_removes_empty_skeleton(self):
        row = cc.create('@LifeStories', fetch=lambda u: META, ask=ask_ok)['row']
        folder = Path(row['folder_path'])
        (folder / 'projects/keep.txt').write_text('x')
        with self.assertRaises(ValueError):
            cc.release(folder)
        (folder / 'projects/keep.txt').unlink()
        cc.release(folder)
        self.assertFalse(folder.exists())


if __name__ == '__main__':
    unittest.main()
