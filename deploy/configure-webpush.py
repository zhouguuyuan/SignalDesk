"""增量配置现有私有 ntfy Web Push；从 stdin JSON 接收已授权邮箱，不生成新账号。"""
import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import json
from urllib.parse import urlsplit

import yaml


def run(*args):
    result = subprocess.run(args, text=True, capture_output=True, timeout=45)
    if result.returncode:
        raise RuntimeError(f'{Path(args[0]).name} 失败，退出码 {result.returncode}')
    return result.stdout


def replace_config(path, text):
    before = path.stat()
    fd, name = tempfile.mkstemp(prefix='.webpush-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as output:
            os.fchmod(output.fileno(), before.st_mode & 0o777)
            os.fchown(output.fileno(), before.st_uid, before.st_gid)
            output.write(text)
        os.replace(name, path)
    finally:
        if Path(name).exists():
            Path(name).unlink()


def configured_base_url():
    value = os.environ.get('SIGNALDESK_NTFY_PUBLIC_URL', '')
    parsed = urlsplit(value)
    try:
        port = parsed.port
    except ValueError as error:
        raise RuntimeError('SIGNALDESK_NTFY_PUBLIC_URL 的端口无效') from error
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
            or parsed.path.rstrip('/') not in ('', '/signaldesk') or parsed.query or parsed.fragment
            or port not in (None, 443)):
        raise RuntimeError('须通过 SIGNALDESK_NTFY_PUBLIC_URL 提供根路径或 /signaldesk 的 HTTPS 地址，不含凭据或查询参数')
    # The application stores ntfy's origin as base-url; a browser-facing /signaldesk
    # URL is accepted but must resolve to that same exact site origin.
    return f'https://{parsed.hostname}'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backup-dir', type=Path, required=True)
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise RuntimeError('须由已授权的管理员在现有 AMI 主机执行')
    public_url = configured_base_url()
    contact = json.load(sys.stdin).get('contact_email', '')
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', contact):
        raise RuntimeError('缺少明确授权的有效 VAPID 联系邮箱')
    path = Path('/etc/ami/ntfy.yml')
    config = yaml.safe_load(path.read_text())
    if (config.get('auth-default-access') != 'deny-all' or config.get('enable-signup')
            or config.get('enable-login') or str(config.get('base-url', '')).rstrip('/') != public_url):
        raise RuntimeError('现有私有、仅密钥或通知站点配置不符，拒绝扩大权限')
    if 'owner:signaldesk:ro' not in config.get('auth-access', []):
        raise RuntimeError('未找到现有网页只读 ACL，拒绝代建账号')
    args.backup_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
    backup = args.backup_dir / 'ntfy-before-webpush.yml'
    if not backup.exists():
        shutil.copy2(path, backup)
        os.chmod(backup, 0o600)
    public, private = config.get('web-push-public-key'), config.get('web-push-private-key')
    if bool(public) != bool(private):
        raise RuntimeError('现有 VAPID 密钥不完整，拒绝自动轮换')
    generated = not public
    if generated:
        output = run('/opt/ami/runtime/bin/ntfy', 'webpush', 'keys')
        keys = dict(re.findall(r'(?m)^\s*(web-push-(?:public|private)-key):\s*(\S+)\s*$', output))
        if not all(re.fullmatch(r'[A-Za-z0-9_-]{40,160}', keys.get(name, ''))
                   for name in ('web-push-public-key', 'web-push-private-key')):
            raise RuntimeError('ntfy VAPID 密钥生成结果不符合契约')
        config.update(keys)
    config.update({'web-push-file': '/var/lib/ami/ntfy/webpush.db',
                   'web-push-email-address': contact})
    replace_config(path, yaml.safe_dump(config, allow_unicode=True))
    run('systemctl', 'restart', 'ami-ntfy')
    run('systemctl', 'is-active', '--quiet', 'ami-ntfy')
    print(json.dumps({'webpush_config': 'enabled', 'vapid': 'generated' if generated else 'reused',
                      'backup': str(backup), 'device_delivery': 'unverified',
                      'at': datetime.now(timezone.utc).isoformat()}))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(f'Web Push 配置未完成：{type(error).__name__}；保留备份并检查本机服务日志，未输出凭据。', file=sys.stderr)
        raise SystemExit(1) from None
