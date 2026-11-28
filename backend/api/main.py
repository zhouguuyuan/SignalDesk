"""编辑部 API；所有业务数据来自 PostgreSQL，不提供默认演示数据。"""

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from datetime import datetime
from typing import Literal
from uuid import uuid4
from urllib.parse import urlsplit
import yaml
from fastapi import FastAPI, HTTPException, Depends, UploadFile, File
from fastapi.responses import FileResponse, JSONResponse
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from sqlalchemy import select, func, text
from sqlalchemy.exc import OperationalError
from backend.models import (
    Source,
    User,
    Article,
    Event,
    EventArticle,
    EventSnapshot,
    Job,
    ContentProject,
    ResearchReportRecord,
    ContentPlanVersion,
    Artifact,
    Publication,
    PerformanceMetric,
    ModelCall,
    now,
)
from backend.db import db_session
from backend.contracts import ContentPlan, ResearchReport, NotConfigured, BudgetExceeded
from backend.settings import get_settings, ROOT
from backend.api.auth import router as auth_router, current_user, require_editor, require_admin
from backend.jobs.queue import enqueue

from backend.notifications.feishu import router as feishu_router

from backend.api.key_portal import router as key_portal_router

app = FastAPI(title="SignalDesk", docs_url=None, redoc_url=None)
app.include_router(auth_router)
app.include_router(key_portal_router)
app.include_router(feishu_router)


def row(obj):
    if obj is None:
        return None
    return jsonable_encoder(
        {
            c.name: getattr(obj, c.name)
            for c in obj.__table__.columns
            if c.name not in ("embedding", "password_hash")
        }
    )


@app.exception_handler(OperationalError)
async def database_error(request, exc):
    return JSONResponse(status_code=503, content={"detail": "数据库不可用，请检查 PostgreSQL 服务与迁移"})


@app.exception_handler(NotConfigured)
async def missing_config(request, exc):
    return JSONResponse(status_code=424, content={"detail": str(exc)})


@app.exception_handler(BudgetExceeded)
async def budget_error(request, exc):
    return JSONResponse(status_code=429, content={"detail": str(exc)})


@app.get("/api/health")
def health():
    try:
        with db_session() as session:
            session.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ok"}
    except OperationalError:
        return JSONResponse(status_code=503, content={"status": "degraded", "database": "unavailable"})


@app.get("/api/events")
def events(
    status: str = "",
    q: str = "",
    sort: str = "score",
    page: int = 1,
    limit: int = 50,
    user=Depends(current_user),
):
    if page < 1 or not 1 <= limit <= 100 or len(q) > 300:
        raise HTTPException(422, "分页或搜索参数无效")
    conditions = []
    if status:
        conditions.append(Event.status == status)
    if q:
        conditions.append(Event.title.ilike("%" + q.replace("%", r"\%").replace("_", r"\_") + "%"))
    with db_session() as session:
        total = session.scalar(select(func.count()).select_from(Event).where(*conditions))
        orders = {
            "score": Event.score.desc().nulls_last(),
            "updated_at": Event.updated_at.desc(),
            "first_seen_at": Event.first_seen_at.desc(),
        }
        if sort not in orders:
            raise HTTPException(422, "不支持的排序方式")
        order = orders[sort]
        found = session.scalars(
            select(Event).where(*conditions).order_by(order, Event.id).offset((page - 1) * limit).limit(limit)
        ).all()
        items = []
        for event in found:
            data = row(event)
            data["article_count"] = session.scalar(
                select(func.count()).select_from(EventArticle).where(EventArticle.event_id == event.id)
            )
            items.append(data)
        return {"items": items, "total": total, "page": page, "limit": limit}


def get_event(session, event_id):
    event = session.get(Event, event_id)
    if not event:
        raise HTTPException(404, "事件不存在")
    return event


@app.get("/api/events/{event_id}")
def event_detail(event_id: str, user=Depends(current_user)):
    with db_session() as session:
        event = get_event(session, event_id)
        articles = []
        for article, source in session.execute(
            select(Article, Source)
            .join(Source, Article.source_id == Source.id)
            .join(EventArticle, EventArticle.article_id == Article.id)
            .where(EventArticle.event_id == event_id)
        ):
            data = row(article)
            data.update(source_name=source.name, source_official=source.official, region=source.region)
            articles.append(data)
        snapshots = session.scalars(
            select(EventSnapshot).where(EventSnapshot.event_id == event_id).order_by(EventSnapshot.created_at)
        ).all()
        report = session.scalar(
            select(ResearchReportRecord)
            .where(ResearchReportRecord.event_id == event_id)
            .order_by(ResearchReportRecord.version.desc())
            .limit(1)
        )
        project = session.scalar(select(ContentProject).where(ContentProject.event_id == event_id))
        plan = (
            session.scalar(
                select(ContentPlanVersion).where(
                    ContentPlanVersion.project_id == project.id,
                    ContentPlanVersion.version == project.current_version,
                )
            )
            if project
            else None
        )
        artifacts = session.scalars(
            select(Artifact).where(Artifact.event_id == event_id).order_by(Artifact.created_at.desc())
        ).all()
        jobs = session.scalars(
            select(Job).where(Job.event_id == event_id).order_by(Job.created_at.desc()).limit(30)
        ).all()
        owner = session.get(User, event.owner_id) if event.owner_id else None
        return {
            "event": dict(row(event), owner_name=owner.username if owner else None,
                can_claim=user.role in ("admin", "editor") and event.owner_id in (None, user.id) and event.status != "published"),
            "articles": articles,
            "snapshots": [row(s) for s in snapshots],
            "report": report.data if report else None,
            "project": row(project),
            "plan": plan.data if plan else None,
            "artifacts": [dict(row(a), stale=(not plan or a.plan_version_id != plan.id)) for a in artifacts],
            "jobs": [row(j) for j in jobs],
        }


def selection_snapshot(event):
    return jsonable_encoder(
        {
            "score": event.score,
            "coverage": event.score_coverage,
            "factors": event.factors,
            "event_type": event.event_type,
            "event_revision": event.revision,
            "decision_at": now(),
            "first_seen_at": event.first_seen_at,
        }
    )


def claim_event(session, event_id, user_id):
    event = session.scalar(select(Event).where(Event.id == event_id).with_for_update())
    if not event:
        raise HTTPException(404, "事件不存在")
    if event.owner_id and event.owner_id != user_id:
        raise HTTPException(409, "该事件已由其他成员认领")
    if event.status == "published":
        raise HTTPException(409, "该事件已发布，请查看现有制作工程")
    event.owner_id = user_id
    if event.status not in ("researching", "producing", "ready"):
        event.status = "claimed"
    project = session.scalar(select(ContentProject).where(ContentProject.event_id == event_id))
    if not project:
        project = ContentProject(event_id=event_id)
        session.add(project)
    job = enqueue(
        session,
        "research",
        {"event_revision": event.revision, "selection_snapshot": selection_snapshot(event)},
        f"research:{event_id}:{event.revision}",
        event_id,
    )
    session.flush()
    return {"event_id": event_id, "job_id": job.id, "status": job.status}


@app.post("/api/events/{event_id}/claim")
def claim(event_id: str, user=Depends(current_user)):
    require_editor(user)
    with db_session() as session:
        return claim_event(session, event_id, user.id)


class Decision(BaseModel):
    action: Literal["observe", "ignore"]


@app.post("/api/events/{event_id}/decision")
def decision(event_id: str, data: Decision, user=Depends(current_user)):
    require_editor(user)
    with db_session() as session:
        event = session.scalar(select(Event).where(Event.id == event_id).with_for_update())
        if not event:
            raise HTTPException(404, "事件不存在")
        if event.owner_id:
            raise HTTPException(409, "已认领事件不能直接归档，请在制作工程中处理")
        event.status = "observing" if data.action == "observe" else "archived"
        return {"status": event.status}


@app.post("/api/events/{event_id}/research")
def research(event_id: str, user=Depends(current_user)):
    require_editor(user)
    with db_session() as session:
        event = get_event(session, event_id)
        if not event.owner_id:
            return claim_event(session, event_id, user.id)
        job = enqueue(
            session,
            "research",
            {"event_revision": event.revision, "selection_snapshot": selection_snapshot(event)},
            f"research:{event_id}:{event.revision}",
            event_id,
        )
        if job.status in ("failed", "blocked"):
            job.status = "queued"
            job.attempts = 0
            job.error = None
            job.run_after = now()
        return {"job_id": job.id, "status": job.status}


@app.get("/api/jobs")
def jobs(user=Depends(current_user)):
    with db_session() as session:
        total = session.scalar(select(func.count()).select_from(Job))
        items = session.scalars(select(Job).order_by(Job.created_at.desc()).limit(100)).all()
        return {"items": [row(j) for j in items], "total": total, "limit": 100}


@app.post("/api/jobs/{job_id}/retry")
def retry_job(job_id: str, user=Depends(current_user)):
    require_editor(user)
    with db_session() as session:
        job = session.scalar(select(Job).where(Job.id == job_id).with_for_update())
        if not job:
            raise HTTPException(404, "任务不存在")
        if job.status not in ("failed", "blocked"):
            raise HTTPException(409, "仅失败或配置阻塞的任务允许手工重试")
        # 通知发生网络歧义后由人明确重试，不进行无条件自动重发。
        job.status = "queued"
        job.attempts = 0
        job.error = None
        job.run_after = now()
        return row(job)


def project_plan(session, project_id, expected_version):
    project = session.scalar(select(ContentProject).where(ContentProject.id == project_id).with_for_update())
    if not project:
        raise HTTPException(404, "内容工程不存在")
    if project.current_version != expected_version:
        raise HTTPException(409, "内容已被更新，请刷新后重新编辑")
    plan = session.scalar(
        select(ContentPlanVersion).where(
            ContentPlanVersion.project_id == project_id, ContentPlanVersion.version == expected_version
        )
    )
    if not plan:
        raise HTTPException(409, "内容计划尚未生成")
    return project, plan


def validate_plan(plan, report):
    from backend.content.planner import validate_plan_against_report

    try:
        validate_plan_against_report(plan, report)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if plan.event_id != report.event_id:
        raise HTTPException(422, "内容计划与研究事件不匹配")
    source_ids = {s.id for s in report.sources}
    fact_ids = {f.id for f in report.confirmed_facts}
    for variant in plan.variants.values():
        for scene in variant.scenes:
            if not set(scene.source_ids) <= source_ids or not set(scene.fact_ids) <= fact_ids:
                raise HTTPException(422, "分镜引用了报告外的来源或未经确认的事实")


class PlanEdit(BaseModel):
    expected_version: int = Field(ge=1)
    plan: ContentPlan


@app.patch("/api/projects/{project_id}/plan")
def edit_plan(project_id: str, data: PlanEdit, user=Depends(current_user)):
    require_editor(user)
    with db_session() as session:
        project, previous = project_plan(session, project_id, data.expected_version)
        report = session.get(ResearchReportRecord, project.report_id)
        if data.plan.report_id != project.report_id or data.plan.event_id != project.event_id:
            raise HTTPException(422, "不得通过编辑切换研究报告或事件")
        validate_plan(data.plan, ResearchReport.model_validate(report.data))
        version = project.current_version + 1
        session.add(
            ContentPlanVersion(
                project_id=project_id,
                version=version,
                data=data.plan.model_dump(mode="json"),
                created_by=user.id,
            )
        )
        project.current_version = version
        get_event(session, project.event_id).status = "producing"
        return {"version": version, "plan": data.plan.model_dump(mode="json")}


class VersionInput(BaseModel):
    expected_version: int = Field(ge=1)


class Regenerate(VersionInput):
    variant: Literal["60s", "90s", "5min"]
    scene_id: str = Field(max_length=100)
    instruction: str = Field(min_length=1, max_length=2000)


@app.post("/api/projects/{project_id}/render")
def render(project_id: str, data: VersionInput, user=Depends(current_user)):
    require_editor(user)
    with db_session() as session:
        project, plan = project_plan(session, project_id, data.expected_version)
        job = enqueue(session, "render", {"plan_version_id": plan.id}, f"render:{plan.id}", project.event_id)
        return {"job_id": job.id, "status": job.status}


@app.post("/api/projects/{project_id}/regenerate")
def regenerate(project_id: str, data: Regenerate, user=Depends(current_user)):
    require_editor(user)
    with db_session() as session:
        project, plan = project_plan(session, project_id, data.expected_version)
        payload = data.model_dump() | {
            "project_id": project_id,
            "plan_version_id": plan.id,
            "user_id": user.id,
        }
        # 同一输入版本上的分镜重生成唯一，避免连点付费；新指令须先等待或显式重试。
        job = enqueue(
            session,
            "regenerate",
            payload,
            f"regenerate:{plan.id}:{data.variant}:{data.scene_id}",
            project.event_id,
        )
        return {"job_id": job.id, "status": job.status}


def safe_storage_path(raw):
    root = get_settings().storage_dir.resolve()
    path = Path(raw).resolve()
    if not path.is_relative_to(root) or path == root:
        raise HTTPException(403, "文件路径不在存储目录内")
    return path


@app.get("/api/artifacts/{artifact_id}/download")
def download(artifact_id: str, user=Depends(current_user)):
    with db_session() as session:
        artifact = session.get(Artifact, artifact_id)
        if not artifact:
            raise HTTPException(404, "产物不存在")
        path = safe_storage_path(artifact.path)
        if not path.is_file():
            raise HTTPException(410, "产物文件缺失，请重新渲染")
        return FileResponse(
            path,
            media_type=artifact.media_type,
            filename=path.name,
            headers={"X-Content-Type-Options": "nosniff"},
        )


@app.get("/api/artifacts/{artifact_id}/preview")
def preview_artifact(artifact_id: str, user=Depends(current_user)):
    with db_session() as session:
        artifact = session.get(Artifact, artifact_id)
        if not artifact or artifact.media_type != "image/png":
            raise HTTPException(404, "预览图片不存在")
        path = safe_storage_path(artifact.path)
        if not path.is_file():
            raise HTTPException(410, "预览文件缺失，请重新渲染")
        return FileResponse(
            path,
            media_type="image/png",
            headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
        )


@app.get("/api/sources")
def sources(user=Depends(current_user)):
    with db_session() as session:
        return {"items": [row(s) for s in session.scalars(select(Source).order_by(Source.id)).all()]}


class SourceEdit(BaseModel):
    enabled: bool | None = None
    interval_seconds: int | None = Field(default=None, ge=60, le=86400)


@app.patch("/api/sources/{source_id}")
def edit_source(source_id: str, data: SourceEdit, user=Depends(current_user)):
    require_admin(user)
    with db_session() as session:
        source = session.get(Source, source_id)
        if not source:
            raise HTTPException(404, "来源不存在")
        for key, value in data.model_dump(exclude_none=True).items():
            setattr(source, key, value)
        return row(source)


@app.post("/api/sources/{source_id}/collect")
def collect_source(source_id: str, user=Depends(current_user)):
    require_editor(user)
    with db_session() as session:
        source = session.get(Source, source_id)
        if not source:
            raise HTTPException(404, "来源不存在")
        job = enqueue(session, "collect", {"source_id": source_id}, f"manual-collect:{source_id}:{uuid4()}")
        return {"job_id": job.id, "status": job.status}


@app.get("/api/settings")
def settings(user=Depends(current_user)):
    from backend.llm.client import _model_config, _price_known

    cfg = get_settings()
    task_models = {
        task: _model_config(task)["model"] for task in ("research", "content_plan", "scene_regeneration")
    }
    embedding_config = _model_config("embedding")
    embedding_model = embedding_config["embedding_model"] or embedding_config["model"]
    mode = getattr(cfg, "llm_mode", "metered")
    gateway_mode = mode == "gateway_plan"
    billing_ready = gateway_mode or bool(0 < cfg.llm_daily_budget_usd < float("inf") and _price_known(cfg))
    base = urlsplit(cfg.llm_base_url)
    connection_ready = bool(base.scheme in ("https", "http") and base.hostname and (
        (gateway_mode and base.hostname in ("127.0.0.1", "localhost", "::1")) or (not gateway_mode and cfg.llm_api_key)
    ))
    from backend.notifications.ntfy import _public_base
    try:
        _public_base(cfg)
        notification_links_ready = True
    except (NotConfigured, AttributeError):
        notification_links_ready = False
    path = ROOT / "config/scoring.yaml"
    scoring = yaml.safe_load(path.read_text()) if path.exists() else {}
    with db_session() as session:
        usage = session.scalar(
            select(func.sum(ModelCall.estimated_cost)).where(func.date(ModelCall.created_at) == now().date())
        )
        unknown = session.scalar(
            select(func.count())
            .select_from(ModelCall)
            .where(ModelCall.estimated_cost.is_(None), ModelCall.status != "reserved")
        )
    return {
        "role": user.role,
        "scoring": scoring.get("weights", {}),
        "scoring_config": {key: value for key, value in scoring.items() if key != "weights"},
        "budget": {
            "daily_limit_usd": cfg.llm_daily_budget_usd,
            "estimated_spend_usd": usage,
            "calls_with_unknown_cost": unknown,
        },
        "llm_mode": mode,
        "notification_channel": getattr(cfg, "notification_channel", "ntfy"),
        "daily_budget_usd": cfg.llm_daily_budget_usd,
        "estimated_spend_usd": usage,
        "calls_with_unknown_cost": unknown,
        "providers": {
            "llm": {
                "configured": bool(connection_ready and billing_ready and all(task_models.values())),
                "model": ", ".join(dict.fromkeys(model for model in task_models.values() if model)),
                "tasks": task_models,
                "message": "既有网关额度：每次调用前核实候选不含 PAYG；此处配置就绪不等于真实推理通过" if gateway_mode else "需密钥、有效价格和正数预算",
            },
            "embedding": {
                "configured": bool(not gateway_mode and connection_ready and billing_ready and embedding_model),
                "model": embedding_model if not gateway_mode else None,
                "message": "网关未提供 Embedding；当前实体候选＋跨语种复核，不冒充已向量化" if gateway_mode else "需要 Embedding 模型、密钥、有效价格和正数预算",
            },
            "search": {"configured": True, "mode": "source_first", "expanded_search": bool(getattr(cfg, "search_base_url", "")), "message": "已有正文优先；可选私有 SearXNG，不依赖 Tavily"},
            "ntfy": {"configured": bool(getattr(cfg, "ntfy_url", "") and notification_links_ready),
                     "web_url": getattr(cfg, "ntfy_public_url", ""),
                     "message": "主通知渠道；网页可读、已启用后台推送与真机送达须分别验证"},
            "feishu": {
                "configured": bool(cfg.feishu_app_id and cfg.feishu_app_secret and cfg.feishu_chat_id), "message": "可选兼容，不是制作前置条件"
            },
            "x": {"configured": False, "message": "收费 X API 未授权，保持禁用"},
            "asr": {"configured": bool(cfg.asr_base_url and cfg.asr_model and urlsplit(cfg.asr_base_url).hostname in ("127.0.0.1", "localhost", "::1")), "message": "仅允许自有本地 ASR；未配置则只提供字幕草稿"},
        },
    }


class WeightEdit(BaseModel):
    weights: dict[str, float]


@app.patch("/api/settings/scoring")
def edit_scoring(data: WeightEdit, user=Depends(current_user)):
    require_admin(user)
    expected = {
        "relevance",
        "importance",
        "momentum",
        "information_gap",
        "timeliness",
        "virality",
        "producibility",
    }
    if (
        set(data.weights) != expected
        or any(not 0 <= v <= 1 for v in data.weights.values())
        or abs(sum(data.weights.values()) - 1) > 1e-6
    ):
        raise HTTPException(422, "七项权重必须非负且总和为 1")
    path = ROOT / "config/scoring.yaml"
    cfg = yaml.safe_load(path.read_text()) if path.exists() else {}
    cfg["weights"] = data.weights
    cfg["version"] = str(uuid4())
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as f:
        yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)
        temporary = f.name
    os.replace(temporary, path)
    return cfg


class PublicationInput(BaseModel):
    event_id: str
    platform: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=500)
    external_id: str | None = Field(default=None, max_length=500)
    published_at: datetime
    duration_seconds: float = Field(gt=0, le=86400)
    production_minutes: float = Field(gt=0, le=100000)


@app.post("/api/publications")
def create_publication(data: PublicationInput, user=Depends(current_user)):
    require_editor(user)
    if data.published_at.tzinfo is None:
        raise HTTPException(422, "发布时间须包含时区")
    with db_session() as session:
        external_id = data.external_id.strip() if data.external_id else None
        if external_id:
            # 同平台外部视频 ID 的重复提交串行化，不删除已有历史记录。
            session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"publication:{data.platform}:{external_id}"})
        event = session.scalar(select(Event).where(Event.id == data.event_id).with_for_update())
        if not event:
            raise HTTPException(404, "事件不存在")
        duplicate = select(Publication).where(Publication.platform == data.platform)
        if external_id:
            duplicate = duplicate.where(Publication.external_id == external_id)
        else:
            duplicate = duplicate.where(Publication.event_id == event.id, Publication.external_id.is_(None), Publication.published_at == data.published_at, Publication.title == data.title)
        existing = session.scalar(duplicate.order_by(Publication.published_at).limit(1))
        if existing:
            if existing.event_id != event.id:
                raise HTTPException(409, "该平台视频已关联其他事件")
            return row(existing)
        project = session.scalar(select(ContentProject).where(ContentProject.event_id == event.id))
        if not project or not project.current_version:
            raise HTTPException(409, "请先完成内容计划，再记录发布")
        plan = session.scalar(
            select(ContentPlanVersion).where(
                ContentPlanVersion.project_id == project.id,
                ContentPlanVersion.version == project.current_version,
            )
        )
        report = session.get(ResearchReportRecord, plan.data["report_id"])
        # 使用选题决策时的特征，不使用发布时或后来更新的热度，避免反馈中的前视偏差。
        snap = report.selection_snapshot if report else {}
        pub = Publication(
            **{**data.model_dump(), "external_id": external_id},
            plan_version_id=plan.id,
            score_snapshot=snap
            or {
                "score": None,
                "factors": {},
                "event_type": event.event_type,
                "unknown_reason": "没有选题时快照",
            },
        )
        session.add(pub)
        event.status = "published"
        session.flush()
        return row(pub)


@app.get("/api/publications")
def publications(user=Depends(current_user)):
    with db_session() as session:
        pubs = session.scalars(select(Publication).order_by(Publication.published_at.desc())).all()
        return {
            "items": [
                dict(
                    row(p),
                    metrics=[
                        row(m)
                        for m in session.scalars(
                            select(PerformanceMetric)
                            .where(PerformanceMetric.publication_id == p.id)
                            .order_by(PerformanceMetric.recorded_at)
                        ).all()
                    ],
                )
                for p in pubs
            ]
        }


class MetricInput(BaseModel):
    recorded_at: datetime | None = None
    window: Literal["1h", "24h", "7d", "custom"] = "24h"
    views: int | None = Field(default=None, ge=0)
    completion_rate: float | None = Field(default=None, ge=0, le=1)
    likes: int | None = Field(default=None, ge=0)
    comments: int | None = Field(default=None, ge=0)
    shares: int | None = Field(default=None, ge=0)
    followers: int | None = None


@app.post("/api/publications/{publication_id}/metrics")
def add_metrics(publication_id: str, data: MetricInput, user=Depends(current_user)):
    require_editor(user)
    values = data.model_dump(exclude={"recorded_at"})
    if all(v is None for k, v in values.items() if k != "window"):
        raise HTTPException(422, "至少填写一项真实指标")
    if data.recorded_at is not None and data.recorded_at.tzinfo is None:
        raise HTTPException(422, "指标观测时间须包含时区")
    with db_session() as session:
        publication = session.scalar(select(Publication).where(Publication.id == publication_id).with_for_update())
        if not publication:
            raise HTTPException(404, "发布记录不存在")
        query = select(PerformanceMetric).where(PerformanceMetric.publication_id == publication_id, PerformanceMetric.window == data.window)
        if data.recorded_at is not None:
            query = query.where(PerformanceMetric.recorded_at == data.recorded_at)
        existing = session.scalar(query.order_by(PerformanceMetric.recorded_at.desc()).limit(1))
        if existing and all(getattr(existing, key) == value for key, value in values.items()):
            return row(existing)
        if existing and data.recorded_at is not None:
            raise HTTPException(409, "相同观测时间已有不同指标，请核对时间或数据")
        metric = PerformanceMetric(publication_id=publication_id, **values, **({"recorded_at": data.recorded_at} if data.recorded_at is not None else {}))
        session.add(metric)
        session.flush()
        return row(metric)


@app.get("/api/analytics")
def analytics(user=Depends(current_user)):
    from backend.analytics.metrics import summarize

    with db_session() as session:
        pubs = [row(p) for p in session.scalars(select(Publication)).all()]
        metrics = [row(m) for m in session.scalars(select(PerformanceMetric)).all()]
    return summarize(pubs, metrics)


@app.post("/api/events/{event_id}/media")
async def upload_media(event_id: str, file: UploadFile = File(...), user=Depends(current_user)):
    require_editor(user)
    with db_session() as session:
        get_event(session, event_id)
        project = session.scalar(select(ContentProject).where(ContentProject.event_id == event_id))
        if not project or not project.current_version:
            raise HTTPException(409, "请先完成内容计划，再上传录制")
        plan_version_id = session.scalar(
            select(ContentPlanVersion.id).where(
                ContentPlanVersion.project_id == project.id,
                ContentPlanVersion.version == project.current_version,
            )
        )
        if not plan_version_id:
            raise HTTPException(409, "内容计划版本不存在")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in {".mp4", ".mov", ".webm", ".mp3", ".wav", ".m4a", ".ogg"}:
        raise HTTPException(422, "仅接受录制视频或音频文件")
    media_id = str(uuid4())
    root = get_settings().storage_dir / "media" / media_id
    root.mkdir(parents=True, exist_ok=False)
    path = root / ("recording" + suffix)
    size = 0
    try:
        with path.open("wb") as f:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > 500 * 1024 * 1024:
                    raise HTTPException(413, "录制文件不能超过 500 MiB")
                f.write(chunk)
        if not size:
            raise HTTPException(422, "录制文件为空")
        (root / "metadata.json").write_text(
            json.dumps(
                {
                    "event_id": event_id,
                    "plan_version_id": plan_version_id,
                    "path": str(path),
                    "uploaded_by": user.id,
                }
            )
        )
    except Exception:
        path.unlink(missing_ok=True)
        root.rmdir()
        raise
    finally:
        await file.close()
    return {"id": media_id, "event_id": event_id, "size": size}


@app.post("/api/media/{media_id}/align")
def align(media_id: str, user=Depends(current_user)):
    require_editor(user)
    try:
        from uuid import UUID

        UUID(media_id)
    except ValueError:
        raise HTTPException(422, "录制 ID 无效")
    metadata = safe_storage_path(get_settings().storage_dir / "media" / media_id / "metadata.json")
    if not metadata.is_file():
        raise HTTPException(404, "录制文件不存在")
    data = json.loads(metadata.read_text())
    if not data.get("plan_version_id"):
        raise HTTPException(409, "录制未关联内容版本，请重新上传；原文件仍保留")
    with db_session() as session:
        job = enqueue(
            session,
            "align",
            {"media_id": media_id, "plan_version_id": data["plan_version_id"]},
            f"align:{media_id}",
            data["event_id"],
        )
        return {"job_id": job.id, "status": job.status}
