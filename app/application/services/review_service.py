from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.exc import IntegrityError

from app.application.services.llm_review_service import LLMReviewResult, LLMReviewService
from app.domain.models import (
    PullRequest,
    PullRequestReview,
    ReviewComment,
    ReviewCommentStatus,
    ReviewDecision,
    ReviewDecisionStatus,
    ReviewFinding,
)
from app.domain.services.invariant_eval import InvariantEvaluationService
from app.domain.services.profile_validation import ProfileValidationService
from app.domain.services.review_decision import ReviewDecisionService
from app.application.services.integration_service import IntegrationResult, IntegrationService
from app.infrastructure.policy_store import PolicyStore
from app.infrastructure.repositories.profile_repo import RepositoryProfileRepository
from app.infrastructure.repositories.comment_repo import ReviewCommentRepository
from app.infrastructure.repositories.review_repo import PullRequestReviewRepository


@dataclass(frozen=True)
class ReviewResponse:
    decision: ReviewDecision
    findings: list[ReviewFinding]
    blocking: bool
    reused: bool
    llm_result: LLMReviewResult | None
    integration_result: IntegrationResult | None


class ReviewService:
    def __init__(
        self,
        profile_repo: RepositoryProfileRepository,
        review_repo: PullRequestReviewRepository,
        profile_validation: ProfileValidationService,
        invariant_eval: InvariantEvaluationService,
        decision_service: ReviewDecisionService,
        policy_store: PolicyStore,
        llm_review_service: LLMReviewService,
        integration_service: IntegrationService,
        comment_repo: ReviewCommentRepository,
    ) -> None:
        self._profile_repo = profile_repo
        self._review_repo = review_repo
        self._profile_validation = profile_validation
        self._invariant_eval = invariant_eval
        self._decision_service = decision_service
        self._policy_store = policy_store
        self._llm_review_service = llm_review_service
        self._integration_service = integration_service
        self._comment_repo = comment_repo

    def review(
        self,
        repo_id: str,
        pr_number: int,
        head_sha: str,
        base_sha: str,
        changed_files: list[str],
        event_type: str,
        diff_text: str | None = None,
        github_check: dict | None = None,
    ) -> ReviewResponse:
        if event_type != "pull_request":
            decision = ReviewDecision(
                status=ReviewDecisionStatus.FAIL_UNSUPPORTED_EVENT,
                reason_code="UNSUPPORTED_EVENT",
                explanation=f"Unsupported event type: {event_type}. Only pull_request is allowed.",
            )
            return ReviewResponse(
                decision=decision,
                findings=[],
                blocking=True,
                reused=False,
                llm_result=None,
                integration_result=None,
            )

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
                llm_result=None,
                integration_result=None,
            )

        profile = self._profile_repo.get_by_base_sha(repo_id, base_sha)
        validation = self._profile_validation.validate(repo_id, base_sha, profile)
        if validation.profile_ref is None:
            decision = validation.decision
            self._record_failure(
                repo_id=repo_id,
                pr_number=pr_number,
                head_sha=head_sha,
                base_sha=base_sha,
                decision=decision,
                github_check=github_check,
            )
            return ReviewResponse(
                decision=decision,
                findings=[],
                blocking=self._is_blocking(decision),
                reused=False,
                llm_result=None,
                integration_result=None,
            )

        profile_payload = profile.facts
        try:
            policy = self._policy_store.load(repo_id)
        except FileNotFoundError as exc:
            decision = ReviewDecision(
                status=ReviewDecisionStatus.FAIL_POLICY_MISSING,
                reason_code="POLICY_NOT_FOUND",
                explanation=str(exc),
            )
            self._record_failure(
                repo_id=repo_id,
                pr_number=pr_number,
                head_sha=head_sha,
                base_sha=base_sha,
                decision=decision,
                github_check=github_check,
            )
            return ReviewResponse(
                decision=decision,
                findings=[],
                blocking=True,
                reused=False,
                llm_result=None,
                integration_result=None,
            )
        invariant_set = policy.invariant_set
        findings = self._invariant_eval.evaluate(
            changed_files,
            invariant_set.invariants,
            profile_payload,
        )
        decision = self._decision_service.decide(findings)
        llm_result = self._llm_review_service.review(
            context={
                "repo_id": repo_id,
                "pr_number": pr_number,
                "head_sha": head_sha,
                "base_sha": base_sha,
                "changed_files": changed_files,
                "diff_text": diff_text,
                "profile_facts": profile_payload,
                "invariants": [
                    {
                        "id": inv.invariant_id,
                        "type": inv.invariant_type,
                        "summary": inv.summary,
                        "paths": list(inv.paths),
                    }
                    for inv in invariant_set.invariants
                ],
            },
            config=policy.llm_review,
        )

        integration_result = None
        if github_check:
            integration_result = self._integration_service.publish_check_run(
                repo_full_name=github_check["repo_full_name"],
                head_sha=github_check["head_sha"],
                check_name=github_check.get("check_name", "sentinel/pr-review"),
                decision=decision,
                details_url=github_check.get("details_url"),
            )
            if integration_result.status == "failed":
                decision = ReviewDecision(
                    status=ReviewDecisionStatus.FAIL_INTEGRATION,
                    reason_code="CHECK_RUN_FAILED",
                    explanation=f"GitHub Check Run publish failed: {integration_result.error}",
                )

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
            metadata={
                "invariants_version": self._invariants_version(invariant_set),
                "policy_source": policy.source_path or "db",
                "policy_version": policy.version,
            },
        )

        llm_payload = {
            "summary": llm_result.summary,
            "findings": [
                {
                    "summary": finding.summary,
                    "evidence": list(finding.evidence),
                    "severity": finding.severity,
                }
                for finding in llm_result.findings
            ],
        } if llm_result else None

        integration_payload = {
            "status": integration_result.status,
            "error": integration_result.error,
            "external_id": integration_result.external_id,
        } if integration_result else None

        try:
            review_model = self._review_repo.save(
                review,
                llm_payload=llm_payload,
                integration_payload=integration_payload,
            )
        except IntegrityError:
            existing = self._review_repo.get_by_key(repo_id, pr_number, head_sha)
            if existing is None:
                raise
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
                llm_result=None,
                integration_result=None,
            )

        if llm_result and llm_result.enabled:
            repo_full_name = github_check["repo_full_name"] if github_check else repo_id
            comment_body = self._llm_review_service.format_comment(
                context={
                    "repo_id": repo_id,
                    "pr_number": pr_number,
                    "diff_text": diff_text,
                },
                result=llm_result,
                invariant_ids=[inv.invariant_id for inv in invariant_set.invariants],
                profile_facts=profile_payload,
            )
            comment_result = self._integration_service.publish_comment(
                repo_full_name=repo_full_name,
                pr_number=pr_number,
                body=comment_body,
            )
            comment_status = ReviewCommentStatus.PUBLISHED if comment_result.status == "published" else ReviewCommentStatus.FAILED
            self._comment_repo.save(
                review_model.id,
                ReviewComment(
                    review_id=str(review_model.id),
                    comment_body=comment_body,
                    status=comment_status,
                    external_id=comment_result.external_id,
                    error=comment_result.error,
                    created_at=datetime.utcnow(),
                ),
            )

        return ReviewResponse(
            decision=decision,
            findings=findings,
            blocking=self._is_blocking(decision),
            reused=False,
            llm_result=llm_result,
            integration_result=integration_result,
        )

    def _record_failure(
        self,
        repo_id: str,
        pr_number: int,
        head_sha: str,
        base_sha: str,
        decision: ReviewDecision,
        github_check: dict | None,
    ) -> None:
        review = PullRequestReview(
            pull_request=PullRequest(
                repo_id=repo_id,
                pr_number=pr_number,
                head_sha=head_sha,
                base_sha=base_sha,
            ),
            profile_ref=None,
            decision=decision,
            findings=[],
            created_at=datetime.utcnow(),
            metadata={},
        )
        try:
            review_model = self._review_repo.save(review, llm_payload=None, integration_payload=None)
        except IntegrityError:
            review_model = self._review_repo.get_by_key(repo_id, pr_number, head_sha)
            if review_model is None:
                return
        comment_body = (
            "Review blocked: unable to proceed with profile-validated review.\n\n"
            f"Reason: {decision.explanation}\n"
        )
        repo_full_name = github_check["repo_full_name"] if github_check else repo_id
        comment_result = self._integration_service.publish_comment(
            repo_full_name=repo_full_name,
            pr_number=pr_number,
            body=comment_body,
        )
        comment_status = ReviewCommentStatus.PUBLISHED if comment_result.status == "published" else ReviewCommentStatus.FAILED
        self._comment_repo.save(
            review_model.id,
            ReviewComment(
                review_id=str(review_model.id),
                comment_body=comment_body,
                status=comment_status,
                external_id=comment_result.external_id,
                error=comment_result.error,
                created_at=datetime.utcnow(),
            ),
        )

    def _invariants_version(self, invariant_set) -> str:
        payload = json.dumps(
            [
                {
                    "id": invariant.invariant_id,
                    "type": invariant.invariant_type,
                    "summary": invariant.summary,
                    "paths": list(invariant.paths),
                }
                for invariant in invariant_set.invariants
            ],
            sort_keys=True,
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def _is_blocking(self, decision: ReviewDecision) -> bool:
        status = decision.status
        status_value = status.value if isinstance(status, ReviewDecisionStatus) else str(status)
        return status_value != ReviewDecisionStatus.APPROVE.value
