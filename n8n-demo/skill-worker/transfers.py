"""Drive transfers live in the gateway, outside the renderer's job slots."""
import hashlib
import json
import threading
import time
import traceback
from pathlib import Path

import drive_delivery


def upload(queue, ticket, run_id, path, folder):
    try:
        record = queue.path.parent / 'state' / 'delivered' / run_id / 'delivery.json'
        delivery = json.loads(record.read_text(encoding='utf-8-sig'))
        cleanup = True
        if not delivery.get('uploaded'):
            if path.suffix.lower() != '.zip' or delivery['files'] != [str(path)] or delivery['pending_upload'] != folder:
                raise ValueError('ZIP or Drive destination differs from delivery record')
            receipt = drive_delivery.upload(path, folder)
            delivery.update(delivered=True, uploaded=True, drive=receipt, files=[receipt['url']])
            delivery.pop('pending_upload', None)
            temp = record.with_suffix('.upload.tmp')
            temp.write_text(json.dumps(delivery, ensure_ascii=False), encoding='utf-8')
            temp.replace(record)
        elif path.exists():
            # A restart may occur between persisting the receipt and deleting the ZIP.
            with path.open('rb') as stream:
                cleanup = hashlib.file_digest(stream, 'md5').hexdigest() == delivery['drive']['md5']
        with queue.lock:
            job = next(j for j in queue.data['jobs'] if j['ticket_id'] == ticket)
            job.update(status='succeeded', finished_at=time.time(), drive_url=delivery['drive']['url'], error=None)
            queue.save()
    except Exception as exc:
        with queue.lock:
            job = next(j for j in queue.data['jobs'] if j['ticket_id'] == ticket)
            attempts = job['attempts'] + 1
            job.update(attempts=attempts, error=f'Drive: {exc}'[:1500])
            if attempts > 5:
                job.update(status='failed', finished_at=time.time())
            else:
                job.update(status='upload_pending', retry_at=time.time() + 30 * 2**(attempts - 1))
            queue.save()
        return
    try:
        if not cleanup:
            return
        path.unlink(missing_ok=True)
        if path.parent.is_dir() and not any(path.parent.iterdir()):
            path.parent.rmdir()
    except OSError:
        traceback.print_exc()


def dispatch(queue, fetch):
    while True:
        try:
            queue.sync()
            with queue.lock:
                jobs = queue.data['jobs']
                slots = 2 - sum(j['status'] == 'uploading' for j in jobs)
                for job in jobs:
                    if slots <= 0:
                        break
                    if job['status'] != 'upload_pending' or job.get('retry_at', 0) > time.time():
                        continue
                    job['status'] = 'uploading'
                    queue.save()
                    args = (queue, job['ticket_id'], job['run_id'], Path(job['upload_path']), job['upload_folder'])
                    threading.Thread(target=upload, args=args, daemon=True).start()
                    slots -= 1
                if not queue.data.get('maintenance') and time.time() >= queue.data.get('download_pause', 0):
                    for job in jobs:
                        if job['status'] == 'prefetch':
                            fetch.start(job['ticket_id'])
        except Exception:
            traceback.print_exc()
        time.sleep(4)


def start(queue, fetch):
    with queue.lock:
        for job in queue.data['jobs']:
            if job['status'] == 'uploading':
                job['status'] = 'upload_pending'
        queue.pipeline = True
        queue.save()
    threading.Thread(target=dispatch, args=(queue, fetch), daemon=True).start()
