from __future__ import annotations

from fastapi import APIRouter

from app.application.services.review_service import ReviewService
from app.config import settings
from app.domain.services.invariant_eval import InvariantEvaluationService
from app.domain.services.profile_validation import ProfileValidationService
from app.domain.services.review_decision import ReviewDecisionService
from app.infrastructure.artifacts import ProfileArtifactStore
from app.infrastructure.repositories.profile_repo import RepositoryProfileRepository
from app.infrastructure.repositories.review_repo import PullRequestReviewRepository
from app.schemas import ReviewDecisionResponse, ReviewFindingResponse, ReviewRequest, ReviewResponse

router = APIRouter(prefix="/reviews", tags=["reviews"])


def _review_service() -> ReviewService:
    return ReviewService(
        profile_repo=RepositoryProfileRepository(),
        review_repo=PullRequestReviewRepository(),
        artifact_store=ProfileArtifactStore(),
        profile_validation=ProfileValidationService(settings.staleness_days),
        invariant_eval=InvariantEvaluationService(),
        decision_service=ReviewDecisionService(),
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
    )
