"""Refill one channel only, using its Data Table source and persistent download history."""
import csv
import hashlib
import json
import os
import re
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import channel_registry
import production_form
from media import process_alive

ROOT = Path(__file__).resolve().parent
BASE = ROOT.parents[1]
HIDDEN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


class SourceRefill:
    def __init__(self, queue):
        self.queue = queue
        self.lock = threading.RLock()
        self.path = ROOT / 'source-refill-jobs.json'
        self.jobs = json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else {}
        for job in self.jobs.values():
            if job['status'] in ('waiting', 'running'):
                job.update(status='failed', error='Bộ tải đã khởi động lại; kiểm tra file tải dở trước khi thử lại')
        # Never overlap an orphaned downloader after a gateway restart.
        self.orphan_pid = next((j.get('download_pid') for j in self.jobs.values() if j.get('download_pid') and process_alive(j['download_pid'])), None)
        if not self.orphan_pid and str(queue.data.get('maintenance', '')).startswith('refill:'):
            queue.end_maintenance(queue.data['maintenance'])
        self.save()

    def save(self):
        temp = self.path.with_suffix('.tmp')
        temp.write_text(json.dumps(self.jobs, ensure_ascii=False, indent=2), encoding='utf-8')
        temp.replace(self.path)

    def status(self, key):
        with self.lock:
            job = dict(self.jobs.get(key, {'channel_key': key, 'status': 'not_started'}))
        return {**job, 'terminal': job['status'] in ('succeeded', 'failed')}

    def start(self, key, count=None):
        channel_registry.resolve({'channel_key': key})
        with self.lock:
            old = self.jobs.get(key, {})
            if old.get('status') in ('waiting', 'running'):
                return self.status(key)
            if self.orphan_pid and process_alive(self.orphan_pid):
                raise RuntimeError('A previous downloader is still alive; wait before retrying')
            if self.orphan_pid:
                self.orphan_pid = None
                token = self.queue.data.get('maintenance')
                if token:
                    self.queue.end_maintenance(token)
            count = int(count) if count else None
            if count is not None and not 1 <= count <= production_form.MAX_COUNT:
                raise ValueError('Số video tải bổ sung không hợp lệ')
            self.jobs[key] = {'channel_key': key, 'status': 'waiting', 'downloaded': 0, 'requested': count or 3, 'exact': bool(count),
                              'message': 'Chờ máy rảnh để tải bổ sung; không chạy song song với sản xuất video'}
            self.save()
            threading.Thread(target=self.run, args=(key,), daemon=True).start()
            return self.status(key)

    def update(self, key, **values):
        with self.lock:
            self.jobs[key].update(values)
            self.save()

    def command(self, key, arguments, timeout):
        executable = BASE / 'tools/yt-dlp-meta-venv/Scripts/yt-dlp.exe'
        with subprocess.Popen([str(executable), '--no-warnings', *arguments], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace',
                              creationflags=HIDDEN) as proc:
            self.update(key, download_pid=proc.pid)
            try:
                out, err = proc.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                raise RuntimeError('Tải nguồn quá thời gian cho phép')
            finally:
                self.update(key, download_pid=None)
            if proc.returncode:
                raise RuntimeError(err[-1500:] or 'yt-dlp failed')
            return out

    def run(self, key):
        token = 'refill:' + key
        acquired = False
        try:
            while not self.queue.begin_maintenance(token):
                time.sleep(5)
            acquired = True
            # Recheck after waiting: another request may already have replenished it.
            requested, exact = self.jobs[key].get('requested', 3), self.jobs[key].get('exact', False)
            if not exact and production_form.sources(key)['available']:
                self.update(key, status='succeeded', message='Thư viện đã có nguồn khả dụng', finished_at=time.time())
                return
            selected = channel_registry.resolve({'channel_key': key})
            source = selected.get('source_url') or selected.get('url') or ''
            parsed = urlparse(source)
            if parsed.scheme != 'https' or parsed.hostname not in ('youtube.com', 'www.youtube.com'):
                raise ValueError('Data Table cần URL kênh nguồn YouTube hợp lệ')
            history = BASE / 'List_channel/source-download-history.csv'
            with history.open(encoding='utf-8-sig', newline='') as stream:
                reader = csv.DictReader(stream)
                fields, rows = reader.fieldnames, list(reader)
            handle = selected.get('source_handle') or selected.get('handle') or ''
            if not any(r.get('channel_key') == key and r.get('source_handle') == handle and 'user-confirmed' in r.get('rights_status', '').lower() for r in rows):
                raise ValueError('Nguồn tham khảo mới chưa có xác nhận quyền trong lịch sử tải')
            archive = BASE / 'List_channel/source-download-archive.txt'
            archive_lines = set(archive.read_text(encoding='utf-8-sig').splitlines()) if archive.exists() else set()
            archived_ids = set()
            for line in archive_lines:
                parts = line.split()
                candidate = parts[1] if len(parts) > 1 and parts[0] == 'youtube' else (parts[0] if parts else '')
                if re.fullmatch(r'[A-Za-z0-9_-]{11}', candidate):
                    archived_ids.add(candidate)
            known = {r.get('video_id') for r in rows} | archived_ids
            self.update(key, status='running', message='Đang tìm video mới dài hơn 60 phút tại nguồn trong Data Table')
            catalog = json.loads(self.command(key, ['--flat-playlist', '--dump-single-json', '--playlist-end', '100', source.rstrip('/') + ('' if source.rstrip('/').endswith('/videos') else '/videos')], 180))
            downloaded = 0
            stop_error = None
            for candidate in catalog.get('entries', []):
                vid = candidate.get('id', '')
                if not re.fullmatch(r'[A-Za-z0-9_-]{11}', vid) or vid in known:
                    continue
                detail = json.loads(self.command(key, ['--no-playlist', '--dump-single-json', 'https://www.youtube.com/watch?v=' + vid], 90))
                if (detail.get('duration') or 0) <= 3600 or detail.get('is_live'):
                    continue
                channel = Path(selected['folder_path']).resolve()
                if not channel.is_relative_to((BASE / 'List_channel').resolve()):
                    raise ValueError('Invalid channel folder')
                safe_handle = re.sub(r'[^\w.-]+', '_', handle).strip('._') or 'source'
                folder = channel / 'assets/source_library' / safe_handle
                folder.mkdir(parents=True, exist_ok=True)
                title = re.sub(r'[^\w.-]+', '_', detail.get('title', vid)).strip('._')[:80]
                output = folder / f'{vid}__{title}.mp4'
                self.update(key, message='Đang tải: ' + detail.get('title', vid))
                args = ['--no-playlist', '--continue', '--no-overwrites', '--retries', '10', '--fragment-retries', '10',
                        '--sleep-requests', '1', '--sleep-interval', '5', '--max-sleep-interval', '15'] + ['--concurrent-fragments', '1', '-f', 'bestvideo[height<=360][ext=mp4]+bestaudio[ext=m4a]/best[height<=360][ext=mp4]/best[height<=360]', '--merge-output-format', 'mp4', '--ffmpeg-location', str(BASE / 'tools/VideoRemakerStudio'), '-o', str(output), 'https://www.youtube.com/watch?v=' + vid]
                try:
                    for attempt in range(3):
                        try:
                            self.command(key, args, 1800)
                            break
                        except RuntimeError as exc:
                            # YouTube often answers 403 on a stale media URL after a few downloads: a fresh run gets a new URL.
                            if '403' not in str(exc) or attempt == 2:
                                raise
                            self.update(key, message=f'YouTube trả 403, đợi {60 * (attempt + 1)}s rồi tải lại')
                            time.sleep(60 * (attempt + 1))
                except RuntimeError as exc:
                    if not downloaded:
                        raise
                    stop_error = str(exc)[-300:]  # keep the videos already downloaded; the form continues with them
                    break
                if not output.is_file() or output.stat().st_size < 1000000:
                    raise RuntimeError('Không có file nguồn đầy đủ sau tải')
                with output.open('rb') as stream:
                    digest = hashlib.file_digest(stream, 'sha256').hexdigest()
                row = dict.fromkeys(fields, '')
                row.update(channel_key=key, channel_slot=f"kênh {selected['slot']}", channel_name=selected['name'], source_channel=detail.get('channel', ''), source_handle=handle, video_id=vid, video_title=detail.get('title', ''), video_url='https://www.youtube.com/watch?v=' + vid, upload_date=detail.get('upload_date', ''), duration_seconds=detail['duration'], downloaded_at=datetime.now(timezone.utc).isoformat(), video_path=str(output), file_size_bytes=output.stat().st_size, sha256=digest, source_status='Data Table source channel', download_status='downloaded', rights_status='user-confirmed; same approved source handle', processing_status='not rendered', notes='Auto-refill, 360p; no rendering started')
                rows.append(row)
                temp = history.with_suffix('.refill.tmp')
                with temp.open('w', encoding='utf-8-sig', newline='') as stream:
                    writer = csv.DictWriter(stream, fieldnames=fields)
                    writer.writeheader()
                    writer.writerows(rows)
                temp.replace(history)
                archive_lines.add('youtube ' + vid)
                archive_temp = archive.with_suffix('.refill.tmp')
                archive_temp.write_text('\n'.join(sorted(archive_lines)) + '\n', encoding='utf-8')
                archive_temp.replace(archive)
                known.add(vid)
                downloaded += 1
                self.update(key, downloaded=downloaded)
                if downloaded >= requested:
                    break
            if not downloaded:
                raise RuntimeError('Không tìm thấy nguồn mới phù hợp trong 100 video gần nhất; không tải lại video cũ')
            note = '' if downloaded >= requested else (f' (cần {requested}; dừng tải vì lỗi: {stop_error})' if stop_error
                                                       else f' (cần {requested}, nguồn chỉ còn {downloaded} video mới phù hợp)')
            self.update(key, status='succeeded', finished_at=time.time(), message=f'Đã bổ sung {downloaded} video mới{note}; mời chọn nguồn')
        except Exception as exc:
            self.update(key, status='failed', error=str(exc), finished_at=time.time(), message='Không bổ sung được nguồn; xem lỗi trước khi thử lại')
        finally:
            if acquired:
                self.queue.end_maintenance(token)
