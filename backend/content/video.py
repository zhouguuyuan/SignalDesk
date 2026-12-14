"""FFmpeg video composition from actual PNG pages and audio."""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
from pathlib import Path
from typing import Sequence

from backend.contracts import NotConfigured


def _safe_child(root: Path, path: Path) -> Path:
    root, resolved = root.resolve(), path.resolve()
    if resolved != root and root not in resolved.parents:
        raise ValueError("Video path escapes the export directory")
    return resolved


def _run(argv: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
    try:
        process = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
            raise RuntimeError("FFmpeg timed out") from exc
    except FileNotFoundError as exc:
        raise NotConfigured("ffmpeg/ffprobe is not configured") from exc
    result = subprocess.CompletedProcess(argv, process.returncode, stdout, stderr)
    if result.returncode:
        raise RuntimeError(f"FFmpeg failed: {(stderr or '')[-1000:]}")
    return result


def compose_video(frames: Sequence[Path], durations: Sequence[float], audio_path: Path, output_path: Path, *, timeout: int = 300) -> Path:
    """Compose page frames into an MP4 with audio using scene durations, then verify it with ffprobe."""
    if not frames or len(frames) != len(durations) or any(float(d) <= 0 for d in durations):
        raise ValueError("Video requires a matching number of page frames with positive durations")
    raw_audio_path = Path(audio_path).expanduser()
    if raw_audio_path.is_symlink():
        raise ValueError("The audio file is missing or is a symlink")
    audio_path = raw_audio_path.resolve()
    if not audio_path.is_file():
        raise ValueError("The audio file is missing or is a symlink")
    raw_output_path = Path(output_path).expanduser()
    if raw_output_path.is_symlink():
        raise ValueError("The output path must not be a symlink")
    output_path = raw_output_path.resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    root = output_path.parent.parent if output_path.parent.name == "video" else output_path.parent
    output_path = _safe_child(root, output_path)
    checked_frames = []
    for raw_frame in frames:
        raw_frame = Path(raw_frame).expanduser()
        if raw_frame.is_symlink():
            raise ValueError("A page frame is missing or is a symlink")
        frame = _safe_child(root, raw_frame)
        if not frame.is_file():
            raise ValueError("A page frame is missing or is a symlink")
        checked_frames.append(frame)
    if output_path.exists():
        raise FileExistsError(f"Refusing to overwrite existing file: {output_path}")
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise NotConfigured("ffmpeg/ffprobe is not configured")
    # Use one concat segment per frame and the safe absolute-path protocol for ffmpeg concat.
    concat = root / ".video-frames.txt"
    concat_lines = []
    for frame, duration in zip(checked_frames, durations):
        escaped = str(frame).replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))
        concat_lines.extend([f"file '{escaped}'", f"duration {float(duration):.6f}"])
    # The concat demuxer ignores the last duration; repeat the last frame to preserve its duration.
    concat_lines.append(concat_lines[-2])
    concat.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")
    try:
        _run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat), "-i", str(audio_path), "-map", "0:v:0", "-map", "1:a:0", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-c:v", "libx264", "-threads", "2", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(output_path)], timeout)
        video_probe = _run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name", "-of", "default=noprint_wrappers=1:nokey=1", str(output_path)], 30)
        audio_probe = _run([ffprobe, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_name", "-of", "default=noprint_wrappers=1:nokey=1", str(output_path)], 30)
        if not video_probe.stdout.strip() or not audio_probe.stdout.strip():
            raise RuntimeError("ffprobe did not verify both video and audio tracks")
    except Exception:
        # Clean up only a target created by this invocation that remains empty after failure; never overwrite or delete existing artifacts.
        if output_path.is_file() and output_path.stat().st_size == 0:
            output_path.unlink()
        raise
    finally:
        concat.unlink(missing_ok=True)
    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise RuntimeError("FFmpeg did not generate a valid MP4")
    return output_path


def probe_video_metadata(video_path: Path) -> dict:
    """Return actual media metadata without local absolute paths."""
    raw_path = Path(video_path).expanduser()
    if raw_path.is_symlink():
        raise ValueError("The video path must not be a symlink")
    path = raw_path.resolve()
    if not path.is_file():
        raise ValueError("Video file not found")
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise NotConfigured("ffprobe is not configured")
    result = _run([
        ffprobe, "-v", "error", "-show_entries",
        "format=duration:stream=index,codec_type,codec_name,width,height,channels",
        "-of", "json", str(path),
    ], 30)
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("ffprobe did not return valid media metadata") from exc
    streams = payload.get("streams") if isinstance(payload, dict) else None
    fmt = payload.get("format") if isinstance(payload, dict) else None
    if not isinstance(streams, list) or not isinstance(fmt, dict):
        raise RuntimeError("ffprobe metadata is missing streams/format")
    video = next((item for item in streams if item.get("codec_type") == "video"), None)
    audio = next((item for item in streams if item.get("codec_type") == "audio"), None)
    if not video or not audio:
        raise RuntimeError("ffprobe did not verify both video and audio tracks")
    try:
        duration = float(fmt["duration"])
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError("ffprobe is missing a valid duration") from exc
    return {
        "duration_seconds": duration,
        "width": int(video["width"]),
        "height": int(video["height"]),
        "video_codec": str(video.get("codec_name") or "unknown"),
        "audio_codec": str(audio.get("codec_name") or "unknown"),
        "audio_channels": int(audio.get("channels") or 0),
    }
