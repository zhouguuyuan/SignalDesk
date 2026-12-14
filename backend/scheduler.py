"""Independent scheduler process; enqueue collection jobs without network requests in the scheduling thread."""
from __future__ import annotations

import time
from contextlib import contextmanager
from datetime import timezone
from pathlib import Path

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select

from backend.db import db_session
from backend.models import DEFAULT_SOURCE_INTERVAL_SECONDS, Job, Source
from backend.settings import get_settings


PENDING_COLLECT_STATUSES = frozenset({"queued", "running", "retry_wait"})


@contextmanager
def single_instance_lock():
    """Allow one scheduler process per storage directory; the database still enforces unique job keys."""
    import fcntl

    path = Path(get_settings().storage_dir) / "scheduler.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("A SignalDesk scheduler instance is already running") from exc
        yield
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _source_interval(source: Source) -> int:
    return max(30, int(source.interval_seconds or DEFAULT_SOURCE_INTERVAL_SECONDS))


def _source_should_enqueue(source: Source, jobs: list[Job], now_seconds: int) -> bool:
    """Start a new source cycle only when no unfinished task exists and the configured interval since the last enqueue has elapsed."""
    if any(job.status in PENDING_COLLECT_STATUSES for job in jobs):
        return False

    latest = max(jobs, key=lambda job: job.created_at) if jobs else None
    if latest is None or latest.created_at is None:
        return True

    created_at = latest.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return now_seconds - created_at.timestamp() >= _source_interval(source)


def _enqueue_due_sources(*, now_seconds: int | None = None) -> None:
    """Schedule from actual per-source enqueue times; workers handle network collection."""
    try:
        from backend.jobs.queue import enqueue
    except (ImportError, ModuleNotFoundError):
        return
    now_seconds = int(time.time()) if now_seconds is None else int(now_seconds)
    with db_session() as session:
        sources = session.scalars(select(Source).where(Source.enabled.is_(True))).all()
        for source in sources:
            same_source = (Job.kind == "collect", Job.payload["source_id"].as_string() == source.id)
            pending = session.scalar(
                select(Job.id).where(*same_source, Job.status.in_(PENDING_COLLECT_STATUSES)).limit(1)
            )
            if pending:
                continue
            latest = session.scalar(
                select(Job).where(*same_source).order_by(Job.created_at.desc()).limit(1)
            )
            if not _source_should_enqueue(source, [latest] if latest else [], now_seconds):
                continue

            interval = _source_interval(source)
            window = now_seconds // interval
            key = f"collect:{source.id}:{window}"
            enqueue(session, "collect", {"source_id": source.id}, key)


def create_scheduler() -> BlockingScheduler:
    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(
        _enqueue_due_sources,
        IntervalTrigger(seconds=30),
        id="source-dispatch",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=30,
    )
    return scheduler


def run_scheduler() -> None:
    """Entry point: `python -m backend.scheduler`; deploy only one instance."""
    with single_instance_lock():
        scheduler = create_scheduler()
        scheduler.start()


if __name__ == "__main__":
    run_scheduler()
