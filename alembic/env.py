from alembic import context
from sqlalchemy import create_engine
from backend.models import Base
from backend.settings import get_settings

config = context.config
target_metadata = Base.metadata


def offline():
    context.configure(url=get_settings().database_url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def online():
    engine = create_engine(get_settings().database_url)
    with engine.connect() as connection:
        # 固定版本表到当前 schema，避免隔离迁移借用 search_path 后面的 public 版本表。
        context.configure(connection=connection, target_metadata=target_metadata,
                          version_table_schema=connection.dialect.default_schema_name)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    offline()
else:
    online()
