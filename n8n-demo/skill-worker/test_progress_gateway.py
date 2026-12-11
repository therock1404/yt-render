import unittest
import urllib.error
from unittest import mock

import progress_server

RUN = {'stages': {'produce': {'status': 'running'}}}


class SlowWorker(unittest.TestCase):
    def ask(self, error):
        with mock.patch.object(progress_server.urllib.request, 'urlopen', side_effect=error), \
                mock.patch.object(progress_server, 'load_run', return_value=RUN):
            return progress_server.worker_status('a' * 24, 'produce')

    def test_timeout_is_answered_from_the_state_file(self):
        for error in (TimeoutError('timed out'), urllib.error.URLError(TimeoutError('timed out'))):
            self.assertEqual(self.ask(error), {'run_id': 'a' * 24, 'stage': 'produce', 'status': 'running', 'terminal': False})

    def test_worker_that_is_down_still_errors(self):
        with self.assertRaises(urllib.error.URLError):
            self.ask(urllib.error.URLError(ConnectionRefusedError()))


if __name__ == '__main__':
    unittest.main()
