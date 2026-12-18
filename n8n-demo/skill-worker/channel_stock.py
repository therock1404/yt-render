"""Channel-owned stock masters and bounded non-AI download operations."""
import hashlib
import json
import re
import shutil
import threading
import urllib.request
import urllib.error
from pathlib import Path
from urllib.parse import urlparse

LOCK = threading.RLock()


def root_for(context):
    if context.get('shared_batch'):
        from footage_coverage import linked
        root = Path(__file__).resolve().parents[2]
        for part in ('List_channel', 'kênh 1', 'assets', 'reusable_backgrounds', 'stock'):
            root = root / part
            if linked(root) or not root.is_dir():
                raise ValueError(f'Kho nền chung thiếu hoặc là liên kết: {root}')
        return root
    channel = Path(context.get('channel_dir') or Path(context['project']).parents[1]).resolve()
    root = channel / 'assets/reusable_backgrounds/stock'
    from footage_coverage import linked
    for path in (channel / 'assets', root.parent, root):
        if path.exists() and linked(path):
            raise ValueError('Shared stock cannot traverse a link or junction')
    root.mkdir(parents=True, exist_ok=True)
    return root


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def load(root):
    path = root / 'stock_catalog.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {'clips': []}


def save(root, catalog):
    path = root / 'stock_catalog.json'
    from media import write
    write(path, catalog)
    lines = ['# Channel stock sources', '', 'Reusable masters; preserve originals. Check per-clip source evidence before use.', '',
             '| File | Creator | Source | License evidence |', '|---|---|---|---|']
    for item in catalog['clips']:
        lines.append(f"| {item['file']} | {item['creator']} | {item['source_url']} | {item['evidence']} |")
    (root / 'SOURCES.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def promote_episode(context, probe):
    """Copy once by content hash; legacy project references remain valid."""
    source = Path(context['footage'])
    notes = source / 'SOURCES.md'
    if not notes.is_file():
        return {'imported': 0}
    text = notes.read_text(encoding='utf-8-sig')
    root = root_for(context)
    with LOCK:
        catalog = load(root)
        hashes = {item['sha256'] for item in catalog['clips']}
        evidence_dir = root / 'provenance'
        evidence_dir.mkdir(exist_ok=True)
        evidence = evidence_dir / (Path(context['project']).name + '-' + hashlib.sha256(text.encode()).hexdigest()[:12] + '-SOURCES.md')
        if not evidence.exists():
            evidence.write_text(text, encoding='utf-8')
        imported = 0
        from footage_coverage import linked
        for clip in source.iterdir():
            if linked(clip) or not clip.is_file() or clip.suffix.lower() != '.mp4':
                continue
            line = next((line for line in text.splitlines() if clip.name in line and 'https://' in line), '')
            if not line:
                continue
            fields = [x.strip() for x in line.strip('|').split('|')]
            index = next((i for i, value in enumerate(fields) if 'https://' in value), None)
            if index is None or index == 0:
                continue
            url = re.search(r'https://[^\s|)]+', fields[index]).group(0)
            sha = digest(clip)
            if sha in hashes:
                continue
            duration = float(probe(clip)['format']['duration'])
            target = root / clip.name
            if target.exists() and digest(target) != sha:
                target = root / (clip.stem + '-' + sha[:10] + clip.suffix)
            if not target.exists():
                shutil.copy2(clip, target)
            if digest(target) != sha:
                raise ValueError('Shared-stock copy verification failed')
            catalog['clips'].append({'file': target.name, 'sha256': sha, 'duration_seconds': duration,
                                     'source_url': url, 'creator': fields[index - 1],
                                     'evidence': str(evidence.relative_to(root)), 'tags': [],
                                     'review_status': 'technical_only_requires_editorial_selection'})
            hashes.add(sha)
            imported += 1
        save(root, catalog)
    return {'imported': imported, 'total': len(catalog['clips']), 'root': str(root)}


def validate_request(item):
    identifier = str(item.get('id', ''))
    url = urlparse(item.get('source_url', ''))
    if item.get('provider') != 'pexels' or not identifier.isdigit() or url.scheme != 'https' or url.hostname != 'www.pexels.com' or not url.path.startswith('/video/') or not url.path.rstrip('/').endswith(identifier):
        raise ValueError('Stock request must identify a real official Pexels video page')
    if not item.get('creator') or item.get('license_url') not in ('https://www.pexels.com/license/', 'https://www.pexels.com/legal-pages/license/') or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', item.get('license_checked_at', '')):
        raise ValueError('Missing creator/license verification')
    return identifier


def download_requests(context, probe):
    """Download/probe/store without another LLM call; failures are isolated per clip."""
    work = Path(context['work'])
    request_path = work / 'stock_requests.json'
    if not request_path.is_file():
        return []
    requests = json.loads(request_path.read_text(encoding='utf-8')).get('clips', [])
    if not isinstance(requests, list) or len(requests) > 30:
        raise ValueError('At most30 stock downloads per batch')
    root = root_for(context)
    results = []
    with LOCK:
        catalog = load(root)
        for item in requests:
            target = None
            try:
                identifier = validate_request(item)
                name = 'pexels_' + identifier + '.mp4'
                existing = next((clip for clip in catalog['clips'] if clip['source_url'] == item['source_url'] or clip['file'] == name), None)
                if existing:
                    if existing.get('auto_select') is False:
                        results.append({'id': identifier, 'status': 'unavailable',
                                        'error': existing.get('review_note', 'Clip requires manual visual review before reuse')})
                        continue
                    results.append({'id': identifier, 'status': 'reused', 'uri': 'library://' + existing['file']})
                    continue
                # Confirm the cited page exists before transferring its video.
                request = urllib.request.Request(item['source_url'], headers={'User-Agent': 'Mozilla/5.0'})
                evidence_item = dict(item)
                try:
                    with urllib.request.urlopen(request, timeout=30) as page:
                        html = page.read(3 * 1024 * 1024).decode('utf-8', errors='replace')
                    if item['creator'].casefold() not in html.casefold():
                        raise ValueError('Creator not confirmed on source page')
                    evidence_item['page_verification'] = 'creator confirmed in official page response'
                except urllib.error.HTTPError as exc:
                    if exc.code != 403:
                        raise
                    # Pexels may block automated HTML while its public official
                    # download endpoint works. The planner already researches
                    # the source/creator/license; retain that provenance honestly.
                    evidence_item['page_verification'] = 'automated HTML returned403; source/creator/license supplied by planning research; official media endpoint verified below'
                target = root / name
                partial = root / (name + '.part')
                request = urllib.request.Request('https://www.pexels.com/download/video/' + identifier + '/', headers={'User-Agent': 'Mozilla/5.0'})
                with urllib.request.urlopen(request, timeout=60) as response, partial.open('wb') as stream:
                    size = 0
                    while True:
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        size += len(chunk)
                        if size > 1024 ** 3:
                            raise ValueError('Stock download exceeds1GB')
                        stream.write(chunk)
                metadata = probe(partial)
                if float(metadata['format']['duration']) < 3 or not any(s.get('codec_type') == 'video' for s in metadata['streams']):
                    raise ValueError('Not a usable video')
                sha = digest(partial)
                same_content = next((clip for clip in catalog['clips'] if clip['sha256'] == sha), None)
                if same_content:
                    partial.unlink()
                    results.append({'id': identifier, 'status': 'reused', 'uri': 'library://' + same_content['file']})
                    continue
                if target.exists() and digest(target) != sha:
                    target = root / ('pexels_' + identifier + '-' + sha[:10] + '.mp4')
                if target.exists():
                    partial.unlink()
                else:
                    partial.replace(target)
                evidence = root / 'provenance' / ('pexels_' + identifier + '.json')
                evidence.parent.mkdir(exist_ok=True)
                evidence.write_text(json.dumps(evidence_item, ensure_ascii=False, indent=2), encoding='utf-8')
                catalog['clips'].append({'file': target.name, 'sha256': sha, 'duration_seconds': float(metadata['format']['duration']),
                                         'creator': item['creator'], 'source_url': item['source_url'],
                                         'evidence': str(evidence.relative_to(root)), 'tags': item.get('tags', []),
                                         'review_status': 'technical_only_requires_editorial_selection'})
                save(root, catalog)
                results.append({'id': identifier, 'status': 'downloaded', 'uri': 'library://' + target.name})
            except Exception as exc:
                results.append({'id': item.get('id'), 'status': 'unavailable', 'error': str(exc)[:500]})
    (work / 'stock_download_report.json').write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
    # A deduplicated file may have another name; resolve the requested alias
    # before coverage checks, without changing the editorial scene pool.
    aliases = {'library://pexels_' + str(item['id']) + '.mp4': item['uri']
               for item in results if item.get('uri')}
    plan_path = work / 'scene_plan.json'
    if aliases and plan_path.is_file():
        plan = json.loads(plan_path.read_text(encoding='utf-8-sig'))
        for scene in plan['scenes']:
            scene['files'] = list(dict.fromkeys(aliases.get(name, name) for name in scene['files']))
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf-8')
    return results


def record_selection(context):
    work = Path(context['work'])
    plan = work / 'scene_plan.json'
    if not plan.is_file():
        return
    names = {name[len('library://'):] for scene in json.loads(plan.read_text(encoding='utf-8'))['scenes']
             for name in scene['files'] if name.startswith('library://')}
    if not names:
        return
    root = root_for(context)
    catalog = {item['file']: item for item in load(root)['clips']}
    selected = []
    for name in sorted(names):
        if name not in catalog:
            continue  # Missing downloads are reported by the normal coverage check.
        selected.append({'uri': 'library://' + name, **catalog[name], 'library_root': str(root)})
    footage = Path(context['footage'])
    footage.mkdir(exist_ok=True)
    (footage / 'channel-stock-selection.json').write_text(json.dumps(selected, ensure_ascii=False, indent=2), encoding='utf-8')
    lines = ['# Selected channel stock', '', '| Reference | Creator | Source | License evidence |', '|---|---|---|---|']
    for item in selected:
        evidence = root / item['evidence'] if item.get('evidence') else 'User-supplied background'
        lines.append(f"| {item['uri']} | {item.get('creator') or ''} | {item.get('source_url') or ''} | {evidence} |")
    (footage / 'SELECTED_STOCK.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    notes = footage / 'SOURCES.md'
    text = notes.read_text(encoding='utf-8-sig') if notes.is_file() else '# Episode footage sources\n'
    link = '\nShared stock selected for this episode: see [SELECTED_STOCK.md](SELECTED_STOCK.md) and channel-stock-selection.json. Masters remain in the channel library.\n'
    if 'SELECTED_STOCK.md' not in text:
        notes.write_text(text + link, encoding='utf-8')


def expand_peer_pools(context):
    """Replenish only from identical planner-approved tag groups in the catalog.

    This adds no semantic category or new download. Final editorial QC still
    checks the actual visuals. Untagged clips are never inferred to be peers.
    """
    work = Path(context['work'])
    path = work / 'scene_plan.json'
    plan = json.loads(path.read_text(encoding='utf-8-sig'))
    excluded = set(plan.get('excluded_files', []))
    catalog = {'library://' + clip['file']: clip for clip in load(root_for(context))['clips']
               if 'library://' + clip['file'] not in excluded and clip.get('auto_select') is not False}
    def group(clip):
        return tuple(sorted(str(tag).casefold().strip() for tag in clip.get('tags', [])))
    count = 0
    for scene in plan['scenes']:
        groups = {group(catalog[name]) for name in scene['files'] if name in catalog and len(group(catalog[name])) >= 2}
        added = [name for name, clip in catalog.items() if group(clip) in groups and name not in scene['files']
                 and clip.get('duration_seconds', 0) >= 3 and clip.get('evidence')]
        if added:
            scene['files'].extend(added)
            scene['catalog_peer_files'] = list(dict.fromkeys(scene.get('catalog_peer_files', []) + added))
            scene['catalog_peer_rule'] = 'Exact same verified tag group as a planner-selected clip; editorial relevance remains subject to final QC'
            count += len(added)
    if count:
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf-8')
        temp.replace(path)
    return count
