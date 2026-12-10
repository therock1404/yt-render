"""Verified captions from the narration source, with independent audio anchors.

No LLM calls. A failed or unavailable caption check falls back to full Whisper.
"""
import hashlib
import json
import re
import statistics
import subprocess
from pathlib import Path


def normalized(text):
    return re.sub(r'[^\w]', '', text.casefold())


def caption_words(document, duration):
    words = []
    for event in document.get('events', []):
        base = event.get('tStartMs', 0)
        for segment in event.get('segs', []):
            text = segment.get('utf8', '')
            at = base + segment.get('tOffsetMs', 0)
            if text.strip() and 0 <= at < duration * 1000:
                # JSON3's first word in each event has no leading space. Word
                # grouping may span events, so normalize that separator here.
                words.append({'word': ' ' + text.strip(), 'start_ms': round(at)})
    words.sort(key=lambda w: w['start_ms'])
    if len(words) < 100 or words[-1]['start_ms'] < (duration - 30) * 1000:
        raise ValueError('Source captions do not cover the complete audio')
    for index, word in enumerate(words):
        end = words[index + 1]['start_ms'] if index + 1 < len(words) else round(duration * 1000)
        word['end_ms'] = max(word['start_ms'] + 1, min(end, word['start_ms'] + 1200))
    return words


def anchor_deltas(captions, recognized, at):
    source = [(normalized(w['word']), w['start_ms']) for w in captions
              if at * 1000 <= w['start_ms'] < (at + 22) * 1000 and normalized(w['word'])]
    heard = [(normalized(w.word), at * 1000 + w.start * 1000)
             for segment in recognized for w in (segment.words or []) if normalized(w.word)]
    keys = {}
    for index in range(len(source) - 4):
        keys.setdefault(tuple(w[0] for w in source[index:index + 5]), []).append(source[index][1])
    deltas = []
    for index in range(len(heard) - 4):
        key = tuple(w[0] for w in heard[index:index + 5])
        matches = [t - heard[index][1] for t in keys.get(key, []) if abs(t - heard[index][1]) < 1500]
        if matches:
            deltas.append(min(matches, key=abs))
    if len(deltas) < 3:
        raise ValueError(f'Caption/audio words not confirmed at {at:.1f}s')
    return deltas


def verified_transcript(context, logger=print):
    from media import BASE, TOOL, HIDDEN, call, write
    from core.whisper_transcriber import WhisperModel, split_into_lines, write_srt
    identifier = context.get('source_id', '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}', identifier):
        return False
    downloader = BASE / 'tools/yt-dlp-meta-venv/Scripts/yt-dlp.exe'
    if not downloader.is_file():
        return False
    work, project = Path(context['work']), Path(context['project'])
    destination = project / 'inputs' / ('source_caption_' + identifier)
    destination.parent.mkdir(parents=True, exist_ok=True)
    captions = destination.with_name(destination.name + '.vi.json3')
    if not captions.is_file():
        logger('Fetching full Vietnamese captions from the selected source', flush=True)
        subprocess.run([str(downloader), '--skip-download', '--write-auto-subs', '--sub-langs', 'vi',
                        '--sub-format', 'json3', '--no-warnings', '-o', str(destination) + '.%(ext)s',
                        'https://www.youtube.com/watch?v=' + identifier],
                       check=True, timeout=90, creationflags=HIDDEN)
    raw = captions.read_bytes()
    words = caption_words(json.loads(raw), context['source_duration'])
    roots = [Path.home() / '.cache/huggingface/hub', TOOL / 'models']
    models = [p for root in roots for p in root.glob('models--Systran--faster-whisper-small/snapshots/*')
              if (p / 'model.bin').is_file()]
    if not models:
        return False
    engine = WhisperModel(str(models[0]), device='cpu', compute_type='int8')
    checks, all_deltas = [], []
    for index, at in enumerate([10.0, context['source_duration'] * .5, max(0, context['source_duration'] - 45)]):
        sample = work / f'caption_audio_anchor_{index + 1}.wav'
        call([TOOL / 'ffmpeg.exe', '-nostdin', '-v', 'error', '-ss', str(at), '-i', context['source'],
              '-t', '22', '-vn', '-ac', '1', '-ar', '16000', '-y', sample])
        segments, _ = engine.transcribe(str(sample), language='vi', beam_size=5,
                                        word_timestamps=True, vad_filter=True)
        deltas = anchor_deltas(words, list(segments), at)
        checks.append({'at_seconds': round(at, 3), 'matching_five_word_sequences': len(deltas),
                       'median_delta_ms': round(statistics.median(deltas))})
        all_deltas.extend(deltas)
        logger('Caption/audio anchor verified: ' + json.dumps(checks[-1]), flush=True)
    shift = round(statistics.median(all_deltas))
    if abs(shift) > 1000 or any(abs(c['median_delta_ms'] - shift) > 400 for c in checks):
        raise ValueError('Caption timing has inconsistent drift across source audio')
    for word in words:
        word['start_ms'] = max(0, word['start_ms'] - shift)
        word['end_ms'] = min(round(context['source_duration'] * 1000), max(word['start_ms'] + 1, word['end_ms'] - shift))
    timings = split_into_lines(words)
    if not timings:
        raise ValueError('No verified caption cues')
    write(work / 'source_transcript.json', timings)
    write_srt(timings, work / 'source_transcript.srt')
    (work / 'source_transcript.txt').write_text('\n'.join(t['text'] for t in timings), encoding='utf-8')
    write(work / 'source_transcript_provenance.json', {
        'method': 'full_source_captions_verified_against_local_audio', 'source_id': identifier,
        'source_sha256': context['source_sha256'], 'caption_sha256': hashlib.sha256(raw).hexdigest(),
        'caption_path': str(captions), 'source_url': 'https://www.youtube.com/watch?v=' + identifier,
        'alignment_shift_ms': shift, 'audio_checks': checks, 'cue_count': len(timings),
        'word_separators_normalized': True})
    logger(f'Full source captions verified: {len(timings)} cues, shift {shift}ms', flush=True)
    return True
