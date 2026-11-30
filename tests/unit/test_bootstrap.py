import importlib.util
import os
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

from backend import bootstrap

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    yield
    from backend.settings import get_settings

    get_settings.cache_clear()


def _load_dev_script():
    loader = SourceFileLoader("signaldesk_dev", str(ROOT / "scripts/dev"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def test_admin_password_reader_removes_real_trailing_newline(tmp_path: Path):
    (tmp_path / "admin-password").write_text("correct horse battery staple\n", encoding="utf-8")

    assert bootstrap._read_admin_password(tmp_path) == "correct horse battery staple"


def test_initialize_instance_clears_settings_cache_and_restores_environment(tmp_path, monkeypatch):
    from backend.pipeline import config as pipeline_config
    from backend.settings import get_settings

    old_env_file = "/tmp/previous-signaldesk.env"
    old_instance_dir = "/tmp/previous-signaldesk-instance"
    monkeypatch.setenv("SIGNALDESK_ENV_FILE", old_env_file)
    monkeypatch.setenv("SIGNALDESK_INSTANCE_DIR", old_instance_dir)
    get_settings.cache_clear()
    get_settings()
    observed = []

    def fake_initialize_instance_config():
        observed.append((os.getenv("SIGNALDESK_ENV_FILE"), os.getenv("SIGNALDESK_INSTANCE_DIR")))
        return True

    monkeypatch.setattr(pipeline_config, "initialize_instance_config", fake_initialize_instance_config)
    result = bootstrap.initialize_instance(tmp_path)

    assert result["env_created"] is True
    generated_env = (tmp_path / ".env").read_text(encoding="utf-8")
    assert f"SIGNALDESK_CONTAINER_UID={os.getuid()}" in generated_env
    assert f"SIGNALDESK_CONTAINER_GID={os.getgid()}" in generated_env
    assert observed == [(str(tmp_path / ".env"), str(tmp_path))]
    assert os.getenv("SIGNALDESK_ENV_FILE") == old_env_file
    assert os.getenv("SIGNALDESK_INSTANCE_DIR") == old_instance_dir
    get_settings.cache_clear()
    assert get_settings().instance_dir == Path(old_instance_dir)


def test_native_setup_reinitializes_pipeline_after_system_init(monkeypatch, tmp_path):
    dev = _load_dev_script()
    env_file = tmp_path / ".env"
    env_file.write_text("SIGNALDESK_DATABASE_URL=postgresql+psycopg://user:pass@db:5432/app\n", encoding="utf-8")
    commands = []
    monkeypatch.setattr(dev, "init", lambda instance, env: None)
    monkeypatch.setattr(dev, "run", lambda command, **kwargs: commands.append(command))

    dev.setup(tmp_path, env_file, native=True)

    bootstrap_commands = [command for command in commands if "backend.bootstrap" in command]
    migration_index = next(index for index, command in enumerate(commands) if "alembic" in command)
    assert bootstrap_commands
    assert commands.index(bootstrap_commands[0]) < migration_index
    assert "--no-sync" in bootstrap_commands[0]
    assert str(env_file) in bootstrap_commands[0]
