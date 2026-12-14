import io
from pathlib import Path
import sys

import pytest

from scripts import (
    access_key, browser_deployed_ami, create_deployment_credentials,
    smoke_deployed_ami, verify_ami_access, verify_key_sites,
)


ROOT = Path(__file__).resolve().parents[2]


def test_access_key_prefers_environment_without_reading_stdin():
    assert access_key.read_access_key(environ={'SIGNALDESK_ACCESS_KEY': 'env-key'}, stdin=io.StringIO()) == 'env-key'


def test_access_key_accepts_one_explicit_stdin_line():
    assert access_key.read_access_key(environ={}, stdin=io.StringIO('stdin-key\n')) == 'stdin-key'


def test_access_key_rejects_empty_input():
    with pytest.raises(RuntimeError, match='SIGNALDESK_ACCESS_KEY'):
        access_key.read_access_key(environ={}, stdin=io.StringIO('\n'))


@pytest.mark.parametrize('entrypoint', [
    smoke_deployed_ami, browser_deployed_ami, verify_ami_access, verify_key_sites,
])
def test_deployed_urls_are_required(monkeypatch, entrypoint):
    monkeypatch.setattr(sys, 'argv', [entrypoint.__name__])
    with pytest.raises(SystemExit):
        entrypoint.main()


def test_public_scripts_do_not_import_private_session_reader():
    scripts = ROOT / 'scripts'
    for path in scripts.glob('*.py'):
        if path.name == 'local_ami_credentials.py':
            continue
        source = path.read_text(encoding='utf-8')
        assert 'local_ami_credentials' not in source
        assert 'specified_password' not in source


@pytest.mark.parametrize('entrypoint, extra', [
    (verify_key_sites, ['--output', 'unused-output']),
    (browser_deployed_ami, ['--state', 'unused-state.json']),
])
def test_browser_wrappers_require_notification_target_before_side_effects(monkeypatch, entrypoint, extra):
    monkeypatch.delenv('SIGNALDESK_E2E_NTFY_URL', raising=False)
    monkeypatch.setattr(sys, 'argv', [entrypoint.__name__, '--base-url', 'https://ami.example.com', *extra])
    monkeypatch.setattr(entrypoint, 'read_access_key', lambda: pytest.fail('Do not read the key when the target is missing'))
    with pytest.raises(SystemExit) as error:
        entrypoint.main()
    assert error.value.code == 2


def test_deployment_material_has_legal_producer_without_plaintext_key(monkeypatch, tmp_path):
    from types import SimpleNamespace
    import json

    module = create_deployment_credentials
    key = 'fixture-access-key-only'
    calls = []
    monkeypatch.setattr(module, 'PasswordHasher', lambda: SimpleNamespace(hash=lambda _: '$argon2id$fixture'))

    def run(command, **kwargs):
        calls.append((command, kwargs))
        assert key not in command
        output = '$2b$12$' + 'A' * 53 if command[1:] == ['user', 'hash'] else 'tk_' + 'x' * 32
        return SimpleNamespace(returncode=0, stdout=output, stderr='')

    monkeypatch.setattr(module.subprocess, 'run', run)
    result = module.build_material(key, Path('/trusted/ntfy'), tmp_path)
    assert len(result['app_users']) == 3
    assert len(result['ntfy_auth_users']) == 4
    assert result['publish_token'].startswith('tk_')
    assert key not in json.dumps(result)
    assert len(calls) == 5


def test_deployment_material_file_is_private_and_never_overwritten(monkeypatch, tmp_path):
    import json
    import stat

    module = create_deployment_credentials
    target = tmp_path / 'bootstrap.json'
    material = {'app_users': [], 'ntfy_auth_users': [], 'publish_token': 'fixture-token'}
    monkeypatch.setattr(module, 'read_access_key', lambda: 'fixture-access-key-only')
    monkeypatch.setattr(module, 'build_material', lambda *args: material)
    monkeypatch.setattr(sys, 'argv', ['create_deployment_credentials', '--ntfy', sys.executable,
                                    '--output', str(target)])
    module.main()
    assert json.loads(target.read_text()) == material
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    with pytest.raises(SystemExit):
        module.main()
    assert json.loads(target.read_text()) == material
