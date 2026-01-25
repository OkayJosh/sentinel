from __future__ import annotations

import hashlib

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


engine = create_engine(settings.database_url, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def init_db() -> None:
    from app.infrastructure.repositories import models  # noqa: F401
    from app.infrastructure.migrations import migrate_db

    def _advisory_lock_key(seed: str) -> int:
        digest = hashlib.sha256(seed.encode("utf-8")).digest()
        key = int.from_bytes(digest[:8], "big", signed=False)
        return key % (2**63 - 1)

    if engine.dialect.name == "postgresql":
        lock_key = _advisory_lock_key(settings.database_url)
        with engine.begin() as conn:
            conn.execute(text("SELECT pg_advisory_lock(CAST(:key AS BIGINT))"), {"key": lock_key})
            try:
                Base.metadata.create_all(bind=conn)
            finally:
                conn.execute(text("SELECT pg_advisory_unlock(CAST(:key AS BIGINT))"), {"key": lock_key})
    else:
        Base.metadata.create_all(bind=engine)

    migrate_db(engine)
