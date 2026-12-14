"""Verify invitation registration, account sessions, and permission boundaries in isolated PostgreSQL; no real credentials or network access."""

from concurrent.futures import ThreadPoolExecutor
import sys
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from backend.api.main import app
from backend.api import auth
from backend.db import db_session
from backend.models import Event, EventFeedback, Session, Tag, User, now
from backend.preferences.service import seed_tags, set_event_tags, load_tags
from backend.settings import Settings, get_settings


REGISTRATION_KEY = "fixture-only-registration-code"
PASSWORDS = ("fixture-member-password-a", "fixture-member-password-b", "fixture-member-password-c")


@pytest.fixture
def account_config(postgres, monkeypatch):
    """Pass only the isolated database URL to real Settings; all other configuration values are fixtures."""
    database_url = get_settings().database_url
    config = Settings(
        _env_file=None,
        database_url=database_url,
        public_url="http://localhost:3100",
        secure_cookies=False,
        shared_key_only=False,
        registration_enabled=True,
        registration_key_hash=auth.passwords.hash(REGISTRATION_KEY),
        session_hours=72,
    )
    monkeypatch.setattr(auth, "get_settings", lambda: config)
    with auth._failure_lock:
        auth._failures.clear()
    yield config
    with auth._failure_lock:
        auth._failures.clear()


def _register(client, username, password, key=REGISTRATION_KEY, **kwargs):
    payload = {"username": username, "password": password, "registration_key": key}
    payload.update(kwargs)
    return client.post("/api/auth/register", json=payload)


def _logout_and_login(client, username, password):
    csrf = client.get("/api/auth/me").json()["csrf_token"]
    client.headers["X-CSRF-Token"] = csrf
    assert client.post("/api/auth/logout").status_code == 200
    login_client = TestClient(app)
    response = login_client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    login_client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
    return login_client, response.json()


def _event_with_tag():
    with db_session() as session:
        seed_tags(session)
        tag = session.scalar(select(Tag).where(Tag.slug == "model-release"))
        event = Event(title="OpenAI releases a fixture model", summary="For integration tests only", score=90)
        session.add(event)
        session.flush()
        set_event_tags(session, event.id, [tag.id])
        return event.id, tag.id


def test_three_accounts_have_independent_sessions_feedback_and_tag_learning(account_config):
    registrations = []
    for index, password in enumerate(PASSWORDS):
        client = TestClient(app)
        username = f"fixture-member-{index}"
        response = _register(client, username, password)
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["user"]["username"] == username
        assert body["user"]["role"] == "editor"
        registrations.append((client, username, password, body))

    # Sign in with the newly created account after logout to ensure user, CSRF, and session cookies are not shared-key constants.
    clients = []
    identities = []
    for client, username, password, _ in registrations:
        login_client, body = _logout_and_login(client, username, password)
        clients.append(login_client)
        identities.append((body["user"]["id"], body["csrf_token"], login_client.cookies.get("signaldesk_session")))
    assert len({identity[0] for identity in identities}) == 3
    assert len({identity[1] for identity in identities}) == 3
    assert len({identity[2] for identity in identities}) == 3

    event_id, tag_id = _event_with_tag()
    for client in clients:
        response = client.put(f"/api/events/{event_id}/feedback", json={"value": 1})
        assert response.status_code == 200, response.text
    # Repeated votes by one user never add votes; changing or withdrawing a vote updates the same unique record.
    assert clients[0].put(f"/api/events/{event_id}/feedback", json={"value": 1}).json()["feedback"] == {
        "likes": 3,
        "dislikes": 0,
    }
    assert clients[0].put(f"/api/events/{event_id}/feedback", json={"value": -1}).json()["feedback"] == {
        "likes": 2,
        "dislikes": 1,
    }
    assert clients[1].put(f"/api/events/{event_id}/feedback", json={"value": 0}).status_code == 200

    # A second session for the same user still has one vote and cannot bypass the (user_id,event_id) unique constraint.
    second_session = TestClient(app)
    login = second_session.post("/api/auth/login", json={"username": "fixture-member-2", "password": PASSWORDS[2]})
    assert login.status_code == 200, login.text
    second_session.headers["X-CSRF-Token"] = login.json()["csrf_token"]
    assert clients[2].get("/api/auth/me").status_code == 200
    assert second_session.cookies.get("signaldesk_session") != clients[2].cookies.get("signaldesk_session")
    assert second_session.put(f"/api/events/{event_id}/feedback", json={"value": 1}).status_code == 200
    with db_session() as session:
        assert session.scalar(select(func.count()).select_from(EventFeedback)) == 2
        tag = next(item for item in load_tags(session) if item["id"] == tag_id)
        assert tag["positive"] == pytest.approx(1)
        assert tag["negative"] == pytest.approx(1)
        assert tag["weight"] == pytest.approx(1)


def test_editor_csrf_and_tag_admin_permissions(account_config):
    client = TestClient(app)
    response = _register(client, "fixture-editor", PASSWORDS[0])
    assert response.status_code == 201
    csrf = response.json()["csrf_token"]
    client.headers["X-CSRF-Token"] = csrf
    with db_session() as session:
        seed_tags(session)
        tag_count = session.scalar(select(func.count()).select_from(Tag))
    # Registered accounts are always editors and cannot forge administrator tag-management privileges.
    assert client.post(
        "/api/tags",
        json={"slug": "forbidden-tag", "name": "Forbidden", "aliases": []},
    ).status_code == 403
    client.headers.pop("X-CSRF-Token")
    with db_session() as session:
        event = Event(title="CSRF fixture event")
        session.add(event)
        session.flush()
        event_id = event.id
    assert client.put(f"/api/events/{event_id}/feedback", json={"value": 1}).status_code == 403
    with db_session() as session:
        assert session.scalar(select(func.count()).select_from(Tag)) == tag_count
        assert session.scalar(select(func.count()).select_from(EventFeedback)) == 0


@pytest.mark.parametrize(
    ("username", "password", "key", "extra", "status"),
    [
        ("fixture-bad-key", PASSWORDS[0], "wrong-fixture-key", {}, 401),
        ("fixture-weak", "short", REGISTRATION_KEY, {}, 422),
        ("fixture-key-password", REGISTRATION_KEY, REGISTRATION_KEY, {}, 422),
        ("Fixture-Upper", PASSWORDS[0], REGISTRATION_KEY, {}, 422),
        ("fixture-extra-role", PASSWORDS[0], REGISTRATION_KEY, {"role": "admin"}, 422),
    ],
)
def test_registration_rejects_invalid_inputs_without_account_or_session(
    account_config, username, password, key, extra, status
):
    client = TestClient(app)
    before = None
    with db_session() as session:
        before = (
            session.scalar(select(func.count()).select_from(User)),
            session.scalar(select(func.count()).select_from(Session)),
        )
    response = _register(client, username, password, key, **extra)
    assert response.status_code == status, response.text
    assert "signaldesk_session" not in client.cookies
    with db_session() as session:
        assert session.scalar(select(func.count()).select_from(User)) == before[0]
        assert session.scalar(select(func.count()).select_from(Session)) == before[1]


def test_duplicate_and_concurrent_same_username_create_at_most_one_account(account_config):
    username = "fixture-racing-member"

    def register_once(_):
        return _register(TestClient(app), username, PASSWORDS[0]).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(register_once, range(2)))
    assert set(statuses) <= {201, 409, 429}, statuses
    assert 201 in statuses
    with db_session() as session:
        assert session.scalar(select(func.count()).select_from(User).where(User.username == username)) == 1
    duplicate = _register(TestClient(app), username, PASSWORDS[0])
    assert duplicate.status_code in (409, 429), duplicate.text


def test_registration_accepts_utf8_invitation_and_password(account_config):
    # Preserve Unicode invitation/password coverage; these are synthetic values, never real credentials.
    invitation = "邀请注册码-仅用于夹具"
    password = "成员新密码-中文安全123"
    account_config.registration_key_hash = auth.passwords.hash(invitation)
    client = TestClient(app)
    response = _register(client, "fixture-unicode-member", password, invitation)
    assert response.status_code == 201, response.text
    assert response.json()["user"]["role"] == "editor"
    logged_in, body = _logout_and_login(client, "fixture-unicode-member", password)
    assert body["user"]["username"] == "fixture-unicode-member"
    assert logged_in.get("/api/auth/me").status_code == 200


def test_registration_origin_disabled_missing_hash_and_shared_mode(account_config):
    client = TestClient(app)
    assert client.get("/api/auth/options").json() == {"login_mode": "account", "registration_enabled": True}
    missing_key = client.post("/api/auth/register", json={"username": "fixture-missing", "password": PASSWORDS[0]})
    assert missing_key.status_code == 422 and "set-cookie" not in missing_key.headers
    # Send Origin as an HTTP header, not a registration JSON field.
    response = client.post(
        "/api/auth/register",
        json={"username": "fixture-origin", "password": PASSWORDS[0], "registration_key": REGISTRATION_KEY},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403, response.text
    account_config.registration_enabled = False
    assert _register(client, "fixture-disabled", PASSWORDS[0]).status_code == 404
    # Account mode must not fall back to the old shared-key entry even when registration is closed.
    assert client.post("/api/auth/key", json={"key": REGISTRATION_KEY}).status_code == 404

    account_config.registration_enabled = True
    account_config.registration_key_hash = ""
    assert client.get("/api/auth/options").json() == {"login_mode": "account", "registration_enabled": False}
    assert _register(client, "fixture-no-hash", PASSWORDS[0]).status_code == 424

    account_config.registration_key_hash = auth.passwords.hash(REGISTRATION_KEY)
    account_config.shared_key_only = True
    assert _register(client, "fixture-shared-mode", PASSWORDS[0]).status_code == 424

    with db_session() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 0
        assert session.scalar(select(func.count()).select_from(Session)) == 0


def test_registration_failure_limit_and_busy_hash_slot(account_config):
    busy_client = TestClient(app)
    assert auth._hash_slot.acquire(blocking=False)
    try:
        busy = _register(busy_client, "fixture-busy", PASSWORDS[0])
        assert busy.status_code == 429, busy.text
        assert "signaldesk_session" not in busy_client.cookies
    finally:
        auth._hash_slot.release()

    for attempt in range(8):
        response = _register(TestClient(app), f"fixture-fail-{attempt}", PASSWORDS[0], "wrong-fixture-key")
        assert response.status_code == 401, response.text
    limited = _register(TestClient(app), "fixture-fail-final", PASSWORDS[0], "wrong-fixture-key")
    assert limited.status_code == 429, limited.text
    with db_session() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 0
        assert session.scalar(select(func.count()).select_from(Session)) == 0


def test_admin_password_reuse_is_rejected_and_ntfy_login_respects_account_state(account_config):
    with db_session() as session:
        admin = User(
            username="fixture-admin",
            password_hash=auth.passwords.hash(REGISTRATION_KEY),
            role="admin",
            active=True,
        )
        session.add(admin)
    rejected = _register(TestClient(app), "fixture-reuse", PASSWORDS[0])
    assert rejected.status_code == 424, rejected.text
    with db_session() as session:
        assert session.scalar(select(User).where(User.username == "fixture-reuse")) is None
        session.delete(session.scalar(select(User).where(User.username == "fixture-admin")))

    client = TestClient(app)
    created = _register(client, "fixture-ntfy-user", PASSWORDS[1])
    assert created.status_code == 201
    portal = TestClient(app)
    portal_login = portal.post(
        "/api/auth/ntfy/login",
        json={"username": "fixture-ntfy-user", "password": PASSWORDS[1]},
    )
    assert portal_login.status_code == 200, portal_login.text
    assert portal.get("/api/auth/ntfy/check").status_code == 204
    assert portal.get("/api/auth/ntfy/page").status_code == 200

    with db_session() as session:
        user = session.scalar(select(User).where(User.username == "fixture-ntfy-user"))
        user.active = False
        before_sessions = session.scalar(select(func.count()).select_from(Session))
    assert portal.get("/api/auth/me").status_code == 401
    assert portal.get("/api/auth/ntfy/check", follow_redirects=False).status_code == 302
    inactive = TestClient(app)
    denied = inactive.post(
        "/api/auth/login",
        json={"username": "fixture-ntfy-user", "password": PASSWORDS[1]},
    )
    assert denied.status_code == 401
    assert "signaldesk_session" not in inactive.cookies
    with db_session() as session:
        assert session.scalar(select(func.count()).select_from(Session)) == before_sessions


def test_cli_set_password_invalidates_old_session_and_keeps_feedback(
    account_config, monkeypatch, capsys
):
    import backend.cli as cli

    username = "fixture-cli-user"
    old_token = "fixture-cli-old-session"
    with db_session() as session:
        user = User(username=username, password_hash=auth.passwords.hash("old-cli-password"), role="editor")
        session.add(user)
        session.flush()
        event = Event(title="CLI feedback fixture")
        session.add(event)
        session.flush()
        session.add(EventFeedback(user_id=user.id, event_id=event.id, value=1))
        session.add(
            Session(
                id=old_token,
                user_id=user.id,
                csrf_token="fixture-cli-csrf",
                expires_at=now() + timedelta(hours=1),
            )
        )
        user_id, event_id = user.id, event.id

    new_password = "new-cli-password-固定"
    monkeypatch.setattr(sys, "argv", ["signaldesk", "user", "set-password", "--username", username])
    password_inputs = iter((new_password, new_password))
    monkeypatch.setattr(cli.getpass, "getpass", lambda _prompt: next(password_inputs))
    cli.main()

    with db_session() as session:
        user = session.get(User, user_id)
        feedback = session.get(EventFeedback, (user_id, event_id))
        assert user.id == user_id and user.role == "editor"
        assert feedback.value == 1
        assert session.get(Session, old_token) is None

    stale = TestClient(app)
    stale.cookies.set("signaldesk_session", old_token)
    assert stale.get("/api/auth/me").status_code == 401
    fresh = TestClient(app)
    login = fresh.post("/api/auth/login", json={"username": username, "password": new_password})
    assert login.status_code == 200, login.text
    assert login.json()["user"]["id"] == user_id

    key = "CLI注册码-固定"
    monkeypatch.setattr(sys, "argv", ["signaldesk", "registration-key-hash"])
    key_inputs = iter((key, key))
    monkeypatch.setattr(cli.getpass, "getpass", lambda _prompt: next(key_inputs))
    cli.main()
    hash_output = capsys.readouterr().out.strip().splitlines()[-1]
    assert key not in hash_output
    assert auth.passwords.verify(hash_output, key)
