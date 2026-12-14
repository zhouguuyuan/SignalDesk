import subprocess

import pytest

from backend.content.video import compose_video


def test_video_rejects_mismatched_frames(tmp_path):
    with pytest.raises(ValueError, match="matching number"):
        compose_video([tmp_path / "frame.png"], [], tmp_path / "audio.wav", tmp_path / "video.mp4")


def test_video_rejects_symlink_frame_before_resolve(tmp_path):
    frame = tmp_path / "frame.png"
    frame.write_bytes(b"png")
    link = tmp_path / "link.png"
    link.symlink_to(frame)
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"audio")
    with pytest.raises(ValueError, match="symlink"):
        compose_video([link], [1], audio, tmp_path / "video.mp4")


def test_video_pads_odd_dimensions_without_cropping(tmp_path, monkeypatch):
    frame = tmp_path / "odd.png"
    frame.write_bytes(b"png")
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"audio")
    output = tmp_path / "video.mp4"
    calls = []

    def fake_run(argv, timeout):
        calls.append(argv)
        if argv[0] == "ffmpeg":
            output.write_bytes(b"encoded")
            return subprocess.CompletedProcess(argv, 0, "", "")
        return subprocess.CompletedProcess(argv, 0, "h264\n", "")

    monkeypatch.setattr("backend.content.video.shutil.which", lambda name: name)
    monkeypatch.setattr("backend.content.video._run", fake_run)
    compose_video([frame], [2], audio, output)
    ffmpeg = calls[0]
    assert "-vf" in ffmpeg
    assert ffmpeg[ffmpeg.index("-vf") + 1] == "pad=ceil(iw/2)*2:ceil(ih/2)*2"
