"""Refill a channel's stock when footage_select reports a shortage.

AI (Gemini, or Claude as backup) only finds official Pexels video pages with web search;
channel_stock.download_requests downloads, probes and records provenance without an API key.
"""
import datetime
import json
import re
from pathlib import Path

MAX_CLIPS = 30
ROUNDS = 8
ROUNDS_EMPTY = 10  # a channel with no library yet needs several batches of clips
ROUNDS_UNMATCHED = 3  # extra searches for scenes whose keywords no library clip carries

SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'required': ['status', 'message', 'issues', 'clips'],
    'properties': {
        'status': {'type': 'string', 'enum': ['completed', 'blocked']},
        'message': {'type': 'string'},
        'issues': {'type': 'array', 'items': {'type': 'string'}},
        'clips': {'type': 'array', 'maxItems': MAX_CLIPS, 'items': {
            'type': 'object', 'additionalProperties': False,
            'required': ['source_url', 'creator', 'tags'],
            'properties': {'source_url': {'type': 'string'}, 'creator': {'type': 'string'},
                           'tags': {'type': 'array', 'items': {'type': 'string'}}}}},
    },
}


def _pexels_id(url):
    match = re.fullmatch(r'https://www\.pexels\.com/(?:[a-z]{2}-[a-z]{2}/)?video/[a-z0-9-]*?-?(\d+)/?', url.strip())
    return match.group(1) if match else None


def known_ids(catalog):
    ids = set()
    for clip in catalog['clips']:
        found = _pexels_id(str(clip.get('source_url', ''))) or (re.match(r'pexels_(\d+)', clip['file']) or [None, None])[1]
        if found:
            ids.add(found)
    return ids


def prompt(themes, scenes, count, exclude):
    return f'''Find {count} different stock videos on Pexels (www.pexels.com) for the background of a Vietnamese
storytelling YouTube video (narrated life stories of Vietnamese people living abroad, family, emotion, daily life).
The channel's library ran out of suitable footage. Themes still needed (English keywords): {', '.join(themes) or 'general'}.
Scene summaries needing footage: {json.dumps(scenes, ensure_ascii=False)[:3000]}

Use web search (for example "site:pexels.com/video <keywords>") to find real, existing Pexels VIDEO pages.
Rules:
- source_url must be the official page, exactly like https://www.pexels.com/video/<slug>-<numeric id>/ .
- creator must be the videographer's name shown for that video on Pexels. Never invent ids, urls or names.
- Prefer calm, realistic, people-free or faceless shots (hands, rooms, streets, nature, kitchens, windows, rain,
  airports, letters, old photos); no logos, text overlays, celebrities or violence. Landscape orientation.
- Skip these Pexels ids already in the library: {', '.join(sorted(exclude)) or 'none'}.
- tags: 4-8 short lowercase English keywords describing what is visible (reuse the needed themes when they fit).
Return status completed with the clips found (fewer is fine if you cannot verify more), or blocked with reasons.
'''


def refill(context, report, plan, ask, probe):
    """ask(prompt, schema) -> answer. Returns number of clips added to the channel library."""
    from channel_stock import root_for, load, download_requests
    root = root_for(context)
    exclude = known_ids(load(root))
    weak = [s for s in report['scenes'] if s['relevant'] < 3] or report['scenes']
    beats = {i + 1: b for i, b in enumerate(plan['scene_beats'])}
    scenes = [beats[s['scene']].get('summary', '')[:160] for s in weak[:12] if s['scene'] in beats]
    themes = report.get('missing_themes') or sorted({k for b in plan['scene_beats'] for k in b.get('stock_keywords', [])})
    answer = ask(prompt(themes[:20], scenes, MAX_CLIPS, exclude), SCHEMA)
    today = datetime.date.today().isoformat()
    requests, seen = [], set(exclude)
    for clip in answer.get('clips', []):
        identifier = _pexels_id(clip.get('source_url', ''))
        if not identifier or identifier in seen or not str(clip.get('creator', '')).strip():
            continue
        seen.add(identifier)
        tags = [str(t).casefold().strip() for t in clip.get('tags', []) if str(t).strip()][:8]
        if not tags:
            continue
        requests.append({'provider': 'pexels', 'id': identifier, 'source_url': clip['source_url'].strip(),
                         'creator': clip['creator'].strip(), 'license_url': 'https://www.pexels.com/license/',
                         'license_checked_at': today, 'tags': tags})
    work = Path(context['work'])
    (work / 'stock_requests.json').write_text(json.dumps({'clips': requests[:MAX_CLIPS]}, ensure_ascii=False, indent=2),
                                              encoding='utf-8')
    if not requests:
        return 0
    results = download_requests(context, probe)
    return sum(1 for r in results if r['status'] == 'downloaded')
