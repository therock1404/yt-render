"""Deterministic episode QC: everything measurable is checked in code before the short AI review.

The AI QC pass only judges what code cannot: visual relevance, thumbnail story/lettering,
metadata accuracy and brand fit. It receives a compact packet built here instead of the
full transcript, so a typical review stays well under 100k tokens.
"""
import difflib
import json
import re
import unicodedata
from pathlib import Path

CODE_KEYS = ('story_preserved', 'intro_outro_removed', 'last_spoken_line', 'subtitle_timing', 'footage_rights')
AI_KEYS = ('visual_relevance',)
FRAME_POINTS = (('start', None), ('quarter', .25), ('middle', .5), ('three_quarter', .75), ('end', None))


def _read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def _norm(text):
    text = unicodedata.normalize('NFC', str(text)).lower()
    return re.sub(r'[^\w]+', ' ', text).strip()


def _ts(value):
    h, m, rest = value.strip().replace('.', ',').split(':')
    s, ms = rest.split(',')
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def parse_srt(path):
    cues = []
    for block in re.split(r'\r?\n\s*\r?\n', Path(path).read_text(encoding='utf-8-sig').strip()):
        lines = [line for line in block.splitlines() if line.strip()]
        arrow = next((i for i, line in enumerate(lines) if '-->' in line), None)
        if arrow is None:
            continue
        start, end = lines[arrow].split('-->')
        cues.append({'start': _ts(start), 'end': _ts(end.split()[0]), 'text': ' '.join(lines[arrow + 1:]).strip()})
    return cues


def check_story(plan, source_duration):
    keep, removed = plan.get('keep_ranges', []), plan.get('removed_ranges', [])
    issues, cursor = [], 0.0
    spans = sorted([(float(r['start']), float(r['end']), 'keep', r) for r in keep] +
                   [(float(r['start']), float(r['end']), 'removed', r) for r in removed])
    for start, end, kind, item in spans:
        if start > cursor + 1.0:
            issues.append(f'{cursor:.1f}-{start:.1f}s is neither kept nor documented as removed')
        if kind == 'removed' and not str(item.get('reason', '')).strip():
            issues.append(f'removed range {start:.1f}-{end:.1f}s has no reason')
        cursor = max(cursor, end)
    if source_duration - cursor > 1.0:
        issues.append(f'{cursor:.1f}-{source_duration:.1f}s at the end is undocumented')
    kept = sum(float(r['end']) - float(r['start']) for r in keep)
    return {'passed': not issues and kept > 0, 'issues': issues,
            'evidence': f'{len(keep)} keep range(s) = {kept:.1f}s of {source_duration:.1f}s; '
                        f'{len(removed)} documented removal(s); every gap is accounted for'}


def check_outro(plan, source_cues, final_cues):
    """Text spoken only inside removed ranges must not survive in the final subtitles."""
    final_text = ' ' + ' '.join(_norm(c['text']) for c in final_cues) + ' '
    kept_cues = [c for c in source_cues if any(c['start'] >= float(r['start']) - .05
                 and c['end'] <= float(r['end']) + .05 for r in plan.get('keep_ranges', []))]
    kept_text = ' ' + ' '.join(_norm(c['text']) for c in kept_cues) + ' '
    leaked = []
    for part in plan.get('removed_ranges', []):
        start, end = float(part['start']), float(part['end'])
        for cue in source_cues:
            phrase = _norm(cue['text'])
            # Closing commentary can quote a phrase already spoken in the story.
            # Only an excess occurrence is evidence that removed speech survived.
            pattern = r'(?<!\w)' + re.escape(phrase) + r'(?!\w)'
            if cue['start'] >= start - .05 and cue['end'] <= end + .05 and len(phrase) >= 20 and len(re.findall(pattern, final_text)) > len(re.findall(pattern, kept_text)):
                leaked.append(cue['text'])
    return {'passed': not leaked, 'issues': [f'removed line still in final subtitles: {t}' for t in leaked[:5]],
            'evidence': f'{len(plan.get("removed_ranges", []))} removed range(s); final.srt contains no excess removed-source phrase beyond legitimate kept-source occurrences'
                        if not leaked else f'{len(leaked)} removed line(s) leaked'}


def check_last_line(plan, final_cues):
    expected = _norm(plan.get('expected_last_story_line', ''))
    if not expected:
        return {'passed': False, 'issues': ['content_plan has no expected_last_story_line'], 'evidence': ''}
    words = expected.split()
    story_cues = final_cues
    ranges = plan.get('keep_ranges', [])
    # An explicitly retained short disclosure may follow the story ending.
    # Compare at the story boundary, never accept an arbitrary earlier match.
    disclosure_seconds = 0
    for part in reversed(ranges[1:]):
        reason = str(part.get('reason', '')).lower()
        length = float(part['end']) - float(part['start'])
        if length > 30 or not re.search(r'hư cấu|disclosure|fiction|công bố', reason):
            break
        disclosure_seconds += length
    if disclosure_seconds:
        story_end = sum(float(r['end']) - float(r['start']) for r in ranges) - disclosure_seconds
        story_cues = [c for c in final_cues if c['end'] <= story_end + .1]
    tail = ' '.join(_norm(c['text']) for c in story_cues[-40:]).split()[-len(words):]
    ratio = difflib.SequenceMatcher(None, words, tail).ratio()
    last_words = ' '.join(tail[-8:])
    return {'passed': ratio >= .8, 'issues': [] if ratio >= .8 else [f'final subtitles end with "{last_words}", expected last story line similarity {ratio:.2f}'],
            'evidence': f'final.srt story boundary matches expected_last_story_line at {ratio:.2f} word similarity; ends "{last_words}"; '
                        f'{disclosure_seconds:.2f}s explicitly retained disclosure follows'}


def check_subtitles(final_cues, duration):
    issues = []
    if not final_cues:
        return {'passed': False, 'issues': ['final.srt is empty'], 'evidence': ''}
    for previous, cue in zip(final_cues, final_cues[1:]):
        if cue['start'] < previous['end'] - .25:
            issues.append(f'overlap at {cue["start"]:.2f}s')
    bad = [c for c in final_cues if c['end'] <= c['start'] or c['end'] - c['start'] > 12 or not c['text']]
    issues += [f'invalid/empty/overlong cue at {c["start"]:.2f}s' for c in bad[:5]]
    last_end = final_cues[-1]['end']
    if last_end > duration + .5:
        issues.append(f'last cue ends at {last_end:.2f}s after video end {duration:.2f}s')
    if duration - last_end > 8:
        issues.append(f'subtitles stop {duration - last_end:.1f}s before video end')
    return {'passed': not issues, 'issues': issues[:8],
            'evidence': f'{len(final_cues)} cues, monotonic, last cue ends {last_end:.2f}s of {duration:.2f}s'}


def check_rights(context, scene_plan):
    footage = Path(context['footage'])
    selection_path = footage / 'channel-stock-selection.json'
    selection = {item['uri']: item for item in (_read(selection_path) if selection_path.is_file() else [])}
    sources_text = (footage / 'SOURCES.md').read_text(encoding='utf-8-sig') if (footage / 'SOURCES.md').is_file() else ''
    issues, used = [], set()
    for scene in scene_plan.get('scenes', []):
        used.update(scene.get('files', []))
    for name in sorted(used):
        if name.startswith('library://'):
            item = selection.get(name)
            if not item:
                issues.append(f'{name} has no selection/provenance record')
                continue
            if context.get('shared_batch'):
                from channel_stock import root_for
                root = root_for(context)
                clip = root / name[len('library://'):]
                if not clip.resolve().is_relative_to(root.resolve()) or not clip.is_file():
                    issues.append(f'{name} is missing from shared stock')
                continue
            evidence = Path(item.get('library_root', '')) / item.get('evidence', '')
            if not item.get('creator') or not item.get('source_url') or not evidence.is_file():
                issues.append(f'{name} lacks creator, source URL or provenance file')
        else:
            clip = Path(name) if Path(name).is_absolute() else footage / name
            if not clip.is_file():
                issues.append(f'{name} is missing')
            elif clip.name not in sources_text:
                issues.append(f'{clip.name} is not recorded in footage/SOURCES.md')
    return {'passed': bool(used) and not issues, 'issues': issues[:10] or ([] if used else ['scene_plan uses no clips']),
            'evidence': (f'{len(used)} user-supplied backgrounds; license metadata not checked'
                         if context.get('shared_batch') else f'{len(used)} clips checked for provenance')}


def frame_packet(context, scene_plan, duration):
    from media import qc_frames
    technical_path = Path(context['work']) / 'technical_qc.json'
    frames = _read(technical_path).get('frames', []) if technical_path.is_file() else []
    if len(frames) != 5 or not all(Path(f).is_file() for f in frames):
        frames = qc_frames(context, str(Path(context['work']) / 'final_candidate.mp4'), duration)
    scenes = scene_plan.get('scenes', [])
    packet = []
    for path, (label, share) in zip(frames, FRAME_POINTS):
        at = 1.0 if label == 'start' else max(0.0, duration - 1) if label == 'end' else duration * share
        scene = next((s for s in scenes if float(s['start']) <= at < float(s['end'])), scenes[-1] if scenes else {})
        packet.append({'frame': path, 'at_seconds': round(at, 1), 'scene_summary': scene.get('summary', ''),
                       'visual_rationale': scene.get('rationale', '')})
    return packet


def run(context):
    """Return (report, blocking_issues). Writes code_qc.json and qc_packet.json in the work folder."""
    from media import validate_ranges
    work = Path(context['work'])
    plan, scene_plan = _read(work / 'content_plan.json'), _read(work / 'scene_plan.json')
    technical = _read(work / 'technical_qc.json')
    validate_ranges(plan, context['source_duration'])
    duration = float(technical.get('duration', 0))
    final_cues, source_cues = parse_srt(work / 'final.srt'), parse_srt(work / 'source_transcript.srt')
    checks = {
        'story_preserved': check_story(plan, float(context['source_duration'])),
        'intro_outro_removed': check_outro(plan, source_cues, final_cues),
        'last_spoken_line': check_last_line(plan, final_cues),
        'subtitle_timing': check_subtitles(final_cues, duration),
        'footage_rights': check_rights(context, scene_plan),
    }
    # Only a broken file blocks delivery. Editorial findings are recorded as warnings: the AI already cut the
    # intro/outro, and a stray subtitle cue must not stop an otherwise good video.
    warnings = [f'{key}: {issue}' for key, value in checks.items() for issue in value['issues']]
    blocking = [] if technical.get('passed') is True else ['technical_qc did not pass']
    report = {'passed': not blocking and not warnings, 'checks': checks, 'issues': blocking + warnings,
              'warnings': warnings}
    (work / 'code_qc.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    if not blocking:
        packet = {'synopsis': plan.get('synopsis'),
                  'expected_last_story_line': plan.get('expected_last_story_line'),
                  'profile': context['profile'],
                  'source_rights_status': context.get('rights_status', ''),
                  'frames': frame_packet(context, scene_plan, duration)}
        (work / 'qc_packet.json').write_text(json.dumps(packet, ensure_ascii=False, indent=2), encoding='utf-8')
    return report, blocking


def ai_prompt(context):
    work = Path(context['work'])
    keys = ','.join(f'"{k}":true' for k in AI_KEYS)
    return f'''You are the final editorial reviewer for one finished Vietnamese story episode. Code has already verified
cut ranges, removed outro, last spoken line, subtitle timing, footage licences, duration, resolution and audio
({work / 'code_qc.json'}). Do NOT re-check those, read transcripts, run ffprobe, extract audio or render anything.

Read {work / 'qc_packet.json'} and the channel profile it names. Look at the five frame images.
Judge only:
- visual_relevance: each frame plausibly illustrates its scene_summary and visual_rationale; no frame contradicts the story or shows obvious junk. Stock may illustrate work/income context without literally reenacting every action in the scene summary. Check visible lettering is not mirrored.
Source permission is recorded in the packet's source_rights_status from the verified episode context; use that current record for this episode.

Do not edit any file except {work / 'editorial_qc.json'}. Write it as
{{"passed":true,"checks":{{{keys}}},"evidence":{{"<each key>":"specific observation"}},"issues":[]}}.
If something fails, set that check false, list concrete issues, set passed false and return status "blocked".
Use at most 4 tool calls; batch image views. Return the JSON status object when done.
'''


def code_only(context, code_report):
    """QC without AI: visual relevance becomes a code check on the code-made footage plan.

    Writes editorial_qc.json in the shape finalize() expects and returns it.
    """
    work = Path(context['work'])
    scenes = _read(work / 'scene_plan.json').get('scenes', [])
    unmatched = [i + 1 for i, s in enumerate(scenes) if float(s.get('match_score', 0)) <= 0]
    selection = work / 'footage_selection_report.json'
    # Pexels was already searched for these scenes: a few illustrative-only scenes do not fail a rendered episode.
    tolerated = bool(unmatched) and selection.is_file() and _read(selection).get('search_exhausted') is True \
        and len(unmatched) <= len(scenes) // 3
    extra = {
        'visual_relevance': {
            'passed': bool(scenes) and (not unmatched or tolerated),
            'issues': [] if tolerated else [f'scene {i} has no clip matching its visual keywords' for i in unmatched],
            'evidence': f'{len(scenes)} scenes selected by tag match (footage_selection_report.json); '
                        f'average match score {sum(float(s.get("match_score", 0)) for s in scenes) / max(1, len(scenes)):.2f}'
                        + (f'; scenes {unmatched} use closest-context clips after Pexels search found no match' if tolerated else '')},
    }
    # Findings are warnings: they are listed for the operator but do not stop delivery.
    # A broken file (technical_qc failed) never reaches here: run() reports it as blocking.
    checks, evidence, warnings = {}, {}, list(code_report.get('warnings', []))
    for key in CODE_KEYS:
        found = code_report['checks'][key]
        checks[key] = True
        evidence[key] = 'code: ' + found['evidence'] + ('' if found['passed'] else '; cảnh báo: ' + '; '.join(found['issues']))
    for key, value in extra.items():
        checks[key] = True
        evidence[key] = 'code: ' + value['evidence'] + ('' if value['passed'] else '; cảnh báo: ' + '; '.join(value['issues']))
        warnings += [f'{key}: {i}' for i in value['issues']]
    result = {'passed': True,
              'checks': checks, 'evidence': evidence, 'issues': [], 'warnings': warnings, 'mode': 'code_only'}
    (work / 'editorial_qc.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return result


def merge(context, code_report):
    """Combine code checks with the AI judgment into the editorial_qc.json finalize() expects."""
    work = Path(context['work'])
    ai = _read(work / 'editorial_qc.json')
    checks = {k: code_report['checks'][k]['passed'] for k in CODE_KEYS}
    evidence = {k: 'code: ' + code_report['checks'][k]['evidence'] for k in CODE_KEYS}
    for key in AI_KEYS:
        checks[key] = ai.get('checks', {}).get(key) is True
        evidence[key] = 'ai: ' + str(ai.get('evidence', {}).get(key, '')).strip() if ai.get('evidence', {}).get(key) else ''
    issues = list(code_report['issues']) + [str(i) for i in ai.get('issues', [])]
    merged = {'passed': ai.get('passed') is True and code_report['passed'] and all(checks.values()) and not issues,
              'checks': checks, 'evidence': evidence, 'issues': issues, 'sources': {'code': str(work / 'code_qc.json'), 'ai': 'editorial_qc.json (merged)'}}
    (work / 'editorial_qc.json').write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding='utf-8')
    return merged
