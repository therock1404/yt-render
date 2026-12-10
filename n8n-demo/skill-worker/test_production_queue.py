import tempfile
import unittest
from pathlib import Path

from production_queue import ProductionQueue, QueueError


class ProductionQueueTests(unittest.TestCase):
    def test_failed_ticket_reconciles_only_verified_delivered_repair(self):
        import json
        first = self.enqueue('Video01', '238')
        run = self.queue.start(first['ticket_id'])
        state = self.runs[run['run_id']]
        state['stages']['produce'] = {'status': 'failed', 'error': 'tool budget'}
        self.queue.sync()
        job = next(j for j in self.queue.data['jobs'] if j['ticket_id'] == first['ticket_id'])
        self.assertEqual(job['status'], 'failed')
        state['stages']['qc'] = {'status': 'succeeded', 'delivery': {'delivered': True}}
        self.queue.sync()
        self.assertEqual(job['status'], 'failed')
        root = Path(self.temp.name)
        files = [root / name for name in ['video.mp4', 'thumbnail.png', 'metadata.txt']]
        for path in files:path.write_bytes(b'valid test artifact')
        report = root / 'qc.json'
        keys = ['story_preserved','intro_outro_removed','last_spoken_line','subtitle_timing','footage_rights',
                'visual_relevance','thumbnail_vietnamese_text','metadata_accuracy','brand']
        report.write_text(json.dumps({'passed':True,'checks':dict.fromkeys(keys,True),'issues':[]}))
        state['stages']['qc']['delivery'].update(files=list(map(str,files)),qc=str(report))
        self.queue.sync()
        self.assertEqual(job['status'], 'succeeded')
        self.assertEqual(job['recovery']['prior_error'], 'tool budget')
        job.update(status='failed', error='direct skill handoff')
        job.pop('run_id')
        self.queue.data['jobs'].append({**job, 'ticket_id':'recovery-ticket', 'status':'succeeded', 'run_id':run['run_id']})
        self.queue.sync()
        self.assertEqual(job['status'], 'succeeded')
        self.assertEqual(job['run_id'], run['run_id'])
        self.assertEqual(job['recovery']['recovery_ticket'], 'recovery-ticket')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'queue.json'
        self.busy = None
        self.runs = {}
        self.calls = []
        self.queue = self.make_queue()

    def make_queue(self):
        return ProductionQueue(self.path, lambda run: self.runs[run],
            health=lambda: {'active': self.busy}, start_run=self.start,
            submit_stage=lambda run, stage: self.calls.append((run, stage)))

    def start(self, request):
        run_id = ('a' if request['episode'] == 'Video01' else 'b') * 24
        result = {'run_id': run_id, 'channel': '2', 'episode': request['episode'],
                  'work': 'fake', 'source_duration': 60, 'stages': {}}
        self.runs[run_id] = result
        return result

    def enqueue(self, episode, execution):
        return self.queue.enqueue({'channel_key': 'kenh-2', 'episode': episode, 'revision': '1', 'execution_id': execution})

    def test_fifo_holds_across_stage_gaps_and_restart(self):
        first = self.enqueue('Video01', '1')
        second = self.enqueue('Video02', '2')
        run = self.queue.start(first['ticket_id'])
        self.runs[run['run_id']]['stages']['analyze'] = {'status': 'succeeded'}
        self.queue = self.make_queue()
        self.assertFalse(self.queue.ticket(second['ticket_id'])['admitted'])
        self.assertTrue(self.queue.permit(run['run_id']))
        self.runs[run['run_id']]['stages']['qc'] = {'status': 'succeeded'}
        self.assertTrue(self.queue.ticket(second['ticket_id'])['admitted'])

    def test_adopts_live_run_without_starting_it(self):
        self.busy = 'c' * 24 + '/analyze'
        self.runs['c' * 24] = {'channel_key': 'kenh-2', 'episode': 'Video03', 'revision': '1', 'stages': {}}
        next_job = self.enqueue('Video02', '2')
        self.assertFalse(next_job['admitted'])
        self.assertEqual(self.queue.snapshot()['active']['run_id'], 'c' * 24)
        self.assertEqual(self.calls, [])
        self.busy = None
        self.assertFalse(self.queue.ticket(next_job['ticket_id'])['admitted'])

    def test_duplicates_and_unadmitted_stage_are_rejected(self):
        first = self.enqueue('Video01', '1')
        self.assertEqual(self.enqueue('Video01', '1')['ticket_id'], first['ticket_id'])
        with self.assertRaises(QueueError):
            self.enqueue('Video01', '3')
        with self.assertRaises(QueueError):
            self.queue.stage('b' * 24, 'analyze')
        self.assertEqual(self.calls, [])

    def test_failure_waits_for_worker_to_exit(self):
        first = self.enqueue('Video01', '1')
        run = self.queue.start(first['ticket_id'])
        second = self.enqueue('Video02', '2')
        self.busy = run['run_id'] + '/analyze'
        self.runs[run['run_id']]['stages']['analyze'] = {'status': 'failed'}
        self.assertFalse(self.queue.ticket(second['ticket_id'])['admitted'])
        self.busy = None
        self.assertTrue(self.queue.ticket(second['ticket_id'])['admitted'])

    def test_start_callback_can_check_permit_without_deadlock(self):
        first = self.enqueue('Video01', '1')
        run = self.queue.start(first['ticket_id'])
        self.queue.submit_stage = lambda run_id, stage: self.queue.permit(run_id)
        self.assertTrue(self.queue.stage(run['run_id'], 'analyze'))

    def test_same_source_cannot_be_queued_for_another_episode(self):
        self.queue.enqueue({'channel_key': 'kenh-2', 'episode': 'Video01', 'source_file': 'same.mp4', 'execution_id': '1'})
        with self.assertRaises(QueueError):
            self.queue.enqueue({'channel_key': 'kenh-2', 'episode': 'Video02', 'source_file': 'same.mp4', 'execution_id': '2'})

    def test_refill_gate_prevents_production_admission(self):
        self.assertTrue(self.queue.begin_maintenance('refill'))
        queued = self.enqueue('Video01', '1')
        self.assertFalse(queued['admitted'])
        self.queue.end_maintenance('refill')
        self.assertTrue(self.queue.ticket(queued['ticket_id'])['admitted'])

    def test_two_slots_and_fifo_survive_restart(self):
        requests = [{'channel_key': f'kenh-{i}', 'episode': 'Video01', 'source_file': f'{i}.mp4'} for i in range(1, 4)]
        batch = self.queue.enqueue_batch(requests, 'batch-1', 2)
        self.assertEqual([j['admitted'] for j in batch['jobs']], [True, True, False])
        restarted = self.make_queue()
        self.assertEqual(len(restarted.snapshot()['active_jobs']), 2)
        first = restarted.start(batch['jobs'][0]['ticket_id'])
        self.runs[first['run_id']]['stages']['qc'] = {'status': 'succeeded'}
        restarted.sync()
        self.assertTrue(restarted.ticket(batch['jobs'][2]['ticket_id'])['admitted'])
        self.assertEqual(len(restarted.snapshot()['active_jobs']), 2)

    def test_failed_batch_rolls_back_all_reservations_and_limit(self):
        before = self.queue.path.exists()
        with self.assertRaises(QueueError):
            self.queue.enqueue_batch([{'channel_key': 'kenh-2', 'episode': 'Video01', 'source_file': 'same'},
                                      {'channel_key': 'kenh-2', 'episode': 'Video02', 'source_file': 'same'}], 'batch', 2)
        self.assertEqual(self.queue.data['jobs'], [])
        self.assertEqual(self.queue.data['limit'], 1)
        self.assertEqual(self.queue.data['batches'], {})

    def test_limit_cannot_change_while_another_batch_is_active(self):
        self.enqueue('Video01', '1')
        with self.assertRaises(QueueError):
            self.queue.enqueue_batch([{'channel_key': 'kenh-3', 'episode': 'Video02'}], 'batch-2', 2)
        self.assertEqual(self.queue.data['limit'], 1)

    def test_resume_ignores_previous_failure_until_new_attempt_fails(self):
        self.runs['a' * 24] = {'run_id': 'a' * 24, 'stages': {'analyze': {'status': 'succeeded'},
                               'footage': {'status': 'failed', 'updated_at': 'old'}}}
        first = self.enqueue('Video01', '1')
        def resume(payload):
            return {'run_id': 'a' * 24}
        self.queue.start_run = resume
        self.queue.start(first['ticket_id'])
        self.assertTrue(self.queue.permit('a' * 24))
        self.runs['a' * 24]['stages']['footage'] = {'status': 'failed', 'updated_at': 'new'}
        self.assertFalse(self.queue.permit('a' * 24))

    def test_orchestrator_error_keeps_slot_until_external_worker_exits(self):
        first = self.enqueue('Video01', '1')
        run = self.queue.start(first['ticket_id'])
        second = self.enqueue('Video02', '2')
        self.busy = run['run_id'] + '/analyze'
        self.queue.fail(first['ticket_id'], 'poll timed out')
        self.assertFalse(self.queue.ticket(second['ticket_id'])['admitted'])
        self.busy = None
        self.assertTrue(self.queue.ticket(second['ticket_id'])['admitted'])


if __name__ == '__main__':
    unittest.main()
