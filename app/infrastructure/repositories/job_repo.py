from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select

from app.config import settings
from app.infrastructure.db import SessionLocal
from app.infrastructure.repositories.models import ProfileJobModel


class ProfileJobRepository:
    def enqueue(self, repo_id: str, base_sha: str, *, max_attempts: int | None = None) -> ProfileJobModel:
        with SessionLocal() as session:
            existing = (
                session.execute(
                    select(ProfileJobModel)
                    .where(ProfileJobModel.repo_id == repo_id)
                    .where(ProfileJobModel.base_sha == base_sha)
                    .where(ProfileJobModel.status.in_(["queued", "running"]))
                )
                .scalars()
                .first()
            )
            if existing is not None:
                return existing

            job = ProfileJobModel(
                repo_id=repo_id,
                base_sha=base_sha,
                status="queued",
                attempts=0,
                max_attempts=max_attempts or settings.worker_max_attempts,
                requested_at=datetime.utcnow(),
                next_run_at=datetime.utcnow(),
            )
            session.add(job)
            session.commit()
            session.refresh(job)
            return job

    def recover_expired_leases(self) -> int:
        now = datetime.utcnow()
        with SessionLocal() as session:
            expired = (
                session.execute(
                    select(ProfileJobModel)
                    .where(ProfileJobModel.status == "running")
                    .where(ProfileJobModel.lease_expires_at.is_not(None))
                    .where(ProfileJobModel.lease_expires_at < now)
                )
                .scalars()
                .all()
            )
            count = 0
            for job in expired:
                if (job.attempts or 0) >= (job.max_attempts or settings.worker_max_attempts):
                    job.status = "dead_letter"
                    job.finished_at = now
                    job.error = job.error or "Lease expired after max attempts"
                else:
                    job.status = "queued"
                    job.worker_id = None
                    job.lease_expires_at = None
                    job.next_run_at = now
                count += 1
            if count:
                session.commit()
            return count

    def fetch_next(self, *, worker_id: str = "worker-1", lease_seconds: int | None = None) -> ProfileJobModel | None:
        now = datetime.utcnow()
        lease_ttl = lease_seconds if lease_seconds is not None else settings.worker_lease_seconds
        with SessionLocal() as session:
            dialect = session.bind.dialect.name if session.bind is not None else ""
            stmt = (
                select(ProfileJobModel)
                .where(ProfileJobModel.status == "queued")
                .where(or_(ProfileJobModel.next_run_at.is_(None), ProfileJobModel.next_run_at <= now))
                .order_by(ProfileJobModel.requested_at.asc())
                .limit(1)
            )
            if dialect == "postgresql":
                stmt = stmt.with_for_update(skip_locked=True)

            job = session.execute(stmt).scalars().first()
            if job is None:
                return None
            job.status = "running"
            job.worker_id = worker_id
            job.attempts = (job.attempts or 0) + 1
            job.started_at = now
            job.lease_expires_at = now + timedelta(seconds=lease_ttl)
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
            job.lease_expires_at = None
            session.commit()

    def mark_failed(self, job_id: int, error: str, *, backoff_seconds: int | None = None) -> str:
        now = datetime.utcnow()
        base_backoff = backoff_seconds if backoff_seconds is not None else settings.worker_retry_backoff_seconds
        with SessionLocal() as session:
            job = session.get(ProfileJobModel, job_id)
            if job is None:
                return "missing"
            job.error = error
            job.lease_expires_at = None
            job.worker_id = None
            if (job.attempts or 0) < (job.max_attempts or settings.worker_max_attempts):
                delay = base_backoff * (2 ** max(0, (job.attempts or 1) - 1))
                job.status = "queued"
                job.next_run_at = now + timedelta(seconds=delay)
            else:
                job.status = "dead_letter"
                job.finished_at = now
            session.commit()
            return job.status

    def queue_stats(self) -> dict[str, Any]:
        with SessionLocal() as session:
            rows = session.execute(
                select(ProfileJobModel.status, func.count(ProfileJobModel.id)).group_by(ProfileJobModel.status)
            ).all()
            return {status: int(count) for status, count in rows}
