from __future__ import annotations

import json

from sqlalchemy import select

from app.domain.models import ProfileStatus, RepositoryProfile
from app.infrastructure.db import SessionLocal
from app.infrastructure.repositories.models import RepositoryProfileModel


class RepositoryProfileRepository:
    def get_by_base_sha(self, repo_id: str, base_sha: str) -> RepositoryProfile | None:
        with SessionLocal() as session:
            stmt = (
                select(RepositoryProfileModel)
                .where(RepositoryProfileModel.repo_id == repo_id)
                .where(RepositoryProfileModel.base_sha == base_sha)
                .where(RepositoryProfileModel.status == "Published")
                .order_by(RepositoryProfileModel.generated_at.desc())
            )
            row = session.execute(stmt).scalars().first()
            return self._to_domain(row) if row is not None else None

    def get_latest(self, repo_id: str) -> RepositoryProfile | None:
        with SessionLocal() as session:
            stmt = (
                select(RepositoryProfileModel)
                .where(RepositoryProfileModel.repo_id == repo_id)
                .where(RepositoryProfileModel.status == "Published")
                .order_by(RepositoryProfileModel.generated_at.desc())
            )
            row = session.execute(stmt).scalars().first()
            return self._to_domain(row) if row is not None else None

    def list_recent(self, repo_id: str, limit: int = 10) -> list[RepositoryProfile]:
        with SessionLocal() as session:
            stmt = (
                select(RepositoryProfileModel)
                .where(RepositoryProfileModel.repo_id == repo_id)
                .where(RepositoryProfileModel.status == "Published")
                .order_by(RepositoryProfileModel.generated_at.desc())
                .limit(limit)
            )
            return [self._to_domain(row) for row in session.execute(stmt).scalars().all()]

    def save(self, profile: RepositoryProfile) -> None:
        with SessionLocal() as session:
            model = RepositoryProfileModel(
                repo_id=profile.repo_id,
                profile_version=profile.profile_version,
                base_sha=profile.base_sha,
                generated_at=profile.generated_at,
                status=profile.status.value,
                facts_json=json.dumps(profile.facts, sort_keys=True),
                facts_hash=profile.facts_hash,
            )
            session.add(model)
            session.commit()

    @staticmethod
    def _to_domain(row: RepositoryProfileModel) -> RepositoryProfile:
        return RepositoryProfile(
            repo_id=row.repo_id,
            profile_version=row.profile_version,
            base_sha=row.base_sha,
            generated_at=row.generated_at,
            status=ProfileStatus(row.status),
            facts=json.loads(row.facts_json) if row.facts_json else {},
            facts_hash=row.facts_hash,
        )
