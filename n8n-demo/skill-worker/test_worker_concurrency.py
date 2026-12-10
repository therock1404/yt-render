"""Worker admission tests; no subprocess, AI, transcription or render is started."""
import io
import json
import unittest
from unittest.mock import patch

import server


class WorkerConcurrencyTests(unittest.TestCase):
    def test_two_distinct_runs_can_start_and_third_waits(self):
        runs = {char * 24: {'run_id': char * 24, 'stages': {}} for char in 'abc'}
        original = server.ACTIVE
        server.ACTIVE = {}
        self.addCleanup(setattr, server, 'ACTIVE', original)
        def permit(*args, **kwargs):
            return io.BytesIO(json.dumps({'allowed': True, 'limit': 2}).encode())
        with patch.object(server, 'get_run', side_effect=lambda run: runs[run]), \
             patch.object(server, 'write'), \
             patch.object(server.urllib.request, 'urlopen', side_effect=permit), \
             patch.object(server.threading, 'Thread') as thread:
            server.submit('a' * 24, 'analyze')
            server.submit('b' * 24, 'analyze')
            self.assertEqual(set(server.ACTIVE), {'a' * 24, 'b' * 24})
            self.assertEqual(thread.call_count, 2)
            server.submit('a' * 24, 'analyze')
            self.assertEqual(thread.call_count, 2)
            with self.assertRaises(RuntimeError):
                server.submit('c' * 24, 'analyze')
            self.assertEqual(thread.call_count, 2)


if __name__ == '__main__':
    unittest.main()
