"""Incrementally configure existing private ntfy Web Push; accept an authorized contact email through stdin JSON without creating accounts."""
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
        raise RuntimeError(f'{Path(args[0]).name} failed with exit code {result.returncode}')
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
        raise RuntimeError('SIGNALDESK_NTFY_PUBLIC_URL has an invalid port') from error
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
            or parsed.path.rstrip('/') not in ('', '/signaldesk') or parsed.query or parsed.fragment
            or port not in (None, 443)):
        raise RuntimeError('SIGNALDESK_NTFY_PUBLIC_URL must be an HTTPS URL with a root or /signaldesk path, without credentials or query parameters')
    # The application stores ntfy's origin as base-url; a browser-facing /signaldesk
    # URL is accepted but must resolve to that same exact site origin.
    return f'https://{parsed.hostname}'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backup-dir', type=Path, required=True)
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise RuntimeError('An authorized administrator must run this on the existing SignalDesk host')
    public_url = configured_base_url()
    contact = json.load(sys.stdin).get('contact_email', '')
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', contact):
        raise RuntimeError('A valid, explicitly authorized VAPID contact email is required')
    path = Path('/etc/ami/ntfy.yml')
    config = yaml.safe_load(path.read_text())
    if (config.get('auth-default-access') != 'deny-all' or config.get('enable-signup')
            or config.get('enable-login') or str(config.get('base-url', '')).rstrip('/') != public_url):
        raise RuntimeError('Existing private, key-only, or notification-site configuration does not match; permissions will not be expanded')
    if 'owner:signaldesk:ro' not in config.get('auth-access', []):
        raise RuntimeError('No existing read-only web ACL found; accounts will not be created on its behalf')
    args.backup_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
    backup = args.backup_dir / 'ntfy-before-webpush.yml'
    if not backup.exists():
        shutil.copy2(path, backup)
        os.chmod(backup, 0o600)
    public, private = config.get('web-push-public-key'), config.get('web-push-private-key')
    if bool(public) != bool(private):
        raise RuntimeError('Existing VAPID keys are incomplete; automatic rotation is refused')
    generated = not public
    if generated:
        output = run('/opt/ami/runtime/bin/ntfy', 'webpush', 'keys')
        keys = dict(re.findall(r'(?m)^\s*(web-push-(?:public|private)-key):\s*(\S+)\s*$', output))
        if not all(re.fullmatch(r'[A-Za-z0-9_-]{40,160}', keys.get(name, ''))
                   for name in ('web-push-public-key', 'web-push-private-key')):
            raise RuntimeError('ntfy VAPID key generation did not match the contract')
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
        print(f'Web Push configuration incomplete: {type(error).__name__}. Retain backups and inspect local service logs; no credentials were printed.', file=sys.stderr)
        raise SystemExit(1) from None
