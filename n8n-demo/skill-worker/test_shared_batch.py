import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import drive_delivery
import packaging
import production_form as form
import server
import source_fetch
from production_queue import ProductionQueue, QueueError


class SharedBatch(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.addCleanup(patch.stopall)
        patch.object(source_fetch, 'BASE', self.base).start()
        patch.object(form, 'STATE', self.base / 'state').start()
        patch.object(form.channel_registry, 'resolve', side_effect=AssertionError('Registry used')).start()
        self.rows = [{'channel_slot': 'kênh 1', 'channel_key': 'kenh-1-legacy',
                      'video_id': '00000000000', 'processing_status': 'rendered_and_qc_passed'}]
        patch.object(source_fetch.history_store, 'read', return_value=([], self.rows)).start()
        patch('footage_select.library', return_value=[{}]).start()
        self.catalog = patch.object(source_fetch, 'catalog', return_value=[
            {'id': f'{i:011d}', 'view_count': 252 - i} for i in reversed(range(252))]).start()
        self.body = dict(channel_count='5', video_count='50', source_url='@test')

    def test_large_queue(self):
        existing = self.base / 'List_channel/kênh 1/projects/Video07'
        existing.mkdir(parents=True)
        jobs = form.shared_batch(self.body, {('kenh-1', '00000000001')})
        self.catalog.assert_called_once_with('https://www.youtube.com/@test', limit=None)
        self.assertEqual(len(set(j['video_id'] for j in jobs)), 52)
        self.assertEqual(len(set((j['channel_key'], j['video_id']) for j in jobs)), 250)
        self.assertEqual(jobs[1]['video_id'], '00000000000')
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
        with self.assertRaises(QueueError):
            queue.enqueue(dict(jobs[0], episode='Video99', execution_id='dup', source_file='renamed.mp4'))

    def test_one_download_even_when_second_channel_waits_until_after_cleanup(self):
        self.rows.clear()
        jobs = form.shared_batch(dict(self.body, channel_count=2, video_count=1), [])
        queue = ProductionQueue(self.base / 'q.json', lambda _: {}, health=lambda: {})
        queue.enqueue_batch(form.assign_episodes(jobs, []), 'shared', 1)
        fetch = source_fetch.SourceFetch(queue)
        fetch.jobs = {'a': {}, 'b': {}}
        first, second = [Path(j['source_file']) for j in jobs]
        with patch.object(source_fetch.history_store, 'append', side_effect=self.rows.append), \
             patch.object(source_fetch.history_store, 'archive_add'), \
             patch.object(source_fetch, 'detail', return_value={'duration': 500, 'title': 'Story'}) as detail, \
             patch.object(source_fetch, 'download_thumbnail', side_effect=lambda v, p: p.exists() or p.write_bytes(b'j' * 6000)), \
             patch.object(fetch, 'command', side_effect=lambda *args: first.write_bytes(b'v' * 1200000)) as download:
            fetch.fetch('a', jobs[0])
            for get in (lambda p: p, source_fetch.thumbnail_of, source_fetch.info_of):
                self.assertTrue(get(first).samefile(get(second)))
                get(first).unlink()
            queue.data['jobs'][0]['status'] = 'succeeded'
            fetch.fetch('b', jobs[1])
            download.assert_called_once()
            detail.assert_called_once()
            self.assertEqual([r['channel_key'] for r in self.rows], ['kenh-1', 'kenh-2'])

    def test_validation(self):
        for key, value in [('video_count','1.5'), ('channel_count','0'), ('video_count','252'),
                           ('source_url','https://example.com/@test'), ('drive_url','https://drive.google.com/file/d/123')]:
            with self.assertRaises(ValueError):
                form.shared_batch({**self.body, key:value}, [])
        self.assertFalse((self.base / 'List_channel').exists())

    def test_package_uses_codex_and_attaches_original_thumbnail(self):
        ctx = dict(shared_batch=True, work=str(self.base), source_thumbnail=str(self.base / 'original.jpg'))
        answer = dict(status='completed', title='Một ngày trở về', description='Câu chuyện gia đình.',
                      hook_lines=['Ngày ấy', 'trở về'], palette='amber', portrait_path='new.png',
                      hashtags=['#truyện', '#giađình', '#tâmsự'], tags=[f'tag {i}' for i in range(15)])
        (self.base / 'package-response.json').write_text(json.dumps(answer), encoding='utf-8')
        with patch.object(server, 'run_bounded') as agent, patch.object(packaging.subprocess, 'run') as render, \
             patch.object(packaging, 'portrait', return_value=self.base / 'new.png'):
            result = server.ai_json('test', 'produce', 'package', ctx, 'test', packaging.SCHEMA)
            packaging.publish(ctx, result)
            spec = agent.call_args.args[0]
            self.assertTrue(spec['codex_only'])
            self.assertEqual(spec['image'], ctx['source_thumbnail'])
            self.assertEqual(render.call_args.args[0][-1], str(self.base / 'thumbnail.jpg'))
            self.assertEqual((self.base / 'title.txt').read_text(encoding='utf-8'), answer['title'])
            self.assertEqual((self.base / 'description.txt').read_text(encoding='utf-8'),
                             answer['description'] + '\n\n' + ' '.join(answer['hashtags']))
            self.assertEqual((self.base / 'tags.txt').read_text(encoding='utf-8'), ', '.join(answer['tags']))

    def test_long_thumbnail_lines_are_wrapped_to_limit(self):
        answer = dict(status='completed', title='Một ngày trở về', description='Câu chuyện gia đình.',
                      hook_lines=['NÊN BỊ COI THƯỜNG?', 'VÀO VIỆN DƯỠNG LÃO'], palette='amber',
                      portrait_path='new.png', hashtags=['#truyện', '#giađình', '#tâmsự'],
                      tags=[f'tag {i}' for i in range(15)])
        (self.base / 'package-response.json').write_text(json.dumps(answer, ensure_ascii=False), encoding='utf-8')
        with patch.object(packaging, 'portrait', return_value=self.base / 'new.png'), \
             patch.object(packaging.subprocess, 'run'):
            packaging.publish(dict(work=str(self.base), source_thumbnail='source.jpg'), answer)
        self.assertEqual(answer['hook_lines'], ['NÊN BỊ COI', 'THƯỜNG?', 'VÀO VIỆN', 'DƯỠNG LÃO'])
        self.assertLessEqual(max(map(len, answer['hook_lines'])), 16)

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
