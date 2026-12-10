"""Single channel source: n8n Data Table, accessed through native-node localhost webhooks."""
import hashlib
import json
import re
import threading
import urllib.error
import urllib.request

TABLE_ID = 'RHj2YG2oJu2iIb18'
API = 'http://127.0.0.1:5678/webhook/youtube-channel-registry'
LOCK = threading.Lock()


class RegistryConflict(ValueError):
    pass


class RegistryUnavailable(RuntimeError):
    pass


def _request(method='GET', body=None):
    url = API if method == 'GET' else API + '-update'
    request = urllib.request.Request(url, method=method,
        data=json.dumps(body).encode('utf-8') if body is not None else None,
        headers={'Content-Type': 'application/json'} if body is not None else {})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            result = json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 409:
            raise RegistryConflict('Registry changed; reload before saving') from exc
        raise RegistryUnavailable(f'n8n Data Table API returned HTTP {exc.code}') from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise RegistryUnavailable('n8n Data Table API is unavailable; mở n8n và publish workflow Quản lý dữ liệu kênh (nội bộ)') from exc
    if not isinstance(result, dict):
        raise RegistryUnavailable('Unexpected Data Table response')
    return result


def record(row):
    value = dict(row)
    key = row.get('channel_key', row.get('key', ''))
    name = row.get('channel_name', row.get('name', ''))
    raw_slot = str(row.get('channel_slot', row.get('slot', '')))
    match = re.fullmatch(r'(?:kênh\s*)?(\d+)', raw_slot)
    if not key or not match:
        raise ValueError('Data Table row needs channel_key and channel_slot')
    value.update(key=key, channel_key=key, name=name, slot=int(match.group(1)),
        source_handle=row.get('source_handle') or row.get('handle') or '',
        source_url=row.get('source_url') or row.get('url') or '',
        source_title=row.get('source_title') or '', description=row.get('description') or '')
    return value


def load():
    result = _request()
    rows = result.get('rows')
    if not isinstance(rows, list):
        raise RegistryUnavailable('Data Table API did not return rows')
    channels = sorted((record(row) for row in rows), key=lambda c: c['slot'])
    keys = [c['channel_key'] for c in channels]
    slots = [c['slot'] for c in channels]
    if len(keys) != len(set(keys)) or len(slots) != len(set(slots)):
        raise ValueError('Data Table contains duplicate channel keys or slots')
    version = hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    updated = max((str(row.get('updatedAt', '')) for row in rows), default='')
    return {'channels': channels, 'updated': updated}, version


def listing():
    document, version = load()
    return {'registry_version': version, 'updated': document['updated'],
        'storage': 'n8n Data Table: YouTube Channel Registry', 'data_table_id': TABLE_ID,
        'join_key': 'channel_key', 'channels': document['channels']}


def resolve(data):
    document, version = load()
    key = str(data.get('channel_key', '')).strip()
    slot = str(data.get('channel', '')).strip()
    if not key and not slot:
        raise ValueError('Select channel_key from the shared Data Table')
    matches = [c for c in document['channels'] if c['channel_key'] == key] if key else [
        c for c in document['channels'] if str(c['slot']) == slot]
    if len(matches) != 1:
        raise ValueError('Channel does not exist in the shared Data Table')
    channel = matches[0]
    if slot and slot != str(channel['slot']):
        raise ValueError('channel_key and legacy channel slot do not match')
    episode = str(data.get('episode', '')).strip()
    revision = str(data.get('revision', '1')).strip()
    if episode and not re.fullmatch(r'Video\d{2,4}', episode):
        raise ValueError('episode must be VideoNN')
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,30}', revision):
        raise ValueError('Invalid revision')
    return {**channel, 'channel': str(channel['slot']), 'episode': episode,
        'revision': revision, 'source_file': str(data.get('source_file', '')).strip(),
        'registry_version': version, 'dry_run': data.get('dry_run') is True,
        'confirm_start': data.get('confirm_start') is True,
        'request_source': 'picker' if data.get('request_source') == 'picker' else 'manual'}
