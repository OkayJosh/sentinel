from __future__ import annotations

from datetime import datetime

from sqlalchemy import select

from app.domain.models import ReviewOverride
from app.infrastructure.db import SessionLocal
from app.infrastructure.repositories.models import ReviewOverrideModel


class ReviewOverrideRepository:
    def create(
        self,
        *,
        repo_id: str,
        pr_number: int,
        head_sha: str,
        rule_id: str,
        approver: str,
        reason: str,
        expires_at: datetime,
    ) -> ReviewOverride:
        with SessionLocal() as session:
            model = ReviewOverrideModel(
                repo_id=repo_id,
                pr_number=pr_number,
                head_sha=head_sha,
                rule_id=rule_id,
                approver=approver,
                reason=reason,
                expires_at=expires_at,
                created_at=datetime.utcnow(),
            )
            session.add(model)
            session.commit()
            session.refresh(model)
            return self._to_domain(model)

    def list_active_for_pr(self, repo_id: str, pr_number: int, head_sha: str) -> list[ReviewOverride]:
        now = datetime.utcnow()
        with SessionLocal() as session:
            rows = (
                session.execute(
                    select(ReviewOverrideModel)
                    .where(ReviewOverrideModel.repo_id == repo_id)
                    .where(ReviewOverrideModel.pr_number == pr_number)
                    .where(ReviewOverrideModel.head_sha == head_sha)
                    .where(ReviewOverrideModel.expires_at > now)
                )
                .scalars()
                .all()
            )
            return [self._to_domain(row) for row in rows]

    def list_for_repo(self, repo_id: str, limit: int = 50) -> list[ReviewOverride]:
        with SessionLocal() as session:
            rows = (
                session.execute(
                    select(ReviewOverrideModel)
                    .where(ReviewOverrideModel.repo_id == repo_id)
                    .order_by(ReviewOverrideModel.created_at.desc())
                    .limit(limit)
                )
                .scalars()
                .all()
            )
            return [self._to_domain(row) for row in rows]

    @staticmethod
    def _to_domain(row: ReviewOverrideModel) -> ReviewOverride:
        return ReviewOverride(
            override_id=str(row.id),
            repo_id=row.repo_id,
            pr_number=row.pr_number,
            head_sha=row.head_sha,
            rule_id=row.rule_id,
            approver=row.approver,
            reason=row.reason,
            expires_at=row.expires_at,
            created_at=row.created_at,
        )
