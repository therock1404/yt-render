import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import server


def make_run(state, name, work, sha='s1', analyze='succeeded', files=True, created='2026-12-09T01:00:00'):
    work.mkdir(parents=True)
    if files:
        for n in server.CARRY_OVER:
            (work / n).write_text(name, encoding='utf-8')
    (state / f'{name}.json').write_text(json.dumps({
        'channel_key': 'kenh-4', 'source_sha256': sha, 'work': str(work), 'created_at': created,
        'stages': {'analyze': {'status': analyze}}}), encoding='utf-8')


class CarryOver(unittest.TestCase):
    def test_reuses_newest_finished_analysis_for_same_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            state = tmp / 'state'
            state.mkdir()
            make_run(state, 'old', tmp / 'w_old', created='2026-12-09T01:00:00')
            make_run(state, 'newer', tmp / 'w_newer', created='2026-12-09T02:00:00')
            make_run(state, 'other_source', tmp / 'w_other', sha='s2', created='2026-12-09T03:00:00')
            make_run(state, 'failed', tmp / 'w_failed', analyze='failed', created='2026-12-09T04:00:00')
            make_run(state, 'partial', tmp / 'w_partial', files=False, created='2026-12-09T05:00:00')
            fresh = tmp / 'w_fresh'
            fresh.mkdir()
            with patch.object(server, 'STATE', state):
                copied = server.carry_over(fresh, 'kenh-4', 's1')
                self.assertEqual(sorted(copied), sorted(server.CARRY_OVER))
                self.assertEqual((fresh / 'content_plan.json').read_text(encoding='utf-8'), 'newer')
                self.assertEqual(server.carry_over(tmp / 'w_none', 'kenh-9', 's1'), [])


if __name__ == '__main__':
    unittest.main()
