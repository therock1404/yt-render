"""Create one channel (folder + Data Table row payload) from a single source-channel URL.

Only a wrong URL is rejected. Duplicates, AI failure and transient network errors never block:
every valid line the user enters becomes its own channel and folder.
"""
import json
import re
import shutil
import subprocess
import threading
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlparse

import channel_registry
from ai_providers import run_agent

ROOT = Path(__file__).resolve().parent
BASE = ROOT.parents[1]
CHANNELS = BASE / 'List_channel'
YT_DLP = BASE / 'tools/yt-dlp-meta-venv/Scripts/yt-dlp.exe'
WORK = ROOT / 'channel-create-work'
SUBFOLDERS = ('assets/source_library', 'assets/reusable_backgrounds', 'projects')
LOCK = threading.Lock()
RECENT = []  # titles handed out but possibly not yet inserted into the Data Table
HIDDEN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
HOSTS = ('youtube.com', 'www.youtube.com', 'm.youtube.com')
NOT_FOUND = re.compile(r'does not exist|HTTP Error 404|Unable to recognize tab page|channel .* (?:was )?terminated|is not a valid URL', re.I)
# ai_providers.final_json only recognises answer objects that carry a "status" key.
SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['status', 'title', 'description'],
          'properties': {'status': {'type': 'string', 'enum': ['completed']}, 'title': {'type': 'string'},
                         'description': {'type': 'string'}}}


class InvalidSource(ValueError):
    pass


def decode(text):
    """Browsers copy non-ASCII handles percent-encoded (@Tu%E1%BB%95i...)."""
    return unicodedata.normalize('NFC', unquote(text))


def normalize(text):
    """Return (canonical_url, handle) or raise InvalidSource."""
    value = str(text or '').strip()
    if not value:
        raise InvalidSource('Dòng trống')
    if value.startswith('@'):
        value = decode(value)
    if re.fullmatch(r'@[\w.\-]{3,60}', value):
        return f'https://www.youtube.com/{value}', value
    if re.fullmatch(r'UC[\w-]{22}', value):
        return f'https://www.youtube.com/channel/{value}', ''
    if not re.match(r'https?://', value, re.I):
        value = 'https://' + value
    parsed = urlparse(value)
    if parsed.hostname not in HOSTS:
        raise InvalidSource('Không phải URL kênh YouTube: ' + str(text).strip())
    parts = [p for p in decode(parsed.path).split('/') if p]
    if parts and parts[0].startswith('@') and re.fullmatch(r'@[\w.\-]{3,60}', parts[0]):
        return f'https://www.youtube.com/{parts[0]}', parts[0]
    if len(parts) >= 2 and parts[0] == 'channel' and re.fullmatch(r'UC[\w-]{22}', parts[1]):
        return f'https://www.youtube.com/channel/{parts[1]}', ''
    if len(parts) >= 2 and parts[0] in ('c', 'user') and re.fullmatch(r'[\w.\-]{2,60}', parts[1]):
        return f'https://www.youtube.com/{parts[0]}/{parts[1]}', ''
    raise InvalidSource('URL không trỏ tới một kênh YouTube: ' + str(text).strip())


def fetch_metadata(url):
    """yt-dlp channel metadata. InvalidSource: channel is gone. RuntimeError: transient problem."""
    try:
        done = subprocess.run([str(YT_DLP), '--no-warnings', '--flat-playlist', '--dump-single-json', '--playlist-end', '8',
                               url.rstrip('/') + '/videos'], capture_output=True, text=True, encoding='utf-8',
                              errors='replace', timeout=120, creationflags=HIDDEN)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(str(exc))
    if done.returncode:
        if NOT_FOUND.search(done.stderr or ''):
            raise InvalidSource('Không tìm thấy kênh YouTube tại ' + url)
        raise RuntimeError((done.stderr or 'yt-dlp failed')[-300:])
    data = json.loads(done.stdout)
    titles = [e.get('title', '') for e in data.get('entries', []) if e.get('title')]
    title = re.sub(r'\s*-\s*Videos$', '', data.get('title') or '').strip()
    return {'source_title': data.get('channel') or title, 'source_channel_id': data.get('channel_id') or '',
            'source_handle': data.get('uploader_id') or '', 'about': (data.get('description') or '')[:1500],
            'recent_titles': titles[:8]}


def existing_slots():
    slots = set()
    try:
        slots |= {c['slot'] for c in channel_registry.load()[0]['channels']}
    except Exception:
        pass
    if CHANNELS.is_dir():
        for item in CHANNELS.iterdir():
            match = re.fullmatch(r'kênh\s*(\d+)', item.name)
            if match:
                slots.add(int(match.group(1)))
    return slots


def existing_names():
    try:
        return [c['name'] for c in channel_registry.load()[0]['channels'] if c['name']]
    except Exception:
        return []


def allocate_folder():
    """Reserve the next slot by creating its folder (mkdir without exist_ok cannot collide)."""
    with LOCK:
        slot = max(existing_slots() or {0}) + 1
        folder = CHANNELS / f'kênh {slot}'
        folder.mkdir()
        for sub in SUBFOLDERS:
            (folder / sub).mkdir(parents=True, exist_ok=True)
        return slot, folder


def release(folder):
    """Remove a freshly created skeleton folder; refuses when anything other than empty folders is inside."""
    path = Path(folder).resolve()
    if path.parent != CHANNELS.resolve() or not re.fullmatch(r'kênh \d+', path.name):
        raise ValueError('Not a channel folder')
    if any(p.is_file() and p.name != 'channel_profile.md' for p in path.rglob('*')):
        raise ValueError('Folder has files; not removed')
    shutil.rmtree(path)


def fallback_text(meta, handle, slot):
    title = (meta.get('source_title') or handle.lstrip('@') or f'kênh {slot}').strip()
    about = (meta.get('about') or '').strip().replace('\n', ' ')
    description = about[:300] or ('Kênh kể chuyện dựa trên nội dung của ' + title + '.')
    return title, description


def ai_text(meta, handle, slot, names, ask=None):
    prompt = f'''Bạn đặt tên và viết mô tả cho một kênh YouTube kể chuyện tiếng Việt mới.
Kênh nguồn (tham khảo chủ đề, KHÔNG sao chép tên): {meta.get('source_title') or handle}
Mô tả kênh nguồn: {meta.get('about') or '(không có)'}
Tiêu đề các video gần đây: {json.dumps(meta.get('recent_titles', []), ensure_ascii=False)}
Tên các kênh đã có (không trùng, không gần giống): {json.dumps(names, ensure_ascii=False)}
Trả về JSON: "status" = "completed"; "title" = tên kênh tiếng Việt 2-5 từ, dễ nhớ, viết được thành hashtag, không trùng tên có sẵn;
"description" = mô tả kênh 2-3 câu tiếng Việt nêu chủ đề và khán giả, không hứa hẹn quá mức.
Không dùng công cụ, không đọc file.'''
    WORK.mkdir(exist_ok=True)
    schema, answer, log = WORK / 'schema.json', WORK / f'kenh-{slot}-answer.json', WORK / f'kenh-{slot}.log'
    schema.write_text(json.dumps(SCHEMA), encoding='utf-8')
    (ask or _ask)(prompt, schema, answer, log)
    value = json.loads(answer.read_text(encoding='utf-8-sig'))
    title, description = str(value.get('title', '')).strip(), str(value.get('description', '')).strip()
    if not title or not description:
        raise ValueError('AI trả về tiêu đề hoặc mô tả rỗng')
    return title, description


def _ask(prompt, schema, answer, log):
    run_agent('channel-name', prompt, cwd=str(WORK), schema=schema, answer=answer, log=log, thinking='low',
              ai_seconds=120, tool_calls=2)


def unique_title(title, names):
    taken = {n.casefold() for n in names}
    candidate, number = title, 2
    while candidate.casefold() in taken:
        candidate, number = f'{title} {number}', number + 1
    return candidate


def create(source, fetch=None, ask=None):
    """Prepare one channel. Returns {'status': 'invalid', 'error'} or {'status': 'ready', 'row', 'notes'}."""
    try:
        url, handle = normalize(source)
        notes = []
        try:
            meta = (fetch or fetch_metadata)(url)
        except InvalidSource as exc:
            return {'status': 'invalid', 'source': str(source).strip(), 'error': str(exc)}
        except RuntimeError as exc:
            meta = {'source_title': '', 'source_channel_id': '', 'source_handle': '', 'about': '', 'recent_titles': []}
            notes.append('Chưa xác minh được kênh nguồn (' + str(exc)[:120] + '); đã tạo từ URL, ID kênh nguồn để trống')
    except InvalidSource as exc:
        return {'status': 'invalid', 'source': str(source).strip(), 'error': str(exc)}
    slot, folder = allocate_folder()
    names = existing_names() + RECENT
    handle = handle or meta.get('source_handle') or ''
    try:
        title, description = ai_text(meta, handle, slot, names, ask)
    except Exception as exc:
        title, description = fallback_text(meta, handle, slot)
        notes.append('AI chưa đặt được tên (' + str(exc)[:120] + '); dùng tên dự phòng từ kênh nguồn')
    title = unique_title(title, names)
    RECENT.append(title)
    (folder / 'channel_profile.md').write_text(f'# {title}'+chr(10)*2+description+chr(10)*2+f'Kênh nguồn: {url}'+chr(10), encoding='utf-8')
    row = {'channel_key': f'kenh-{slot}', 'channel_slot': f'kênh {slot}', 'channel_name': title, 'description': description,
           'folder_path': folder.as_posix(), 'source_url': url, 'source_handle': handle,
           'source_channel_id': meta.get('source_channel_id', ''), 'source_title': meta.get('source_title', '')}
    return {'status': 'ready', 'source': str(source).strip(), 'row': row, 'notes': notes}
