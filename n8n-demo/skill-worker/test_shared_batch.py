import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import drive_delivery
import production_form as form
import server
import source_fetch
from production_queue import ProductionQueue


class SharedBatch(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.addCleanup(patch.stopall)
        patch.object(source_fetch, 'BASE', self.base).start()
        patch.object(form, 'STATE', self.base / 'state').start()
        patch.object(form.channel_registry, 'resolve', side_effect=AssertionError('Registry used')).start()
        patch.object(source_fetch.history_store, 'read', return_value=([], [
            {'video_id': '00000000000', 'processing_status': 'rendered_and_qc_passed'}])).start()
        patch('footage_select.library', return_value=[{}]).start()
        self.catalog = patch.object(source_fetch, 'catalog', return_value=[
            {'id': f'{i:011d}'} for i in range(252)]).start()
        self.body = dict(channel_count='5', video_count='50', source_url='@test')

    def test_large_queue(self):
        existing = self.base / 'List_channel/kênh 1/projects/Video07'
        existing.mkdir(parents=True)
        jobs = form.shared_batch(self.body, ['00000000001__reserved.mp4'])
        self.catalog.assert_called_once_with('https://www.youtube.com/@test', limit=None)
        self.assertEqual(len(set(j['video_id'] for j in jobs)), 250)
        self.assertEqual(jobs[0]['video_id'], '00000000002')
        form.assign_episodes(jobs, [])
        self.assertEqual(jobs[0]['episode'], 'Video08')
        self.assertEqual(jobs[-1]['episode'], 'Video50')
        self.assertTrue(existing.is_dir())
        queue = ProductionQueue(self.base / 'q.json', lambda _: {}, health=lambda: {})
        batch = queue.enqueue_batch(jobs, 'run', 5)
        self.assertEqual(batch['total'], 250)
        self.assertEqual(len(queue.data['active']), 5)
        self.assertEqual(batch['jobs'][0]['source_url'], 'https://www.youtube.com/@test')
        self.assertTrue(batch['jobs'][0]['shared_batch'])
        self.assertEqual({j['channel_key'] for j in queue.snapshot()['active_jobs']},
                         {f'kenh-{n}' for n in range(1, 6)})

    def test_validation(self):
        for key, value in [('video_count','1.5'), ('channel_count','0'), ('video_count','51'),
                           ('source_url','https://example.com/@test'), ('drive_url','https://drive.google.com/file/d/123')]:
            with self.assertRaises(ValueError):
                form.shared_batch({**self.body, key:value}, [])
        self.assertFalse((self.base / 'List_channel').exists())

    def test_drive_integrity_and_local_cleanup(self):
        folder = drive_delivery.folder_id('https://drive.google.com/drive/u/0/folders/abcdefghijkl?usp=sharing')
        for valid in (False, True):
            run = 'ok' if valid else 'failed'
            project = self.base / run / 'projects/Video01'
            work = project / 'working'
            work.mkdir(parents=True)
            record = self.base / 'delivered' / run
            record.mkdir(parents=True)
            mp4 = project / 'Kenh1_Video01.mp4'
            mp4.write_bytes(b'video')
            target = mp4.with_suffix('.zip')
            context = dict(work=str(work), project=str(project), shared_batch=True, drive_folder=folder)
            def remote(folder, action, *args):
                if action == 'listremotes':
                    return 'gdrive: drive'
                if action == 'lsjson' and args[0] == 'gdrive:':
                    return json.dumps(dict(IsDir=True, ID=folder))
                if action == 'lsjson':
                    return json.dumps(dict(ID='drive-id', Name=target.name, Size=target.stat().st_size,
                                           Hashes={'md5': hashlib.md5(target.read_bytes()).hexdigest() if valid else 'bad'}))
                return ''
            with patch.object(server, 'STATE', self.base), patch.object(server, 'get_run', return_value=context), \
                 patch.object(server, 'update_stage') as update, patch.object(server, 'stage_files'), \
                 patch.object(server.qc_checks, 'run', return_value=({}, [])), \
                 patch.object(server.qc_checks, 'code_only', return_value={'warnings': []}), \
                 patch.object(server, 'finalize', return_value={'files':[str(mp4)], 'uploaded':False}), \
                 patch.object(drive_delivery, 'run', side_effect=remote):
                server.run_stage(run, 'qc')
            self.assertEqual(update.call_args.kwargs['status'], 'succeeded' if valid else 'failed')
            self.assertEqual(target.exists(), not valid)
            self.assertEqual(json.loads((record / 'delivery.json').read_text('utf8'))['uploaded'], valid)
