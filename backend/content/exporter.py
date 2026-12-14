"""Export content, subtitles, sources, and rendered artifacts without database writes or overwriting existing directories."""
from __future__ import annotations

import asyncio
import json
import mimetypes
import shutil
import subprocess
import tempfile
import uuid
import zipfile
from pathlib import Path

from backend.contracts import ContentPlan, NotConfigured, ResearchReport

_ROOT = Path(__file__).resolve().parents[2]


def _safe_child(root: Path, path: Path) -> Path:
    resolved = path.resolve()
    if resolved != root and root not in resolved.parents:
        raise ValueError("Renderer output escapes the export directory")
    return resolved


def _run_renderer(plan: ContentPlan, report: ResearchReport, output_dir: Path, variant: str = "90s") -> list[dict]:
    renderer = _ROOT / "renderer" / "render.mjs"
    node = shutil.which("node")
    if node is None or not renderer.is_file():
        raise NotConfigured("Node renderer is not configured (requires node and renderer/render.mjs)")
    input_path = output_dir / f".render-input-{uuid.uuid4().hex}.json"
    input_path.write_text(json.dumps({"plan": plan.model_dump(mode="json"), "report": report.model_dump(mode="json")}, ensure_ascii=False), encoding="utf-8")
    try:
        result = subprocess.run(
            [node, str(renderer), "--input", str(input_path), "--out", str(output_dir), "--variant", variant],
            check=True,
            capture_output=True,
            text=True,
            timeout=120,
            cwd=_ROOT,
        )
        payload = json.loads(result.stdout)
        files = payload.get("files")
        if not isinstance(files, list):
            raise ValueError("Renderer output is missing files")
        checked = []
        for item in files:
            if not isinstance(item, dict) or not isinstance(item.get("path"), str):
                raise ValueError("Invalid renderer file entry")
            path = _safe_child(output_dir, Path(item["path"]))
            if not path.is_file():
                raise ValueError("The renderer declared a file that does not exist")
            checked.append({"kind": str(item.get("kind") or path.stem), "path": str(path), "media_type": str(item.get("media_type") or mimetypes.guess_type(path.name)[0] or "application/octet-stream"), "size": path.stat().st_size})
        return checked
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Renderer timed out") from exc
    finally:
        input_path.unlink(missing_ok=True)


def _write_new(path: Path, content: str) -> None:
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite existing file: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _scene_script(variant: str, plan: ContentPlan) -> str:
    lines = [f"SignalDesk {variant} script", ""]
    for index, scene in enumerate(plan.variants[variant].scenes, 1):
        lines.extend([f"[{index}] {scene.headline} ({scene.duration_seconds:g}s)", scene.narration])
        lines.extend(f"- {bullet}" for bullet in scene.bullets)
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def _scene_srt(variant: str, plan: ContentPlan) -> str:
    rows: list[str] = []
    elapsed = 0.0
    for index, scene in enumerate(plan.variants[variant].scenes, 1):
        start = _srt_time(elapsed)
        elapsed += scene.duration_seconds
        rows.extend([str(index), f"{start} --> {_srt_time(elapsed)}", scene.narration, ""])
    return "\n".join(rows)


def _srt_time(seconds: float) -> str:
    total_ms = max(0, round(seconds * 1000))
    whole, millis = divmod(total_ms, 1000)
    return f"{whole // 3600:02d}:{whole % 3600 // 60:02d}:{whole % 60:02d},{millis:03d}"


def _file_item(path: Path, kind: str) -> dict:
    return {"kind": kind, "path": str(path.resolve()), "media_type": mimetypes.guess_type(path.name)[0] or "application/octet-stream", "size": path.stat().st_size}


async def _export_legacy(plan: ContentPlan, report: ResearchReport, output_dir: Path) -> list[dict]:
    root = output_dir.expanduser().resolve()
    if root.exists() and any(root.iterdir()):
        raise FileExistsError("The export directory must be empty to avoid overwriting user files")
    root.mkdir(parents=True, exist_ok=True)
    generated: list[dict] = []
    # The renderer is required for actual export; report NotConfigured when missing, never fabricated artifacts.
    rendered = _run_renderer(plan, report, root)
    generated.extend(rendered)
    # Keep the existing 90s path; lay out other durations independently without reusing or cropping 90s slides.
    for variant in ("60s", "5min"):
        variant_root = root / "variants" / variant
        variant_root.mkdir(parents=True)
        for item in _run_renderer(plan, report, variant_root, variant):
            generated.append({**item, "kind": f"{item['kind']}:{variant}"})
    from backend.content.preview import render_previews
    previews = await render_previews(root)
    generated.extend(previews.pop('files'))
    preview_status = root / 'previews' / 'status.json'
    _write_new(preview_status, json.dumps(previews, ensure_ascii=False, indent=2))
    generated.append(_file_item(preview_status, 'preview_status'))
    for variant in ("60s", "90s", "5min"):
        script = root / "script" / f"{variant}.md"
        captions = root / "captions" / f"{variant}.srt"
        _write_new(script, _scene_script(variant, plan))
        # _scene_srt uses only the plan; retain the call arguments for a clear export interface.
        _write_new(captions, _scene_srt(variant, plan))
        generated.extend([_file_item(script, f"script:{variant}"), _file_item(captions, f"subtitle:{variant}")])
    sources = root / "sources" / "research.json"
    plan_json = root / "content_plan.json"
    metadata = root / "titles_description.json"
    _write_new(sources, json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2))
    _write_new(plan_json, json.dumps(plan.model_dump(mode="json"), ensure_ascii=False, indent=2))
    _write_new(metadata, json.dumps({"titles": [plan.title], "description": plan.hook}, ensure_ascii=False, indent=2))
    generated.extend([_file_item(sources, "research"), _file_item(plan_json, "content_plan"), _file_item(metadata, "metadata")])
    source_list = root / 'sources.md'
    _write_new(source_list, '# Sources\n\n' + '\n\n'.join(
        f'{s.id} · {s.title}\n{s.url}\nRetrieved: {s.retrieved_at.isoformat()}' for s in report.sources) + '\n')
    rights = root / 'assets' / 'rights.json'
    _write_new(rights, json.dumps({'assets': report.assets,
        'policy': 'Third-party assets without explicit republication permission are excluded from the bundle'}, ensure_ascii=False, indent=2))
    titles = root / 'publish' / 'titles.md'
    description = root / 'publish' / 'description.md'
    draft = root / 'publish' / 'subtitles.srt'
    _write_new(titles, plan.title + '\n')
    _write_new(description, plan.hook + '\n\n' + '\n'.join(s.url for s in report.sources))
    _write_new(draft, _scene_srt('90s', plan))
    generated.extend([_file_item(source_list, 'source_list'), _file_item(rights, 'asset_rights'),
        _file_item(titles, 'publish_titles'), _file_item(description, 'publish_description'),
        _file_item(draft, 'subtitle_draft')])
    archive = root / "signaldesk_bundle.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for path in root.rglob("*"):
            if path.is_symlink():
                raise ValueError('Bundles must not contain symlinks')
            if path.is_file() and path != archive and not path.name.startswith(".render-input-"):
                _safe_child(root, path)
                bundle.write(path, path.relative_to(root).as_posix())
    generated.append(_file_item(archive, "bundle"))
    return generated


_ALLOWED_OUTPUTS = {"ppt", "scripts", "subtitles", "preview", "bundle", "audio", "video"}
_VARIANTS = ("60s", "90s", "5min")


def _copy_audio_input(source: Path, root: Path) -> Path:
    source = source.expanduser()
    if source.is_symlink():
        raise ValueError("audio_path must be a valid local audio file")
    source = source.resolve()
    if not source.is_file():
        raise ValueError("audio_path must be a valid local audio file")
    target = root / "audio" / source.name
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise FileExistsError(f"Refusing to overwrite existing file: {target}")
    shutil.copyfile(source, target)
    return target


def _write_bundle_metadata(plan: ContentPlan, report: ResearchReport, root: Path) -> list[dict]:
    """Every bundle includes a verifiable report, plan, source list, and asset-rights manifest."""
    sources = root / "sources" / "research.json"
    plan_json = root / "content_plan.json"
    source_list = root / "sources.md"
    rights = root / "assets" / "rights.json"
    _write_new(sources, json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2))
    _write_new(plan_json, json.dumps(plan.model_dump(mode="json"), ensure_ascii=False, indent=2))
    _write_new(source_list, "# Sources\n\n" + "\n\n".join(
        f"{source.id} · {source.title}\n{source.url}\nRetrieved: {source.retrieved_at.isoformat()}" for source in report.sources
    ) + "\n")
    _write_new(rights, json.dumps({"assets": report.assets, "policy": "Third-party assets without explicit republication permission are excluded from the bundle"}, ensure_ascii=False, indent=2))
    return [
        _file_item(sources, "research"), _file_item(plan_json, "content_plan"),
        _file_item(source_list, "source_list"), _file_item(rights, "asset_rights"),
    ]


def _render_landscape_preview(root: Path, deck: Path) -> dict:
    """Explicitly limit previews to landscape-only when an external plugin provides only landscape slides."""
    office, poppler = shutil.which("libreoffice"), shutil.which("pdftoppm")
    missing = [name for name, value in (("libreoffice", office), ("pdftoppm", poppler)) if not value]
    if missing:
        return {"status": "not_configured", "missing": missing, "files": []}
    with tempfile.TemporaryDirectory(prefix="signaldesk-preview-") as temporary:
        temp = Path(temporary)
        profile = temp / "profile"
        subprocess.run([office, "-env:UserInstallation=" + profile.as_uri(), "--headless", "--convert-to", "pdf", "--outdir", str(temp), str(deck)], check=True, capture_output=True, timeout=120)
        pdf = temp / f"{deck.stem}.pdf"
        if not pdf.is_file():
            raise RuntimeError("The external slide plugin did not produce an actual PDF; preview is unavailable")
        target = root / "previews" / "landscape"
        target.mkdir(parents=True, exist_ok=False)
        subprocess.run([poppler, "-png", "-scale-to", "1280", "-r", "96", str(pdf), str(target / "slide")], check=True, capture_output=True, timeout=120)
        pages = sorted(target.glob("slide-*.png"))
        if not pages:
            raise RuntimeError("The external slide plugin did not produce actual page images")
        files = [_file_item(page, f"preview_landscape:{index}") for index, page in enumerate(pages)]
    return {"status": "ready", "variant": "90s", "scope": "landscape-only", "has_cover": False, "files": files}


async def export_bundle(plan: ContentPlan, report: ResearchReport, output_dir: Path, options: dict | None = None) -> list[dict]:
    """Export requested content; options=None retains the historical full-export behavior."""
    if options is None:
        return await _export_legacy(plan, report, output_dir)
    if not isinstance(options, dict):
        raise ValueError("options must be an object")
    outputs = options.get("outputs", ["ppt", "scripts", "subtitles", "preview", "bundle"])
    if not isinstance(outputs, list) or not outputs or any(item not in _ALLOWED_OUTPUTS for item in outputs):
        raise ValueError(f"outputs may contain only: {sorted(_ALLOWED_OUTPUTS)}")
    outputs = list(dict.fromkeys(outputs))
    explicit_variant = bool(options.get("variant"))
    variant = str(options.get("variant") or "90s")
    if variant not in _VARIANTS:
        raise ValueError("variant must be 60s, 90s, or 5min")
    root = output_dir.expanduser().resolve()
    if root.exists() and any(root.iterdir()):
        raise FileExistsError("The export directory must be empty to avoid overwriting user files")
    root.mkdir(parents=True, exist_ok=True)
    generated: list[dict] = []
    plugins = options.get("plugins") or {}
    if not isinstance(plugins, dict):
        raise ValueError("plugins must be an object")
    ppt_plugin = str(plugins.get("ppt") or "builtin")
    audio_path: Path | None = None
    content_variants = [variant] if explicit_variant else list(_VARIANTS)
    media_variant = "90s"

    def variant_root(name: str) -> Path:
        target = root if name == "90s" else root / "variants" / name
        target.mkdir(parents=True, exist_ok=True)
        return target

    # Without a variant, retain all three durations; preview/video always use the 90s media input.
    ppt_variants = list(content_variants) if "ppt" in outputs else []
    if "preview" in outputs or "video" in outputs:
        if media_variant not in ppt_variants:
            ppt_variants.append(media_variant)
    ppt90_files: list[dict] = []
    if ppt_variants:
        render_presentation = __import__("backend.plugins", fromlist=["render_presentation"]).render_presentation
        for name in ppt_variants:
            ppt_files = render_presentation(ppt_plugin, plan, report, variant_root(name), name, options)
            if name == media_variant:
                ppt90_files = ppt_files
            if "ppt" in outputs and name in content_variants:
                generated.extend(ppt_files if name == "90s" else [{**item, "kind": f"{item['kind']}:{name}"} for item in ppt_files])

    if "scripts" in outputs:
        for name in content_variants:
            script = variant_root(name) / "script" / f"{name}.md"
            _write_new(script, _scene_script(name, plan))
            generated.append(_file_item(script, f"script:{name}"))
    if "subtitles" in outputs:
        for name in content_variants:
            captions = variant_root(name) / "captions" / f"{name}.srt"
            _write_new(captions, _scene_srt(name, plan))
            generated.append(_file_item(captions, f"subtitle:{name}"))

    preview_result: dict | None = None
    if "preview" in outputs or "video" in outputs:
        expected_decks = [root / "presentation" / "landscape.pptx", root / "presentation" / "portrait.pptx"]
        if all(deck.is_file() and not deck.is_symlink() for deck in expected_decks):
            from backend.content.preview import render_previews
            preview_result = await render_previews(root)
        else:
            external_deck = next((Path(item["path"]) for item in ppt90_files if str(item.get("path", "")).lower().endswith(".pptx")), None)
            if ppt_plugin == "builtin" or external_deck is None:
                raise NotConfigured("preview/video require landscape and portrait 90s slides; external plugins currently support landscape-only previews")
            preview_result = await asyncio.to_thread(_render_landscape_preview, root, external_deck)
        if preview_result.get("status") != "ready":
            raise NotConfigured("preview/video require configured libreoffice and pdftoppm")
        if "preview" in outputs:
            generated.extend(preview_result.get("files", []))
            preview_status = root / "previews" / "status.json"
            _write_new(preview_status, json.dumps(preview_result, ensure_ascii=False, indent=2))
            generated.append(_file_item(preview_status, "preview_status"))

    if "audio" in outputs or "video" in outputs:
        supplied = options.get("audio_path")
        if supplied:
            audio_path = _copy_audio_input(Path(str(supplied)), root)
            if "audio" in outputs:
                generated.append(_file_item(audio_path, "audio"))
        else:
            tts_plugin = str(plugins.get("tts") or "none")
            if tts_plugin in {"", "none"}:
                raise NotConfigured("Missing audio_path and no TTS plugin is configured")
            from backend.content.audio import render_audio
            audio_item = render_audio(tts_plugin, plan, report, root, media_variant)
            audio_path = Path(audio_item["path"])
            if "audio" in outputs:
                generated.append(audio_item)

    if "video" in outputs:
        if preview_result is None or audio_path is None:
            raise NotConfigured("video requires actual page frames and audio")
        files = sorted((Path(item["path"]) for item in preview_result.get("files", []) if item.get("path", "").endswith(".png") and "/landscape/" in item.get("path", "")), key=lambda p: p.name)
        # The first slide preview is a cover; video pages map one-to-one to scenes without treating the cover as a scene.
        scene_count = len(plan.variants[media_variant].scenes)
        start = 1 if preview_result.get("has_cover", True) else 0
        frames = files[start : start + scene_count]
        if len(frames) != scene_count:
            raise ValueError("The number of rendered preview pages does not match the scenes")
        from backend.content.video import compose_video, probe_video_metadata
        video_path = compose_video(frames, [scene.duration_seconds for scene in plan.variants[media_variant].scenes], audio_path, root / "video" / f"{media_variant}.mp4")
        generated.append(_file_item(video_path, f"video:{media_variant}"))
        try:
            audio_source = audio_path.resolve().relative_to(root).as_posix()
            video_relative = video_path.resolve().relative_to(root).as_posix()
        except ValueError as exc:
            raise ValueError("Video metadata requires audio and video to be inside the export directory") from exc
        metadata = {"artifact": "video", "variant": media_variant, "video_path": video_relative, "audio_source": audio_source}
        metadata.update(probe_video_metadata(video_path))
        metadata_path = root / "video" / f"{media_variant}.metadata.json"
        _write_new(metadata_path, json.dumps(metadata, ensure_ascii=False, indent=2))
        generated.append(_file_item(metadata_path, "artifact:video_metadata"))

    if "bundle" in outputs:
        generated.extend(_write_bundle_metadata(plan, report, root))
        archive = root / "signaldesk_bundle.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            for path in root.rglob("*"):
                if path.is_symlink():
                    raise ValueError("Bundles must not contain symlinks")
                if path == archive or not path.is_file() or path.name.startswith(".render-input-"):
                    continue
                _safe_child(root, path)
                bundle.write(path, path.relative_to(root).as_posix())
        generated.append(_file_item(archive, "bundle"))
    return generated
