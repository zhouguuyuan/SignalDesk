"""验证两个受保护子站的三人权限；密钥来自环境或标准输入，不回显。"""
import argparse
import json
from pathlib import Path

import httpx

try:
    from scripts.access_key import read_access_key
except ModuleNotFoundError:
    from access_key import read_access_key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ami-url', required=True, help='已授权 AMI URL')
    parser.add_argument('--public-url', required=True, help='匿名公开站点 URL')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--ntfy-url', default='http://127.0.0.1:18090')
    args = parser.parse_args()
    assert not args.output.exists(), '已有验证记录，不覆盖'
    password = read_access_key()
    report = {'ami': {}, 'ntfy': {}, 'public_site': {}}
    with httpx.Client(proxy='http://127.0.0.1:7890', trust_env=False, timeout=30, follow_redirects=False) as browser:
        assert browser.get(args.public_url).status_code == 200
        report['public_site']['anonymous_https'] = 200
        base = args.ami_url
        assert browser.get(base + '/api/events').status_code == 401
        assert browser.post(base + '/api/auth/register', json={}).status_code == 404
        for username in ('owner', 'editor1', 'editor2'):
            browser.cookies.clear()
            response = browser.post(base + '/api/auth/login', json={'username': username, 'password': password})
            assert response.status_code == 200, f'{username} 登录状态异常'
            assert response.json()['user']['username'] == username
            cookie = response.headers.get('set-cookie', '').lower()
            assert 'secure' in cookie and 'httponly' in cookie and 'samesite=lax' in cookie
            assert browser.get(base + '/api/events').status_code == 200
            assert browser.post(base + '/api/jobs/fixture-does-not-exist/retry').status_code == 403
            report['ami'][username] = '指定密钥登录、会话与 CSRF 检查通过'
        browser.cookies.clear()
        for username, secret in [('owner', 'fixture-wrong-password'), ('fourth-user-not-created', password)]:
            assert browser.post(base + '/api/auth/login', json={'username': username, 'password': secret}).status_code == 401
        report['ami']['anonymous_wrong_password_fourth_user'] = '拒绝'
    ntfy_proxy = None if args.ntfy_url.startswith('http://127.') else 'http://127.0.0.1:7890'
    with httpx.Client(proxy=ntfy_proxy, trust_env=False, timeout=15, follow_redirects=False) as notify:
        base = args.ntfy_url
        assert notify.get(base + '/signaldesk/json?poll=1').status_code in (401, 403)
        assert notify.post(base + '/signaldesk', content='权限测试，不应被发布').status_code in (401, 403)
        for username in ('owner', 'editor1', 'editor2'):
            account = notify.get(base + '/v1/account', auth=(username, password))
            assert account.status_code == 200, f'ntfy {username} 登录状态异常'
            assert account.json()['username'] == username
            assert notify.get(base + '/signaldesk/json?poll=1', auth=(username, password)).status_code == 200
            assert notify.post(base + '/signaldesk', content='只读权限测试，不应被发布', auth=(username, password)).status_code in (401, 403)
            report['ntfy'][username] = '指定密钥登录、可读不可写'
        for username, secret in [('owner', 'fixture-wrong-password'), ('fourth-user-not-created', password)]:
            assert notify.get(base + '/v1/account', auth=(username, secret)).status_code in (401, 403)
        report['ntfy']['anonymous_wrong_password_fourth_user'] = '拒绝'
        report['ntfy']['transport'] = '内部 SSH 加密转发' if ntfy_proxy is None else '公网 HTTPS'
    with args.output.open('x') as output:
        json.dump(report, output, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(f'权限验收未通过：{type(error).__name__}；未输出请求凭据或响应体。')
        raise SystemExit(1) from None
