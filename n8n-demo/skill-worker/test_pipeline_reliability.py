"""Regression tests for stock gaps and render orchestration; no paid calls."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import footage_coverage
import server
import video_ai_budget
import media


class ReliabilityTests(unittest.TestCase):
    def test_delivery_keeps_editable_sources_and_removes_only_empty_legacy_folder(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            for name in ('inputs', 'working', 'footage', 'deliverables'):
                (project / name).mkdir()
            script = project / 'working/edit.py'
            script.write_text('editable source')
            outputs = {}
            for name in ('Kenh2_Video03.mp4', 'Kenh2_Video03_thumbnail_v2.png', 'upload_metadata.txt'):
                path = project / name
                path.write_text('verified final fixture')
                outputs[name] = path
            report = server.cleanup_episode(project, outputs)
            self.assertEqual(script.read_text(), 'editable source')
            self.assertTrue((project / 'inputs').is_dir())
            self.assertTrue((project / 'footage').is_dir())
            self.assertFalse((project / 'deliverables').exists())
            self.assertEqual(report['removed'], ['deliverables'])

    def test_unchanged_json_preserves_render_cache_signature(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'timings.json'
            media.write(path, {'timings': [1, 2]})
            with patch.object(media.os, 'replace') as replace:
                media.write(path, {'timings': [1, 2]})
            replace.assert_not_called()

    def test_atomic_write_retries_windows_reader_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'progress.json'
            original = media.os.replace
            calls = []
            def replace(source, target):
                calls.append(source)
                if len(calls) < 3:
                    raise PermissionError('Windows reader lock')
                return original(source, target)
            with patch.object(media.os, 'replace', side_effect=replace), patch.object(media.time, 'sleep'):
                media.write(path, {'percent': 42})
            self.assertEqual(json.loads(path.read_text()), {'percent': 42})
            self.assertEqual(len(calls), 3)

    def test_progress_write_failure_does_not_abort_render(self):
        with patch.object(media, 'write', side_effect=PermissionError('reader lock')), patch('builtins.print') as log:
            media.render_progress('work', 42, 'rendering')
            log.assert_called_once()

    def test_resume_rejects_success_state_whose_artifacts_are_gone(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, 'revision'):
                server.validate_resume({'work': directory, 'stages': {'analyze': {'status': 'succeeded'}}})
            work = Path(directory)
            for name in ['context.json', *server.REQUIRED_ARTIFACTS['analyze']]:
                (work / name).write_text('{}')
            server.validate_resume({'work': directory, 'stages': {'analyze': {'status': 'succeeded'}}})

    def test_string_encoded_plan_is_reported_for_repair(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            (work / 'content_plan.json').write_text(json.dumps({'keep_ranges': [{'start': 0, 'end': 10}]}))
            (work / 'scene_plan.json').write_text(json.dumps('{"scenes":[]}'))
            with self.assertRaisesRegex(ValueError, 'scenes array'):
                footage_coverage.check_plan({'work': directory})
            self.assertFalse(json.loads((work / 'coverage_report.json').read_text())['sufficient'])

    def test_missing_download_is_an_actionable_gap(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            (work / 'content_plan.json').write_text(json.dumps({'keep_ranges': [{'start': 0, 'end': 40}]}))
            (work / 'scene_plan.json').write_text(json.dumps({'scenes': [
                {'start': 0, 'end': 40, 'summary': 'Family', 'files': ['missing.mp4']}]}))
            with patch('media.resolve_stock', side_effect=ValueError('download failed')):
                report = footage_coverage.check_plan({'work': directory})
            self.assertFalse(report['sufficient'])
            self.assertEqual(report['missing'][0]['file'], 'missing.mp4')
            self.assertEqual(report['gaps'][0]['additional_unique_seconds'], 40)
            self.assertTrue((work / 'coverage_report.json').is_file())

    def test_timeline_gap_cannot_pass_capacity_check(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            (work / 'content_plan.json').write_text(json.dumps({'keep_ranges': [{'start': 0, 'end': 10}]}))
            (work / 'scene_plan.json').write_text(json.dumps({'scenes': [
                {'start': 1, 'end': 10, 'files': ['a.mp4']}]}))
            with patch('media.resolve_stock', return_value=Path('fixture')), patch('media.probe', return_value={'format': {'duration': '20'}}):
                report = footage_coverage.check_plan({'work': directory})
            self.assertFalse(report['sufficient'])
            self.assertTrue(report['timeline_issues'])

    def test_usage_sums_all_completed_turns(self):
        events = [{'type': 'turn.completed', 'usage': {'input_tokens': 100, 'output_tokens': 10}},
                  {'type': 'turn.completed', 'usage': {'input_tokens': 200, 'cached_input_tokens': 50, 'output_tokens': 20}}]
        self.assertEqual(video_ai_budget.inspect_events(events, {'tool_calls': 36})['usage'],
                         {'input_tokens': 300, 'cached_input_tokens': 50, 'output_tokens': 30})


if __name__ == '__main__':
    unittest.main()
