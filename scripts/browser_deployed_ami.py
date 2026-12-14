"""Mobile browser acceptance for an authorized site; read keys from environment or stdin and redact output."""
import argparse
import json
import os
from pathlib import Path
import subprocess

try:
    from scripts.access_key import read_access_key
except ModuleNotFoundError:
    from access_key import read_access_key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', required=True, help='Authorized SignalDesk frontend/API base URL')
    parser.add_argument('--ntfy-url', default=os.environ.get('SIGNALDESK_E2E_NTFY_URL'), help='Authorized ntfy site root URL')
    parser.add_argument('--state', type=Path, required=True)
    args = parser.parse_args()
    if not args.ntfy_url:
        parser.error('Provide --ntfy-url or SIGNALDESK_E2E_NTFY_URL so acceptance is not entirely skipped')
    state = json.loads(args.state.read_text())
    assert state.get('complete'), 'Actual remote production has not passed; mocks cannot substitute for acceptance'
    password = read_access_key()
    root = Path(__file__).resolve().parents[1]
    output = args.state.resolve().parent
    log = output / '13-browser-public.log'
    assert not log.exists(), 'Browser evidence already exists and will not be overwritten'
    env = {**os.environ, 'SIGNALDESK_E2E_EXTERNAL': '1', 'SIGNALDESK_E2E_BASE_URL': args.base_url,
        'SIGNALDESK_E2E_NTFY_URL': args.ntfy_url,
        'AMI_DEPLOY_STATE': str(args.state.resolve()), 'AMI_E2E_PASSWORD': password, 'NEXT_TELEMETRY_DISABLED': '1'}
    result = subprocess.run(['npm','--prefix','frontend','run','test:e2e','--','deployed-private.spec.ts','--project=chromium','--output',str(output/'playwright-public')],
        cwd=root, env=env, text=True, capture_output=True, timeout=180)
    safe = (result.stdout + result.stderr).replace(password, '[REDACTED]')
    fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as file:
        file.write(safe)
    print(safe)
    if result.returncode:
        raise SystemExit(result.returncode)
    print('Public-site mobile sign-in, return navigation, completed projects, and downloads passed; no traces or raw keys were saved.')


if __name__ == '__main__':
    main()
