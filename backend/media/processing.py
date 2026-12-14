"""Integration entry point for post-recording subtitle tasks; preserve original recordings without overwriting them."""
import asyncio
from pathlib import Path
from uuid import uuid4
from backend.media.service import safe_media_path,_run_ffmpeg,align_media

async def align_recording(path:Path,output_dir:Path)->dict:
    source=safe_media_path(path,output_dir)
    audio=output_dir/f'audio-{uuid4().hex}.wav'
    try:
        await asyncio.to_thread(_run_ffmpeg,source,audio,['-vn','-ac','1','-ar','16000','-threads','1'])
        result=await align_media(audio,storage_dir=output_dir)
        return result
    finally:
        audio.unlink(missing_ok=True)
