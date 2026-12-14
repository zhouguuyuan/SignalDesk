"""Connect the SignalDesk site for the first time; preserve existing public-site content and add only a separate import."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile


_HOST = re.compile(r"(?=.{1,253}\Z)(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)*[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\Z")


def run(command):
    subprocess.run(command, check=True)


def host_env(name):
    value = os.environ.get(name, "")
    if not _HOST.fullmatch(value):
        raise RuntimeError(f"Provide a site hostname without a scheme or path through {name}")
    return value


def render(path, replacements):
    text = path.read_text()
    for token, value in replacements.items():
        text = text.replace(token, value)
    if "{$SIGNALDESK_" in text:
        raise RuntimeError(f"Deployment template contains unresolved environment variables: {path}")
    return text.encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('release')
    args = parser.parse_args()
    if not re.fullmatch(r'\d{8}T\d{6}Z', args.release) or os.geteuid() != 0:
        raise RuntimeError('Run as root and provide a YYYYMMDDTHHMMSSZ release identifier')
    ami_host = host_env('SIGNALDESK_AMI_HOST')
    public_host = host_env('SIGNALDESK_PUBLIC_HOST')
    public_upstream = os.environ.get('SIGNALDESK_PUBLIC_UPSTREAM', '127.0.0.1:3001')
    if not re.fullmatch(r'[A-Za-z0-9_.:/-]+', public_upstream):
        raise RuntimeError('SIGNALDESK_PUBLIC_UPSTREAM contains unsafe characters')
    root = Path('/opt/ami/releases') / args.release
    target = Path('/etc/caddy/Caddyfile')
    before = target.read_bytes()
    upstream_marker = f'reverse_proxy {public_upstream}'.encode()
    if public_host.encode() not in before or upstream_marker not in before:
        raise RuntimeError('Existing public-site hostname and upstream are unverified; shared configuration will not be overwritten')
    stat = target.stat()
    backup = Path('/root/ami-backups') / args.release
    backup.mkdir(mode=0o700, parents=True, exist_ok=True)
    candidate = backup / 'Caddyfile.ami-candidate'
    if candidate.exists():
        raise RuntimeError('Activation has already been attempted for this release; it will not be replayed automatically')
    sites = Path('/etc/caddy/sites-enabled')
    sites.mkdir(exist_ok=True)
    own = sites / 'ami.caddy'
    if own.exists():
        raise RuntimeError('A site fragment already exists and will not be overwritten')
    ami_text = render(root / 'deploy/ami.caddy', {
        '{$SIGNALDESK_AMI_HOST}': ami_host,
    })
    with own.open('xb') as output:
        output.write(ami_text)
    os.chmod(own, 0o644)
    directive = b'import /etc/caddy/sites-enabled/*.caddy'
    marker = '\n\n# Independent SignalDesk site; public-site configuration is preserved\n'.encode()
    after = before if directive in before else before.rstrip() + marker + directive + b'\n'
    candidate.write_bytes(after)
    os.chmod(candidate, 0o600)
    run(['/usr/bin/caddy', 'validate', '--config', str(candidate), '--adapter', 'caddyfile'])
    if target.read_bytes() != before:
        raise RuntimeError('Shared configuration changed during another operation and will not be overwritten')
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as output:
        staged = Path(output.name)
        output.write(after)
    os.chmod(staged, stat.st_mode & 0o777)
    os.chown(staged, stat.st_uid, stat.st_gid)
    os.replace(staged, target)
    run(['systemctl', 'reload', 'caddy'])
    print(f'SignalDesk endpoint {ami_host} connected to shared Caddy; public-site configuration preserved.')


if __name__ == '__main__':
    main()
