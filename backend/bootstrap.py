"""Idempotent local instance initialization.

This module configures files only; it does not connect to the database, create system users, or print secrets.
Database migrations and source seeding are handled by the one-shot Compose ``migrate`` service or scripts/dev setup.
"""

from __future__ import annotations

import argparse
import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _private_write(path: Path, content: str) -> bool:
    """Create a missing file with mode 0600 and return whether it was created."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w", encoding="utf-8") as output:
        output.write(content)
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return True


def _template_with_database_password(template: str) -> str:
    password = secrets.token_urlsafe(32)
    return template.replace("replace_with_random_password", password)


def initialize_instance(
    instance_dir: Path,
    *,
    env_file: Path | None = None,
    template_file: Path | None = None,
) -> dict[str, Path | bool]:
    """Create missing instance directories, ``.env``, and the administrator password file.

    Never overwrite existing configuration, password files, or data. Return paths and creation flags so the CLI
    can show next steps without secrets; do not read or echo existing env content.
    """
    instance_dir = Path(instance_dir).expanduser().resolve()
    instance_dir.mkdir(parents=True, exist_ok=True)
    try:
        instance_dir.chmod(0o700)
    except OSError:
        pass
    env_path = (env_file or (instance_dir / ".env")).expanduser().resolve()
    template_path = template_file or (ROOT / ".env.example")
    if env_path.exists():
        env_created = False
        try:
            env_path.chmod(0o600)
        except OSError:
            pass
    else:
        template = template_path.read_text(encoding="utf-8")
        generated = _template_with_database_password(template)
        if "SIGNALDESK_INSTANCE_DIR=" not in generated:
            generated += f"\nSIGNALDESK_INSTANCE_DIR={instance_dir}\n"
        if "SIGNALDESK_STORAGE_DIR=" not in generated:
            generated += f"SIGNALDESK_STORAGE_DIR={instance_dir / 'storage'}\n"
        if "SIGNALDESK_CONTAINER_UID=" not in generated:
            generated += f"SIGNALDESK_CONTAINER_UID={os.getuid()}\n"
        if "SIGNALDESK_CONTAINER_GID=" not in generated:
            generated += f"SIGNALDESK_CONTAINER_GID={os.getgid()}\n"
        env_created = _private_write(env_path, generated)
    storage = instance_dir / "storage"
    storage.mkdir(parents=True, exist_ok=True)
    config = instance_dir / "config"
    config.mkdir(parents=True, exist_ok=True)
    cache = instance_dir / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    # The main service owns default pipeline configuration; keep file initialization available
    # in minimal environments where the module is not installed. At runtime, initialize_instance_config() writes it idempotently.
    old_env_file = os.environ.get("SIGNALDESK_ENV_FILE")
    old_instance_dir = os.environ.get("SIGNALDESK_INSTANCE_DIR")
    try:
        from backend.settings import get_settings
    except ModuleNotFoundError:
        get_settings = None
    if get_settings is not None:
        get_settings.cache_clear()
    os.environ["SIGNALDESK_ENV_FILE"] = str(env_path)
    os.environ["SIGNALDESK_INSTANCE_DIR"] = str(instance_dir)
    try:
        try:
            from backend.pipeline.config import initialize_instance_config
            initialize_instance_config()
        except ModuleNotFoundError:
            # ``init`` initializes files without dependencies; setup subsequently runs migrations
            # and pipeline configuration initialization in the uv environment.
            pass
    finally:
        if old_env_file is None:
            os.environ.pop("SIGNALDESK_ENV_FILE", None)
        else:
            os.environ["SIGNALDESK_ENV_FILE"] = old_env_file
        if old_instance_dir is None:
            os.environ.pop("SIGNALDESK_INSTANCE_DIR", None)
        else:
            os.environ["SIGNALDESK_INSTANCE_DIR"] = old_instance_dir
        if get_settings is not None:
            get_settings.cache_clear()
    admin_password = instance_dir / "admin-password"
    admin_created = _private_write(admin_password, secrets.token_urlsafe(24) + "\n")
    return {
        "instance_dir": instance_dir,
        "env_file": env_path,
        "storage_dir": storage,
        "cache_dir": cache,
        "admin_password_file": admin_password,
        "env_created": env_created,
        "admin_created": admin_created,
    }


def _read_admin_password(instance_dir: Path) -> str | None:
    password_file = Path(instance_dir).expanduser().resolve() / "admin-password"
    if not password_file.exists():
        return None
    password = password_file.read_text(encoding="utf-8").rstrip("\n")
    return password or None


def bootstrap_admin(instance_dir: Path) -> bool:
    """Create an owner from the one-time local password file, preserving all existing accounts."""
    password = _read_admin_password(instance_dir)
    if password is None:
        return False
    # Delay imports so scripts/dev init runs without database drivers.
    from sqlalchemy import select
    from backend.api.auth import passwords
    from backend.db import db_session
    from backend.models import User

    with db_session() as session:
        if session.scalar(select(User).where(User.username == "owner")):
            return False
        session.add(User(username="owner", password_hash=passwords.hash(password), role="admin"))
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance-dir", type=Path, default=ROOT)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--bootstrap-admin", action="store_true", help="Idempotently create the owner administrator after migration")
    args = parser.parse_args()
    if args.bootstrap_admin:
        bootstrap_admin(args.instance_dir)
        return
    result = initialize_instance(args.instance_dir, env_file=args.env_file)
    print(f"Instance configuration ready: {result['env_file']}")
    print(f"Initial administrator password file (local access only): {result['admin_password_file']}")


if __name__ == "__main__":
    main()
