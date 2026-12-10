"""Compact read-only production snapshot for operators; writes no reports."""
import argparse
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def read(path):
    try:
        return json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return {}


def snapshot(run_id):
    run = read(ROOT / 'state' / (run_id + '.json'))
    if not run:
        return {'error': 'run not found'}
    work = Path(run['work'])
    result = {'run_id': run_id, 'episode': run['episode'],
              'stages': {name: value['status'] for name, value in run.get('stages', {}).items()}}
    for stage, value in run.get('stages', {}).items():
        if value.get('error'):
            result.setdefault('errors', {})[stage] = value['error']
    background = read(work / 'render/cache/bg.json')
    if background:
        result['background'] = {'done': sum(bool(x.get('done')) for x in background.get('plan', [])),
                                'total': len(background.get('plan', [])), 'complete': bool(background.get('base_done'))}
    progress = read(work / 'render_progress.json')
    if progress:
        result['render'] = progress
    render = read(work / 'render/cache/render.json')
    if render:
        result['render_chunks'] = {key: len(render[key]) if isinstance(render[key], (dict, list)) else render[key]
                                   for key in ('done', 'chunks', 'completed') if key in render}
    if (work / 'delivery.json').is_file():
        result['delivery'] = read(work / 'delivery.json')
    if (work / 'produce.log').is_file():
        with (work / 'produce.log').open('rb') as stream:
            stream.seek(0, 2)
            stream.seek(max(0, stream.tell() - 16384))
            lines = [line for line in stream.read().decode('utf-8', errors='replace').splitlines()
                     if line and not line.startswith('{')]
        result['render_log_tail'] = lines[-2:]
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('run_id')
    parser.add_argument('--wait', type=float, default=0)
    args = parser.parse_args()
    time.sleep(max(0, min(args.wait, 50)))
    print(json.dumps(snapshot(args.run_id), ensure_ascii=True))
