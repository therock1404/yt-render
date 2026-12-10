import csv
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(r"C:\Users\PC\Desktop\Youtube")
REGISTRY = ROOT / "List_channel" / "channel-registry.json"
YTDLP = ROOT / "tools" / "yt-dlp-meta-venv" / "Scripts" / "yt-dlp.exe"
LIMITS = {1: 12, 2: 12, 3: 15, 4: 12, 5: 30, 6: 30, 7: 30, 8: 12, 9: 12, 10: 12}

channels = json.loads(REGISTRY.read_text(encoding="utf-8"))["channels"]


def fetch(channel):
    slot = channel["slot"]
    command = [
        str(YTDLP), "--skip-download", "--no-warnings", "--ignore-errors",
        "--playlist-end", str(LIMITS[slot]), "--dump-single-json", channel["url"] + "/videos",
    ]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    if result.returncode not in (0, 1):
        return slot, channel, [], result.stderr[-1000:]
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        return slot, channel, [], (result.stderr or result.stdout)[-1000:]
    entries = payload.get("entries") or []
    rows = []
    for item in entries:
        duration = item.get("duration")
        if not duration or duration <= 3600:
            continue
        video_id = item.get("id", "")
        url = item.get("webpage_url") or (f"https://www.youtube.com/watch?v={video_id}" if video_id else "")
        rows.append({
            "channel_slot": f"kênh {slot}",
            "channel_key": channel["key"],
            "channel_name": channel["name"],
            "source_channel": channel["source"],
            "source_handle": channel["handle"],
            "source_playlist_index": item.get("playlist_index", ""),
            "video_title": item.get("title", ""),
            "video_id": video_id,
            "video_url": url,
            "upload_date": item.get("upload_date", ""),
            "duration_seconds": int(duration),
            "duration_hms": f"{int(duration)//3600}:{(int(duration)%3600)//60:02}:{int(duration)%60:02}",
            "rights_status": "not granted",
            "download_status": "HOLD — metadata only; do not download/reuse",
        })
    return slot, channel, rows, result.stderr[-1000:] if result.stderr else ""


results = {}
with ThreadPoolExecutor(max_workers=3) as pool:
    futures = [pool.submit(fetch, channel) for channel in channels]
    for future in as_completed(futures):
        slot, channel, rows, error = future.result()
        results[slot] = (channel, rows, error)
        print(f"kênh {slot}: {len(rows)} video >60 phút" + (f"; note: {error[:180]}" if error else ""), flush=True)

candidate_path = ROOT / "List_channel" / "source-video-candidates.csv"
fields = ["channel_slot", "channel_key", "channel_name", "source_channel", "source_handle", "source_playlist_index", "video_title", "video_id", "video_url", "upload_date", "duration_seconds", "duration_hms", "rights_status", "download_status"]
with candidate_path.open("w", newline="", encoding="utf-8-sig") as handle:
    writer = csv.DictWriter(handle, fieldnames=fields)
    writer.writeheader()
    for slot in sorted(results):
        _, rows, _ = results[slot]
        writer.writerows(rows)

summary_path = ROOT / "List_channel" / "source-duration-check.csv"
with summary_path.open("w", newline="", encoding="utf-8-sig") as handle:
    fields = ["channel_slot", "channel_key", "channel_name", "source_channel", "source_handle", "sample_size", "videos_over_60m", "gate_10_video", "checked_at", "rights_status", "download_status"]
    writer = csv.DictWriter(handle, fieldnames=fields)
    writer.writeheader()
    for slot in sorted(results):
        channel, rows, error = results[slot]
        sample = LIMITS[slot]
        gate = "PASS" if len(rows) >= 10 else "FAIL — investigate/change source"
        writer.writerow({
            "channel_slot": f"kênh {slot}", "channel_key": channel["key"], "channel_name": channel["name"],
            "source_channel": channel["source"], "source_handle": channel["handle"], "sample_size": sample,
            "videos_over_60m": len(rows), "gate_10_video": gate, "checked_at": "2026-12-02",
            "rights_status": "not granted", "download_status": "HOLD — metadata only; do not download/reuse",
        })

print(f"Saved {candidate_path}")
print(f"Saved {summary_path}")
