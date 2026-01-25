from __future__ import annotations

from datetime import datetime

from sqlalchemy import select

from app.infrastructure.db import SessionLocal
from app.infrastructure.repositories.models import ProfileJobModel


class ProfileJobRepository:
    def enqueue(self, repo_id: str, base_sha: str) -> ProfileJobModel:
        with SessionLocal() as session:
            existing = session.execute(
                select(ProfileJobModel)
                .where(ProfileJobModel.repo_id == repo_id)
                .where(ProfileJobModel.base_sha == base_sha)
                .where(ProfileJobModel.status.in_(["queued", "running"]))
            ).scalars().first()
            if existing is not None:
                return existing

            job = ProfileJobModel(
                repo_id=repo_id,
                base_sha=base_sha,
                status="queued",
                requested_at=datetime.utcnow(),
            )
            session.add(job)
            session.commit()
            session.refresh(job)
            return job

    def fetch_next(self) -> ProfileJobModel | None:
        with SessionLocal() as session:
            job = (
                session.execute(
                    select(ProfileJobModel)
                    .where(ProfileJobModel.status == "queued")
                    .order_by(ProfileJobModel.requested_at.asc())
                )
                .scalars()
                .first()
            )
            if job is None:
                return None
            job.status = "running"
            job.started_at = datetime.utcnow()
            session.commit()
            session.refresh(job)
            return job

    def mark_succeeded(self, job_id: int) -> None:
        with SessionLocal() as session:
            job = session.get(ProfileJobModel, job_id)
            if job is None:
                return
            job.status = "succeeded"
            job.finished_at = datetime.utcnow()
            session.commit()

    def mark_failed(self, job_id: int, error: str) -> None:
        with SessionLocal() as session:
            job = session.get(ProfileJobModel, job_id)
            if job is None:
                return
            job.status = "failed"
            job.error = error
            job.finished_at = datetime.utcnow()
            session.commit()
