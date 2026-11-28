"""仅在已授权的新 AMI 主机初始化私密配置和三个账号；不输出秘密。"""
import argparse
import grp
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from urllib.parse import urlsplit

from dotenv import dotenv_values
import yaml


def private_file(path: Path, content: str, mode=0o600):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, 'w', encoding='utf-8') as output:
        output.write(content)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--credentials', type=Path, required=True)
    parser.add_argument('--config-dir', type=Path, default=Path('/etc/ami'))
    parser.add_argument('--public-url', help='服务公开 URL；也可放在材料或 SIGNALDESK_PUBLIC_URL 中')
    parser.add_argument('--api-url', default='http://127.0.0.1:8188')
    parser.add_argument('--llm-base-url', default='http://127.0.0.1:18080/v1')
    parser.add_argument('--llm-model', default='gpt6')
    parser.add_argument('--ntfy-base-url', default='http://127.0.0.1:8090', help='内部发布地址，不是浏览器地址')
    parser.add_argument('--ntfy-public-url', help='通知网页 HTTPS 地址，也可设置 SIGNALDESK_NTFY_PUBLIC_URL')
    args = parser.parse_args()
    config_dir = args.config_dir.resolve()
    if os.geteuid() != 0 or not config_dir.is_dir():
        raise SystemExit('仅允许已完成专属目录准备的授权 root 主机')
    material = json.loads(args.credentials.read_text())
    env_path = config_dir / 'ami.env'
    existing_environment = dotenv_values(env_path) if env_path.exists() else {}
    public_url = (args.public_url or material.get('public_url') or
                  os.environ.get('SIGNALDESK_PUBLIC_URL') or existing_environment.get('SIGNALDESK_PUBLIC_URL'))
    if not public_url:
        raise SystemExit('请显式提供 --public-url、材料中的 public_url 或 SIGNALDESK_PUBLIC_URL')
    ntfy_public_url = (args.ntfy_public_url or material.get('ntfy_public_url') or
                       os.environ.get('SIGNALDESK_NTFY_PUBLIC_URL') or
                       existing_environment.get('SIGNALDESK_NTFY_PUBLIC_URL') or '')
    ntfy_public = urlsplit(ntfy_public_url)
    if (ntfy_public.scheme != 'https' or not ntfy_public.hostname or ntfy_public.username or
            ntfy_public.password or ntfy_public.query or ntfy_public.fragment or
            ntfy_public.path.rstrip('/') not in ('', '/signaldesk') or ntfy_public.port not in (None, 443)):
        raise SystemExit('请提供 --ntfy-public-url 或 SIGNALDESK_NTFY_PUBLIC_URL 的 HTTPS 通知网页地址')
    ntfy_origin = f'https://{ntfy_public.netloc}'
    expected = {'owner': 'admin', 'editor1': 'editor', 'editor2': 'editor'}
    users = material['app_users']
    assert {u['username']: u['role'] for u in users} == expected and len(users) == 3
    assert all(u['password_hash'].startswith('$argon2id$') for u in users)
    assert len(material['ntfy_auth_users']) == 4
    if not env_path.exists():
        database_password = secrets.token_urlsafe(32)
        config = {
            'DATABASE_URL': f'postgresql+psycopg://ami:{database_password}@127.0.0.1:5432/ami',
            'STORAGE_DIR': '/var/lib/ami/storage',
            'PUBLIC_URL': public_url,
            'API_URL': args.api_url,
            'SECURE_COOKIES': 'true',
            'SHARED_KEY_ONLY': 'true',
            'SHARED_KEY_USERNAME': 'owner',
            'HTTP_PROXY': 'direct',
            'LLM_MODE': 'gateway_plan',
            'LLM_BASE_URL': args.llm_base_url,
            'LLM_MODEL': args.llm_model,
            'LLM_TIMEOUT_SECONDS': '120',
            'NOTIFICATION_CHANNEL': 'ntfy',
            'NTFY_URL': args.ntfy_base_url.rstrip('/') + '/signaldesk',
            'NTFY_PUBLIC_URL': ntfy_origin + '/signaldesk',
            'NTFY_TOKEN': material['publish_token'],
            'NTFY_ALLOW_LOCAL_LINKS': 'false',
            'X_DAILY_REQUESTS': '0',
        }
        private_file(env_path, ''.join(f'SIGNALDESK_{key}={value}\n' for key, value in config.items()))
    environment = dict(dotenv_values(env_path))
    assert environment['SIGNALDESK_PUBLIC_URL'] == public_url
    from sqlalchemy.engine import make_url
    url = make_url(environment['SIGNALDESK_DATABASE_URL'])
    assert url.host == '127.0.0.1' and url.database == 'ami' and url.username == 'ami'
    database_password = url.password
    assert database_password and all(c.isalnum() or c in '-_' for c in database_password)
    def postgres(sql, database='postgres'):
        result = subprocess.run(['/usr/sbin/runuser', '-u', 'postgres', '--', 'psql', '-XAt', '-v', 'ON_ERROR_STOP=1', '-d', database],
            input=sql, text=True, capture_output=True, timeout=30)
        if result.returncode:
            # 失败只报操作和返回码，不把含随机数据库口令的 SQL 写进日志。
            raise RuntimeError(f'PostgreSQL 初始化命令失败，退出码 {result.returncode}；请用不含秘密的只读查询诊断')
        return result.stdout.strip()
    if postgres("SELECT 1 FROM pg_roles WHERE rolname='ami';") != '1':
        postgres(f"CREATE ROLE ami LOGIN PASSWORD '{database_password}';")
    if postgres("SELECT 1 FROM pg_database WHERE datname='ami';") != '1':
        postgres('CREATE DATABASE ami OWNER ami;')
    postgres('CREATE EXTENSION IF NOT EXISTS vector;', database='ami')
    os.environ.update(environment)
    subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'], check=True, env=os.environ.copy())
    from backend.db import db_session
    from backend.models import User
    from backend.events.service import seed_sources
    from sqlalchemy import select
    with db_session() as session:
        existing = list(session.scalars(select(User)))
        assert all(u.username in expected for u in existing), '已有非预期账号，停止，不删除用户'
        known = {u.username: u for u in existing}
        for user in users:
            if user['username'] in known:
                old = known[user['username']]
                assert old.password_hash == user['password_hash'] and old.role == user['role'], '现有账号与本次材料不同，不覆盖'
            else:
                session.add(User(**user))
    seed_sources()
    ntfy = {
        'listen-http': '127.0.0.1:8090',
        'base-url': ntfy_origin,
        'behind-proxy': True,
        'auth-file': '/var/lib/ami/ntfy/user.db',
        'auth-default-access': 'deny-all',
        'enable-login': True,
        'enable-signup': False,
        'enable-reservations': False,
        'cache-file': '/var/lib/ami/ntfy/cache.db',
        'cache-duration': '12h',
        'auth-users': material['ntfy_auth_users'],
        'auth-access': ['ami-publisher:signaldesk:wo', 'owner:signaldesk:ro', 'editor1:signaldesk:ro', 'editor2:signaldesk:ro'],
        'auth-tokens': [f"ami-publisher:{material['publish_token']}:AMI 自动发布"],
    }
    ntfy_path = config_dir / 'ntfy.yml'
    if not ntfy_path.exists():
        private_file(ntfy_path, yaml.safe_dump(ntfy, allow_unicode=True), 0o640)
        os.chown(ntfy_path, 0, grp.getgrnam('ami').gr_gid)
    else:
        assert yaml.safe_load(ntfy_path.read_text()) == ntfy, '现有通知配置不同，不覆盖'
    print('新 AMI 数据库、迁移、来源和三个成员账号就绪；ntfy 默认拒绝匿名，三个成员均使用指定密钥。')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        # 上层可据异常类型和退出码续接；不转储可能携带凭据的异常参数。
        print(f'初始化失败：{type(error).__name__}；已保留新库/配置，未删除数据。', file=sys.stderr)
        raise SystemExit(1) from None
