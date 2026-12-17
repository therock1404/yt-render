"""Optional last step: pack the delivered episode into one zip and keep only that zip in the episode folder."""
import json
import os
import re
import shutil
import time
import zipfile
from pathlib import Path

from footage_coverage import linked

ROOT = Path(__file__).resolve().parent
OPTION = 'Nén zip và chỉ giữ file zip'


def requested(run_id, queue_file=ROOT / 'production-queue.json'):
    """True when the batch that started this run ticked the zip box on the form."""
    for attempt in range(5):
        try:
            data = json.loads(Path(queue_file).read_text(encoding='utf-8'))
            break
        except FileNotFoundError:
            return False
        except (OSError, ValueError):
            if attempt == 4:
                raise
            time.sleep(0.2)  # the gateway is replacing the file right now
    job = next((j for j in reversed(data.get('jobs', [])) if j.get('run_id') == run_id), None)
    if not job:
        return False
    raw_form = data.get('batches', {}).get(job.get('batch_id'), {}).get('raw_form')
    return OPTION in json.dumps(raw_form, ensure_ascii=False)


def _entries(folder):
    """Everything below folder, refusing links and junctions so deletion never leaves the episode."""
    for path in folder.iterdir():
        if linked(path):
            raise ValueError(f'Episode folder contains a link: {path}')
        yield path
        if path.is_dir():
            yield from _entries(path)


def pack(project, files):
    """Zip the delivered files (plus the clip source notes), verify, then delete the rest of the episode folder."""
    project = Path(project)
    if linked(project) or project.parent.name != 'projects' or not re.fullmatch(r'Video\d{2,4}', project.name):
        raise ValueError(f'Not an episode folder: {project}')
    list(_entries(project))  # fail before writing anything
    files = [Path(f) for f in files]
    video = next(f for f in files if f.suffix.lower() == '.mp4')
    if any(f.parent.resolve() != project.resolve() or not f.is_file() for f in files):
        raise ValueError('Delivered files are not all in the episode folder')
    members = {f.name: f for f in files}
    for name in ('SOURCES.md', 'SELECTED_STOCK.md', 'channel-stock-selection.json'):
        notes = project / 'footage' / name
        if notes.is_file():
            members[name] = notes
    required = ('*_title.txt', '*_description.txt', '*_tags.txt', '*_thumbnail.jpg')
    missing = sorted(name for name in required if not any(project.glob(name)))
    run_context = next((p for p in (project / 'working').glob('automation/*/context.json')), None)
    context = json.loads(run_context.read_text(encoding='utf-8-sig')) if run_context else {}
    missing.extend(context.get('package_missing', []))
    missing = sorted(set(missing))
    if missing:
        report = project / 'PACKAGE_FALLBACK.txt'
        reasons = [context[k] for k in ('analysis_fallback', 'package_fallback') if context.get(k)]
        report.write_text('Optional AI artifacts were unavailable. Missing files: '
                          + ', '.join(missing) + '\n'
                          + ('Reasons: ' + ' | '.join(reasons) + '\n' if reasons else '')
                          + 'The MP4, audio, and subtitles are included separately.\n',
                          encoding='utf-8')
        members[report.name] = report
    target = project / (video.stem + '.zip')
    temp = target.with_name(target.name + '.partial')
    if target.exists():
        raise ValueError('ZIP đã tồn tại, không ghi đè')
    with zipfile.ZipFile(temp, 'w', zipfile.ZIP_STORED) as archive:  # video does not compress further
        for name, path in members.items():
            archive.write(path, name)
    with zipfile.ZipFile(temp) as archive:
        sizes = {i.filename: i.file_size for i in archive.infolist()}
        if archive.testzip() or sizes != {n: p.stat().st_size for n, p in members.items()}:
            raise ValueError('Zip verification failed; nothing was deleted')
    os.replace(temp, target)
    for path in list(project.iterdir()):
        if path == target:
            continue
        if path == project / 'PACKAGE_FALLBACK.txt' and path not in files:
            path.unlink()
        elif path.is_dir() and path.name in ('working', 'footage', 'inputs', 'deliverables'):
            shutil.rmtree(path)
        elif path in files:
            path.unlink()
    return target
