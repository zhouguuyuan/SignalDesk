"""Minimal plugin registry and JSON/stdin command protocol."""
from __future__ import annotations

import base64
import binascii
import json
import mimetypes
import os
import signal
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

from backend.contracts import ContentPlan, NotConfigured, ResearchReport
from backend.content.planner import validate_plan_against_report

_MANIFEST_ENV = "SIGNALDESK_PLUGIN_CONFIG_FILE"
_SAFE_ENV = {
    "PATH": os.environ.get("PATH", ""),
    "LANG": os.environ.get("LANG", "C.UTF-8"),
    "LC_ALL": os.environ.get("LC_ALL", "C.UTF-8"),
}


@dataclass(frozen=True)
class PluginSpec:
    id: str
    name: str
    version: str
    capabilities: tuple[str, ...]
    license: str | None = None
    command: tuple[str, ...] | None = None
    url: str | None = None
    token_ref: str | None = None

    @classmethod
    def from_mapping(cls, value: dict[str, Any]) -> "PluginSpec":
        plugin_id = str(value.get("id") or "").strip()
        if not plugin_id or plugin_id in {"builtin", ".."}:
            raise ValueError("Invalid or reserved plugin ID")
        command = value.get("command")
        if isinstance(command, str):
            # The manifest must explicitly provide argv; strings are never interpreted through a shell.
            command = (command,)
        elif isinstance(command, list) and all(isinstance(x, str) and x for x in command):
            command = tuple(command)
        elif command is not None:
            raise ValueError(f"Plugin {plugin_id} command must be a string or argv array")
        return cls(
            id=plugin_id,
            name=str(value.get("name") or plugin_id),
            version=str(value.get("version") or "unknown"),
            capabilities=tuple(str(x) for x in value.get("capabilities", []) if isinstance(x, str)),
            license=str(value["license"]) if value.get("license") is not None else None,
            command=command,
            url=str(value["url"]) if value.get("url") else None,
            token_ref=str(value["token_ref"]) if value.get("token_ref") else None,
        )


def load_plugin_manifest() -> dict[str, PluginSpec]:
    """Read the administrator manifest; return an empty registry when unconfigured, never arbitrary UI-provided paths."""
    path_value = os.environ.get(_MANIFEST_ENV, "").strip()
    if not path_value:
        return {}
    path = Path(path_value).expanduser()
    if not path.is_file():
        raise NotConfigured(f"Plugin manifest not found: {path}")
    try:
        text = path.read_text(encoding="utf-8")
        try:
            raw = json.loads(text)
        except json.JSONDecodeError:
            try:
                import yaml
                raw = yaml.safe_load(text)
            except Exception as exc:
                raise NotConfigured("Plugin manifest is not valid JSON/YAML") from exc
    except OSError as exc:
        raise NotConfigured("Plugin manifest is not valid JSON/YAML") from exc
    entries = raw.get("plugins", raw) if isinstance(raw, dict) else raw
    if not isinstance(entries, list):
        raise ValueError("Plugin manifest must contain a plugins array")
    result: dict[str, PluginSpec] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Plugin manifest entries must be objects")
        spec = PluginSpec.from_mapping(entry)
        if spec.id in result:
            raise ValueError(f"Duplicate plugin ID: {spec.id}")
        result[spec.id] = spec
    return result


def list_plugins() -> list[dict[str, Any]]:
    """Return only public frontend metadata, without exposing command, URL, or token_ref."""
    # video-compose is bundled with the source and enables only a trusted local implementation, without downloading marketplace code.
    seen = {"builtin", "video-compose"}
    result = [
        {"id": "builtin", "name": "SignalDesk built-in plugins", "version": "1", "capabilities": ["ppt", "narration"]},
        {"id": "video-compose", "name": "Slides and narration to video", "title": "Slides and narration to video", "version": "bundled", "capabilities": ["video"]},
    ]
    for spec in load_plugin_manifest().values():
        if spec.id in seen:
            continue
        seen.add(spec.id)
        result.append({"id": spec.id, "name": spec.name, "version": spec.version, "capabilities": list(spec.capabilities), "license": spec.license})
    return result


def _spec(plugin_id: str, capability: str) -> PluginSpec:
    if plugin_id == "builtin":
        return PluginSpec("builtin", "SignalDesk built-in renderer", "1", (capability,))
    spec = load_plugin_manifest().get(plugin_id)
    if spec is None or capability not in spec.capabilities:
        raise NotConfigured(f"Plugin {plugin_id!r} has no registered capability={capability!r}")
    return spec


def _checked_files(payload: Any, root: Path) -> list[dict[str, Any]]:
    files = payload.get("files") if isinstance(payload, dict) else None
    if not isinstance(files, list):
        raise ValueError("Plugin output is missing files")
    root = root.resolve()
    checked: list[dict[str, Any]] = []
    for item in files:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            raise ValueError("Invalid plugin file entry")
        raw_path = Path(item["path"])
        path = raw_path if raw_path.is_absolute() else root / raw_path
        if path.is_symlink():
            raise ValueError("Plugins must not declare symlink files")
        path = path.resolve()
        if path != root and root not in path.parents:
            raise ValueError("Plugin output escapes the export directory")
        if not path.is_file():
            raise ValueError("The plugin declared a missing file or symlink")
        checked.append({
            "kind": str(item.get("kind") or path.stem),
            "path": str(path),
            "media_type": str(item.get("media_type") or mimetypes.guess_type(path.name)[0] or "application/octet-stream"),
            "size": path.stat().st_size,
        })
    return checked


_PLUGIN_OUTPUT_LIMIT = 4 * 1024 * 1024


def _terminate_process(process: subprocess.Popen[bytes]) -> None:
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=5)
    except (ProcessLookupError, subprocess.TimeoutExpired):
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


def _run_command(spec: PluginSpec, payload: dict[str, Any], *, timeout: int = 120) -> dict[str, Any]:
    """Execute a trusted manifest command; stream output to a temporary file with size limits enforced during execution."""
    if not spec.command:
        raise NotConfigured(f"Plugin {spec.id} has no configured command")
    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    with tempfile.TemporaryDirectory(prefix="signaldesk-plugin-") as cwd:
        stdin_file = tempfile.NamedTemporaryFile(prefix="stdin-", dir=cwd, delete=False)
        stdout_file = tempfile.NamedTemporaryFile(prefix="stdout-", dir=cwd, delete=False)
        stderr_file = tempfile.NamedTemporaryFile(prefix="stderr-", dir=cwd, delete=False)
        stdin_file.write(encoded)
        stdin_file.flush()
        stdin_file.seek(0)
        try:
            process = subprocess.Popen(
                list(spec.command), stdin=stdin_file, stdout=stdout_file, stderr=stderr_file,
                shell=False, cwd=cwd, env=_SAFE_ENV, start_new_session=True,
            )
            stdin_file.close()
            stdout_file.close()
            stderr_file.close()
            deadline = time.monotonic() + timeout
            while process.poll() is None:
                if time.monotonic() > deadline:
                    _terminate_process(process)
                    raise RuntimeError(f"Plugin {spec.id} timed out")
                if os.path.getsize(stdout_file.name) > _PLUGIN_OUTPUT_LIMIT or os.path.getsize(stderr_file.name) > _PLUGIN_OUTPUT_LIMIT:
                    _terminate_process(process)
                    raise RuntimeError(f"Plugin {spec.id} output exceeds the 4 MiB limit")
                time.sleep(0.05)
            if os.path.getsize(stdout_file.name) > _PLUGIN_OUTPUT_LIMIT or os.path.getsize(stderr_file.name) > _PLUGIN_OUTPUT_LIMIT:
                raise RuntimeError(f"Plugin {spec.id} output exceeds the 4 MiB limit")
            stdout = Path(stdout_file.name).read_bytes().decode("utf-8")
            stderr = Path(stderr_file.name).read_bytes().decode("utf-8", errors="replace")
        except FileNotFoundError as exc:
            raise NotConfigured(f"Plugin command unavailable: {spec.command[0]}") from exc
        finally:
            for handle in (stdin_file, stdout_file, stderr_file):
                try:
                    handle.close()
                except OSError:
                    pass
    if process.returncode:
        detail = stderr.strip()[-1000:]
        raise RuntimeError(f"Plugin {spec.id} failed ({process.returncode}): {detail}")
    try:
        value = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Plugin {spec.id} did not return JSON") from exc
    if not isinstance(value, dict):
        raise ValueError(f"Plugin {spec.id} must return an object")
    return value


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


_HTTP_OPENER = urllib.request.build_opener(_NoRedirect())
_HTTP_RESPONSE_LIMIT = 2 * 1024 * 1024
_PPTX_DOWNLOAD_LIMIT = 64 * 1024 * 1024


def _same_origin_url(base: str, reference: str, *, key: str) -> str:
    base_parts = urlsplit(base)
    if base_parts.scheme not in {"http", "https"} or not base_parts.hostname or base_parts.username or base_parts.password:
        raise ValueError("Plugin URLs must be HTTP(S) addresses without credentials")
    if not isinstance(reference, str) or not reference.strip():
        raise ValueError("Presenton response is missing a download URL")
    reference = reference.strip()
    ref_parts = urlsplit(reference)
    if ref_parts.scheme and ref_parts.scheme not in {"http", "https"}:
        raise ValueError("Unsupported Presenton download URL scheme")
    # Treat slash paths only as remote URL paths on the fixed host; never read local files through Path/open.
    if not ref_parts.scheme and len(reference) > 1 and reference[1] == ":":
        raise ValueError("Refusing to use a local Presenton path as a download URL")
    candidate = urljoin(base.rstrip("/") + "/", reference)
    parts = urlsplit(candidate)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password or parts.fragment:
        raise ValueError("Invalid Presenton download URL")
    def effective_port(value):
        return value.port or (443 if value.scheme == "https" else 80)
    if parts.scheme != base_parts.scheme or parts.hostname.lower() != base_parts.hostname.lower() or effective_port(parts) != effective_port(base_parts):
        raise ValueError("Presenton download URLs must retain the configured fixed origin")
    return candidate


def _read_limited(response, limit: int) -> bytes:
    declared = response.headers.get("Content-Length")
    if declared and int(declared) > limit:
        raise RuntimeError("Presenton response exceeds the size limit")
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = response.read(64 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise RuntimeError("Presenton response exceeds the size limit")
        chunks.append(chunk)
    return b"".join(chunks)


def _download_presenton_pptx(base_url: str, reference: str, key: str, target: Path) -> None:
    url = _same_origin_url(base_url, reference, key=key)
    request = urllib.request.Request(url, headers={"Accept": "application/vnd.openxmlformats-officedocument.presentationml.presentation,application/octet-stream"}, method="GET")
    try:
        with _HTTP_OPENER.open(request, timeout=120) as response:
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as output:
                total = 0
                declared = response.headers.get("Content-Length")
                if declared and int(declared) > _PPTX_DOWNLOAD_LIMIT:
                    raise RuntimeError("Presenton PPTX exceeds the size limit")
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > _PPTX_DOWNLOAD_LIMIT:
                        raise RuntimeError("Presenton PPTX exceeds the size limit")
                    output.write(chunk)
    except urllib.error.HTTPError as exc:
        if 300 <= exc.code < 400:
            raise RuntimeError("Presenton download redirects are rejected") from exc
        raise RuntimeError(f"Presenton PPTX download failed: HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Presenton PPTX download failed: {exc}") from exc


def _presenton_reference(payload: Any) -> tuple[str, str] | None:
    if not isinstance(payload, dict):
        return None
    for key in ("pptx_path", "download_url", "pptx_url", "url"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return key, value
    for key in ("data", "result", "presentation"):
        nested = _presenton_reference(payload.get(key))
        if nested:
            return nested
    return None


def render_presentation(plugin_id: str, plan: ContentPlan, report: ResearchReport, out: Path, variant: str = "90s", options: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    spec = _spec(plugin_id, "ppt")
    out = out.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    if spec.id == "builtin":
        from backend.content.exporter import _run_renderer
        return _run_renderer(plan, report, out, variant)
    if spec.url:
        instruction = (options or {}).get("instruction", (options or {}).get("instructions", ""))
        body = json.dumps({"slides_markdown": _slides_markdown(plan, variant), "instructions": instruction, "export_as": "pptx"}).encode()
        request = urllib.request.Request(spec.url.rstrip("/") + "/api/v1/ppt/presentation/generate", data=body, headers={"Content-Type": "application/json", "Accept": "application/json"}, method="POST")
        if spec.token_ref:
            token = os.environ.get(spec.token_ref, "")
            if token:
                request.add_header("Authorization", f"Bearer {token}")
        try:
            with _HTTP_OPENER.open(request, timeout=120) as response:
                payload = json.loads(_read_limited(response, _HTTP_RESPONSE_LIMIT))
        except urllib.error.HTTPError as exc:
            if 300 <= exc.code < 400:
                raise RuntimeError("Presenton API redirects are rejected") from exc
            raise RuntimeError(f"Presenton plugin call failed: HTTP {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise RuntimeError(f"Presenton plugin call failed: {exc}") from exc
        target = out / "presentation" / "presenton.pptx"
        reference = _presenton_reference(payload)
        if reference:
            key, value = reference
            _download_presenton_pptx(spec.url, value, key, target)
        else:
            # Support legacy fixtures; actual Presenton responses prefer pptx_path/download URLs.
            data = payload.get("pptx_base64") if isinstance(payload, dict) else None
            if not isinstance(data, str):
                raise ValueError("Presenton response is missing pptx_path or a download URL")
            try:
                decoded = base64.b64decode(data, validate=True)
            except (ValueError, binascii.Error) as exc:
                raise ValueError("Invalid Presenton pptx_base64") from exc
            if len(decoded) > _PPTX_DOWNLOAD_LIMIT:
                raise RuntimeError("Presenton PPTX exceeds the size limit")
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as output:
                output.write(decoded)
        return _checked_files({"files": [{"kind": "presentation", "path": str(target)}]}, out)
    payload = _run_command(spec, {"operation": "render_presentation", "plan": plan.model_dump(mode="json"), "report": report.model_dump(mode="json"), "variant": variant, "out": str(out), "options": options or {}})
    return _checked_files(payload, out)


def rewrite_narration(plugin_id: str, plan: ContentPlan, report: ResearchReport, instruction: str) -> ContentPlan:
    if plugin_id == "builtin":
        raise NotConfigured("builtin narration is invoked through the host LLM, not the command plugin protocol")
    spec = _spec(plugin_id, "narration")
    if not spec.command:
        raise NotConfigured("narration plugins must be command plugins")
    validate_plan_against_report(plan, report)
    payload = _run_command(spec, {"operation": "rewrite_narration", "plan": plan.model_dump(mode="json"), "report": report.model_dump(mode="json"), "instruction": instruction}, timeout=60)
    candidate = payload.get("plan", payload)
    updated = ContentPlan.model_validate(candidate)
    for name in plan.variants:
        old, new = plan.variants[name].scenes, updated.variants[name].scenes
        if [s.id for s in old] != [s.id for s in new] or [s.duration_seconds for s in old] != [s.duration_seconds for s in new]:
            raise ValueError("narration plugins must not change scene IDs or durations")
    from backend.pipeline.narration import validate_narration_change
    return validate_narration_change(plan, updated, report)


def synthesize_audio(plugin_id: str, plan: ContentPlan, report: ResearchReport, out: Path, variant: str = "90s") -> dict[str, Any]:
    spec = _spec(plugin_id, "tts")
    if spec.id == "builtin":
        raise NotConfigured("TTS is not configured; builtin does not fabricate audio output")
    payload = _run_command(spec, {"operation": "synthesize_audio", "plan": plan.model_dump(mode="json"), "report": report.model_dump(mode="json"), "variant": variant, "out": str(out)}, timeout=180)
    files = _checked_files(payload, out)
    audio = next((item for item in files if item["media_type"].startswith("audio/")), None)
    if audio is None:
        raise ValueError("The TTS plugin did not return an audio file")
    return audio


def _slides_markdown(plan: ContentPlan, variant: str) -> str:
    lines = [f"# {plan.title}", "", plan.hook, ""]
    for scene in plan.variants[variant].scenes:
        lines.extend([f"## {scene.headline}", scene.narration, *[f"- {x}" for x in scene.bullets], ""])
    return "\n".join(lines)
