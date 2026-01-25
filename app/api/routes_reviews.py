from __future__ import annotations

from fastapi import APIRouter

from app.application.services.integration_service import IntegrationService
from app.application.services.llm_review_service import LLMReviewService
from app.application.services.review_service import ReviewService
from app.config import settings
from app.domain.services.invariant_eval import InvariantEvaluationService
from app.domain.services.profile_validation import ProfileValidationService
from app.domain.services.review_decision import ReviewDecisionService
from app.infrastructure.github_checks import GitHubCheckPublisher
from app.infrastructure.github_comments import GitHubCommentPublisher
from app.infrastructure.policy_store import PolicyStore
from app.infrastructure.repositories.comment_repo import ReviewCommentRepository
from app.infrastructure.repositories.profile_repo import RepositoryProfileRepository
from app.infrastructure.repositories.review_repo import PullRequestReviewRepository
from app.schemas import (
    IntegrationResponse,
    LLMReviewFindingResponse,
    LLMReviewResponse,
    ReviewDecisionResponse,
    ReviewFindingResponse,
    ReviewRequest,
    ReviewResponse,
)

router = APIRouter(prefix="/reviews", tags=["reviews"])


def _review_service() -> ReviewService:
    return ReviewService(
        profile_repo=RepositoryProfileRepository(),
        review_repo=PullRequestReviewRepository(),
        profile_validation=ProfileValidationService(settings.staleness_days),
        invariant_eval=InvariantEvaluationService(),
        decision_service=ReviewDecisionService(),
        policy_store=PolicyStore(),
        llm_review_service=LLMReviewService(),
        integration_service=IntegrationService(GitHubCheckPublisher(), GitHubCommentPublisher()),
        comment_repo=ReviewCommentRepository(),
    )


@router.post("/pull-requests", response_model=ReviewResponse)
async def review_pull_request(request: ReviewRequest) -> ReviewResponse:
    service = _review_service()
    result = service.review(
        repo_id=request.repo_id,
        pr_number=request.pr_number,
        head_sha=request.head_sha,
        base_sha=request.base_sha,
        changed_files=request.changed_files,
        event_type=request.event_type,
        diff_text=request.diff_text,
        github_check=request.github_check.model_dump() if request.github_check else None,
    )
    return ReviewResponse(
        decision=ReviewDecisionResponse(
            status=result.decision.status.value if hasattr(result.decision.status, "value") else str(result.decision.status),
            reason_code=result.decision.reason_code,
            explanation=result.decision.explanation,
        ),
        findings=[
            ReviewFindingResponse(
                invariant_id=finding.invariant_id,
                summary=finding.summary,
                evidence=list(finding.evidence),
            )
            for finding in result.findings
        ],
        blocking=result.blocking,
        reused=result.reused,
        llm=_build_llm_response(result.llm_result),
        integration=_build_integration_response(result.integration_result),
    )


def _build_llm_response(llm_result) -> LLMReviewResponse | None:
    if llm_result is None:
        return None
    return LLMReviewResponse(
        summary=llm_result.summary,
        findings=[
            LLMReviewFindingResponse(
                summary=finding.summary,
                evidence=list(finding.evidence),
                severity=finding.severity,
            )
            for finding in llm_result.findings
        ],
        enabled=llm_result.enabled,
    )


def _build_integration_response(integration_result) -> IntegrationResponse | None:
    if integration_result is None:
        return None
    return IntegrationResponse(
        status=integration_result.status,
        error=integration_result.error,
        external_id=integration_result.external_id,
    )
