"""单个轻量 Worker；扩容时沿用 PostgreSQL 任务租约，不建立新队列。"""

import argparse
import asyncio
import contextlib
import json
import logging
import os
import shutil
import socket
import tempfile
import threading
from pathlib import Path
from uuid import uuid4
import httpx
from sqlalchemy import select, func
from backend.db import db_session
from backend.models import (
    Event,
    Article,
    Source,
    EventArticle,
    ResearchReportRecord,
    ContentProject,
    ContentPlanVersion,
    Artifact,
)
from backend.collectors.http import HttpFetchError
from backend.jobs import queue
from backend.contracts import ContentPlan, ResearchReport, NotConfigured, BudgetExceeded
from backend.settings import get_settings
from backend.pipeline.config import CURRENT_RUN, RunSpec, get_pipeline_config

log = logging.getLogger("signaldesk.worker")


class ObsoleteInput(RuntimeError):
    pass


def event_articles(event_id):
    with db_session() as session:
        event = session.get(Event, event_id)
        if not event:
            raise ValueError("事件不存在")
        articles = [
            {
                "id": a.id,
                "url": a.url,
                "title": a.title,
                "content": a.content,
                "source_official": s.official,
                "discovered_at": a.discovered_at.isoformat(),
            }
            for a, s in session.execute(
                select(Article, Source)
                .join(Source, Source.id == Article.source_id)
                .join(EventArticle, EventArticle.article_id == Article.id)
                .where(EventArticle.event_id == event_id)
            )
        ]
        return event, articles


def reconcile_render_attempt(final: Path, *, job_id: str, token: int, plan_id: str) -> None:
    """只清理本任务已落盘但未登记的目录；提交结果未知时宁可保留待恢复。"""
    marker = final / ".signaldesk-attempt.json"
    if not marker.is_file():
        return
    try:
        owner = json.loads(marker.read_text(encoding="utf-8"))
        if owner != {"job_id": job_id, "attempt_token": token, "plan_version_id": plan_id}:
            return
        with db_session() as session:
            registered = session.scalar(select(Artifact.id).where(Artifact.path.startswith(str(final) + os.sep)).limit(1))
        if not registered:
            shutil.rmtree(final)
    except Exception:
        log.warning("渲染目录暂不能确认登记状态，保留待本任务恢复 job=%s attempt=%s", job_id, token)


def cleanup_render_files(stage: Path, final: Path, task: dict, plan_id: str) -> None:
    if stage.exists():
        shutil.rmtree(stage)
    if final.exists():
        reconcile_render_attempt(final, job_id=task["id"], token=task["attempt_token"], plan_id=plan_id)


async def perform(task):
    kind, payload, event_id = task["kind"], task["payload"], task["event_id"]
    CURRENT_RUN.set(payload.get("run_spec"))
    spec = RunSpec.model_validate(payload.get("run_spec") or {})
    if kind == "collect":
        from backend.events.service import collect_and_ingest

        return await collect_and_ingest(payload["source_id"]), None, None
    if kind in ("notify", "ntfy"):
        if not get_pipeline_config().stages.notify:
            raise ObsoleteInput("通知阶段已停用，不发送排队通知")
        event, articles = event_articles(event_id)
        revision = payload["revision"]
        if event.revision != revision or event.owner_id or event.status in ("archived", "claimed", "researching", "producing", "ready", "published"):
            raise ObsoleteInput("通知已过期或选题已被认领/结束，不发送旧事件")
        from backend.scoring.selection import assess_selection, notification_allowed

        selection = assess_selection(event.title, event.summary)
        scored = {"score": event.score, "coverage": event.score_coverage, "factors": event.factors}
        if not notification_allowed(selection, scored, event.credibility):
            raise ObsoleteInput("当前 AI 主题/重大价值或通知证据不足，不发送旧通知")
        from backend.models import EventTag
        from backend.preferences.service import classify, event_summaries, load_tags, set_event_tags

        with db_session() as session:
            if session.scalar(select(EventTag.tag_id).where(EventTag.event_id == event_id).limit(1)) is None:
                set_event_tags(session, event_id, classify(event.title, event.summary, load_tags(session)))
            interest = event_summaries(session, [event_id])[event_id]
        if not interest["interest_allowed"]:
            raise ObsoleteInput("团队兴趣已变化，不发送旧通知：" + interest["interest_reason"])
        channel = "ntfy" if kind == "ntfy" else get_settings().notification_channel
        if channel == "feishu":
            from backend.notifications.feishu import notify

            result = await notify(event_id, revision)
        elif channel == "ntfy":
            from backend.notifications.ntfy import notify

            result = await notify(
                {key: getattr(event, key) for key in ("id", "title", "summary", "score", "score_coverage", "first_seen_at", "factors")},
                [article["url"] for article in articles],
                revision,
            )
        else:
            raise NotConfigured("notification_channel 仅支持 ntfy 或显式选择的 feishu")

        def applied(session, job):
            current = session.get(Event, event_id)
            if current and current.revision == revision and not current.owner_id and current.status not in ("archived", "published"):
                current.status = "notified"

        return result, applied, None
    if kind == "research":
        if not spec.stages.research:
            raise ObsoleteInput("此工作流未启用研究阶段")
        from backend.research.workflows import build_report

        event, articles = event_articles(event_id)
        revision = payload["event_revision"]
        if event.revision != revision:
            raise ObsoleteInput("事件已有新进展，请对最新版本重新启动研究")
        report = await build_report(event_id, event.title, articles, event_type=event.event_type)
        report = ResearchReport.model_validate(report)

        def applied(session, job):
            event = session.scalar(select(Event).where(Event.id == event_id).with_for_update())
            if event.revision != revision:
                raise ObsoleteInput("研究期间事件更新，拒绝覆盖最新事件")
            version = (
                session.scalar(
                    select(func.max(ResearchReportRecord.version)).where(
                        ResearchReportRecord.event_id == event_id
                    )
                )
                or 0
            ) + 1
            record = ResearchReportRecord(
                event_id=event_id,
                event_revision=revision,
                selection_snapshot=payload.get("selection_snapshot", {}),
                version=version,
                data=report.model_dump(mode="json"),
            )
            session.add(record)
            session.flush()
            project = session.scalar(
                select(ContentProject).where(ContentProject.event_id == event_id).with_for_update()
            )
            if not project:
                project = ContentProject(event_id=event_id)
                session.add(project)
            project.report_id = record.id
            project.run_spec = payload.get("run_spec") or {}
            event.event_type = report.event_type
            event.status = "producing"
            if spec.stages.plan:
                queue.enqueue(session, "plan", {"report_id": record.id, "run_spec": payload.get("run_spec")}, f"plan:{record.id}", event_id)

        return {"confirmed_facts": len(report.confirmed_facts), "sources": len(report.sources)}, applied, None
    if kind == "plan":
        if not spec.stages.plan:
            raise ObsoleteInput("此工作流未启用内容计划")
        from backend.content.planner import build_plan

        with db_session() as session:
            record = session.get(ResearchReportRecord, payload["report_id"])
            if not record:
                raise ValueError("研究报告不存在")
            report = ResearchReport.model_validate(record.data)
        plan = ContentPlan.model_validate(await build_plan(report, record.id))
        if spec.stages.narration:
            from backend.pipeline.narration import rewrite_narration
            if spec.plugins.get("narration", "builtin") == "builtin":
                plan = await rewrite_narration(plan, report, spec.prompts.get("narration", ""))
            else:
                from backend.plugins import rewrite_narration as plugin_narration
                plan = plugin_narration(spec.plugins["narration"], plan, report, spec.prompts.get("narration", ""))
        from backend.api.main import validate_plan

        validate_plan(plan, report)

        def applied(session, job):
            project = session.scalar(
                select(ContentProject).where(ContentProject.event_id == event_id).with_for_update()
            )
            if not project or project.report_id != record.id:
                raise ObsoleteInput("报告已更新，旧内容计划不再适用")
            version = project.current_version + 1
            snapshot = ContentPlanVersion(
                project_id=project.id, version=version, data=plan.model_dump(mode="json")
            )
            session.add(snapshot)
            session.flush()
            project.current_version = version
            if any(getattr(spec.stages, key) for key in ("ppt", "scripts", "subtitles", "bundle", "tts", "video")):
                queue.enqueue(session, "render", {"plan_version_id": snapshot.id, "run_spec": payload.get("run_spec")},
                              f"render:{snapshot.id}:config:{spec.revision}", event_id)

        return {"title": plan.title}, applied, None
    if kind in ("render", "regenerate", "narration"):
        with db_session() as session:
            snapshot = session.get(ContentPlanVersion, payload["plan_version_id"])
            if not snapshot:
                raise ValueError("内容版本不存在")
            if kind == "render":
                project = session.get(ContentProject, snapshot.project_id)
                if not project or project.current_version != snapshot.version:
                    raise ObsoleteInput("计划已更新，旧渲染不再执行")
            plan = ContentPlan.model_validate(snapshot.data)
            record = session.get(ResearchReportRecord, plan.report_id)
            report = ResearchReport.model_validate(record.data)
        if kind in ("regenerate", "narration"):
            if kind == "narration":
                from backend.pipeline.narration import rewrite_narration
                if spec.plugins.get("narration", "builtin") == "builtin":
                    regenerated = await rewrite_narration(plan, report, payload["instruction"], payload["variant"], payload["scene_id"])
                else:
                    from backend.plugins import rewrite_narration as plugin_narration
                    regenerated = plugin_narration(spec.plugins["narration"], plan, report, payload["instruction"])
            else:
                from backend.content.planner import regenerate_scene
                regenerated = await regenerate_scene(
                    plan, report, payload["variant"], payload["scene_id"], payload["instruction"]
                )
            regenerated = ContentPlan.model_validate(regenerated)
            from backend.api.main import validate_plan

            validate_plan(regenerated, report)

            def applied(session, job):
                project = session.scalar(
                    select(ContentProject).where(ContentProject.id == snapshot.project_id).with_for_update()
                )
                if project.current_version != payload["expected_version"]:
                    raise ObsoleteInput("内容已被其他成员更新，请刷新后重新生成")
                version = project.current_version + 1
                new = ContentPlanVersion(
                    project_id=project.id,
                    version=version,
                    data=regenerated.model_dump(mode="json"),
                    created_by=payload["user_id"],
                )
                session.add(new)
                session.flush()
                project.current_version = version
                project.run_spec = payload.get("run_spec") or project.run_spec
                # 独立口播重写只产生新计划，不隐式重跑 PPT 或其他模型。
                if kind == "regenerate" and any(getattr(spec.stages, key) for key in ("ppt", "scripts", "subtitles", "bundle", "tts", "video")):
                    queue.enqueue(session, "render", {"plan_version_id": new.id, "run_spec": payload.get("run_spec")},
                                  f"render:{new.id}:config:{spec.revision}", event_id)

            return {"updated_scene": payload["scene_id"]}, applied, None
        from backend.content.exporter import export_bundle

        root = get_settings().storage_dir.resolve()
        attempt_root = root / "events" / event_id / snapshot.id
        for token in range(1, task["attempt_token"]):
            prior = attempt_root / f"attempt-{token}"
            if prior.exists():
                reconcile_render_attempt(prior, job_id=task["id"], token=token, plan_id=snapshot.id)
        (root / "staging").mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix=task["id"] + "-", dir=root / "staging"))
        try:
            if payload.get("run_spec"):
                if spec.stages.video and "video-compose" not in get_pipeline_config().installed_plugins:
                    raise NotConfigured("视频插件已卸载；请修改工作流或重新安装")
                if spec.stages.video and not spec.audio_media_id and not spec.stages.tts:
                    raise NotConfigured("视频需要上传音频或显式启用 TTS；不会运行已关闭的配音阶段")
                outputs = [key for key in ("ppt", "scripts", "subtitles", "preview", "bundle", "video") if getattr(spec.stages, key)]
                if spec.stages.tts:
                    outputs.append("audio")
                options = {"outputs": outputs, "plugins": spec.plugins, "instruction": spec.prompts.get("ppt", "")}
                if spec.audio_media_id:
                    media_root = root / "media" / spec.audio_media_id
                    metadata = json.loads((media_root / "metadata.json").read_text())
                    media_path = Path(metadata["path"]).resolve()
                    if metadata.get("event_id") != event_id or not media_path.is_relative_to(media_root.resolve()) or not media_path.is_file():
                        raise ValueError("音频必须来自当前事件的合法上传")
                    options["audio_path"] = str(media_path)
                files = await export_bundle(plan, report, stage, options=options)
            else:
                files = await export_bundle(plan, report, stage)
                outputs = ["ppt", "scripts", "subtitles", "preview", "bundle"]
            seen = set()
            for item in files:
                path = Path(item["path"]).resolve()
                if not path.is_relative_to(stage) or not path.is_file() or item["kind"] in seen:
                    raise ValueError("导出器返回非法路径、重复产物或文件缺失")
                seen.add(item["kind"])
            final = attempt_root / f"attempt-{task['attempt_token']}"
            (stage / ".signaldesk-attempt.json").write_text(json.dumps({
                "job_id": task["id"], "attempt_token": task["attempt_token"], "plan_version_id": snapshot.id,
            }), encoding="utf-8")

            def applied(session, job):
                project = session.scalar(
                    select(ContentProject).where(ContentProject.id == snapshot.project_id).with_for_update()
                )
                if project.current_version != snapshot.version:
                    raise ObsoleteInput("计划已更新，旧渲染结果不登记为当前产物")
                if final.exists():
                    raise RuntimeError("目标产物目录已存在，拒绝覆盖")
                final.parent.mkdir(parents=True, exist_ok=True)
                os.replace(stage, final)
                for item in files:
                    relative = Path(item["path"]).resolve().relative_to(stage)
                    file = final / relative
                    session.add(
                        Artifact(
                            event_id=event_id,
                            plan_version_id=snapshot.id,
                            kind=item["kind"],
                            path=str(file),
                            media_type=item["media_type"],
                            size=file.stat().st_size,
                        )
                    )
                session.get(Event, event_id).status = "ready"

            return {"files": len(files), "plan_version": snapshot.version, "outputs": outputs}, applied, lambda: cleanup_render_files(stage, final, task, snapshot.id)
        except BaseException:
            # wait_for 取消也必须回收本次尚未发布的暂存文件。
            if stage.exists():
                shutil.rmtree(stage)
            raise
    if kind == "align":
        from backend.media.processing import align_recording

        root = get_settings().storage_dir.resolve() / "media" / payload["media_id"]
        metadata = json.loads((root / "metadata.json").read_text())
        plan_version_id = metadata.get("plan_version_id")
        if (
            not plan_version_id
            or plan_version_id != payload.get("plan_version_id")
            or metadata.get("event_id") != event_id
        ):
            raise ValueError("录制没有匹配的内容版本，拒绝调用 ASR")
        with db_session() as session:
            snapshot = session.get(ContentPlanVersion, plan_version_id)
            project = session.get(ContentProject, snapshot.project_id) if snapshot else None
            if not project or project.event_id != event_id:
                raise ValueError("录制关联的内容版本不存在或事件不匹配")
        result = await align_recording(Path(metadata["path"]), root)

        def applied(session, job):
            snapshot = session.get(ContentPlanVersion, plan_version_id)
            if not snapshot:
                raise ValueError("录制关联的内容版本已不存在")
            path = Path(result["path"]).resolve()
            if not path.is_relative_to(root) or not path.is_file():
                raise ValueError("字幕路径非法")
            session.add(
                Artifact(
                    event_id=event_id,
                    plan_version_id=snapshot.id,
                    kind="aligned_subtitles:" + payload["media_id"],
                    path=str(path),
                    media_type="application/x-subrip",
                    size=path.stat().st_size,
                )
            )

        return {"media_id": payload["media_id"]}, applied, None
    raise ValueError("未知任务类型：" + kind)


async def run_one(task):
    stop = threading.Event()

    def renew():
        while not stop.wait(max(1, get_settings().job_lease_seconds / 3)):
            try:
                if not queue.heartbeat(task["id"], task["attempt_token"]):
                    return
            except Exception:
                log.warning("任务租约续期失败，任务 %s", task["id"])
                return

    keeper = threading.Thread(target=renew, daemon=True)
    keeper.start()
    cleanup = None
    try:
        with db_session() as session:
            queue.lock_attempt(session, task["id"], task["attempt_token"])
            event = session.get(Event, task["event_id"]) if task["event_id"] else None
            if event and task["kind"] in ("research", "plan", "render", "regenerate"):
                if not event.owner_id or event.status in ("archived", "published"):
                    raise NotConfigured("选题尚未由成员确认认领或已经结束，不能开始制作")
            if event and task["kind"] == "research":
                event.status = "researching"
            elif event and task["kind"] in ("plan", "render", "regenerate"):
                event.status = "producing"
        result, apply, cleanup = await asyncio.wait_for(
            perform(task), timeout=get_settings().job_timeout_seconds
        )
        queue.finish(task["id"], task["attempt_token"], result, apply)
        log.info("任务完成 kind=%s id=%s", task["kind"], task["id"])
    except queue.StaleAttempt:
        log.warning("迟到结果已拒收 id=%s", task["id"])
    except Exception as exc:
        blocked = isinstance(exc, (NotConfigured, BudgetExceeded))
        # 通知具有外部副作用：发送状态歧义不自动重发，由人查看后决定。
        retryable = (
            isinstance(exc, (httpx.TimeoutException, httpx.NetworkError, TimeoutError))
            or (isinstance(exc, HttpFetchError) and getattr(exc, "retryable", False))
        ) and task["kind"] not in ("notify", "ntfy")
        error = "任务执行超时，未完成" if isinstance(exc, TimeoutError) else str(exc)
        for secret in (
            get_settings().llm_api_key,
            get_settings().feishu_app_secret,
            get_settings().tavily_api_key,
        ):
            if secret:
                error = error.replace(secret, "[REDACTED]")
        with contextlib.suppress(queue.StaleAttempt):
            queue.fail(task["id"], task["attempt_token"], error, blocked=blocked, retryable=retryable)
        log.warning("任务未完成 kind=%s id=%s type=%s", task["kind"], task["id"], type(exc).__name__)
    finally:
        stop.set()
        keeper.join(timeout=2)
        if callable(cleanup):
            cleanup()
        elif cleanup and cleanup.exists():
            shutil.rmtree(cleanup)


async def run(once=False):
    worker_id = socket.gethostname() + ":" + str(os.getpid()) + ":" + str(uuid4())[:8]
    while True:
        task = queue.claim(worker_id)
        if task:
            await run_one(task)
        elif not once:
            await asyncio.sleep(2)
        if once:
            return bool(task)


def main():
    parser = argparse.ArgumentParser(description="SignalDesk 持久任务 Worker")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    asyncio.run(run(args.once))


if __name__ == "__main__":
    main()
