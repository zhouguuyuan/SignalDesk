"""仅更新既有事件的选题元数据，不采集、不推理、不创建任务。"""
from sqlalchemy import select, update

from backend.db import db_session
from backend.models import Event
from backend.scoring.ranker import load_scoring_config
from backend.scoring.selection import assess_selection


def reassess_selection(*, dry_run=False, batch_size=100, limit=None, after=""):
    if not 1 <= batch_size <= 500 or (limit is not None and limit < 1):
        raise ValueError("batch_size 必须为 1—500，limit 必须为正数")
    config = load_scoring_config()
    version = config["selection"]["version"]
    scanned = changed = eligible = 0
    samples = []
    cursor = after
    while limit is None or scanned < limit:
        size = min(batch_size, limit - scanned) if limit is not None else batch_size
        with db_session() as session:
            events = session.execute(
                select(Event.id, Event.title, Event.summary, Event.revision)
                .where(Event.id > cursor, Event.selection["version"].as_string().is_distinct_from(version))
                .order_by(Event.id).limit(size)
            ).all()
            if not events:
                break
            for event in events:
                selection = assess_selection(event.title, event.summary, config=config)
                scanned += 1
                eligible += int(selection["eligible"])
                if len(samples) < 10:
                    samples.append({"id": event.id, "title": event.title, "selection": selection})
                if not dry_run:
                    # 避免覆盖并发采集修订；显式保持业务 updated_at，不制造“最新新闻”。
                    applied = session.execute(
                        update(Event).where(
                            Event.id == event.id, Event.revision == event.revision,
                            Event.title == event.title, Event.summary == event.summary,
                        ).values(selection=selection, updated_at=Event.updated_at)
                    )
                    changed += applied.rowcount
                cursor = event.id
    return {"version": version, "dry_run": dry_run, "scanned": scanned, "changed": changed,
            "eligible": eligible, "after": cursor, "samples": samples}
