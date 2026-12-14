"""Isolated acceptance for actual free sources, the existing gateway, a worker, and slides; never sends team notifications.

Usage: .venv/bin/python -m scripts.smoke_pipeline --real-model --output storage/acceptance
Create a dedicated schema only in the authorized local test database on port 55432; retain artifacts and nonsensitive state for later browser acceptance.
"""
from __future__ import annotations

import argparse
import asyncio
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import threading
from uuid import uuid4
import zipfile

from sqlalchemy import create_engine, select, func, text
from sqlalchemy.engine import make_url


@contextmanager
def isolated_ntfy():
    messages = []
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            messages.append(payload)
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({'id': uuid4().hex, 'topic': payload['topic']}).encode())
        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}/isolated-smoke', messages
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


async def execute(args):
    from backend.settings import get_settings
    from backend.db import db_session, engine
    from backend.models import Base, Source, Event, Article, EventArticle, User, Job, Artifact, ModelCall
    from backend.events.service import seed_sources, collect_and_ingest
    from backend.jobs import queue
    from backend.worker import run_one
    from backend.api.auth import passwords
    from backend.api.main import app
    from fastapi.testclient import TestClient
    from backend.llm.client import complete_json

    base_url = get_settings().database_url
    parsed = make_url(base_url)
    if parsed.host not in ('127.0.0.1', 'localhost') or parsed.port != 55432:
        raise RuntimeError('Only the authorized local test database on port 55432 is allowed')
    if args.resume:
        state_path = args.resume.resolve()
        state = json.loads(state_path.read_text(encoding='utf-8'))
        schema = state['schema']
        if not schema.startswith('sdsmoke_') or len(schema) != 40 or any(c not in '0123456789abcdef' for c in schema[8:]):
            raise RuntimeError('Refusing to resume a schema outside this script-owned isolation')
        output = state_path.parent
        if str(output) != state['output']:
            raise RuntimeError('Resume directory does not match the saved state')
        state.pop('failure', None)
    else:
        schema = 'sdsmoke_' + uuid4().hex
        output = args.output.resolve() / schema
        output.mkdir(parents=True, exist_ok=False)
        state = {'schema': schema, 'output': str(output), 'real_model': True, 'notification': 'Local HTTP receiver only, not phone delivery', 'stages': {}}
        state_path = output / 'state.json'
    def checkpoint():
        state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps({'checkpoint': list(state['stages']), 'state': str(state_path)}, ensure_ascii=False), flush=True)
    admin = create_engine(base_url, connect_args={'connect_timeout': 3})
    with admin.begin() as conn:
        if conn.execute(text("SELECT extversion FROM pg_extension WHERE extname='vector'")).scalar_one_or_none() is None:
            raise RuntimeError('The existing test database lacks pgvector; extensions will not be installed without authorization')
        if not args.resume:
            conn.execute(text(f'CREATE SCHEMA {schema}'))
    test_url = parsed.update_query_dict({'options': f'-csearch_path={schema},public'})
    os.environ.update({
        'SIGNALDESK_DATABASE_URL': test_url.render_as_string(hide_password=False),
        'SIGNALDESK_STORAGE_DIR': str(output / 'files'),
        'SIGNALDESK_LLM_MODE': 'gateway_plan', 'SIGNALDESK_LLM_BASE_URL': 'http://127.0.0.1:8000/v1',
        'SIGNALDESK_LLM_MODEL': 'gpt6', 'SIGNALDESK_LLM_MAX_OUTPUT_TOKENS': '256',
        'SIGNALDESK_LLM_TIMEOUT_SECONDS': '180', 'SIGNALDESK_NTFY_ALLOW_LOCAL_LINKS': 'true',
        'SIGNALDESK_NOTIFICATION_CHANNEL': 'ntfy', 'SIGNALDESK_PUBLIC_URL': 'http://127.0.0.1:3100',
        'SIGNALDESK_SECURE_COOKIES': 'false', 'SIGNALDESK_NTFY_TOKEN': 'isolated-fixture-token',
    })
    get_settings.cache_clear()
    engine.cache_clear()
    try:
        with engine().begin() as conn:
            assert conn.execute(text('SELECT current_schema()')).scalar_one() == schema
            if not args.resume:
                Base.metadata.create_all(conn, checkfirst=False)
        state['stages']['database'] = 'Actual PostgreSQL/pgvector with a dedicated schema created'
        checkpoint()
        if 'gateway' not in state['stages']:
            probe = await complete_json('smoke_probe', 'Return only the JSON object {"ok": true}; do not use tools.', {'purpose': 'public information production connectivity test'})
            if probe.get('ok') is not True:
                raise RuntimeError('The small gateway request did not return the expected JSON')
            state['stages']['gateway'] = 'Live gateway inference returned expected JSON; non-PAYG candidates were preflighted before every call'
        os.environ['SIGNALDESK_LLM_MAX_OUTPUT_TOKENS'] = '6000'
        get_settings.cache_clear()
        checkpoint()
        seed_sources()
        wanted = ['openai-news', 'hackernews-ai', 'ithome']
        with db_session() as session:
            for source in session.scalars(select(Source)).all():
                source.enabled = source.id in wanted
                source.options = {**source.options, 'limit': 1, 'semantic_clustering': False, 'semantic_scoring': False}
        source_results = state.get('sources', []) if 'collection' in state['stages'] else []
        for source_id in ([] if 'collection' in state['stages'] else wanted):
            try:
                source_results.append(await collect_and_ingest(source_id))
            except Exception as error:
                source_results.append({'source_id': source_id, 'status': 'failed', 'error_type': type(error).__name__, 'error': str(error)[:300]})
        state['sources'] = source_results
        with db_session() as session:
            selected = session.execute(select(Event, Article).join(EventArticle, EventArticle.event_id == Event.id)
                .join(Article, Article.id == EventArticle.article_id).join(Source, Source.id == Article.source_id)
                .where(Source.official.is_(True)).limit(1)).first()
            if not selected:
                raise RuntimeError('No actual official-source event is available; fixtures will not be presented as actual collection')
            event, article = selected
            eid = event.id
            state.update(event_id=eid, event_title=event.title, source_url=article.url)
            for i in range(3):
                if not session.scalar(select(User).where(User.username == f'smoke-editor-{i}')):
                    session.add(User(username=f'smoke-editor-{i}', password_hash=passwords.hash('isolated-smoke-not-production'), role='editor'))
            if 'notification' not in state['stages']:
                # Actual news may not meet notification thresholds. Explicitly observe and preview notifications here without changing scores or claiming automatic selection.
                event.status = 'observing'
                queue.enqueue(session, 'notify', {'revision': event.revision}, f'smoke-preview:{eid}:{event.revision}', eid)
            session.flush()
        state['stages']['collection'] = 'Bounded collection from actual official, community, and domestic sources; individual source failures recorded separately'
        checkpoint()
        with isolated_ntfy() as (url, messages):
            os.environ['SIGNALDESK_NTFY_URL'] = url
            get_settings.cache_clear()
            for _ in range(0 if 'notification' in state['stages'] else 10):
                task = queue.claim('smoke-notify')
                if task is None:
                    break
                if task['kind'] != 'notify':
                    raise RuntimeError('A non-notification task appeared before confirmation')
                await run_one(task)
            if 'notification' not in state['stages']:
                with db_session() as session:
                    assert session.scalar(select(func.count()).select_from(Job).where(Job.kind == 'research')) == 0
                    assert session.get(Event, eid).status == 'notified'
                if not messages:
                    raise RuntimeError('The isolated notification receiver did not receive a message')
                state['stages']['notification'] = {'received': len(messages), 'trigger': 'Explicit isolated notification acceptance, without claiming an actual score met the threshold', 'all_view_actions': all(action['action'] == 'view' for message in messages for action in message['actions'])}
        client = TestClient(app)
        assert client.get(f'/api/events/{eid}').status_code == 401
        login = client.post('/api/auth/login', json={'username': 'smoke-editor-0', 'password': 'isolated-smoke-not-production'})
        assert login.status_code == 200, login.status_code
        csrf = {'X-CSRF-Token': login.json()['csrf_token']}
        assert client.get(f'/api/events/{eid}').status_code == 200
        assert client.post(f'/api/events/{eid}/claim').status_code == 403
        first = client.post(f'/api/events/{eid}/claim', headers=csrf)
        assert first.status_code == 200, first.text
        repeated = client.post(f'/api/events/{eid}/claim', headers=csrf)
        assert first.json()['job_id'] == repeated.json()['job_id']
        state['stages']['confirmation'] = 'Actual API sign-in, CSRF, and duplicate confirmation passed; three-member concurrency has separate integration tests'
        checkpoint()
        if args.resume:
            with db_session() as session:
                recoverable = session.scalars(select(Job).where(Job.event_id == eid, Job.kind.in_(['research', 'plan', 'render']), Job.status.in_(['failed', 'blocked']))).all()
            for job in recoverable:
                response = client.post(f'/api/jobs/{job.id}/retry', headers=csrf)
                assert response.status_code == 200, response.text
        for _ in range(6):
            task = queue.claim('smoke-production')
            if task is None:
                break
            await run_one(task)
            with db_session() as session:
                result = session.get(Job, task['id'])
                state['stages'][task['kind']] = {'status': result.status, 'result': result.result, 'error': result.error}
                checkpoint()
                if result.status != 'succeeded':
                    raise RuntimeError(f"{task['kind']} incomplete: {result.status}; {result.error}")
        detail = client.get(f'/api/events/{eid}').json()
        if detail['event']['status'] != 'ready':
            raise RuntimeError('The event did not reach ready-to-record state')
        bundle = next(item for item in detail['artifacts'] if item['kind'] == 'bundle' and not item['stale'])
        downloaded = client.get(f"/api/artifacts/{bundle['id']}/download")
        assert downloaded.status_code == 200
        with db_session() as session:
            path = Path(session.get(Artifact, bundle['id']).path)
            calls = session.scalars(select(ModelCall).order_by(ModelCall.created_at)).all()
            state['model_calls'] = [{key: getattr(call, key) for key in ('billing_mode', 'requested_model', 'provider', 'model', 'task', 'input_tokens', 'output_tokens', 'estimated_cost', 'elapsed_seconds', 'status')} for call in calls]
        with zipfile.ZipFile(path) as archive:
            assert archive.testzip() is None
            names = set(archive.namelist())
            for required in ['presentation/landscape.pptx', 'presentation/portrait.pptx', 'script/60s.md', 'script/90s.md', 'script/5min.md', 'variants/60s/presentation/landscape.pptx', 'variants/5min/presentation/portrait.pptx', 'sources.md']:
                assert required in names, required
        publication = client.post('/api/publications', headers=csrf, json={
            'event_id': eid, 'platform': 'isolated-test-not-published', 'title': detail['event']['title'],
            'external_id': 'smoke-only', 'published_at': '2026-11-27T00:00:00Z', 'duration_seconds': 90, 'production_minutes': 20,
        })
        assert publication.status_code == 200, publication.text
        repeated_pub = client.post('/api/publications', headers=csrf, json={
            'event_id': eid, 'platform': 'isolated-test-not-published', 'title': detail['event']['title'],
            'external_id': 'smoke-only', 'published_at': '2026-11-27T00:00:00Z', 'duration_seconds': 90, 'production_minutes': 20,
        })
        assert repeated_pub.json()['id'] == publication.json()['id']
        pid = publication.json()['id']
        metric = client.post(f'/api/publications/{pid}/metrics', headers=csrf, json={'window': '24h', 'views': 100, 'recorded_at': '2026-11-27T01:00:00Z'})
        assert metric.status_code == 200
        assert client.post(f'/api/publications/{pid}/metrics', headers=csrf, json={'window': '24h', 'views': 100, 'recorded_at': '2026-11-27T01:00:00Z'}).json()['id'] == metric.json()['id']
        later = client.post(f'/api/publications/{pid}/metrics', headers=csrf, json={'window': '24h', 'views': 101, 'recorded_at': '2026-11-27T02:00:00Z'})
        assert later.status_code == 200 and later.json()['id'] != metric.json()['id']
        assert client.get('/api/analytics').status_code == 200
        state.update(bundle=str(path), project_id=detail['project']['id'], bundle_id=bundle['id'], complete=True)
        state['stages']['feedback'] = 'Isolated publication records and metrics only, not actual video publication or views; duplicate submissions are idempotent and later observations retained'
        checkpoint()
        return state
    except BaseException as error:
        state['failure'] = {'type': type(error).__name__, 'message': str(error)[:1500]}
        checkpoint()
        raise
    finally:
        engine().dispose()
        admin.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--real-model', action='store_true', help='Explicitly use authorized existing non-PAYG gateway quota')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--resume', type=Path, help='Resume script-owned state.json without creating another schema')
    args = parser.parse_args()
    if not args.real_model:
        parser.error('This script does not fabricate model results; execution requires explicit --real-model')
    asyncio.run(execute(args))


if __name__ == '__main__':
    main()
