from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.application.services.integration_service import (
    IntegrationResult,
    IntegrationService,
    format_remediation_comment,
)
from app.application.services.llm_review_service import LLMReviewResult, LLMReviewService
from app.config import settings
from app.domain.models import (
    ActorProvenance,
    PullRequest,
    PullRequestReview,
    RemediationItem,
    ReviewComment,
    ReviewCommentStatus,
    ReviewDecision,
    ReviewDecisionStatus,
    ReviewFinding,
    RiskAssessment,
    RiskTier,
)
from app.domain.services.invariant_eval import InvariantEvaluationService
from app.domain.services.profile_validation import ProfileValidationService
from app.domain.services.provenance import detect_actor_provenance
from app.domain.services.review_decision import ReviewDecisionService
from app.domain.services.risk_scoring import RiskScoringService
from app.infrastructure.analyzers.base import run_enabled_analyzers
from app.infrastructure.observability import Timer, metrics
from app.infrastructure.policy_store import PolicyStore
from app.infrastructure.profiler import resolve_repo_path
from app.infrastructure.repo_sync import RepoSyncer
from app.infrastructure.repositories.comment_repo import ReviewCommentRepository
from app.infrastructure.repositories.feedback_repo import IncidentFeedbackRepository
from app.infrastructure.repositories.override_repo import ReviewOverrideRepository
from app.infrastructure.repositories.profile_repo import RepositoryProfileRepository
from app.infrastructure.repositories.review_repo import PullRequestReviewRepository


@dataclass(frozen=True)
class ReviewResponse:
    decision: ReviewDecision
    findings: list[ReviewFinding]
    blocking: bool
    reused: bool
    llm_result: LLMReviewResult | None
    integration_result: IntegrationResult | None
    remediation: list[RemediationItem] = field(default_factory=list)
    risk: RiskAssessment | None = None
    provenance: ActorProvenance | None = None
    profile_match_mode: str | None = None
    policy_version: int | None = None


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
        override_repo: ReviewOverrideRepository | None = None,
        risk_scoring: RiskScoringService | None = None,
        feedback_repo: IncidentFeedbackRepository | None = None,
        repo_syncer: RepoSyncer | None = None,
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
        self._override_repo = override_repo or ReviewOverrideRepository()
        self._risk_scoring = risk_scoring or RiskScoringService()
        self._feedback_repo = feedback_repo or IncidentFeedbackRepository()
        self._repo_syncer = repo_syncer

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
        *,
        file_contents: dict[str, str] | None = None,
        actor_type: str | None = None,
        actor_name: str | None = None,
        agent_name: str | None = None,
        branch_name: str | None = None,
        commit_messages: list[str] | None = None,
        labels: list[str] | None = None,
        dry_run: bool = False,
        github_token_override: str | None = None,
    ) -> ReviewResponse:
        with Timer("sentinel_review_duration_seconds", labels={"repo_id": repo_id}):
            if event_type != "pull_request":
                decision = ReviewDecision(
                    status=ReviewDecisionStatus.FAIL_UNSUPPORTED_EVENT,
                    reason_code="UNSUPPORTED_EVENT",
                    explanation=f"Unsupported event type: {event_type}. Only pull_request is allowed.",
                )
                integration_result = self._maybe_publish_check(github_check, decision, [])
                metrics.inc("sentinel_reviews_total", labels={"status": decision.status.value})
                return ReviewResponse(
                    decision=decision,
                    findings=[],
                    blocking=True,
                    reused=False,
                    llm_result=None,
                    integration_result=integration_result,
                )

            provenance = detect_actor_provenance(
                explicit_actor_type=actor_type,
                actor_name=actor_name,
                agent_name=agent_name,
                branch_name=branch_name,
                commit_messages=commit_messages,
                labels=labels,
            )

            # Load policy early so idempotency key accounts for policy_version changes
            policy = None
            try:
                policy = self._policy_store.load(repo_id)
            except FileNotFoundError:
                policy = None

            # Active waivers invalidate prior cached blocking decision
            active_overrides = (
                [] if dry_run else self._override_repo.list_active_for_pr(repo_id, pr_number, head_sha)
            )
            waived_rule_ids = {o.rule_id for o in active_overrides}

            if not dry_run and policy is not None and not waived_rule_ids:
                existing = self._review_repo.get_by_key(
                    repo_id, pr_number, head_sha,
                    base_sha=base_sha,
                    policy_version=policy.version,
                )
                if existing is not None and existing.integration_status != "failed":
                    return self._reuse_existing(existing, provenance)

            # Resolve exact or merge-base compatible profile
            profile, validation = self._resolve_profile(repo_id, base_sha)
            if validation.profile_ref is None or profile is None:
                decision = validation.decision
                assert decision is not None
                integration_result = None
                if not dry_run:
                    integration_result = self._record_failure(
                        repo_id=repo_id,
                        pr_number=pr_number,
                        head_sha=head_sha,
                        base_sha=base_sha,
                        decision=decision,
                        github_check=github_check,
                        provenance=provenance,
                    )
                metrics.inc("sentinel_reviews_total", labels={"status": decision.status.value})
                return ReviewResponse(
                    decision=decision,
                    findings=[],
                    blocking=True,
                    reused=False,
                    llm_result=None,
                    integration_result=integration_result,
                    provenance=provenance,
                )

            if policy is None:
                decision = ReviewDecision(
                    status=ReviewDecisionStatus.FAIL_POLICY_MISSING,
                    reason_code="POLICY_NOT_FOUND",
                    explanation=f"No policy found for repo {repo_id}",
                )
                integration_result = None
                if not dry_run:
                    integration_result = self._record_failure(
                        repo_id=repo_id,
                        pr_number=pr_number,
                        head_sha=head_sha,
                        base_sha=base_sha,
                        decision=decision,
                        github_check=github_check,
                        provenance=provenance,
                    )
                metrics.inc("sentinel_reviews_total", labels={"status": decision.status.value})
                return ReviewResponse(
                    decision=decision,
                    findings=[],
                    blocking=True,
                    reused=False,
                    llm_result=None,
                    integration_result=integration_result,
                    profile_match_mode=validation.profile_ref.match_mode,
                    provenance=provenance,
                )

            profile_payload = profile.facts
            invariant_set = policy.invariant_set
            findings = self._invariant_eval.evaluate(
                changed_files,
                invariant_set.invariants,
                profile_payload,
                diff_text=diff_text,
                file_contents=file_contents,
            )

            # Optional sandboxed external static analyzers
            if not dry_run:
                repo_root = resolve_repo_path(repo_id)
                findings.extend(run_enabled_analyzers(repo_root, changed_files))

            decision = self._decision_service.decide(findings, waived_rule_ids=waived_rule_ids)
            remediation = self._build_remediation(findings)
            risk = self._risk_scoring.assess(
                changed_files, findings, profile_payload, diff_text=diff_text,
            )

            llm_result: LLMReviewResult | None = None
            if not dry_run:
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
            if not dry_run and github_check:
                integration_result = self._maybe_publish_check(
                    github_check, decision, remediation, token_override=github_token_override,
                )
                if integration_result and integration_result.status == "failed":
                    decision = ReviewDecision(
                        status=ReviewDecisionStatus.FAIL_INTEGRATION,
                        reason_code="CHECK_RUN_FAILED",
                        explanation=f"GitHub Check Run publish failed: {integration_result.error}",
                    )

            if not dry_run:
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
                        "risk": risk.model_dump(),
                        "provenance": provenance.model_dump(),
                        "remediation": [item.model_dump() for item in remediation],
                    },
                )
                llm_payload = {
                    "summary": llm_result.summary,
                    "findings": [
                        {"summary": f.summary, "evidence": list(f.evidence), "severity": f.severity}
                        for f in llm_result.findings
                    ],
                } if llm_result else None
                integration_payload = {
                    "status": integration_result.status,
                    "error": integration_result.error,
                    "external_id": integration_result.external_id,
                } if integration_result else None

                review_model = self._review_repo.save(
                    review, llm_payload=llm_payload, integration_payload=integration_payload,
                )

                # Record recurring blocking violations into closed-loop feedback store
                if decision.status == ReviewDecisionStatus.BLOCK:
                    for finding in findings:
                        if finding.severity == "block":
                            self._feedback_repo.record(
                                repo_id=repo_id,
                                kind="recurring_failure",
                                rule_id=finding.invariant_id,
                                summary=finding.summary,
                                payload={"pr_number": pr_number, "actor_type": provenance.actor_type, "agent_name": provenance.agent_name},
                            )

                # Post concise deterministic remediation summary on BLOCK/ESCALATE (fail-soft)
                if github_check and decision.status in {ReviewDecisionStatus.BLOCK, ReviewDecisionStatus.ESCALATE}:
                    repo_full_name = github_check["repo_full_name"]
                    rem_body = format_remediation_comment(
                        repo_id=repo_id,
                        pr_number=pr_number,
                        decision=decision,
                        remediation=remediation,
                        risk=risk,
                    )
                    rem_res = self._integration_service.publish_comment(
                        repo_full_name=repo_full_name,
                        pr_number=pr_number,
                        body=rem_body,
                        token_override=github_token_override,
                    )
                    self._comment_repo.save(
                        review_model.id,
                        ReviewComment(
                            review_id=str(review_model.id),
                            comment_body=rem_body,
                            status=ReviewCommentStatus.PUBLISHED if rem_res.status == "published" else ReviewCommentStatus.FAILED,
                            external_id=rem_res.external_id,
                            error=rem_res.error,
                            created_at=datetime.utcnow(),
                        ),
                    )

                if llm_result and llm_result.enabled:
                    repo_full_name = github_check["repo_full_name"] if github_check else repo_id
                    comment_body = self._llm_review_service.format_comment(
                        context={"repo_id": repo_id, "pr_number": pr_number, "diff_text": diff_text},
                        result=llm_result,
                        invariant_ids=[inv.invariant_id for inv in invariant_set.invariants],
                        profile_facts=profile_payload,
                    )
                    comment_result = self._integration_service.publish_comment(
                        repo_full_name=repo_full_name,
                        pr_number=pr_number,
                        body=comment_body,
                        token_override=github_token_override,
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

            metrics.inc("sentinel_reviews_total", labels={"status": decision.status.value})
            metrics.inc("sentinel_reviews_risk_total", labels={"tier": risk.tier.value})
            return ReviewResponse(
                decision=decision,
                findings=findings,
                blocking=self._is_blocking(decision),
                reused=False,
                llm_result=llm_result,
                integration_result=integration_result,
                remediation=remediation,
                risk=risk,
                provenance=provenance,
                profile_match_mode=validation.profile_ref.match_mode,
                policy_version=policy.version,
            )

    def _resolve_profile(self, repo_id: str, base_sha: str):
        exact = self._profile_repo.get_by_base_sha(repo_id, base_sha)
        if exact is not None:
            return exact, self._profile_validation.validate(repo_id, base_sha, exact)

        if settings.profile_match_mode == "merge_base":
            candidates = self._profile_repo.list_recent(repo_id, limit=5)
            repo_root = resolve_repo_path(repo_id)
            syncer = self._repo_syncer or (RepoSyncer() if repo_root is not None else None)
            if candidates and repo_root is not None and syncer is not None:
                for candidate in candidates:
                    result = self._profile_validation.validate(
                        repo_id,
                        base_sha,
                        candidate,
                        is_ancestor_fn=lambda anc, tgt: syncer.is_ancestor(repo_root, anc, tgt),
                        drift_files_fn=lambda anc, tgt: syncer.changed_files_between(repo_root, anc, tgt),
                    )
                    if result.profile_ref is not None:
                        return candidate, result
                return candidates[0], self._profile_validation.validate(
                    repo_id,
                    base_sha,
                    candidates[0],
                    is_ancestor_fn=lambda anc, tgt: syncer.is_ancestor(repo_root, anc, tgt),
                    drift_files_fn=lambda anc, tgt: syncer.changed_files_between(repo_root, anc, tgt),
                )

        return None, self._profile_validation.validate(repo_id, base_sha, None)

    def _maybe_publish_check(
        self,
        github_check: dict | None,
        decision: ReviewDecision,
        remediation: list[RemediationItem],
        *,
        token_override: str | None = None,
    ) -> IntegrationResult | None:
        if not github_check:
            return None
        kwargs = {
            "repo_full_name": github_check["repo_full_name"],
            "head_sha": github_check["head_sha"],
            "check_name": github_check.get("check_name", "sentinel/pr-review"),
            "decision": decision,
            "details_url": github_check.get("details_url"),
            "remediation": remediation,
        }
        if token_override:
            kwargs["token_override"] = token_override
        return self._integration_service.publish_check_run(**kwargs)

    def _record_failure(
        self,
        repo_id: str,
        pr_number: int,
        head_sha: str,
        base_sha: str,
        decision: ReviewDecision,
        github_check: dict | None,
        provenance: ActorProvenance | None = None,
    ) -> IntegrationResult | None:
        # Publish a failing GitHub Check Run on early blocks (fixes SENT-02)
        integration_result = self._maybe_publish_check(github_check, decision, [])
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
            metadata={"provenance": provenance.model_dump() if provenance else {}},
        )
        integration_payload = {
            "status": integration_result.status,
            "error": integration_result.error,
            "external_id": integration_result.external_id,
        } if integration_result else None
        review_model = self._review_repo.save(review, llm_payload=None, integration_payload=integration_payload)

        comment_body = (
            "Review blocked: unable to proceed with profile-validated review.\n\n"
            f"Reason ({decision.reason_code}): {decision.explanation}\n"
        )
        repo_full_name = github_check["repo_full_name"] if github_check else repo_id
        comment_result = self._integration_service.publish_comment(
            repo_full_name=repo_full_name, pr_number=pr_number, body=comment_body,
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
        return integration_result

    def _reuse_existing(self, existing, provenance: ActorProvenance) -> ReviewResponse:
        decision = ReviewDecision(
            status=ReviewDecisionStatus(existing.decision_status),
            reason_code=existing.reason_code,
            explanation=existing.explanation,
        )
        findings = [
            ReviewFinding(
                invariant_id=item["invariant_id"],
                summary=item["summary"],
                evidence=item.get("evidence", []),
                severity=item.get("severity", "block"),
                rule_type=item.get("rule_type"),
                line_ranges=item.get("line_ranges", []),
                fix_hint=item.get("fix_hint"),
                docs_url=item.get("docs_url"),
            )
            for item in json.loads(existing.findings_json)
        ]
        remediation = [
            RemediationItem(**item) for item in (json.loads(existing.remediation_json) if existing.remediation_json else [])
        ]
        risk = RiskAssessment(**json.loads(existing.risk_json)) if existing.risk_json else None
        return ReviewResponse(
            decision=decision,
            findings=findings,
            blocking=self._is_blocking(decision),
            reused=True,
            llm_result=None,
            integration_result=None,
            remediation=remediation,
            risk=risk,
            provenance=provenance,
            policy_version=existing.policy_version,
        )

    @staticmethod
    def _build_remediation(findings: list[ReviewFinding]) -> list[RemediationItem]:
        return [
            RemediationItem(
                rule_id=f.invariant_id,
                rule_type=f.rule_type or "unknown",
                severity=f.severity,
                summary=f.summary,
                offending_files=list(f.evidence),
                line_ranges=list(f.line_ranges),
                deterministic_fix_hint=f.fix_hint or f"Resolve violation of invariant '{f.invariant_id}'.",
                docs_url=f.docs_url,
            )
            for f in findings
        ]

    @staticmethod
    def _invariants_version(invariant_set) -> str:
        payload = json.dumps(
            [
                {
                    "id": invariant.invariant_id,
                    "type": invariant.invariant_type,
                    "summary": invariant.summary,
                    "paths": list(invariant.paths),
                    "severity": invariant.severity,
                    "config": dict(invariant.config),
                }
                for invariant in invariant_set.invariants
            ],
            sort_keys=True,
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    @staticmethod
    def _is_blocking(decision: ReviewDecision) -> bool:
        status = decision.status
        status_value = status.value if isinstance(status, ReviewDecisionStatus) else str(status)
        return status_value not in {
            ReviewDecisionStatus.APPROVE.value,
            ReviewDecisionStatus.APPROVE_WITH_WAIVER.value,
        }
