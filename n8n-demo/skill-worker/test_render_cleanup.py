import tempfile
import unittest
from pathlib import Path

import server


class DropRenderFiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.work = self.root / 'work'
        (self.work / 'render/cache').mkdir(parents=True)
        (self.work / 'render/cache/base.mp4').write_bytes(b'c' * 100)
        (self.work / 'anchor.wav').write_bytes(b'w' * 10)
        (self.work / 'content_plan.json').write_text('{}')
        self.source = self.work / 'final_candidate.mp4'
        self.source.write_bytes(b'v' * 50)
        self.copy = self.root / 'Kenh_Video01.mp4'

    def test_removes_rebuildable_files_and_keeps_delivery_and_analysis(self):
        self.copy.write_bytes(b'v' * 50)
        self.assertEqual(server.drop_render_files(self.work, self.source, self.copy), 160)
        self.assertTrue(self.copy.is_file())
        self.assertEqual([p.name for p in self.work.iterdir()], ['content_plan.json'])

    def test_keeps_candidate_that_differs_from_delivery(self):
        self.copy.write_bytes(b'x' * 50)
        server.drop_render_files(self.work, self.source, self.copy)
        self.assertTrue(self.source.is_file())

    def test_does_nothing_without_a_delivered_video(self):
        self.assertEqual(server.drop_render_files(self.work, self.source, self.copy), 0)
        self.assertTrue((self.work / 'render/cache/base.mp4').is_file())


if __name__ == '__main__':
    unittest.main()
