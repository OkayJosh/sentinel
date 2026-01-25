from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime

import yaml

from app.config import settings
from app.domain.models import PullRequest, PullRequestReview, ReviewDecision, ReviewDecisionStatus, ReviewFinding
from app.domain.services.invariant_eval import InvariantEvaluationService
from app.domain.services.profile_validation import ProfileValidationService
from app.domain.services.review_decision import ReviewDecisionService
from app.infrastructure.artifacts import ProfileArtifactStore
from app.infrastructure.repositories.profile_repo import RepositoryProfileRepository
from app.infrastructure.repositories.review_repo import PullRequestReviewRepository


@dataclass(frozen=True)
class ReviewResponse:
    decision: ReviewDecision
    findings: list[ReviewFinding]
    blocking: bool
    reused: bool


class ReviewService:
    def __init__(
        self,
        profile_repo: RepositoryProfileRepository,
        review_repo: PullRequestReviewRepository,
        artifact_store: ProfileArtifactStore,
        profile_validation: ProfileValidationService,
        invariant_eval: InvariantEvaluationService,
        decision_service: ReviewDecisionService,
    ) -> None:
        self._profile_repo = profile_repo
        self._review_repo = review_repo
        self._artifact_store = artifact_store
        self._profile_validation = profile_validation
        self._invariant_eval = invariant_eval
        self._decision_service = decision_service

    def review(
        self,
        repo_id: str,
        pr_number: int,
        head_sha: str,
        base_sha: str,
        changed_files: list[str],
    ) -> ReviewResponse:
        existing = self._review_repo.get_by_key(repo_id, pr_number, head_sha)
        if existing is not None:
            decision = ReviewDecision(
                status=existing.decision_status,
                reason_code=existing.reason_code,
                explanation=existing.explanation,
            )
            findings = [
                ReviewFinding(
                    invariant_id=item["invariant_id"],
                    summary=item["summary"],
                    evidence=item["evidence"],
                )
                for item in json.loads(existing.findings_json)
            ]
            return ReviewResponse(
                decision=decision,
                findings=findings,
                blocking=self._is_blocking(decision),
                reused=True,
            )

        profile = self._profile_repo.get_by_base_sha(repo_id, base_sha)
        validation = self._profile_validation.validate(repo_id, base_sha, profile)
        if validation.profile_ref is None:
            decision = validation.decision
            return ReviewResponse(
                decision=decision,
                findings=[],
                blocking=self._is_blocking(decision),
                reused=False,
            )

        profile_payload = self._artifact_store.read_profile(profile.artifact_uri)
        invariants = self._load_invariants()
        findings = self._invariant_eval.evaluate(changed_files, invariants, profile_payload.get("facts", {}))
        decision = self._decision_service.decide(findings)

        review = PullRequestReview(
            pull_request=PullRequest(
                repo_id=repo_id,
                pr_number=pr_number,
                head_sha=head_sha,
                base_sha=base_sha,
            ),
            profile_ref=validation.profile_ref,
            decision=decision,
            findings=findings,
            created_at=datetime.utcnow(),
            metadata={"invariants_version": self._invariants_version(invariants)},
        )
        self._review_repo.save(review)

        return ReviewResponse(
            decision=decision,
            findings=findings,
            blocking=self._is_blocking(decision),
            reused=False,
        )

    def _load_invariants(self) -> list[dict]:
        with open(settings.invariants_path, "r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle) or {}
        return data.get("invariants", [])

    def _invariants_version(self, invariants: list[dict]) -> str:
        payload = json.dumps(invariants, sort_keys=True).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def _is_blocking(self, decision: ReviewDecision) -> bool:
        status = decision.status
        status_value = status.value if isinstance(status, ReviewDecisionStatus) else str(status)
        return status_value != ReviewDecisionStatus.APPROVE.value
