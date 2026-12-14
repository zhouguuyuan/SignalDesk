from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import select

from backend import scheduler
from backend.db import db_session
from backend.jobs import queue as jobs_queue
from backend.models import Job, Source


def _at(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc)


def _source_jobs(source_id):
    with db_session() as session:
        return sorted(
            [
                job
                for job in session.scalars(select(Job).where(Job.kind == "collect")).all()
                if (job.payload or {}).get("source_id") == source_id
            ],
            key=lambda job: job.created_at,
        )


def test_scheduler_uses_current_due_round_without_backfill(postgres, monkeypatch):
    source_id = "scheduler-" + uuid4().hex
    disabled_id = "scheduler-disabled-" + uuid4().hex
    clock = {"seconds": 8999}
    monkeypatch.setattr(jobs_queue, "now", lambda: _at(clock["seconds"]))

    with db_session() as session:
        session.add(
            Source(
                id=source_id,
                name="Scheduler test source",
                kind="rss",
                url="https://example.org/scheduler",
                interval_seconds=9000,
            )
        )
        session.add(
            Source(
                id=disabled_id,
                name="Disabled scheduler test source",
                kind="rss",
                url="https://example.org/disabled",
                enabled=False,
                interval_seconds=9000,
            )
        )

    scheduler._enqueue_due_sources(now_seconds=clock["seconds"])
    assert [job.idempotency_key for job in _source_jobs(source_id)] == [f"collect:{source_id}:0"]

    clock["seconds"] = 9000
    scheduler._enqueue_due_sources(now_seconds=clock["seconds"])
    assert len(_source_jobs(source_id)) == 1

    with db_session() as session:
        session.scalar(select(Job).where(Job.idempotency_key == f"collect:{source_id}:0")).status = "running"
    clock["seconds"] = 20000
    scheduler._enqueue_due_sources(now_seconds=clock["seconds"])
    assert len(_source_jobs(source_id)) == 1

    with db_session() as session:
        failed = session.scalar(select(Job).where(Job.idempotency_key == f"collect:{source_id}:0"))
        failed.status = "failed"
    scheduler._enqueue_due_sources(now_seconds=clock["seconds"])
    assert [job.idempotency_key for job in _source_jobs(source_id)] == [
        f"collect:{source_id}:0",
        f"collect:{source_id}:2",
    ]
    assert _source_jobs(source_id)[0].status == "failed"

    clock["seconds"] = 45000
    scheduler._enqueue_due_sources(now_seconds=clock["seconds"])
    assert len(_source_jobs(source_id)) == 2  # The previous job is still queued, so do not enqueue it again across windows.
    with db_session() as session:
        session.scalar(select(Job).where(Job.idempotency_key == f"collect:{source_id}:2")).status = "succeeded"
    scheduler._enqueue_due_sources(now_seconds=clock["seconds"])
    scheduler._enqueue_due_sources(now_seconds=clock["seconds"])
    keys = [job.idempotency_key for job in _source_jobs(source_id)]
    assert keys == [f"collect:{source_id}:0", f"collect:{source_id}:2", f"collect:{source_id}:5"]
    assert {key.rsplit(":", 1)[1] for key in keys} == {"0", "2", "5"}
    assert _source_jobs(disabled_id) == []
