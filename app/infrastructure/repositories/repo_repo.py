from __future__ import annotations

from datetime import datetime

from sqlalchemy import select

from app.domain.models import RepositoryConfig
from app.infrastructure.db import SessionLocal
from app.infrastructure.repositories.models import RepositoryModel


class RepositoryConfigRepository:
    def upsert(self, repo_id: str, remote_url: str) -> RepositoryConfig:
        with SessionLocal() as session:
            existing = (
                session.execute(
                    select(RepositoryModel).where(RepositoryModel.repo_id == repo_id)
                )
                .scalars()
                .first()
            )
            if existing is None:
                model = RepositoryModel(
                    repo_id=repo_id,
                    remote_url=remote_url,
                    created_at=datetime.utcnow(),
                )
                session.add(model)
            else:
                existing.remote_url = remote_url
                model = existing
            session.commit()
            session.refresh(model)
            return RepositoryConfig(repo_id=model.repo_id, remote_url=model.remote_url)

    def get(self, repo_id: str) -> RepositoryConfig | None:
        with SessionLocal() as session:
            model = session.execute(
                select(RepositoryModel).where(RepositoryModel.repo_id == repo_id)
            ).scalars().first()
            if model is None:
                return None
            return RepositoryConfig(repo_id=model.repo_id, remote_url=model.remote_url)

    def list_all(self) -> list[RepositoryConfig]:
        with SessionLocal() as session:
            rows = session.execute(select(RepositoryModel)).scalars().all()
            return [RepositoryConfig(repo_id=row.repo_id, remote_url=row.remote_url) for row in rows]
