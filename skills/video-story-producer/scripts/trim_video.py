#!/usr/bin/env python3
"""Cut an MP4 at a story boundary and optionally trim/reindex its SRT."""
from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path


TIMING = re.compile(r"^(\d{2}:\d{2}:\d{2},\d{3})\s+-->\s+(\d{2}:\d{2}:\d{2},\d{3})$")


def to_seconds(stamp: str) -> float:
    hh, mm, rest = stamp.split(":")
    ss, ms = rest.split(",")
    return int(hh) * 3600 + int(mm) * 60 + int(ss) + int(ms) / 1000


def from_seconds(value: float) -> str:
    ms = max(0, round(value * 1000))
    hh, ms = divmod(ms, 3_600_000)
    mm, ms = divmod(ms, 60_000)
    ss, ms = divmod(ms, 1000)
    return f"{hh:02}:{mm:02}:{ss:02},{ms:03}"


def trim_srt(source: Path, destination: Path, end_seconds: float) -> None:
    raw = source.read_text(encoding="utf-8-sig")
    blocks = re.split(r"\r?\n\s*\r?\n", raw.strip())
    kept: list[str] = []
    for block in blocks:
        lines = block.splitlines()
        time_index = next((i for i, line in enumerate(lines) if TIMING.match(line.strip())), None)
        if time_index is None:
            continue
        match = TIMING.match(lines[time_index].strip())
        assert match is not None
        start, end = map(to_seconds, match.groups())
        if start >= end_seconds:
            continue
        end = min(end, end_seconds)
        lines[time_index] = f"{from_seconds(start)} --> {from_seconds(end)}"
        lines[0] = str(len(kept) + 1)
        kept.append("\n".join(lines))
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text("\n\n".join(kept) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--end", required=True, type=float, help="Cut time in seconds from the start")
    parser.add_argument("--ffmpeg", default="ffmpeg", help="FFmpeg executable or full path")
    parser.add_argument("--srt", type=Path, help="Optional source SRT")
    parser.add_argument("--srt-output", type=Path, help="Trimmed SRT path; requires --srt")
    args = parser.parse_args()

    if args.end <= 0:
        parser.error("--end must be greater than zero")
    if not args.input.is_file():
        parser.error(f"Input video not found: {args.input}")
    if args.output.exists():
        parser.error(f"Output already exists; choose another path: {args.output}")
    if bool(args.srt) != bool(args.srt_output):
        parser.error("Pass both --srt and --srt-output, or neither")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        args.ffmpeg, "-hide_banner", "-nostdin", "-i", str(args.input),
        "-t", f"{args.end:.3f}", "-map", "0:v:0", "-map", "0:a:0?",
        "-c", "copy", "-movflags", "+faststart", str(args.output),
    ]
    try:
        subprocess.run(command, check=True)
        if not args.output.is_file() or args.output.stat().st_size == 0:
            raise RuntimeError("FFmpeg returned success but no output video was created")
        if args.srt:
            trim_srt(args.srt, args.srt_output, args.end)
    except Exception:
        args.output.unlink(missing_ok=True)
        raise
    print(f"Created {args.output} ({args.output.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
