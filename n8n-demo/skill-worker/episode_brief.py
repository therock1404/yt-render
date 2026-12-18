"""Shared episode knowledge, built once by code, and the compact analyze stage.

Every AI stage reads this brief instead of rediscovering the skill, transcript, folders and tools.
The analyze AI only answers two questions from it: where the story starts/ends (cue indexes, so it
never invents timestamps) and what each beat is about (summary + visual keywords from the channel's
stock tag vocabulary). Code turns those answers into content_plan.json.
"""
import json
import re
import unicodedata
from pathlib import Path

HEAD_SECONDS = 240
TAIL_SECONDS = 300
BEAT_SECONDS = 300
PROMO = re.compile(r'đăng ký|đăng kí|subscribe|bấm chuông|nhấn chuông|like và share|chia sẻ video|kênh của|ủng hộ kênh|'
                   r'video tiếp theo|hẹn gặp lại|cảm ơn (các )?bạn đã (theo dõi|xem|lắng nghe)|thành viên kênh|tài trợ', re.I)


def _read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def _write(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def cues(work):
    from qc_checks import parse_srt
    items = parse_srt(Path(work) / 'source_transcript.srt')
    for index, cue in enumerate(items):
        cue['i'] = index
    return items


def ascii_slug(text):
    text = unicodedata.normalize('NFD', str(text)).replace('đ', 'd').replace('Đ', 'D')
    return ''.join(ch for ch in text if unicodedata.category(ch) != 'Mn')


def channel_hashtag(name):
    return '#' + re.sub(r'[^A-Za-z0-9]', '', ascii_slug(name).title())


def output_prefix(context):
    """Channel file prefix used by delivered episodes, e.g. Kenh2_Video08."""
    return f"Kenh{context['channel']}_{context['episode']}"


def _sample(texts, limit):
    joined = ' '.join(texts)
    if len(joined) <= limit:
        return joined
    step = max(1, len(texts) * 120 // limit)
    picked, size = [], 0
    for text in texts[::step]:
        if size + len(text) > limit:
            break
        picked.append(text)
        size += len(text) + 1
    return ' … '.join([' '.join(picked[i:i + 3]) for i in range(0, len(picked), 3)])


def beat_windows(items, duration):
    count = max(6, min(15, round(duration / BEAT_SECONDS)))
    size = duration / count
    beats, current = [], []
    for cue in items:
        current.append(cue)
        if cue['end'] >= size * (len(beats) + 1) and len(beats) < count - 1:
            beats.append(current)
            current = []
    if current:
        beats.append(current)
    return [{'id': n + 1, 'first_cue': b[0]['i'], 'last_cue': b[-1]['i'],
             'start': round(b[0]['start'], 2), 'end': round(b[-1]['end'], 2),
             'text': _sample([c['text'] for c in b], 900)} for n, b in enumerate(beats) if b]


def tag_vocabulary(context):
    from channel_stock import root_for, load
    tags = {}
    for clip in load(root_for(context))['clips']:
        for tag in clip.get('tags', []):
            key = str(tag).strip().casefold()
            if key:
                tags[key] = tags.get(key, 0) + 1
    return [t for t, _ in sorted(tags.items(), key=lambda kv: -kv[1])]


def channel_summary(context):
    settings_path = Path(context['channel_dir']) / 'channel_settings.json'
    settings = _read(settings_path) if settings_path.is_file() else {}
    profile = Path(context['profile']).read_text(encoding='utf-8-sig', errors='replace') if Path(context['profile']).is_file() else ''
    return {'name': context.get('channel_name') or settings.get('channel_name', ''),
            'topic': (context.get('channel_record') or {}).get('description') or settings.get('topic', ''),
            'audience': settings.get('audience', ''), 'tone': settings.get('tone', ''),
            'hashtag': channel_hashtag(context.get('channel_name') or settings.get('channel_name', '')),
            'profile_excerpt': profile[:1800]}


def build(context):
    """Write episode_brief.json once per run; later stages read it instead of raw sources."""
    work = Path(context['work'])
    items = cues(work)
    duration = float(context['source_duration'])
    head = [c for c in items if c['start'] < HEAD_SECONDS]
    # Measured from the last spoken cue: a source may end in minutes of music or silence, which would leave the
    # window empty and make every possible story_end_cue invalid.
    spoken_end = min(duration, items[-1]['end']) if items else duration
    tail = [c for c in items if c['end'] > spoken_end - TAIL_SECONDS]
    head_ids = {c['i'] for c in head} | {c['i'] for c in tail}
    promos = [c for c in items if c['i'] not in head_ids and PROMO.search(c['text'])]
    brief = {'channel': channel_summary(context), 'episode': context['episode'],
             'output_prefix': output_prefix(context), 'source_duration': round(duration, 2),
             'cue_count': len(items),
             'head_cues': [[c['i'], round(c['start'], 2), c['text']] for c in head],
             'tail_cues': [[c['i'], round(c['start'], 2), c['text']] for c in tail],
             'possible_mid_promos': [[c['i'], round(c['start'], 2), c['text']] for c in promos[:20]],
             'beats': beat_windows(items, duration),
             'stock_tags': tag_vocabulary(context)[:150],
             'pilot_excerpt': bool(context.get('pilot_excerpt'))}
    _write(work / 'episode_brief.json', brief)
    return brief


def analyze_prompt(context, brief):
    def rows(values):
        return '\n'.join(f'{i}\t{s:.1f}s\t{t}' for i, s, t in values)
    beats = '\n'.join(f"[beat {b['id']} | cues {b['first_cue']}-{b['last_cue']} | {b['start']:.0f}-{b['end']:.0f}s] {b['text']}"
                      for b in brief['beats'])
    pilot = ('\nThis input is an authorized ~10-minute PILOT EXCERPT: keep its last spoken story cue even if the full story '
             'is unfinished.\n') if brief['pilot_excerpt'] else ''
    return f'''You prepare the cut plan for a Vietnamese story video that is re-published unchanged from an authorized source channel.
Everything you need is below. Do NOT use tools, read files or search. Answer from this text only.{pilot}
CHANNEL: {brief['channel']['name']} — {brief['channel']['topic']}

TASK 1 — CUT POINTS. The source may open with a channel intro/greeting and end with an outro (thanks, subscribe, next video, sponsor).
Return story_start_cue = index of the FIRST cue of the actual story, story_end_cue = index of the LAST spoken story cue
(the closing line of the story itself, before any outro). If there is no intro, story_start_cue = first index; if no outro,
story_end_cue = last index. Only list removed_middle for clear channel promotions inside the story (cue index ranges); never
remove story content.

HEAD CUES (index, start, text):
{rows(brief['head_cues'])}

TAIL CUES (index, start, text):
{rows(brief['tail_cues'])}

POSSIBLE MID-STORY PROMOS (index, start, text; usually none are real promotions):
{rows(brief['possible_mid_promos']) or '(none)'}

TASK 2 — STORY. From the beat excerpts write a factual synopsis (3-4 sentences, names/places/ages/twist as told),
story_facts and, for EVERY beat id below, a one-sentence summary plus 3-6 visual_keywords chosen from the STOCK TAGS list
(pick tags that can honestly illustrate the beat: setting, activity, objects, mood). You may add at most one extra plain
English keyword per beat when no tag fits.

BEATS:
{beats}

STOCK TAGS: {', '.join(brief['stock_tags'])}

Write all summaries, synopsis and facts in Vietnamese; visual_keywords in English. Report what the narration says; do not
present unverified claims as established fact.
'''


def apply_analysis(context, answer):
    """Turn the analyze answer into content_plan.json with code-derived seconds."""
    work = Path(context['work'])
    brief = _read(work / 'episode_brief.json')
    items = cues(work)
    duration = float(context['source_duration'])
    n = len(items)
    start_i, end_i = int(answer['story_start_cue']), int(answer['story_end_cue'])
    head_ids = {row[0] for row in brief['head_cues']}
    tail_ids = {row[0] for row in brief['tail_cues']}
    if start_i not in head_ids or end_i not in tail_ids or not 0 <= start_i < end_i < n:
        raise ValueError(f'analyze: story_start_cue {start_i} / story_end_cue {end_i} outside the head/tail cue windows')

    def begin(i):
        previous_end = items[i - 1]['end'] if i else 0.0
        return round(max(previous_end, items[i]['start'] - .15, 0.0), 3)

    def finish(i):
        next_start = items[i + 1]['start'] if i + 1 < n else duration
        return round(min(next_start, items[i]['end'] + .35, duration), 3)

    middles = sorted((int(m['start_cue']), int(m['end_cue']), str(m.get('reason', 'channel promotion')))
                     for m in answer.get('removed_middle', []) if start_i < int(m['start_cue']) <= int(m['end_cue']) < end_i)
    keep, removed, cursor = [], [], start_i
    if start_i > 0:
        removed.append({'start': 0.0, 'end': begin(start_i), 'reason': 'source channel intro',
                        'evidence': ' '.join(c['text'] for c in items[:start_i])[:400]})
    elif begin(0) > 0:
        removed.append({'start': 0.0, 'end': begin(0), 'reason': 'silent lead-in before the first spoken line',
                        'evidence': f'no caption before {items[0]["start"]:.2f}s'})
    for a, b, reason in middles:
        if a <= cursor:
            continue
        keep.append({'start': begin(cursor), 'end': begin(a), 'reason': 'story'})
        removed.append({'start': begin(a), 'end': begin(b + 1), 'reason': reason,
                        'evidence': ' '.join(c['text'] for c in items[a:b + 1])[:400]})
        cursor = b + 1
    keep.append({'start': begin(cursor), 'end': finish(end_i), 'reason': 'story through the last spoken story line'})
    if end_i + 1 < n or duration - finish(end_i) > 1:
        removed.append({'start': finish(end_i), 'end': round(duration, 3), 'reason': 'source channel outro',
                        'evidence': ' '.join(c['text'] for c in items[end_i + 1:])[:400]})
    # Kept and removed spans share exact boundaries, so check_story sees no undocumented gap.
    keep = [k for k in keep if k['end'] - k['start'] > .5]

    def retained(t):
        total = 0.0
        for k in keep:
            if t <= k['start']:
                return total
            if t < k['end']:
                return total + t - k['start']
            total += k['end'] - k['start']
        return total

    total = sum(k['end'] - k['start'] for k in keep)
    labels = {int(b['id']): b for b in answer.get('beats', [])}
    scene_beats = []
    for beat in brief['beats']:
        s, e = retained(beat['start']), retained(beat['end'])
        if e - s < 1:
            continue
        given = labels.get(beat['id'], {})
        scene_beats.append({'id': beat['id'], 'start': round(s, 3), 'end': round(e, 3),
                            'summary': str(given.get('summary', '')).strip() or beat['text'][:160],
                            'stock_keywords': [str(k).strip() for k in given.get('visual_keywords', []) if str(k).strip()][:7]})
    if scene_beats:
        scene_beats[0]['start'] = 0.0
        for left, right in zip(scene_beats, scene_beats[1:]):
            right['start'] = left['end']
        scene_beats[-1]['end'] = round(total, 3)
    last_line = ' '.join(c['text'] for c in items[max(start_i, end_i - 1):end_i + 1])
    plan = {'title': str(answer.get('working_title', '')).strip() or brief['episode'],
            'synopsis': str(answer.get('synopsis', '')).strip(),
            'story_facts': answer.get('story_facts', {}),
            'output_basename': brief['output_prefix'],
            'thumbnail_hook': '',
            'keep_ranges': keep, 'removed_ranges': removed,
            'expected_last_story_line': last_line,
            'story_cues': {'start': start_i, 'end': end_i},
            'scene_beats': scene_beats,
            'story_and_uncertainty': 'Kể lại theo lời kể của video nguồn; tình tiết chưa được xác minh độc lập.'}
    _write(work / 'content_plan.json', plan)
    return plan


def fallback_plan(context, brief):
    """Keep the complete source when AI cut analysis fails. Do not guess intro/outro boundaries."""
    items = cues(Path(context['work']))
    if len(items) < 2:
        raise ValueError('Transcript lacks enough cues for a safe fallback render')
    duration = float(context['source_duration'])
    keep = {'start': 0.0, 'end': round(duration, 3), 'reason': 'full source retained because AI cut analysis failed'}
    beats = [{'id': b['id'], 'start': round(b['start'], 3), 'end': round(b['end'], 3),
              'summary': b['text'][:160], 'stock_keywords': [str(k) for k in b.get('stock_keywords', [])[:7]]}
             for b in brief['beats'] if b['end'] > b['start']]
    if not beats:
        beats = [{'id': 0, 'start': 0.0, 'end': duration,
                  'summary': 'Illustrative coverage for the complete source narration',
                  'stock_keywords': list(brief.get('stock_tags', [])[:7])}]
    beats[0]['start'] = 0.0
    for left, right in zip(beats, beats[1:]):
        right['start'] = left['end']
    beats[-1]['end'] = round(duration, 3)
    plan = {'analysis_fallback': True, 'title': brief['episode'], 'synopsis': 'Full source retained because AI story analysis failed.',
            'story_facts': {}, 'output_basename': brief['output_prefix'], 'thumbnail_hook': '',
            'keep_ranges': [keep], 'removed_ranges': [],
            'expected_last_story_line': items[-2]['text'] + ' ' + items[-1]['text'],
            'story_cues': {'start': items[0]['i'], 'end': items[-1]['i']},
            'scene_beats': beats,
            'story_and_uncertainty': 'Full source retained without AI intro/outro detection.'}
    _write(Path(context['work']) / 'content_plan.json', plan)
    return plan


ANALYZE_SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'required': ['status', 'message', 'issues', 'story_start_cue', 'story_end_cue', 'removed_middle',
                 'working_title', 'synopsis', 'story_facts', 'beats'],
    'properties': {
        'status': {'type': 'string', 'enum': ['completed', 'blocked']},
        'message': {'type': 'string'}, 'issues': {'type': 'array', 'items': {'type': 'string'}},
        'story_start_cue': {'type': 'integer'}, 'story_end_cue': {'type': 'integer'},
        'removed_middle': {'type': 'array', 'items': {'type': 'object', 'additionalProperties': False,
            'required': ['start_cue', 'end_cue', 'reason'],
            'properties': {'start_cue': {'type': 'integer'}, 'end_cue': {'type': 'integer'}, 'reason': {'type': 'string'}}}},
        'working_title': {'type': 'string'}, 'synopsis': {'type': 'string'},
        'story_facts': {'type': 'object', 'additionalProperties': False,
            'required': ['characters', 'places', 'timeline', 'turning_point', 'emotional_core'],
            'properties': {'characters': {'type': 'array', 'items': {'type': 'string'}},
                           'places': {'type': 'array', 'items': {'type': 'string'}},
                           'timeline': {'type': 'string'}, 'turning_point': {'type': 'string'},
                           'emotional_core': {'type': 'string'}}},
        'beats': {'type': 'array', 'items': {'type': 'object', 'additionalProperties': False,
            'required': ['id', 'summary', 'visual_keywords'],
            'properties': {'id': {'type': 'integer'}, 'summary': {'type': 'string'},
                           'visual_keywords': {'type': 'array', 'items': {'type': 'string'}}}}},
    },
}
