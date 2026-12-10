"""Optional live gpt-6-sol/low planning replay in OS temp; never finalizes.

Reuses an already-reviewed episode plan to measure CLI/context overhead. This
does not certify new search quality or replace editorial QC for a new episode.
"""
import json
import shutil
import tempfile
from pathlib import Path
import sys

from media import read, TOOL
from footage_coverage import prepare_brief, check_plan
from video_ai_budget import run_bounded
import server


def verify(context_path):
    original = read(context_path)
    with tempfile.TemporaryDirectory(prefix='youtube-footage-check-') as directory:
        work = Path(directory)
        context = {**original, 'project': directory, 'work': directory}
        for name in ('content_plan.json', 'scene_plan.json'):
            shutil.copy2(Path(original['work']) / name, work / name)
        brief = prepare_brief(context, server.CHANNELS)
        # This is an overhead replay with an existing reviewed pool, not a new
        # editorial decision; no new external downloads are requested.
        prompt = f'''Technical planning replay, not production approval. Read {brief} once.
The supplied current_scene_plan is from a previously completed and reviewed episode.
Keep its exact scene choices and timing for this replay. Write scene_plan.json from
current_scene_plan and stock_requests.json with an empty clips array to {work}.
Do not search, download, inspect frames, alter other files or redo editorial review.
The host will probe every chosen clip and check full-runtime coverage without AI.
Return JSON status completed with a short message and empty issues. Batch reads/writes.
'''
        answer = work / 'response.json'
        args = [server.CODEX, 'exec', '--ignore-user-config', '--skip-git-repo-check', '--ephemeral',
                '--sandbox', 'danger-full-access', '-c', 'approval_policy="never"', '-C', directory,
                '--json', '--output-schema', str(server.ROOT / 'response-schema.json'),
                '--output-last-message', str(answer)]
        run_bounded(args, prompt, 'footage', work, work / 'footage.log', lambda pid: None)
        if read(answer)['status'] != 'completed':
            raise ValueError(read(answer))
        report = check_plan(context)
        if not report['sufficient']:
            raise ValueError(report)
        ledger = read(work / 'footage-budget.json')
        print(json.dumps({'full_runtime_coverage': True, 'model': ledger['policy']['model'],
                          'thinking': ledger['policy']['thinking'], 'tool_calls': ledger['tool_calls'],
                          'usage': ledger['usage'], 'brief_chars': len(brief.read_text(encoding='utf-8'))}, ensure_ascii=False))


if __name__ == '__main__':
    verify(sys.argv[1])
