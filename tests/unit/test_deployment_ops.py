import contextlib
import json
import subprocess
import tarfile
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from scripts import deploy
from backend import deployment
from backend.api import main as api


def test_doctor_missing_env_is_blocked(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy.shutil, "which", lambda name: None)
    result = deploy.doctor(tmp_path)
    assert result["status"] == "blocked" and not result["runtime_verified"]


def test_backup_refuses_running_apps_before_creating_output(tmp_path, monkeypatch):
    instance = tmp_path / "instance"
    instance.mkdir()
    (instance / ".env").write_text("secret")
    monkeypatch.setattr(
        deploy, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 0, b"db\nworker\n", b"")
    )
    output = tmp_path / "backup"
    with pytest.raises(ValueError, match="停止"):
        deploy.backup(instance, output)
    assert not output.exists()


def test_backup_private_and_failed_dump_is_not_success(tmp_path, monkeypatch):
    instance = tmp_path / "instance"
    instance.mkdir()
    (instance / ".env").write_text("secret")
    (instance / "storage").mkdir()
    (instance / "storage" / "artifact").write_text("keep")

    def run(command, instance, **kwargs):
        if "pg_dump" in command:
            kwargs["stdout"].write(b"dump")
        return subprocess.CompletedProcess(command, 0, b"db\n", b"")

    monkeypatch.setattr(deploy, "run", run)
    output = tmp_path / "backup"
    result = deploy.backup(instance, output, "isolated")
    assert not result["restore_verified"]
    assert (output.stat().st_mode & 0o077) == 0
    for item in output.iterdir():
        assert item.stat().st_mode & 0o077 == 0
    with tarfile.open(output / "instance.tar.gz") as archive:
        assert "storage/artifact" in archive.getnames() and ".env" in archive.getnames()
    with pytest.raises(FileExistsError):
        deploy.backup(instance, output)
    with pytest.raises(ValueError):
        deploy.backup(instance, instance / "backup")

    def failed(command, instance, **kwargs):
        return subprocess.CompletedProcess(
            command, 1 if "pg_dump" in command else 0, b"db\n", b"private-db-error"
        )

    monkeypatch.setattr(deploy, "run", failed)
    with pytest.raises(RuntimeError, match="pg_dump"):
        deploy.backup(instance, tmp_path / "failed")
    assert not (tmp_path / "failed" / "database.dump").exists()


def test_snapshot_does_not_fabricate_heartbeat_or_leak_db_error(tmp_path, monkeypatch):
    @contextlib.contextmanager
    def bad_session():
        raise OperationalError("secret-db-url", {}, Exception("private-credential"))
        yield

    monkeypatch.setattr(deployment, "db_session", bad_session)
    monkeypatch.setattr(deployment, "get_settings", lambda: SimpleNamespace(storage_dir=tmp_path))
    result = deployment.snapshot()
    assert result["worker"]["status"] == "unknown" and result["scheduler"]["status"] == "unknown"
    assert result["queue"] is None and not result["checks_complete"]
    assert "private-credential" not in json.dumps(result) and "secret-db-url" not in json.dumps(result)


def test_maintenance_commands_match_actual_deployment():
    native = deployment.maintenance_commands('native')
    assert 'ami-api' in native['status']
    assert all('docker' not in value for value in native.values())
    assert 'docker compose' in deployment.maintenance_commands('compose')['logs']
    assert deployment.maintenance_commands('unknown') == {}


def test_api_requires_admin_before_reading_deployment(monkeypatch):
    monkeypatch.setattr(api, "deployment_snapshot", lambda: {"schema": "test"})
    with TestClient(api.app) as client:
        assert client.get("/api/system/deployment").status_code == 401
        api.app.dependency_overrides[api.current_user] = lambda: SimpleNamespace(role="editor")
        try:
            assert client.get("/api/system/deployment").status_code == 403
            api.app.dependency_overrides[api.current_user] = lambda: SimpleNamespace(role="admin")
            assert client.get("/api/system/deployment").json() == {"schema": "test"}
        finally:
            api.app.dependency_overrides.clear()
