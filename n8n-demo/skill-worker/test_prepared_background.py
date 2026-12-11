import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import media
import prepared_background


class PreparedClips(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__('shutil').rmtree(self.folder))

    def mixer(self):
        class VideoMixer:
            def _build_random_background(self, *args):
                return 'segmented'
        return types.SimpleNamespace(VideoMixer=VideoMixer, video_encode_args=lambda **kw: [], nvenc_available=lambda: False)

    def run_with(self, options, result):
        path = self.folder / 'options.json'
        path.write_text(options, encoding='utf-8')
        mixer = self.mixer()
        with mock.patch.object(media, 'RENDER_OPTIONS', path), mock.patch.object(prepared_background, 'build', **result):
            return media.mix_with_options(mixer, lambda: mixer.VideoMixer()._build_random_background(), self.folder)

    def test_off_unless_enabled(self):
        self.assertEqual(self.run_with('{}', {'return_value': 'prepared'}), 'segmented')

    def test_enabled(self):
        self.assertEqual(self.run_with('{"prepared_clips": true}', {'return_value': 'prepared'}), 'prepared')

    def test_failure_builds_segment_by_segment(self):
        self.assertEqual(self.run_with('{"prepared_clips": true}', {'side_effect': RuntimeError('bad clip')}), 'segmented')


if __name__ == '__main__':
    unittest.main()
