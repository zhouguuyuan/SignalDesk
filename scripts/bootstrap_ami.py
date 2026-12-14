"""Initialize private configuration and three accounts only on an authorized new SignalDesk host, without printing secrets."""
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
    parser.add_argument('--public-url', help='Public service URL; may also be supplied in deployment material or SIGNALDESK_PUBLIC_URL')
    parser.add_argument('--api-url', default='http://127.0.0.1:8188')
    parser.add_argument('--llm-base-url', default='http://127.0.0.1:18080/v1')
    parser.add_argument('--llm-model', default='gpt6')
    parser.add_argument('--ntfy-base-url', default='http://127.0.0.1:8090', help='Internal publishing endpoint, not a browser URL')
    parser.add_argument('--ntfy-public-url', help='Notification web HTTPS URL; alternatively set SIGNALDESK_NTFY_PUBLIC_URL')
    args = parser.parse_args()
    config_dir = args.config_dir.resolve()
    if os.geteuid() != 0 or not config_dir.is_dir():
        raise SystemExit('Only an authorized root host with prepared dedicated directories is allowed')
    material = json.loads(args.credentials.read_text())
    env_path = config_dir / 'ami.env'
    existing_environment = dotenv_values(env_path) if env_path.exists() else {}
    public_url = (args.public_url or material.get('public_url') or
                  os.environ.get('SIGNALDESK_PUBLIC_URL') or existing_environment.get('SIGNALDESK_PUBLIC_URL'))
    if not public_url:
        raise SystemExit('Explicitly provide --public-url, public_url in deployment material, or SIGNALDESK_PUBLIC_URL')
    ntfy_public_url = (args.ntfy_public_url or material.get('ntfy_public_url') or
                       os.environ.get('SIGNALDESK_NTFY_PUBLIC_URL') or
                       existing_environment.get('SIGNALDESK_NTFY_PUBLIC_URL') or '')
    ntfy_public = urlsplit(ntfy_public_url)
    if (ntfy_public.scheme != 'https' or not ntfy_public.hostname or ntfy_public.username or
            ntfy_public.password or ntfy_public.query or ntfy_public.fragment or
            ntfy_public.path.rstrip('/') not in ('', '/signaldesk') or ntfy_public.port not in (None, 443)):
        raise SystemExit('Provide the notification web HTTPS URL through --ntfy-public-url or SIGNALDESK_NTFY_PUBLIC_URL')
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
            # Report only the failed operation and return code; never log SQL containing the random database password.
            raise RuntimeError(f'PostgreSQL initialization command failed with exit code {result.returncode}; diagnose using read-only queries without secrets')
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
        assert all(u.username in expected for u in existing), 'Unexpected accounts already exist; stop without deleting users'
        known = {u.username: u for u in existing}
        for user in users:
            if user['username'] in known:
                old = known[user['username']]
                assert old.password_hash == user['password_hash'] and old.role == user['role'], 'Existing account differs from the supplied deployment material and will not be overwritten'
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
        'auth-tokens': [f"ami-publisher:{material['publish_token']}:SignalDesk automated publishing"],
    }
    ntfy_path = config_dir / 'ntfy.yml'
    if not ntfy_path.exists():
        private_file(ntfy_path, yaml.safe_dump(ntfy, allow_unicode=True), 0o640)
        os.chown(ntfy_path, 0, grp.getgrnam('ami').gr_gid)
    else:
        assert yaml.safe_load(ntfy_path.read_text()) == ntfy, 'Existing notification configuration differs and will not be overwritten'
    print('New SignalDesk database, migrations, sources, and three member accounts are ready; ntfy denies anonymous access by default and members use their designated keys.')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        # Callers can resume using the exception type and exit code; never dump exception arguments that may contain credentials.
        print(f'Initialization failed: {type(error).__name__}. New database and configuration retained; no data deleted.', file=sys.stderr)
        raise SystemExit(1) from None
