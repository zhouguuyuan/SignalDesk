import asyncio
from contextlib import contextmanager
from types import SimpleNamespace
import pytest
from backend import worker
from backend.api.main import selection_snapshot
from backend.models import now
from backend.contracts import NotConfigured

@pytest.fixture
def runtime(monkeypatch):
    state={}
    @contextmanager
    def session(): yield object()
    monkeypatch.setattr(worker,'db_session',session)
    monkeypatch.setattr(worker.queue,'lock_attempt',lambda *args:None)
    monkeypatch.setattr(worker.queue,'finish',lambda job,token,result,apply:state.update(status='succeeded',result=result))
    monkeypatch.setattr(worker.queue,'fail',lambda job,token,error,**kw:state.update(status='failed',error=error,**kw))
    monkeypatch.setattr(worker,'get_settings',lambda:SimpleNamespace(job_lease_seconds=120,
        job_timeout_seconds=0.03,llm_api_key='',feishu_app_secret='',tavily_api_key=''))
    return state

async def test_worker_result_and_thread_cleanup(runtime,monkeypatch):
    async def success(task): return {'fixture':True},None,None
    monkeypatch.setattr(worker,'perform',success)
    await worker.run_one({'id':'fixture','kind':'collect','attempt_token':1,'event_id':None})
    assert runtime=={'status':'succeeded','result':{'fixture':True}}

async def test_worker_timeout_has_actionable_failure(runtime,monkeypatch):
    async def slow(task): await asyncio.sleep(1)
    monkeypatch.setattr(worker,'perform',slow)
    await worker.run_one({'id':'fixture','kind':'collect','attempt_token':1,'event_id':None})
    assert runtime['status']=='failed' and 'timed out' in runtime['error']

async def test_worker_missing_config_is_blocked(runtime,monkeypatch):
    async def missing(task): raise NotConfigured('Fixture: model configuration missing')
    monkeypatch.setattr(worker,'perform',missing)
    await worker.run_one({'id':'fixture','kind':'research','attempt_token':1,'event_id':None})
    assert runtime['blocked'] is True and runtime['retryable'] is False

@pytest.mark.parametrize("retryable,kind,expected", [(True, "collect", True), (False, "collect", False), (True, "notify", False)])
async def test_wrapped_fetch_error_classification(runtime, monkeypatch, retryable, kind, expected):
    async def failed(task):
        error = worker.HttpFetchError("Fixture network error")
        error.retryable = retryable
        raise error
    monkeypatch.setattr(worker, "perform", failed)
    await worker.run_one({"id": "fixture", "kind": kind, "attempt_token": 1, "event_id": None})
    assert runtime["retryable"] is expected


@pytest.mark.parametrize("registered", [False, True])
def test_render_cleanup_checks_committed_registration(monkeypatch, tmp_path, registered):
    import json
    final = tmp_path / "attempt-1"
    final.mkdir()
    (final / ".signaldesk-attempt.json").write_text(json.dumps({"job_id": "job", "attempt_token": 1, "plan_version_id": "plan"}))
    (final / "landscape.pptx").write_bytes(b"fixture-not-real-pptx")
    @contextmanager
    def database():
        yield SimpleNamespace(scalar=lambda query: "registered-artifact" if registered else None)
    monkeypatch.setattr(worker, "db_session", database)
    worker.reconcile_render_attempt(final, job_id="job", token=1, plan_id="plan")
    assert final.exists() is registered


def test_render_cleanup_preserves_unowned_or_uncertain_data(monkeypatch, tmp_path):
    import json
    final = tmp_path / "attempt-1"
    final.mkdir()
    marker = final / ".signaldesk-attempt.json"
    marker.write_text(json.dumps({"job_id": "other", "attempt_token": 1, "plan_version_id": "plan"}))
    worker.reconcile_render_attempt(final, job_id="job", token=1, plan_id="plan")
    assert final.exists()
    marker.write_text(json.dumps({"job_id": "job", "attempt_token": 1, "plan_version_id": "plan"}))
    @contextmanager
    def unavailable():
        raise RuntimeError("Database temporarily unavailable; commit status unknown")
        yield
    monkeypatch.setattr(worker, "db_session", unavailable)
    worker.reconcile_render_attempt(final, job_id="job", token=1, plan_id="plan")
    assert final.exists()


def test_decision_snapshot_does_not_follow_later_scores():
    event=SimpleNamespace(score=88,score_coverage=1,factors={'importance':90},event_type='model_release',
        revision=1,first_seen_at=now())
    snapshot=selection_snapshot(event)
    event.score = 99
    event.factors['importance'] = 100
    assert snapshot['score']==88 and snapshot['factors']['importance']==90
    assert snapshot['event_revision']==1 and snapshot['decision_at']
