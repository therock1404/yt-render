"""Deterministic media operations used by the video-story-producer workflow."""
import argparse
import hashlib
import json
import os
import random
import subprocess
import sys
import time
import tempfile
import uuid
from pathlib import Path

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

BASE = Path(__file__).resolve().parents[2]
TOOL = (BASE / 'tools' / 'VideoRemakerStudio').resolve()
sys.path.insert(0, str(TOOL))
os.environ['PATH'] = str(TOOL) + os.pathsep + os.environ.get('PATH', '')
HIDDEN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def resolve_stock(context, name):
    if name.startswith('library://'):
        from channel_stock import root_for, load
        root = root_for(context).resolve()
        relative = name[len('library://'):]
        path = (root / relative).resolve()
        if not path.is_relative_to(root) or relative not in {item['file'] for item in load(root)['clips']}:
            raise ValueError('Unregistered shared-stock reference')
    else:
        root = Path(context['footage']).resolve()
        path = (root / name).resolve()
        if not path.is_relative_to(root):
            raise ValueError('Episode footage reference escapes its directory')
    if not path.is_file():
        raise ValueError('Footage file missing: ' + name)
    return path


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(value, ensure_ascii=False, indent=2)
    try:
        if path.read_text(encoding='utf-8-sig') == serialized:
            return  # Preserve cache signatures when derived inputs are unchanged.
    except (OSError, UnicodeError):
        pass
    temp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    temp.write_text(serialized, encoding='utf-8')
    for attempt in range(12):
        try:
            os.replace(temp, path)
            return
        except PermissionError:
            if attempt == 11:
                raise
            time.sleep(min(.05 * (attempt + 1), .25))


def render_progress(work, percent, message):
    try:
        write(Path(work) / 'render_progress.json', {'percent': percent, 'message': message})
    except OSError as exc:
        # Progress is advisory. A reader lock must not interrupt FFmpeg or lose
        # completed video chunks; technical/output validation remains mandatory.
        print('Progress update skipped after retries: ' + str(exc), flush=True)


def call(args, timeout=7200):
    subprocess.run([str(x) for x in args], check=True, timeout=timeout, creationflags=HIDDEN)


def probe(path):
    r = subprocess.run([str(TOOL / 'ffprobe.exe'), '-v', 'error', '-show_streams', '-show_format',
                        '-of', 'json', str(path)], check=True, capture_output=True,
                       text=True, encoding='utf-8', creationflags=HIDDEN)
    return json.loads(r.stdout)


def process_alive(pid):
    if not pid:
        return False
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, int(pid))
    if not handle:
        return False
    try:
        code = wintypes.DWORD()
        return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
    finally:
        kernel.CloseHandle(handle)


def transcribe(context):
    from core.whisper_transcriber import WhisperTranscriber, write_srt
    import ctranslate2
    work = Path(context['work'])
    result = work / 'source_transcript.json'
    if all((work / n).is_file() for n in ('source_transcript.json', 'source_transcript.srt', 'source_transcript.txt')):
        return
    try:
        from source_captions import verified_transcript
        if verified_transcript(context):
            return
    except Exception as exc:
        print('Source captions unavailable/unverified; using full Whisper: ' + str(exc), flush=True)
    audio = work / 'source_audio.wav'
    if not audio.is_file():
        call([TOOL / 'ffmpeg.exe', '-nostdin', '-v', 'error', '-i', context['source'],
              '-vn', '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le', '-y', audio])
    supported = ctranslate2.get_supported_compute_types('cuda') if ctranslate2.get_cuda_device_count() else set()
    compute = next((t for t in ('float16', 'int8_float32', 'float32') if t in supported), None)
    gpu = compute is not None
    model = 'large-v3-turbo'
    if not gpu:
        roots = [Path.home() / '.cache' / 'huggingface' / 'hub', TOOL / 'models']
        cached = [p for root in roots for p in root.glob('models--Systran--faster-whisper-small/snapshots/*')
                  if (p / 'model.bin').is_file()]
        if not cached:
            raise RuntimeError('CPU small Whisper model is missing; install the model before production')
        model = str(cached[0])
    os.environ['HF_HUB_CACHE'] = str(TOOL / 'models') if gpu else str(Path.home() / '.cache/huggingface/hub')
    os.environ['HF_HUB_OFFLINE'] = '1'
    engine = WhisperTranscriber(model_size=model, device='cuda' if gpu else 'cpu',
                                compute_type=compute or 'int8', batch_size=16 if compute == 'float16' else 4,
                                logger=lambda x: print(x, flush=True))
    if not engine.transcribe(str(audio), str(result), include_words=True,
                             progress_path=str(work / 'transcription_progress.json'),
                             resume_key=context['source_sha256']):
        raise RuntimeError('Full source transcription failed')
    timings = read(result)
    write_srt(timings, work / 'source_transcript.srt')
    (work / 'source_transcript.txt').write_text('\n'.join(t['text'] for t in timings), encoding='utf-8')


def validate_ranges(plan, source_duration):
    ranges = plan['keep_ranges']
    previous = 0.0
    for part in ranges:
        start, end = float(part['start']), float(part['end'])
        if start < previous or start < 0 or end <= start or end > source_duration + .1:
            raise ValueError('Invalid, overlapping or unsorted keep_ranges')
        previous = end
    if not ranges:
        raise ValueError('No story ranges retained')
    return ranges


def qc_frames(context, output, duration):
    frame_dir = Path(tempfile.gettempdir()) / 'youtube-production-qc' / context['run_id']
    frame_dir.mkdir(parents=True, exist_ok=True)
    frames = []
    for index, at in enumerate([1, duration * .25, duration * .5, duration * .75, max(0, duration - 1)]):
        frame = frame_dir / f'qc_frame_{index + 1}.jpg'
        call([TOOL / 'ffmpeg.exe', '-nostdin', '-v', 'error', '-ss', str(at), '-i', output,
              '-frames:v', '1', '-y', frame], timeout=90)
        frames.append(str(frame))
    return frames


def cleanup_qc_frames(context):
    """Remove only the five disposable images this run's helper generates."""
    from footage_coverage import linked
    root = Path(tempfile.gettempdir()) / 'youtube-production-qc'
    folder = root / context['run_id']
    if not folder.exists():
        return 'already_removed'
    if linked(root) or linked(folder) or not folder.resolve().is_relative_to(root.resolve()):
        return 'retained: unexpected linked preview directory'
    try:
        for index in range(1, 6):
            frame = folder / f'qc_frame_{index}.jpg'
            if frame.is_file() and not linked(frame):
                frame.unlink()
        if not any(folder.iterdir()):
            folder.rmdir()
        return 'removed_generated_frames'
    except OSError as exc:
        return 'retained: ' + str(exc)


RENDER_OPTIONS = Path(__file__).resolve().parent / 'render_options.json'


def render_options():
    """Optional speed switches, all off unless render_options.json turns them on."""
    try:
        value = read(RENDER_OPTIONS)
        return {'quick_sync': value.get('quick_sync') is True,
                'background_parallel': max(1, min(4, int(value.get('background_parallel', 1)))),
                'prepared_clips': value.get('prepared_clips') is True}
    except (OSError, ValueError, TypeError, AttributeError):
        return {'quick_sync': False, 'background_parallel': 1, 'prepared_clips': False}


def quick_sync_args(final=False, use_gpu=None, uhd=False, quality=None):
    # The final pass retimes frames with setpts, which drops the frame rate Quick Sync insists on.
    rate = ['-r', '30'] if final else []
    return ['-c:v', 'h264_qsv', '-preset', 'faster', '-global_quality', '23' if final else '20', '-pix_fmt', 'nv12', *rate]


def quick_sync_available():
    result = subprocess.run([str(TOOL / 'ffmpeg.exe'), '-nostdin', '-v', 'error', '-f', 'lavfi', '-i',
                             'color=black:s=1920x1080:d=0.2', *quick_sync_args(), '-f', 'null', '-'],
                            capture_output=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    return result.returncode == 0


def use_prepared_clips(mixer, folder):
    """Join the background from prepared clips; any failure builds it segment by segment as before."""
    import prepared_background
    segmented = mixer.VideoMixer._build_random_background

    def build(engine, *args):
        try:
            return prepared_background.build(mixer, engine, folder, *args)
        except Exception as exc:
            print(f'Prepared background failed, building segment by segment: {exc}', flush=True)
            return segmented(engine, *args)

    mixer.VideoMixer._build_random_background = build


def mix_with_options(mixer, mix, prepared_folder=None):
    """Run mix() with the chosen encoder; a failed Quick Sync render is redone on the CPU encoder."""
    options = render_options()
    mixer.BG_PARALLEL = options['background_parallel']
    if options['prepared_clips'] and prepared_folder:
        use_prepared_clips(mixer, prepared_folder)
    cpu_args = mixer.video_encode_args
    if options['quick_sync'] and not mixer.nvenc_available() and quick_sync_available():  # an NVIDIA card keeps NVENC
        mixer.video_encode_args = quick_sync_args
        print('Encoder: Intel Quick Sync', flush=True)
        try:
            if mix():
                return True
        finally:
            mixer.video_encode_args = cpu_args
        print('Quick Sync render failed; rendering again with the CPU encoder', flush=True)
    return mix()


def prepare_narration(context):
    """Derive the MP3 and subtitle timebase from the same cut WAV used by the mixer."""
    from core.whisper_transcriber import write_srt
    work = Path(context['work'])
    plan = read(work / 'content_plan.json')
    ranges = validate_ranges(plan, context['source_duration'])
    render_dir = work / 'render'
    render_dir.mkdir(exist_ok=True)
    signature = hashlib.sha256(json.dumps(ranges, sort_keys=True).encode()).hexdigest()
    clean_audio = render_dir / ('story_' + signature[:12] + '.wav')
    if not clean_audio.is_file():
        parts = []
        for index, part in enumerate(ranges):
            audio = render_dir / f'audio_{signature[:8]}_{index}.wav'
            if not audio.exists():
                call([TOOL / 'ffmpeg.exe', '-nostdin', '-v', 'error', '-ss', str(part['start']),
                      '-i', context['source'], '-t', str(part['end'] - part['start']),
                      '-vn', '-ac', '1', '-ar', '48000', '-c:a', 'pcm_s16le', '-y', audio])
            parts.append(audio)
        listing = render_dir / 'audio_concat.txt'
        listing.write_text(''.join("file '" + str(p).replace('\\', '/').replace("'", "'\\''") + "'\n" for p in parts), encoding='utf-8')
        call([TOOL / 'ffmpeg.exe', '-nostdin', '-v', 'error', '-f', 'concat', '-safe', '0',
              '-i', listing, '-c', 'copy', '-y', clean_audio])
    duration = sum(part['end'] - part['start'] for part in ranges)
    if context.get('shared_batch'):
        mp3 = work / 'audio.mp3'
        marker = work / 'narration.json'
        if (marker.is_file() and read(marker).get('signature') == signature
                and all((work / name).is_file() and (work / name).stat().st_size
                        for name in ('audio.mp3', 'final.srt', 'final_timings.json'))):
            return clean_audio, signature, duration
        temp = render_dir / 'audio.partial.mp3'
        call([TOOL / 'ffmpeg.exe', '-nostdin', '-v', 'error', '-i', clean_audio,
              '-vn', '-c:a', 'libmp3lame', '-b:a', '192k', '-y', temp])
        if abs(float(probe(temp)['format']['duration']) - duration) > 0.5:
            raise ValueError('Thời lượng MP3 không khớp bản cắt')
        temp.replace(mp3)
    source_timings = read(work / 'source_transcript.json')
    adjusted, offset = [], 0.0
    for part in ranges:
        left, right = part['start'] * 1000, part['end'] * 1000
        for line in source_timings:
            if line['end_ms'] <= left or line['start_ms'] >= right:
                continue
            item = {**line, 'start_ms': round(max(line['start_ms'], left) - left + offset),
                    'end_ms': round(min(line['end_ms'], right) - left + offset)}
            if item['end_ms'] - item['start_ms'] < 100:
                continue  # a cue that only touches the cut edge would be an invisible zero-length subtitle
            if item.get('words'):
                item['words'] = [{**w, 'start_ms': round(max(w['start_ms'], left) - left + offset),
                                 'end_ms': round(min(w['end_ms'], right) - left + offset)}
                                for w in item['words'] if w['end_ms'] > left and w['start_ms'] < right]
            adjusted.append(item)
        offset += right - left
    write(work / 'final_timings.json', adjusted)
    subtitles = []
    for cue in adjusted:
        text = ' '.join(cue['text'].split())
        if not text:
            continue
        if len(text) > 42 and ' ' in text:
            split = min((i for i, char in enumerate(text) if char == ' '), key=lambda i: abs(2*i - len(text)))
            text = text[:split] + '\n' + text[split+1:]
        if subtitles:
            subtitles[-1]['end_ms'] = min(subtitles[-1]['end_ms'], cue['start_ms'])
            if subtitles[-1]['end_ms'] <= subtitles[-1]['start_ms']:
                raise ValueError('Mốc thời gian phụ đề không tăng')
        subtitles.append({**cue, 'text': text})
    if not write_srt(subtitles, work / 'new.srt'):
        raise ValueError('Không có phụ đề sau khi cắt')
    (work / 'new.srt').replace(work / 'final.srt')
    if context.get('shared_batch'):
        write(marker, {'signature': signature, 'wav': clean_audio.name})
    return clean_audio, signature, duration


def render(context):
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    import core.video_mixer as mixer
    mixer.BG_FLIP_CHANCE = 0.0
    work = Path(context['work'])
    scenes = read(work / 'scene_plan.json')['scenes']
    clean_audio, signature, total = prepare_narration(context)
    render_dir = work / 'render'
    os.chdir(render_dir)
    template_path = work / 'template.json'
    if not template_path.is_file():
        raise ValueError('AI must prepare an episode-local template.json before render')
    template = read(template_path)
    template['resolution'] = [1920, 1080]
    template['bgm_path'] = ''
    template['bgm_volume'] = 0
    write(template_path, template)
    fingerprint = hashlib.sha256((context['source_sha256'] + signature +
                  (work / 'scene_plan.json').read_text(encoding='utf-8-sig') +
                  template_path.read_text(encoding='utf-8-sig')).encode()).hexdigest()
    output = work / 'final_candidate.mp4'
    report_path = work / 'technical_qc.json'
    if output.is_file() and report_path.is_file() and read(report_path).get('render_fingerprint') == fingerprint:
        cached = read(report_path)
        if not context.get('shared_batch') and (not cached.get('frames') or not all(Path(p).is_file() for p in cached['frames'])):
            cached['frames'] = qc_frames(context, output, float(cached['duration']))
            write(report_path, cached)
        print('Reusing the completed full render for thumbnail/metadata or QC retry', flush=True)
        return
    if output.is_file():
        output.replace(render_dir / f'previous_candidate_{time.time_ns()}.mp4')
    previous = 0.0
    for scene in scenes:
        if abs(float(scene['start']) - previous) > .5 or float(scene['end']) <= float(scene['start']):
            raise ValueError('Scene plan has a gap or overlapping interval')
        if not scene['files']:
            raise ValueError('Scene has no licensed footage')
        for name in scene['files']:
            clip = resolve_stock(context, name)
        previous = float(scene['end'])
    if abs(previous - total) > 1:
        raise ValueError('Scene plan does not cover the retained narration duration')

    def planned_segments(clips, durations, total_sec, rng):
        from footage_coverage import make_segments
        pools = [{**s, 'files': [str(resolve_stock(context, n)) for n in s['files']]} for s in scenes]
        actual_durations = dict(durations)
        for name in {name for scene in pools for name in scene['files']}:
            if name not in actual_durations:
                actual_durations[name] = float(probe(Path(name))['format']['duration'])
        # VRS requests two seconds of background padding, then trims to audio.
        # Also accept WAV sample rounding; never extend the narration itself.
        if abs(float(pools[-1]['end']) - total_sec) <= 2.01:
            pools[-1]['end'] = total_sec
        return make_segments(pools, actual_durations, total_sec, random.Random(13))

    mixer.plan_background_segments = planned_segments
    mixer.CACHE_VERSION = int(hashlib.sha256((work / 'scene_plan.json').read_bytes()).hexdigest()[:7], 16)
    mixer.BG_HISTORY_FILE = render_dir / 'background-history.json'
    from channel_stock import root_for
    from footage_coverage import linked
    # Outside the stock folder, which the mixer and the catalog scan for masters.
    prepared = root_for(context).parent / 'stock_1080p'
    if prepared.exists() and linked(prepared):
        raise ValueError('Prepared stock cannot be a link or junction')
    background_root = root_for(context) if any(name.startswith('library://') for scene in scenes for name in scene['files']) else Path(context['footage'])
    engine = mixer.VideoMixer(str(background_root), str(render_dir / 'temp'),
        logger=lambda line: print(line, flush=True),
        progress_cb=lambda pct, message: render_progress(work, pct, message),
        bg_random_segments=True, output_4k=False, export_quality='standard')
    style = scenes[0].get('background_style')
    if style:
        from background_style import variation
        engine.background_seed = style['seed'] + ':effects'
        engine.background_variation = lambda rng: variation(style, rng)
        engine.bg_speed_range = tuple(style['speed'])
        # Pre-transcoded concatenation skips the per-cut FFmpeg filters.
        prepared = None
    if not mix_with_options(mixer, lambda: engine.mix_video(
            str(clean_audio), str(output), str(work / 'final_timings.json'),
            str(template_path), cache_dir=str(render_dir / 'cache')), prepared):
        raise RuntimeError('VRS render failed; inspect render log and job-local cache')
    actual = Path(engine.last_output_path or output)
    if actual != output:
        raise RuntimeError('Final candidate path is occupied; do not overwrite existing output silently')
    if context.get('shared_batch'):
        if not output.is_file() or not output.stat().st_size:
            raise RuntimeError('Render did not produce an MP4')
        write(report_path, {'skipped': True, 'render_fingerprint': fingerprint})
        return
    report = probe(output)
    duration = float(report['format']['duration'])
    video = next(s for s in report['streams'] if s['codec_type'] == 'video')
    audio = next(s for s in report['streams'] if s['codec_type'] == 'audio')
    if (video['width'], video['height']) != (1920, 1080) or abs(duration - total) > 1:
        raise RuntimeError('Rendered dimensions or duration failed technical QC')
    frames = qc_frames(context, output, duration)
    write(work / 'technical_qc.json', {'passed': True, 'duration': duration,
          'expected_duration': total, 'width': 1920, 'height': 1080,
          'audio_codec': audio['codec_name'], 'frames': frames, 'render_fingerprint': fingerprint})


def limit_cpu():
    """Hard CPU cap for this stage and its ffmpeg children, as the desktop tool does (long full load
    has shut this PC down). The percentage is config.json cpu_limit_percent of the studio, default 40."""
    from core.cpu_limit import apply_cpu_limit, DEFAULT_CPU_LIMIT_PERCENT
    try:
        percent = int(read(TOOL / 'config.json').get('cpu_limit_percent', DEFAULT_CPU_LIMIT_PERCENT))
    except Exception:
        percent = DEFAULT_CPU_LIMIT_PERCENT
    return apply_cpu_limit(percent)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('operation', choices=['transcribe', 'prepare', 'render'])
    parser.add_argument('context', type=Path)
    args = parser.parse_args()
    context = read(args.context)
    # Batch children inherit the worker's aggregate 80% Windows job limit.
    if not context.get('shared_batch'):
        print(limit_cpu()[1], flush=True)
    {'transcribe': transcribe, 'prepare': prepare_narration, 'render': render}[args.operation](context)
