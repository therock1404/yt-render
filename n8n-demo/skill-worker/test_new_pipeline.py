"""New pipeline: shared brief + cue-index cut plan, code footage selection, packaging, code-only QC. No paid calls."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import episode_brief
import footage_select
import packaging
import qc_checks
import server
import thumbnail_pattern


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


class Packaging(unittest.TestCase):
    def test_apply_writes_seo_copy_chapters_and_gemini_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            beats = [{'id': 0, 'start': 0.0, 'end': 300.0}, {'id': 1, 'start': 300.0, 'end': 600.0},
                     {'id': 9, 'start': 600.0, 'end': 605.0}, {'id': 2, 'start': 605.0, 'end': 900.0},
                     {'id': 3, 'start': 900.0, 'end': 1200.0}]
            (work / 'content_plan.json').write_text(json.dumps({'title': 'x', 'scene_beats': beats}), encoding='utf-8')
            answer = {'chosen_title': 'Sau 24 năm ở Mỹ, cả nhà bất ngờ phải rời đi trước Giáng sinh', 'primary_keyword': 'việt kiều mỹ',
                      'titles': [{'style': 'curiosity', 'text': 'A'}, {'style': 'drama', 'text': 'B'}],
                      'description_hook': 'Việt kiều Mỹ 24 năm bỗng nhận lệnh rời đi.', 'description_body': 'Đoạn mô tả. ' * 20,
                      'chapters': [{'beat': b['id'], 'label': f'Phần {b["id"]}'} for b in beats],
                      'hashtags': ['#DinhCuMy', 'NgheVietBonPhuong'], 'tags': ['a', 'b'], 'pinned_comment': 'Bạn sẽ chọn gì?',
                      'thumbnail': {'headline': '24 năm ở Mỹ', 'subline': 'phải rời đi?', 'badge': 'trước Giáng sinh',
                                    'scene_en': 'A Vietnamese couple in their 50s in a furniture shop.'},
                      'disclosure': 'Kể lại từ video nguồn đã được cho phép.'}
            packaging.apply({'work': tmp, 'channel': '2', 'channel_name': 'Nghề Việt Bốn Phương'}, answer)
            metadata = json.loads((work / 'metadata.json').read_text(encoding='utf-8'))
            text = (work / 'upload_metadata.txt').read_text(encoding='utf-8')
        self.assertEqual(metadata['hashtags'][0], '#NgheVietBonPhuong')
        self.assertEqual(len([h for h in metadata['hashtags'] if h.casefold() == '#nghevietbonphuong']), 1)
        self.assertEqual(metadata['chapters'][0], '00:00 Phần 0')
        self.assertNotIn('Phần 9', ' '.join(metadata['chapters']))  # under 10 s: merged away
        self.assertLess(text.index('Đoạn mô tả'), text.index('Kể lại từ video nguồn'))
        self.assertIn('PROMPT THUMBNAIL', text)
        self.assertIn('"24 NĂM Ở MỸ"', text)
        self.assertIn(packaging.design({'channel': '2'})['layout'], text)  # no source template: generic layout
        self.assertNotIn('ẢNH MẪU', text)
        self.assertFalse(qc_checks.check_metadata(metadata))

    def test_prompt_follows_source_thumbnail_template(self):
        pattern = {'composition': 'text stacked on the left, crying man close-up on the right', 'subject': 'middle-aged man crying',
                   'background': 'blurred beige', 'palette': 'red yellow purple text with white outline', 'text_layout': 'four stacked lines, one colour each',
                   'graphics': 'heavy outlines', 'mood': 'tragic', 'click_drivers': 'tears plus curiosity hook',
                   'sample_text': 'ĐẮNG LÒNG', 'headline_words': 5, 'subline_words': 9}
        spec = {'headline': 'bỏ nhà 24 năm', 'subline': 'ngày về ai cũng lặng người', 'badge': '', 'scene_en': 'A Vietnamese woman, 60, at a gate.'}
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'thumbnail_pattern.json').write_text(json.dumps(pattern, ensure_ascii=False), encoding='utf-8')
            context = {'work': tmp, 'channel': '15', 'channel_name': 'Tâm Tình Đất Khách', 'source_thumbnail': 'x.jpg'}
            text = packaging.thumbnail_prompt(context, spec, 'Kenh15_Video01_source_thumbnail.jpg')
            task = packaging.thumbnail_task(context)
            direction = packaging.thumbnail_direction(context, packaging.design(context))
        self.assertIn('Kenh15_Video01_source_thumbnail.jpg', text)
        self.assertIn('text stacked on the left', text)
        self.assertIn('"BỎ NHÀ 24 NĂM"', text)
        self.assertIn('four stacked lines', text)  # lettering style follows the template
        self.assertIn('headline 4-6 words', task)
        self.assertIn('subline 8-10 words', task)
        self.assertIn('do NOT reuse', direction)

    def test_pattern_analysis_is_cached_and_failure_is_not_fatal(self):
        value = {'composition': 'a', 'text_layout': 'b', 'subject': 'c', 'background': 'd', 'palette': 'e', 'graphics': 'f',
                 'mood': 'g', 'click_drivers': 'h', 'sample_text': 'i', 'headline_words': 3, 'subline_words': 0}
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / 's.jpg'
            image.write_bytes(bytes([0xff, 0xd8]) + b'0' * 100)
            context = {'work': tmp, 'source_thumbnail': str(image)}
            reply = lambda model, key, body: {'candidates': [{'content': {'parts': [{'text': json.dumps(value)}]}}]}
            with patch.dict('os.environ', {'GEMINI_API_KEY': 'k'}):
                self.assertEqual(thumbnail_pattern.ensure(context, post=reply)['composition'], 'a')
                self.assertEqual(thumbnail_pattern.ensure(context, post=lambda *a: 1 / 0)['composition'], 'a')  # cached
            (Path(tmp) / 'thumbnail_pattern.json').unlink()
            with patch.dict('os.environ', {'GEMINI_API_KEY': ''}):
                self.assertIsNone(thumbnail_pattern.ensure(context))
            self.assertTrue((Path(tmp) / 'thumbnail_pattern_error.txt').is_file())
            self.assertIsNone(thumbnail_pattern.ensure({'work': tmp, 'source_thumbnail': ''}))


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

    def test_completed_package_resumes_render_without_ai(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            for name in ('upload_metadata.txt', 'episode_brief.json'):
                (work / name).write_text('{}')
            (work / 'metadata.json').write_text(json.dumps({'title': 'T'}))
            (work / 'package-response.json').write_text(json.dumps({'status': 'completed'}))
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
                 patch.object(server.qc_checks, 'code_only', return_value={'passed': True, 'issues': []}), \
                 patch.object(server, 'stage_files'), patch.object(server, 'finalize', return_value={'delivered': True}), \
                 patch.object(server, 'run_bounded') as ai:
                server.run_stage('fixture', 'qc')
            ai.assert_not_called()
            self.assertEqual(update.call_args.kwargs['delivery'], {'delivered': True})


if __name__ == '__main__':
    unittest.main()
