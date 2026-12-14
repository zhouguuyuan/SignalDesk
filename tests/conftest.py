"""PostgreSQL integration tests create and clean up only their own isolated schema."""

import os
from uuid import uuid4
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from backend.settings import get_settings
from backend.db import engine
from backend.models import Base


@pytest.fixture
def postgres(monkeypatch):
    url = os.getenv("SIGNALDESK_TEST_DATABASE_URL")
    if not url:
        configured = get_settings().database_url
        parsed = make_url(configured)
        if parsed.host not in ("localhost", "127.0.0.1") or parsed.port != 55432:
            pytest.skip("No isolated test database configured; test schemas are never created automatically on non-local databases")
        url = configured
    admin = create_engine(url, connect_args={"connect_timeout": 3})
    schema = "sdtest_" + uuid4().hex
    try:
        with admin.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            conn.execute(text(f"CREATE SCHEMA {schema}"))
    except Exception:
        admin.dispose()
        pytest.skip("PostgreSQL/pgvector is unavailable: this integration test did not run and does not count as acceptance")
    test_url = make_url(url).update_query_dict({"options": f"-csearch_path={schema},public"})
    monkeypatch.setenv("SIGNALDESK_DATABASE_URL", test_url.render_as_string(hide_password=False))
    get_settings.cache_clear()
    engine.cache_clear()
    try:
        with engine().begin() as connection:
            if connection.execute(text("SELECT current_schema()")).scalar_one() != schema:
                raise RuntimeError("The test connection is outside its dedicated schema; refusing to run")
            # With business tables of the same name in public, default checkfirst would mistake them for test tables.
            # Create tables explicitly in the new schema, then verify the namespace used to resolve unqualified names.
            Base.metadata.create_all(connection, checkfirst=False)
            resolved = connection.execute(
                text(
                    "SELECT n.nspname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.oid='jobs'::regclass"
                )
            ).scalar_one()
            if resolved != schema:
                raise RuntimeError("Test tables resolve to another schema; refusing to run")
        yield engine()
    finally:
        engine().dispose()
        engine.cache_clear()
        get_settings.cache_clear()
        with admin.begin() as conn:
            conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        admin.dispose()
