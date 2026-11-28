"""已授权站点的手机浏览器验收；密钥来自环境或标准输入并脱敏输出。"""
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
    parser.add_argument('--base-url', required=True, help='已授权 AMI 前端/API base URL')
    parser.add_argument('--ntfy-url', default=os.environ.get('SIGNALDESK_E2E_NTFY_URL'), help='已授权 ntfy 站点根 URL')
    parser.add_argument('--state', type=Path, required=True)
    args = parser.parse_args()
    if not args.ntfy_url:
        parser.error('请提供 --ntfy-url 或 SIGNALDESK_E2E_NTFY_URL，避免跳过全部验收')
    state = json.loads(args.state.read_text())
    assert state.get('complete'), '远端真实生产尚未通过，不以 mock 替代'
    password = read_access_key()
    root = Path(__file__).resolve().parents[1]
    output = args.state.resolve().parent
    log = output / '13-browser-public.log'
    assert not log.exists(), '已有浏览器证据，不覆盖'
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
    print('真实公网手机浏览器登录、回跳、已完成工程与下载通过；未保存 trace 或原始密钥。')


if __name__ == '__main__':
    main()
