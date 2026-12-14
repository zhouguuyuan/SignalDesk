import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from backend.contracts import ContentPlan, ContentVariant, EvidenceSource, Fact, ResearchReport, Scene, NotConfigured
from backend.pipeline.narration import validate_narration_change
from backend.plugins import list_plugins, render_presentation
from backend.plugins.registry import PluginSpec, _run_command, synthesize_audio


def test_list_plugins_hides_manifest_secrets(tmp_path, monkeypatch):
    manifest = tmp_path / "plugins.json"
    manifest.write_text(json.dumps({"plugins": [{
        "id": "demo", "name": "Demo", "version": "1", "capabilities": ["ppt"],
        "command": ["/secret/command"], "url": "https://private.invalid", "token_ref": "PRIVATE_TOKEN",
    }]}), encoding="utf-8")
    monkeypatch.setenv("SIGNALDESK_PLUGIN_CONFIG_FILE", str(manifest))
    item = next(item for item in list_plugins() if item["id"] == "demo")
    assert item["name"] == "Demo"
    assert "command" not in item and "url" not in item and "token_ref" not in item


def _plan():
    variants = {
        key: ContentVariant(duration_seconds=seconds, scenes=[Scene(
            id=f"scene-{key}", duration_seconds=seconds, layout="overview", headline="Headline", narration="Narration",
        )])
        for key, seconds in (("60s", 60), ("90s", 90), ("5min", 300))
    }
    return ContentPlan(event_id="event", report_id="report", title="Headline", hook="Opening", variants=variants)


def test_presenton_downloads_same_host_pptx_path(tmp_path, monkeypatch):
    received = {}
    pptx = b"PK\\x03\\x04mock-pptx"

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            received["body"] = self.rfile.read(int(self.headers["Content-Length"]))
            body = json.dumps({"pptx_path": "/download/result.pptx"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path != "/download/result.pptx":
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.openxmlformats-officedocument.presentationml.presentation")
            self.send_header("Content-Length", str(len(pptx)))
            self.end_headers()
            self.wfile.write(pptx)

        def log_message(self, *_args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        manifest = tmp_path / "plugins.json"
        manifest.write_text(json.dumps({"plugins": [{
            "id": "presenton", "name": "Presenton", "version": "1", "capabilities": ["ppt"],
            "url": f"http://127.0.0.1:{server.server_port}",
        }]}), encoding="utf-8")
        monkeypatch.setenv("SIGNALDESK_PLUGIN_CONFIG_FILE", str(manifest))
        files = render_presentation("presenton", _plan(), ResearchReport(event_id="event", summary="Summary"), tmp_path / "out")
        assert (tmp_path / "out" / "presentation" / "presenton.pptx").read_bytes() == pptx
        assert b'"export_as": "pptx"' in received["body"]
        assert files[0]["kind"] == "presentation"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _report():
    source = EvidenceSource(id="source", url="https://example.invalid", title="Source", excerpt="Confirmed")
    fact = Fact(id="fact", text="Confirmed", source_ids=["source"], quotes={"source": "Confirmed"}, status="confirmed")
    return ResearchReport(event_id="event", summary="Summary", confirmed_facts=[fact], sources=[source])


def test_command_plugin_executes_with_json_protocol():
    spec = PluginSpec("command", "Command", "1", ("ppt",), command=(sys.executable, "-c", "import json; print(json.dumps({'ok': True}))"))
    assert _run_command(spec, {"operation": "test"}) == {"ok": True}


def test_command_plugin_rejects_invalid_json_and_timeout():
    invalid = PluginSpec("invalid", "Invalid", "1", ("ppt",), command=(sys.executable, "-c", "print('not-json')"))
    with pytest.raises(ValueError, match="did not return JSON"):
        _run_command(invalid, {})
    timeout = PluginSpec("timeout", "Timeout", "1", ("ppt",), command=(sys.executable, "-c", "import time; time.sleep(1)"))
    with pytest.raises(RuntimeError, match="timed out"):
        _run_command(timeout, {}, timeout=0.05)


def test_command_timeout_starts_before_large_payload_to_non_reader():
    spec = PluginSpec("blocked", "Blocked", "1", ("ppt",), command=(sys.executable, "-c", "import time; time.sleep(1)"))
    with pytest.raises(RuntimeError, match="timed out"):
        _run_command(spec, {"payload": "x" * (2 * 1024 * 1024)}, timeout=0.05)


def test_narration_validation_allows_only_narration_changes():
    source = _report()
    previous = ContentPlan(
        event_id="event", report_id="report", title="Headline", hook="Opening",
        variants={key: ContentVariant(duration_seconds=seconds, scenes=[Scene(
            id=f"scene-{key}", duration_seconds=seconds, layout="overview", headline="Headline", narration="Original narration",
            source_ids=["source"], fact_ids=["fact"],
        )]) for key, seconds in (("60s", 60), ("90s", 90), ("5min", 300))},
    )
    updated = previous.model_copy(deep=True)
    updated.variants["90s"].scenes[0].narration = "New narration"
    assert validate_narration_change(previous, updated, source) is updated
    invalid = previous.model_copy(deep=True)
    invalid.variants["90s"].scenes[0].headline = "Illegal edit"
    with pytest.raises(ValueError, match="may change only narration"):
        validate_narration_change(previous, invalid, source)


def test_builtin_tts_is_explicitly_not_configured(tmp_path):
    with pytest.raises(NotConfigured, match="TTS is not configured"):
        synthesize_audio("builtin", _plan(), ResearchReport(event_id="event", summary="Summary"), tmp_path)
