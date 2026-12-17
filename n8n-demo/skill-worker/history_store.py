"""Cross-process safe access to List_channel/source-download-history.csv and the download archive.

The gateway (per-video source downloads) and the production worker (delivery finalizer) both rewrite
these files, so every read-modify-write goes through one Windows file lock.
"""
import csv
import msvcrt
import os
import time
from contextlib import contextmanager
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]
CHANNELS = BASE / 'List_channel'
HISTORY = CHANNELS / 'source-download-history.csv'
ARCHIVE = CHANNELS / 'source-download-archive.txt'
LOCK = CHANNELS / 'source-download-history.lock'
FIELDS = ('channel_key,channel_slot,channel_name,source_channel,source_handle,video_id,video_title,'
          'video_url,upload_date,duration_seconds,duration_hms,downloaded_at,video_path,file_size_bytes,'
          'sha256,source_status,download_status,rights_status,processing_status,notes').split(',')


@contextmanager
def locked(timeout=120):
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK, 'a+b') as handle:
        if handle.seek(0, os.SEEK_END) == 0:
            handle.write(b'0')
            handle.flush()
        deadline = time.time() + timeout
        while True:
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.time() > deadline:
                    raise TimeoutError('Không khóa được lịch sử nguồn trong thời gian cho phép')
                time.sleep(0.2)
        try:
            yield
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def read():
    """Return (fieldnames, rows). Callers that modify must hold locked()."""
    if not HISTORY.exists():
        return FIELDS.copy(), []
    with HISTORY.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        return reader.fieldnames, list(reader)


def write(fields, rows):
    temp = HISTORY.with_suffix('.locked.tmp')
    with temp.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    os.replace(temp, HISTORY)


def append(row):
    """Add one row (missing columns blank). Skips when the same channel/video is already recorded."""
    with locked():
        fields, rows = read()
        if any(r.get('channel_key') == row.get('channel_key') and r.get('video_id') == row.get('video_id') for r in rows):
            return False
        rows.append({field: row.get(field, '') for field in fields})
        write(fields, rows)
        return True


def archive_add(video_id):
    with locked():
        lines = ARCHIVE.read_text(encoding='utf-8-sig').splitlines() if ARCHIVE.exists() else []
        if 'youtube ' + video_id not in lines:
            with ARCHIVE.open('a', encoding='utf-8') as stream:
                stream.write(('' if not lines or lines[-1] == '' else '\n') + 'youtube ' + video_id + '\n')
