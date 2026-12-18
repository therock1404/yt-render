"""Deterministic footage selection: tag matching plus the real scheduler, no AI calls.

The analyze AI gives each beat visual keywords from the channel's stock tag vocabulary. Here code
ranks the channel library by tag match and keeps adding the next-best clips to a beat until the
same greedy scheduler used by the renderer succeeds, so a plan that "fits on paper" can no longer
fail later. Only when the library truly runs out of relevant clips does it report missing themes.
"""
import json
import random
import re
from pathlib import Path

MIN_DURATION = 3
HEADROOM = 1.25
MAX_ROUNDS = 400


def _words(text):
    return set(re.findall(r'[a-z0-9]+', str(text).casefold()))


def library(context):
    from channel_stock import root_for, load
    root = root_for(context)
    clips = []
    for item in load(root)['clips']:
        if item.get('auto_select') is False:
            continue
        if not context.get('shared_batch') and (not item.get('evidence') or not item.get('tags')):
            continue
        if float(item.get('duration_seconds') or 0) < MIN_DURATION or not (root / item['file']).is_file():
            continue
        clips.append({'uri': 'library://' + item['file'], 'duration': float(item['duration_seconds']),
                      'tags': [str(t).casefold().strip() for t in item.get('tags') or []]})
    return clips


def score(clip, keywords):
    tags, total, matched = set(clip['tags']), 0.0, []
    tag_words = set().union(*(_words(t) for t in tags)) if tags else set()
    for keyword in keywords:
        key = keyword.casefold().strip()
        if key in tags:
            total += 3
            matched.append(key)
        elif _words(key) & tag_words:
            total += 1
            matched.append(key)
    return total, matched


def capacity(files, durations):
    return sum(min(40, durations[f]) for f in dict.fromkeys(files) if durations.get(f, 0) >= MIN_DURATION)


def select(context, plan=None, clips=None):
    """Write scene_plan.json and footage_selection_report.json; return the report."""
    from footage_coverage import make_segments, _make_segments_greedy
    work = Path(context['work'])
    plan = plan or json.loads((work / 'content_plan.json').read_text(encoding='utf-8-sig'))
    clips = clips if clips is not None else library(context)
    if not clips:
        # An empty library is a shortage like any other: report it so the worker downloads clips and retries.
        keywords = sorted({k for b in plan['scene_beats'] for k in b.get('stock_keywords', [])})
        report = {'rounds': 0, 'library_clips': 0, 'feasible': False, 'issue': 'empty stock library',
                  'missing_themes': keywords,
                  'scenes': [{'scene': i + 1, 'clips': 0, 'relevant': 0, 'keywords': b.get('stock_keywords', []), 'matched': []}
                             for i, b in enumerate(plan['scene_beats'])]}
        (work / 'footage_selection_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        raise ValueError('Kho stock của kênh chưa có clip nào có tag; hãy bổ sung clip và tag vào kho nền chung')
    durations = {c['uri']: c['duration'] for c in clips}
    beats = plan['scene_beats']
    episode_keywords = [k for b in beats for k in b.get('stock_keywords', [])]
    ranked, scenes = [], []
    from background_style import profile, affinity
    style = profile(context)
    if style:
        rng = random.Random(style['seed'] + ':pool')
        preferred = {c['uri'] for c in clips if affinity(context, c['uri'])}
    for beat in beats:
        keywords = beat.get('stock_keywords', []) or episode_keywords
        rows = []
        for clip in clips:
            own, matched = score(clip, keywords)
            broad, _ = score(clip, episode_keywords)
            rows.append((own, broad, clip['uri'], matched))
        if style:
            rng.shuffle(rows)
            rows.sort(key=lambda r: (r[0] <= 0, r[2] not in preferred, -r[0], -r[1]))
        else:
            rows.sort(key=lambda r: (-r[0], -r[1], r[2]))
        ranked.append(rows)
        length = float(beat['end']) - float(beat['start'])
        target = min(length, max(120, length / 3)) * HEADROOM
        files = []
        for own, broad, uri, matched in rows:
            if own <= 0 and capacity(files, durations) >= target:
                break
            files.append(uri)
            if capacity(files, durations) >= target and own > 0 and len(files) >= 3:
                break
        scenes.append({'start': float(beat['start']), 'end': float(beat['end']), 'summary': beat.get('summary', ''),
                       'keywords': beat.get('stock_keywords', []), 'files': files})
    total = float(beats[-1]['end'])
    if style:
        scenes[0]['background_style'] = style

    def attempt(schedule):
        padded = [dict(s) for s in scenes]
        padded[-1]['end'] = total + 2
        try:
            schedule(padded, durations, total + 2, random.Random(13))
        except ValueError as exc:
            return str(exc)
        return None

    # One plain pass per round: while clips can still be added, the 64 alternative schedules that
    # make_segments tries after a failure cost minutes and are not needed.
    rounds, last_error = 0, None
    while rounds < MAX_ROUNDS:
        rounds += 1
        last_error = attempt(_make_segments_greedy)
        if not last_error:
            break
        match = re.search(r'Scene (\d+)', last_error)
        index = int(match.group(1)) - 1 if match else 0
        pool = [uri for _, _, uri, _ in ranked[index] if uri not in scenes[index]['files']]
        if not pool:
            break
        scenes[index]['files'].extend(pool[:3])
    if last_error:
        last_error = attempt(make_segments)
    report = {'rounds': rounds, 'library_clips': len(clips), 'feasible': last_error is None, 'scenes': []}
    for index, scene in enumerate(scenes):
        by_uri = {uri: (own, matched) for own, _, uri, matched in ranked[index]}
        relevant = [u for u in scene['files'] if by_uri[u][0] > 0]
        matched = sorted({m for u in scene['files'] for m in by_uri[u][1]})
        scene['rationale'] = (f"Code tag match for keywords {scene['keywords']}: {len(relevant)}/{len(scene['files'])} clips match "
                              f"({', '.join(matched) or 'no direct tag; closest episode-wide context'}). Stock is illustrative, not the named people.")
        scene['match_score'] = round(sum(by_uri[u][0] for u in scene['files']) / max(1, len(scene['files'])), 2)
        report['scenes'].append({'scene': index + 1, 'clips': len(scene['files']), 'relevant': len(relevant),
                                 'keywords': scene['keywords'], 'matched': matched})
    # The scheduler can succeed with clips that match nothing; QC rejects such a scene, so report it now.
    report['unmatched'] = [s['scene'] for s in report['scenes'] if s['keywords'] and not s['relevant']]
    if last_error:
        report['issue'] = last_error
        report['missing_themes'] = sorted({k for s in report['scenes'] if s['relevant'] < 3 for k in s['keywords']})
    elif report['unmatched']:
        report['missing_themes'] = sorted({k for s in report['scenes'] if not s['relevant'] for k in s['keywords']})
    for scene in scenes:
        scene.pop('keywords', None)
    (work / 'scene_plan.json').write_text(json.dumps({'scenes': scenes, 'selected_by': 'footage_select.py (code)'},
                                                     ensure_ascii=False, indent=2), encoding='utf-8')
    (work / 'footage_selection_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    if last_error:
        raise ValueError('Kho stock kênh không đủ clip phù hợp: ' + last_error +
                         '; chủ đề cần bổ sung: ' + ', '.join(report['missing_themes'][:12]))
    return report


if __name__ == '__main__':
    import sys
    ctx = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig'))
    print(json.dumps(select(ctx), ensure_ascii=False, indent=2))
