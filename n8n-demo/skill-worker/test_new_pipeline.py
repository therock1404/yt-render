"""New pipeline: shared brief + cue-index cut plan, code footage selection, code-only QC. No paid calls."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import episode_brief
import footage_select
import qc_checks
import server


def srt(cues):
    def ts(v):
        h, rest = divmod(v, 3600)
        m, s = divmod(rest, 60)
        return f'{int(h):02}:{int(m):02}:{int(s):02},{int(round((s % 1) * 1000)):03}'
    return '\n\n'.join(f'{i + 1}\n{ts(a)} --> {ts(b)}\n{t}' for i, (a, b, t) in enumerate(cues)) + '\n'


class BriefAndCut(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        cues = [(0, 4, 'Chào mừng các bạn đến với kênh, nhớ đăng ký kênh nhé')]
        t = 4.5
        while t < 1790:
            cues.append((t, t + 4, f'câu chuyện đoạn {int(t)}'))
            t += 5
        cues[-1] = (cues[-1][0], cues[-1][1], 'và họ đã sống bên nhau trọn đời')
        cues.append((1791, 1795, 'cảm ơn các bạn đã theo dõi, hẹn gặp lại video tiếp theo'))
        (self.work / 'source_transcript.srt').write_text(srt(cues), encoding='utf-8')
        self.last = len(cues) - 2
        self.context = {'work': str(self.work), 'source_duration': 1800.0, 'channel': '2', 'episode': 'Video08',
                        'channel_name': 'Nghề Việt Bốn Phương', 'channel_dir': str(self.work), 'profile': str(self.work / 'p.md')}

    def build(self):
        with patch.object(episode_brief, 'tag_vocabulary', return_value=['warehouse', 'family']):
            return episode_brief.build(self.context)

    def test_brief_is_compact_and_lists_head_tail(self):
        brief = self.build()
        self.assertEqual(brief['head_cues'][0][0], 0)
        self.assertEqual(brief['tail_cues'][-1][0], self.last + 1)
        self.assertEqual(brief['output_prefix'], 'Kenh2_Video08')
        self.assertTrue(6 <= len(brief['beats']) <= 15)
        prompt = episode_brief.analyze_prompt(self.context, brief)
        self.assertIn('Do NOT use tools', prompt)
        self.assertLess(len(prompt), 45000)

    def test_cut_plan_from_cue_indexes_documents_every_gap(self):
        brief = self.build()
        answer = {'story_start_cue': 1, 'story_end_cue': self.last, 'removed_middle': [], 'synopsis': 's', 'story_facts': {},
                  'working_title': 't', 'beats': [{'id': b['id'], 'summary': 'x', 'visual_keywords': ['family']} for b in brief['beats']]}
        plan = episode_brief.apply_analysis(self.context, answer)
        self.assertEqual(len(plan['keep_ranges']), 1)
        self.assertEqual([r['reason'] for r in plan['removed_ranges']], ['source channel intro', 'source channel outro'])
        self.assertTrue(qc_checks.check_story(plan, 1800.0)['passed'])
        self.assertIn('trọn đời', plan['expected_last_story_line'])
        total = plan['keep_ranges'][0]['end'] - plan['keep_ranges'][0]['start']
        self.assertAlmostEqual(plan['scene_beats'][-1]['end'], total, places=2)
        self.assertEqual(plan['scene_beats'][0]['start'], 0.0)

    def test_long_silent_ending_still_lists_the_last_spoken_cues(self):
        self.context['source_duration'] = 2400.0  # ten minutes of music after the last word
        brief = self.build()
        self.assertEqual(brief['tail_cues'][-1][0], self.last + 1)

    def test_cut_outside_windows_is_rejected(self):
        self.build()
        with self.assertRaises(ValueError):
            episode_brief.apply_analysis(self.context, {'story_start_cue': 150, 'story_end_cue': self.last, 'beats': []})

    def test_pilot_prompt_keeps_excerpt_ending(self):
        self.context['pilot_excerpt'] = True
        self.assertIn('PILOT EXCERPT', episode_brief.analyze_prompt(self.context, self.build()))


class FootageSelection(unittest.TestCase):
    def test_adds_clips_until_scheduler_succeeds(self):
        clips = [{'uri': f'library://c{i}.mp4', 'duration': 20.0, 'tags': ['family'] if i % 2 else ['warehouse']} for i in range(60)]
        plan = {'scene_beats': [{'start': 0, 'end': 600, 'summary': 'a', 'stock_keywords': ['family']},
                                {'start': 600, 'end': 1200, 'summary': 'b', 'stock_keywords': ['warehouse']}]}
        with tempfile.TemporaryDirectory() as tmp:
            report = footage_select.select({'work': tmp}, plan, clips)
            scenes = json.loads((Path(tmp) / 'scene_plan.json').read_text(encoding='utf-8'))['scenes']
        self.assertTrue(report['feasible'])
        self.assertTrue(all(s['match_score'] > 0 for s in scenes))
        self.assertTrue(all(int(f[len('library://c'):-4]) % 2 for f in scenes[0]['files'][:5]))

    def test_tiny_library_reports_missing_themes(self):
        clips = [{'uri': 'library://a.mp4', 'duration': 10.0, 'tags': ['family']}]
        plan = {'scene_beats': [{'start': 0, 'end': 900, 'summary': 'a', 'stock_keywords': ['family', 'airport']}]}
        with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(ValueError, 'airport'):
            footage_select.select({'work': tmp}, plan, clips)


    def test_empty_library_writes_shortage_report_so_worker_can_download(self):
        plan = {'scene_beats': [{'start': 0, 'end': 900, 'summary': 'a', 'stock_keywords': ['family', 'airport']},
                                {'start': 900, 'end': 1800, 'summary': 'b', 'stock_keywords': ['kitchen']}]}
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                footage_select.select({'work': tmp}, plan, [])
            report = json.loads((Path(tmp) / 'footage_selection_report.json').read_text(encoding='utf-8'))
        self.assertFalse(report['feasible'])
        self.assertEqual(report['library_clips'], 0)
        self.assertEqual(report['missing_themes'], ['airport', 'family', 'kitchen'])
        self.assertEqual([s['scene'] for s in report['scenes']], [1, 2])


class UnmatchedScenes(unittest.TestCase):
    def test_scene_without_a_matching_clip_is_reported_for_search(self):
        with tempfile.TemporaryDirectory() as folder:
            clips = [{'uri': f'library://{i}.mp4', 'duration': 40.0, 'tags': ['family']} for i in range(12)]
            plan = {'scene_beats': [
                {'start': 0, 'end': 100, 'summary': 'a', 'stock_keywords': ['family']},
                {'start': 100, 'end': 200, 'summary': 'b', 'stock_keywords': ['parliament']}]}
            report = footage_select.select({'work': folder}, plan=plan, clips=clips)
            self.assertEqual(report['unmatched'], [2])
            self.assertEqual(report['missing_themes'], ['parliament'])


class Stages(unittest.TestCase):
    def test_footage_stage_uses_code_not_ai(self):
        with tempfile.TemporaryDirectory() as tmp:
            context = {'work': tmp}
            with patch.object(server, 'get_run', return_value=context), patch.object(server, 'update_stage') as update, \
                 patch.object(server, 'stock_inventory'), patch.object(server, 'record_selection'), \
                 patch.object(server.footage_select, 'select', return_value={'scenes': [1], 'library_clips': 9, 'rounds': 1}), \
                 patch.object(server, 'stage_files'), patch.object(server, 'run_bounded') as ai:
                server.run_stage('fixture', 'footage')
            ai.assert_not_called()
            self.assertEqual(update.call_args.kwargs['status'], 'succeeded')

    def test_produce_renders_without_any_ai_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(server, 'get_run', return_value={'work': tmp}), patch.object(server, 'update_stage') as update, \
                 patch.object(server.packaging, 'template'), patch.object(server, 'run_media') as render, \
                 patch.object(server, 'stage_files'), patch.object(server, 'run_bounded') as ai:
                server.run_stage('fixture', 'produce')
            render.assert_called_once()
            ai.assert_not_called()
            self.assertEqual(update.call_args.kwargs['status'], 'succeeded')

    def test_qc_stage_never_calls_ai(self):
        report = {'passed': True, 'issues': [], 'checks': {}}
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(server, 'get_run', return_value={'work': tmp}), patch.object(server, 'update_stage') as update, \
                 patch.object(server.qc_checks, 'run', return_value=(report, [])), \
                 patch.object(server.qc_checks, 'code_only', return_value={'passed': True, 'issues': [], 'warnings': ['x: y']}), \
                 patch.object(server, 'stage_files'), patch.object(server, 'finalize', return_value={'delivered': True}), \
                 patch.object(server, 'run_bounded') as ai:
                server.run_stage('fixture', 'qc')
            ai.assert_not_called()
            self.assertEqual(update.call_args.kwargs['delivery'], {'delivered': True})


if __name__ == '__main__':
    unittest.main()
