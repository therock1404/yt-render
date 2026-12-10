"""Isolated setup/QC/registration checks. Never create live Registry rows or call AI."""
import copy
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter

import ai_providers
import channel_setup as setup


def source(letter='a'):
    return {'source_channel_id': 'UC' + letter * 22, 'name': 'Verified source', 'url': 'https://www.youtube.com/@verified' + letter,
            'channel_url': 'https://www.youtube.com/channel/UC' + letter * 22, 'handle': '@verified' + letter,
            'long_videos': 12, 'sample_size': 20, 'min_minutes': 60, 'verified_at': '2026-12-04T00:00:00Z',
            'rationale': 'A source supplied by the user', 'subscribers': 1234}


class Gate:
    data = {}
    def begin_maintenance(self, token): return True
    def end_maintenance(self, token): self.ended = token


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.channels = self.base / 'List_channel'
        self.channels.mkdir()
        self.addCleanup(patch.stopall)
        patch.object(setup, 'CHANNELS', self.channels).start()
        # Provider tests use the built-in Codex defaults, not the live ai_providers.json.
        patch.object(ai_providers, 'CONFIG', self.base / 'no-provider-config.json').start()
        self.service = setup.ChannelSetup(Gate(), state_dir=self.base / 'state', register=lambda row: {'id': int(row['channel_key'][5:])})

    def test_request_modes_and_count(self):
        request = {'count': 3, 'source_mode': 'user_template', 'topic': 'Chuyện đời sống', 'sample_urls': '@sample'}
        self.assertEqual(setup.validate_request(request)['count'], 3)
        with self.assertRaises(ValueError): setup.validate_request({**request, 'count': 2.5})
        with self.assertRaises(ValueError): setup.validate_request({**request, 'count': 0})
        with self.assertRaises(ValueError): setup.validate_request({**request, 'sample_urls': ''})
        with self.assertRaises(ValueError): setup.source_url('https://example.com/@sample')
        with self.assertRaises(ValueError): setup.source_url('https://www.youtube.com/watch?v=aaaaaaaaaaa')

    def test_ai_pins_requested_model_and_kills_on_deadline(self):
        from unittest.mock import MagicMock
        work = self.base / 'budget-work'
        work.mkdir()
        job = {'job_id': 'd' * 24, 'work': str(work)}
        proc = MagicMock()
        proc.pid = 999
        proc.poll.return_value = None
        with patch.object(setup.shutil, 'which', return_value='codex.exe'), \
             patch.object(setup.subprocess, 'Popen', return_value=proc) as popen, \
             patch.object(setup.subprocess, 'run') as kill, \
             patch.object(setup.time, 'sleep'), \
             patch.object(setup.time, 'monotonic', side_effect=[0, 121, 122]):
            with self.assertRaisesRegex(RuntimeError, 'trần thời gian'):
                self.service.run_ai(job, 'source-analysis', 'Analyze verified source', work)
        args = popen.call_args.args[0]
        self.assertEqual(args[args.index('--model') + 1], 'gpt-6-sol')
        self.assertIn('model_reasoning_effort="low"', args)
        kill.assert_called_once()
        ledger = setup.read(work / 'source-analysis-budget.json')
        self.assertEqual(ledger['status'], 'budget_exceeded')
        self.assertEqual(ledger['attempts'], 1)

    def test_completed_usage_is_advisory_even_above_both_limits(self):
        completed, usage, warning = setup.budget_observation([
            {'type': 'turn.completed', 'usage': {'input_tokens': 748572, 'cached_input_tokens': 690944, 'output_tokens': 7911}}
        ], {'reported_uncached_input': 50000, 'reported_output': 7000})
        self.assertTrue(completed)
        self.assertTrue(warning)
        self.assertEqual(usage['output_tokens'], 7911)
        self.assertEqual(setup.budget_observation([], {'reported_uncached_input': 1, 'reported_output': 1}), (False, {}, False))

    def test_completed_cli_result_wins_over_elapsed_and_tool_limits(self):
        from unittest.mock import MagicMock
        work = self.base / 'completed-budget-work'
        work.mkdir()
        proc = MagicMock()
        proc.pid, proc.returncode = 999, 0
        proc.poll.return_value = None
        def launch(args, **kwargs):
            setup.write(args[args.index('--output-last-message') + 1], {'status': 'completed', 'message': 'done', 'issues': []})
            for _ in range(7):
                kwargs['stdout'].write(json.dumps({'type': 'item.started', 'item': {'type': 'command_execution'}}) + '\n')
            kwargs['stdout'].write(json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 60000, 'output_tokens': 6000}}) + '\n')
            kwargs['stdout'].flush()
            return proc
        with patch.object(setup.shutil, 'which', return_value='codex.exe'), \
             patch.object(setup.subprocess, 'Popen', side_effect=launch), \
             patch.object(setup.subprocess, 'run') as kill, \
             patch.object(setup.time, 'sleep'), \
             patch.object(setup.time, 'monotonic', side_effect=[0, 121, 122]):
            self.service.run_ai({'job_id': 'e' * 24, 'work': str(work)}, 'source-analysis', 'Analyze', work)
        kill.assert_not_called()
        ledger = setup.read(work / 'source-analysis-budget.json')
        self.assertEqual(ledger['status'], 'finished')
        self.assertTrue(ledger['usage_warning'])

    def test_direction_is_optional_and_preserves_user_input_when_present(self):
        request = {'count': 2, 'source_mode': 'user_template', 'sample_urls': '@sample'}
        self.assertEqual(setup.validate_request(request)['topic'], '')
        self.assertEqual(setup.validate_request({**request, 'topic': None})['topic'], '')
        self.assertEqual(setup.validate_request({**request, 'topic': ' AI '})['topic'], 'AI')
        self.assertEqual(setup.validate_request({'count': 1, 'source_mode': 'auto_unique'})['topic'], '')
        with self.assertRaises(ValueError): setup.validate_request({**request, 'topic': 'x' * 2001})

    def test_source_analysis_requires_grounded_evidence(self):
        candidate = source()
        item = {'source_channel_id': candidate['source_channel_id'], 'topic': 'Chuyện đời sống',
                'audience': 'Người quan tâm chuyện gia đình', 'direction': 'Tự sự dựa trên chủ đề công khai',
                'evidence_urls': [candidate['channel_url']]}
        result = setup.attach_source_analysis([candidate], {'sources': [item]})
        self.assertEqual(result[0]['analysis']['audience_basis'], 'inferred_from_public_content')
        with self.assertRaises(ValueError):
            setup.attach_source_analysis([source()], {'sources': [{**item, 'evidence_urls': ['https://unverified.test/']}]})
        with self.assertRaises(ValueError):
            setup.attach_source_analysis([source()], {'sources': []})

    def test_blank_direction_template_research_runs_analysis_before_source_selection(self):
        patch.object(setup, 'ROOT', self.base).start()
        skill = self.base / 'fixture-skill'
        skill.mkdir()
        (skill / 'SKILL.md').write_text('Test fixture skill', encoding='utf-8')
        patch.object(setup, 'SKILL', skill).start()
        for name in ('CHANNEL-CREATION-BRAND-STANDARD.md', 'THUMBNAIL-PLAYBOOK.md'):
            (self.channels / name).write_text('Test fixture standard', encoding='utf-8')
        request = setup.validate_request({'count': 2, 'source_mode': 'user_template', 'sample_urls': '@sample'})
        candidate = {**source(), 'channel_description': 'Những câu chuyện gia đình người Việt',
                     'sample_videos': [{'title': 'Chuyện gia đình giữa hai quê nhà', 'url': 'https://www.youtube.com/watch?v=aaaaaaaaaaa'}]}
        self.service.verify = lambda url, req: copy.deepcopy(candidate)
        self.service.existing_sources = lambda req, resolve_ids: ([], set())
        calls = []
        def analyze(job, stage, prompt, work):
            calls.append(stage)
            self.assertIn(candidate['sample_videos'][0]['title'], prompt)
            setup.write(work / 'source_analysis.json', {'sources': [{
                'source_channel_id': candidate['source_channel_id'], 'topic': 'Chuyện gia đình',
                'audience': 'Người quan tâm đời sống Việt', 'direction': 'Tự sự đời sống',
                'evidence_urls': [candidate['sample_videos'][0]['url']]}]})
        self.service.ai = analyze
        job = {'job_id': 'c' * 24, 'request': request, 'status': 'waiting', 'phase': 'research'}
        self.service.jobs[job['job_id']] = job
        self.service.research(job)
        self.assertEqual(job['status'], 'selection_ready', job.get('error'))
        self.assertEqual(calls, ['source-analysis'])
        self.assertEqual(job['candidates'][0]['analysis']['topic'], 'Chuyện gia đình')
        self.assertNotIn('registered', job)

    def test_auto_sources_deduplicate_ids_and_existing_url_aliases(self):
        candidate = source()
        with self.assertRaises(ValueError): setup.choose_sources([candidate], [candidate['source_channel_id']] * 2, 'auto_unique', set())
        with self.assertRaises(ValueError): setup.choose_sources([candidate], [candidate['source_channel_id']], 'auto_unique', {'@verifieda'})
        self.assertEqual(len(setup.choose_sources([candidate], [candidate['source_channel_id']] * 3, 'user_template', {'@verifieda'})), 3)

    def test_workflow_selects_verified_sources_without_another_form(self):
        workflow = json.loads((setup.BASE / 'n8n-demo/workflows/01-channel-setup.json').read_text(encoding='utf-8-sig'))
        self.assertFalse(any(n['type'] == 'n8n-nodes-base.form' for n in workflow['nodes']))
        code = next(n['parameters']['jsCode'] for n in workflow['nodes'] if n['name'] == 'AI tự chọn nguồn đã xác minh')
        runner = "const fs=require('fs'),vm=require('vm'),p=JSON.parse(fs.readFileSync(0,'utf8'));try{console.log(JSON.stringify(vm.runInNewContext('(()=>{'+p.code+'})()',{$json:p.job})))}catch(e){console.log(JSON.stringify({error:e.message}))}"
        def select(mode, count, candidates):
            job = {'job_id': 'a' * 24, 'request': {'source_mode': mode, 'count': count}, 'candidates': candidates}
            cp = subprocess.run(['node', '-e', runner], input=json.dumps({'code': code, 'job': job}),
                                text=True, encoding='utf-8', capture_output=True)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            return json.loads(cp.stdout)
        selected = select('auto_unique', 2, [source('a'), source('a'), source('b')])[0]['json']
        self.assertNotEqual(selected['source_1'], selected['source_2'])
        selected = select('user_template', 3, [source('a')])[0]['json']
        self.assertEqual(selected['selection_mode'], 'automatic')
        self.assertEqual(selected['source_1'], selected['source_3'])
        self.assertIn('error', select('auto_unique', 2, [source('a')]))

    def test_metadata_gate_is_verified_not_invented(self):
        meta = {'channel_id': 'UC' + 'a' * 22, 'channel': 'Source', 'entries': [{'id': 'a' * 11, 'duration': 3700}]}
        request = {'source_mode': 'auto_unique', 'min_minutes': 60, 'min_long_videos': 10}
        with self.assertRaises(ValueError): setup.verify_source('@sample', request, fetch=lambda url: meta)
        result = setup.verify_source('@sample', {**request, 'source_mode': 'user_template'}, fetch=lambda url: meta)
        self.assertEqual(result['long_videos'], 1)
        self.assertEqual(result['source_channel_id'], meta['channel_id'])

    def test_brand_update_guard_preserves_identity_accounts_and_version(self):
        workflow = setup.read(setup.BASE / 'n8n-demo/workflows/06-channel-registry-api.json')
        code = next(n['parameters']['jsCode'] for n in workflow['nodes'] if n['name'] == 'Kiểm tra sửa tên và nhận diện')
        fields = ['channel_name', 'topic', 'audience', 'tone', 'description', 'tagline', 'color', 'accent', 'logo', 'background', 'pilot', 'pilot_status', 'brand_status']
        values = dict.fromkeys(fields, 'New editorial direction')
        values.update(channel_name='New name', color='#351f30', accent='#d5a75b', pilot=json.dumps(['a', 'b', 'c', 'd', 'e']), pilot_status='profile_and_brand_ready', brand_status='qc_passed')
        body = {'row_id': 11, 'channel_key': 'kenh-12', 'expected_updated_at': 'v1', 'values': values}
        rows = [{'id': 11, 'channel_key': 'kenh-12', 'updatedAt': 'v1', 'channel_name': 'Old name'}, {'id': 12, 'channel_name': 'Already used'}]
        runner = "const fs=require('fs'),vm=require('vm'),p=JSON.parse(fs.readFileSync(0,'utf8'));try{console.log(JSON.stringify(vm.runInNewContext('(()=>{'+p.code+'})()',{$:()=>({first:()=>({json:{body:p.body}})}),$input:{all:()=>p.rows.map(json=>({json}))}})))}catch(e){console.log(JSON.stringify({error:e.message}))}"
        def check(b):
            cp = subprocess.run(['node', '-e', runner], input=json.dumps({'code': code, 'body': b, 'rows': rows}), text=True, encoding='utf-8', capture_output=True)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            return json.loads(cp.stdout)
        self.assertEqual(check(body)[0]['json'], body)
        for change in ({'source_channel_id': 'UC' + 'a' * 22}, {'youtube_channel_id': 'UC' + 'b' * 22}, {'folder_path': 'elsewhere'}, {'channel_name': 'Already used'}):
            self.assertIn('error', check({**body, 'values': {**values, **change}}))
        self.assertIn('error', check({**body, 'expected_updated_at': 'outdated'}))
        self.assertIn('error', check({**body, 'channel_key': 'kenh-2'}))

    def fixture_ai(self, job, stage, prompt, folder):
        work = folder / 'projects/working/brand' / job['job_id']
        slot = int(folder.name.split()[-1])
        if stage.startswith('brand-qc'):
            setup.write(work / 'brand_qc.json', {'passed': True, 'issues': [], 'checks': dict.fromkeys(setup.CHECKS, True),
                        'evidence': {k: 'fixture image and profile validation: ' + str(work) for k in setup.CHECKS},
                        'distinct_factors': ['palette', 'symbol', 'typography', 'layout']})
            return
        plan = {k: 'Specific channel direction ' + str(slot) for k in ('topic', 'audience', 'tone', 'tagline', 'description', 'positioning', 'logo_concept', 'banner_concept', 'thumbnail_direction')}
        plan.update(name=f'Kênh riêng {slot}', primary_color=f'#{slot:06x}', accent_color='#c08040',
                    content_pillars=['one', 'two', 'three'], first_video_ideas=['one', 'two', 'three', 'four', 'five'])
        setup.write(work / 'channel_plan.json', plan)
        for filename in ('channel_profile.md', 'channel_description.txt', 'thumbnail_guide.md'):
            (folder / filename).write_text('Fixture editable profile, no production content. ' * 5, encoding='utf-8')
        (folder / 'assets/brand_source_materials/SOURCES.md').write_text('Original test-only vector fixture', encoding='utf-8')
        for filename, (width, height) in [('logo.png', (1024, 1024)), ('banner.png', (2560, 1440)), ('watermark.png', (150, 150))]:
            img = QImage(width, height, QImage.Format_ARGB32)
            img.fill(Qt.transparent)
            paint = QPainter(img)
            gradient = QLinearGradient(0, 0, width, height)
            gradient.setColorAt(0, QColor(slot * 5, 30, 80))
            gradient.setColorAt(1, QColor(220, slot * 4, 130))
            paint.setBrush(gradient)
            if filename == 'watermark.png': paint.drawEllipse(10, 10, 130, 130)
            else: paint.fillRect(0, 0, width, height, gradient)
            paint.end()
            self.assertTrue(img.save(str(work / 'candidates' / filename), 'PNG'))
        # Synthetic raster is only a controlled test fixture; no image service is called.
        original = folder / 'assets/brand_source_materials/test-fixture.png'
        original.write_bytes((work / 'candidates/logo.png').read_bytes())
        setup.write(work / 'visual_sources.json', {'assets': [{
            'kind': 'ai_generated', 'path': str(original.relative_to(folder)),
            'sha256': setup.hashlib.sha256(original.read_bytes()).hexdigest(),
            'provider': 'unit-test stub', 'evidence': 'isolated fixture, not production artwork',
            'rights': 'test fixture authored by test', 'used_for': ['logo.png', 'banner.png', 'watermark.png']}]})

    def test_visual_provenance_rejects_code_icon_missing_art_and_changed_source(self):
        folder = self.channels / 'kênh 1'
        folder.mkdir()
        work = folder / 'projects/working/brand' / ('b' * 24)
        (work / 'candidates').mkdir(parents=True)
        (folder / 'assets/brand_source_materials').mkdir(parents=True)
        self.fixture_ai({'job_id': 'b' * 24}, 'brand-1', '', folder)
        setup.validate_visual_sources(folder, work)
        manifest = setup.read(work / 'visual_sources.json')
        manifest['assets'][0]['kind'] = 'code_icon'
        setup.write(work / 'visual_sources.json', manifest)
        with self.assertRaisesRegex(ValueError, 'icon'):
            setup.validate_visual_sources(folder, work)
        manifest['assets'][0]['kind'] = 'ai_generated'
        manifest['assets'][0]['sha256'] = '0' * 64
        setup.write(work / 'visual_sources.json', manifest)
        with self.assertRaisesRegex(ValueError, 'Hash'):
            setup.validate_visual_sources(folder, work)
        manifest['assets'][0]['path'] = '../outside.png'
        setup.write(work / 'visual_sources.json', manifest)
        with self.assertRaisesRegex(ValueError, 'Ảnh nguồn'):
            setup.validate_visual_sources(folder, work)

    def test_shared_template_produces_two_distinct_registered_profiles_without_overwriting_folders(self):
        preserved = self.channels / 'kênh 11'
        preserved.mkdir()
        (preserved / 'keep.txt').write_text('keep')
        work = self.base / 'setup-work'
        work.mkdir()
        job = {'job_id': 'a' * 24, 'work': str(work), 'status': 'waiting', 'request': {'count': 2, 'source_mode': 'user_template', 'topic': 'Chuyện đời sống'},
               'candidates': [source()], 'selected_sources': [source(), source()]}
        self.service.jobs[job['job_id']] = job
        self.service.ai = self.fixture_ai
        self.service.existing_sources = lambda request, resolve_ids: ([{'slot': 10, 'name': 'Existing'}], set())
        self.service.build_channels(job)
        self.assertEqual(job['status'], 'succeeded', job.get('error'))
        self.assertEqual([r['channel_key'] for r in job['registered']], ['kenh-12', 'kenh-13'])
        self.assertEqual(len({r['channel_name'] for r in job['registered']}), 2)
        self.assertEqual(len({r['source_channel_id'] for r in job['registered']}), 1)
        self.assertEqual((preserved / 'keep.txt').read_text(), 'keep')
        for row in job['registered']:
            self.assertTrue(Path(row['brand_logo_path']).is_file())
            self.assertTrue(Path(row['brand_banner_path']).is_file())
            self.assertEqual(row['brand_status'], 'qc_passed')
            self.assertFalse(row['upload_enabled'])

    def test_native_insert_guard_allows_only_explicit_template_source_reuse(self):
        w = json.loads((setup.BASE / 'n8n-demo/workflows/06-channel-registry-api.json').read_text(encoding='utf-8-sig'))
        guard = next(n['parameters']['jsCode'] for n in w['nodes'] if n['name'] == 'Kiểm tra kênh mới và nguồn trùng')
        fields = next(n['parameters']['columns']['schema'] for n in w['nodes'] if n['name'] == 'Thêm kênh vào Data Table chung')
        row = {f['id']: (False if f['type'] == 'boolean' else 0 if f['type'] == 'number' else '') for f in fields}
        folder = r'C:\Users\PC\Desktop\Youtube\List_channel\kênh 11'
        row.update(channel_key='kenh-11', channel_slot='kênh 11', channel_name='A distinct name', topic='A topic', description='A description',
                   folder_path=folder, profile_path=folder + r'\channel_profile.md', source_channel_id='UC' + 'a' * 22,
                   source_selection_mode='auto_unique', setup_run_id='a' * 24, brand_status='qc_passed')
        runner = "const fs=require('fs'),vm=require('vm');const p=JSON.parse(fs.readFileSync(0,'utf8'));try{vm.runInNewContext('(()=>{'+p.code+'})()',{$:()=>({first:()=>({json:{headers:{},body:{row:p.row}}})}),$input:{all:()=>p.rows.map(json=>({json}))}});console.log('allowed')}catch(e){console.log('blocked:'+e.message)}"
        def check(value, rows):
            cp = subprocess.run(['node', '-e', runner], input=json.dumps({'code': guard, 'row': value, 'rows': rows}),
                                text=True, encoding='utf-8', capture_output=True)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            return cp.stdout.strip()
        self.assertEqual(check(row, []), 'allowed')
        existing = {'id': 1, 'channel_key': 'kenh-1', 'channel_slot': 'kênh 1', 'channel_name': 'Existing', 'source_channel_id': row['source_channel_id']}
        self.assertTrue(check(row, [existing]).startswith('blocked:'))
        self.assertEqual(check({**row, 'source_selection_mode': 'user_template'}, [existing]), 'allowed')
        self.assertTrue(check({**row, 'channel_key': 'kenh-1'}, [existing]).startswith('blocked:'))

    def test_registration_reconciles_lost_response_without_second_insert(self):
        row = {'channel_key': 'kenh-11', 'setup_run_id': 'a' * 24, 'source_channel_id': 'UC' + 'a' * 22}
        service = setup.ChannelSetup(Gate(), state_dir=self.base / 'empty-state')
        with patch.object(setup.channel_registry, 'load', side_effect=[({'channels': []}, 'one'), ({'channels': [{**row, 'id': 11}]}, 'two')]), \
             patch.object(setup.urllib.request, 'urlopen', side_effect=TimeoutError) as request:
            self.assertEqual(service.register_row(row)['id'], 11)
            self.assertEqual(request.call_count, 1)

    def test_empty_response_reports_quota_instead_of_json_parse_error(self):
        answer, log = self.base / 'response.json', self.base / 'stage.log'
        answer.write_text('')
        log.write_text(json.dumps({'type': 'error', 'message': 'You have hit your usage limit; try again at 3:03 PM.'}), encoding='utf-8')
        with self.assertRaisesRegex(RuntimeError, 'hạn mức'):
            setup.ai_result(answer, log, 1, 'brand-1')
        log.write_text('unrelated failure', encoding='utf-8')
        with self.assertRaisesRegex(RuntimeError, 'AI chưa hoàn tất'):
            setup.ai_result(answer, log, 1, 'brand-1')
        log.write_text('usage limit\n' + json.dumps({'type': 'attempt.started', 'stage': 'brand-1'}) + '\ncompleted', encoding='utf-8')
        setup.write(answer, {'status': 'completed', 'message': 'resumed'})
        self.assertEqual(setup.ai_result(answer, log, 0, 'brand-1')['status'], 'completed')

    def test_resumed_owned_channel_keeps_slot_and_editable_sources(self):
        folder = self.channels / 'kênh 11'
        work = folder / 'projects/working/brand' / ('d' * 24)
        (work / 'candidates').mkdir(parents=True)
        (folder / 'assets/brand_source_materials').mkdir(parents=True)
        (folder / 'assets/brand_source_materials/keep.py').write_text('editable source')
        setup.write(work / 'source_evidence.json', source())
        job = {'job_id': 'd' * 24, 'work': str(self.base), 'status': 'waiting', 'resuming': True,
               'channels': [{'slot': 11, 'channel_key': 'kenh-11'}],
               'request': {'count': 1, 'source_mode': 'user_template', 'topic': ''},
               'candidates': [source()], 'selected_sources': [source()]}
        self.service.jobs[job['job_id']] = job
        self.service.existing_sources = lambda request, resolve_ids: ([{'slot': 10, 'name': 'Existing'}], set())
        self.service.ai = self.fixture_ai
        self.service.build_channels(job)
        self.assertEqual(job['status'], 'succeeded', job.get('error'))
        self.assertEqual(job['registered'][0]['channel_key'], 'kenh-11')
        self.assertFalse((self.channels / 'kênh 12').exists())
        self.assertEqual((folder / 'assets/brand_source_materials/keep.py').read_text(), 'editable source')


if __name__ == '__main__':
    unittest.main()
