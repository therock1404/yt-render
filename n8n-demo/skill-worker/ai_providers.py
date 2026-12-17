"""One agent runner for every AI stage, with configurable providers (Codex, Claude Code, Gemini CLI).

Config: ai_providers.json beside this file (copy ai_providers.example.json). API keys are never
stored there: each provider names the environment variable that holds its key. When a provider is
not installed, has no credentials, or reports a usage/quota limit, the next provider in the chain
is tried. Substantive failures (blocked task, budget exceeded) do not fall through, so one bad
task does not spend money on every provider.
"""
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / 'ai_providers.json'
HIDDEN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

DEFAULTS = {
    'order': ['codex'],
    'stages': {},
    'providers': {
        'codex': {'enabled': True, 'command': 'codex.exe', 'model': 'gpt-6-sol', 'auth': 'login', 'api_key_env': 'CODEX_API_KEY',
                  'search': ['~/.codex/.sandbox-bin/codex.exe']},
        'claude': {'enabled': False, 'command': 'claude', 'model': 'claude-sonnet-5-5', 'auth': 'api_key', 'api_key_env': 'ANTHROPIC_API_KEY'},
        'gemini': {'enabled': False, 'command': 'gemini', 'model': 'gemini-2.5-pro', 'auth': 'api_key', 'api_key_env': 'GEMINI_API_KEY'},
    },
}
UNAVAILABLE = re.compile(r"usage limit|rate.?limit|quota|insufficient_quota|resource_exhausted|credit balance is too low|"
                         r"\b429\b|overloaded|not logged in|please run /login|invalid api key|invalid x-api-key|"
                         r"authentication|unauthorized|\b401\b|api key not valid|permission_denied", re.IGNORECASE)


# Server-side overload (Gemini 503 "high demand"): the CLI retries silently until our time cap,
# so the monitor stops early and the next model/provider runs without spending an attempt.
OVERLOADED = re.compile(r"failed with status 503|high demand|model is overloaded", re.IGNORECASE)
OVERLOAD_STRIKES = 2
OVERLOAD_RETRY_SECONDS = (120, 240, 300)  # waits between full rounds when every model returns 503


CHOICES = {'Gemini': 'gemini', 'Claude CLI': 'claude', 'Codex CLI': 'codex'}
PRIORITY = ('gemini', 'claude', 'codex')  # fixed fallback order when several are chosen


def choose(labels):
    """Form labels -> provider names in the fixed Gemini -> Claude -> Codex order; None when nothing chosen."""
    if labels in (None, '', []):
        return None
    if isinstance(labels, str):
        labels = [labels]
    picked = {CHOICES[label] for label in labels if label in CHOICES}
    if not picked:
        raise ValueError('Lựa chọn AI không hợp lệ')
    return [name for name in PRIORITY if name in picked]


class ProviderUnavailable(RuntimeError):
    pass


def load_config():
    config = json.loads(json.dumps(DEFAULTS))
    if CONFIG.is_file():
        user = json.loads(CONFIG.read_text(encoding='utf-8-sig'))
        config['order'] = user.get('order', config['order'])
        config['stages'] = user.get('stages', {})
        for name, values in user.get('providers', {}).items():
            config['providers'].setdefault(name, {}).update(values)
    return config


def chain(stage, config=None):
    """Providers to try for a stage: a stage override (exact name or prefix like 'brand-qc') wins over order."""
    config = config or load_config()
    order = config['order']
    for key, value in config.get('stages', {}).items():
        if stage == key or stage.startswith(key + '-'):
            order = value
            break
    return [name for name in order if config['providers'].get(name, {}).get('enabled')]


def executable(spec):
    found = shutil.which(spec['command'])
    if found:
        return found
    for candidate in spec.get('search', []):
        path = Path(os.path.expanduser(candidate))
        if path.is_file():
            return str(path)
    return None


def environment(name, spec):
    env = {**os.environ, 'PYTHONIOENCODING': 'utf-8', 'QT_QPA_PLATFORM': 'offscreen'}
    if spec.get('auth') == 'api_key':
        key = os.environ.get(spec['api_key_env'], '')
        if not key:
            raise ProviderUnavailable(f'{name}: biến môi trường {spec["api_key_env"]} chưa có API key')
        if name == 'codex':
            env['CODEX_API_KEY'] = env['OPENAI_API_KEY'] = key
        elif name == 'gemini':
            env['GEMINI_API_KEY'] = key
        else:
            env['ANTHROPIC_API_KEY'] = key
    elif name == 'claude':
        env.pop('ANTHROPIC_API_KEY', None)  # login: use the Claude Pro/Max sign-in, never bill an API key
    return env


WEB_STAGES = {'stock_search'}  # stages that need live web search (Gemini has google_web_search built in)


def command(name, spec, exe, cwd, schema, answer, thinking):
    model = spec.get('model')
    if name == 'codex':
        readonly = spec.get('codex_only', False)
        args = [exe, 'exec', '--ignore-user-config', '--skip-git-repo-check', '--ephemeral',
                '--sandbox', 'read-only' if readonly else 'danger-full-access', '-c', 'approval_policy="never"',
                '-c', 'web_search="disabled"' if readonly else 'web_search="live"',
                '-C', str(cwd), '--json', '--output-schema', str(schema), '--output-last-message', str(answer)]
        if readonly and spec.get('image'):
            args += ['--image', str(spec['image'])]
        if model:
            args += ['--model', model]
        return args + ['-c', f'model_reasoning_effort="{thinking}"', '-']
    if name == 'claude':
        # No tools (both stages are tool-free) and a validated --json-schema: the CLI returns structured_output,
        # so a stray quote in long Vietnamese text can no longer break the answer.
        args = [exe, '-p', '--output-format', 'stream-json', '--verbose', '--dangerously-skip-permissions',
                '--add-dir', str(cwd), '--tools', spec.get('tools', ''),
                '--json-schema', json.dumps(json.loads(Path(schema).read_text(encoding='utf-8')), ensure_ascii=False)]
        return args + (['--model', model] if model else [])
    if name == 'gemini':
        # -p forces headless mode; its text is appended to the prompt sent on stdin.
        # --skip-trust: headless runs in an untrusted folder are refused otherwise (exit 55).
        args = [exe, '-p', 'Follow the instructions above.', '--output-format', 'stream-json', '--yolo', '--skip-trust',
                '--include-directories', str(cwd)]
        return args + (['-m', model] if model else [])
    raise ProviderUnavailable(f'{name}: provider chưa được hỗ trợ')


def answer_suffix(schema):
    return ('\nFINAL ANSWER FORMAT: when finished, your last message must be ONLY one JSON object matching this schema, '
            'with no prose or code fence: ' + Path(schema).read_text(encoding='utf-8') + '\n')


def normalize(name, raw):
    """Map one provider stream event to Codex-style events used by the budget monitors."""
    kind = raw.get('type')
    if name == 'codex':
        return [raw]
    out = []
    if name == 'claude':
        if kind == 'assistant':
            for part in raw.get('message', {}).get('content', []) or []:
                if part.get('type') == 'tool_use':
                    out.append({'type': 'item.started', 'item': {'type': 'command_execution', 'id': part.get('id')}})
        elif kind == 'user':
            for part in raw.get('message', {}).get('content', []) or []:
                if isinstance(part, dict) and part.get('type') == 'tool_result':
                    out.append({'type': 'item.completed', 'item': {'type': 'command_execution', 'id': part.get('tool_use_id')}})
        elif kind == 'result':
            usage = raw.get('usage', {}) or {}
            cached = usage.get('cache_read_input_tokens', 0)
            event = {'type': 'turn.completed' if not raw.get('is_error') else 'turn.failed', 'result': (json.dumps(raw['structured_output'], ensure_ascii=False)
                                if isinstance(raw.get('structured_output'), dict) else raw.get('result', '')),
                     'usage': {'input_tokens': usage.get('input_tokens', 0) + cached + usage.get('cache_creation_input_tokens', 0),
                               'cached_input_tokens': cached, 'output_tokens': usage.get('output_tokens', 0)}}
            out.append(event)
    elif name == 'gemini':
        if kind == 'tool_use':
            out.append({'type': 'item.started', 'item': {'type': 'command_execution', 'id': raw.get('tool_id')}})
        elif kind == 'tool_result':
            out.append({'type': 'item.completed', 'item': {'type': 'command_execution', 'id': raw.get('tool_id')}})
        elif kind == 'message' and raw.get('role') == 'assistant':
            out.append({'type': 'agent_text', 'text': raw.get('content', ''), 'delta': raw.get('delta', False)})
        elif kind == 'result':
            stats = raw.get('stats', {}) or {}
            ok = raw.get('status', 'success') == 'success'
            out.append({'type': 'turn.completed' if ok else 'turn.failed', 'result': raw.get('response', ''),
                        'usage': {'input_tokens': stats.get('input_tokens', stats.get('total_input_tokens', 0)),
                                  'cached_input_tokens': stats.get('cached', stats.get('cached_tokens', 0)),
                                  'output_tokens': stats.get('output_tokens', stats.get('total_output_tokens', 0))}})
    return out


def final_json(text):
    """Last top-level JSON object in a text answer."""
    text = re.sub(r'```(?:json)?', '', text or '')
    decoder, found, index = json.JSONDecoder(), None, 0
    while True:
        start = text.find('{', index)
        if start < 0:
            return found
        try:
            value, end = decoder.raw_decode(text[start:])
            if isinstance(value, dict) and 'status' in value:
                found = value
            index = start + end
        except ValueError:
            index = start + 1


def write_answer(name, events, answer):
    if name == 'codex':
        return
    done = [e for e in events if e.get('type') == 'turn.completed']
    text = done[-1].get('result', '') if done else ''
    if not text:
        text = ''.join(e.get('text', '') for e in events if e.get('type') == 'agent_text')
    value = final_json(text)
    if value:
        Path(answer).write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')


def run_agent(stage, prompt, *, cwd, schema, answer, log, thinking, ai_seconds, tool_calls,
              command_seconds=7200, on_start=lambda pid: None, on_provider=lambda name: None, order=None,
              image=None, codex_only=False):
    """Run the stage on the first available provider. Returns a result dict for the caller's ledger.

    Raises ProviderUnavailable only when every provider in the chain was unavailable.
    """
    config, skipped = load_config(), []
    if codex_only:
        order = ['codex']
    names = [n for n in order if n in config['providers']] if order else chain(stage, config)
    if not names:
        raise ProviderUnavailable('Chưa bật AI provider nào trong ai_providers.json')
    candidates = []
    for name in names:
        base = config['providers'][name]
        for model in [base.get('model')] + list(base.get('fallback_models', [])):
            extra = {'tools': 'WebSearch,WebFetch'} if stage in WEB_STAGES and name == 'claude' else {}
            candidates.append((name, {**base, 'model': model, **extra}))
    delays = list(config.get('overload_retry_seconds', OVERLOAD_RETRY_SECONDS))
    for attempt in range(len(delays) + 1):
        overloaded_all, tried, quota_hits = 0, 0, 0
        for name, spec in candidates:
            if spec.get('quota_only') and not order and not (overloaded_all or quota_hits):
                continue  # backup (e.g. Claude): only after earlier providers were overloaded (503) or out of quota
            label = f"{name}:{spec.get('model')}" if spec.get('fallback_models') else name
            try:
                exe = executable(spec)
                if not exe:
                    raise ProviderUnavailable(f'{name}: không tìm thấy lệnh {spec["command"]}')
                env = environment(name, spec)
                args = command(name, dict(spec, codex_only=codex_only, image=image), exe, cwd, schema, answer, thinking)
            except ProviderUnavailable as exc:
                skipped.append(str(exc))
                continue
            tried += 1
            if Path(answer).exists():
                Path(answer).unlink()
            on_provider(name)
            result = _monitor(name, args, env, prompt + ('' if name == 'codex' else answer_suffix(schema)),
                              cwd, log, ai_seconds, tool_calls, command_seconds, on_start)
            result['provider'], result['skipped'] = label, list(skipped)
            if result.get('overloaded'):
                skipped.append(f'{label}: máy chủ quá tải (503) — chuyển model/provider kế tiếp')
                overloaded_all += 1
                continue
            if result['reason']:
                return result  # budget exceeded: substantive, do not spend another provider
            write_answer(name, result.pop('events'), answer)
            if result['completed'] and Path(answer).is_file():
                return result
            tail = '\n'.join(l for l in result['log_tail'].splitlines() if '"rate_limit_event"' not in l or '"status":"allowed"' not in l)
            if UNAVAILABLE.search(tail):  # Claude streams an informational rate_limit_event even when allowed
                skipped.append(f'{label}: hết hạn mức / lỗi xác thực — ' + _first_error(result['log_tail']))
                quota_hits += 1
                continue
            return result
        if not overloaded_all or attempt == len(delays):
            break
        wait = delays[attempt]
        skipped.append(f'đợi {wait}s rồi thử lại lần {attempt + 2} vì mọi model đều quá tải')
        with open(log, 'a', encoding='utf-8') as fh:
            fh.write(f'\n[ai_providers] all models overloaded; retry {attempt + 2} after {wait}s\n')
        time.sleep(wait)
    raise ProviderUnavailable('Không AI provider nào dùng được: ' + ' | '.join(skipped))


def _first_error(tail):
    match = UNAVAILABLE.search(tail)
    if not match:
        return ''
    start = max(0, match.start() - 80)
    return tail[start:match.end() + 120].replace('\n', ' ').strip()


def _monitor(name, args, env, prompt, cwd, log, ai_seconds, tool_calls, command_seconds, on_start):
    started, command_wait, reason, overloaded = time.monotonic(), 0.0, None, False
    events, active = [], set()
    with Path(log).open('a', encoding='utf-8') as output:
        output.write(json.dumps({'type': 'attempt.started', 'provider': name, 'at': time.time()}) + '\n')
        output.flush()
        offset = output.tell()
        proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=output, stderr=output, cwd=str(cwd),
                                text=True, encoding='utf-8', creationflags=HIDDEN, env=env)
        on_start(proc.pid)
        last = started
        proc.stdin.write(prompt)
        proc.stdin.close()
        while True:
            time.sleep(.5)
            tick = time.monotonic()
            if active:
                command_wait += tick - last
            last = tick
            events = []
            with Path(log).open(encoding='utf-8', errors='replace') as reader:
                reader.seek(offset)
                for line in reader:
                    try:
                        events.extend(normalize(name, json.loads(line)))
                    except (ValueError, AttributeError):
                        pass
            active = set()
            for event in events:
                item = event.get('item', {})
                if item.get('type') == 'command_execution':
                    if event['type'] == 'item.started':
                        active.add(item.get('id'))
                    elif event['type'] == 'item.completed':
                        active.discard(item.get('id'))
            completed = any(e.get('type') == 'turn.completed' for e in events)
            if completed:
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'], capture_output=True, creationflags=HIDDEN)
                break
            if proc.poll() is not None:
                break
            calls = sum(e.get('type') == 'item.started' and e.get('item', {}).get('type') in
                        ('command_execution', 'mcp_tool_call', 'web_search') for e in events)
            if calls > tool_calls:
                reason = 'AI còn chạy vượt trần số lần gọi công cụ'
            if tick - started - command_wait > ai_seconds:
                reason = 'AI còn chạy vượt trần thời gian'
            if not any(e.get('type') == 'turn.completed' for e in events):
                with Path(log).open(encoding='utf-8', errors='replace') as reader:
                    reader.seek(offset)
                    if sum(bool(OVERLOADED.search(l)) for l in reader.read().splitlines()) >= OVERLOAD_STRIKES:
                        overloaded = True
                        reason = 'Máy chủ AI quá tải (503)'
            if command_wait > command_seconds:
                reason = 'Tác vụ công cụ cục bộ vượt giới hạn 2 giờ'
            if reason:
                subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'], capture_output=True, creationflags=HIDDEN)
                proc.wait(timeout=10)
                break
    with Path(log).open(encoding='utf-8', errors='replace') as reader:
        reader.seek(offset)
        tail = reader.read()[-32768:]
    done = [e for e in events if e.get('type') == 'turn.completed']
    usage = {key: sum(e.get('usage', {}).get(key, 0) for e in done)
             for key in ('input_tokens', 'cached_input_tokens', 'output_tokens')} if done else {}
    calls = sum(e.get('type') == 'item.started' and e.get('item', {}).get('type') in
                ('command_execution', 'mcp_tool_call', 'web_search') for e in events)
    return {'completed': bool(done), 'overloaded': overloaded and not done, 'usage': usage, 'tool_calls': calls, 'reason': reason,
            'returncode': proc.returncode, 'wall_seconds': round(time.monotonic() - started, 2),
            'command_wait_seconds': round(command_wait, 2), 'log_tail': tail, 'events': events}
