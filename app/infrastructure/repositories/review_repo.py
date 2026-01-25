from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import select

from app.domain.models import PullRequestReview
from app.infrastructure.db import SessionLocal
from app.infrastructure.repositories.models import PullRequestReviewModel, ReviewDecisionModel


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

    def save(
        self,
        review: PullRequestReview,
        llm_payload: dict | None = None,
        integration_payload: dict | None = None,
    ) -> PullRequestReviewModel:
        with SessionLocal() as session:
            status = review.decision.status
            status_value = status.value if hasattr(status, "value") else str(status)
            llm_payload = llm_payload or {}
            integration_payload = integration_payload or {}
            model = PullRequestReviewModel(
                repo_id=review.pull_request.repo_id,
                pr_number=review.pull_request.pr_number,
                head_sha=review.pull_request.head_sha,
                base_sha=review.pull_request.base_sha,
                profile_version=review.profile_ref.profile_version if review.profile_ref else None,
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
                policy_version=review.metadata.get("policy_version"),
                policy_source=review.metadata.get("policy_source"),
                llm_summary=llm_payload.get("summary"),
                llm_findings_json=json.dumps(llm_payload.get("findings", [])) if llm_payload else None,
                integration_status=integration_payload.get("status"),
                integration_error=integration_payload.get("error"),
                integration_external_id=integration_payload.get("external_id"),
                created_at=datetime.utcnow(),
            )
            session.add(model)
            session.commit()
            session.refresh(model)
            decision_model = ReviewDecisionModel(
                review_id=model.id,
                status=status_value,
                reason_code=review.decision.reason_code,
                explanation=review.decision.explanation,
                created_at=datetime.utcnow(),
            )
            session.add(decision_model)
            session.commit()
            return model
