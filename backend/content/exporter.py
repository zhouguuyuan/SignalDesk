"""导出内容、字幕、来源和渲染产物；不写数据库、不覆盖已有目录。"""
from __future__ import annotations

import json
import mimetypes
import shutil
import subprocess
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


async def export_bundle(plan: ContentPlan, report: ResearchReport, output_dir: Path) -> list[dict]:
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
            if path.is_file() and path != archive and not path.name.startswith(".render-input-"):
                if path.is_symlink():
                    raise ValueError('素材包不得包含符号链接')
                _safe_child(root, path)
                bundle.write(path, path.relative_to(root).as_posix())
    generated.append(_file_item(archive, "bundle"))
    return generated
