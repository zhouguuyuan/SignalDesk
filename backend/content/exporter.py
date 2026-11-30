"""导出内容、字幕、来源和渲染产物；不写数据库、不覆盖已有目录。"""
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
        raise ValueError("渲染器输出越过导出目录")
    return resolved


def _run_renderer(plan: ContentPlan, report: ResearchReport, output_dir: Path, variant: str = "90s") -> list[dict]:
    renderer = _ROOT / "renderer" / "render.mjs"
    node = shutil.which("node")
    if node is None or not renderer.is_file():
        raise NotConfigured("未配置 Node 渲染器（需要 node 和 renderer/render.mjs）")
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
            raise ValueError("渲染器输出缺少 files")
        checked = []
        for item in files:
            if not isinstance(item, dict) or not isinstance(item.get("path"), str):
                raise ValueError("渲染器文件项无效")
            path = _safe_child(output_dir, Path(item["path"]))
            if not path.is_file():
                raise ValueError("渲染器声明了不存在的文件")
            checked.append({"kind": str(item.get("kind") or path.stem), "path": str(path), "media_type": str(item.get("media_type") or mimetypes.guess_type(path.name)[0] or "application/octet-stream"), "size": path.stat().st_size})
        return checked
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("渲染器超时") from exc
    finally:
        input_path.unlink(missing_ok=True)


def _write_new(path: Path, content: str) -> None:
    if path.exists():
        raise FileExistsError(f"拒绝覆盖已有文件: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _scene_script(variant: str, plan: ContentPlan) -> str:
    lines = [f"SignalDesk {variant} 脚本", ""]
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
        raise FileExistsError("导出目录必须为空，避免覆盖用户文件")
    root.mkdir(parents=True, exist_ok=True)
    generated: list[dict] = []
    # 渲染器是正式导出的必要依赖；缺失时明确 NotConfigured，不返回假产物。
    rendered = _run_renderer(plan, report, root)
    generated.extend(rendered)
    # 90s 保持现有路径；其他时长单独排版，不复用或裁切 90s 幻灯片。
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
        # 由于 _scene_srt 仅使用 plan，保持调用参数用于清晰的导出接口。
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
    _write_new(source_list, '# 来源清单\n\n' + '\n\n'.join(
        f'{s.id} · {s.title}\n{s.url}\n获取时间：{s.retrieved_at.isoformat()}' for s in report.sources) + '\n')
    rights = root / 'assets' / 'rights.json'
    _write_new(rights, json.dumps({'assets': report.assets,
        'policy': '未明确允许再发布的第三方素材不包含在素材包中'}, ensure_ascii=False, indent=2))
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
                raise ValueError('素材包不得包含符号链接')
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
        raise ValueError("audio_path 必须是合法的本地音频文件")
    source = source.resolve()
    if not source.is_file():
        raise ValueError("audio_path 必须是合法的本地音频文件")
    target = root / "audio" / source.name
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise FileExistsError(f"拒绝覆盖已有文件: {target}")
    shutil.copyfile(source, target)
    return target


def _write_bundle_metadata(plan: ContentPlan, report: ResearchReport, root: Path) -> list[dict]:
    """bundle 始终携带可复核的报告、计划、来源和素材权利清单。"""
    sources = root / "sources" / "research.json"
    plan_json = root / "content_plan.json"
    source_list = root / "sources.md"
    rights = root / "assets" / "rights.json"
    _write_new(sources, json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2))
    _write_new(plan_json, json.dumps(plan.model_dump(mode="json"), ensure_ascii=False, indent=2))
    _write_new(source_list, "# 来源清单\n\n" + "\n\n".join(
        f"{source.id} · {source.title}\n{source.url}\n获取时间：{source.retrieved_at.isoformat()}" for source in report.sources
    ) + "\n")
    _write_new(rights, json.dumps({"assets": report.assets, "policy": "未明确允许再发布的第三方素材不包含在素材包中"}, ensure_ascii=False, indent=2))
    return [
        _file_item(sources, "research"), _file_item(plan_json, "content_plan"),
        _file_item(source_list, "source_list"), _file_item(rights, "asset_rights"),
    ]


def _render_landscape_preview(root: Path, deck: Path) -> dict:
    """外部插件只有横版 PPT 时提供明确的 landscape-only 预览范围。"""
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
            raise RuntimeError("外部 PPT 未生成实际 PDF，不能提供预览")
        target = root / "previews" / "landscape"
        target.mkdir(parents=True, exist_ok=False)
        subprocess.run([poppler, "-png", "-scale-to", "1280", "-r", "96", str(pdf), str(target / "slide")], check=True, capture_output=True, timeout=120)
        pages = sorted(target.glob("slide-*.png"))
        if not pages:
            raise RuntimeError("外部 PPT 未生成实际页面图片")
        files = [_file_item(page, f"preview_landscape:{index}") for index, page in enumerate(pages)]
    return {"status": "ready", "variant": "90s", "scope": "landscape-only", "has_cover": False, "files": files}


async def export_bundle(plan: ContentPlan, report: ResearchReport, output_dir: Path, options: dict | None = None) -> list[dict]:
    """按需导出内容；options=None 保持历史全量导出行为。"""
    if options is None:
        return await _export_legacy(plan, report, output_dir)
    if not isinstance(options, dict):
        raise ValueError("options 必须是对象")
    outputs = options.get("outputs", ["ppt", "scripts", "subtitles", "preview", "bundle"])
    if not isinstance(outputs, list) or not outputs or any(item not in _ALLOWED_OUTPUTS for item in outputs):
        raise ValueError(f"outputs 只能包含: {sorted(_ALLOWED_OUTPUTS)}")
    outputs = list(dict.fromkeys(outputs))
    explicit_variant = bool(options.get("variant"))
    variant = str(options.get("variant") or "90s")
    if variant not in _VARIANTS:
        raise ValueError("variant 必须是 60s、90s 或 5min")
    root = output_dir.expanduser().resolve()
    if root.exists() and any(root.iterdir()):
        raise FileExistsError("导出目录必须为空，避免覆盖用户文件")
    root.mkdir(parents=True, exist_ok=True)
    generated: list[dict] = []
    plugins = options.get("plugins") or {}
    if not isinstance(plugins, dict):
        raise ValueError("plugins 必须是对象")
    ppt_plugin = str(plugins.get("ppt") or "builtin")
    audio_path: Path | None = None
    content_variants = [variant] if explicit_variant else list(_VARIANTS)
    media_variant = "90s"

    def variant_root(name: str) -> Path:
        target = root if name == "90s" else root / "variants" / name
        target.mkdir(parents=True, exist_ok=True)
        return target

    # 未指定 variant 时维持三变体承诺；preview/video 永远以 90s 为媒体输入。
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
                raise NotConfigured("preview/video 需要 90s PPT 同时提供 landscape 与 portrait；外部插件当前仅支持 landscape-only 预览")
            preview_result = await asyncio.to_thread(_render_landscape_preview, root, external_deck)
        if preview_result.get("status") != "ready":
            raise NotConfigured("preview/video 需要配置 libreoffice 和 pdftoppm")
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
                raise NotConfigured("缺少 audio_path，且未配置 TTS 插件")
            from backend.content.audio import render_audio
            audio_item = render_audio(tts_plugin, plan, report, root, media_variant)
            audio_path = Path(audio_item["path"])
            if "audio" in outputs:
                generated.append(audio_item)

    if "video" in outputs:
        if preview_result is None or audio_path is None:
            raise NotConfigured("video 需要实际页面帧和音频")
        files = sorted((Path(item["path"]) for item in preview_result.get("files", []) if item.get("path", "").endswith(".png") and "/landscape/" in item.get("path", "")), key=lambda p: p.name)
        # PPT 预览首张为封面；视频页面与分镜一一对应，不将封面冒充分镜。
        scene_count = len(plan.variants[media_variant].scenes)
        start = 1 if preview_result.get("has_cover", True) else 0
        frames = files[start : start + scene_count]
        if len(frames) != scene_count:
            raise ValueError("实际预览页面数量与分镜不匹配")
        from backend.content.video import compose_video, probe_video_metadata
        video_path = compose_video(frames, [scene.duration_seconds for scene in plan.variants[media_variant].scenes], audio_path, root / "video" / f"{media_variant}.mp4")
        generated.append(_file_item(video_path, f"video:{media_variant}"))
        try:
            audio_source = audio_path.resolve().relative_to(root).as_posix()
            video_relative = video_path.resolve().relative_to(root).as_posix()
        except ValueError as exc:
            raise ValueError("视频元数据要求音频和视频位于导出目录内") from exc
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
                    raise ValueError("素材包不得包含符号链接")
                if path == archive or not path.is_file() or path.name.startswith(".render-input-"):
                    continue
                _safe_child(root, path)
                bundle.write(path, path.relative_to(root).as_posix())
        generated.append(_file_item(archive, "bundle"))
    return generated
