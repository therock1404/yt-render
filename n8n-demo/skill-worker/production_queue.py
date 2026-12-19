"""Durable FIFO queue with a user-selected global concurrency limit and atomic batches."""
import copy
import hashlib
import json
import re
import shutil
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path


class QueueError(RuntimeError):
    def __init__(self, message, code=409):
        super().__init__(message)
        self.code = code


def worker_request(path, body=None, timeout=15):
    request = urllib.request.Request('http://127.0.0.1:9281' + path,
        data=json.dumps(body).encode('utf-8') if body is not None else None,
        headers={'Content-Type': 'application/json'} if body is not None else {})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            message = json.load(exc).get('error', str(exc))
        except (ValueError, AttributeError):
            message = str(exc)
        raise QueueError(message, exc.code) from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise QueueError('Production worker is unavailable; reservations remain held', 503) from exc


class ProductionQueue:
    terminal = {'succeeded', 'failed', 'cancelled'}

    def __init__(self, path, load_run, health=None, start_run=None, submit_stage=None):
        self.path = Path(path)
        self.load_run = load_run
        self.health = health or (lambda: worker_request('/health', timeout=3))
        self.start_run = start_run or (lambda payload: worker_request('/runs', payload, timeout=65))
        self.submit_stage = submit_stage or (lambda run, stage: worker_request(f'/runs/{run}/stages/{stage}', {}, timeout=30))
        self.lock = threading.RLock()
        self.start_lock = threading.Lock()
        self.pipeline = False
        self.data = json.loads(self.path.read_text(encoding='utf-8-sig')) if self.path.is_file() else {'active': [], 'jobs': []}
        active = self.data.get('active')
        self.data['active'] = active if isinstance(active, list) else ([active] if active else [])
        self.data.setdefault('limit', 1)
        self.data.setdefault('batches', {})

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix('.tmp')
        temp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding='utf-8')
        temp.replace(self.path)

    def active_job(self, ticket=None):
        return next((j for j in self.data['jobs'] if j['ticket_id'] in self.data['active'] and (ticket is None or j['ticket_id'] == ticket)), None)

    @staticmethod
    def busy_runs(health):
        entries = health.get('active_jobs')
        if entries is None:
            active = health.get('active')
            entries = active if isinstance(active, list) else ([active] if active else [])
        return {str(entry).split('/')[0] for entry in entries}

    @staticmethod
    def failure_signatures(run):
        return {name: json.dumps(value, sort_keys=True) for name, value in run.get('stages', {}).items()
                if value.get('status') in ('failed', 'interrupted')}

    def sync(self):
        with self.lock:
            try:
                busy = self.busy_runs(self.health())
            except Exception:
                return
            changed = False
            # A direct skill repair can finish after its original n8n child failed.
            # Reconcile only a real delivered/QC-passed package, preserving the
            # original failure as audit history. Never infer success from a MP4 alone.
            for job in self.data['jobs']:
                if job.get('status') != 'failed' or job.get('upload_path'):
                    continue
                recovered_from = None
                run_id = job.get('run_id')
                if not run_id:
                    recovered_from = next((other for other in reversed(self.data['jobs'])
                        if other is not job and other.get('run_id') and other.get('status') == 'succeeded'
                        and all(other['request'].get(k) == job['request'].get(k)
                                for k in ('channel_key','episode','revision','source_file'))), None)
                    if not recovered_from:
                        continue
                    run_id = recovered_from['run_id']
                try:
                    run = self.load_run(run_id)
                    qc = run.get('stages', {}).get('qc', {})
                    delivery = qc.get('delivery') or {}
                    files = delivery.get('files', [])
                    evidence = Path(delivery.get('qc', ''))
                    if qc.get('status') != 'succeeded' or delivery.get('delivered') is not True or len(files) not in (1, 2, 3):
                        continue
                    if not all(Path(p).is_file() and Path(p).stat().st_size for p in files) or not evidence.is_file():
                        continue
                    report = json.loads(evidence.read_text(encoding='utf-8-sig'))
                    required = {'story_preserved','intro_outro_removed','last_spoken_line','subtitle_timing',
                                'footage_rights','visual_relevance'}
                    checks = report.get('checks', {})
                    if report.get('passed') is not True or report.get('issues') or not all(checks.get(k) is True for k in required):
                        continue
                    job['recovery'] = {'prior_error': job.get('error'), 'prior_orchestrator_error': job.get('orchestrator_error'),
                                       'verified_at': time.time(), 'qc_report': str(evidence),
                                       'recovery_ticket': recovered_from['ticket_id'] if recovered_from else None}
                    job.update(status='succeeded', run_id=run_id, error=None, orchestrator_error=None, finished_at=time.time())
                    changed = True
                except (OSError, ValueError, KeyError, TypeError):
                    continue
            for ticket in list(self.data['active']):
                job = self.active_job(ticket)
                if not job:
                    self.data['active'].remove(ticket)
                    changed = True
                    continue
                run_id = job.get('run_id')
                if run_id:
                    try:
                        run = self.load_run(run_id)
                    except (OSError, ValueError, KeyError):
                        continue
                    failures = self.failure_signatures(run)
                    fresh = {k: v for k, v in failures.items() if job.get('baseline_failures', {}).get(k) != v}
                    final = run.get('stages', {}).get('qc', {})
                    if final.get('status') == 'succeeded':
                        delivery = final.get('delivery') or {}
                        if delivery.get('pending_upload'):
                            job.update(status='upload_pending', upload_path=delivery['files'][0],
                                       upload_folder=delivery['pending_upload'], attempts=0)
                        else:
                            job.update(status='succeeded', finished_at=time.time())
                    elif (fresh or job.get('orchestrator_error')) and run_id not in busy:
                        error = job.get('orchestrator_error')
                        if not error:
                            error = run['stages'][next(iter(fresh))].get('error') or 'Production stopped'
                        job.update(status='failed', error=error, finished_at=time.time())
                    else:
                        continue
                    self.data['active'].remove(ticket)
                    changed = True
                elif (not busy and time.time() - job.get('admitted_at', time.time()) > 600
                      and job['status'] in ('admitted', 'preparing')
                      and not (self.pipeline and job['request'].get('shared_batch') and job['status'] == 'admitted')):
                    job.update(status='failed', error='Execution did not start intake within 10 minutes', finished_at=time.time())
                    self.data['active'].remove(ticket)
                    changed = True
            for run_id in busy:
                known = next((j for j in reversed(self.data['jobs']) if j.get('run_id') == run_id), None)
                if known is None:
                    run = self.load_run(run_id)
                    ticket = hashlib.sha256(('adopt:' + run_id).encode()).hexdigest()[:24]
                    known = {'ticket_id': ticket, 'run_id': run_id, 'status': 'processing', 'adopted': True,
                             'created_at': time.time(), 'admitted_at': time.time(), 'execution_id': None,
                             'request': {k: run.get(k, '') for k in ('channel_key', 'episode', 'revision')}}
                    self.data['jobs'].append(known)
                if known['status'] not in self.terminal | {'upload_pending', 'uploading'} and known['ticket_id'] not in self.data['active']:
                    self.data['active'].append(known['ticket_id'])
                    changed = True
            # A terminal stage can still be unwinding; its worker slot remains occupied.
            active_runs = {j.get('run_id') for j in self.data['jobs'] if j['ticket_id'] in self.data['active']}
            buffered = [j for j in self.data['jobs'] if j['status'] in ('prefetch', 'fetching', 'ready')
                        and self.pipeline and j['request'].get('shared_batch')]
            occupied = len(self.data['active']) - len(buffered) + len(busy - active_runs)
            backlog = sum(j['status'] in ('upload_pending', 'uploading') for j in self.data['jobs'])
            space = not self.pipeline or shutil.disk_usage(self.path.parent).free >= 30 * 1024**3
            self.pause_reason = ('Còn dưới 30 GB trống' if not space else
                                 'Đang chờ upload ZIP' if backlog >= 10 else '')
            if not self.data.get('maintenance'):
                for job in buffered[:]:
                    if not space or occupied >= self.data['limit'] or backlog + occupied >= 10:
                        break
                    if job['status'] == 'ready':
                        job.update(status='admitted', admitted_at=time.time())
                        buffered.remove(job)
                        occupied += 1
                        changed = True
                downloads = sum(j['status'] != 'ready' for j in buffered)
                can_fetch = space and backlog < 10 and time.time() >= self.data.get('download_pause', 0)
                for job in self.data['jobs']:
                    if job['status'] == 'queued' and job.get('replace_after', 0) <= time.time():
                        if self.pipeline and job['request'].get('shared_batch'):
                            if not can_fetch or downloads >= 2 or len(buffered) >= 5:
                                continue
                            job.update(status='prefetch')
                            buffered.append(job)
                            downloads += 1
                            self.data['active'].append(job['ticket_id'])
                            changed = True
                            continue
                        if occupied >= self.data['limit']:
                            continue
                        job.update(status='admitted', admitted_at=time.time())
                        self.data['active'].append(job['ticket_id'])
                        occupied += 1
                        changed = True
            if changed:
                self.save()

    def view(self, job, positions=None):
        if positions is None:
            positions = self.positions()
        position = positions.get(job['ticket_id'], 0)
        admitted = job['ticket_id'] in self.data['active'] and job['status'] not in ('prefetch', 'fetching', 'ready')
        stage = None
        files = []
        if job.get('upload_path'):
            files = [job['upload_path']]
        elif job.get('run_id'):
            try:
                stages = self.load_run(job['run_id']).get('stages', {})
                files = (stages.get('qc', {}).get('delivery') or {}).get('files', [])
                stage = next((name for name in ('analyze', 'footage', 'produce', 'qc') if stages.get(name, {}).get('status') in ('queued', 'running', 'failed', 'interrupted')), None)
                if stage is None:
                    stage = next((name for name in ('qc', 'produce', 'footage', 'analyze') if name in stages), None)
            except (OSError, ValueError, KeyError):
                pass
        return {**job['request'], 'ticket_id': job['ticket_id'], 'queue_status': job['status'],
                'admitted': admitted, 'queue_position': position, 'run_id': job.get('run_id'),
                'execution_id': job.get('execution_id'), 'error': job.get('error'),
                'batch_id': job.get('batch_id'), 'limit': self.data['limit'],
                'stage': stage, 'files': [job['drive_url']] if job.get('drive_url') else files, 'replace_after': job.get('replace_after'),
                'queue_message': 'Đã có lượt xử lý' if admitted else f'Đang xếp hàng; vị trí {position}'}

    def positions(self):
        waiting = (j['ticket_id'] for j in self.data['jobs'] if j['status'] == 'queued')
        return {ticket: i for i, ticket in enumerate(waiting, 1)}

    def snapshot(self):
        self.sync()
        with self.lock:
            positions = self.positions()
            jobs = [self.view(j, positions) for j in self.data['jobs'] if j['ticket_id'] in self.data['active']]
            return {'limit': self.data['limit'], 'active': jobs[0] if jobs else None, 'active_jobs': jobs,
                    'uploads': [self.view(j, positions) for j in self.data['jobs'] if j['status'] in ('upload_pending', 'uploading')],
                    'waiting': [self.view(j, positions) for j in self.data['jobs'] if j['status'] == 'queued']}

    def _enqueue(self, payload):
        request = {k: str(payload.get(k, '')).strip() for k in ('channel_key', 'episode', 'source_file', 'revision')}
        if payload.get('shared_batch'):
            request.update({k: payload[k] for k in ('shared_batch','source_url','drive_folder','video_id')})
            if payload.get('independent_source'):
                request['independent_source'] = True
        if payload.get('soft_fail_ai'):
            request['soft_fail_ai'] = True
        request.update(revision=request['revision'] or '1', request_source=payload.get('request_source', 'manual'), confirm_start=True)
        if not request['channel_key'] or not re.fullmatch(r'Video\d{2,4}', request['episode']) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,30}', request['revision']):
            raise QueueError('Choose channel and episode before queue admission', 400)
        execution = str(payload.get('execution_id', ''))
        if not execution:
            raise QueueError('An n8n execution ID is required', 400)
        for job in reversed(self.data['jobs']):
            same_episode = all(job['request'].get(k) == request[k] for k in ('channel_key', 'episode'))
            other = job['request']
            other_id = other.get('video_id') or Path(other.get('source_file') or '').name[:11]
            same_source = request['channel_key'] == other.get('channel_key') and (
                (request['source_file'] and other.get('source_file') == request['source_file']) or
                (request.get('video_id') and request['video_id'] == other_id))
            if job['status'] in ('failed', 'cancelled'):
                continue
            if same_episode or same_source:
                if job.get('execution_id') == execution and job['request'] == request and job['status'] != 'succeeded':
                    return job
                raise QueueError('Tập hoặc video nguồn đã hoàn tất, đang chạy hoặc đã xếp hàng')
        ticket = hashlib.sha256((json.dumps(request, sort_keys=True) + execution + str(time.time_ns())).encode()).hexdigest()[:24]
        job = {'ticket_id': ticket, 'request': request, 'execution_id': execution, 'status': 'queued', 'created_at': time.time()}
        if payload.get('raw_form'):
            job['raw_form'] = payload['raw_form']
        self.data['jobs'].append(job)
        return job

    def enqueue(self, payload):
        self.sync()
        with self.lock:
            job = self._enqueue(payload)
            self.save()
        self.sync()
        with self.lock:
            return self.view(job)

    def enqueue_batch(self, payloads, execution, limit, raw_form=None, ai_order=None):
        if not isinstance(execution, (str, int)) or not str(execution).strip():
            raise QueueError('An n8n execution ID is required', 400)
        if type(limit) is not int or not 1 <= limit <= 5 or not payloads:
            raise QueueError('Cần tác vụ và mức đồng thời từ 1 đến 5', 400)
        batch_id = hashlib.sha256(str(execution).encode()).hexdigest()[:24]
        self.sync()
        with self.lock:
            if batch_id in self.data['batches']:
                return self.batch(batch_id)
            if limit != self.data['limit'] and (self.data['active'] or any(j['status'] == 'queued' for j in self.data['jobs'])):
                raise QueueError('Máy đang xử lý đợt khác; dùng cùng mức đồng thời hoặc đợi đợt đó kết thúc')
            before = copy.deepcopy(self.data)
            try:
                self.data['limit'] = limit
                jobs = [self._enqueue({**p, 'execution_id': str(execution)}) for p in payloads]
                if len({j['ticket_id'] for j in jobs}) != len(jobs):
                    raise QueueError('Một nguồn/tập xuất hiện hai lần trong cùng đợt', 400)
                for job in jobs:
                    job['batch_id'] = batch_id
                self.data['batches'][batch_id] = {'tickets': [j['ticket_id'] for j in jobs], 'execution_id': str(execution), 'raw_form': raw_form, 'created_at': time.time(), 'limit': limit, 'ai_order': ai_order}
                self.save()
            except Exception:
                self.data = before
                raise
        self.sync()
        return self.batch(batch_id)

    def batch(self, batch_id):
        self.sync()
        with self.lock:
            batch = self.data['batches'].get(batch_id)
            if not batch:
                raise QueueError('Batch not found', 404)
            positions = self.positions()
            tickets = set(batch['tickets'])
            jobs = [self.view(j, positions) for j in self.data['jobs'] if j['ticket_id'] in tickets]
            return {'batch_id': batch_id, 'limit': batch['limit'], 'jobs': jobs, 'total': len(jobs),
                    'pause_reason': getattr(self, 'pause_reason', ''), 'download_pause': self.data.get('download_pause', 0),
                    'terminal': all(j['queue_status'] in self.terminal for j in jobs),
                    'succeeded': sum(j['queue_status'] == 'succeeded' for j in jobs),
                    'failed': sum(j['queue_status'] in ('failed', 'cancelled') for j in jobs)}

    def ticket(self, ticket):
        self.sync()
        with self.lock:
            job = next((j for j in self.data['jobs'] if j['ticket_id'] == ticket), None)
            if not job:
                raise QueueError('Queue ticket not found', 404)
            if job['status'] in self.terminal:
                raise QueueError(job.get('error') or 'This production request has already finished')
            return self.view(job)

    def fail(self, ticket, error):
        with self.lock:
            job = next((j for j in self.data['jobs'] if j['ticket_id'] == ticket), None)
            if not job:
                raise QueueError('Queue ticket not found', 404)
            # AI fallback is handled inside the worker. Before intake there is no AI stage.
            # The downloader and CLI can report the same failure concurrently.
            if job['status'] in self.terminal or (job['status'] == 'queued' and 'replace_after' in job):
                return self.view(job)
            job.update(orchestrator_error=str(error)[:2000], error=str(error)[:2000])
            if not job.get('run_id'):
                job.update(status='failed', finished_at=time.time())
                if ticket in self.data['active']:
                    self.data['active'].remove(ticket)
            self.save()
        self.sync()
        with self.lock:
            return self.view(job)

    def start(self, ticket):
        with self.start_lock:
            self.sync()
            with self.lock:
                job = self.active_job(ticket)
                if not job or job['status'] in ('prefetch', 'fetching', 'ready'):
                    raise QueueError('This video has not reached its turn')
                if job.get('run_id'):
                    run = self.load_run(job['run_id'])
                    return {**self.view(job), **{k: run[k] for k in ('run_id', 'channel', 'episode', 'work', 'source_duration')}}
                job['status'] = 'preparing'
                self.save()
                payload = dict(job['request'])
                if payload.get('shared_batch') and job.get('batch_id'):
                    payload['batch_id'] = job['batch_id']
                    payload['share_count'] = sum(
                        peer.get('batch_id') == job['batch_id'] and
                        peer['request'].get('video_id') == payload['video_id'] and peer['status'] not in self.terminal
                        for peer in self.data['jobs'])
            try:
                run = self.start_run(payload)
                previous = self.load_run(run['run_id'])
            except Exception as exc:
                with self.lock:
                    job.update(status='failed', error=str(exc), finished_at=time.time())
                    self.data['active'].remove(ticket)
                    self.save()
                self.sync()
                raise
            with self.lock:
                job.update(run_id=run['run_id'], status='processing', baseline_failures=self.failure_signatures(previous))
                self.save()
                return {**run, 'ticket_id': ticket, 'queue_status': 'processing'}

    def permit(self, run_id):
        self.sync()
        with self.lock:
            return any(j.get('run_id') == run_id and j['ticket_id'] in self.data['active'] for j in self.data['jobs'])

    def ai_order(self, run_id):
        with self.lock:
            for job in self.data['jobs']:
                if job.get('run_id') == run_id:
                    return (self.data['batches'].get(job.get('batch_id')) or {}).get('ai_order')
        return None

    def stage(self, run_id, stage):
        if not self.permit(run_id):
            raise QueueError('This run has no production reservation')
        return self.submit_stage(run_id, stage)

    def begin_maintenance(self, token):
        self.sync()
        with self.lock:
            if self.data.get('maintenance') == token:
                return True
            if self.data['active'] or self.data.get('maintenance') or self.busy_runs(self.health()):
                return False
            self.data['maintenance'] = token
            self.save()
            return True

    def end_maintenance(self, token):
        with self.lock:
            if self.data.get('maintenance') == token:
                self.data.pop('maintenance', None)
                self.save()
        self.sync()
