"""
Database engine/session setup (SQLAlchemy).

Default: local SQLite file at backend/data/aqi.db so the project runs with
zero external services. Swap DATABASE_URL in .env to point at PostgreSQL /
Supabase for a real cloud deployment -- no application code changes needed,
since all access goes through the ORM models in models.py.
"""
from datetime import timezone

from sqlalchemy import DateTime, create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from sqlalchemy.types import TypeDecorator
from .config import settings

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

# A hosted database closes idle connections, so check one before using it again
engine = create_engine(settings.database_url, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()



class UTCDateTime(TypeDecorator):
    """
    Stores UTC and always reads back timezone-aware UTC.

    SQLite drops the timezone, so a plain DateTime came back naive and was
    sent as "2026-10-26T01:57:55" with no offset. Browsers read that as local
    time, which put every reading 5h30m in the past for users in India.
    """
    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is not None:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        return value

    def process_result_value(self, value, dialect):
        return value.replace(tzinfo=timezone.utc) if value is not None else None


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
