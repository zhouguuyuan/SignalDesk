"""Memory-bounded login protection: no production database or real member passwords."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import BoundedSemaphore, Event
from types import SimpleNamespace

from fastapi import HTTPException, Request, Response
import pytest

from backend.api import auth


@pytest.fixture(autouse=True)
def isolated_limits(monkeypatch):
    auth._failures.clear()
    monkeypatch.setattr(auth, "_hash_slot", BoundedSemaphore(1))
    yield
    auth._failures.clear()


def test_failure_cache_is_bounded_and_expires():
    for number in range(auth._FAILURE_IP_LIMIT + 20):
        auth._record_failure(f"fixture-{number}", 100)
    assert len(auth._failures) == auth._FAILURE_IP_LIMIT
    assert "fixture-0" not in auth._failures
    auth._check_failure_limit("new-fixture", 161)
    assert not auth._failures


def test_eight_failed_attempts_rate_limit_without_hash():
    for _ in range(8):
        auth._record_failure("fixture", 100)
    with pytest.raises(HTTPException) as error:
        auth._check_failure_limit("fixture", 101)
    assert error.value.status_code == 429
    auth._check_failure_limit("fixture", 161)


@pytest.fixture
def fake_database(monkeypatch):
    user = SimpleNamespace(id="fixture", username="fixture", role="editor", password_hash="fixture-hash")
    @contextmanager
    def session():
        yield SimpleNamespace(scalar=lambda query: user, execute=lambda *args: None, add=lambda row: None)
    monkeypatch.setattr(auth, "db_session", session)
    return Request({"type": "http", "client": ("127.0.0.1", 1234), "headers": []})


def test_parallel_logins_only_run_one_hash(monkeypatch, fake_database):
    entered, finish = Event(), Event()
    calls = []
    def verify(*args):
        calls.append(True)
        entered.set()
        assert finish.wait(2)
        return True
    monkeypatch.setattr(auth, "passwords", SimpleNamespace(verify=verify))
    data = auth.Login(username="fixture", password="fixture-only-password")
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(auth.login, data, fake_database, Response())
        try:
            assert entered.wait(2)
            with pytest.raises(HTTPException) as error:
                auth.login(data, fake_database, Response())
            assert error.value.status_code == 429
            assert len(calls) == 1
        finally:
            finish.set()
        assert running.result(timeout=2)["user"]["username"] == "fixture"
    assert auth._hash_slot.acquire(blocking=False)
    auth._hash_slot.release()


def test_unexpected_verify_failure_releases_slot(monkeypatch, fake_database):
    def fail(*args):
        raise RuntimeError("Fixture error")
    monkeypatch.setattr(auth, "passwords", SimpleNamespace(verify=fail))
    with pytest.raises(RuntimeError):
        auth.login(auth.Login(username="fixture", password="fixture"), fake_database, Response())
    assert auth._hash_slot.acquire(blocking=False)
    auth._hash_slot.release()
