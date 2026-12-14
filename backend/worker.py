"""One lightweight worker; scale using existing PostgreSQL task leases without creating another queue."""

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
            raise ValueError("Event not found")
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
    """Clean up only unregistered directories written by this task; retain them for recovery when commit status is unknown."""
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
        log.warning("Cannot confirm render-directory registration; retained for task recovery job=%s attempt=%s", job_id, token)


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
            raise ObsoleteInput("The notification stage is disabled; queued notifications will not be sent")
        event, articles = event_articles(event_id)
        revision = payload["revision"]
        if event.revision != revision or event.owner_id or event.status in ("archived", "claimed", "researching", "producing", "ready", "published"):
            raise ObsoleteInput("The notification is stale or the story is claimed/finished; the old event will not be sent")
        from backend.scoring.selection import assess_selection, notification_allowed

        selection = assess_selection(event.title, event.summary)
        scored = {"score": event.score, "coverage": event.score_coverage, "factors": event.factors}
        if not notification_allowed(selection, scored, event.credibility):
            raise ObsoleteInput("Current AI-topic significance or notification evidence is insufficient; the old notification will not be sent")
        from backend.models import EventTag
        from backend.preferences.service import classify, event_summaries, load_tags, set_event_tags

        with db_session() as session:
            if session.scalar(select(EventTag.tag_id).where(EventTag.event_id == event_id).limit(1)) is None:
                set_event_tags(session, event_id, classify(event.title, event.summary, load_tags(session)))
            interest = event_summaries(session, [event_id])[event_id]
        if not interest["interest_allowed"]:
            raise ObsoleteInput("Team interests changed; the old notification will not be sent:" + interest["interest_reason"])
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
            raise NotConfigured("notification_channel supports only ntfy or explicitly selected feishu")

        def applied(session, job):
            current = session.get(Event, event_id)
            if current and current.revision == revision and not current.owner_id and current.status not in ("archived", "published"):
                current.status = "notified"

        return result, applied, None
    if kind == "research":
        if not spec.stages.research:
            raise ObsoleteInput("The research stage is disabled for this workflow")
        from backend.research.workflows import build_report

        event, articles = event_articles(event_id)
        revision = payload["event_revision"]
        if event.revision != revision:
            raise ObsoleteInput("The event has new developments; restart research for the latest version")
        report = await build_report(event_id, event.title, articles, event_type=event.event_type)
        report = ResearchReport.model_validate(report)

        def applied(session, job):
            event = session.scalar(select(Event).where(Event.id == event_id).with_for_update())
            if event.revision != revision:
                raise ObsoleteInput("The event changed during research; the latest event will not be overwritten")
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
            raise ObsoleteInput("Content planning is disabled for this workflow")
        from backend.content.planner import build_plan

        with db_session() as session:
            record = session.get(ResearchReportRecord, payload["report_id"])
            if not record:
                raise ValueError("Research report not found")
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
                raise ObsoleteInput("The report was updated; the old content plan is no longer applicable")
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
                raise ValueError("Content version not found")
            if kind == "render":
                project = session.get(ContentProject, snapshot.project_id)
                if not project or project.current_version != snapshot.version:
                    raise ObsoleteInput("The plan was updated; the old render will not run")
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
                    raise ObsoleteInput("Another member updated the content; refresh before regenerating")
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
                # Independent narration rewriting creates a new plan only, without implicitly rerunning slides or other models.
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
                    raise NotConfigured("The video plugin is uninstalled; change the workflow or reinstall it")
                if spec.stages.video and not spec.audio_media_id and not spec.stages.tts:
                    raise NotConfigured("Video requires uploaded audio or explicitly enabled TTS; a disabled narration-audio stage will not run")
                outputs = [key for key in ("ppt", "scripts", "subtitles", "preview", "bundle", "video") if getattr(spec.stages, key)]
                if spec.stages.tts:
                    outputs.append("audio")
                options = {"outputs": outputs, "plugins": spec.plugins, "instruction": spec.prompts.get("ppt", "")}
                if spec.audio_media_id:
                    media_root = root / "media" / spec.audio_media_id
                    metadata = json.loads((media_root / "metadata.json").read_text())
                    media_path = Path(metadata["path"]).resolve()
                    if metadata.get("event_id") != event_id or not media_path.is_relative_to(media_root.resolve()) or not media_path.is_file():
                        raise ValueError("Audio must come from a valid upload for the current event")
                    options["audio_path"] = str(media_path)
                files = await export_bundle(plan, report, stage, options=options)
            else:
                files = await export_bundle(plan, report, stage)
                outputs = ["ppt", "scripts", "subtitles", "preview", "bundle"]
            seen = set()
            for item in files:
                path = Path(item["path"]).resolve()
                if not path.is_relative_to(stage) or not path.is_file() or item["kind"] in seen:
                    raise ValueError("The exporter returned an invalid path, duplicate artifacts, or missing files")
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
                    raise ObsoleteInput("The plan was updated; old render results will not be registered as current artifacts")
                if final.exists():
                    raise RuntimeError("The target artifact directory already exists and will not be overwritten")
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
            # wait_for cancellation must also reclaim unpublished temporary files from this invocation.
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
            raise ValueError("The recording has no matching content version; ASR will not be called")
        with db_session() as session:
            snapshot = session.get(ContentPlanVersion, plan_version_id)
            project = session.get(ContentProject, snapshot.project_id) if snapshot else None
            if not project or project.event_id != event_id:
                raise ValueError("The linked recording content version is missing or belongs to another event")
        result = await align_recording(Path(metadata["path"]), root)

        def applied(session, job):
            snapshot = session.get(ContentPlanVersion, plan_version_id)
            if not snapshot:
                raise ValueError("The content version linked to the recording no longer exists")
            path = Path(result["path"]).resolve()
            if not path.is_relative_to(root) or not path.is_file():
                raise ValueError("Invalid subtitle path")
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
    raise ValueError("Unknown task type:" + kind)


async def run_one(task):
    stop = threading.Event()

    def renew():
        while not stop.wait(max(1, get_settings().job_lease_seconds / 3)):
            try:
                if not queue.heartbeat(task["id"], task["attempt_token"]):
                    return
            except Exception:
                log.warning("Task lease renewal failed, task %s", task["id"])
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
                    raise NotConfigured("The story is not confirmed and claimed, or is already finished; production cannot start")
            if event and task["kind"] == "research":
                event.status = "researching"
            elif event and task["kind"] in ("plan", "render", "regenerate"):
                event.status = "producing"
        result, apply, cleanup = await asyncio.wait_for(
            perform(task), timeout=get_settings().job_timeout_seconds
        )
        queue.finish(task["id"], task["attempt_token"], result, apply)
        log.info("Task completed kind=%s id=%s", task["kind"], task["id"])
    except queue.StaleAttempt:
        log.warning("Stale result rejected id=%s", task["id"])
    except Exception as exc:
        blocked = isinstance(exc, (NotConfigured, BudgetExceeded))
        # Notifications have external side effects; ambiguous send outcomes require human review, not automatic resending.
        retryable = (
            isinstance(exc, (httpx.TimeoutException, httpx.NetworkError, TimeoutError))
            or (isinstance(exc, HttpFetchError) and getattr(exc, "retryable", False))
        ) and task["kind"] not in ("notify", "ntfy")
        error = "Task execution timed out without completion" if isinstance(exc, TimeoutError) else str(exc)
        for secret in (
            get_settings().llm_api_key,
            get_settings().feishu_app_secret,
            get_settings().tavily_api_key,
        ):
            if secret:
                error = error.replace(secret, "[REDACTED]")
        with contextlib.suppress(queue.StaleAttempt):
            queue.fail(task["id"], task["attempt_token"], error, blocked=blocked, retryable=retryable)
        log.warning("Task incomplete kind=%s id=%s type=%s", task["kind"], task["id"], type(exc).__name__)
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
    parser = argparse.ArgumentParser(description="SignalDesk persistent-task worker")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    asyncio.run(run(args.once))


if __name__ == "__main__":
    main()
