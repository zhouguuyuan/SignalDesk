"""在既有隔离验收库上启动真实 API/前端并驱动浏览器；退出只停止本次子进程。

运行：.venv/bin/python -m scripts.browser_smoke path/to/state.json
不启动 Worker/Scheduler，不消费新模型额度，不向团队外发通知。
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
            raise RuntimeError('服务启动即退出，请检查本次运行日志')
        try:
            with opener.open(url, timeout=2) as response:
                if response.status == 200:
                    return
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        threading.Event().wait(.25)
    raise TimeoutError('应用未在规定时间就绪，不用固定等待伪造启动成功')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('state', type=Path)
    args = parser.parse_args()
    state_path = args.state.resolve()
    state = json.loads(state_path.read_text(encoding='utf-8'))
    if not state.get('complete') or not re.fullmatch(r'sdsmoke_[a-f0-9]{32}', state.get('schema', '')):
        raise SystemExit('只接受已完成真实闭环的隔离验收状态')
    from backend.settings import get_settings, ROOT
    from backend.db import engine, db_session
    from backend.models import Event, User
    base = make_url(get_settings().database_url)
    if base.host not in ('127.0.0.1', 'localhost') or base.port != 55432:
        raise SystemExit('只允许已授权的本机 55432 测试库')
    for port in (8188, 3100):
        with socket.socket() as check:
            try:
                check.bind(('127.0.0.1', port))
            except OSError as error:
                raise SystemExit(f'{port} 已被占用；不会停止其他会话服务') from error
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
            raise RuntimeError('缺少隔离测试账号，不自动在其他库建立用户')
        event = Event(title='手机确认固定测试，非真实新闻', summary='仅验证成员确认才开工，不代表真实选题。', status='notified')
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
        state['stages']['browser'] = '真实 API/Next/Chromium 手机布局、登录回跳、确认认领、素材包下载通过；无 API 拦截'
        state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps({'browser': 'passed', 'screenshots': str(output), 'services': '本次子进程随后停止；网关未修改'}, ensure_ascii=False))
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
