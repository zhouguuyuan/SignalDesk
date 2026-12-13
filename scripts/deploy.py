#!/usr/bin/env python3
"""SignalDesk Compose 部署预检和离线备份；不初始化凭据、不启停服务。"""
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
            raise ValueError('project 只允许小写字母、数字、下划线和连字符')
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
    checks.append({'check': 'private_env', 'ok': safe, 'fix': '用 scripts/dev init 初始化；已有 .env 请设为0600，不回显内容'})
    checks.append({'check': 'docker_cli', 'ok': bool(shutil.which('docker')), 'fix': '安装 Docker Engine 和 Compose v2，不自动修改用户组或 sudo'})
    if safe and shutil.which('docker'):
        try:
            for name, command in [('compose_config', compose(instance, project) + ['config', '--quiet']),
                                  ('docker_daemon', ['docker', 'info', '--format', '{{.ServerVersion}}'])]:
                result = run(command, instance, stdout=subprocess.DEVNULL)
                checks.append({'check': name, 'ok': result.returncode == 0, 'exit_code': result.returncode,
                               'fix': '核对 Compose 版本、实例路径与 Docker 连接；不输出展开后的配置或秘密'})
        except (OSError, subprocess.SubprocessError) as error:
            checks.append({'check': 'docker_connection', 'ok': False, 'error': type(error).__name__, 'fix': '检查 Docker daemon/socket 权限'})
    return {'status': 'checked' if all(row['ok'] for row in checks) else 'blocked', 'checks': checks,
            'runtime_verified': False, 'generation_verified': False}


def backup(instance, output, project=None):
    if output == instance or instance in output.parents:
        raise ValueError('备份输出必须位于实例目录之外，避免递归打包')
    if not (instance / '.env').is_file() or (instance / '.env').is_symlink():
        raise ValueError('实例缺少普通 .env；不会猜测实例或创建凭据')
    command = compose(instance, project)
    observed = run(command + ['ps', '--status', 'running', '--services'], instance, stdout=subprocess.PIPE)
    if observed.returncode:
        raise RuntimeError('无法确认实例运行状态；未开始备份')
    active = set(observed.stdout.decode().split()) - {'db'}
    if active:
        raise ValueError('先显式停止所有应用写入者（保留 db）：' + ', '.join(sorted(active)))
    # mkdir 原子拒绝已存在目录，失败现场留存，不覆盖旧备份。
    output.mkdir(mode=0o700)
    dump = output / 'database.dump.partial'
    assets = output / 'instance.tar.gz.partial'
    fd = os.open(dump, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        result = run(command + ['exec', '-T', 'db', 'pg_dump', '-U', 'signaldesk', '-d', 'signaldesk', '-Fc'],
                     instance, stdout=stream, timeout=1800)
    if result.returncode or not dump.stat().st_size:
        raise RuntimeError(f'pg_dump 失败（exit={result.returncode}）；保留 partial，不记作完整备份')
    fd = os.open(assets, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as stream, tarfile.open(fileobj=stream, mode='w:gz', dereference=False) as archive:
        for name in ('.env', 'instance.json', 'admin-password', 'config', 'storage'):
            path = instance / name
            if path.exists() or path.is_symlink():
                archive.add(path, arcname=name)
    dump.rename(output / 'database.dump')
    assets.rename(output / 'instance.tar.gz')
    return {'status': 'backed_up', 'output': str(output), 'restore_verified': False,
            'warning': '含凭据，目录0700/文件0600；在独立空实例恢复数据库与工件后才算恢复验收'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['doctor', 'backup'])
    parser.add_argument('--instance-dir', type=Path, required=True)
    parser.add_argument('--project', help='多实例使用与启动时相同的 Compose project name')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    instance = args.instance_dir.expanduser().resolve()
    try:
        if args.action == 'doctor':
            result = doctor(instance, args.project)
        else:
            if not args.output:
                raise ValueError('backup 需要 --output 指定新的私有备份目录')
            result = backup(instance, args.output.expanduser().resolve(), args.project)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result['status'] != 'blocked' else 2
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'error', 'error': str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
