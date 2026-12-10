import json
import tempfile
import unittest
import io
import urllib.error
from unittest.mock import patch
from pathlib import Path

from channel_stock import promote_episode, load, root_for, validate_request, record_selection
from media import resolve_stock
from channel_stock import download_requests, expand_peer_pools, save


class ChannelStockTests(unittest.TestCase):
    def test_known_qc_rejected_master_is_not_downloaded_or_reused_automatically(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory) / 'work'
            work.mkdir()
            context = {'channel_dir': str(Path(directory) / 'channel'), 'work': str(work)}
            item = {'provider': 'pexels', 'id': '123', 'source_url': 'https://www.pexels.com/video/example-123/',
                    'creator': 'Creator', 'license_url': 'https://www.pexels.com/license/', 'license_checked_at': '2026-12-05'}
            (work / 'stock_requests.json').write_text(json.dumps({'clips': [item]}))
            save(root_for(context), {'clips': [{'file': 'pexels_123.mp4', 'creator': 'Creator',
                 'source_url': item['source_url'], 'evidence': 'proof.json', 'auto_select': False,
                 'review_note': 'Requires trim review after visual QC'}]})
            with patch('channel_stock.urllib.request.urlopen') as network:
                report = download_requests(context, lambda path: {})
            network.assert_not_called()
            self.assertEqual(report[0]['status'], 'unavailable')
            self.assertIn('trim review', report[0]['error'])

    def test_pool_expansion_keeps_exact_existing_tag_groups(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory) / 'work'
            work.mkdir()
            context = {'channel_dir': str(Path(directory) / 'channel'), 'work': str(work)}
            catalog = {'clips': [dict(file=name + '.mp4', duration_seconds=20, tags=tags,
                                      evidence='proof.json', creator='Creator', source_url='https://www.pexels.com/video/123/')
                                  for name, tags in [('chosen', ['budget', 'couple']), ('peer', ['couple', 'budget']),
                                                     ('different', ['budget', 'warehouse']), ('unknown', [])]]}
            save(root_for(context), catalog)
            plan = work / 'scene_plan.json'
            plan.write_text(json.dumps({'scenes': [{'files': ['library://chosen.mp4']}]}))
            self.assertEqual(expand_peer_pools(context), 1)
            self.assertEqual(json.loads(plan.read_text())['scenes'][0]['files'],
                             ['library://chosen.mp4', 'library://peer.mp4'])

    def test_html_403_does_not_reject_working_official_media_download(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            work = root / 'work'
            work.mkdir()
            item = {'provider': 'pexels', 'id': '123', 'source_url': 'https://www.pexels.com/video/example-123/',
                    'creator': 'Verified creator', 'license_url': 'https://www.pexels.com/license/', 'license_checked_at': '2026-12-05'}
            (work / 'stock_requests.json').write_text(json.dumps({'clips': [item]}))
            context = {'channel_dir': str(root / 'channel'), 'work': str(work)}
            blocked = urllib.error.HTTPError(item['source_url'], 403, 'Forbidden', {}, None)
            with patch('channel_stock.urllib.request.urlopen', side_effect=[blocked, io.BytesIO(b'fixture video')]):
                result = download_requests(context, lambda path: {'format': {'duration': '20'}, 'streams': [{'codec_type': 'video'}]})
            self.assertEqual(result[0]['status'], 'downloaded')
            evidence = root_for(context) / 'provenance/pexels_123.json'
            self.assertIn('403', json.loads(evidence.read_text())['page_verification'])

    def test_promote_is_deduplicated_and_keeps_legacy_references(self):
        with tempfile.TemporaryDirectory() as directory:
            channel = Path(directory) / 'channel'
            project = channel / 'projects/Video01'
            footage, work = project / 'footage', project / 'working'
            footage.mkdir(parents=True)
            work.mkdir()
            original = footage / 'pexels_123.mp4'
            original.write_bytes(b'unchanged source')
            (footage / 'SOURCES.md').write_text('| pexels_123.mp4 | Creator | https://www.pexels.com/video/123/ |\n', encoding='utf-8')
            context = {'channel_dir': str(channel), 'project': str(project), 'footage': str(footage), 'work': str(work)}
            probe = lambda path: {'format': {'duration': '12'}}
            self.assertEqual(promote_episode(context, probe)['imported'], 1)
            self.assertEqual(promote_episode(context, probe)['imported'], 0)
            root = root_for(context)
            self.assertEqual(len(load(root)['clips']), 1)
            self.assertEqual(original.read_bytes(), b'unchanged source')
            self.assertEqual(resolve_stock(context, 'library://pexels_123.mp4').read_bytes(), original.read_bytes())
            self.assertEqual(resolve_stock(context, 'pexels_123.mp4'), original.resolve())
            with self.assertRaises(ValueError):
                resolve_stock(context, 'library://../../outside.mp4')
            (work / 'scene_plan.json').write_text(json.dumps({'scenes': [{'files': ['library://pexels_123.mp4']}]}), encoding='utf-8')
            record_selection(context)
            self.assertTrue((footage / 'SELECTED_STOCK.md').is_file())
            self.assertTrue((root / 'pexels_123.mp4').is_file())

    def test_download_requests_require_matching_verified_provider_metadata(self):
        item = {'provider': 'pexels', 'id': '123', 'source_url': 'https://www.pexels.com/video/example-123/',
                'creator': 'Creator', 'license_url': 'https://www.pexels.com/license/', 'license_checked_at': '2026-12-04'}
        self.assertEqual(validate_request(item), '123')
        for change in ({'source_url': 'https://elsewhere.test/123'}, {'id': '../123'}, {'creator': ''}, {'license_url': ''}):
            with self.assertRaises(ValueError):
                validate_request({**item, **change})
