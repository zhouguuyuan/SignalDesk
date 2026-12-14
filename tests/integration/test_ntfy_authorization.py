"""Real PostgreSQL and local HTTP notifications; no messages to team devices and no inference calls."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading

from fastapi import HTTPException
from sqlalchemy import select, func
from backend.api.main import app, claim_event
from fastapi.testclient import TestClient
from backend.api.auth import passwords
from backend.db import db_session
from backend.jobs import queue
from backend.models import Event, Job, User, ModelCall
from backend.settings import get_settings
from backend.worker import run_one


@contextmanager
def receiver():
    messages = []
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            messages.append(payload)
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({'id': 'isolated-receipt', 'topic': payload['topic']}).encode())
        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}/isolated-test', messages
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def users():
    with db_session() as session:
        members = [User(username=f'fixture-editor-{i}', password_hash=passwords.hash('fixture-only-password'), role='editor') for i in range(3)]
        session.add_all(members)
        session.flush()
        return [member.id for member in members]


def test_notify_view_then_three_member_claim(postgres, monkeypatch):
    members = users()
    with receiver() as (url, messages):
        monkeypatch.setenv('SIGNALDESK_NTFY_URL', url)
        monkeypatch.setenv('SIGNALDESK_NTFY_TOKEN', 'fixture-token')
        monkeypatch.setenv('SIGNALDESK_PUBLIC_URL', 'http://127.0.0.1:3100')
        monkeypatch.setenv('SIGNALDESK_NTFY_ALLOW_LOCAL_LINKS', 'true')
        monkeypatch.setenv('SIGNALDESK_NOTIFICATION_CHANNEL', 'ntfy')
        get_settings.cache_clear()
        with db_session() as session:
            event = Event(title='OpenAI introduces GPT-7', summary='Synthetic test fixture, not real news', score=90, score_coverage=.75, credibility='official')
            session.add(event)
            session.flush()
            eid = event.id
            first = queue.enqueue(session, 'notify', {'revision': 1}, f'notify:{eid}:1', eid)
            assert queue.enqueue(session, 'notify', {'revision': 1}, f'notify:{eid}:1', eid).id == first.id
        asyncio.run(run_one(queue.claim('isolated-worker')))
        assert len(messages) == 1 and all(action['action'] == 'view' for action in messages[0]['actions'])
        with db_session() as session:
            assert session.get(Event, eid).status == 'notified'
            assert session.scalar(select(func.count()).select_from(Job).where(Job.kind == 'research')) == 0
        client = TestClient(app)
        assert client.get(f'/api/events/{eid}').status_code == 401
        login = client.post('/api/auth/login', json={'username': 'fixture-editor-0', 'password': 'fixture-only-password'})
        assert login.status_code == 200
        assert client.get(f'/api/events/{eid}').status_code == 200
        assert client.post(f'/api/events/{eid}/claim').status_code == 403
        with db_session() as session:
            assert session.scalar(select(func.count()).select_from(Job).where(Job.kind == 'research')) == 0
        def confirm(uid):
            try:
                with db_session() as session:
                    return claim_event(session, eid, uid)
            except HTTPException as error:
                return error.status_code
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(confirm, members))
        assert sum(isinstance(item, dict) for item in results) == 1
        assert results.count(409) == 2
        with db_session() as session:
            event = session.get(Event, eid)
            repeated = claim_event(session, eid, event.owner_id)
            assert repeated['job_id'] == next(item['job_id'] for item in results if isinstance(item, dict))
            assert session.scalar(select(func.count()).select_from(Job).where(Job.kind == 'research')) == 1


def test_unclaimed_research_cannot_consume_models(postgres):
    with db_session() as session:
        event = Event(title='Synthetic unauthorized event, not real news')
        session.add(event)
        session.flush()
        job = queue.enqueue(session, 'research', {'event_revision': 1}, f'guard:{event.id}', event.id)
        jid = job.id
    asyncio.run(run_one(queue.claim('isolated-worker')))
    with db_session() as session:
        assert session.get(Job, jid).status == 'blocked'
        assert session.scalar(select(func.count()).select_from(ModelCall)) == 0
