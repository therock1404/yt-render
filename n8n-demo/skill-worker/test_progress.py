import json
import tempfile
import unittest
from pathlib import Path
from progress import summarize


class ProgressTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.work = Path(self.temp.name)
        self.footage = self.work / 'footage'
        self.footage.mkdir()
        self.run = {'work': str(self.work), 'footage': str(self.footage), 'source_duration': 3660.5}

    def tearDown(self):
        self.temp.cleanup()

    def test_transcription_percent_is_scoped_and_chunk_count_is_real(self):
        (self.work / 'transcription_progress.json').write_text(json.dumps({'done_chunks': 4}))
        (self.work / 'analyze.log').write_text('Đang nghe Khúc 5/13', encoding='utf-8')
        result = summarize(self.run, 'analyze', {'status': 'running'})
        self.assertEqual(result['transcription_chunk_current'], 5)
        self.assertEqual(result['transcription_chunks_completed'], 4)
        self.assertEqual(result['transcription_chunks_total'], 13)
        self.assertEqual(result['percent'], 32.8)
        self.assertEqual(result['percent_scope'], 'transcription')

    def test_partial_download_is_not_a_ready_clip(self):
        for name in ('one.mp4', 'two.part.mp4'):
            (self.footage / name).write_bytes(b'fixture')
        result = summarize(self.run, 'footage', {'status': 'running'})
        self.assertEqual(result['clips_available'], 1)
        self.assertIsNone(result['percent'])

    def test_render_percent_does_not_mean_episode_finished(self):
        (self.work / 'render_progress.json').write_text(json.dumps({'percent': 47, 'message': 'render'}))
        result = summarize(self.run, 'produce', {'status': 'running'})
        self.assertEqual(result['percent'], 47)
        self.assertEqual(result['percent_scope'], 'video_render')
        self.assertFalse(result['video_ready'])

    def test_stop_reason_remains_visible(self):
        result = summarize(self.run, 'qc', {'status': 'interrupted', 'error': 'Stopped by user'})
        self.assertEqual(result['phase'], 'stopped')
        self.assertEqual(result['message'], 'Stopped by user')


if __name__ == '__main__':
    unittest.main()
