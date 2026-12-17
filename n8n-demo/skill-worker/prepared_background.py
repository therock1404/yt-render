"""Background from prepared clips: each stock clip is converted once to the output format and kept in the
channel; the episode background is then joined from those copies without encoding it again."""
import hashlib
import json
import os
import time
from pathlib import Path

VERSION = 1


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _convert(mixer, engine, clip, folder, log_path):
    """Return the prepared copy of clip, converting it on first use."""
    filters = engine.background_filter(clip)[0] + f',fps={engine.target_fps},format=yuv420p,{mixer.BT709_TAGS}'
    # One keyframe per second and no B-frames let the join cut cleanly on whole seconds.
    encoding = [*mixer.video_encode_args(final=False), '-g', str(engine.target_fps), '-bf', '0']
    source = clip.stat()
    key = _hash([VERSION, str(clip), source.st_size, source.st_mtime_ns, filters, encoding])
    target = folder / f'{clip.stem[:60]}-{key[:12]}.mp4'
    if target.is_file():
        return target, False
    partial = folder / f'{target.stem}.{os.getpid()}.part.mp4'
    command = ['ffmpeg', '-y', '-loglevel', 'warning', *mixer.cpu_limit_args(), '-threads', str(mixer.FFMPEG_CPU_THREADS),
               '-an', '-i', str(clip), '-vf', filters, *encoding, '-an', str(partial)]
    with open(log_path, 'w', encoding='utf-8') as log:
        code = engine._run_stoppable(command, log)
    if code != 0 or engine._get_media_duration(partial) < 1:
        partial.unlink(missing_ok=True)
        raise RuntimeError(f'Cannot prepare {clip.name}: ffmpeg code {code}, see {log_path}')
    try:
        os.rename(partial, target)  # Windows: another render may have published this clip first
    except FileExistsError:
        partial.unlink()
        return target, False
    return target, True


def build(mixer, engine, folder, all_videos, total_sec, base_vid_path, cache):
    """Same contract as VideoMixer._build_random_background; raises when the caller should use that instead."""
    started = time.time()
    folder.mkdir(parents=True, exist_ok=True)
    # The workflow's planner probes only the clips its scenes use.
    plan = mixer.plan_background_segments([str(v) for v in all_videos], {}, total_sec + 2, None)
    if not plan:
        raise RuntimeError('No background segment was planned')
    marker = cache / 'bg_prepared.json'
    signature = _hash([VERSION, plan, round(total_sec, 1), mixer.video_encode_args(final=False)])
    if base_vid_path.is_file() and marker.is_file() and json.loads(marker.read_text(encoding='utf-8')) == signature:
        engine._log('♻️ Dùng lại video nền đã ghép ở lần chạy trước.')
        return True
    clips = list(dict.fromkeys(clip for clip, _, _ in plan))
    ready, lengths, converted = {}, {}, 0
    for number, clip in enumerate(clips, 1):
        if engine.should_stop and engine.should_stop():
            return False
        ready[clip], new = _convert(mixer, engine, Path(clip), folder, cache / 'bg_prepare.log')
        lengths[clip] = engine._get_media_duration(ready[clip])
        if new:
            converted += 1
            engine._log(f'  -> 🎞️ Chuẩn bị clip nền {number}/{len(clips)}: {Path(clip).name}')
    lines = []
    for clip, start, length in plan:
        begin = int(max(0, min(start, lengths[clip] - length)))
        path = str(ready[clip]).replace('\\', '/').replace("'", "'\\''")
        lines += [f"file '{path}'", f'inpoint {begin}', f'outpoint {begin + length:.3f}']
    listing = cache / 'bg_concat.txt'
    listing.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    partial = base_vid_path.with_name(base_vid_path.stem + '.part.mp4')
    command = ['ffmpeg', '-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', str(listing),
               '-c', 'copy', '-an', str(partial)]
    with open(cache / 'bg_concat.log', 'w', encoding='utf-8') as log:
        code = engine._run_stoppable(command, log)
    if code != 0 or engine._get_media_duration(partial) < total_sec:
        partial.unlink(missing_ok=True)
        raise RuntimeError(f'Joined background is missing or too short, see {cache / "bg_concat.log"}')
    os.replace(partial, base_vid_path)
    marker.write_text(json.dumps(signature), encoding='utf-8')
    engine._log(f'✅ Nền ghép từ {len(plan)} đoạn / {len(clips)} clip (chuyển đổi mới {converted}) '
                f'sau {time.time() - started:.0f} giây.')
    return True
