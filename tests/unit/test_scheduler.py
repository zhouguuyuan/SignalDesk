from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from backend.models import DEFAULT_SOURCE_INTERVAL_SECONDS, Source
from backend.scheduler import _source_should_enqueue


BASE_TIME = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _source(interval_seconds=DEFAULT_SOURCE_INTERVAL_SECONDS):
    return SimpleNamespace(interval_seconds=interval_seconds)


def _job(status, created_seconds):
    return SimpleNamespace(
        status=status,
        created_at=BASE_TIME + timedelta(seconds=created_seconds),
    )


def test_default_interval_and_epoch_boundary_use_actual_created_at():
    source = _source()
    job = _job("succeeded", 8999)

    assert Source.__table__.c.interval_seconds.default.arg == 9000
    assert not _source_should_enqueue(source, [job], 9000)
    assert _source_should_enqueue(source, [job], 17999)


@pytest.mark.parametrize("status", ["queued", "running", "retry_wait"])
def test_unfinished_collect_blocks_even_after_interval(status):
    source = _source()

    assert not _source_should_enqueue(source, [_job(status, 0)], 20000)


def test_failed_job_is_not_reset_and_can_start_a_new_current_round():
    source = _source()
    failed = _job("failed", 0)

    assert _source_should_enqueue(source, [failed], 9000)
    assert failed.status == "failed"
