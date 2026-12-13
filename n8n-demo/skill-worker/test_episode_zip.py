import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import episode_zip


class EpisodeZip(unittest.TestCase):
    def test_keeps_only_the_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / 'projects/Video17'
            (project / 'footage').mkdir(parents=True)
            (project / 'working').mkdir()
            (project / 'working/x.json').write_text('{}')
            (project / 'footage/SOURCES.md').write_text('license')
            files = [project / n for n in ('K_Video17.mp4', 'K_Video17_source_info.txt', 'K_Video17_source_thumbnail.jpg')]
            for f in files:
                f.write_bytes(b'data')
            target = episode_zip.pack(project, files)
            self.assertEqual([p.name for p in project.iterdir()], ['K_Video17.zip'])
            with zipfile.ZipFile(target) as archive:
                self.assertEqual(sorted(archive.namelist()), sorted([f.name for f in files] + ['SOURCES.md']))

    def test_refuses_other_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                episode_zip.pack(tmp, [])

    def test_requested_only_when_the_batch_ticked_the_box(self):
        with tempfile.TemporaryDirectory() as tmp:
            queue = Path(tmp) / 'q.json'
            queue.write_text(json.dumps({'jobs': [{'run_id': 'a', 'batch_id': 'b'}, {'run_id': 'c', 'batch_id': 'd'}],
                                         'batches': {'b': {'raw_form': {'zip_output': [episode_zip.OPTION]}},
                                                     'd': {'raw_form': {}}}}, ensure_ascii=False), encoding='utf-8')
            self.assertTrue(episode_zip.requested('a', queue))
            self.assertFalse(episode_zip.requested('c', queue))
            self.assertFalse(episode_zip.requested('missing', queue))


if __name__ == '__main__':
    unittest.main()
