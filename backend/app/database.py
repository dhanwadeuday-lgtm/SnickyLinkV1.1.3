"""Database setup — SQLAlchemy 2.x. SQLite in sandbox, PostgreSQL-ready.

Render's managed Postgres hands out a ``postgresql://`` URL, but we ship the
psycopg (v3) driver, so normalise the scheme to ``postgresql+psycopg://``.
``pool_pre_ping`` transparently recovers connections that the free-tier DB
drops while idle, so testers never hit a stale-connection error.
"""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from .config import settings

_url = settings.DATABASE_URL
if _url.startswith("postgres://"):
    _url = "postgresql+psycopg://" + _url[len("postgres://"):]
elif _url.startswith("postgresql://"):
    _url = "postgresql+psycopg://" + _url[len("postgresql://"):]

_is_sqlite = _url.startswith("sqlite")
connect_args = {"check_same_thread": False} if _is_sqlite else {}
engine = create_engine(
    _url,
    connect_args=connect_args,
    pool_pre_ping=not _is_sqlite,
    pool_recycle=280 if not _is_sqlite else -1,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
