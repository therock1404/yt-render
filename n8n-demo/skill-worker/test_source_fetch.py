import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import source_fetch as sf


class FakeQueue:
    def __init__(self, request):
        self.lock = threading.RLock()
        self.job = {'ticket_id': 't1', 'status': 'admitted', 'request': request}
        self.data = {'jobs': [self.job], 'active': ['t1']}
        self.failed = None

    def save(self):
        pass

    def active_job(self, ticket=None):
        return self.job if ticket in (None, 't1') else None

    def fail(self, ticket, error):
        self.failed = error
        self.job['status'] = 'failed'


class FetchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.channel = Path(self.tmp.name) / 'kênh 9'
        self.path = sf.library_path(self.channel, '@src', 'abcdefghijk', 'Một tiêu đề')
        self.path.parent.mkdir(parents=True)
        self.request = {'channel_key': 'kenh-9', 'source_file': str(self.path)}
        self.selected = {'channel_key': 'kenh-9', 'folder_path': str(self.channel), 'slot': 9, 'name': 'K9', 'source_handle': '@src'}
        self.addCleanup(patch.stopall)
        patch.object(sf.channel_registry, 'resolve', return_value=self.selected).start()
        self.rows = []
        patch.object(sf.history_store, 'append', side_effect=self.rows.append).start()
        patch.object(sf.history_store, 'archive_add').start()
        patch.object(sf, 'detail', return_value={'title': 'Một tiêu đề', 'duration': 600, 'channel': 'Src', 'upload_date': '20261201', 'description': 'Mô tả gốc'}).start()
        patch.object(sf, 'download_thumbnail', side_effect=lambda vid, target: Path(target).write_bytes(b'j' * 6000) or True).start()

    def run_fetch(self, command):
        queue = FakeQueue(self.request)
        fetch = sf.SourceFetch(queue)
        fetch.command = command
        fetch.start('t1')
        deadline = time.time() + 10
        while not fetch.status('t1')['terminal'] and time.time() < deadline:
            time.sleep(0.05)
        return queue, fetch.status('t1')

    def test_downloads_video_thumbnail_and_records_history(self):
        def command(arguments, timeout):
            self.path.write_bytes(b'v' * 1_200_000)
        queue, status = self.run_fetch(command)
        self.assertEqual(status['status'], 'succeeded', status)
        self.assertTrue(status['thumbnail_ok'])
        self.assertTrue(sf.thumbnail_of(self.path).is_file())
        self.assertEqual(queue.job['status'], 'admitted')
        self.assertIn('user-confirmed', self.rows[0]['rights_status'])
        self.assertEqual(self.rows[0]['video_id'], 'abcdefghijk')

    def test_saves_source_title_and_description_for_new_download(self):
        def command(arguments, timeout):
            self.path.write_bytes(b'v' * 1_200_000)
        self.run_fetch(command)
        text = sf.info_of(self.path).read_text(encoding='utf-8')
        self.assertIn('Một tiêu đề', text)
        self.assertIn('Mô tả gốc', text)
        self.assertIn('watch?v=abcdefghijk', text)

    def test_backfills_title_and_description_for_existing_library_source(self):
        self.path.write_bytes(b'v' * 1_200_000)
        queue, status = self.run_fetch(lambda a, t: None)
        self.assertEqual(status['status'], 'succeeded', status)
        self.assertIn('Mô tả gốc', sf.info_of(self.path).read_text(encoding='utf-8'))

    def test_missing_remote_metadata_does_not_block_existing_source(self):
        self.path.write_bytes(b'v' * 1_200_000)
        sf.detail.side_effect = RuntimeError('removed from YouTube')
        queue, status = self.run_fetch(lambda a, t: None)
        self.assertEqual(status['status'], 'succeeded', status)
        self.assertFalse(sf.info_of(self.path).exists())

    def test_failure_marks_ticket_failed(self):
        def command(arguments, timeout):
            raise RuntimeError('boom')
        queue, status = self.run_fetch(command)
        self.assertEqual(status['status'], 'failed')
        self.assertIn('boom', queue.failed)

    def test_existing_library_source_is_not_downloaded_again(self):
        self.path.write_bytes(b'v' * 1_200_000)
        calls = []
        queue, status = self.run_fetch(lambda a, t: calls.append(a))
        self.assertEqual(status['status'], 'succeeded', status)
        self.assertEqual(calls, [])
        self.assertEqual(self.rows, [])  # history row already exists for library sources

    def test_source_outside_library_is_rejected(self):
        self.request['source_file'] = str(Path(self.tmp.name) / 'elsewhere' / 'abcdefghijk__x.mp4')
        queue, status = self.run_fetch(lambda a, t: None)
        self.assertEqual(status['status'], 'failed')


if __name__ == '__main__':
    unittest.main()
