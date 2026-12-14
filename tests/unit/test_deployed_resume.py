import io
import json
from types import SimpleNamespace
from zipfile import ZipFile

import httpx
import pytest

from scripts import smoke_deployed_ami as smoke

EVENT = '11111111-1111-1111-1111-111111111111'
PLAN = '22222222-2222-2222-2222-222222222222'


def detail(status='failed', kind='plan', event_id=EVENT):
    return {'event': {'id': EVENT, 'status': 'ready'}, 'project': {'id': 'project'},
            'jobs': [{'id': PLAN, 'kind': kind, 'event_id': event_id,
                      'status': status, 'attempts': 1, 'error': 'Test failure'}],
            'artifacts': [{'id': 'bundle', 'kind': 'bundle', 'stale': False}]}


def bundle_bytes():
    data = io.BytesIO()
    with ZipFile(data, 'w') as archive:
        for name in ('presentation/landscape.pptx', 'presentation/portrait.pptx', 'sources.md'):
            archive.writestr(name, 'Test fixture, not a real artifact')
        for variant in ('60s', '90s', '5min'):
            archive.writestr(f'script/{variant}.md', 'Test script')
        for variant in ('60s', '5min'):
            for ratio in ('landscape', 'portrait'):
                archive.writestr(f'variants/{variant}/presentation/{ratio}.pptx', 'Test PPT')
    return data.getvalue()


@pytest.mark.parametrize('status', ['queued', 'running', 'retry_wait', 'succeeded'])
def test_resume_does_not_retry_active_or_completed_plan(status):
    requests = []

    def handler(request):
        requests.append(request.method)
        return httpx.Response(200, json=detail(status))

    with httpx.Client(base_url='https://example.test', transport=httpx.MockTransport(handler)) as client:
        state = {'event_id': EVENT}
        smoke.resume_plan(client, state, PLAN, {}, lambda: None)
    assert requests == ['GET']
    assert state['resume_checks'][0]['status'] == status


@pytest.mark.parametrize('kind,event_id', [('research', EVENT), ('plan', 'other-event')])
def test_resume_refuses_wrong_kind_or_event(kind, event_id):
    with httpx.Client(base_url='https://example.test', transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=detail(kind=kind, event_id=event_id)))) as client:
        with pytest.raises(RuntimeError, match='plan task for the current event'):
            smoke.resume_plan(client, {'event_id': EVENT}, PLAN, {}, lambda: None)


def test_retry_uses_real_200_contract_and_preserves_prior_attempt():
    def handler(request):
        if request.method == 'GET':
            return httpx.Response(200, json=detail())
        assert request.url.path == f'/api/jobs/{PLAN}/retry'
        assert request.headers['X-CSRF-Token'] == 'test-csrf'
        return httpx.Response(200, json={'id': PLAN, 'status': 'queued', 'attempts': 0})

    state = {'event_id': EVENT}
    with httpx.Client(base_url='https://example.test', transport=httpx.MockTransport(handler)) as client:
        smoke.resume_plan(client, state, PLAN, {'X-CSRF-Token': 'test-csrf'}, lambda: None)
    assert state['retries'][0]['before']['attempts'] == 1
    assert state['retries'][0]['after']['attempts'] == 0
    assert state['retries'][0]['http_status'] == 200


def test_retry_does_not_accept_guessed_202_contract():
    def handler(request):
        return httpx.Response(200, json=detail()) if request.method == 'GET' else httpx.Response(
            202, json={'id': PLAN, 'status': 'queued'})

    with httpx.Client(base_url='https://example.test', transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(RuntimeError, match='HTTP 202'):
            smoke.resume_plan(client, {'event_id': EVENT}, PLAN, {}, lambda: None)


def test_download_resume_preserves_previous_evidence(tmp_path):
    with httpx.Client(base_url='https://example.test', transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=bundle_bytes()))) as client:
        first = smoke.download_bundle(client, detail(), tmp_path)
        second = smoke.download_bundle(client, detail(), tmp_path)
    assert first['download'] != second['download']
    assert first['download_http_status'] == 200
    assert first['zip_integrity'] == second['zip_integrity'] == 'passed'


def test_full_resume_only_logs_in_retries_downloads_and_reads_summary(monkeypatch, tmp_path):
    state_path = tmp_path / 'state.json'
    state_path.write_text(json.dumps({'release': '20261127T130022Z', 'event_id': EVENT,
                                     'claim_job_id': 'existing-research', 'stages': {'collect': 'succeeded'}}))
    monkeypatch.setattr('sys.argv', ['smoke', '--base-url', 'https://example.test',
                                    '--ssh-target', 'root@example.test', '--state', str(state_path),
                                    '--release', '20261127T130022Z', '--snapshot', '/tmp/ami-snapshot.json',
                                    '--resume', '--retry-plan', PLAN])
    monkeypatch.setenv('SIGNALDESK_ACCESS_KEY', 'test-key-not-a-secret')
    posts = []
    retried = False

    def handler(request):
        nonlocal retried
        if request.method == 'POST':
            posts.append(request.url.path)
            if request.url.path == '/api/auth/key':
                assert json.loads(request.content) == {'key': 'test-key-not-a-secret'}
                return httpx.Response(200, json={'csrf_token': 'test-csrf'})
            assert request.url.path == f'/api/jobs/{PLAN}/retry'
            retried = True
            return httpx.Response(200, json={'id': PLAN, 'status': 'queued', 'attempts': 0})
        if request.url.path.endswith('/download'):
            return httpx.Response(200, content=bundle_bytes())
        return httpx.Response(200, json=detail('succeeded' if retried else 'failed'))

    real_client = httpx.Client
    monkeypatch.setattr(smoke.httpx, 'Client', lambda **kwargs: real_client(
        base_url='https://example.test', transport=httpx.MockTransport(handler)))

    def remote_read_only(command, **kwargs):
        assert 'scripts.deployed_sample --env-file /etc/ami/ami.env --snapshot /tmp/ami-snapshot.json summary --event' in command[-1]
        return SimpleNamespace(returncode=0, stdout='{}', stderr='')

    monkeypatch.setattr(smoke.subprocess, 'run', remote_read_only)
    smoke.main()
    saved = json.loads(state_path.read_text())
    assert posts == ['/api/auth/key', f'/api/jobs/{PLAN}/retry']
    assert saved['complete'] is True
    assert saved['stages'] == {'collect': 'succeeded'}
    assert 'source_restore' not in saved
