from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]


def load_module(name, path):
    spec = spec_from_file_location(name, ROOT / path)
    module = module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


activate_first = load_module('activate_first', 'deploy/activate-first.py')
configure_webpush = load_module('configure_webpush', 'deploy/configure-webpush.py')


def test_render_replaces_all_deployment_tokens(tmp_path):
    template = tmp_path / 'site.caddy'
    template.write_text('{$SIGNALDESK_AMI_HOST}\nreverse_proxy 127.0.0.1:3100\n')

    rendered = activate_first.render(template, {'{$SIGNALDESK_AMI_HOST}': 'ami.example.com'})

    assert rendered == b'ami.example.com\nreverse_proxy 127.0.0.1:3100\n'


def test_render_rejects_unresolved_environment_tokens(tmp_path):
    template = tmp_path / 'site.caddy'
    template.write_text('{$SIGNALDESK_AMI_HOST}\n{$SIGNALDESK_NTFY_HOST}\n')

    with pytest.raises(RuntimeError, match='unresolved environment variables'):
        activate_first.render(template, {'{$SIGNALDESK_AMI_HOST}': 'ami.example.com'})


@pytest.mark.parametrize('value', [
    'https://ntfy.example.com',
    'https://ntfy.example.com/',
    'https://ntfy.example.com/signaldesk',
    'https://ntfy.example.com/signaldesk/',
    'https://ntfy.example.com:443/signaldesk',
])
def test_configured_base_url_accepts_site_root_or_topic(monkeypatch, value):
    monkeypatch.setenv('SIGNALDESK_NTFY_PUBLIC_URL', value)

    assert configure_webpush.configured_base_url() == 'https://ntfy.example.com'


@pytest.mark.parametrize('value', [
    'http://ntfy.example.com/signaldesk',
    'https://user:password@ntfy.example.com/signaldesk',
    'https://ntfy.example.com/other',
    'https://ntfy.example.com/signaldesk?poll=1',
    'https://ntfy.example.com:8443/signaldesk',
])
def test_configured_base_url_rejects_unsafe_or_wrong_site(monkeypatch, value):
    monkeypatch.setenv('SIGNALDESK_NTFY_PUBLIC_URL', value)

    with pytest.raises(RuntimeError):
        configure_webpush.configured_base_url()
