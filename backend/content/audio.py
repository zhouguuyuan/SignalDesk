"""可选音频输出；未配置 TTS 时明确返回 NotConfigured。"""
from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path
from typing import Any

from backend.contracts import ContentPlan, NotConfigured, ResearchReport
from backend.plugins.registry import synthesize_audio


def _probe_audio(path: Path) -> dict[str, Any]:
    """用 ffprobe 验证 TTS 产物确实包含音轨和正时长。"""
    raw_path = Path(path).expanduser()
    if raw_path.is_symlink():
        raise ValueError("音频文件不得是符号链接")
    path = raw_path.resolve()
    if not path.is_file():
        raise ValueError("TTS 未生成音频文件")
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise NotConfigured("未配置 ffprobe，无法验证音频输出")
    try:
        result = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "a:0", "-show_entries",
             "stream=codec_name,duration:format=duration", "-of", "json", str(path)],
            check=False, capture_output=True, text=True, timeout=30, start_new_session=True,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("ffprobe 音频验证超时") from exc
    if result.returncode:
        raise RuntimeError(f"ffprobe 音频验证失败: {(result.stderr or '')[-500:]}")
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError("TTS 输出不是可解析的音频媒体") from exc
    streams = payload.get("streams") if isinstance(payload, dict) else None
    fmt = payload.get("format") if isinstance(payload, dict) else None
    stream = streams[0] if isinstance(streams, list) and streams and isinstance(streams[0], dict) else None
    if not stream or not stream.get("codec_name"):
        raise ValueError("TTS 输出缺少实际音轨")
    raw_duration = stream.get("duration")
    if raw_duration in (None, "N/A") and isinstance(fmt, dict):
        raw_duration = fmt.get("duration")
    try:
        duration = float(raw_duration)
    except (TypeError, ValueError) as exc:
        raise ValueError("TTS 输出缺少有效时长") from exc
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("TTS 音频时长必须为正")
    return {"audio_codec": str(stream["codec_name"]), "duration_seconds": duration}


def render_audio(plugin_id: str, plan: ContentPlan, report: ResearchReport, out: Path, variant: str = "90s") -> dict[str, Any]:
    item = synthesize_audio(plugin_id, plan, report, out, variant)
    _probe_audio(Path(item["path"]))
    return item
