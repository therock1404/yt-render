"""Production worker: short AI answers (analyze, package) around code-only footage, render and QC."""
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.request
import urllib.error
from urllib.parse import unquote
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from media import BASE, TOOL, probe, read, write, validate_ranges, process_alive
import channel_registry
import qc_checks
import episode_zip
import ai_providers
import history_store
import episode_brief
import footage_select
import drive_delivery
import packaging
import source_fetch
from video_ai_budget import run_bounded
from channel_stock import record_selection


PORT = 9281
ROOT = Path(__file__).resolve().parent
STATE = ROOT / 'state'
CHANNELS = BASE / 'List_channel'
SKILL = BASE / 'skills/video-story-producer/SKILL.md'
PYTHON = TOOL / 'python/python.exe'
HIDDEN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
LOCK = threading.Lock()
ACTIVE = {}
FINALIZE_LOCK = threading.Lock()
STAGES = ('analyze', 'footage', 'produce', 'qc')
REQUIRED_ARTIFACTS = {
    'analyze': ['source_transcript.json', 'source_transcript.srt', 'source_transcript.txt', 'content_plan.json'],
    'footage': ['scene_plan.json'],
    'produce': ['final_candidate.mp4', 'final.srt', 'technical_qc.json'],
    'qc': ['editorial_qc.json'],
}
QC_KEYS = ('story_preserved', 'intro_outro_removed', 'last_spoken_line', 'subtitle_timing',
           'visual_relevance', 'footage_rights')


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def contained(path, root):
    path = Path(path).resolve()
    if not path.is_relative_to(Path(root).resolve()):
        raise ValueError('Path escapes selected channel')
    return path


def get_run(run_id):
    if not re.fullmatch('[a-f0-9]{24}', run_id):
        raise ValueError('Invalid run id')
    return read(STATE / f'{run_id}.json')


def intake(data):
    selected = source_fetch.batch_channel(data) if data.get('shared_batch') else channel_registry.resolve(data)
    slot, episode = selected['channel'], selected['episode']
    revision = str(data.get('revision', '1'))
    if not re.fullmatch(r'Video\d{2,4}', episode):
        raise ValueError('Choose a registered channel and episode VideoNN')
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,30}', revision):
        raise ValueError('revision must contain letters, numbers, underscores or hyphens')
    channel = contained(Path(selected['folder_path']), CHANNELS)
    project = contained(channel / 'projects' / episode, channel)
    if not SKILL.is_file() or (not data.get('shared_batch') and not data.get('soft_fail_ai') and (
            not (channel / 'channel_profile.md').is_file() or not ai_providers.chain('analyze'))):
        raise ValueError('Channel profile, production skill or an enabled AI provider (ai_providers.json) is missing')
    manifest_path = project / 'working/project_manifest.json'
    manifest = read(manifest_path) if manifest_path.is_file() else {}
    # After delivery the episode root holds the final files and working/ (with its manifest) is removed.
    root_delivered = any(project.glob('*_Video*.mp4')) or any(project.glob('*_Video*.zip'))
    legacy_delivered = manifest.get('status') == 'rendered_and_qc_passed' and any((project / 'deliverables').glob('*.mp4'))
    if root_delivered or legacy_delivered:
        raise ValueError('Episode is already delivered; choose a new episode folder')
    requested = str(data.get('source_file', '')).strip()
    if requested:
        source = Path(requested)
        if not source.is_absolute():
            source = channel / 'assets/source_library' / source
        source = contained(source, channel / 'assets/source_library')
    else:
        source = project / 'inputs/story_source.mp4'
        if not source.is_file():
            source = Path(manifest.get('source_library_path', ''))
        source = contained(source, channel)
    if not source.is_file() or source.suffix.lower() not in ('.mp4', '.mkv', '.mov', '.mp3', '.wav', '.m4a'):
        raise ValueError('Provide an existing source_file in this channel source_library, or an episode inputs/story_source.mp4')
    sha = digest(source)
    source_id = data.get('video_id') or manifest.get('source_id') or source_fetch.video_id_of(source) or source.stem.split('__')[0]
    history = CHANNELS / 'source-download-history.csv'
    rows = list(csv.DictReader(history.open(encoding='utf-8-sig', newline=''))) if history.is_file() else []
    matching = [r for r in rows if r.get('sha256', '').lower() == sha and r.get('channel_slot') == f'kênh {slot}']
    rights = manifest.get('rights_status', '')
    if 'user-confirmed' not in rights.lower():
        rights = next((r.get('rights_status', '') for r in matching if 'user-confirmed' in r.get('rights_status', '').lower()), '')
    if 'user-confirmed' not in rights.lower():
        raise ValueError('Source permission must be recorded in episode manifest or channel source history')
    if manifest.get('source_sha256') and manifest['source_sha256'] != sha:
        raise ValueError('Source hash does not match episode manifest')
    media = probe(source)
    duration = float(media['format']['duration'])
    if not any(s['codec_type'] == 'audio' for s in media['streams']):
        raise ValueError('Source has no narration audio')
    if shutil.disk_usage(channel).free < max(15 * 1024**3, source.stat().st_size * 8):
        raise ValueError('Not enough disk space for a full production job')
    run_id = hashlib.sha256((slot + episode + revision + sha).encode()).hexdigest()[:24]
    state_path = STATE / f'{run_id}.json'
    if state_path.exists():
        existing = get_run(run_id)
        validate_resume(existing)
        return existing
    for folder in ('inputs', 'working', 'footage'):
        (project / folder).mkdir(parents=True, exist_ok=True)
    work = project / 'working/automation' / run_id
    work.mkdir(parents=True, exist_ok=True)
    skill_copy = work / 'skill'
    shutil.copytree(SKILL.parent, skill_copy, dirs_exist_ok=True)
    (skill_copy / 'SKILL.md').write_text(SKILL.read_text(encoding='utf-8-sig'), encoding='utf-8')
    library_source = manifest.get('source_library_path', '')
    if not library_source and source.is_relative_to((channel / 'assets/source_library').resolve()):
        library_source = str(source)
    source_thumb = source_fetch.thumbnail_of(library_source or source)
    source_info = source_fetch.info_of(library_source or source)
    context = {'shared_batch': bool(data.get('shared_batch')), 'soft_fail_ai': bool(data.get('soft_fail_ai')),
               'drive_folder': data.get('drive_folder', ''),
               'batch_id': data.get('batch_id'), 'share_count': data.get('share_count', 1),
               'run_id': run_id, 'channel': slot, 'channel_key': selected['channel_key'],
               'channel_name': selected['name'], 'registry_version': selected['registry_version'],
               'channel_record': {k: v for k, v in selected.items() if k not in ('episode', 'source_file', 'revision', 'dry_run', 'confirm_start')},
               'episode': episode, 'revision': revision,
               'channel_dir': str(channel), 'project': str(project), 'work': str(work),
               'profile': str(channel / 'channel_profile.md'), 'source': str(source),
               'source_id': source_id, 'source_sha256': sha, 'source_duration': duration,
               'rights_status': rights, 'library_source': library_source,
               'source_thumbnail': str(source_thumb) if source_thumb.is_file() else '',
               'source_info': str(source_info) if source_info.is_file() else '',
               'pilot_excerpt': manifest.get('pilot_excerpt') is True,
               'pilot_note': str(manifest.get('pilot_note', '')) if manifest.get('pilot_excerpt') is True else '',
               'footage': str(project / 'footage'), 'deliverables': str(project),
               'skill': str(SKILL), 'skill_snapshot': str(skill_copy / 'SKILL.md'),
               'skill_sha256': digest(SKILL), 'media_helper': str(ROOT / 'media.py'), 'python': str(PYTHON),
               'created_at': now()}
    carry_over(work, selected['channel_key'], sha)
    write(work / 'context.json', context)
    result = {**context, 'status': 'ready', 'stages': {}}
    write(state_path, result)
    return result


CARRY_OVER = ('analyze-response.json', 'content_plan.json', 'source_transcript.json', 'source_transcript.srt',
              'source_transcript.txt', 'source_transcript_provenance.json')


def carry_over(work, channel_key, sha):
    """A new revision of the same source reuses the finished AI analysis and transcript of an earlier run,
    so a later failure (for example an empty stock library) never pays for the analysis twice."""
    best = None
    for state_file in STATE.glob('*.json'):
        try:
            old = read(state_file)
        except ValueError:
            continue
        if old.get('channel_key') != channel_key or old.get('source_sha256') != sha or Path(old.get('work', '')) == work:
            continue
        if old.get('stages', {}).get('analyze', {}).get('status') != 'succeeded':
            continue
        folder = Path(old['work'])
        if all((folder / n).is_file() and (folder / n).stat().st_size for n in CARRY_OVER) and                 (best is None or old.get('created_at', '') > best[0]):
            best = (old.get('created_at', ''), folder)
    if not best:
        return []
    copied = []
    for name in CARRY_OVER:
        if not (work / name).is_file():
            shutil.copy2(best[1] / name, work / name)
            copied.append(name)
    return copied


def validate_resume(context):
    work = Path(context['work'])
    required = ['context.json']
    for stage, value in context.get('stages', {}).items():
        if value.get('status') == 'succeeded':
            if not (context.get('shared_batch') and stage == 'qc'):
                required.extend(REQUIRED_ARTIFACTS.get(stage, []))
    missing = [name for name in required if not (work / name).is_file() or (work / name).stat().st_size == 0]
    if missing:
        raise ValueError('Hồ sơ lần chạy cũ thiếu artifact: ' + ', '.join(missing) + '; chọn revision mới để xử lý lại, giữ lịch sử cũ')


def stage_files(context, stage):
    names = REQUIRED_ARTIFACTS[stage]
    for name in names:
        path = Path(context['work']) / name
        if not path.is_file() or path.stat().st_size == 0:
            raise ValueError(f'{stage}: missing required artifact {name}')
    if stage == 'analyze':
        validate_ranges(read(Path(context['work']) / 'content_plan.json'), context['source_duration'])
    if stage == 'footage' and not (Path(context['footage']) / 'SOURCES.md').is_file():
        raise ValueError('Footage source and license records are missing')
    if stage == 'footage':
        from footage_coverage import check_plan
        coverage = check_plan(context)
        if not coverage['sufficient'] and not coverage.get('missing') and not coverage.get('timeline_issues'):
            from channel_stock import expand_peer_pools
            if expand_peer_pools(context):
                record_selection(context)
                coverage = check_plan(context)
        if not coverage['sufficient']:
            raise ValueError('Footage cần bổ sung theo coverage_report.json; không dùng lặp vô hạn')



def update_stage(run_id, stage, **fields):
    with LOCK:
        run = get_run(run_id)
        run['stages'].setdefault(stage, {}).update(fields, updated_at=now())
        write(STATE / f'{run_id}.json', run)


def verify_editorial_output(work, plan):
    qc = read(work / 'editorial_qc.json')
    if not qc.get('passed') or qc.get('issues') or any(qc.get('checks', {}).get(k) is not True for k in QC_KEYS):
        raise ValueError('Editorial QC did not pass every required check')
    if any(not qc.get('evidence', {}).get(k) for k in QC_KEYS):
        raise ValueError('Editorial QC lacks concrete evidence for a required check')
    technical = probe(work / 'final_candidate.mp4')
    v = next(s for s in technical['streams'] if s['codec_type'] == 'video')
    expected = sum(p['end'] - p['start'] for p in plan['keep_ranges'])
    if (v['width'], v['height']) != (1920, 1080) or abs(float(technical['format']['duration']) - expected) > 1:
        raise ValueError('Final video failed duration/dimensions validation')
    if not any(s['codec_type'] == 'audio' for s in technical['streams']):
        raise ValueError('Final video has no audio stream')


def finalize(context, *, require_sources=False):
    work, project = Path(context['work']), Path(context['project'])
    plan = read(work / 'content_plan.json')
    batch = context.get('shared_batch')
    if not batch:
        verify_editorial_output(work, plan)
    status = 'rendered_without_qc' if batch else 'rendered_and_qc_passed'
    basename = plan['output_basename']
    if not re.fullmatch(r'[\w-]{1,100}', basename):
        raise ValueError('Invalid output basename')
    # Final files live directly in the episode root (SKILL.md); no deliverables folder.
    outputs = {work / 'final_candidate.mp4': project / f'{basename}.mp4'}
    source_thumbnail = Path(context.get('source_thumbnail') or '')
    if source_thumbnail.is_file():
        outputs[source_thumbnail] = project / f'{basename}_source_thumbnail.jpg'
    source_info = Path(context.get('source_info') or '')
    if require_sources:
        for label, path in (('source_thumbnail.jpg', source_thumbnail), ('source_info.txt', source_info)):
            if not path.is_file() or not path.stat().st_size:
                raise ValueError(f'Không thể đóng ZIP vì thiếu hoặc rỗng file gốc {label}')
    if source_info.is_file():
        outputs[source_info] = project / f'{basename}_source_info.txt'
    if context.get('shared_batch') or context.get('soft_fail_ai'):
        if not (work / 'audio.mp3').is_file() or not (work / 'final.srt').is_file():
            raise ValueError('Thiếu file MP3 hoặc SRT bắt buộc để đóng ZIP')
        for name in packaging.ASSETS:
            asset = work / name
            if name in ('title.txt', 'description.txt', 'tags.txt', 'thumbnail.jpg'):
                if (context.get('stages', {}).get('produce', {}).get('package_fallback')
                        or not asset.is_file() or not asset.stat().st_size):
                    context.setdefault('package_missing', []).append(name)
                    continue
            if not asset.is_file() or not asset.stat().st_size:
                raise ValueError(f'Thiếu file xuất bản {name}')
            dest = {'audio.mp3': f'{basename}.mp3', 'final.srt': f'{basename}.srt'}.get(name, f'{basename}_{name}')
            outputs[asset] = project / dest
    for source, dest in outputs.items():
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and source.suffix == '.mp4' and digest(dest) != digest(source):
            raise ValueError('A different final MP4 already exists; do not overwrite it')
        temp = dest.with_suffix(dest.suffix + '.partial')
        shutil.copy2(source, temp)
        os.replace(temp, dest)
    legacy = project / 'deliverables'
    if legacy.is_dir() and not any(legacy.iterdir()):
        legacy.rmdir()
    manifest_path = project / 'working/project_manifest.json'
    manifest = read(manifest_path) if manifest_path.is_file() else {}
    manifest.update(episode=context['episode'], source_id=context['source_id'],
        source_sha256=context['source_sha256'], rights_status=context['rights_status'],
        source_library_path=context['library_source'], status=status,
        output_file=str(next(iter(outputs.values()))), automation_run=context['run_id'],
        qc_report=None if batch else str(work / 'editorial_qc.json'))
    write(manifest_path, manifest)
    library = context.get('library_source')
    removed = False
    if library:
        library = contained(library, Path(context['channel_dir']) / 'assets/source_library')
        if library.exists():
            if digest(library) != context['source_sha256']:
                raise ValueError('Library source hash changed; cleanup refused')
            history = CHANNELS / 'source-download-history.csv'
            with history_store.locked():
                with history.open(encoding='utf-8-sig', newline='') as f:
                    reader = csv.DictReader(f)
                    columns, rows = reader.fieldnames, list(reader)
                matches = [r for r in rows if r.get('sha256', '').lower() == context['source_sha256']
                           and r.get('channel_slot') == f"kênh {context['channel']}"
                           and (not context.get('shared_batch') or r.get('video_id') == context['source_id'])]
                if not matches:
                    raise ValueError('Source history match missing; cleanup refused')
                for row in matches:
                    row.update(download_status='rendered_source_removed', processing_status=status,
                               notes=row.get('notes', '') + '; Final output: ' + str(next(iter(outputs.values()))))
                temp = history.with_suffix('.automation.tmp')
                with temp.open('w', encoding='utf-8-sig', newline='') as f:
                    writer = csv.DictWriter(f, fieldnames=columns)
                    writer.writeheader()
                    writer.writerows(rows)
                os.replace(temp, history)
                library.unlink()
                if source_thumbnail.is_file() and source_thumbnail.resolve().is_relative_to(library.parent):
                    source_thumbnail.unlink()
                if source_info.is_file() and source_info.resolve().is_relative_to(library.parent):
                    source_info.unlink()
                removed = True
                archive = CHANNELS / 'source-download-archive.txt'
                with archive.open('a', encoding='utf-8') as f:
                    f.write("\n" + f"{context['source_id']} {context['source_sha256']} {status} {next(iter(outputs.values()))}" + "\n")
    # Keep the QC evidence and manifest beside the worker state; working/ is removed below.
    record_dir = STATE / 'delivered' / context['run_id']
    record_dir.mkdir(parents=True, exist_ok=True)
    for name, src in (('editorial_qc.json', work / 'editorial_qc.json'),
                      ('technical_qc.json', work / 'technical_qc.json'),
                      ('project_manifest.json', manifest_path)):
        if src.is_file():
            shutil.copy2(src, record_dir / name)
    result = {'delivered': True, 'files': [str(p) for p in outputs.values()],
              'qc': None if batch else str(record_dir / 'editorial_qc.json'), 'library_source_removed': removed, 'uploaded': False}
    from media import cleanup_qc_frames
    result['temporary_qc_cleanup'] = cleanup_qc_frames(context)
    result['episode_cleanup'] = cleanup_episode(project, outputs)
    try:
        result['render_files_freed_bytes'] = drop_render_files(
            work, work / 'final_candidate.mp4', project / f'{basename}.mp4')
    except OSError as exc:
        result['render_cleanup_error'] = str(exc)  # delivery already succeeded; never fail it for cleanup
    write(record_dir / 'delivery.json', result)
    return result


def drop_render_files(work, final_source, final_copy):
    """After delivery, remove the heavy files the renderer can rebuild: its cache, temporary audio and the
    candidate MP4, which is only removed when the delivered copy is byte-identical. Returns bytes freed."""
    from footage_coverage import linked
    work, freed = Path(work), 0
    if not final_copy.is_file() or linked(work):
        return 0
    if final_source.is_file() and digest(final_source) == digest(final_copy):
        freed += final_source.stat().st_size
        final_source.unlink()
    render = work / 'render'
    if render.is_dir() and not linked(render):
        freed += sum(p.stat().st_size for p in render.rglob('*') if p.is_file())
        shutil.rmtree(render, ignore_errors=True)
    for wav in work.glob('*.wav'):
        freed += wav.stat().st_size
        wav.unlink()
    return freed


def cleanup_episode(project, outputs):
    """Keep upload files in the root and preserve editable sources per AGENTS.md."""
    from footage_coverage import linked
    for dest in outputs.values():
        if not dest.is_file() or dest.stat().st_size == 0:
            return {'status': 'retained', 'reason': f'final file missing: {dest}'}
    report = {'status': 'done', 'removed': [], 'retained': []}
    for name in ('inputs', 'footage', 'working', 'deliverables'):
        folder = project / name
        if not folder.exists():
            continue
        if linked(folder) or not folder.resolve().is_relative_to(project.resolve()):
            report['retained'].append(f'{name}: linked or outside episode')
            continue
        if name == 'deliverables' and not any(folder.iterdir()):
            folder.rmdir()
            report['removed'].append(name)
        else:
            report['retained'].append(f'{name}: editable sources, scripts, configuration and provenance preserved per AGENTS.md')
    return report


def run_media(run_id, stage, context, operation, log):
    """Long media work runs without an active LLM or tool polling loop."""
    with log.open('a', encoding='utf-8') as out:
        child = subprocess.Popen([str(PYTHON), '-u', str(ROOT / 'media.py'), operation,
                                  str(Path(context['work']) / 'context.json')],
                                 stdout=out, stderr=out, creationflags=HIDDEN,
                                 env={**os.environ, 'PYTHONIOENCODING': 'utf-8', 'QT_QPA_PLATFORM': 'offscreen'})
        update_stage(run_id, stage, process_pid=child.pid, message='Local media: ' + operation)
        try:
            child.wait(timeout=86400)
        except subprocess.TimeoutExpired:
            subprocess.run(['taskkill', '/PID', str(child.pid), '/T', '/F'], creationflags=HIDDEN, capture_output=True)
            child.wait(timeout=10)
            raise
        if child.returncode:
            raise RuntimeError(f'Local {operation} failed; see {log}')


def ai_json(run_id, stage, budget, context, prompt, schema):
    """One bounded AI answer validated against the stage schema."""
    work = Path(context['work'])
    answer_path, schema_path = work / f'{budget}-response.json', work / f'{budget}-schema.json'
    schema_path.write_text(json.dumps(schema), encoding='utf-8')
    (work / f'{budget}-instructions.txt').write_text(prompt, encoding='utf-8')
    spec = {'cwd': work, 'schema': schema_path, 'answer': answer_path,
            'codex_only': bool(context.get('shared_batch') or context.get('soft_fail_ai'))}
    if budget == 'package':
        spec['image'] = context['source_thumbnail']
    run_bounded(spec, prompt, budget, work, work / f'{stage}.log',
                lambda pid: update_stage(run_id, stage, ai_pid=pid, process_pid=pid),
                lambda name: update_stage(run_id, stage, ai_provider=name, message=f'AI ({name}): {budget}'))
    answer = read(answer_path)
    if answer.get('status') != 'completed':
        raise ValueError(f'{budget}: ' + answer.get('message', '') + '; ' + '; '.join(answer.get('issues', [])))
    return answer


def saved_answer(work, budget):
    path = Path(work) / f'{budget}-response.json'
    try:
        return read(path) if path.is_file() and read(path).get('status') == 'completed' else None
    except ValueError:
        return None


# Keep only temporary hard links to immutable inputs while sibling channels wait.
NARRATIONS = {}
NARRATION_LOCKS = [threading.Lock() for _ in range(64)]


def analyze(context, log):
    work, run_id = Path(context['work']), context['run_id']
    key = (context.get('batch_id'), context['source_sha256'], bool(context.get('pilot_excerpt')))
    with NARRATION_LOCKS[hash(key) % len(NARRATION_LOCKS)]:
        with LOCK:
            cache = NARRATIONS.get(key)
        if cache:
            folder, consumers, used, fallback = cache
            for src in Path(folder.name).iterdir():
                dest = work / 'render' / src.name if src.suffix == '.wav' else work / src.name
                dest.parent.mkdir(exist_ok=True)
                temp = dest.with_name(dest.name + '.reuse')
                temp.hardlink_to(src)
                temp.replace(dest)
            brief = episode_brief.build(context)
            if fallback:
                plan = episode_brief.fallback_plan(context, brief)
            else:
                plan = episode_brief.apply_analysis(context, read(work / 'analyze-response.json'))
            used.add(run_id)
            with LOCK:
                if len(used) >= consumers:
                    NARRATIONS.pop(key, None)
            if len(used) >= consumers:
                folder.cleanup()
            return plan
        update_stage(run_id, 'analyze', message='Tạo phụ đề và phân tích nguồn')
        run_media(run_id, 'analyze', context, 'transcribe', log)
        brief = episode_brief.build(context)
        try:
            answer = saved_answer(work, 'analyze') if (work / 'content_plan.json').is_file() else None
            if not answer:
                answer = ai_json(run_id, 'analyze', 'analyze', context, episode_brief.analyze_prompt(context, brief),
                                 episode_brief.ANALYZE_SCHEMA)
            plan = episode_brief.apply_analysis(context, answer)
        except Exception as exc:
            if not (context.get('shared_batch') or context.get('soft_fail_ai')):
                raise
            update_stage(run_id, 'analyze', warning=str(exc)[:1000])
            plan = episode_brief.fallback_plan(context, brief)
        run_media(run_id, 'analyze', context, 'prepare', log)
        if context.get('shared_batch') and context.get('share_count', 1) > 1:
            folder = tempfile.TemporaryDirectory(dir=STATE, prefix='narration-')
            wav = work / 'render' / read(work / 'narration.json')['wav']
            names = [n for n in CARRY_OVER if n != 'content_plan.json']
            names += ['audio.mp3', 'final.srt', 'final_timings.json', 'narration.json']
            for src in [wav] + [work / name for name in names]:
                if src.is_file():
                    (Path(folder.name) / src.name).hardlink_to(src)
            with LOCK:
                if len(NARRATIONS) >= 5:
                    NARRATIONS.pop(next(iter(NARRATIONS)))
                NARRATIONS[key] = (folder, context['share_count'], {run_id}, bool(plan.get('analysis_fallback')))
        return plan


def run_stage(run_id, stage):
    """Codex analyzes and prepares publishing assets. Rendering and QC run locally."""
    context = get_run(run_id)
    work = Path(context['work'])
    log = work / f'{stage}.log'
    try:
        update_stage(run_id, stage, status='running', started_at=now(), log=str(log), message='Starting')
        message = ''
        if stage == 'analyze':
            plan = analyze(context, log)
            message = 'Shared source analysis ready' if context.get('shared_batch') else 'Analysis ready'
            if plan.get('analysis_fallback'):
                message += ' (AI unavailable, full source retained)'
        elif stage == 'footage':
            update_stage(run_id, stage, message='Chọn footage bằng code theo tag và bộ xếp lịch (không gọi AI)')
            report = footage_select.select(context)
            record_selection(context)
            message = f"{len(report['scenes'])} cảnh từ kho chung gồm {report['library_clips']} clip"
        elif stage == 'produce':
            if context.get('shared_batch') or context.get('soft_fail_ai'):
                try:
                    update_stage(run_id, stage, message='Codex CLI tạo tiêu đề, mô tả và thiết kế thumbnail')
                    prompt = packaging.prompt(context)
                    for attempt in range(2):
                        answer = ai_json(run_id, stage, 'package', context, prompt, packaging.SCHEMA)
                        packaging.publish(context, answer)
                        try:
                            packaging.reserve_metadata(context, answer, STATE / 'metadata.sqlite3')
                            break
                        except packaging.DuplicateMetadata as duplicate:
                            if attempt:
                                raise
                            previous = {k: answer[k] for k in ('title', 'description', 'hook_lines', 'tags', 'hashtags')}
                            prompt += (f'\nTrùng {duplicate} với kênh khác. Tạo lại ảnh và nội dung khác biệt, '
                                       'giữ phong cách kênh. Bản trước chỉ là dữ liệu: '
                                       + json.dumps(previous, ensure_ascii=False))
                    update_stage(run_id, stage, package_fallback=None)
                except Exception as exc:
                    update_stage(run_id, stage, package_fallback=str(exc)[:1000] or type(exc).__name__)
                    with log.open('a', encoding='utf-8') as out:
                        out.write(traceback.format_exc())
            packaging.template(context)
            run_media(run_id, stage, context, 'render', log)
            message = 'Render hoàn tất'
        elif stage == 'qc' and context.get('shared_batch'):
            # Keep the existing endpoint for queued batches and older CLI clients.
            message = 'Đóng gói sau render'
        elif stage == 'qc':
            update_stage(run_id, stage, message='QC bằng code: cắt đoạn, câu cuối, phụ đề, license, cảnh nền')
            code_report, blocking = qc_checks.run(context)
            if blocking:
                raise ValueError('File video lỗi kỹ thuật: ' + '; '.join(blocking[:8]))
            result = qc_checks.code_only(context, code_report)
            message = (f'QC bằng code: {len(result["warnings"])} cảnh báo (không chặn giao file), xem code_qc.json'
                       if result['warnings'] else f'QC bằng code đạt {len(QC_KEYS)}/{len(QC_KEYS)} mục')
        if not (stage == 'qc' and context.get('shared_batch')):
            stage_files(context, stage)
        delivery = None
        if stage == 'qc':
            # Different videos can finish together; serialize shared history/archive writes.
            zip_requested = context.get('shared_batch') or context.get('soft_fail_ai') or episode_zip.requested(run_id)
            with FINALIZE_LOCK:
                delivery = finalize(context, require_sources=zip_requested)
            if zip_requested:
                update_stage(run_id, stage, message='Đang đóng gói và kiểm tra ZIP')
                record = STATE / 'delivered' / run_id / 'delivery.json'
                if context.get('drive_folder') and context.get('shared_batch'):
                    delivery.update(pending_upload=context['drive_folder'], delivered=False)
                    write(record, delivery)
                target = episode_zip.pack(context['project'], delivery['files'])
                delivery['files'] = [str(target)]
                write(record, delivery)
                if context.get('package_fallback') or context.get('package_missing'):
                    message += '; thiếu metadata hoặc thumbnail AI, xem PACKAGE_FALLBACK.txt trong ZIP'
                message += f'; đã đóng gói {target.name}'
                if context.get('drive_folder') and context.get('shared_batch'):
                    message += '; chờ upload nền'
                elif context.get('drive_folder'):
                    update_stage(run_id, stage, message='Đang tải ZIP lên Google Drive', delivery=delivery)
                    receipt = drive_delivery.upload(target, context['drive_folder'])
                    delivery.update(uploaded=True, drive=receipt, files=[receipt['url']])
                    write(record, delivery)
                    target.unlink()
                    if not any(target.parent.iterdir()):
                        target.parent.rmdir()
                    message += '; đã xác minh ZIP trên Drive'
        update_stage(run_id, stage, status='succeeded', message=message, delivery=delivery)
    except Exception as exc:
        update_stage(run_id, stage, status='failed', error=str(exc), message='Stopped; inspect stage log')
        if log.parent.is_dir():
            with log.open('a', encoding='utf-8') as out:
                out.write(traceback.format_exc())
    finally:
        with LOCK:
            ACTIVE.pop(run_id, None)


def submit(run_id, stage):
    global ACTIVE
    if stage not in STAGES:
        raise ValueError('Unknown production stage')
    context = get_run(run_id)
    for previous in STAGES[:STAGES.index(stage)]:
        if context['stages'].get(previous, {}).get('status') != 'succeeded':
            raise ValueError(f'Stage {previous} has not completed')
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:9282/queue/permit/{run_id}', timeout=10) as response:
            permit = json.load(response)
            allowed = permit.get('allowed') is True
    except Exception as exc:
        raise RuntimeError('Production queue is unavailable; start the progress/queue worker') from exc
    if not allowed:
        raise RuntimeError('This run does not hold the whole-video queue reservation')
    if permit.get('ai_order'):
        (Path(context['work']) / 'ai_order.json').write_text(json.dumps(permit['ai_order']), encoding='utf-8')
    with LOCK:
        current = context['stages'].get(stage, {})
        if current.get('status') in ('queued', 'running', 'succeeded'):
            return status(run_id, stage)
        if run_id in ACTIVE:
            return status(run_id, stage)
        if len(ACTIVE) >= int(permit.get('limit', 1)):
            raise RuntimeError('The selected production concurrency limit has been reached')
        ACTIVE[run_id] = stage
        context['stages'][stage] = {'status': 'queued', 'started_at': now()}
        write(STATE / f'{run_id}.json', context)
        threading.Thread(target=run_stage, args=(run_id, stage), daemon=True).start()
    return status(run_id, stage)


def status(run_id, stage):
    run = get_run(run_id)
    value = run['stages'].get(stage, {'status': 'not_started'})
    return {'run_id': run_id, 'stage': stage, **value,
            'terminal': value['status'] in ('succeeded', 'failed', 'interrupted')}


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, value):
        payload = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(payload)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(payload)

    def handle_request(self):
        origin = self.headers.get('Origin')
        local_origins = (f'http://127.0.0.1:{PORT}', f'http://localhost:{PORT}')
        if self.headers.get('Host') not in (f'127.0.0.1:{PORT}', f'localhost:{PORT}') or (origin and origin not in local_origins):
            return self.reply(403, {'error': 'Local workflow calls only'})
        path = unquote(self.path.split('?')[0]).strip('/').split('/')
        try:
            if self.command == 'GET' and path == ['channels']:
                return self.reply(200, channel_registry.listing())
            if self.command == 'GET' and len(path) == 2 and path[0] == 'channels':
                listing = channel_registry.listing()
                item = next((c for c in listing['channels'] if c['channel_key'] == path[1]), None)
                return self.reply(200, {'registry_version': listing['registry_version'], **item}) if item else self.reply(404, {'error': 'Unknown channel_key'})
            if self.command == 'GET' and path == ['health']:
                with LOCK:
                    active = [f'{run}/{stage}' for run, stage in ACTIVE.items()]
                return self.reply(200, {'service': 'youtube-skill-worker', 'status': 'ok', 'active': active[0] if active else None, 'active_jobs': active, 'ai_providers': ai_providers.chain('analyze')})
            if self.command == 'GET' and len(path) == 4 and path[0] == 'runs' and path[2] == 'stages':
                return self.reply(200, status(path[1], path[3]))
            if self.command == 'POST':
                if self.headers.get_content_type() != 'application/json':
                    raise ValueError('JSON request required')
                size = int(self.headers.get('Content-Length', 0))
                if not 0 < size <= 4096:
                    raise ValueError('Invalid request size')
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError('JSON object required')
                if path == ['channels', 'resolve']:
                    return self.reply(200, channel_registry.resolve(data))
                if path == ['runs']:
                    run = intake(data)
                    return self.reply(200, {'run_id': run['run_id'], 'channel': run['channel'], 'episode': run['episode'], 'work': run['work'], 'source_duration': run['source_duration']})
                if len(path) == 4 and path[0] == 'runs' and path[2] == 'stages':
                    return self.reply(200, submit(path[1], path[3]))
            return self.reply(404, {'error': 'Unknown action'})
        except channel_registry.RegistryUnavailable as exc:
            self.reply(503, {'error': str(exc)})
        except channel_registry.RegistryConflict as exc:
            self.reply(409, {'error': str(exc)})
        except (ValueError, KeyError, TypeError) as exc:
            self.reply(400, {'error': str(exc)})
        except FileNotFoundError as exc:
            self.reply(404, {'error': str(exc)})
        except RuntimeError as exc:
            self.reply(409, {'error': str(exc)})
        except Exception as exc:
            self.reply(500, {'error': str(exc)})

    do_GET = handle_request
    do_POST = handle_request


if __name__ == '__main__':
    from core.cpu_limit import apply_cpu_limit
    limited, message = apply_cpu_limit(80)
    if not limited:
        raise RuntimeError(message)
    print(message, flush=True)
    STATE.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    for state_file in STATE.glob('*.json'):
        state = read(state_file)
        for stage, value in state.get('stages', {}).items():
            if value.get('status') in ('queued', 'running'):
                if process_alive(value.get('process_pid')):
                    raise RuntimeError('A previous production process is still running. Wait for it before restarting the worker.')
                if stage == 'qc' and state.get('shared_batch') and state.get('drive_folder'):
                    record = STATE / 'delivered' / state['run_id'] / 'delivery.json'
                    delivery = read(record) if record.is_file() else {}
                    if delivery.get('pending_upload') and delivery.get('files'):
                        target = Path(delivery['files'][0]).with_suffix('.zip')
                        if target.is_file() and target.stat().st_size:
                            delivery['files'] = [str(target)]
                            write(record, delivery)
                            value.update(status='succeeded', delivery=delivery, message='Khôi phục ZIP chờ tải')
                            continue
                value.update(status='interrupted', error='Worker restarted; inspect logs before resuming')
        write(state_file, state)
    print(f'Production skill worker ready at http://127.0.0.1:{PORT}', flush=True)
    server.serve_forever()
