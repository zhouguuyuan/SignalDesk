"""本机实例的幂等初始化。

此模块只负责文件系统配置，不连接数据库、不创建系统用户，也不打印任何秘密。
数据库迁移和来源 seed 由 compose 的一次性 ``migrate`` 服务或 scripts/dev setup 执行。
"""

from __future__ import annotations

import argparse
import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _private_write(path: Path, content: str) -> bool:
    """仅在文件不存在时以 0600 创建文件，返回是否创建。"""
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
    """创建缺失的实例目录、``.env`` 与管理员密码文件。

    已有配置、密码文件和数据绝不覆盖。返回路径与是否新建的状态，便于 CLI
    给出不含秘密的下一步提示；函数不会读取或回显已有 env 内容。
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
    # Pipeline 默认配置由主服务模块维护；在模块尚未安装的精简环境中保持
    # 文件初始化可用，正式运行时由 initialize_instance_config() 幂等写入。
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
            # ``init`` 是无依赖的文件初始化入口；setup 会在 uv 环境中再次
            # 执行迁移和 pipeline 配置初始化。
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
    """使用一次性本机密码文件创建 owner；已有账号一律保留。"""
    password = _read_admin_password(instance_dir)
    if password is None:
        return False
    # 延迟导入，保证 ``scripts/dev init`` 不需要数据库驱动即可运行。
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
    parser.add_argument("--bootstrap-admin", action="store_true", help="迁移后幂等创建 owner 管理员")
    args = parser.parse_args()
    if args.bootstrap_admin:
        bootstrap_admin(args.instance_dir)
        return
    result = initialize_instance(args.instance_dir, env_file=args.env_file)
    print(f"实例配置已就绪：{result['env_file']}")
    print(f"管理员初始密码文件（仅本机可读）：{result['admin_password_file']}")


if __name__ == "__main__":
    main()
