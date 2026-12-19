"""Progress, native n8n form choices, and durable whole-video admission gateway."""
import hashlib
import json
import re
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from progress import summarize
from production_queue import ProductionQueue, QueueError
import production_form
import transfers
from source_fetch import SourceFetch, video_id_of
import channel_create
import ai_providers

ROOT = Path(__file__).resolve().parent
PORT = 9282
QUEUE = None
FETCH = None


def load_run(run_id):
    return json.loads((ROOT / 'state' / f'{run_id}.json').read_text(encoding='utf-8-sig'))


def reserved_sources(execution=None):
    QUEUE.sync()
    with QUEUE.lock:
        reserved = set()
        for job in QUEUE.data['jobs']:
            if job['status'] in ('failed', 'cancelled') or (execution and job.get('execution_id') == execution):
                continue
            request = job['request']
            source = request.get('source_file')
            if not source and not request.get('video_id') and job.get('run_id') and job['status'] != 'succeeded':
                source = load_run(job['run_id']).get('source')
            vid = request.get('video_id') or video_id_of(source or '')
            if vid:
                reserved.add((request['channel_key'], vid))
        return reserved


def worker_status(run_id, stage):
    """Stage status from the worker. A worker that is only slow is answered from the run's state file, so n8n
    keeps waiting instead of failing a video whose stage is still working. A worker that is down still errors."""
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:9281/runs/{run_id}/stages/{stage}', timeout=10) as response:
            return json.load(response)
    except urllib.error.HTTPError:
        raise
    except OSError as exc:
        if not isinstance(getattr(exc, 'reason', exc), TimeoutError):
            raise
        value = load_run(run_id)['stages'].get(stage, {'status': 'not_started'})
        return {'run_id': run_id, 'stage': stage, **value,
                'terminal': value['status'] in ('succeeded', 'failed', 'interrupted')}


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, value):
        payload = json.dumps(value, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(payload)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.headers.get('Host') not in (f'127.0.0.1:{PORT}', f'localhost:{PORT}'):
            return self.reply(403, {'error': 'Local progress requests only'})
        if self.path == '/health':
            return self.reply(200, {'service': 'youtube-progress-worker', 'status': 'ok', 'queue_limit': QUEUE.data['limit']})
        try:
            url = urlparse(self.path)
            if url.path == '/queue':
                return self.reply(200, QUEUE.snapshot())
            ticket = re.fullmatch(r'/queue/tickets/([a-f0-9]{24})', url.path)
            if ticket:
                return self.reply(200, QUEUE.ticket(ticket[1]))
            permit = re.fullmatch(r'/queue/permit/([a-f0-9]{24})', url.path)
            if permit:
                return self.reply(200, {'allowed': QUEUE.permit(permit[1]), 'limit': QUEUE.data['limit'], 'ai_order': QUEUE.ai_order(permit[1])})
            batch = re.fullmatch(r'/queue/batches/([a-f0-9]{24})', url.path)
            if batch:
                return self.reply(200, QUEUE.batch(batch[1]))
            if url.path == '/form/channels':
                return self.reply(200, production_form.channels())
            fetch = re.fullmatch(r'/queue/tickets/([a-f0-9]{24})/fetch', url.path)
            if fetch:
                return self.reply(200, FETCH.status(fetch[1]))
        except QueueError as exc:
            return self.reply(exc.code, {'error': str(exc)})
        except Exception as exc:
            return self.reply(503, {'error': str(exc)})
        match = re.fullmatch(r'/runs/([a-f0-9]{24})/stages/(analyze|footage|produce|qc)', self.path)
        if not match:
            return self.reply(404, {'error': 'Unknown progress route'})
        run_id, stage = match.groups()
        try:
            status = worker_status(run_id, stage)
            try:
                run = json.loads((ROOT / 'state' / f'{run_id}.json').read_text(encoding='utf-8-sig'))
                status['progress'] = summarize(run, stage, run.get('stages', {}).get(stage, {}))
            except (OSError, ValueError, KeyError, TypeError) as exc:
                status['progress'] = {'stage': stage, 'status': status.get('status'),
                                      'percent': None, 'message': 'Chưa lấy được chi tiết tiến độ',
                                      'detail': str(exc)}
            self.reply(200, status)
        except urllib.error.HTTPError as exc:
            self.reply(exc.code, {'error': 'Production worker could not find this run'})
        except FileNotFoundError:
            self.reply(404, {'error': 'Run not found'})
        except Exception as exc:
            self.reply(503, {'error': str(exc)})

    def do_POST(self):
        origin = self.headers.get('Origin')
        if self.headers.get('Host') not in (f'127.0.0.1:{PORT}', f'localhost:{PORT}') or origin:
            return self.reply(403, {'error': 'Local n8n service calls only'})
        try:
            size = int(self.headers.get('Content-Length', 0))
            if self.headers.get_content_type() != 'application/json' or not 0 < size <= 262144:
                raise QueueError('JSON body required, maximum 256 KB', 400)
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise QueueError('JSON object required', 400)
            if self.path == '/channels/new':
                return self.reply(200, channel_create.create(body.get('source', '')))
            if self.path == '/channels/release':
                if not body.get('folder_path'):
                    return self.reply(200, {'released': False})
                channel_create.release(body['folder_path'])
                return self.reply(200, {'released': True})
            retry = re.fullmatch(r'/queue/batches/([a-f0-9]{24})/retry-uploads', self.path)
            if retry:
                with QUEUE.lock:
                    for job in QUEUE.data['jobs']:
                        if (job.get('batch_id') == retry[1] and job['status'] == 'failed'
                                and job.get('upload_path') and Path(job['upload_path']).is_file()):
                            job.update(status='upload_pending', attempts=0, retry_at=0, error=None)
                            job.pop('finished_at', None)
                    QUEUE.save()
                return self.reply(200, QUEUE.batch(retry[1]))
            if self.path == '/queue/batches':
                execution = str(body.get('execution_id', ''))
                batch_id = hashlib.sha256(execution.encode()).hexdigest()[:24]
                if execution and batch_id in QUEUE.data['batches']:
                    return self.reply(200, QUEUE.batch(batch_id))
                with QUEUE.lock:
                    existing = reserved_sources(execution)
                jobs = production_form.shared_batch(body, existing)  # slow: scans YouTube, no lock held
                with QUEUE.lock:
                    production_form.assign_episodes(jobs, QUEUE.data['jobs'])
                    for job in jobs:
                        job['soft_fail_ai'] = True
                    codex = ai_providers.load_config()['providers']['codex']
                    if ai_providers.executable(codex):
                        ai_order = ['codex']
                    else:
                        ai_order = []  # Metadata generation may fail; video production can continue.
                    return self.reply(200, QUEUE.enqueue_batch(jobs, execution, 5, body, ai_order))
            fetch = re.fullmatch(r'/queue/tickets/([a-f0-9]{24})/fetch', self.path)
            if fetch:
                return self.reply(200, FETCH.start(fetch[1]))
            failure = re.fullmatch(r'/queue/tickets/([a-f0-9]{24})/error', self.path)
            if failure:
                return self.reply(200, QUEUE.fail(failure[1], body.get('error') or 'n8n execution failed'))
            start = re.fullmatch(r'/queue/tickets/([a-f0-9]{24})/start', self.path)
            if start:
                return self.reply(200, QUEUE.start(start[1]))
            stage = re.fullmatch(r'/runs/([a-f0-9]{24})/stages/(analyze|footage|produce|qc)', self.path)
            if stage:
                return self.reply(200, QUEUE.stage(*stage.groups()))
            self.reply(404, {'error': 'Unknown queue action'})
        except QueueError as exc:
            self.reply(exc.code, {'error': str(exc)})
        except (ValueError, KeyError, TypeError) as exc:
            self.reply(400, {'error': str(exc)})
        except Exception as exc:
            self.reply(503, {'error': str(exc)})


if __name__ == '__main__':
    ThreadingHTTPServer.request_queue_size = 128
    server = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    QUEUE = ProductionQueue(ROOT / 'production-queue.json', load_run)
    FETCH = SourceFetch(QUEUE)
    transfers.start(QUEUE, FETCH)
    print(f'Progress and bounded production queue ready on 127.0.0.1:{PORT}', flush=True)
    server.serve_forever()
