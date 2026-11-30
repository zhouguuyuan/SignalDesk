"""最小插件 registry 与 JSON/stdin 命令协议。"""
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
            raise ValueError("插件 id 无效或保留")
        command = value.get("command")
        if isinstance(command, str):
            # manifest 必须显式给出 argv；字符串不会经 shell 解释。
            command = (command,)
        elif isinstance(command, list) and all(isinstance(x, str) and x for x in command):
            command = tuple(command)
        elif command is not None:
            raise ValueError(f"插件 {plugin_id} 的 command 必须是字符串或 argv 数组")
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
    """读取管理员 manifest；未配置时返回空 registry，不读取任意 UI 输入路径。"""
    path_value = os.environ.get(_MANIFEST_ENV, "").strip()
    if not path_value:
        return {}
    path = Path(path_value).expanduser()
    if not path.is_file():
        raise NotConfigured(f"插件 manifest 不存在: {path}")
    try:
        text = path.read_text(encoding="utf-8")
        try:
            raw = json.loads(text)
        except json.JSONDecodeError:
            try:
                import yaml
                raw = yaml.safe_load(text)
            except Exception as exc:
                raise NotConfigured("插件 manifest 不是有效 JSON/YAML") from exc
    except OSError as exc:
        raise NotConfigured("插件 manifest 不是有效 JSON/YAML") from exc
    entries = raw.get("plugins", raw) if isinstance(raw, dict) else raw
    if not isinstance(entries, list):
        raise ValueError("插件 manifest 必须是 plugins 数组")
    result: dict[str, PluginSpec] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("插件 manifest 条目必须是对象")
        spec = PluginSpec.from_mapping(entry)
        if spec.id in result:
            raise ValueError(f"插件 id 重复: {spec.id}")
        result[spec.id] = spec
    return result


def list_plugins() -> list[dict[str, Any]]:
    """仅返回前端可见元信息，不泄露 command、URL 或 token_ref。"""
    # video-compose 随源码捆绑，只启用本地可信实现，不从插件市场下载代码。
    seen = {"builtin", "video-compose"}
    result = [
        {"id": "builtin", "name": "SignalDesk 内置插件", "version": "1", "capabilities": ["ppt", "narration"]},
        {"id": "video-compose", "name": "PPT+口播合成视频", "title": "PPT+口播合成视频", "version": "bundled", "capabilities": ["video"]},
    ]
    for spec in load_plugin_manifest().values():
        if spec.id in seen:
            continue
        seen.add(spec.id)
        result.append({"id": spec.id, "name": spec.name, "version": spec.version, "capabilities": list(spec.capabilities), "license": spec.license})
    return result


def _spec(plugin_id: str, capability: str) -> PluginSpec:
    if plugin_id == "builtin":
        return PluginSpec("builtin", "SignalDesk 内置渲染器", "1", (capability,))
    spec = load_plugin_manifest().get(plugin_id)
    if spec is None or capability not in spec.capabilities:
        raise NotConfigured(f"插件 {plugin_id!r} 未登记 capability={capability!r}")
    return spec


def _checked_files(payload: Any, root: Path) -> list[dict[str, Any]]:
    files = payload.get("files") if isinstance(payload, dict) else None
    if not isinstance(files, list):
        raise ValueError("插件输出缺少 files")
    root = root.resolve()
    checked: list[dict[str, Any]] = []
    for item in files:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            raise ValueError("插件文件项无效")
        raw_path = Path(item["path"])
        path = raw_path if raw_path.is_absolute() else root / raw_path
        if path.is_symlink():
            raise ValueError("插件不得声明符号链接文件")
        path = path.resolve()
        if path != root and root not in path.parents:
            raise ValueError("插件输出越过导出目录")
        if not path.is_file():
            raise ValueError("插件声明了不存在或符号链接文件")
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
    """执行可信 manifest command；输出写临时文件并在运行中限制大小。"""
    if not spec.command:
        raise NotConfigured(f"插件 {spec.id} 未配置 command")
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
                    raise RuntimeError(f"插件 {spec.id} 超时")
                if os.path.getsize(stdout_file.name) > _PLUGIN_OUTPUT_LIMIT or os.path.getsize(stderr_file.name) > _PLUGIN_OUTPUT_LIMIT:
                    _terminate_process(process)
                    raise RuntimeError(f"插件 {spec.id} 输出超过 4 MiB 限制")
                time.sleep(0.05)
            if os.path.getsize(stdout_file.name) > _PLUGIN_OUTPUT_LIMIT or os.path.getsize(stderr_file.name) > _PLUGIN_OUTPUT_LIMIT:
                raise RuntimeError(f"插件 {spec.id} 输出超过 4 MiB 限制")
            stdout = Path(stdout_file.name).read_bytes().decode("utf-8")
            stderr = Path(stderr_file.name).read_bytes().decode("utf-8", errors="replace")
        except FileNotFoundError as exc:
            raise NotConfigured(f"插件命令不可用: {spec.command[0]}") from exc
        finally:
            for handle in (stdin_file, stdout_file, stderr_file):
                try:
                    handle.close()
                except OSError:
                    pass
    if process.returncode:
        detail = stderr.strip()[-1000:]
        raise RuntimeError(f"插件 {spec.id} 失败 ({process.returncode}): {detail}")
    try:
        value = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise ValueError(f"插件 {spec.id} 未返回 JSON") from exc
    if not isinstance(value, dict):
        raise ValueError(f"插件 {spec.id} 返回值必须是对象")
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
        raise ValueError("插件 URL 必须是无凭据的 HTTP(S) 地址")
    if not isinstance(reference, str) or not reference.strip():
        raise ValueError("Presenton 响应缺少下载 URL")
    reference = reference.strip()
    ref_parts = urlsplit(reference)
    if ref_parts.scheme and ref_parts.scheme not in {"http", "https"}:
        raise ValueError("Presenton 下载 URL 协议不受支持")
    # slash 路径只作为固定 host 的远端 URL 路径处理，绝不通过 Path/open 读取本机文件。
    if not ref_parts.scheme and len(reference) > 1 and reference[1] == ":":
        raise ValueError("拒绝将 Presenton 本机路径当作下载地址")
    candidate = urljoin(base.rstrip("/") + "/", reference)
    parts = urlsplit(candidate)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password or parts.fragment:
        raise ValueError("Presenton 下载 URL 无效")
    def effective_port(value):
        return value.port or (443 if value.scheme == "https" else 80)
    if parts.scheme != base_parts.scheme or parts.hostname.lower() != base_parts.hostname.lower() or effective_port(parts) != effective_port(base_parts):
        raise ValueError("Presenton 下载地址必须保持配置的固定 origin")
    return candidate


def _read_limited(response, limit: int) -> bytes:
    declared = response.headers.get("Content-Length")
    if declared and int(declared) > limit:
        raise RuntimeError("Presenton 响应超过大小限制")
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = response.read(64 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise RuntimeError("Presenton 响应超过大小限制")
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
                    raise RuntimeError("Presenton PPTX 超过大小限制")
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > _PPTX_DOWNLOAD_LIMIT:
                        raise RuntimeError("Presenton PPTX 超过大小限制")
                    output.write(chunk)
    except urllib.error.HTTPError as exc:
        if 300 <= exc.code < 400:
            raise RuntimeError("拒绝 Presenton 重定向下载") from exc
        raise RuntimeError(f"Presenton PPTX 下载失败: HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Presenton PPTX 下载失败: {exc}") from exc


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
                raise RuntimeError("拒绝 Presenton API 重定向") from exc
            raise RuntimeError(f"Presenton 插件调用失败: HTTP {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise RuntimeError(f"Presenton 插件调用失败: {exc}") from exc
        target = out / "presentation" / "presenton.pptx"
        reference = _presenton_reference(payload)
        if reference:
            key, value = reference
            _download_presenton_pptx(spec.url, value, key, target)
        else:
            # 兼容旧 fixture，但真实 Presenton 优先返回 pptx_path/download URL。
            data = payload.get("pptx_base64") if isinstance(payload, dict) else None
            if not isinstance(data, str):
                raise ValueError("Presenton 响应缺少 pptx_path 或下载 URL")
            try:
                decoded = base64.b64decode(data, validate=True)
            except (ValueError, binascii.Error) as exc:
                raise ValueError("Presenton pptx_base64 无效") from exc
            if len(decoded) > _PPTX_DOWNLOAD_LIMIT:
                raise RuntimeError("Presenton PPTX 超过大小限制")
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as output:
                output.write(decoded)
        return _checked_files({"files": [{"kind": "presentation", "path": str(target)}]}, out)
    payload = _run_command(spec, {"operation": "render_presentation", "plan": plan.model_dump(mode="json"), "report": report.model_dump(mode="json"), "variant": variant, "out": str(out), "options": options or {}})
    return _checked_files(payload, out)


def rewrite_narration(plugin_id: str, plan: ContentPlan, report: ResearchReport, instruction: str) -> ContentPlan:
    if plugin_id == "builtin":
        raise NotConfigured("builtin narration 由宿主 LLM 调用，不接受命令插件协议")
    spec = _spec(plugin_id, "narration")
    if not spec.command:
        raise NotConfigured("narration 插件必须是 command 插件")
    validate_plan_against_report(plan, report)
    payload = _run_command(spec, {"operation": "rewrite_narration", "plan": plan.model_dump(mode="json"), "report": report.model_dump(mode="json"), "instruction": instruction}, timeout=60)
    candidate = payload.get("plan", payload)
    updated = ContentPlan.model_validate(candidate)
    for name in plan.variants:
        old, new = plan.variants[name].scenes, updated.variants[name].scenes
        if [s.id for s in old] != [s.id for s in new] or [s.duration_seconds for s in old] != [s.duration_seconds for s in new]:
            raise ValueError("narration 插件不得修改 scene id 或时长")
    from backend.pipeline.narration import validate_narration_change
    return validate_narration_change(plan, updated, report)


def synthesize_audio(plugin_id: str, plan: ContentPlan, report: ResearchReport, out: Path, variant: str = "90s") -> dict[str, Any]:
    spec = _spec(plugin_id, "tts")
    if spec.id == "builtin":
        raise NotConfigured("未配置 TTS；builtin 不冒充声音输出")
    payload = _run_command(spec, {"operation": "synthesize_audio", "plan": plan.model_dump(mode="json"), "report": report.model_dump(mode="json"), "variant": variant, "out": str(out)}, timeout=180)
    files = _checked_files(payload, out)
    audio = next((item for item in files if item["media_type"].startswith("audio/")), None)
    if audio is None:
        raise ValueError("TTS 插件未返回音频文件")
    return audio


def _slides_markdown(plan: ContentPlan, variant: str) -> str:
    lines = [f"# {plan.title}", "", plan.hook, ""]
    for scene in plan.variants[variant].scenes:
        lines.extend([f"## {scene.headline}", scene.narration, *[f"- {x}" for x in scene.bullets], ""])
    return "\n".join(lines)
