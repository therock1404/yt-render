"""Reusable-stock discovery and deterministic gap reporting, without AI calls."""
import json
import random
import re
import stat
from pathlib import Path


def linked(path):
    try:
        return bool(getattr(path.lstat(), 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT) or path.is_symlink()
    except OSError:
        return True


def _make_segments_greedy(scenes, durations, total, rng, lookahead_weight=0, long_cuts=False):
    style = scenes[0].get('background_style') if scenes else None
    if style:
        rng = random.Random(style['seed'] + ':cuts:' + str(rng.getrandbits(64)))
    segments, used, last_end, counts = [], {}, {}, {}
    pressure = {}
    if lookahead_weight:
        for index, scene in enumerate(scenes):
            for name in scene['files']:
                pressure[index, name] = sum(
                    (float(later['end']) - float(later['start'])) /
                    max(1, sum(min(40, durations.get(n, 0)) for n in set(later['files'])))
                    for later in scenes[index + 1:] if name in later['files'])
    position, last = 0.0, None
    while position < total - .00001:
        index = next(i for i, scene in enumerate(scenes) if float(scene['start']) <= position < float(scene['end']))
        scene = scenes[index]
        candidates = [name for name in dict.fromkeys(scene['files']) if durations.get(name, 0) >= 3
                      and name != last and used.get(name, 0) < 6 and counts.get((index, name), 0) < 3
                      and position - last_end.get(name, -100000) >= 90]
        if not candidates:
            raise ValueError(f'Scene {index + 1} needs more varied footage at {position:.2f}s; no safe repeat available')
        scores = {name: used.get(name, 0) + lookahead_weight * pressure.get((index, name), 0) /
                  (6 - used.get(name, 0)) for name in candidates}
        minimum = min(scores.values())
        choice = rng.choice([name for name in candidates if abs(scores[name] - minimum) < .00001])
        remaining = min(float(scene['end']) - position, total - position)
        seconds = min(durations[choice], 40, remaining)
        if style:
            limit = min(durations[choice], 25)
            if remaining > limit:
                # Leave at least eight seconds for the last cut where possible.
                upper = min(limit, remaining - 8) if remaining >= 16 else limit
                seconds = rng.uniform(8, upper) if upper > 8 and not long_cuts else upper
        segments.append((choice, rng.uniform(0, max(0, durations[choice] - seconds)), seconds))
        position += seconds
        used[choice] = used.get(choice, 0) + 1
        counts[index, choice] = counts.get((index, choice), 0) + 1
        last_end[choice], last = position, choice
    return segments


def make_segments(scenes, durations, total, rng):
    try:
        return _make_segments_greedy(scenes, durations, total, rng)
    except ValueError as initial:
        if scenes and scenes[0].get('background_style'):
            # A small pool may need longer shots to keep the 90-second repeat gap.
            for seed in range(4):
                try:
                    return _make_segments_greedy(scenes, durations, total, random.Random(seed), long_cuts=True)
                except ValueError:
                    pass
        # A shared clip can be scarce later even when it is the least-used now.
        # Bounded deterministic alternatives retain every repetition constraint.
        for weight in (2, 5, 10, 20):
            for seed in range(16):
                try:
                    return _make_segments_greedy(scenes, durations, total, random.Random(seed), weight)
                except ValueError:
                    pass
        raise initial


def assess(scenes, durations):
    gaps = []
    for index, scene in enumerate(scenes):
        length = float(scene['end']) - float(scene['start'])
        files = list(dict.fromkeys(scene.get('files', [])))
        usable = [min(40, durations.get(name, 0)) for name in files if durations.get(name, 0) >= 3]
        unique = sum(usable)
        target = min(length, max(120, length / 3))
        if unique + .1 < target:
            gaps.append({'scene': index + 1, 'summary': scene.get('summary', ''),
                         'seconds': round(length, 2), 'usable_unique_seconds': round(unique, 2),
                         'target_unique_seconds': round(target, 2),
                         'additional_unique_seconds': round(max(0, target - unique), 2)})
    return {'sufficient': not gaps, 'gaps': gaps,
            'reuse_policy': {'max_per_scene': 3, 'max_per_video': 6, 'minimum_repeat_gap_seconds': 90,
                             'adjacent_repeat': False},
            'note': 'Capacity check only; semantic relevance, actual scheduling and license evidence still required.'}


def inventory(context, channels):
    """Read only known media locations, never browser profiles or junctions."""
    output = []
    for channel in sorted(Path(channels).iterdir()):
        if linked(channel) or not channel.is_dir() or not re.fullmatch(r'kênh \d+', channel.name):
            continue
        roots = [channel / 'assets/reusable_backgrounds']
        projects = channel / 'projects'
        if not linked(projects) and projects.is_dir():
            roots.extend(p / 'footage' for p in projects.iterdir()
                         if not linked(p) and p.is_dir() and re.fullmatch(r'Video\d+', p.name))
        nested = []
        for root in roots:
            if not linked(root) and root.is_dir():
                nested.extend(p for p in root.iterdir() if not linked(p) and p.is_dir())
        roots.extend(nested)
        for root in roots:
            if linked(root.parent) or linked(root) or not root.is_dir():
                continue
            notes = root / 'SOURCES.md'
            if not notes.is_file():
                continue
            lines = notes.read_text(encoding='utf-8-sig', errors='replace').splitlines()
            for clip in root.iterdir():
                if clip.is_symlink() or not clip.is_file() or clip.suffix.lower() not in ('.mp4', '.mov', '.webm'):
                    continue
                evidence = next((line for line in lines if clip.name in line and 'https://' in line), '')
                if not evidence:
                    for index, line in enumerate(lines):
                        if clip.name in line:
                            block = '\n'.join(lines[max(0, index - 1):index + 9])
                            if 'https://' in block:
                                evidence = block
                                break
                if evidence:
                    output.append({'path': str(clip.resolve()), 'source_notes': str(notes.resolve()),
                                   'source_entry': evidence[:1500]})
    work = Path(context['work'])
    path = work / 'reusable_stock_inventory.json'
    path.write_text(json.dumps({'clips': output, 'count': len(output),
                                'instruction': 'Candidates only: verify license and visual relevance before selecting; preserve originals.'}, ensure_ascii=False, indent=2), encoding='utf-8')
    return path


def prepare_brief(context, channels):
    """One prepared input replaces repeated agent discovery commands."""
    from media import probe, TOOL
    from channel_stock import promote_episode, root_for, load
    # Import only this channel's licensed episode stock, once by hash. Never scan
    # unrelated channels or send their catalogs to the model.
    channel = Path(context['channel_dir'])
    projects = channel / 'projects'
    candidates = [Path(context['project'])]
    if projects.is_dir() and not linked(projects):
        candidates += [p for p in projects.iterdir() if not linked(p) and p.is_dir()
                       and re.fullmatch(r'Video\d+', p.name) and p != Path(context['project'])]
    for project in candidates:
        if (project / 'footage').is_dir() and not linked(project / 'footage'):
            promote_episode({**context, 'project': str(project), 'footage': str(project / 'footage')}, probe)
    reusable = channel / 'assets/reusable_backgrounds'
    if reusable.is_dir() and not linked(reusable):
        roots = [reusable] + [p for p in reusable.iterdir()
                              if p.is_dir() and not linked(p) and p.name != 'stock']
        for root in roots:
            promote_episode({**context, 'project': str(root), 'footage': str(root)}, probe)
    work = Path(context['work'])
    def text(path):
        return path.read_text(encoding='utf-8-sig', errors='replace') if path.is_file() else ''
    def data(name):
        value = text(work / name)
        return json.loads(value) if value else None
    brief = {'task': 'Fill missing story-beat footage; preserve successful analysis and existing clips.',
             'profile': text(Path(context['profile'])), 'content_plan': json.loads(text(work / 'content_plan.json')),
             'prior_result': data('footage-response.json'),
             'coverage_report': data('coverage_report.json'),
             'download_report': data('stock_download_report.json'),
             'repair_reason': data('footage-replenishment.json'),
             'current_scene_plan': data('scene_plan.json'),
             'channel_library': {'root': str(root_for(context)),
                 'provenance_catalog': str(root_for(context) / 'stock_catalog.json'),
                 'instruction': 'Planning candidates only. For selected clips resolve creator/source/license via provenance_catalog and per-clip evidence; inspect actual visuals before editorial approval.',
                 'clips': [
                 {key: item.get(key) for key in ('file', 'duration_seconds', 'tags', 'evidence')}
                 for item in load(root_for(context))['clips'] if item.get('auto_select') is not False], 'reference_format': 'library://<file>'},
             'tools': {'python': str(TOOL / 'python/python.exe'), 'ffmpeg': str(TOOL / 'ffmpeg.exe'),
             'ffprobe': str(TOOL / 'ffprobe.exe'), 'coverage_helper': str(Path(__file__).resolve())}}
    target = work / 'footage_task_brief.json'
    target.write_text(json.dumps(brief, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    return target


def check_plan(context):
    """Always persist actionable gaps, including missing downloads and bad timelines."""
    from media import probe, resolve_stock
    work = Path(context['work'])
    plan = json.loads((work / 'content_plan.json').read_text(encoding='utf-8-sig'))
    total = sum(float(p['end']) - float(p['start']) for p in plan['keep_ranges'])
    scene_plan = json.loads((work / 'scene_plan.json').read_text(encoding='utf-8-sig'))
    if not isinstance(scene_plan, dict) or not isinstance(scene_plan.get('scenes'), list):
        report = {'sufficient': False, 'issues': ['scene_plan.json must be an object with a scenes array']}
        (work / 'coverage_report.json').write_text(json.dumps(report), encoding='utf-8')
        raise ValueError(report['issues'][0])
    scenes = scene_plan['scenes']
    durations, missing, timeline_issues = {}, [], []
    previous = 0.0
    for index, scene in enumerate(scenes):
        start, end = float(scene['start']), float(scene['end'])
        if abs(start - previous) > .01 or end <= start:
            timeline_issues.append(f'Scene {index + 1}: non-contiguous or invalid interval')
        previous = end
        for name in dict.fromkeys(scene['files']):
            if name in durations:
                continue
            try:
                durations[name] = float(probe(resolve_stock(context, name))['format']['duration'])
            except Exception as exc:
                durations[name] = 0
                missing.append({'file': name, 'error': str(exc)[:300]})
    if not scenes or abs(previous - total) > .01:
        timeline_issues.append('Scene plan must cover the complete retained narration')
    report = assess(scenes, durations)
    report.update(missing=missing, timeline_issues=timeline_issues)
    try:
        if timeline_issues:
            raise ValueError('; '.join(timeline_issues))
        padded = [{**scene} for scene in scenes]
        padded[-1]['end'] = total + 2
        make_segments(padded, durations, total + 2, random.Random(13))
        report['schedule_feasible'] = True
    except (ValueError, StopIteration) as exc:
        report.update(schedule_feasible=False, schedule_issue=str(exc))
    report['sufficient'] = bool(report['sufficient'] and not missing and not timeline_issues and report['schedule_feasible'])
    (work / 'coverage_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return report


if __name__ == '__main__':
    import sys
    from media import probe, resolve_stock
    context = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig'))
    work, root = Path(context['work']), Path(context['footage']).resolve()
    scenes = json.loads((work / 'scene_plan.json').read_text(encoding='utf-8-sig'))['scenes']
    durations = {}
    for name in {name for scene in scenes for name in scene['files']}:
        path = resolve_stock(context, name)
        durations[name] = float(probe(path)['format']['duration'])
    report = assess(scenes, durations)
    try:
        make_segments(scenes, durations, float(scenes[-1]['end']), random.Random(13))
        report['schedule_feasible'] = True
    except ValueError as exc:
        report.update(schedule_feasible=False, schedule_issue=str(exc), sufficient=False)
    (work / 'coverage_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True))
