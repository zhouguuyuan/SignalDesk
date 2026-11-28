"""存储目录内的媒体后处理和 OpenAI-compatible ASR 对齐。"""
from __future__ import annotations

import asyncio
import math
import mimetypes
import re
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from backend.contracts import NotConfigured
from backend.settings import get_settings

_MAX_UPLOAD_BYTES = 500 * 1024 * 1024
_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _storage_root(storage_dir: Path | None = None) -> Path:
    root = (storage_dir or get_settings().storage_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def safe_media_path(path: Path, storage_dir: Path | None = None) -> Path:
    root = _storage_root(storage_dir)
    candidate = path.expanduser()
    if candidate.is_symlink():
        raise ValueError("不允许使用符号链接媒体")
    resolved = candidate.resolve()
    if resolved != root and root not in resolved.parents:
        raise ValueError("媒体路径必须位于 storage 目录内")
    if not resolved.is_file():
        raise FileNotFoundError("媒体文件不存在")
    return resolved


def _safe_name(name: str | None) -> str:
    basename = Path(name or "upload.bin").name
    sanitized = _NAME_RE.sub("_", basename).strip("._") or "upload.bin"
    return sanitized[:100]


async def store_upload(upload: Any, storage_dir: Path | None = None, *, max_bytes: int = _MAX_UPLOAD_BYTES) -> dict[str, Any]:
    if not 1 <= max_bytes <= _MAX_UPLOAD_BYTES:
        raise ValueError("上传大小限制无效")
    root = _storage_root(storage_dir) / "media"
    root.mkdir(parents=True, exist_ok=True)
    filename = _safe_name(getattr(upload, "filename", None))
    target = root / f"{uuid.uuid4().hex}-{filename}"
    written = 0
    try:
        with target.open("xb") as handle:
            while True:
                chunk = upload.read(1024 * 1024)
                if hasattr(chunk, "__await__"):
                    chunk = await chunk
                if not chunk:
                    break
                written += len(chunk)
                if written > max_bytes:
                    raise ValueError("上传文件超过大小限制")
                handle.write(chunk)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return {"id": target.name.split("-", 1)[0], "path": str(target.resolve()), "filename": filename, "size": written, "media_type": mimetypes.guess_type(filename)[0] or "application/octet-stream"}


def _run_ffmpeg(source: Path, output: Path, args: list[str]) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise NotConfigured("未安装 FFmpeg，无法处理媒体")
    if output.exists():
        raise FileExistsError("拒绝覆盖已有媒体文件")
    output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-y",
        "-protocol_whitelist",
        "file",
        "-i",
        str(source),
        *args,
        str(output),
    ]
    subprocess.run(command, check=True, capture_output=True, timeout=180, cwd=source.parent)


async def postprocess_media(path: Path, *, storage_dir: Path | None = None, output_name: str | None = None) -> dict[str, Any]:
    source = safe_media_path(path, storage_dir)
    root = _storage_root(storage_dir)
    suffix = Path(output_name or (source.stem + "-processed.mp4")).suffix or ".mp4"
    filename = _safe_name(output_name or (source.stem + "-processed.mp4"))
    output = root / "processed" / filename
    if output.suffix.lower() != suffix.lower():
        output = output.with_suffix(suffix)
    await asyncio.to_thread(_run_ffmpeg, source, output, ["-c:v", "libx264", "-c:a", "aac", "-movflags", "+faststart"])
    return {"path": str(output.resolve()), "media_type": "video/mp4", "size": output.stat().st_size}


def _srt_time(seconds: float) -> str:
    total_ms = max(0, int(round(float(seconds) * 1000)))
    whole, millis = divmod(total_ms, 1000)
    hours, remainder = divmod(whole, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def _segments_to_srt(segments: list[dict]) -> str:
    rows = []
    previous_end = 0.0
    for index, segment in enumerate(segments, 1):
        if not isinstance(segment, dict):
            raise ValueError("ASR segments 含有无效片段")
        text = str(segment.get("text") or "").strip()
        if not text:
            raise ValueError("ASR segments 含有空文本片段")
        try:
            start = float(segment["start"])
            end = float(segment["end"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("ASR segments 缺少有效时间") from exc
        if not math.isfinite(start) or not math.isfinite(end) or start < previous_end or end <= start:
            raise ValueError("ASR segments 时间必须非负、递增且结束时间晚于开始时间")
        rows.extend([str(index), f"{_srt_time(start)} --> {_srt_time(end)}", text, ""])
        previous_end = end
    if not rows:
        raise ValueError("ASR 未返回非空可对齐片段")
    return "\n".join(rows)


async def align_media(path: Path, *, storage_dir: Path | None = None, language: str | None = None) -> dict[str, Any]:
    source = safe_media_path(path, storage_dir)
    settings = get_settings()
    if not settings.asr_base_url or not settings.asr_model:
        raise NotConfigured("未配置本地离线 ASR；分镜字幕只是草稿")
    endpoint = urlsplit(settings.asr_base_url)
    if endpoint.scheme not in ("http", "https") or endpoint.hostname not in ("127.0.0.1", "localhost", "::1") or endpoint.username or endpoint.password or endpoint.query or endpoint.fragment:
        raise NotConfigured("只允许自有 loopback ASR，未授权付费转录接口")
    if source.stat().st_size > _MAX_UPLOAD_BYTES:
        raise ValueError("媒体文件超过 ASR 大小限制")
    data = {"model": settings.asr_model, "response_format": "verbose_json", "timestamp_granularities[]": "segment"}
    if language:
        data["language"] = language[:20]
    with source.open("rb") as handle:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(120.0, connect=10.0),
            follow_redirects=False,
            proxy=None,
            trust_env=False,
        ) as client:
            response = await client.post(
                settings.asr_base_url.rstrip("/") + "/audio/transcriptions",
                headers={"Authorization": f"Bearer {settings.asr_api_key}"} if settings.asr_api_key else {},
                data=data,
                files={"file": (source.name, handle, mimetypes.guess_type(source.name)[0] or "application/octet-stream")},
            )
    response.raise_for_status()
    payload = response.json()
    segments = payload.get("segments") if isinstance(payload, dict) else None
    if not isinstance(segments, list):
        raise ValueError("ASR 未返回可对齐的 segments")
    output = _storage_root(storage_dir) / "subtitles" / f"{source.stem}.srt"
    if output.exists():
        raise FileExistsError("字幕文件已存在，拒绝覆盖")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(_segments_to_srt(segments), encoding="utf-8")
    return {"path": str(output.resolve()), "media_type": "application/x-subrip", "size": output.stat().st_size, "segments": len(segments)}
