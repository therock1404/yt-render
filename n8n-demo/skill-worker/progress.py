"""Read-only progress derived from production artifacts; never changes run state."""
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path

QC_CHECKS = ('story_preserved', 'intro_outro_removed', 'last_spoken_line', 'subtitle_timing',
             'visual_relevance', 'footage_rights', 'thumbnail_prompt', 'metadata_accuracy', 'brand')


def optional_json(path):
    try:
        return json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return {}


def log_tail(path, size=65536):
    try:
        with path.open('rb') as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - size))
            return f.read().decode('utf-8', errors='replace')
    except OSError:
        return ''


def summarize(run, stage, state):
    work = Path(run['work'])
    result = {'stage': stage, 'status': state.get('status', 'not_started'),
              'percent': None, 'percent_scope': None}
    try:
        start = datetime.fromisoformat(state['started_at'].replace('Z', '+00:00'))
        result['elapsed_seconds'] = max(0, round((datetime.now(timezone.utc) - start).total_seconds()))
    except (KeyError, ValueError, TypeError):
        pass
    if stage == 'analyze':
        total = max(1, math.ceil(run['source_duration'] / 300))
        progress = optional_json(work / 'transcription_progress.json')
        completed = min(total, int(progress.get('done_chunks', 0)))
        matches = re.findall(r'Khúc\s+(\d+)/(\d+)', log_tail(work / 'analyze.log'), re.IGNORECASE)
        current = int(matches[-1][0]) if matches else min(total, completed + 1)
        transcript_ready = (work / 'source_transcript.json').is_file() and (work / 'source_transcript.txt').is_file()
        if transcript_ready:
            completed = total
            result.update(phase='ai_analysis', message='Phiên âm xong; AI đang đọc toàn bộ nội dung và lập kế hoạch cảnh')
        else:
            result.update(phase='transcribing', message=f'Đang phiên âm phần {current}/{total}; đã xong {completed} phần')
        seconds = min(run['source_duration'], completed * 300)
        result.update(transcription_chunks_completed=completed, transcription_chunks_total=total,
                      transcription_chunk_current=current, source_seconds_processed=seconds,
                      percent=round(seconds / run['source_duration'] * 100, 1), percent_scope='transcription',
                      content_plan_ready=(work / 'content_plan.json').is_file())
    elif stage == 'footage':
        clips = [p for p in Path(run['footage']).glob('*.mp4') if '.part' not in p.name and p.stat().st_size > 0]
        scenes = optional_json(work / 'scene_plan.json').get('scenes', [])
        result.update(phase='selecting_footage', clips_available=len(clips), scenes_planned=len(scenes),
                      source_log_exists=(Path(run['footage']) / 'SOURCES.md').is_file(),
                      message=f'AI đang tìm/chọn video nền; hiện có {len(clips)} clip trong tập')
    elif stage == 'produce':
        progress = optional_json(work / 'render_progress.json')
        render_percent = progress.get('percent')
        if isinstance(render_percent, (float, int)):
            render_percent = max(0, min(100, round(render_percent, 1)))
        video_ready = (work / 'final_candidate.mp4').is_file() and optional_json(work / 'technical_qc.json').get('passed') is True
        result.update(phase='metadata' if video_ready else 'rendering',
                      percent=100 if video_ready else render_percent, percent_scope='video_render',
                      message='Video dựng xong; đang hoàn tất metadata và prompt thumbnail' if video_ready else str(progress.get('message', 'Đang chuẩn bị hoặc render video')),
                      video_ready=video_ready, thumbnail_prompt_ready=bool(optional_json(work / 'metadata.json').get('thumbnail_prompt')),
                      metadata_ready=(work / 'metadata.json').is_file() and (work / 'upload_metadata.txt').is_file())
    elif stage == 'qc':
        qc = optional_json(work / 'editorial_qc.json')
        passed = sum(qc.get('checks', {}).get(k) is True for k in QC_CHECKS)
        result.update(phase='quality_check', qc_checks_passed=passed, qc_checks_total=len(QC_CHECKS),
                      message=f'AI đang kiểm tra/sửa lỗi; {passed}/{len(QC_CHECKS)} tiêu chí đã được ghi nhận đạt',
                      delivery_ready=(work / 'delivery.json').is_file() or bool(state.get('delivery')))
    if state.get('status') == 'succeeded':
        result.update(message='Công đoạn đã hoàn tất', phase='completed')
    elif state.get('status') in ('failed', 'interrupted'):
        result.update(message=state.get('error') or state.get('message') or 'Công đoạn đã dừng', phase='stopped')
    return result
