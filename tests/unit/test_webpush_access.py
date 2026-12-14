import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.api import key_portal, main


@pytest.mark.parametrize('tag', [
    '<link rel="manifest" href="/manifest.webmanifest">',
    '<link href="/manifest.webmanifest" rel="manifest" />',
    "<link rel='manifest' href='/manifest.webmanifest' crossorigin='anonymous'>",
])
def test_manifest_uses_authenticated_fetch_without_changing_app(tag):
    html = '<html><head>' + tag + '<script src="/config.js"></script></head><body>Native app</body></html>'
    result = key_portal.credentialed_manifest(html)
    assert result.count('crossorigin="use-credentials"') == 1
    assert 'anonymous' not in result
    assert '<script src="/config.js"></script>' in result
    assert '<body>Native app</body>' in result


@pytest.mark.parametrize('html', ['<html>Manifest missing</html>', '<link rel="manifest"><link rel="manifest">'])
def test_unexpected_upstream_document_is_actionable_error(html):
    with pytest.raises(HTTPException) as error:
        key_portal.credentialed_manifest(html)
    assert error.value.status_code == 502


def test_anonymous_app_document_still_requires_session():
    response = TestClient(main.app).get('/api/auth/ntfy/document')
    assert response.status_code == 401


def test_authenticated_document_only_fetches_fixed_loopback_shell(monkeypatch):
    checked = []
    monkeypatch.setattr(key_portal, 'current_user', lambda request: checked.append(request.method))
    original_client = httpx.AsyncClient

    def upstream(request):
        assert str(request.url) == 'http://127.0.0.1:8090/signaldesk'
        assert 'authorization' not in request.headers
        return httpx.Response(200, text='<link rel="manifest" href="/manifest.webmanifest">', headers={
            'Content-Type': 'text/html', 'Content-Security-Policy': "default-src 'self'"})

    monkeypatch.setattr(key_portal.httpx, 'AsyncClient', lambda **kwargs: original_client(
        transport=httpx.MockTransport(upstream)))
    response = TestClient(main.app).get('/api/auth/ntfy/document?url=https://example.org/private')
    assert response.status_code == 200
    assert checked == ['GET']
    assert 'crossorigin="use-credentials"' in response.text
    assert response.headers['content-security-policy'] == "default-src 'self'"
    assert response.headers['cache-control'] == 'private, no-store'
