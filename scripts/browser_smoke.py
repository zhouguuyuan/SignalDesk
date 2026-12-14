"""Launch the actual API/frontend against the existing isolated acceptance database and drive a browser; stop only owned child processes on exit.

Usage: .venv/bin/python -m scripts.browser_smoke path/to/state.json
Do not start workers/schedulers, consume additional model quota, or send team notifications.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request

from sqlalchemy import select
from sqlalchemy.engine import make_url


def wait_ready(url: str, process: subprocess.Popen, timeout: float = 60) -> None:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError('The service exited during startup; inspect this run log')
        try:
            with opener.open(url, timeout=2) as response:
                if response.status == 200:
                    return
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        threading.Event().wait(.25)
    raise TimeoutError('The application did not become ready in time; a fixed wait is not startup evidence')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('state', type=Path)
    args = parser.parse_args()
    state_path = args.state.resolve()
    state = json.loads(state_path.read_text(encoding='utf-8'))
    if not state.get('complete') or not re.fullmatch(r'sdsmoke_[a-f0-9]{32}', state.get('schema', '')):
        raise SystemExit('Only isolated acceptance state from a completed actual end-to-end flow is accepted')
    from backend.settings import get_settings, ROOT
    from backend.db import engine, db_session
    from backend.models import Event, User
    base = make_url(get_settings().database_url)
    if base.host not in ('127.0.0.1', 'localhost') or base.port != 55432:
        raise SystemExit('Only the authorized local test database on port 55432 is allowed')
    for port in (8188, 3100):
        with socket.socket() as check:
            try:
                check.bind(('127.0.0.1', port))
            except OSError as error:
                raise SystemExit(f'Port {port} is occupied; services belonging to other sessions will not be stopped') from error
    os.environ.update({
        'SIGNALDESK_DATABASE_URL': base.update_query_dict({'options': f"-csearch_path={state['schema']},public"}).render_as_string(hide_password=False),
        'SIGNALDESK_STORAGE_DIR': str(Path(state['output']) / 'files'),
        'SIGNALDESK_LLM_MODE': 'gateway_plan', 'SIGNALDESK_LLM_BASE_URL': 'http://127.0.0.1:8000/v1',
        'SIGNALDESK_LLM_MODEL': 'gpt6', 'SIGNALDESK_SECURE_COOKIES': 'false',
        'SIGNALDESK_API_URL': 'http://127.0.0.1:8188', 'SIGNALDESK_PUBLIC_URL': 'http://127.0.0.1:3100',
        'NEXT_TELEMETRY_DISABLED': '1',
    })
    get_settings.cache_clear()
    engine.cache_clear()
    with db_session() as session:
        if not session.scalar(select(User).where(User.username == 'smoke-editor-0')):
            raise RuntimeError('The isolated test account is missing; users will not be created in another database')
        event = Event(title='Synthetic mobile confirmation test, not actual news', summary='Tests only that work requires member confirmation; not an actual story.', status='notified')
        session.add(event)
        session.flush()
        state['browser_event_id'] = event.id
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
    output = Path(state['output']) / 'browser'
    output.mkdir(exist_ok=True)
    logs = []
    processes = []
    def stop_signal(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop_signal)
    signal.signal(signal.SIGINT, stop_signal)
    try:
        for name, command, url in [
            ('api', [str(ROOT / '.venv/bin/python'), '-m', 'uvicorn', 'backend.api.main:app', '--host', '127.0.0.1', '--port', '8188'], 'http://127.0.0.1:8188/api/health'),
            ('frontend', ['npm', '--prefix', 'frontend', 'run', 'start', '--', '--hostname', '127.0.0.1', '--port', '3100'], 'http://127.0.0.1:3100/login'),
        ]:
            log = (output / f'{name}.log').open('w')
            logs.append(log)
            process = subprocess.Popen(command, env=os.environ.copy(), cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            processes.append(process)
            wait_ready(url, process)
        env = {**os.environ, 'SIGNALDESK_E2E_EXTERNAL': '1', 'SIGNALDESK_E2E_BASE_URL': 'http://127.0.0.1:3100', 'SIGNALDESK_E2E_STATE': str(state_path)}
        subprocess.run(['npm', '--prefix', 'frontend', 'run', 'test:e2e', '--', 'real-flow.spec.ts', '--project=chromium', '--output', str(output / 'playwright')], env=env, cwd=ROOT, check=True, timeout=180)
        state['stages']['browser'] = 'Actual API/Next/Chromium mobile layout, sign-in return, confirmation/claiming, and bundle download passed without API interception'
        state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps({'browser': 'passed', 'screenshots': str(output), 'services': 'Owned child processes stop afterward; gateway unchanged'}, ensure_ascii=False))
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
        for process in processes:
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
        for log in logs:
            log.close()
        engine().dispose()


if __name__ == '__main__':
    main()
