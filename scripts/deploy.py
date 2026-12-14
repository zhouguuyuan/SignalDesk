#!/usr/bin/env python3
"""SignalDesk Compose deployment preflight and offline backup without initializing credentials or starting/stopping services."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]


def compose(instance, project=None):
    command = ['docker', 'compose', '--env-file', str(instance / '.env'), '-f', str(ROOT / 'docker-compose.yml')]
    if project:
        if not re.fullmatch(r'[a-z0-9][a-z0-9_-]*', project):
            raise ValueError('project may contain only lowercase letters, digits, underscores, and hyphens')
        command += ['--project-name', project]
    return command + ['--profile', 'app']


def environment(instance):
    return {**os.environ, 'SIGNALDESK_INSTANCE_DIR': str(instance), 'SIGNALDESK_ENV_FILE': str(instance / '.env')}


def run(command, instance, **kwargs):
    return subprocess.run(command, cwd=ROOT, env=environment(instance), check=False,
                          stderr=subprocess.PIPE, timeout=kwargs.pop('timeout', 30), **kwargs)


def doctor(instance, project=None):
    checks = []
    env = instance / '.env'
    safe = env.is_file() and not env.is_symlink() and not (env.stat().st_mode & 0o077)
    checks.append({'check': 'private_env', 'ok': safe, 'fix': 'Initialize with scripts/dev init; set existing .env permissions to 0600 without echoing its contents'})
    checks.append({'check': 'docker_cli', 'ok': bool(shutil.which('docker')), 'fix': 'Install Docker Engine and Compose v2; user groups and sudo are not modified automatically'})
    if safe and shutil.which('docker'):
        try:
            for name, command in [('compose_config', compose(instance, project) + ['config', '--quiet']),
                                  ('docker_daemon', ['docker', 'info', '--format', '{{.ServerVersion}}'])]:
                result = run(command, instance, stdout=subprocess.DEVNULL)
                checks.append({'check': name, 'ok': result.returncode == 0, 'exit_code': result.returncode,
                               'fix': 'Check Compose version, instance path, and Docker connectivity without printing expanded configuration or secrets'})
        except (OSError, subprocess.SubprocessError) as error:
            checks.append({'check': 'docker_connection', 'ok': False, 'error': type(error).__name__, 'fix': 'Check Docker daemon/socket permissions'})
    return {'status': 'checked' if all(row['ok'] for row in checks) else 'blocked', 'checks': checks,
            'runtime_verified': False, 'generation_verified': False}


def backup(instance, output, project=None):
    if output == instance or instance in output.parents:
        raise ValueError('Backup output must be outside the instance directory to avoid recursive archives')
    if not (instance / '.env').is_file() or (instance / '.env').is_symlink():
        raise ValueError('The instance has no regular .env file; no instance will be guessed and no credentials created')
    command = compose(instance, project)
    observed = run(command + ['ps', '--status', 'running', '--services'], instance, stdout=subprocess.PIPE)
    if observed.returncode:
        raise RuntimeError('Cannot confirm instance runtime state; backup has not started')
    active = set(observed.stdout.decode().split()) - {'db'}
    if active:
        raise ValueError('Explicitly stop all application writers first, retaining db:' + ', '.join(sorted(active)))
    # mkdir atomically rejects existing directories; retain failure evidence without overwriting old backups.
    output.mkdir(mode=0o700)
    dump = output / 'database.dump.partial'
    assets = output / 'instance.tar.gz.partial'
    fd = os.open(dump, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        result = run(command + ['exec', '-T', 'db', 'pg_dump', '-U', 'signaldesk', '-d', 'signaldesk', '-Fc'],
                     instance, stdout=stream, timeout=1800)
    if result.returncode or not dump.stat().st_size:
        raise RuntimeError(f'pg_dump failed (exit={result.returncode}); retain partial output without recording a complete backup')
    fd = os.open(assets, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as stream, tarfile.open(fileobj=stream, mode='w:gz', dereference=False) as archive:
        for name in ('.env', 'instance.json', 'admin-password', 'config', 'storage'):
            path = instance / name
            if path.exists() or path.is_symlink():
                archive.add(path, arcname=name)
    dump.rename(output / 'database.dump')
    assets.rename(output / 'instance.tar.gz')
    return {'status': 'backed_up', 'output': str(output), 'restore_verified': False,
            'warning': 'Contains credentials: directory mode 0700, file mode 0600. Recovery acceptance requires restoring the database and artifacts on a separate empty instance'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['doctor', 'backup'])
    parser.add_argument('--instance-dir', type=Path, required=True)
    parser.add_argument('--project', help='For multiple instances, use the same Compose project name as at startup')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    instance = args.instance_dir.expanduser().resolve()
    try:
        if args.action == 'doctor':
            result = doctor(instance, args.project)
        else:
            if not args.output:
                raise ValueError('backup requires --output pointing to a new private backup directory')
            result = backup(instance, args.output.expanduser().resolve(), args.project)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result['status'] != 'blocked' else 2
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'error', 'error': str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
