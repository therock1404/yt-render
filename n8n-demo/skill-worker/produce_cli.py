"""Console coordinator for the local download, render and QC workers."""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import drive_delivery

SOURCE = 'https://www.youtube.com/@Chuyendemkhuya-g6h'
DEFAULT_CHANNELS = 20
PER_CHANNEL = 100
STAGES = ('analyze', 'footage', 'produce', 'qc')
GATEWAY = 'http://127.0.0.1:9282'


def request(path, body=None, timeout=100):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(GATEWAY + path, data=data, headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(json.load(exc).get('error', str(exc))) from exc


def advance(job):
    """Advance one admitted ticket. The queue owns concurrency and terminal states."""
    ticket = '/queue/tickets/' + job['ticket_id']
    if not job['run_id']:
        fetch = request(ticket + '/fetch')
        if fetch['status'] == 'not_started':
            request(ticket + '/fetch', {})
        elif fetch['status'] == 'succeeded':
            request(ticket + '/start', {})
        elif fetch['status'] == 'failed':
            raise RuntimeError(fetch.get('error', 'Tải nguồn lỗi'))
        return 'download'
    base = '/runs/' + job['run_id'] + '/stages/'
    stage = job['stage'] or STAGES[0]
    state = request(base + stage)
    if state['status'] == 'succeeded' and stage != STAGES[-1]:
        stage = STAGES[STAGES.index(stage) + 1]
        request(base + stage, {})
    elif state['status'] == 'not_started':
        request(base + stage, {})
    elif state['status'] in ('failed', 'interrupted'):
        raise RuntimeError(state.get('error') or stage)
    return 'ZIP / Google Drive' if stage == 'qc' and job.get('shared_batch') else stage


def follow(batch):
    last = {}
    while True:
        notice = batch.get('pause_reason') or ''
        if batch.get('download_pause', 0) > time.time():
            notice += ' Tạm dừng tải nguồn đến ' + time.strftime('%H:%M:%S', time.localtime(batch['download_pause']))
        if notice != last.get('pause', ''):
            print(notice or 'Tiếp tục nhận tác vụ')
            last['pause'] = notice
        for job in batch['jobs']:
            key = job['ticket_id']
            label = f"{job['channel_key']}/{job['episode']}"
            status = job['queue_status']
            if status == 'queued' and job.get('replace_after'):
                status = 'Chờ 15 phút trước khi đổi nguồn' if job['replace_after'] > time.time() else 'Chờ tải nguồn thay thế'
            if job['admitted'] and status not in ('succeeded', 'failed', 'cancelled'):
                try:
                    status = advance(job)
                except RuntimeError as exc:
                    request('/queue/tickets/' + key + '/error', {'error': str(exc)})
                    status = str(exc)
            if status != 'queued' and last.get(key) != status:
                print(label, status, job.get('error') or ' '.join(job.get('files', [])))
                last[key] = status
        if batch['terminal']:
            print(f"Hoàn tất {batch['succeeded']}/{batch['total']}, lỗi {batch['failed']}")
            return int(bool(batch['failed']))
        time.sleep(8)
        batch = request('/queue/batches/' + batch['batch_id'])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--resume', metavar='BATCH_ID')
    args = parser.parse_args()
    with urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:9280/ensure', data=b''), timeout=60) as response:
        health = json.load(response)
    if not health['ok']:
        raise RuntimeError(str(health['services']))
    if args.resume:
        if not re.fullmatch('[0-9a-f]{24}', args.resume):
            raise ValueError('Mã đợt không hợp lệ')
        batch = request('/queue/batches/' + args.resume)
        if not all(str(job.get('execution_id')).startswith('cli-') for job in batch['jobs']):
            raise ValueError('Chỉ tiếp tục đợt tạo bằng produce.cmd')
        return follow(request('/queue/batches/' + args.resume + '/retry-uploads', {}))
    print(f'Nguồn {SOURCE} | {PER_CHANNEL} video ngẫu nhiên mỗi kênh | tối đa 5 video đồng thời')
    count = input(f'Số lượng kênh (Enter = {DEFAULT_CHANNELS}): ').strip() or str(DEFAULT_CHANNELS)
    if not re.fullmatch('[1-9][0-9]{0,3}', count):
        raise ValueError('Số kênh phải là số nguyên từ 1 đến 9999')
    drive = input('URL thư mục Google Drive (Enter để giữ ZIP tại máy): ').strip()
    if drive_delivery.folder_id(drive):
        setup = Path(__file__).resolve().parents[2] / 'setup' / 'drive.ps1'
        subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(setup)], check=True)
    execution = 'cli-' + uuid.uuid4().hex
    batch_id = hashlib.sha256(execution.encode()).hexdigest()[:24]
    print(f'Đang lập lịch {int(count) * PER_CHANNEL} video, chọn nguồn riêng từng kênh. Tiếp tục nếu mất kết nối bằng .\\produce.cmd --resume {batch_id}')
    batch = request('/queue/batches', dict(execution_id=execution, channel_count=count,
                    source_url=SOURCE, video_count=PER_CHANNEL, drive_url=drive), timeout=480)
    return follow(batch)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
    except KeyboardInterrupt:
        sys.exit('Đã dừng điều phối. Tác vụ đã gửi tới worker có thể vẫn đang chạy.')
