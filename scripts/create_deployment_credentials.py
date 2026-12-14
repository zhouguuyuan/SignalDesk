"""Generate initial deployment material from explicit input without reading sessions, networking, or changing services."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import subprocess

from argon2 import PasswordHasher

try:
    from scripts.access_key import read_access_key
except ModuleNotFoundError:
    from access_key import read_access_key


def build_material(key: str, ntfy: Path, home: Path) -> dict:
    if len(key) < 12 or any(c.isspace() for c in key):
        raise ValueError('Access keys must contain at least 12 characters and no whitespace')
    environment = {'PATH': os.defpath, 'HOME': str(home)}

    def ntfy_hash(password):
        result = subprocess.run(
            [str(ntfy), 'user', 'hash'], input=password + '\n' + password + '\n',
            env={**environment, 'NTFY_PASSWORD': password}, text=True,
            capture_output=True, timeout=20,
        )
        hashes = re.findall(r'\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}', result.stdout)
        if result.returncode or len(hashes) != 1 or password in result.stdout or password in result.stderr:
            raise RuntimeError('ntfy hash generation failed; tool output suppressed and deployment material not saved')
        return hashes[0]

    hasher = PasswordHasher()
    users, ntfy_users = [], []
    for name, role in [('owner', 'admin'), ('editor1', 'editor'), ('editor2', 'editor')]:
        users.append({'username': name, 'role': role, 'password_hash': hasher.hash(key)})
        ntfy_users.append(f'{name}:{ntfy_hash(key)}:user')
    ntfy_users.append(f'ami-publisher:{ntfy_hash(secrets.token_urlsafe(32))}:user')
    result = subprocess.run(
        [str(ntfy), 'token', 'generate'], env=environment, text=True,
        capture_output=True, timeout=10,
    )
    tokens = re.findall(r'tk_[A-Za-z0-9]{20,80}', result.stdout)
    if result.returncode or len(tokens) != 1:
        raise RuntimeError('ntfy token generation failed; tool output suppressed and deployment material not saved')
    return {'app_users': users, 'ntfy_auth_users': ntfy_users, 'publish_token': tokens[0]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ntfy', type=Path, required=True, help='Verified ntfy executable')
    parser.add_argument('--output', type=Path, required=True, help='New private JSON file with mode 0600; never commit it')
    args = parser.parse_args()
    ntfy = args.ntfy.resolve()
    output = args.output.resolve()
    if not ntfy.is_file() or not os.access(ntfy, os.X_OK):
        parser.error('--ntfy must point to an installed, executable ntfy')
    if output.exists():
        parser.error('The output file already exists and will not be overwritten')
    key = read_access_key()
    output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    material = build_material(key, ntfy, output.parent)
    fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as stream:
        json.dump(material, stream)
    print('Initial deployment material written with mode 0600; contains only hashes and internal tokens, never plaintext access keys.')


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, ValueError) as error:
        raise SystemExit(f'Deployment material generation failed: {type(error).__name__}. No keys or raw tool output were printed.') from None
