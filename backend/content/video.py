"""基于实际 PNG 页面和音频的 FFmpeg 视频合成。"""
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
        raise ValueError("视频路径越过导出目录")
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
            raise RuntimeError("FFmpeg 超时") from exc
    except FileNotFoundError as exc:
        raise NotConfigured("未配置 ffmpeg/ffprobe") from exc
    result = subprocess.CompletedProcess(argv, process.returncode, stdout, stderr)
    if result.returncode:
        raise RuntimeError(f"FFmpeg 失败: {(stderr or '')[-1000:]}")
    return result


def compose_video(frames: Sequence[Path], durations: Sequence[float], audio_path: Path, output_path: Path, *, timeout: int = 300) -> Path:
    """将页面帧按分镜时长合成为有声 MP4，并通过 ffprobe 验证。"""
    if not frames or len(frames) != len(durations) or any(float(d) <= 0 for d in durations):
        raise ValueError("视频必须提供数量匹配且时长为正的页面帧")
    raw_audio_path = Path(audio_path).expanduser()
    if raw_audio_path.is_symlink():
        raise ValueError("音频文件不存在或为符号链接")
    audio_path = raw_audio_path.resolve()
    if not audio_path.is_file():
        raise ValueError("音频文件不存在或为符号链接")
    raw_output_path = Path(output_path).expanduser()
    if raw_output_path.is_symlink():
        raise ValueError("输出路径不得是符号链接")
    output_path = raw_output_path.resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    root = output_path.parent.parent if output_path.parent.name == "video" else output_path.parent
    output_path = _safe_child(root, output_path)
    checked_frames = []
    for raw_frame in frames:
        raw_frame = Path(raw_frame).expanduser()
        if raw_frame.is_symlink():
            raise ValueError("页面帧不存在或为符号链接")
        frame = _safe_child(root, raw_frame)
        if not frame.is_file():
            raise ValueError("页面帧不存在或为符号链接")
        checked_frames.append(frame)
    if output_path.exists():
        raise FileExistsError(f"拒绝覆盖已有文件: {output_path}")
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise NotConfigured("未配置 ffmpeg/ffprobe")
    # 每帧一个 concat 段，文件路径使用 ffmpeg concat 的安全绝对路径协议。
    concat = root / ".video-frames.txt"
    concat_lines = []
    for frame, duration in zip(checked_frames, durations):
        escaped = str(frame).replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))
        concat_lines.extend([f"file '{escaped}'", f"duration {float(duration):.6f}"])
    # concat demuxer 忽略最后一段 duration，重复最后一帧使尾段时长生效。
    concat_lines.append(concat_lines[-2])
    concat.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")
    try:
        _run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat), "-i", str(audio_path), "-map", "0:v:0", "-map", "1:a:0", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-c:v", "libx264", "-threads", "2", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(output_path)], timeout)
        video_probe = _run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name", "-of", "default=noprint_wrappers=1:nokey=1", str(output_path)], 30)
        audio_probe = _run([ffprobe, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_name", "-of", "default=noprint_wrappers=1:nokey=1", str(output_path)], 30)
        if not video_probe.stdout.strip() or not audio_probe.stdout.strip():
            raise RuntimeError("ffprobe 未验证到视频和音频轨道")
    except Exception:
        # 仅清理由本次调用新建且失败后仍为 0 字节的目标，不覆盖或删除既有产物。
        if output_path.is_file() and output_path.stat().st_size == 0:
            output_path.unlink()
        raise
    finally:
        concat.unlink(missing_ok=True)
    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise RuntimeError("FFmpeg 未生成有效 MP4")
    return output_path


def probe_video_metadata(video_path: Path) -> dict:
    """返回实际媒体元数据，不包含本机绝对路径。"""
    raw_path = Path(video_path).expanduser()
    if raw_path.is_symlink():
        raise ValueError("视频路径不得是符号链接")
    path = raw_path.resolve()
    if not path.is_file():
        raise ValueError("视频文件不存在")
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise NotConfigured("未配置 ffprobe")
    result = _run([
        ffprobe, "-v", "error", "-show_entries",
        "format=duration:stream=index,codec_type,codec_name,width,height,channels",
        "-of", "json", str(path),
    ], 30)
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("ffprobe 未返回有效媒体元数据") from exc
    streams = payload.get("streams") if isinstance(payload, dict) else None
    fmt = payload.get("format") if isinstance(payload, dict) else None
    if not isinstance(streams, list) or not isinstance(fmt, dict):
        raise RuntimeError("ffprobe 元数据缺少 streams/format")
    video = next((item for item in streams if item.get("codec_type") == "video"), None)
    audio = next((item for item in streams if item.get("codec_type") == "audio"), None)
    if not video or not audio:
        raise RuntimeError("ffprobe 未验证到视频和音频轨道")
    try:
        duration = float(fmt["duration"])
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError("ffprobe 缺少有效 duration") from exc
    return {
        "duration_seconds": duration,
        "width": int(video["width"]),
        "height": int(video["height"]),
        "video_codec": str(video.get("codec_name") or "unknown"),
        "audio_codec": str(audio.get("codec_name") or "unknown"),
        "audio_channels": int(audio.get("channels") or 0),
    }
