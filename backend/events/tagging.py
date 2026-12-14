"""Backfill tags only from existing titles and summaries, without networking, lifecycle changes, or new notifications."""
from sqlalchemy import select

from backend.db import db_session
from backend.models import Event, EventTag
from backend.preferences.service import classify, load_tags, set_event_tags


def backfill_tags(*, dry_run=False, batch_size=100, limit=None, after="", reclassify=False):
    if not 1 <= batch_size <= 1000 or (limit is not None and limit < 1):
        raise ValueError("batch-size must be 1–1000 and limit must be a positive integer")
    scanned = changed = 0
    cursor = after
    while limit is None or scanned < limit:
        size = batch_size if limit is None else min(batch_size, limit - scanned)
        with db_session() as session:
            tags = load_tags(session)
            statement = select(Event).where(Event.id > cursor)
            if not reclassify:
                statement = statement.where(~select(EventTag.event_id).where(EventTag.event_id == Event.id).exists())
            events = session.scalars(statement.order_by(Event.id).limit(size)).all()
            if not events:
                if dry_run:
                    session.rollback()
                break
            for event in events:
                tag_ids = classify(event.title, event.summary, tags)
                old = set(session.scalars(select(EventTag.tag_id).where(EventTag.event_id == event.id)))
                if old != set(tag_ids):
                    changed += 1
                    if not dry_run:
                        set_event_tags(session, event.id, tag_ids)
                cursor = event.id
                scanned += 1
            if dry_run:
                session.rollback()
    return {"dry_run": dry_run, "scanned": scanned, "changed": changed, "after": cursor,
            "reclassify": reclassify, "notifications": 0}
