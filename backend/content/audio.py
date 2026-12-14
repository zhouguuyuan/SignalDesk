"""Optional audio output; missing TTS configuration explicitly returns NotConfigured."""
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
    """Use ffprobe to verify an actual audio track and positive duration in TTS output."""
    raw_path = Path(path).expanduser()
    if raw_path.is_symlink():
        raise ValueError("Audio files must not be symlinks")
    path = raw_path.resolve()
    if not path.is_file():
        raise ValueError("TTS did not produce an audio file")
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise NotConfigured("ffprobe is not configured; cannot verify audio output")
    try:
        result = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "a:0", "-show_entries",
             "stream=codec_name,duration:format=duration", "-of", "json", str(path)],
            check=False, capture_output=True, text=True, timeout=30, start_new_session=True,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("ffprobe audio verification timed out") from exc
    if result.returncode:
        raise RuntimeError(f"ffprobe audio verification failed: {(result.stderr or '')[-500:]}")
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError("TTS output is not parseable audio media") from exc
    streams = payload.get("streams") if isinstance(payload, dict) else None
    fmt = payload.get("format") if isinstance(payload, dict) else None
    stream = streams[0] if isinstance(streams, list) and streams and isinstance(streams[0], dict) else None
    if not stream or not stream.get("codec_name"):
        raise ValueError("TTS output has no actual audio track")
    raw_duration = stream.get("duration")
    if raw_duration in (None, "N/A") and isinstance(fmt, dict):
        raw_duration = fmt.get("duration")
    try:
        duration = float(raw_duration)
    except (TypeError, ValueError) as exc:
        raise ValueError("TTS output has no valid duration") from exc
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("TTS audio duration must be positive")
    return {"audio_codec": str(stream["codec_name"]), "duration_seconds": duration}


def render_audio(plugin_id: str, plan: ContentPlan, report: ResearchReport, out: Path, variant: str = "90s") -> dict[str, Any]:
    item = synthesize_audio(plugin_id, plan, report, out, variant)
    _probe_audio(Path(item["path"]))
    return item
