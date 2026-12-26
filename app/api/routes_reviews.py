from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends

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
from app.infrastructure.repositories.feedback_repo import IncidentFeedbackRepository
from app.infrastructure.repositories.override_repo import ReviewOverrideRepository
from app.infrastructure.repositories.profile_repo import RepositoryProfileRepository
from app.infrastructure.repositories.review_repo import PullRequestReviewRepository
from app.infrastructure.security import SCOPE_ADMIN, SCOPE_READ, SCOPE_REVIEW, AuthPrincipal, require_scope
from app.schemas import (
    ActorProvenanceResponse,
    CreateOverrideRequest,
    IntegrationResponse,
    LLMReviewFindingResponse,
    LLMReviewResponse,
    RemediationItemResponse,
    ReviewDecisionResponse,
    ReviewFindingResponse,
    ReviewRequest,
    ReviewResponse,
    RiskAssessmentResponse,
)

router = APIRouter(prefix="/reviews", tags=["reviews"])


def build_review_service() -> ReviewService:
    return ReviewService(
        profile_repo=RepositoryProfileRepository(),
        review_repo=PullRequestReviewRepository(),
        profile_validation=ProfileValidationService(
            settings.staleness_days,
            match_mode=settings.profile_match_mode,
            max_drift_files=settings.profile_max_drift_files,
        ),
        invariant_eval=InvariantEvaluationService(),
        decision_service=ReviewDecisionService(),
        policy_store=PolicyStore(),
        llm_review_service=LLMReviewService(),
        integration_service=IntegrationService(GitHubCheckPublisher(), GitHubCommentPublisher()),
        comment_repo=ReviewCommentRepository(),
        override_repo=ReviewOverrideRepository(),
        feedback_repo=IncidentFeedbackRepository(),
    )


@router.post("/pull-requests", response_model=ReviewResponse)
async def review_pull_request(
    request: ReviewRequest,
    principal: AuthPrincipal = Depends(require_scope(SCOPE_REVIEW)),
) -> ReviewResponse:
    service = build_review_service()
    result = service.review(
        repo_id=request.repo_id,
        pr_number=request.pr_number,
        head_sha=request.head_sha,
        base_sha=request.base_sha,
        changed_files=request.changed_files,
        event_type=request.event_type,
        diff_text=request.diff_text,
        file_contents=request.file_contents,
        github_check=request.github_check.model_dump() if request.github_check else None,
        actor_type=request.actor_type,
        actor_name=request.actor_name,
        agent_name=request.agent_name,
        branch_name=request.branch_name,
        commit_messages=request.commit_messages,
        labels=request.labels,
        dry_run=request.dry_run,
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
                severity=finding.severity,
                rule_type=finding.rule_type,
                line_ranges=list(finding.line_ranges),
                fix_hint=finding.fix_hint,
                docs_url=finding.docs_url,
            )
            for finding in result.findings
        ],
        blocking=result.blocking,
        reused=result.reused,
        remediation=[RemediationItemResponse(**item.model_dump()) for item in result.remediation],
        risk=RiskAssessmentResponse(**result.risk.model_dump()) if result.risk else None,
        provenance=ActorProvenanceResponse(**result.provenance.model_dump()) if result.provenance else None,
        profile_match_mode=result.profile_match_mode,
        policy_version=result.policy_version,
        llm=_build_llm_response(result.llm_result),
        integration=_build_integration_response(result.integration_result),
    )


@router.get("/history", dependencies=[Depends(require_scope(SCOPE_READ))])
async def list_reviews(repo_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    rows = PullRequestReviewRepository().list_recent(repo_id=repo_id, limit=limit)
    return [
        {
            "id": row.id,
            "repo_id": row.repo_id,
            "pr_number": row.pr_number,
            "head_sha": row.head_sha,
            "base_sha": row.base_sha,
            "decision_status": row.decision_status,
            "reason_code": row.reason_code,
            "risk_tier": row.risk_tier,
            "risk_score": row.risk_score,
            "actor_type": row.actor_type,
            "agent_name": row.agent_name,
            "policy_version": row.policy_version,
            "findings": json.loads(row.findings_json or "[]"),
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]


@router.get("/telemetry", dependencies=[Depends(require_scope(SCOPE_READ))])
async def get_telemetry(repo_id: str | None = None) -> dict[str, Any]:
    return PullRequestReviewRepository().telemetry_summary(repo_id=repo_id)


@router.post("/overrides")
async def create_override(
    request: CreateOverrideRequest,
    principal: AuthPrincipal = Depends(require_scope(SCOPE_ADMIN)),
) -> dict[str, Any]:
    expires_at = datetime.utcnow() + timedelta(hours=request.expires_in_hours)
    override = ReviewOverrideRepository().create(
        repo_id=request.repo_id,
        pr_number=request.pr_number,
        head_sha=request.head_sha,
        rule_id=request.rule_id,
        approver=request.approver or principal.subject,
        reason=request.reason,
        expires_at=expires_at,
    )
    IncidentFeedbackRepository().record(
        repo_id=request.repo_id,
        kind="waiver",
        rule_id=request.rule_id,
        summary=request.reason,
        payload={
            "pr_number": request.pr_number,
            "head_sha": request.head_sha,
            "approver": override.approver,
            "expires_at": expires_at.isoformat(),
        },
    )
    return override.model_dump(mode="json")


@router.get("/overrides/{repo_id:path}", dependencies=[Depends(require_scope(SCOPE_READ))])
async def list_overrides(repo_id: str, limit: int = 50) -> list[dict[str, Any]]:
    return [o.model_dump(mode="json") for o in ReviewOverrideRepository().list_for_repo(repo_id, limit=limit)]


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
