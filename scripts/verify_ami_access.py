"""Verify three-member permissions on two protected sites; read keys from environment or stdin without echoing them."""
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
    parser.add_argument('--ami-url', required=True, help='Authorized SignalDesk URL')
    parser.add_argument('--public-url', required=True, help='Anonymous public-site URL')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--ntfy-url', default='http://127.0.0.1:18090')
    args = parser.parse_args()
    assert not args.output.exists(), 'Verification records already exist and will not be overwritten'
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
            assert response.status_code == 200, f'Unexpected sign-in status for {username}'
            assert response.json()['user']['username'] == username
            cookie = response.headers.get('set-cookie', '').lower()
            assert 'secure' in cookie and 'httponly' in cookie and 'samesite=lax' in cookie
            assert browser.get(base + '/api/events').status_code == 200
            assert browser.post(base + '/api/jobs/fixture-does-not-exist/retry').status_code == 403
            report['ami'][username] = 'Designated-key sign-in, session, and CSRF checks passed'
        browser.cookies.clear()
        for username, secret in [('owner', 'fixture-wrong-password'), ('fourth-user-not-created', password)]:
            assert browser.post(base + '/api/auth/login', json={'username': username, 'password': secret}).status_code == 401
        report['ami']['anonymous_wrong_password_fourth_user'] = 'Denied'
    ntfy_proxy = None if args.ntfy_url.startswith('http://127.') else 'http://127.0.0.1:7890'
    with httpx.Client(proxy=ntfy_proxy, trust_env=False, timeout=15, follow_redirects=False) as notify:
        base = args.ntfy_url
        assert notify.get(base + '/signaldesk/json?poll=1').status_code in (401, 403)
        assert notify.post(base + '/signaldesk', content='Permission test; must not be published').status_code in (401, 403)
        for username in ('owner', 'editor1', 'editor2'):
            account = notify.get(base + '/v1/account', auth=(username, password))
            assert account.status_code == 200, f'Unexpected ntfy sign-in status for {username}'
            assert account.json()['username'] == username
            assert notify.get(base + '/signaldesk/json?poll=1', auth=(username, password)).status_code == 200
            assert notify.post(base + '/signaldesk', content='Read-only permission test; must not be published', auth=(username, password)).status_code in (401, 403)
            report['ntfy'][username] = 'Designated-key sign-in; read access allowed and writes denied'
        for username, secret in [('owner', 'fixture-wrong-password'), ('fourth-user-not-created', password)]:
            assert notify.get(base + '/v1/account', auth=(username, secret)).status_code in (401, 403)
        report['ntfy']['anonymous_wrong_password_fourth_user'] = 'Denied'
        report['ntfy']['transport'] = 'Internal encrypted SSH forwarding' if ntfy_proxy is None else 'Public HTTPS'
    with args.output.open('x') as output:
        json.dump(report, output, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(f'Permission acceptance failed: {type(error).__name__}. Request credentials and response bodies were not printed.')
        raise SystemExit(1) from None
