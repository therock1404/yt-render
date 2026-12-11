import json
import tempfile
import unittest
from pathlib import Path

import qc_checks as qc


def srt(cues):
    def ts(v):
        h, rest = divmod(v, 3600)
        m, s = divmod(rest, 60)
        return f'{int(h):02}:{int(m):02}:{int(s):02},{int(round((s % 1) * 1000)):03}'
    return '\n\n'.join(f'{i + 1}\n{ts(a)} --> {ts(b)}\n{t}' for i, (a, b, t) in enumerate(cues)) + '\n'


PLAN = {'keep_ranges': [{'start': 0, 'end': 100}],
        'removed_ranges': [{'start': 100, 'end': 120, 'reason': 'outro'}],
        'expected_last_story_line': 'và họ đã sống bên nhau trọn đời'}


class CodeChecks(unittest.TestCase):
    def test_story_gap_must_be_documented(self):
        self.assertTrue(qc.check_story(PLAN, 120)['passed'])
        plan = {**PLAN, 'removed_ranges': []}
        self.assertFalse(qc.check_story(plan, 120)['passed'])

    def test_outro_leak_detected(self):
        source = [{'start': 101, 'end': 105, 'text': 'Đừng quên đăng ký kênh để nghe thêm chuyện'}]
        clean = [{'start': 95, 'end': 99, 'text': 'và họ đã sống bên nhau trọn đời'}]
        self.assertTrue(qc.check_outro(PLAN, source, clean)['passed'])
        self.assertFalse(qc.check_outro(PLAN, source, clean + source)['passed'])

    def test_last_line(self):
        good = [{'start': 95, 'end': 97, 'text': 'và họ đã sống'}, {'start': 97, 'end': 99, 'text': 'bên nhau trọn đời.'}]
        self.assertTrue(qc.check_last_line(PLAN, good)['passed'])
        cut = [{'start': 95, 'end': 97, 'text': 'nhưng rồi một ngày kia'}]
        self.assertFalse(qc.check_last_line(PLAN, cut)['passed'])

    def test_outro_quote_of_retained_story_is_not_a_leak(self):
        phrase='cửa nhà giam lạnh lẽo.'
        retained={'start':30,'end':32,'text':phrase}
        removed={'start':101,'end':103,'text':phrase}
        source=[retained,removed]
        self.assertTrue(qc.check_outro(PLAN,source,[retained])['passed'])
        self.assertFalse(qc.check_outro(PLAN,source,[retained,removed])['passed'])

    def test_subtitles(self):
        ok = [{'start': 0, 'end': 2, 'text': 'a'}, {'start': 2, 'end': 99, 'text': 'b'}]
        self.assertFalse(qc.check_subtitles(ok, 100)['passed'])  # 97s cue is overlong
        ok[1]['end'] = 9
        self.assertFalse(qc.check_subtitles(ok, 100)['passed'])  # stops 91s early
        ok = [{'start': 0, 'end': 5, 'text': 'a'}, {'start': 3, 'end': 98, 'text': 'b'}]
        self.assertFalse(qc.check_subtitles(ok, 100)['passed'])
        good = [{'start': 90, 'end': 95, 'text': 'a'}, {'start': 95, 'end': 99.5, 'text': 'b'}]
        self.assertTrue(qc.check_subtitles(good, 100)['passed'])

    def test_story_ending_before_explicit_disclosure(self):
        plan = {**PLAN, 'keep_ranges': [{'start': 0, 'end': 100},
                {'start': 110, 'end': 118, 'reason': 'Giữ công bố chuyện hư cấu'}]}
        cues = [{'start': 97, 'end': 100, 'text': PLAN['expected_last_story_line']},
                {'start': 100, 'end': 108, 'text': 'Đây là chuyện hư cấu'}]
        self.assertTrue(qc.check_last_line(plan, cues)['passed'])
        self.assertFalse(qc.check_last_line(plan, [{**cues[0], 'text': 'thiếu câu kết'}, cues[1]])['passed'])
        plan['keep_ranges'][1]['reason'] = 'Giữ diễn biến tiếp theo'
        self.assertFalse(qc.check_last_line(plan, cues)['passed'])

    def test_rights(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, footage = Path(tmp) / 'lib', Path(tmp) / 'footage'
            (root / 'provenance').mkdir(parents=True)
            footage.mkdir()
            (root / 'provenance/p1.json').write_text('{}', encoding='utf-8')
            (footage / 'channel-stock-selection.json').write_text(json.dumps([
                {'uri': 'library://p1.mp4', 'creator': 'A', 'source_url': 'https://x', 'evidence': 'provenance/p1.json', 'library_root': str(root)}]), encoding='utf-8')
            ctx = {'footage': str(footage)}
            self.assertTrue(qc.check_rights(ctx, {'scenes': [{'files': ['library://p1.mp4']}]})['passed'])
            self.assertFalse(qc.check_rights(ctx, {'scenes': [{'files': ['library://p2.mp4']}]})['passed'])

    def test_srt_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'a.srt'
            path.write_text(srt([(0, 1.5, 'xin chào'), (1.5, 3, 'tạm biệt')]), encoding='utf-8')
            cues = qc.parse_srt(path)
            self.assertEqual([c['text'] for c in cues], ['xin chào', 'tạm biệt'])
            self.assertAlmostEqual(cues[1]['end'], 3)

    def test_merge_requires_ai_and_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            code = {'passed': True, 'issues': [], 'checks': {k: {'passed': True, 'evidence': 'ok'} for k in qc.CODE_KEYS}}
            ai = {'passed': True, 'checks': {k: True for k in qc.AI_KEYS}, 'evidence': {k: 'seen' for k in qc.AI_KEYS}, 'issues': []}
            (work / 'editorial_qc.json').write_text(json.dumps(ai), encoding='utf-8')
            merged = qc.merge({'work': str(work)}, code)
            self.assertTrue(merged['passed'])
            self.assertEqual(set(merged['checks']), set(qc.CODE_KEYS + qc.AI_KEYS))
            ai['checks']['visual_relevance'] = False
            (work / 'editorial_qc.json').write_text(json.dumps(ai), encoding='utf-8')
            self.assertFalse(qc.merge({'work': str(work)}, code)['passed'])


class WarnOnly(unittest.TestCase):
    def report(self, **failed):
        checks = {k: {'passed': k not in failed, 'issues': failed.get(k, []), 'evidence': 'e'} for k in qc.CODE_KEYS}
        issues = [f'{k}: {i}' for k, v in failed.items() for i in v]
        return {'passed': not issues, 'checks': checks, 'issues': issues, 'warnings': issues}

    def test_findings_are_warnings_and_do_not_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'scene_plan.json').write_text('{"scenes": []}', encoding='utf-8')
            result = qc.code_only({'work': tmp}, self.report(subtitle_timing=['bad cue']))
        self.assertTrue(result['passed'])
        self.assertEqual(result['issues'], [])
        self.assertTrue(all(result['checks'].values()))
        self.assertTrue(any('bad cue' in w for w in result['warnings']))
        self.assertTrue(all(result['evidence'].values()))


if __name__ == '__main__':
    unittest.main()
