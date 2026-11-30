"""固定链路、实例设置与内置插件目录；不接受任意可执行代码。"""
from __future__ import annotations

import shutil

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import select

from backend.api.auth import current_user, require_admin
from backend.db import db_session
from backend.models import ContentProject, Event, Job
from backend.plugins import list_plugins
from backend.pipeline.catalog import load_catalog
from backend.pipeline.config import (
    PipelineConfig, RunSpec, StrictModel, get_pipeline_config, public_config,
    resolve_route, save_pipeline_config,
)

router = APIRouter(prefix="/api")


class ConfigEdit(StrictModel):
    config: PipelineConfig
    expected_revision: int = Field(ge=1)
    secrets: dict[str, str | None] = Field(default_factory=dict, repr=False)


@router.get("/pipeline/config")
def configuration(user=Depends(current_user)):
    return public_config()


@router.get("/pipeline/catalog")
def catalog(user=Depends(current_user)):
    try:
        return load_catalog()
    except ValueError as exc:
        raise HTTPException(503, "主题目录配置无效") from exc


@router.put("/pipeline/config")
def configure(data: ConfigEdit, user=Depends(current_user)):
    require_admin(user)
    try:
        save_pipeline_config(data.config, data.secrets, data.expected_revision)
    except FileExistsError as exc:
        raise HTTPException(409, str(exc)) from None
    except ValueError:
        raise HTTPException(422, "实例配置无效，请检查密钥引用、文件权限和选项") from None
    return public_config()


class ConnectionTest(StrictModel):
    task: str = Field(default="research", pattern=r"^[a-z_]{1,80}$")


@router.post("/pipeline/test-connection")
async def test_connection(data: ConnectionTest, user=Depends(current_user)):
    require_admin(user)
    try:
        settings, route = resolve_route(data.task, enforce_billing=False)
        if not settings.llm_api_key and settings.llm_mode != "gateway_plan":
            raise HTTPException(424, "请先保存对应路由的 API key")
        headers = {"Authorization": f"Bearer {settings.llm_api_key}"} if settings.llm_api_key else {}
        async with httpx.AsyncClient(timeout=8, follow_redirects=False, trust_env=False,
                                     proxy=None if settings.llm_mode == "gateway_plan" else settings.http_proxy) as client:
            response = await client.get(settings.llm_base_url.rstrip("/") + "/models", headers=headers)
        if response.status_code != 200 or len(response.content) > 1024 * 1024:
            raise HTTPException(424, f"模型列表探测未通过（HTTP {response.status_code}）；未发起推理")
        models = response.json().get("data", [])
        return {"ok": True, "models": [m["id"] for m in models[:100] if isinstance(m, dict) and isinstance(m.get("id"), str)],
                "message": f"模型列表可达；当前选择 {route['model']}。尚未验证推理质量或账单。"}
    except httpx.HTTPError:
        raise HTTPException(424, "模型列表连接失败；请核对地址、网络与 key，未发起推理") from None
    except (ValueError, KeyError):
        raise HTTPException(424, "模型列表不符合兼容协议；未发起推理") from None


def plugin_catalog() -> dict:
    config = get_pipeline_config()
    return {"items": [{"id": "video-compose", "name": "PPT＋口播合成视频", "version": "1.0.0",
        "description": "把 PPT 实际页面与真实配音合成 MP4；安装后追加到固定链路末尾，不自动发布。",
        "capabilities": ["video"], "installed": "video-compose" in config.installed_plugins,
        "bundled": True, "license": "MIT（FFmpeg 与声音/素材另有许可）",
        "requirements": ["FFmpeg/ffprobe", "PPT 实际页面", "真实音频或已配置 TTS 插件"]}],
        "adapters": list_plugins()}


@router.get("/plugins")
def plugins(user=Depends(current_user)):
    return plugin_catalog()


def _change_plugin(plugin_id: str, installed: bool, user):
    require_admin(user)
    if plugin_id != "video-compose":
        raise HTTPException(404, "未找到受支持的内置插件；不会下载执行未知代码")
    config = get_pipeline_config()
    payload = config.model_dump()
    payload["installed_plugins"] = ["video-compose"] if installed else []
    payload["stages"]["video"] = installed
    if installed:
        payload["stages"].update(ppt=True, preview=True)
    try:
        save_pipeline_config(PipelineConfig.model_validate(payload), {}, config.revision)
    except FileExistsError as exc:
        raise HTTPException(409, str(exc)) from None
    return plugin_catalog()


@router.post("/plugins/{plugin_id}/install")
def install_plugin(plugin_id: str, user=Depends(current_user)):
    return _change_plugin(plugin_id, True, user)


@router.post("/plugins/{plugin_id}/uninstall")
def uninstall_plugin(plugin_id: str, user=Depends(current_user)):
    return _change_plugin(plugin_id, False, user)


@router.get("/pipeline/graph")
def graph(event_id: str | None = None, user=Depends(current_user)):
    cfg = get_pipeline_config()
    spec = RunSpec(revision=cfg.revision, topic_id=cfg.topic.id, stages=cfg.stages,
                   plugins=cfg.plugins, prompts=cfg.prompts, installed_plugins=cfg.installed_plugins)
    latest = {}
    event = None
    if event_id:
        with db_session() as session:
            event = session.get(Event, event_id)
            if not event:
                raise HTTPException(404, "事件不存在")
            project = session.scalar(select(ContentProject).where(ContentProject.event_id == event_id))
            if project and project.run_spec:
                spec = RunSpec.model_validate(project.run_spec)
            jobs = session.scalars(select(Job).where(Job.event_id == event_id).order_by(Job.created_at.desc())).all()
            for job in jobs:
                latest.setdefault(job.kind, job)
    definitions = [("collect", "公开信息采集", True, "collect"),
                   ("filter", "主题筛选与归并", True, "collect"),
                   ("research", "证据研究", spec.stages.research, "research"),
                   ("plan", "内容计划", spec.stages.plan, "plan"),
                   ("ppt", "PPT 制作", spec.stages.ppt, "render"),
                   ("narration", "口播文本", True, "narration"),
                   ("export", "导出产物", any(getattr(spec.stages, x) for x in ("ppt", "scripts", "subtitles", "bundle")), "render")]
    if "video-compose" in spec.installed_plugins:
        definitions.append(("video", "PPT＋口播合成视频", spec.stages.video, "render"))
    nodes = []
    for stage, label, enabled, kind in definitions:
        status, reason = ("pending", "尚未运行") if event else ("configured", "配置就绪，尚未运行")
        if not enabled:
            status, reason = "skipped", "此阶段已停用，不会排队执行"
        elif event and stage in ("collect", "filter"):
            if stage == "filter" and not event.selection:
                status, reason = "pending", "历史事件尚未记录当前筛选结果"
            else:
                status, reason = "succeeded", "该事件已实际采集入库" if stage == "collect" else "查看事件的主题与筛选证据"
        else:
            job = latest.get(kind)
            if stage == "narration" and not job:
                job = latest.get("plan")
                reason = "口播来自已验证计划；可另行追加 prompt 独立重写"
            if job and enabled:
                status = {"leased": "running", "blocked": "blocked", "obsolete": "skipped"}.get(job.status, job.status)
                if job.status in ("failed", "blocked"):
                    reason = "任务失败或缺少依赖，请查看任务错误"
                elif status == "succeeded":
                    reason = "对应任务已实际完成"
                elif status in ("running", "queued"):
                    reason = "属于同一导出任务，按依赖顺序执行" if kind == "render" else "任务正在运行" if status == "running" else "任务已排队"
        if not event and enabled and stage in ("research", "plan", "narration"):
            try:
                settings, _ = resolve_route("research" if stage == "research" else "content_plan", enforce_billing=False)
                if not settings.llm_api_key and settings.llm_mode != "gateway_plan":
                    status, reason = "blocked", "请配置 API key"
                elif not cfg.billing_consent:
                    status, reason = "blocked", "请确认 API 日预算"
            except (ValueError, KeyError):
                status, reason = "blocked", "模型路由配置不完整"
        if stage == "video" and enabled and status not in ("succeeded", "running", "queued"):
            if "video-compose" not in cfg.installed_plugins:
                status, reason = "blocked", "插件已卸载，新任务不会执行"
            elif not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
                status, reason = "blocked", "需要安装 FFmpeg/ffprobe"
            elif not spec.audio_media_id and (not spec.stages.tts or spec.plugins.get("tts", "none") == "none"):
                status, reason = "blocked", "请选择合法音频或配置 TTS 配音插件"
        nodes.append({"id": stage, "label": label, "enabled": enabled, "status": status,
                      "reason": reason, "optional": stage in ("ppt", "video"),
                      "plugin_id": "video-compose" if stage == "video" else spec.plugins.get(stage)})
    edges = [{"source": a, "target": b} for a, b in (("collect", "filter"), ("filter", "research"),
             ("research", "plan"), ("plan", "ppt"), ("plan", "narration"), ("ppt", "export"), ("narration", "export"))]
    if "video-compose" in spec.installed_plugins:
        edges.append({"source": "export", "target": "video"})
    return {"nodes": nodes, "edges": edges, "revision": spec.revision, "topic": cfg.topic.model_dump()}
