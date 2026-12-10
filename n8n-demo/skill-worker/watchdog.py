"""Keeps the two production services alive: skill worker (9281) and progress/queue gateway (9282).

Listens on 9280. It checks every few seconds, and n8n calls POST /ensure before each video.
A service is started only when nothing is listening on its port, so a busy one is never doubled.
"""
import json
import os
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PORT = 9280
SERVICES = ((9281, 'server.py', 'server'), (9282, 'progress_server.py', 'progress-server'))
CHECK_SECONDS = 15
START_SECONDS = 20
LOCK = threading.Lock()


def listening(port):
    with socket.socket() as probe:
        probe.settimeout(2)
        return probe.connect_ex(('127.0.0.1', port)) == 0


def environment():
    """Services need the Gemini key from the user's environment even if this process was started without it."""
    env = {**os.environ, 'PYTHONIOENCODING': 'utf-8'}
    if os.name != 'nt':
        return env
    import winreg

    def user_value(name):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment') as key:
                return os.path.expandvars(winreg.QueryValueEx(key, name)[0])
        except OSError:
            return ''

    if not env.get('GEMINI_API_KEY') and user_value('GEMINI_API_KEY'):
        env['GEMINI_API_KEY'] = user_value('GEMINI_API_KEY')
    # The AI command line tools are found on the user's PATH.
    current = env.get('PATH', env.get('Path', '')).split(os.pathsep)
    missing = [p for p in user_value('Path').split(os.pathsep) if p and p not in current]
    env.pop('Path', None)
    env['PATH'] = os.pathsep.join([*current, *missing])
    return env


def start(script, log_name):
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
    with open(ROOT / f'{log_name}.log', 'ab') as out, open(ROOT / f'{log_name}-error.log', 'ab') as err:
        return subprocess.Popen([sys.executable, '-u', str(ROOT / script)], cwd=ROOT, env=environment(),
                                stdin=subprocess.DEVNULL, stdout=out, stderr=err, creationflags=flags)


def ensure():
    """Start whatever is down and wait for it. Returns {'ok': bool, 'services': {port: state}}."""
    with LOCK:
        states = {}
        for port, script, log_name in SERVICES:
            if listening(port):
                states[port] = 'running'
                continue
            process = start(script, log_name)
            deadline = time.time() + START_SECONDS
            while time.time() < deadline and process.poll() is None and not listening(port):
                time.sleep(0.5)
            states[port] = 'restarted' if listening(port) else f'failed, see {log_name}-error.log'
            print(time.strftime('%F %T'), script, states[port], flush=True)
        return {'ok': not any(s.startswith('failed') for s in states.values()), 'services': states}


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, value):
        payload = json.dumps(value).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.path != '/health':
            return self.reply(404, {'error': 'unknown route'})
        self.reply(200, {'service': 'youtube-watchdog', 'status': 'ok'})

    def do_POST(self):
        # Local callers only: a browser page sends Origin, n8n and the start scripts do not.
        if self.path != '/ensure' or self.headers.get('Origin') or \
                self.headers.get('Host') not in (f'127.0.0.1:{PORT}', f'localhost:{PORT}'):
            return self.reply(404, {'error': 'unknown route'})
        self.reply(200, ensure())

    def log_message(self, *args):
        pass


def watch():
    while True:
        try:
            ensure()
        except Exception as exc:
            print(time.strftime('%F %T'), 'watch error', exc, flush=True)
        time.sleep(CHECK_SECONDS)


class Server(ThreadingHTTPServer):
    allow_reuse_address = False  # on Windows reuse would let a second watchdog bind the same port


if __name__ == '__main__':
    if listening(PORT):
        sys.exit(0)  # already running
    server = Server(('127.0.0.1', PORT), Handler)
    threading.Thread(target=watch, daemon=True).start()
    server.serve_forever()
