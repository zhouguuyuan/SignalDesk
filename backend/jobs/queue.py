"""Persistent PostgreSQL queue with transactional enqueueing, leases, and stale-result isolation."""

from datetime import timedelta
from sqlalchemy import select, update, or_, and_
from sqlalchemy.dialects.postgresql import insert
from backend.models import Job, now, uid
from backend.db import db_session
from backend.settings import get_settings


class StaleAttempt(RuntimeError):
    pass


def enqueue(session, kind: str, payload: dict, idempotency_key: str, event_id: str | None = None):
    existing = session.scalar(select(Job).where(Job.idempotency_key == idempotency_key))
    if existing:
        return existing
    session.execute(
        insert(Job)
        .values(
            id=uid(),
            kind=kind,
            payload=payload,
            event_id=event_id,
            idempotency_key=idempotency_key,
            status="queued",
            attempts=0,
            attempt_token=0,
            run_after=now(),
            created_at=now(),
            updated_at=now(),
            result={},
        )
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
    )
    return session.scalar(select(Job).where(Job.idempotency_key == idempotency_key))


def claim(worker_id: str):
    settings = get_settings()
    at = now()
    with db_session() as session:
        session.execute(
            update(Job)
            .where(Job.status == "running", Job.lease_until < at, Job.attempts >= settings.max_job_attempts)
            .values(status="failed", error="Lease expired and retries exhausted")
        )
        eligible = or_(
            and_(Job.status.in_(["queued", "retry_wait"]), Job.run_after <= at),
            and_(Job.status == "running", Job.lease_until < at),
        )
        job = session.scalar(
            select(Job)
            .where(eligible, Job.attempts < settings.max_job_attempts)
            .order_by(Job.run_after, Job.created_at)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if not job:
            return None
        job.status = "running"
        job.attempts += 1
        job.attempt_token += 1
        job.worker_id = worker_id
        job.lease_until = at + timedelta(seconds=settings.job_lease_seconds)
        job.updated_at = at
        job.error = None
        session.flush()
        return {
            key: getattr(job, key)
            for key in ["id", "kind", "payload", "event_id", "attempts", "attempt_token"]
        }


def heartbeat(job_id: str, token: int):
    with db_session() as session:
        result = session.execute(
            update(Job)
            .where(
                Job.id == job_id, Job.attempt_token == token, Job.status == "running", Job.lease_until > now()
            )
            .values(lease_until=now() + timedelta(seconds=get_settings().job_lease_seconds), updated_at=now())
        )
        return result.rowcount == 1


def lock_attempt(session, job_id: str, token: int):
    job = session.scalar(select(Job).where(Job.id == job_id).with_for_update())
    if not job or job.status != "running" or job.attempt_token != token or job.lease_until <= now():
        raise StaleAttempt("The current task lease is no longer valid; stale results will not be written")
    return job


def finish(job_id: str, token: int, result: dict, apply=None):
    with db_session() as session:
        job = lock_attempt(session, job_id, token)
        if apply:
            apply(session, job)
        job.status = "succeeded"
        job.result = result
        job.lease_until = None
        job.updated_at = now()


def fail(job_id: str, token: int, error: str, *, blocked=False, retryable=False):
    with db_session() as session:
        job = lock_attempt(session, job_id, token)
        retry = retryable and job.attempts < get_settings().max_job_attempts
        job.status = "blocked" if blocked else ("retry_wait" if retry else "failed")
        job.error = error[:1000]
        job.lease_until = None
        job.run_after = now() + timedelta(seconds=min(300, 5 * 2**job.attempts))
        job.updated_at = now()
