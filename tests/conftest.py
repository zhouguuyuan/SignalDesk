"""PostgreSQL 集成测试只创建并清理本次测试的独立 schema。"""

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
            pytest.skip("未配置隔离测试数据库；不自动在非本机数据库创建测试 schema")
        url = configured
    admin = create_engine(url, connect_args={"connect_timeout": 3})
    schema = "sdtest_" + uuid4().hex
    try:
        with admin.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            conn.execute(text(f"CREATE SCHEMA {schema}"))
    except Exception:
        admin.dispose()
        pytest.skip("PostgreSQL/pgvector 尚不可用：此集成测试未执行，不能算验收通过")
    test_url = make_url(url).update_query_dict({"options": f"-csearch_path={schema},public"})
    monkeypatch.setenv("SIGNALDESK_DATABASE_URL", test_url.render_as_string(hide_password=False))
    get_settings.cache_clear()
    engine.cache_clear()
    try:
        with engine().begin() as connection:
            if connection.execute(text("SELECT current_schema()")).scalar_one() != schema:
                raise RuntimeError("测试连接未进入本次专用 schema，拒绝运行")
            # public 中已有同名业务表时，默认 checkfirst 会误认其为测试表。
            # 显式创建当前新 schema 的表，再核对未限定表名实际解析的命名空间。
            Base.metadata.create_all(connection, checkfirst=False)
            resolved = connection.execute(
                text(
                    "SELECT n.nspname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.oid='jobs'::regclass"
                )
            ).scalar_one()
            if resolved != schema:
                raise RuntimeError("测试表解析到了其他 schema，拒绝运行")
        yield engine()
    finally:
        engine().dispose()
        engine.cache_clear()
        get_settings.cache_clear()
        with admin.begin() as conn:
            conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        admin.dispose()
