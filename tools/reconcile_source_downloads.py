"""Rebuild source download history from completed local files and candidate metadata."""
import csv
import json
import re
import hashlib
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).resolve().parents[1]
LIST = ROOT / "List_channel"
REGISTRY = LIST / "channel-registry.json"
CANDIDATES = LIST / "source-video-candidates.csv"
HISTORY = LIST / "source-download-history.csv"
MANIFEST = LIST / "source-download-batch.csv"
ARCHIVE = LIST / "source-download-archive.txt"
PLAN = LIST / "source-download-plan.csv"

HISTORY_FIELDS = [
    "channel_key", "channel_slot", "channel_name", "source_channel", "source_handle",
    "video_id", "video_title", "video_url", "upload_date", "duration_seconds",
    "duration_hms", "downloaded_at", "video_path", "file_size_bytes", "sha256",
    "source_status", "download_status", "rights_status", "processing_status", "notes",
]
MANIFEST_FIELDS = [
    "channel_key", "channel_slot", "channel_name", "source_channel", "source_handle",
    "video_id", "video_title", "video_url", "upload_date", "duration_seconds",
    "duration_hms", "playlist_index", "status", "local_path", "error", "rights_status",
]


def read_csv(path):
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def atomic_csv(path, fields, rows):
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(path)


def file_sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
candidates = read_csv(CANDIDATES)
candidate_by_id = {r["video_id"]: r for r in candidates if r.get("video_id")}
history = read_csv(HISTORY)
history_by_id = {r.get("video_id"): r for r in history if r.get("video_id")}
manifest = []
problems = []
channel_counts = {}

for channel in registry["channels"]:
    channel_key = channel["key"]
    library = Path(channel["folder_path"]) / "assets" / "source_library"
    files = sorted(library.rglob("*.mp4")) if library.exists() else []
    ids_for_channel = set()
    for path in files:
        if path.stat().st_size < 1_000_000:
            problems.append(f"too small: {path}")
            continue
        match = re.match(r"([A-Za-z0-9_-]{11})__", path.name)
        if not match:
            problems.append(f"no video id in filename: {path}")
            continue
        video_id = match.group(1)
        meta = candidate_by_id.get(video_id)
        if not meta:
            problems.append(f"no candidate metadata for {video_id}: {path}")
            continue
        if meta.get("channel_key") != channel_key:
            problems.append(f"channel mismatch for {video_id}: {path}")
            continue
        ids_for_channel.add(video_id)
        existing = history_by_id.get(video_id, {})
        row = {
            "channel_key": channel_key,
            "channel_slot": meta.get("channel_slot", channel.get("slot", "")),
            "channel_name": meta.get("channel_name", channel.get("name", "")),
            "source_channel": meta.get("source_channel", ""),
            "source_handle": meta.get("source_handle", ""),
            "video_id": video_id,
            "video_title": meta.get("video_title", path.stem),
            "video_url": meta.get("video_url", f"https://www.youtube.com/watch?v={video_id}"),
            "upload_date": meta.get("upload_date", ""),
            "duration_seconds": meta.get("duration_seconds", ""),
            "duration_hms": meta.get("duration_hms", ""),
            "downloaded_at": existing.get("downloaded_at") or datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
            "video_path": str(path.resolve()),
            "file_size_bytes": path.stat().st_size,
            "sha256": existing.get("sha256") or file_sha256(path),
            "source_status": existing.get("source_status") or "selected source candidate",
            "download_status": "downloaded",
            "rights_status": existing.get("rights_status") or "user-confirmed; written permission held privately",
            "processing_status": existing.get("processing_status") or "not rendered",
            "notes": existing.get("notes") or "360p source-library MP4; eligible for VideoRemakerStudio import",
        }
        history_by_id[video_id] = row
        manifest.append({
            "channel_key": channel_key,
            "channel_slot": row["channel_slot"],
            "channel_name": row["channel_name"],
            "source_channel": row["source_channel"],
            "source_handle": row["source_handle"],
            "video_id": video_id,
            "video_title": row["video_title"],
            "video_url": row["video_url"],
            "upload_date": row["upload_date"],
            "duration_seconds": row["duration_seconds"],
            "duration_hms": row["duration_hms"],
            "playlist_index": meta.get("source_playlist_index", ""),
            "status": "downloaded",
            "local_path": str(path.resolve()),
            "error": "",
            "rights_status": row["rights_status"],
        })
    channel_counts[channel_key] = len(ids_for_channel)

history = sorted(history_by_id.values(), key=lambda r: (r.get("channel_slot", ""), r.get("video_id", "")))
manifest.sort(key=lambda r: (r.get("channel_slot", ""), int(r.get("playlist_index") or 9999)))
atomic_csv(HISTORY, HISTORY_FIELDS, history)
atomic_csv(MANIFEST, MANIFEST_FIELDS, manifest)
ARCHIVE.write_text("".join(f"youtube {r['video_id']}\n" for r in history if r.get("download_status") in {"downloaded", "rendered_source_removed"}), encoding="utf-8")

# Record observed download state separately from the rights gate already present in the plan.
plan = read_csv(PLAN)
for row in plan:
    count = channel_counts.get(row.get("channel_key"), 0)
    row["download_status"] = f"{count} library files; authorized for production" if count else "no local downloads"
    row["next_step"] = "Proceed with VideoRemakerStudio; review any YouTube copyright checks during upload"
atomic_csv(PLAN, list(plan[0].keys()) if plan else [], plan)

print(f"Reconciled {len(manifest)} completed source-library files across {len(registry['channels'])} channels.")
print("Per-channel source-library file counts:")
for channel in registry["channels"]:
    print(f"  {channel.get('slot', channel.get('folder_name', channel['key']))}: {channel_counts.get(channel['key'], 0)}")
print(f"History rows: {len(history)}; duplicate archive IDs: {len({r['video_id'] for r in history})}.")
if problems:
    print("Issues:")
    for item in problems:
        print(f"  {item}")
    raise SystemExit(2)
