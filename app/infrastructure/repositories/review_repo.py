from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import select

from app.domain.models import PullRequestReview
from app.infrastructure.db import SessionLocal
from app.infrastructure.repositories.models import PullRequestReviewModel


class PullRequestReviewRepository:
    def get_by_key(self, repo_id: str, pr_number: int, head_sha: str) -> PullRequestReviewModel | None:
        with SessionLocal() as session:
            return (
                session.execute(
                    select(PullRequestReviewModel)
                    .where(PullRequestReviewModel.repo_id == repo_id)
                    .where(PullRequestReviewModel.pr_number == pr_number)
                    .where(PullRequestReviewModel.head_sha == head_sha)
                )
                .scalars()
                .first()
            )

    def save(self, review: PullRequestReview) -> PullRequestReviewModel:
        with SessionLocal() as session:
            status = review.decision.status
            status_value = status.value if hasattr(status, "value") else str(status)
            model = PullRequestReviewModel(
                repo_id=review.pull_request.repo_id,
                pr_number=review.pull_request.pr_number,
                head_sha=review.pull_request.head_sha,
                base_sha=review.pull_request.base_sha,
                profile_version=review.profile_ref.profile_version,
                decision_status=status_value,
                reason_code=review.decision.reason_code,
                explanation=review.decision.explanation,
                findings_json=json.dumps([
                    {
                        "invariant_id": finding.invariant_id,
                        "summary": finding.summary,
                        "evidence": list(finding.evidence),
                    }
                    for finding in review.findings
                ]),
                created_at=datetime.utcnow(),
            )
            session.add(model)
            session.commit()
            session.refresh(model)
            return model
