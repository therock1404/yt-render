"""Bounded CLI supervision; completed output always precedes budget checks."""
import json
import os
import subprocess
import time

from ai_providers import ProviderUnavailable, run_agent, UNAVAILABLE
from pathlib import Path

POLICIES = {
    # Package edits the attached portrait with Codex's built-in image tool.
    'analyze': {'thinking': 'low', 'ai_seconds': 300, 'tool_calls': 2},
    'package': {'thinking': 'low', 'ai_seconds': 600, 'tool_calls': 1},
    # Pexels page discovery with web search when the channel stock runs short.
    'stock_search': {'thinking': 'low', 'ai_seconds': 600, 'tool_calls': 90},
    # Legacy agentic stages, kept for resuming older runs.
    'footage': {'thinking': 'low', 'ai_seconds': 480, 'tool_calls': 44},
    'produce': {'thinking': 'low', 'ai_seconds': 300, 'tool_calls': 12},
    'qc': {'thinking': 'low', 'ai_seconds': 150, 'tool_calls': 6},  # compact packet review; code checks run first
}
GRANTS = Path(__file__).resolve().parent / 'budget-grants'


def authorized_grant(work, stage, attempts):
    path = GRANTS / (Path(work).name + '-' + stage + '.json')
    if path.is_file():
        grant = json.loads(path.read_text(encoding='utf-8'))
        eligible = stage == 'footage'
        if stage == 'qc' and attempts == 2 and grant.get('kind') == 'verified_media_repair':
            manifest = Path(grant.get('repair_manifest', ''))
            if manifest.is_file():
                repair = json.loads(manifest.read_text(encoding='utf-8'))
                eligible = repair.get('status') == 'verified' and bool(repair.get('audio_packet_hash'))
        if eligible and grant.get('authorized') is True and not grant.get('used') and grant.get('attempt') == attempts + 1:
            return path, grant
    return None, None


def inspect_events(events, policy):
    completed = [e for e in events if e.get('type') == 'turn.completed']
    calls = sum(e.get('type') == 'item.started' and e.get('item', {}).get('type') in
                ('command_execution', 'mcp_tool_call', 'web_search') for e in events)
    usage = {key: sum(e.get('usage', {}).get(key, 0) for e in completed)
             for key in ('input_tokens', 'cached_input_tokens', 'output_tokens')} if completed else {}
    warning = usage.get('input_tokens', 0) - usage.get('cached_input_tokens', 0) > 40000 or usage.get('output_tokens', 0) > 6000
    return {'completed': bool(completed), 'tool_calls': calls, 'usage': usage,
            'usage_warning': warning, 'tool_limit_exceeded': calls > policy['tool_calls']}


def save(path, value):
    from media import write
    write(path, value)


def reconcile_legacy_unavailable(ledger, log):
    """Apply the new no-attempt-on-quota rule to old, tool-free failures once."""
    if ledger.get('legacy_provider_failures_reconciled'):
        return ledger
    events = []
    if Path(log).is_file():
        for line in Path(log).read_text(encoding='utf-8', errors='replace').splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get('type') == 'attempt.started':
                break
            events.append(event)
    active = any(event.get('type') in ('turn.completed', 'item.started') for event in events)
    unavailable = sum(event.get('type') == 'turn.failed' and bool(UNAVAILABLE.search(json.dumps(event))) for event in events)
    if unavailable and not active:
        credited = min(ledger.get('attempts', 0), unavailable)
        ledger['attempts'] = ledger.get('attempts', 0) - credited
        ledger['legacy_unavailable_attempts_not_counted'] = credited
    ledger['legacy_provider_failures_reconciled'] = True
    return ledger


def _order(work):
    path = Path(work) / 'ai_order.json'
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, list) and value else None


def run_bounded(spec, prompt, stage, work, log, on_start, on_provider=lambda name: None):
    """spec: {'cwd','schema','answer'}. The provider (Codex/Claude/Gemini) comes from ai_providers.json."""
    policy = {**POLICIES[stage], 'attempts': 3 if stage == 'footage' else (11 if stage == 'stock_search' else 2),
              'command_seconds': 7200, 'prompt_chars': 50000}
    ledger_path = Path(work) / (stage + '-budget.json')
    ledger = json.loads(ledger_path.read_text(encoding='utf-8')) if ledger_path.is_file() else {'attempts': 0}
    ledger = reconcile_legacy_unavailable(ledger, log)
    prior_tools = ledger.get('cumulative_tool_calls', ledger.get('tool_calls', 0))
    prior_ai = ledger.get('cumulative_ai_seconds', max(0, ledger.get('wall_seconds', 0) - ledger.get('command_wait_seconds', 0)))
    grant_path, grant = authorized_grant(work, stage, ledger['attempts'])
    if grant:
        policy.update(tool_calls=6 if stage == 'qc' else 12, ai_seconds=150 if stage == 'qc' else 180, attempts=ledger['attempts'] + 1,
                      authorized_extension=True)
    elif stage == 'footage':
        policy['tool_calls'] = max(0, policy['tool_calls'] - prior_tools)
        policy['ai_seconds'] = max(0, policy['ai_seconds'] - prior_ai)
        if policy['tool_calls'] <= 0 or policy['ai_seconds'] <= 0:
            raise RuntimeError('Footage đã hết ngân sách chung; giữ danh sách cảnh còn thiếu')
    if ledger['attempts'] >= policy['attempts']:
        raise RuntimeError(f"Đã đạt trần {policy['attempts']} lượt AI cho công đoạn " + stage)
    if len(prompt) > policy['prompt_chars']:
        raise RuntimeError('Prompt vượt 50.000 ký tự; cần thu gọn context')
    if stage == 'package' and spec.get('image'):
        prompt += '\nOnly use the built-in image generation tool once. No shell, web, file tools or external APIs.\n'
    elif policy['tool_calls'] <= 3:
        prompt += '\nAnswer directly from the data in this prompt in one reply. Do not call tools, read files or search.\n'
    else:
        prompt += '\nBudget: one focused pass and at most one repair. No subagents, dependency installs or alternate Python environments. Do not upgrade or rerun Whisper with a larger model. Use deterministic media helpers for rendering and checks. If blocked, give specific reasons; never lower quality to pass.\n'
        prompt += (f"Remaining shared budget: {policy['tool_calls']} observed tool starts, "
                   f"{policy['ai_seconds']:.0f} AI seconds. Batch reads/searches/writes. "
                   "Reserve the final 2 calls to save artifacts and return JSON. "
                   "Write partial plans and stock requests before the limit; the worker handles downloads and gap checks.\n")
    prior_usage = ledger.get('cumulative_usage', ledger.get('usage', {})).copy()
    attempts_before = ledger['attempts']
    ledger.update(policy=policy, attempts=attempts_before + 1, status='running',
                  completed=False, usage={}, usage_warning=False, tool_calls=0)
    save(ledger_path, ledger)
    if grant:
        save(grant_path, {**grant, 'used': True, 'consumed_at': time.time()})
    try:
        result = run_agent(stage, prompt, cwd=spec['cwd'], schema=spec['schema'], answer=spec['answer'], log=log,
                           thinking=policy['thinking'], ai_seconds=policy['ai_seconds'], tool_calls=policy['tool_calls'],
                           command_seconds=policy['command_seconds'], on_start=on_start, on_provider=on_provider,
                           order=_order(work), codex_only=spec.get('codex_only', False), image=spec.get('image'))
    except ProviderUnavailable as exc:
        # Quota/auth/missing CLI is not a real attempt: keep the attempt for when a provider is back.
        ledger.update(attempts=attempts_before, status='provider_unavailable', reason=str(exc))
        save(ledger_path, ledger)
        raise RuntimeError(str(exc) + '. Dữ liệu đang làm được giữ nguyên; bật provider khác hoặc chờ hạn mức.')
    warning = result['usage'].get('input_tokens', 0) - result['usage'].get('cached_input_tokens', 0) > 40000 or result['usage'].get('output_tokens', 0) > 6000
    reason = result['reason']
    ledger.update(status='budget_exceeded' if reason else 'finished', reason=reason, provider=result['provider'],
                  skipped_providers=result['skipped'], completed=result['completed'], usage=result['usage'],
                  usage_warning=warning, tool_calls=result['tool_calls'], wall_seconds=result['wall_seconds'],
                  command_wait_seconds=result['command_wait_seconds'],
                  token_enforcement='Advisory only; completed output accepted. Local command wait excluded from AI time.')
    ledger.update(cumulative_tool_calls=prior_tools + result['tool_calls'],
                  cumulative_ai_seconds=round(prior_ai + max(0, result['wall_seconds'] - result['command_wait_seconds']), 2))
    ledger['cumulative_usage'] = {key: prior_usage.get(key, 0) + result['usage'].get(key, 0)
                                  for key in ('input_tokens', 'cached_input_tokens', 'output_tokens')}
    save(ledger_path, ledger)
    if reason:
        raise RuntimeError(reason + '; giữ artifact, không tự thử lại')
    if result['returncode'] and not result['completed']:
        raise RuntimeError(f"{result['provider']} exited with code {result['returncode']}; inspect {log}")
