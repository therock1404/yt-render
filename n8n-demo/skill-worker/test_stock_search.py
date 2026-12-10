import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import stock_search


class StockSearchTest(unittest.TestCase):
    def test_refill_builds_valid_requests_and_skips_known_or_invalid(self):
        with tempfile.TemporaryDirectory() as d:
            channel = Path(d) / 'kenh'
            work = channel / 'projects/Video04/working/automation/x'
            work.mkdir(parents=True)
            stock = channel / 'assets/reusable_backgrounds/stock'
            stock.mkdir(parents=True)
            (stock / 'stock_catalog.json').write_text(json.dumps({'clips': [
                {'file': 'pexels_111.mp4', 'source_url': 'https://www.pexels.com/video/rain-111/', 'tags': ['rain']}]}))
            context = {'project': str(channel / 'projects/Video04'), 'work': str(work), 'channel_dir': str(channel)}
            answer = {'status': 'completed', 'message': '', 'issues': [], 'clips': [
                {'source_url': 'https://www.pexels.com/video/rain-111/', 'creator': 'A', 'tags': ['rain']},
                {'source_url': 'https://www.pexels.com/video/old-woman-cooking-222/', 'creator': 'B', 'tags': ['Kitchen', 'cooking']},
                {'source_url': 'https://example.com/video/333/', 'creator': 'C', 'tags': ['x']},
                {'source_url': 'https://www.pexels.com/video/window-444/', 'creator': '', 'tags': ['window']},
            ]}
            prompts = []
            report = {'scenes': [{'scene': 1, 'relevant': 0, 'keywords': ['kitchen']}], 'missing_themes': ['kitchen']}
            plan = {'scene_beats': [{'summary': 'Bà nấu ăn', 'stock_keywords': ['kitchen']}]}
            with mock.patch('channel_stock.download_requests', return_value=[{'id': '222', 'status': 'downloaded'}]) as dl:
                added = stock_search.refill(context, report, plan, lambda p, s: prompts.append(p) or answer, None)
            self.assertEqual(added, 1)
            dl.assert_called_once()
            requests = json.loads((work / 'stock_requests.json').read_text(encoding='utf-8'))['clips']
            self.assertEqual([r['id'] for r in requests], ['222'])
            self.assertEqual(requests[0]['tags'], ['kitchen', 'cooking'])
            self.assertEqual(requests[0]['license_url'], 'https://www.pexels.com/license/')
            self.assertIn('111', prompts[0])
            self.assertIn('kitchen', prompts[0])

    def test_pexels_id_accepts_locale_and_rejects_others(self):
        self.assertEqual(stock_search._pexels_id('https://www.pexels.com/vi-vn/video/a-b-12345/'), '12345')
        self.assertIsNone(stock_search._pexels_id('https://www.pexels.com/photo/a-12345/'))


if __name__ == '__main__':
    unittest.main()
