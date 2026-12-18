"""Production form and episode numbering."""
import json
import random
import re
from pathlib import Path

import channel_registry
import drive_delivery
import source_fetch

BASE = Path(__file__).resolve().parents[2]


def positive(value, label):
    value = str(value).strip()
    if not re.fullmatch(r'[0-9]+', value) or not 1 <= int(value) <= 9999:
        raise ValueError(f'{label} phải là số nguyên từ 1 đến 9999')
    return int(value)


def channels():
    return {'fields': [
        {'fieldLabel': 'Số lượng kênh', 'fieldName': 'channel_count', 'fieldType': 'text',
         'defaultValue': '20', 'requiredField': True},
        {'fieldLabel': 'Kênh nguồn YouTube', 'fieldName': 'source_url', 'fieldType': 'text',
         'defaultValue': 'https://www.youtube.com/@Chuyendemkhuya-g6h', 'requiredField': True},
        {'fieldLabel': 'Số video thành phẩm mỗi kênh', 'fieldName': 'video_count', 'fieldType': 'text',
         'defaultValue': '100', 'requiredField': True},
        {'fieldLabel': 'URL thư mục Google Drive (để trống để giữ ZIP tại máy)', 'fieldName': 'drive_url',
         'fieldType': 'text', 'requiredField': False}]}


def shared_batch(body, reserved):
    channels_n = positive(body.get('channel_count'), 'Số kênh')
    count = positive(body.get('video_count'), 'Số video mỗi kênh')
    source = source_fetch.normalize_source(body.get('source_url'))
    drive = drive_delivery.folder_id(body.get('drive_url'))
    if drive:
        drive_delivery.check_remote(drive)
    from footage_select import library
    if not library({'shared_batch': True}):
        raise ValueError('Kho nền chung chưa có clip trong stock_catalog.json')
    entries = source_fetch.catalog(source, limit=None)
    _, rows = source_fetch.history_store.read()
    used = set(reserved)
    unused = {}
    for row in rows:
        key = source_fetch.slot_key(row)
        pair = (key, row.get('video_id'))
        if row.get('processing_status') == 'rendered_and_qc_passed' or row.get('download_status') == 'rendered_source_removed':
            used.add(pair)
        elif row.get('video_path') and 'user-confirmed' in row.get('rights_status', '').lower():
            unused[pair] = Path(row['video_path'])
    catalog = {}
    for entry in entries:
        vid = entry.get('id', '')
        if not source_fetch.VIDEO_ID.fullmatch(vid or '') or vid in catalog:
            continue
        if entry.get('live_status') in ('is_live','is_upcoming','post_live') or entry.get('availability') not in (None,'public','unlisted'):
            continue
        catalog[vid] = entry
    if not catalog:
        raise ValueError('Không có video khả dụng. Chưa xếp hàng.')
    source_fetch.remember_catalog(source, catalog)
    picks = {}
    by_position = [set() for _ in range(count)]
    for slot in range(1, channels_n + 1):
        key = f'kenh-{slot}'
        pool = [vid for vid in catalog if (key, vid) not in used]
        if len(pool) < count:
            raise ValueError(f'{key} chỉ có {len(pool)}/{count} nguồn chưa dùng. Chưa xếp hàng.')
        random.shuffle(pool)
        for i, taken in enumerate(by_position):
            j = next((j for j in range(i, len(pool)) if pool[j] not in taken), i)
            pool[i], pool[j] = pool[j], pool[i]
            taken.add(pool[i])
        picks[key] = pool[:count]
    jobs = []
    slots = {key: source_fetch.batch_channel(dict(channel_key=key, source_url=source)) for key in picks}
    for index in range(count):
        for key, channel in slots.items():
            vid = picks[key][index]
            path = source_fetch.library_path(channel['folder_path'], channel['source_handle'], vid, catalog[vid].get('title'))
            previous = unused.get((key, vid))
            if previous and previous.parent == path.parent and previous.is_file() and source_fetch.video_id_of(previous) == vid:
                path = previous
            jobs.append(dict(channel_key=key, request_source='form', shared_batch=True, independent_source=True, source_url=source,
                             drive_folder=drive, video_id=vid, source_file=str(path)))
    return jobs


def plan_batch(keys, count, reserved=()):
    """Scan each selected channel's source channel and pick `count` videos per channel. No download happens here."""
    if not isinstance(keys, list) or not 1 <= len(keys) <= 10 or len(set(keys)) != len(keys):
        raise ValueError('Chọn 1–10 kênh, không lặp kênh')
    count = positive(count, 'Số video')
    taken = list(reserved)
    jobs = []
    for key in keys:
        for pick in source_fetch.plan(key, count, taken):
            taken.append(str(pick['path']))
            jobs.append({'channel_key': key, 'source_file': str(pick['path']), 'request_source': 'form'})
    return jobs


EPISODE = re.compile(r'Video(\d{2,4})')
STATE = Path(__file__).resolve().parent / 'state' / 'delivered'


def used_episodes(key, folder, queue_jobs):
    """Every VideoNN number this channel has ever used: project folders, queue tickets (any status)
    and delivered manifests, so deleting project folders never makes a number come back."""
    used = set()
    projects = Path(folder) / 'projects'
    if projects.is_dir():
        used |= {int(m[1]) for p in projects.iterdir() if p.is_dir() and (m := EPISODE.fullmatch(p.name))}
    for job in queue_jobs:
        request = job.get('request', {})
        if request.get('channel_key') == key and (m := EPISODE.fullmatch(request.get('episode', ''))):
            used.add(int(m[1]))
    channel_root = str(Path(folder).resolve()).lower()
    if STATE.is_dir():
        for manifest in STATE.glob('*/project_manifest.json'):
            try:
                data = json.loads(manifest.read_text(encoding='utf-8-sig'))
            except (OSError, ValueError):
                continue
            output = str(data.get('output_file', '')).lower()
            if output.startswith(channel_root) and (m := EPISODE.fullmatch(str(data.get('episode', '')))):
                used.add(int(m[1]))
    return used


def assign_episodes(jobs, queue_jobs):
    """Give each job its VideoNN. A source whose earlier run failed reuses that folder with the next
    revision (no duplicate folder); every other source gets max(used) + 1, in selection order."""
    nexts = {}
    for job in jobs:
        if EPISODE.fullmatch(str(job.get('episode', ''))):
            continue  # explicit episode (recovery tools)
        key = job['channel_key']
        source = str(job.get('source_file', '')).lower()
        failed = [j for j in queue_jobs if j.get('status') in ('failed', 'cancelled')
                  and j['request'].get('channel_key') == key and source
                  and str(j['request'].get('source_file', '')).lower() == source
                  and EPISODE.fullmatch(j['request'].get('episode', ''))]
        if failed:
            episode = failed[-1]['request']['episode']
            revisions = [int(j['request'].get('revision')) for j in queue_jobs
                         if j['request'].get('channel_key') == key and j['request'].get('episode') == episode
                         and str(j['request'].get('revision', '')).isdigit()]
            job.update(episode=episode, revision=str(max(revisions, default=0) + 1))
            continue
        if key not in nexts:
            folder = (source_fetch.batch_channel(job) if job.get('shared_batch')
                      else channel_registry.resolve({'channel_key': key}))['folder_path']
            nexts[key] = max(used_episodes(key, folder, queue_jobs), default=0) + 1
        if nexts[key] > 9999:
            raise ValueError('Mã tập vượt Video9999')
        job.update(episode=f'Video{nexts[key]:02d}', revision=str(job.get('revision') or '1'))
        nexts[key] += 1
    return jobs
