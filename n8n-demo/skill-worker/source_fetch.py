"""Scan a channel's source YouTube channel, plan which videos to produce, and download them (video + thumbnail).

Planning only reads metadata. The download itself runs later as production "stage 0" under the video's own
queue slot, so it respects the concurrency limit and never blocks other videos.
"""
import hashlib
import json
import random
import re
import subprocess
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import channel_registry
import history_store

ROOT = Path(__file__).resolve().parent
BASE = ROOT.parents[1]
YT_DLP = BASE / 'tools/yt-dlp-meta-venv/Scripts/yt-dlp.exe'
FFMPEG = BASE / 'tools/VideoRemakerStudio'
HIDDEN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
VIDEO_ID = re.compile(r'[A-Za-z0-9_-]{11}')
RIGHTS = 'user-confirmed; source channel supplied by the user'
THUMBNAIL_SUFFIX = '.thumbnail.jpg'
INFO_SUFFIX = '.source_info.txt'
CATALOG_SIZE = 200


def run_ytdlp(arguments, timeout):
    deno = BASE / 'tools/deno/deno.exe'
    runtime = ['--js-runtimes', f'deno:{deno}'] if deno.is_file() else []
    done = subprocess.run([str(YT_DLP), *runtime, '--no-warnings', *arguments], capture_output=True, text=True, encoding='utf-8',
                          errors='replace', timeout=timeout, creationflags=HIDDEN)
    if done.returncode:
        raise RuntimeError((done.stderr or 'yt-dlp failed')[-1500:])
    return done.stdout


def safe(text, limit=80):
    return re.sub(r'[^\w.-]+', '_', text or '').strip('._')[:limit]


def library_path(folder, handle, video_id, title):
    root = (Path(folder) / 'assets/source_library').resolve()
    return root / (safe(handle) or 'source') / f'{video_id}__{safe(title) or video_id}.mp4'


def video_id_of(path):
    name = Path(path).name
    return name[:11] if VIDEO_ID.fullmatch(name[:11]) and (len(name) == 11 or name[11:13] == '__') else ''


def slot_key(row):
    match = re.fullmatch(r'kênh (\d+)', row.get('channel_slot') or '')
    return 'kenh-' + match[1] if match else row.get('channel_key', '')


def thumbnail_of(path):
    return Path(path).with_name(Path(path).stem + THUMBNAIL_SUFFIX)


def info_of(path):
    return Path(path).with_name(Path(path).stem + INFO_SUFFIX)


def write_info(target, vid, meta):
    """Title, link, upload date and description of the source video, saved beside the library file."""
    target = Path(target)
    lines = ['TIÊU ĐỀ VIDEO NGUỒN', str(meta.get('title') or '').strip(), '',
             'LINK: https://www.youtube.com/watch?v=' + vid,
             'KÊNH NGUỒN: ' + str(meta.get('channel') or meta.get('uploader') or '').strip(),
             'NGÀY ĐĂNG: ' + str(meta.get('upload_date') or '').strip(), '',
             'MÔ TẢ VIDEO NGUỒN', str(meta.get('description') or '').strip(), '']
    temp = target.with_name(target.name + '.partial')
    temp.write_text(chr(10).join(lines), encoding='utf-8')
    temp.replace(target)


def usable(detail):
    status = detail.get('live_status')
    if detail.get('is_live') or status in ('is_live', 'is_upcoming', 'post_live'):
        return False
    return (detail.get('duration') or 0) > 0 and detail.get('availability') in (None, 'public', 'unlisted')


def library_unused(key, reserved):
    """Already-downloaded sources of this channel that were never rendered (includes ones a failed run left)."""
    channel = channel_registry.resolve({'channel_key': key})
    library = (Path(channel['folder_path']) / 'assets/source_library').resolve()
    _, rows = history_store.read()
    picks = []
    for row in rows:
        if row.get('channel_key') != key or 'user-confirmed' not in row.get('rights_status', '').lower():
            continue
        if row.get('processing_status') == 'rendered_and_qc_passed' or row.get('download_status') == 'rendered_source_removed':
            continue
        path = Path(row.get('video_path', '')).resolve()
        if path.is_relative_to(library) and path.is_file() and str(path).lower() not in reserved:
            picks.append({'video_id': row.get('video_id', ''), 'title': row.get('video_title', ''), 'path': path, 'origin': 'library'})
    return picks


def plan(key, count, reserved=(), fetch_catalog=None, fetch_detail=None):
    """Pick `count` videos for one channel: unused downloaded sources first, then newest unseen videos on the source channel."""
    channel = channel_registry.resolve({'channel_key': key})
    reserved = {str(Path(p).resolve()).lower() for p in reserved if p}
    picks = [p for p in library_unused(key, reserved)][:count]
    chosen = {str(p['path']).lower() for p in picks}
    if len(picks) < count:
        source = channel.get('source_url') or ''
        if not source.startswith('https://www.youtube.com/'):
            raise ValueError(f"{channel['name']}: Data Table chưa có URL kênh nguồn hợp lệ")
        _, rows = history_store.read()
        known = {r.get('video_id') for r in rows if r.get('channel_key') == key}
        known |= {video_id_of(p) for p in reserved} | {p['video_id'] for p in picks}
        listing = (fetch_catalog or catalog)(source)
        handle = channel.get('source_handle') or ''
        for entry in listing:
            vid = entry.get('id', '')
            if len(picks) >= count:
                break
            if not VIDEO_ID.fullmatch(vid) or vid in known:
                continue
            info = (fetch_detail or detail)(vid)
            if not usable(info):
                continue
            path = library_path(channel['folder_path'], handle, vid, info.get('title') or entry.get('title') or vid)
            if str(path).lower() in reserved or str(path).lower() in chosen:
                continue
            picks.append({'video_id': vid, 'title': info.get('title', ''), 'path': path, 'origin': 'new',
                          'duration': info.get('duration')})
            chosen.add(str(path).lower())
    if not picks:
        raise ValueError(f"{channel['name']}: không tìm thấy video chưa làm trên kênh nguồn")
    return picks


def normalize_source(value):
    value = str(value or '').strip()
    match = re.fullmatch(r'(?:(?:https?://)?(?:www\.|m\.)?youtube\.com/)?(@[\w.-]+|channel/UC[\w-]{22}|(?:user|c)/[\w.-]+)(?:/videos)?/?(?:\?[^#\s]*)?', value)
    if not match or match[1].split('/')[-1].strip('.') == '':
        raise ValueError('Nhập URL kênh YouTube hoặc @handle hợp lệ')
    return 'https://www.youtube.com/' + match[1]


def batch_channel(request):
    from footage_coverage import linked
    key = request['channel_key']
    if not re.fullmatch(r'kenh-[1-9]\d{0,3}', key):
        raise ValueError('Mã kênh không hợp lệ')
    slot = key[5:]
    source = normalize_source(request['source_url'])
    handle = source.split('/')[-1]
    root = BASE / 'List_channel'
    channel = root / f'kênh {slot}'
    for folder in (root, channel, channel / 'projects', channel / 'assets', channel / 'assets/source_library',
                   channel / 'assets/source_library' / (safe(handle) or 'source')):
        folder.mkdir(exist_ok=True)
        if linked(folder):
            raise ValueError(f'Không dùng liên kết thư mục: {folder}')
    return dict(channel_key=key, slot=int(slot), channel=slot, name=channel.name, folder_path=str(channel),
                source_url=source, source_handle=handle, registry_version='batch', episode=request.get('episode',''))


def catalog(source, limit=CATALOG_SIZE):
    url = source.rstrip('/') + ('' if source.rstrip('/').endswith('/videos') else '/videos')
    data = json.loads(run_ytdlp(['--flat-playlist', '--dump-single-json', *(['--playlist-end', str(limit)] if limit else []), url], 240))
    return data.get('entries', [])


_catalog_lock = threading.Lock()
_catalogs = {}


def remember_catalog(source, entries):
    with _catalog_lock:
        _catalogs[source] = {vid: entry.get('title') for vid, entry in entries.items()}


def replacement_pool(source):
    # A resumed gateway has no in-memory catalog. Fetch once outside the queue lock.
    with _catalog_lock:
        if source not in _catalogs:
            _catalogs[source] = {
                row['id']: row.get('title') for row in catalog(source, limit=None)
                if VIDEO_ID.fullmatch(row.get('id') or '')
                and row.get('live_status') not in ('is_live', 'is_upcoming', 'post_live')
                and row.get('availability') in (None, 'public', 'unlisted')}
        return _catalogs[source]


def login_required(error):
    return any(term in str(error).casefold() for term in
               ('sign in', 'login', 'log in', 'verify', 'captcha', 'not a bot', 'botdetection',
                'bot detection', 'đăng nhập', 'xác minh'))


def defer_source(queue, job, error):
    """Caller holds queue.lock. Preserve the episode and release its download slot."""
    request = job['request']
    if login_required(error):
        queue.data['download_pause'] = time.time() + 900
    job.setdefault('rejected_sources', []).append(request['video_id'])
    job.update(status='queued', warning=str(error)[:1500],
               replace_after=time.time() + (900 if login_required(error) else 0))
    if job['ticket_id'] in queue.data['active']:
        queue.data['active'].remove(job['ticket_id'])


def compatibility_error(exc):
    return not login_required(exc) and any(term in str(exc).lower() for term in
        ('http error 405', 'method not allowed', 'unable to extract', 'signature extraction failed',
         'requested format is not available', 'no video formats found', 'unsupported url'))


def alternate(vid, timeout, target=None):
    args = [str(YT_DLP.with_name('python.exe')), str(ROOT / 'alternate_download.py'), vid]
    if target:
        args.append(str(target))
    result = subprocess.run(args, timeout=timeout, capture_output=True, text=True,
                            encoding='utf-8', errors='replace', creationflags=HIDDEN)
    if result.returncode:
        raise RuntimeError('PyTubeFix: ' + result.stderr[-1500:])
    return json.loads(result.stdout.strip().splitlines()[-1])


def detail(vid):
    try:
        return json.loads(run_ytdlp(['--no-playlist', '--dump-single-json', 'https://www.youtube.com/watch?v=' + vid], 120))
    except RuntimeError as exc:
        if not compatibility_error(exc):
            raise
        return alternate(vid, 120)


def download_thumbnail(vid, target):
    """Highest resolution YouTube still available for the source video (maxres, then sd, then hq)."""
    target = Path(target)
    if target.is_file() and target.stat().st_size > 5000:
        return True
    for name in ('maxresdefault', 'sddefault', 'hqdefault'):
        request = urllib.request.Request(f'https://i.ytimg.com/vi/{vid}/{name}.jpg', headers={'User-Agent': 'Mozilla/5.0'})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                data = response.read()
        except OSError:
            continue
        if len(data) > 5000 and data[:2] == b'\xff\xd8':
            temp = target.with_suffix('.tmp')
            temp.write_bytes(data)
            temp.replace(target)
            return True
    return False


def library_entry(path, key, vid):
    """Accept only regular per-channel source paths, including not-yet-created targets."""
    from footage_coverage import linked
    if not re.fullmatch(r'kenh-[1-9]\d{0,3}', key or ''):
        return False
    root = BASE / 'List_channel'
    library = root / f'kênh {key[5:]}' / 'assets/source_library'
    path = Path(path)
    if path.parent.parent != library or path.parent.name in ('.', '..') or path.suffix.lower() != '.mp4' or video_id_of(path) != vid:
        return False
    for folder in (root, library.parent.parent, library.parent, library, path.parent):
        if linked(folder) or not folder.is_dir():
            return False
    return all(not file.exists() or (not linked(file) and file.is_file())
               for file in (path, thumbnail_of(path), info_of(path)))


def link_source(source, target):
    """Give each episode its own NTFS names. Removing one name leaves all other readers intact."""
    if source == target:
        return
    if target.exists() and not target.samefile(source):
        return
    for src, dest in ((source, target), (thumbnail_of(source), thumbnail_of(target)), (info_of(source), info_of(target))):
        if src.is_file() and not dest.exists():
            dest.hardlink_to(src)


class SourceFetch:
    """Per-ticket stage 0: download the planned source video and its thumbnail inside the video's queue slot."""

    def __init__(self, queue):
        self.queue = queue
        self.lock = threading.RLock()
        self.source_locks = {}
        self.jobs = {}
        with queue.lock:
            changed = False
            for job in queue.data['jobs']:
                # Older gateways recorded download failures as AI warnings and held the slot.
                if (job.get('soft_error') and not job.get('run_id')
                        and job['status'] in ('fetching', 'admitted', 'preparing')):
                    error = job.pop('soft_error')
                    if job['request'].get('shared_batch') and job['status'] == 'fetching':
                        defer_source(queue, job, error)
                    else:
                        job.update(status='failed', error=error, finished_at=time.time())
                        if job['ticket_id'] in queue.data['active']:
                            queue.data['active'].remove(job['ticket_id'])
                    changed = True
                elif (job['request'].get('shared_batch') and not job.get('run_id')
                      and job['status'] in ('fetching', 'admitted', 'ready', 'prefetch', 'preparing')):
                    # Revalidate existing files through the bounded download pool after restart.
                    job['status'] = 'queued'
                    if job['ticket_id'] in queue.data['active']:
                        queue.data['active'].remove(job['ticket_id'])
                    changed = True
                elif job['status'] == 'fetching':  # gateway restarted mid-download: yt-dlp resumes with --continue
                    job.update(status='admitted', admitted_at=time.time())
                    changed = True
            if changed:
                queue.save()

    def status(self, ticket):
        with self.lock:
            job = dict(self.jobs.get(ticket, {'status': 'not_started'}))
        return {**job, 'ticket_id': ticket, 'terminal': job['status'] in ('succeeded', 'failed')}

    def start(self, ticket):
        with self.lock:
            if self.jobs.get(ticket, {}).get('status') in ('running', 'succeeded'):
                return self.status(ticket)
        with self.queue.lock:
            job = self.queue.active_job(ticket)
            if not job:
                raise ValueError('Video này chưa đến lượt xử lý')
            request = dict(job['request'])
            if self.queue.pipeline and request.get('shared_batch') and job['status'] != 'prefetch':
                return self.status(ticket)
            replace = 'replace_after' in job
            job['status'] = 'fetching'
            self.queue.save()
        with self.lock:
            self.jobs[ticket] = {'status': 'running', 'message': 'Đang chuẩn bị tải video nguồn'}
        threading.Thread(target=self.run, args=(ticket, request, replace), daemon=True).start()
        return self.status(ticket)

    def update(self, ticket, **values):
        with self.lock:
            self.jobs[ticket].update(values)

    def replace_source(self, ticket, request):
        pool = replacement_pool(request['source_url'])
        channel = batch_channel(request)
        key = request['channel_key']
        _, rows = history_store.read()
        excluded = {row.get('video_id') for row in rows if slot_key(row) == key}
        with self.queue.lock:
            job = self.queue.active_job(ticket)
            if not job or job['status'] != 'fetching':
                raise RuntimeError('Tác vụ không còn ở bước tải nguồn')
            for peer in self.queue.data['jobs']:
                other = peer['request']
                if other['channel_key'] == key:
                    excluded.add(other.get('video_id') or video_id_of(other.get('source_file') or ''))
                    excluded.update(peer.get('rejected_sources', []))
            choices = [vid for vid in pool if vid not in excluded]
            if not choices:
                raise ValueError(f'{key} đã hết nguồn chưa dùng để tải bù')
            vid = random.choice(choices)
            path = library_path(channel['folder_path'], channel['source_handle'], vid, pool[vid])
            request.update(video_id=vid, source_file=str(path), independent_source=True)
            job['request'] = dict(request)
            job.pop('replace_after')
            self.queue.save()

    def run(self, ticket, request, replace=False):
        try:
            if replace:
                self.replace_source(ticket, request)
                replace = False
            result = self.fetch(ticket, request)
            with self.queue.lock:
                job = self.queue.active_job(ticket)
                if job:
                    ready = self.queue.pipeline and request.get('shared_batch')
                    job.update(status='ready' if ready else 'admitted', admitted_at=time.time())
                    self.update(ticket, status='succeeded', **result)
                    self.queue.save()
        except Exception as exc:
            if replace and login_required(exc):
                with self.queue.lock:
                    job = self.queue.active_job(ticket)
                    if job:
                        self.queue.data['download_pause'] = time.time() + 900
                        job.update(status='queued', replace_after=self.queue.data['download_pause'])
                        self.queue.data['active'].remove(ticket)
                        self.queue.save()
                        self.update(ticket, status='not_started', message='Chờ xác minh YouTube')
                        return
            if request.get('shared_batch') and not replace and not isinstance(exc, (PermissionError, FileNotFoundError)):
                with self.queue.lock:
                    job = self.queue.active_job(ticket)
                    if job and job['status'] == 'fetching':
                        defer_source(self.queue, job, exc)
                        self.queue.save()
                        self.update(ticket, status='not_started', message='Chờ đổi nguồn')
                        return
            self.update(ticket, status='failed', error=str(exc), message='Không tải được video nguồn')
            try:
                self.queue.fail(ticket, 'Tải nguồn: ' + str(exc))
            except Exception:
                pass

    def command(self, arguments, timeout):
        return run_ytdlp(arguments, timeout)

    def fetch(self, ticket, request):
        if not request.get('shared_batch'):
            return self._fetch(ticket, request)
        vid = request['video_id']
        if not VIDEO_ID.fullmatch(vid):
            raise ValueError('Mã video nguồn không hợp lệ')
        if request.get('independent_source'):
            if not library_entry(Path(request['source_file']), request['channel_key'], vid):
                raise ValueError('Đường dẫn thư viện nguồn không hợp lệ')
            return self._fetch(ticket, request)
        with self.lock:
            gate = self.source_locks.setdefault(vid, threading.Lock())
        with gate:
            path = Path(request['source_file'])
            if not library_entry(path, request['channel_key'], vid):
                raise ValueError('Đường dẫn thư viện nguồn không hợp lệ')
            _, rows = history_store.read()
            candidates = [r for r in rows if r.get('video_id') == vid and r.get('video_path')
                          and 'user-confirmed' in r.get('rights_status', '').lower()]
            if not path.exists():
                for row in candidates:
                    existing = Path(row['video_path'])
                    if not library_entry(existing, slot_key(row), vid) or not existing.is_file():
                        continue
                    try:
                        with existing.open('rb') as stream:
                            if hashlib.file_digest(stream, 'sha256').hexdigest() != row.get('sha256'):
                                continue
                        link_source(existing, path)
                        break
                    except FileNotFoundError:
                        # The other channel may just have finished QC and released its name.
                        if path.exists():
                            break
            result = self._fetch(ticket, request, candidates)
            # Pin the content for waiting tickets before this ticket can render and remove its source.
            with self.queue.lock:
                peers = [j['request'] for j in self.queue.data['jobs']
                         if j['status'] in ('queued', 'admitted', 'fetching')
                         and not j['request'].get('independent_source')
                         and j['request'].get('shared_batch') and j['request'].get('video_id') == vid]
            for peer in peers:
                target = Path(peer['source_file'])
                if target != path and library_entry(target, peer['channel_key'], vid):
                    link_source(path, target)
            return result

    def _fetch(self, ticket, request, candidates=()):
        key = request['channel_key']
        channel = batch_channel(request) if request.get('shared_batch') else channel_registry.resolve({'channel_key': key})
        path = Path(request['source_file']).resolve()
        library = (Path(channel['folder_path']) / 'assets/source_library').resolve()
        if not path.is_relative_to(library):
            raise ValueError('Nguồn nằm ngoài thư viện của kênh')
        vid = video_id_of(path)
        if not vid:
            raise ValueError('Không đọc được mã video từ tên file nguồn')
        thumb = thumbnail_of(path)
        if path.is_file() and path.stat().st_size >= 1_000_000:
            self.update(ticket, message='Video nguồn đã có trong thư viện')
            info = None
        else:
            self.update(ticket, message='Đang đọc thông tin video nguồn')
            info = detail(vid)
            if not usable(info):
                raise ValueError('Video nguồn không còn khả dụng (đang live, riêng tư hoặc đã gỡ)')
            path.parent.mkdir(parents=True, exist_ok=True)
            self.update(ticket, message='Đang tải: ' + str(info.get('title', vid)))
            arguments = ['--no-playlist', '--continue', '--no-overwrites', '--retries', '2', '--fragment-retries', '2',
                         '--socket-timeout', '30', '--abort-on-unavailable-fragments',
                         '--sleep-requests', '1', '--sleep-interval', '5', '--max-sleep-interval', '15',
                         '--concurrent-fragments', '1', '-f',
                         'bestvideo[height<=360][ext=mp4]+bestaudio[ext=m4a]/best[height<=360][ext=mp4]/best[height<=360]',
                         '--merge-output-format', 'mp4', '--ffmpeg-location', str(FFMPEG), '-o', str(path),
                         'https://www.youtube.com/watch?v=' + vid]
            deadline = time.monotonic() + 900
            for attempt in range(2):
                try:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError('Quá 15 phút tải video nguồn')
                    if info.get('_alternate'):
                        info = alternate(vid, remaining, path)
                    else:
                        self.command(arguments, remaining)
                    break
                except subprocess.TimeoutExpired as exc:
                    raise TimeoutError('Quá 15 phút tải video nguồn') from exc
                except RuntimeError as exc:
                    # YouTube answers 403 on a stale media URL after a few downloads; a fresh run gets a new URL.
                    message = str(exc).lower()
                    if compatibility_error(exc) and not info.get('_alternate'):
                        self.update(ticket, message='yt-dlp không tương thích, chuyển sang PyTubeFix')
                        info = alternate(vid, max(1, deadline - time.monotonic()), path)
                        break
                    if ('403' not in message or attempt or deadline - time.monotonic() <= 60
                            or login_required(message)):
                        raise
                    self.update(ticket, message=f'YouTube trả 403, đợi {60 * (attempt + 1)}s rồi tải lại')
                    time.sleep(60 * (attempt + 1))
            if not path.is_file() or path.stat().st_size < 1_000_000:
                raise RuntimeError('Không có file nguồn đầy đủ sau khi tải')
        self.update(ticket, message='Đang tải thumbnail video nguồn')
        thumbnail_ok = download_thumbnail(vid, thumb)
        sidecar = info_of(path)
        if not sidecar.is_file() or sidecar.stat().st_size < 20:
            self.update(ticket, message='Đang lưu tiêu đề và mô tả video nguồn')
            try:
                write_info(sidecar, vid, info if info is not None else detail(vid))
            except Exception:
                pass  # title/description are a bonus: a video removed from YouTube must not stop production
        with path.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        if request.get('shared_batch') and (not thumbnail_ok or not sidecar.is_file() or sidecar.stat().st_size < 20):
            raise ValueError('Chưa tải đủ thumbnail và thông tin nguồn, giữ video để thử lại')
        if info is None and request.get('shared_batch'):
            prior = next((r for r in candidates if r.get('sha256') == digest), None)
            if prior:
                info = dict(channel=prior.get('source_channel'), title=prior.get('video_title'),
                            duration=prior.get('duration_seconds'), upload_date=prior.get('upload_date'))
            else:
                info = detail(vid)
        if info is not None:
            history_store.append({
                'channel_key': key, 'channel_slot': f"kênh {channel['slot']}", 'channel_name': channel['name'],
                'source_channel': info.get('channel', ''), 'source_handle': channel.get('source_handle', ''),
                'video_id': vid, 'video_title': info.get('title', ''), 'video_url': 'https://www.youtube.com/watch?v=' + vid,
                'upload_date': info.get('upload_date', ''), 'duration_seconds': info.get('duration', ''),
                'downloaded_at': datetime.now(timezone.utc).isoformat(), 'video_path': str(path),
                'file_size_bytes': path.stat().st_size, 'sha256': digest, 'source_status': channel['source_url'] if request.get('shared_batch') else 'Data Table source channel',
                'download_status': 'downloaded', 'rights_status': RIGHTS, 'processing_status': 'not rendered',
                'notes': 'Downloaded by production stage 0, 360p'})
            history_store.archive_add(vid)
        return {'video_path': str(path), 'thumbnail_path': str(thumb) if thumbnail_ok else '', 'thumbnail_ok': thumbnail_ok,
                'message': 'Đã tải video nguồn' + ('' if thumbnail_ok else ' (chưa tải được thumbnail nguồn)')}
