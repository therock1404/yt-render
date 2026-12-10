import json
import tempfile
import unittest
from pathlib import Path

import ai_providers
import video_ai_budget


class AiOrder(unittest.TestCase):
    def test_choose_fixed_priority(self):
        self.assertEqual(ai_providers.choose(['Codex CLI', 'Gemini', 'Claude CLI']), ['gemini', 'claude', 'codex'])
        self.assertEqual(ai_providers.choose('Claude CLI'), ['claude'])
        self.assertEqual(ai_providers.choose(['Codex CLI', 'Claude CLI']), ['claude', 'codex'])
        self.assertIsNone(ai_providers.choose([]))
        self.assertIsNone(ai_providers.choose(None))
        with self.assertRaises(ValueError):
            ai_providers.choose(['Bard'])

    def test_order_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(video_ai_budget._order(tmp))
            (Path(tmp) / 'ai_order.json').write_text(json.dumps(['claude', 'codex']))
            self.assertEqual(video_ai_budget._order(tmp), ['claude', 'codex'])

    def test_run_agent_uses_order_and_ignores_quota_only(self):
        seen = []

        def fake_monitor(name, *a, **k):
            seen.append(name)
            return {'reason': '', 'completed': False, 'events': [], 'log_tail': 'usage limit reached', 'overloaded': False}
        original = (ai_providers._monitor, ai_providers.executable, ai_providers.environment, ai_providers.command)
        ai_providers._monitor = fake_monitor
        ai_providers.executable = lambda spec: 'x'
        ai_providers.environment = lambda name, spec: {}
        ai_providers.command = lambda *a: []
        try:
            with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ai_providers.ProviderUnavailable):
                (Path(tmp) / 's.json').write_text('{}')
                ai_providers.run_agent('analyze', 'p', cwd=tmp, schema=Path(tmp) / 's.json', answer=str(Path(tmp) / 'a.json'),
                                       log=str(Path(tmp) / 'l.log'), thinking='low', ai_seconds=1, tool_calls=1,
                                       order=['claude', 'codex'])
        finally:
            ai_providers._monitor, ai_providers.executable, ai_providers.environment, ai_providers.command = original
        self.assertEqual(seen[0], 'claude')
        self.assertIn('codex', seen)
        self.assertNotIn('gemini', seen)


if __name__ == '__main__':
    unittest.main()
