from functools import lru_cache
from contextlib import contextmanager
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from backend.settings import get_settings


@lru_cache
def engine():
    return create_engine(get_settings().database_url, pool_pre_ping=True, pool_size=5, max_overflow=3)


def session_factory():
    return sessionmaker(engine(), expire_on_commit=False)


@contextmanager
def db_session():
    with session_factory()() as session:
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
