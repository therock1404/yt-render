import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import ai_providers as providers
import video_ai_budget as budget


class VideoBudgetTests(unittest.TestCase):
    def test_qc_extra_review_requires_verified_repair_and_is_single_use(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / 'repair.json'
            grant_path = root / 'run-qc.json'
            grant = {'authorized': True, 'attempt': 3, 'kind': 'verified_media_repair',
                     'repair_manifest': str(manifest)}
            with patch.object(budget, 'GRANTS', root):
                budget.save(grant_path, grant)
                self.assertIsNone(budget.authorized_grant(Path('run'), 'qc', 2)[1])
                budget.save(manifest, {'status': 'verified', 'audio_packet_hash': 'SHA256=unchanged'})
                self.assertIsNotNone(budget.authorized_grant(Path('run'), 'qc', 2)[1])
                self.assertIsNone(budget.authorized_grant(Path('run'), 'qc', 3)[1])
                budget.save(grant_path, {**grant, 'used': True})
                self.assertIsNone(budget.authorized_grant(Path('run'), 'qc', 2)[1])

    def test_legacy_tool_free_quota_failure_does_not_consume_a_repair_attempt(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / 'qc.log'
            log.write_text('\n'.join(json.dumps(event) for event in [
                {'type': 'turn.failed', 'error': {'message': 'You have hit your usage limit'}},
                {'type': 'attempt.started', 'provider': 'codex'},
                {'type': 'turn.completed', 'usage': {'input_tokens': 1000}}]))
            ledger = {'attempts': 2, 'cumulative_usage': {'input_tokens': 1000}, 'cumulative_tool_calls': 3}
            budget.reconcile_legacy_unavailable(ledger, log)
            self.assertEqual(ledger['attempts'], 1)
            self.assertEqual(ledger['legacy_unavailable_attempts_not_counted'], 1)
            self.assertEqual(ledger['cumulative_usage']['input_tokens'], 1000)
            self.assertEqual(ledger['cumulative_tool_calls'], 3)
            budget.reconcile_legacy_unavailable(ledger, log)
            self.assertEqual(ledger['attempts'], 1)

    def test_one_time_grant_is_scoped_to_run_stage_and_exact_attempt(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(budget, 'GRANTS', root):
                path = root / 'run1-footage.json'
                budget.save(path, {'authorized': True, 'attempt': 3, 'used': False})
                self.assertIsNotNone(budget.authorized_grant(Path('run1'), 'footage', 2)[1])
                self.assertIsNone(budget.authorized_grant(Path('run2'), 'footage', 2)[1])
                self.assertIsNone(budget.authorized_grant(Path('run1'), 'qc', 2)[1])
                self.assertIsNone(budget.authorized_grant(Path('run1'), 'footage', 3)[1])
                budget.save(path, {'authorized': True, 'attempt': 3, 'used': True})
                self.assertIsNone(budget.authorized_grant(Path('run1'), 'footage', 2)[1])
    def exercise(self, completed, seconds):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            spec = {'cwd': work, 'schema': work / 'schema.json', 'answer': work / 'analyze-response.json'}
            proc = MagicMock()
            proc.pid, proc.returncode = 999, 0
            proc.poll.return_value = None
            config = {'order': ['codex'], 'stages': {}, 'providers': {'codex': {'enabled': True, 'command': 'codex.exe', 'model': 'gpt-6-sol', 'auth': 'login'}}}
            def launch(args, **kwargs):
                self.assertEqual(args[args.index('--model') + 1], 'gpt-6-sol')
                self.assertIn('model_reasoning_effort="low"', args)
                if completed:
                    for i in range(13):
                        kwargs['stdout'].write(json.dumps({'type': 'item.started', 'item': {'type': 'command_execution', 'id': str(i)}}) + '\n')
                    kwargs['stdout'].write(json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 90000, 'output_tokens': 9000}}) + '\n')
                    kwargs['stdout'].flush()
                    spec['answer'].write_text('{"status":"completed","message":"ok","issues":[]}', encoding='utf-8')
                return proc
            with patch.object(providers, 'load_config', return_value=config), \
                 patch.object(providers, 'executable', return_value='codex.exe'), \
                 patch.object(providers.subprocess, 'Popen', side_effect=launch), \
                 patch.object(providers.subprocess, 'run') as kill, \
                 patch.object(providers.time, 'sleep'), \
                 patch.object(providers.time, 'monotonic', side_effect=[0, seconds, seconds + 1, seconds + 2]):
                if completed:
                    budget.run_bounded(spec, 'fixture', 'analyze', work, work / 'analyze.log', lambda pid: None)
                    kill.assert_not_called()
                else:
                    with self.assertRaisesRegex(RuntimeError, 'trần thời gian'):
                        budget.run_bounded(spec, 'fixture', 'analyze', work, work / 'analyze.log', lambda pid: None)
                    kill.assert_called_once()
            return json.loads((work / 'analyze-budget.json').read_text(encoding='utf-8'))

    def test_finished_result_wins_over_all_limits(self):
        ledger = self.exercise(True, 1000)
        self.assertEqual(ledger['status'], 'finished')
        self.assertEqual(ledger['provider'], 'codex')
        self.assertTrue(ledger['usage_warning'])

    def test_unfinished_agent_is_stopped_at_deadline(self):
        self.assertEqual(self.exercise(False, 1000)['status'], 'budget_exceeded')

    def test_exhausted_attempts_do_not_start_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            budget.save(work / 'qc-budget.json', {'attempts': 2})
            with patch.object(providers.subprocess, 'Popen') as launch:
                with self.assertRaisesRegex(RuntimeError, '2 lượt'):
                    budget.run_bounded({}, '', 'qc', work, work / 'qc.log', lambda pid: None)
            launch.assert_not_called()

    def test_all_providers_unavailable_keeps_attempt(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            spec = {'cwd': work, 'schema': work / 's.json', 'answer': work / 'qc-response.json'}
            config = {'order': ['codex', 'claude'], 'stages': {}, 'providers': {
                'codex': {'enabled': True, 'command': 'none-codex'}, 'claude': {'enabled': True, 'command': 'none-claude'}}}
            with patch.object(providers, 'load_config', return_value=config):
                with self.assertRaisesRegex(RuntimeError, 'Không AI provider'):
                    budget.run_bounded(spec, 'x', 'qc', work, work / 'qc.log', lambda pid: None)
            ledger = json.loads((work / 'qc-budget.json').read_text(encoding='utf-8'))
            self.assertEqual(ledger['attempts'], 0)
            self.assertEqual(ledger['status'], 'provider_unavailable')


class ProviderTests(unittest.TestCase):
    def test_stage_override_and_disabled(self):
        config = {'order': ['codex', 'claude', 'gemini'], 'stages': {'brand-qc': ['gemini', 'codex'], 'qc': ['claude']},
                  'providers': {'codex': {'enabled': True}, 'claude': {'enabled': True}, 'gemini': {'enabled': False}}}
        self.assertEqual(providers.chain('analyze', config), ['codex', 'claude'])
        self.assertEqual(providers.chain('brand-qc-2', config), ['codex'])
        self.assertEqual(providers.chain('qc', config), ['claude'])

    def test_api_key_required_from_env(self):
        with patch.dict(providers.os.environ, {}, clear=True):
            with self.assertRaises(providers.ProviderUnavailable):
                providers.environment('claude', {'auth': 'api_key', 'api_key_env': 'ANTHROPIC_API_KEY'})
        with patch.dict(providers.os.environ, {'MY_KEY': 'k'}, clear=True):
            env = providers.environment('codex', {'auth': 'api_key', 'api_key_env': 'MY_KEY'})
            self.assertEqual(env['CODEX_API_KEY'], 'k')

    def test_falls_back_after_usage_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            answer = work / 'a.json'
            (work / 's.json').write_text('{}', encoding='utf-8')
            config = {'order': ['codex', 'claude'], 'stages': {}, 'providers': {
                'codex': {'enabled': True, 'command': 'codex.exe', 'auth': 'login'},
                'claude': {'enabled': True, 'command': 'claude', 'auth': 'login', 'model': 'm'}}}
            procs = []
            def launch(args, **kwargs):
                proc = MagicMock(pid=1)
                if args[0] == 'codex.exe':
                    kwargs['stdout'].write('{"type":"turn.failed","error":{"message":"You have hit your usage limit"}}\n')
                    proc.poll.return_value, proc.returncode = 1, 1
                else:
                    self.assertIn('-p', args)
                    kwargs['stdout'].write(json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'id': 't1'}]}}) + '\n')
                    kwargs['stdout'].write(json.dumps({'type': 'result', 'is_error': False, 'usage': {'input_tokens': 10, 'cache_read_input_tokens': 5, 'output_tokens': 3},
                                                       'result': 'Done.\n{"status":"completed","message":"ok","issues":[]}'}) + '\n')
                    proc.poll.return_value, proc.returncode = 0, 0
                kwargs['stdout'].flush()
                procs.append(args[0])
                return proc
            with patch.object(providers, 'load_config', return_value=config), \
                 patch.object(providers, 'executable', side_effect=lambda spec: spec['command']), \
                 patch.object(providers.subprocess, 'Popen', side_effect=launch), \
                 patch.object(providers.time, 'sleep'):
                result = providers.run_agent('qc', 'p', cwd=work, schema=work / 's.json', answer=answer, log=work / 'qc.log',
                                             thinking='low', ai_seconds=100, tool_calls=5)
            self.assertEqual(procs, ['codex.exe', 'claude'])
            self.assertEqual(result['provider'], 'claude')
            self.assertEqual(result['usage'], {'input_tokens': 15, 'cached_input_tokens': 5, 'output_tokens': 3})
            self.assertEqual(json.loads(answer.read_text(encoding='utf-8'))['status'], 'completed')
            self.assertIn('usage limit', result['skipped'][0])

    def test_final_json_extraction(self):
        self.assertEqual(providers.final_json('x {"a":1} then ```json\n{"status":"blocked","issues":[]}\n```')['status'], 'blocked')


if __name__ == '__main__':
    unittest.main()
