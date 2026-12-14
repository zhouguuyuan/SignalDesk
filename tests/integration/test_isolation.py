"""Even with business tables in public, test writes must stay in this run's isolated schema."""

from uuid import uuid4

from sqlalchemy import text

from backend.db import db_session
from backend.models import Source


def test_fixture_writes_do_not_reach_public(postgres):
    source_id = "isolated-" + uuid4().hex
    with db_session() as session:
        session.add(Source(id=source_id, name="Isolated test fixture", kind="rss", url="https://example.org/fixture"))
        session.flush()
        parameters = {"id": source_id}
        assert (
            session.execute(text("SELECT count(*) FROM sources WHERE id=:id"), parameters).scalar_one() == 1
        )
        assert (
            session.execute(text("SELECT count(*) FROM public.sources WHERE id=:id"), parameters).scalar_one()
            == 0
        )
