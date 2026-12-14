"""Finalize key-only deployment; process restricted configuration only on the host without printing credentials."""
import grp
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import urllib.request

import yaml


_HOST = re.compile(r"(?=.{1,253}\Z)(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)*[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\Z")


def run(*args):
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"{Path(args[0]).name} returned {result.returncode}")
    return result.stdout


def ntfy_host():
    value = os.environ.get('SIGNALDESK_NTFY_HOST', '')
    if not _HOST.fullmatch(value):
        raise RuntimeError('Provide a notification hostname without a scheme or path through SIGNALDESK_NTFY_HOST')
    return value


def render_ntfy(path, host):
    text = path.read_text().replace('{$SIGNALDESK_NTFY_HOST}', host)
    if '{$SIGNALDESK_' in text:
        raise RuntimeError('Notification site template contains unresolved environment variables')
    return text


def main():
    if os.geteuid() != 0:
        raise RuntimeError('Run as root')
    host = ntfy_host()
    release = Path('/opt/ami/current').resolve()
    # The current web source already uses key-only access; web-key is only for historical-version migration.
    legacy_web = release / 'web-key'
    if not (release / 'web/server.js').is_file():
        raise RuntimeError('Built web/server.js is missing; stop without modifying configuration')
    if legacy_web.exists() and (not (legacy_web / 'server.js').is_file() or (release / 'web-before-key').exists()):
        raise RuntimeError('Unexpected legacy frontend migration-directory state; stop without overwriting it')
    backup = Path('/root/ami-backups') / release.name / 'key-only'
    backup.mkdir(mode=0o700)
    env_path = Path('/etc/ami/ami.env')
    ntfy_path = Path('/etc/ami/ntfy.yml')
    site_path = Path('/etc/caddy/sites-enabled/ntfy.caddy')
    for path in (env_path, ntfy_path):
        shutil.copy2(path, backup / path.name)
    if site_path.exists():
        shutil.copy2(site_path, backup / site_path.name)
    config = yaml.safe_load(ntfy_path.read_text())
    assert config['auth-default-access'] == 'deny-all'
    assert 'owner:signaldesk:ro' in config['auth-access']
    assert not config['enable-signup']
    token = run('/opt/ami/runtime/bin/ntfy', 'token', 'generate').strip()
    assert re.fullmatch(r'tk_[A-Za-z0-9]{20,64}', token)
    config['auth-tokens'].append(f'owner:{token}:Read-only web proxy')
    config['enable-login'] = False
    reader = Path('/etc/caddy/ami-ntfy-reader.conf')
    assert not reader.exists()
    fd = os.open(reader, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
    with os.fdopen(fd, 'w') as output:
        output.write(f'header_up Authorization "Bearer {token}"\n')
    os.chown(reader, 0, grp.getgrnam('caddy').gr_gid)
    os.chmod(reader, 0o640)
    # Preserve file permissions; content contains hashes and independent program tokens, never a plaintext team key.
    ntfy_path.write_text(yaml.safe_dump(config, allow_unicode=True))
    with env_path.open('a') as output:
        output.write('\nSIGNALDESK_SHARED_KEY_ONLY=true\nSIGNALDESK_SHARED_KEY_USERNAME=owner\n')
    run('systemctl', 'restart', 'ami-api', 'ami-ntfy')
    deadline = time.monotonic() + 45
    while True:
        try:
            with urllib.request.urlopen('http://127.0.0.1:8188/api/health', timeout=3) as response:
                assert response.status == 200
            break
        except Exception:
            if time.monotonic() >= deadline:
                raise RuntimeError('SignalDesk API did not become healthy within 45 seconds') from None
            time.sleep(1)
    site_path.write_text(render_ntfy(release / 'deploy/ntfy.caddy', host))
    run('/usr/bin/caddy', 'validate', '--config', '/etc/caddy/Caddyfile', '--adapter', 'caddyfile')
    run('systemctl', 'reload', 'caddy')
    if legacy_web.exists():
        run('systemctl', 'stop', 'ami-frontend')
        (release / 'web').rename(release / 'web-before-key')
        legacy_web.rename(release / 'web')
        run('systemctl', 'start', 'ami-frontend')
    print('Key-only API, private ntfy proxy, and new frontend deployed; the public site was not restarted.')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(f'Key-only deployment incomplete: {type(error).__name__}. Preserve current state and backups; do not blindly replay the entire deployment.', file=sys.stderr)
        raise SystemExit(1) from None
