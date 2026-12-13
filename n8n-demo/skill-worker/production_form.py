"""Read-only form choices sourced from the shared Data Table and media history."""
import json
import re
from pathlib import Path

import channel_registry
import episode_zip
import source_fetch

BASE = Path(__file__).resolve().parents[2]
MAX_COUNT = 10


def video_count(value):
    if value in (None, ''):
        return None
    count = int(value)
    if not 1 <= count <= MAX_COUNT:
        raise ValueError(f'Số video mỗi kênh phải từ 1 đến {MAX_COUNT}')
    return count


def channels():
    listing = channel_registry.listing()
    choices = [{'option': f"{c['channel_key']} | {c['name']}"} for c in listing['channels']]
    if not choices:
        raise ValueError('Chưa có kênh được bật sản xuất trong Data Table')
    return {'fields': [{'fieldLabel': 'Kênh YouTube', 'fieldName': 'channel_choice',
                       'fieldType': 'checkbox', 'fieldOptions': {'values': choices}, 'requiredField': True},
                      {'fieldLabel': 'Số video cần làm mỗi kênh', 'fieldName': 'video_count',
                       'fieldType': 'dropdown', 'fieldOptions': {'values': [{'option': str(n)} for n in range(1, MAX_COUNT + 1)]},
                       'defaultValue': '1', 'requiredField': True},
                      {'fieldLabel': 'AI sử dụng (không chọn = theo cấu hình mặc định; chọn nhiều thì chạy lần lượt Gemini → Claude CLI → Codex CLI khi AI trước hết hạn mức/lỗi)',
                       'fieldName': 'ai', 'fieldType': 'checkbox',
                       'fieldOptions': {'values': [{'option': n} for n in ('Gemini', 'Claude CLI', 'Codex CLI')]}, 'requiredField': False},
                      {'fieldLabel': 'Số video xử lý đồng thời', 'fieldName': 'max_parallel',
                       'fieldType': 'dropdown', 'fieldOptions': {'values': [{'option': str(n)} for n in range(1, 5)]},
                       'defaultValue': '1', 'requiredField': True},
                      {'fieldLabel': 'Đóng gói file', 'fieldName': 'zip_output', 'fieldType': 'checkbox',
                       'fieldOptions': {'values': [{'option': episode_zip.OPTION}]}, 'requiredField': False}]}


def plan_batch(keys, count, reserved=()):
    """Scan each selected channel's source channel and pick `count` videos per channel. No download happens here."""
    if not isinstance(keys, list) or not 1 <= len(keys) <= 10 or len(set(keys)) != len(keys):
        raise ValueError('Chọn 1–10 kênh, không lặp kênh')
    count = video_count(count)
    if count is None:
        raise ValueError('Chọn số video cần làm mỗi kênh')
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
            folder = channel_registry.resolve({'channel_key': key})['folder_path']
            nexts[key] = max(used_episodes(key, folder, queue_jobs), default=0) + 1
        if nexts[key] > 9999:
            raise ValueError('Mã tập vượt Video9999')
        job.update(episode=f'Video{nexts[key]:02d}', revision=str(job.get('revision') or '1'))
        nexts[key] += 1
    return jobs
