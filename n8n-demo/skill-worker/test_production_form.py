import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import history_store
import production_form as form
import source_fetch

FIELDS = ['channel_key', 'channel_slot', 'channel_name', 'source_channel', 'source_handle', 'video_id', 'video_title',
          'video_url', 'upload_date', 'duration_seconds', 'downloaded_at', 'video_path', 'file_size_bytes', 'sha256',
          'source_status', 'download_status', 'rights_status', 'processing_status', 'notes']


def catalog_of(*ids):
    return lambda source: [{'id': i, 'title': 'T ' + i} for i in ids]


def detail_of(**overrides):
    def fetch(vid):
        info = {'title': 'Title ' + vid, 'duration': 600, 'is_live': False, 'availability': 'public'}
        info.update(overrides.get(vid, {}))
        return info
    return fetch


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.channel = self.base / 'channel'
        self.library = self.channel / 'assets/source_library/approved'
        self.library.mkdir(parents=True)
        self.history = self.base / 'history.csv'
        self.rows = []
        self.selected = {'channel_key': 'kenh-2', 'folder_path': str(self.channel), 'slot': 2, 'name': 'Kênh 2',
                         'source_url': 'https://www.youtube.com/@approved', 'source_handle': '@approved'}
        self.addCleanup(patch.stopall)
        patch.object(history_store, 'HISTORY', self.history).start()
        patch.object(source_fetch.channel_registry, 'resolve', return_value=self.selected).start()
        self.write()

    def write(self):
        with self.history.open('w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(self.rows)

    def add_row(self, vid, status, file=True, key='kenh-2'):
        path = self.library / f'{vid}__t.mp4'
        if file:
            path.write_bytes(b'x')
        self.rows.append({'channel_key': key, 'video_id': vid, 'video_path': str(path), 'processing_status': status,
                          'download_status': 'downloaded', 'rights_status': 'user-confirmed'})
        self.write()
        return path

    def plan(self, count, reserved=(), ids=(), **detail):
        return source_fetch.plan('kenh-2', count, reserved, fetch_catalog=catalog_of(*ids), fetch_detail=detail_of(**detail))

    def test_new_videos_newest_first_without_length_limit(self):
        picks = self.plan(2, ids=('aaaaaaaaaa1', 'aaaaaaaaaa2', 'aaaaaaaaaa3'), aaaaaaaaaa1={'duration': 90})
        self.assertEqual([p['video_id'] for p in picks], ['aaaaaaaaaa1', 'aaaaaaaaaa2'])  # a 90 s video is fine
        self.assertTrue(all(p['origin'] == 'new' for p in picks))
        self.assertEqual(picks[0]['path'].parent.name, 'approved')

    def test_known_reserved_live_and_unavailable_are_skipped(self):
        self.add_row('aaaaaaaaaa1', 'rendered_and_qc_passed', file=False)
        reserved = str(self.library / 'aaaaaaaaaa2__Title_aaaaaaaaaa2.mp4')
        picks = self.plan(1, [reserved], ids=('aaaaaaaaaa1', 'aaaaaaaaaa2', 'aaaaaaaaaa3', 'aaaaaaaaaa4', 'aaaaaaaaaa5'),
                          aaaaaaaaaa3={'is_live': True}, aaaaaaaaaa4={'availability': 'needs_auth'})
        self.assertEqual(picks[0]['video_id'], 'aaaaaaaaaa5')

    def test_downloaded_unrendered_sources_are_used_first(self):
        old = self.add_row('bbbbbbbbbb1', 'not rendered')
        self.add_row('bbbbbbbbbb2', 'rendered_and_qc_passed')
        picks = self.plan(2, ids=('aaaaaaaaaa1',))
        self.assertEqual([p['origin'] for p in picks], ['library', 'new'])
        self.assertEqual(picks[0]['path'], old.resolve())

    def test_same_source_for_another_channel_is_not_blocked(self):
        self.add_row('aaaaaaaaaa1', 'rendered_and_qc_passed', file=False, key='kenh-1')
        self.assertEqual(self.plan(1, ids=('aaaaaaaaaa1',))[0]['video_id'], 'aaaaaaaaaa1')

    def test_nothing_found_raises(self):
        with self.assertRaises(ValueError):
            self.plan(1, ids=())

    def test_plan_batch_reserves_across_channels_and_validates_input(self):
        with patch.object(source_fetch, 'plan', side_effect=lambda key, n, taken: [
                {'path': Path(f'C:/x/{key}_{i}.mp4')} for i in range(n)]):
            jobs = form.plan_batch(['kenh-2', 'kenh-3'], '2')
        self.assertEqual(len(jobs), 4)
        self.assertTrue(all(j['request_source'] == 'form' for j in jobs))
        for keys, count in ((['kenh-2', 'kenh-2'], 1), ([], 1), (['kenh-2'], 11), (['kenh-2'], None)):
            with self.assertRaises(ValueError):
                form.plan_batch(keys, count)

    def test_episodes_are_assigned_automatically_and_never_reused(self):
        (self.channel / 'projects/Video03').mkdir(parents=True)
        patch.object(form, 'STATE', self.base / 'no-state').start()
        patch.object(form.channel_registry, 'resolve', return_value=self.selected).start()
        queue = [{'status': 'succeeded', 'request': {'channel_key': 'kenh-2', 'episode': 'Video07', 'source_file': 'x'}}]
        jobs = form.assign_episodes([{'channel_key': 'kenh-2', 'source_file': 'a'}, {'channel_key': 'kenh-2', 'source_file': 'b'}], queue)
        self.assertEqual([j['episode'] for j in jobs], ['Video08', 'Video09'])
        (self.channel / 'projects/Video03').rmdir()
        self.assertEqual(form.assign_episodes([{'channel_key': 'kenh-2', 'source_file': 'y'}], queue)[0]['episode'], 'Video08')
        failed = queue + [{'status': 'failed', 'request': {'channel_key': 'kenh-2', 'episode': 'Video08', 'source_file': 'Y', 'revision': '1'}}]
        job = form.assign_episodes([{'channel_key': 'kenh-2', 'source_file': 'y'}], failed)[0]
        self.assertEqual((job['episode'], job['revision']), ('Video08', '2'))


if __name__ == '__main__':
    unittest.main()
