"""Fixed pipeline, instance settings, and built-in plugin catalog; arbitrary executable code is not accepted."""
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
        raise HTTPException(503, "Invalid topic catalog configuration") from exc


@router.put("/pipeline/config")
def configure(data: ConfigEdit, user=Depends(current_user)):
    require_admin(user)
    try:
        save_pipeline_config(data.config, data.secrets, data.expected_revision)
    except FileExistsError as exc:
        raise HTTPException(409, str(exc)) from None
    except ValueError:
        raise HTTPException(422, "Invalid instance configuration; check key references, file permissions, and options") from None
    return public_config()


class ConnectionTest(StrictModel):
    task: str = Field(default="research", pattern=r"^[a-z_]{1,80}$")


@router.post("/pipeline/test-connection")
async def test_connection(data: ConnectionTest, user=Depends(current_user)):
    require_admin(user)
    try:
        settings, route = resolve_route(data.task, enforce_billing=False)
        if not settings.llm_api_key and settings.llm_mode != "gateway_plan":
            raise HTTPException(424, "Save the API key for the selected route first")
        headers = {"Authorization": f"Bearer {settings.llm_api_key}"} if settings.llm_api_key else {}
        async with httpx.AsyncClient(timeout=8, follow_redirects=False, trust_env=False,
                                     proxy=None if settings.llm_mode == "gateway_plan" else settings.http_proxy) as client:
            response = await client.get(settings.llm_base_url.rstrip("/") + "/models", headers=headers)
        if response.status_code != 200 or len(response.content) > 1024 * 1024:
            raise HTTPException(424, f"Model catalog probe failed (HTTP {response.status_code}); no inference was requested")
        models = response.json().get("data", [])
        return {"ok": True, "models": [m["id"] for m in models[:100] if isinstance(m, dict) and isinstance(m.get("id"), str)],
                "message": f"Model catalog is reachable; selected model: {route['model']}. Inference quality and billing are not yet verified."}
    except httpx.HTTPError:
        raise HTTPException(424, "Could not reach the model catalog; check the URL, network, and key. No inference was requested") from None
    except (ValueError, KeyError):
        raise HTTPException(424, "Model catalog does not match the compatible protocol; no inference was requested") from None


def plugin_catalog() -> dict:
    config = get_pipeline_config()
    return {"items": [{"id": "video-compose", "name": "Slides and narration to video", "version": "1.0.0",
        "description": "Combine rendered slides and actual narration audio into MP4. Installation appends this stage to the fixed pipeline without automatic publication.",
        "capabilities": ["video"], "installed": "video-compose" in config.installed_plugins,
        "bundled": True, "license": "MIT (FFmpeg, audio, and assets have separate licenses)",
        "requirements": ["FFmpeg/ffprobe", "Rendered slide pages", "Actual audio or a configured TTS plugin"]}],
        "adapters": list_plugins()}


@router.get("/plugins")
def plugins(user=Depends(current_user)):
    return plugin_catalog()


def _change_plugin(plugin_id: str, installed: bool, user):
    require_admin(user)
    if plugin_id != "video-compose":
        raise HTTPException(404, "Supported built-in plugin not found; unknown code will not be downloaded or executed")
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
                raise HTTPException(404, "Event not found")
            project = session.scalar(select(ContentProject).where(ContentProject.event_id == event_id))
            if project and project.run_spec:
                spec = RunSpec.model_validate(project.run_spec)
            jobs = session.scalars(select(Job).where(Job.event_id == event_id).order_by(Job.created_at.desc())).all()
            for job in jobs:
                latest.setdefault(job.kind, job)
    definitions = [("collect", "Public-source collection", True, "collect"),
                   ("filter", "Topic filtering and grouping", True, "collect"),
                   ("research", "Evidence research", spec.stages.research, "research"),
                   ("plan", "Content plan", spec.stages.plan, "plan"),
                   ("ppt", "Slide production", spec.stages.ppt, "render"),
                   ("narration", "Narration text", True, "narration"),
                   ("export", "Export artifacts", any(getattr(spec.stages, x) for x in ("ppt", "scripts", "subtitles", "bundle")), "render")]
    if "video-compose" in spec.installed_plugins:
        definitions.append(("video", "Slides and narration to video", spec.stages.video, "render"))
    nodes = []
    for stage, label, enabled, kind in definitions:
        status, reason = ("pending", "Not yet run") if event else ("configured", "Configured, not yet run")
        if not enabled:
            status, reason = "skipped", "This stage is disabled and will not be queued"
        elif event and stage in ("collect", "filter"):
            if stage == "filter" and not event.selection:
                status, reason = "pending", "This historical event has no recorded result for the current filter"
            else:
                status, reason = "succeeded", "This event has been collected and stored" if stage == "collect" else "See the topic and filtering evidence for this event"
        else:
            job = latest.get(kind)
            if stage == "narration" and not job:
                job = latest.get("plan")
                reason = "Narration comes from the validated plan; an additional prompt can request a separate rewrite"
            if job and enabled:
                status = {"leased": "running", "blocked": "blocked", "obsolete": "skipped"}.get(job.status, job.status)
                if job.status in ("failed", "blocked"):
                    reason = "The task failed or is missing dependencies; inspect its error"
                elif status == "succeeded":
                    reason = "The corresponding task has completed"
                elif status in ("running", "queued"):
                    reason = "Part of the same export task, executed in dependency order" if kind == "render" else "Task running" if status == "running" else "Task queued"
        if not event and enabled and stage in ("research", "plan", "narration"):
            try:
                settings, _ = resolve_route("research" if stage == "research" else "content_plan", enforce_billing=False)
                if not settings.llm_api_key and settings.llm_mode != "gateway_plan":
                    status, reason = "blocked", "Configure an API key"
                elif not cfg.billing_consent:
                    status, reason = "blocked", "Confirm the daily API budget"
            except (ValueError, KeyError):
                status, reason = "blocked", "Model route configuration is incomplete"
        if stage == "video" and enabled and status not in ("succeeded", "running", "queued"):
            if "video-compose" not in cfg.installed_plugins:
                status, reason = "blocked", "The plugin is uninstalled; new tasks will not run"
            elif not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
                status, reason = "blocked", "Install FFmpeg/ffprobe"
            elif not spec.audio_media_id and (not spec.stages.tts or spec.plugins.get("tts", "none") == "none"):
                status, reason = "blocked", "Select valid audio or configure a TTS narration plugin"
        nodes.append({"id": stage, "label": label, "enabled": enabled, "status": status,
                      "reason": reason, "optional": stage in ("ppt", "video"),
                      "plugin_id": "video-compose" if stage == "video" else spec.plugins.get(stage)})
    edges = [{"source": a, "target": b} for a, b in (("collect", "filter"), ("filter", "research"),
             ("research", "plan"), ("plan", "ppt"), ("plan", "narration"), ("ppt", "export"), ("narration", "export"))]
    if "video-compose" in spec.installed_plugins:
        edges.append({"source": "export", "target": "video"})
    return {"nodes": nodes, "edges": edges, "revision": spec.revision, "topic": cfg.topic.model_dump()}
