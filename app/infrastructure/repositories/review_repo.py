from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy import select

from app.domain.models import PullRequestReview
from app.infrastructure.db import SessionLocal
from app.infrastructure.repositories.models import PullRequestReviewModel, ReviewDecisionModel


class PullRequestReviewRepository:
    def get_by_key(
        self,
        repo_id: str,
        pr_number: int,
        head_sha: str,
        *,
        base_sha: str | None = None,
        policy_version: int | None = None,
    ) -> PullRequestReviewModel | None:
        with SessionLocal() as session:
            stmt = (
                select(PullRequestReviewModel)
                .where(PullRequestReviewModel.repo_id == repo_id)
                .where(PullRequestReviewModel.pr_number == pr_number)
                .where(PullRequestReviewModel.head_sha == head_sha)
            )
            if base_sha is not None:
                stmt = stmt.where(PullRequestReviewModel.base_sha == base_sha)
            if policy_version is not None:
                stmt = stmt.where(PullRequestReviewModel.policy_version == policy_version)
            stmt = stmt.order_by(PullRequestReviewModel.created_at.desc())
            return session.execute(stmt).scalars().first()

    def list_recent(self, repo_id: str | None = None, limit: int = 50) -> list[PullRequestReviewModel]:
        with SessionLocal() as session:
            stmt = select(PullRequestReviewModel).order_by(PullRequestReviewModel.created_at.desc()).limit(limit)
            if repo_id:
                stmt = (
                    select(PullRequestReviewModel)
                    .where(PullRequestReviewModel.repo_id == repo_id)
                    .order_by(PullRequestReviewModel.created_at.desc())
                    .limit(limit)
                )
            return list(session.execute(stmt).scalars().all())

    def telemetry_summary(self, repo_id: str | None = None) -> dict[str, Any]:
        with SessionLocal() as session:
            stmt = select(PullRequestReviewModel)
            if repo_id:
                stmt = stmt.where(PullRequestReviewModel.repo_id == repo_id)
            rows = list(session.execute(stmt).scalars().all())

        by_actor: dict[str, dict[str, Any]] = {}
        by_decision: dict[str, int] = {}
        by_risk: dict[str, int] = {}
        pr_attempts: dict[tuple[str, int], int] = {}

        for row in rows:
            by_decision[row.decision_status] = by_decision.get(row.decision_status, 0) + 1
            if row.risk_tier:
                by_risk[row.risk_tier] = by_risk.get(row.risk_tier, 0) + 1
            actor_key = row.agent_name if row.actor_type == "agent" and row.agent_name else (row.actor_type or "unknown")
            bucket = by_actor.setdefault(
                actor_key,
                {"total": 0, "approved": 0, "blocked": 0, "escalated": 0, "waived": 0},
            )
            bucket["total"] += 1
            if row.decision_status == "Approve":
                bucket["approved"] += 1
            elif row.decision_status == "ApproveWithWaiver":
                bucket["waived"] += 1
            elif row.decision_status == "Escalate":
                bucket["escalated"] += 1
            else:
                bucket["blocked"] += 1
            pr_key = (row.repo_id, row.pr_number)
            pr_attempts[pr_key] = pr_attempts.get(pr_key, 0) + 1

        for bucket in by_actor.values():
            total = bucket["total"] or 1
            bucket["pass_rate"] = round((bucket["approved"] + bucket["waived"]) / total, 4)

        avg_retries = round(sum(max(0, c - 1) for c in pr_attempts.values()) / len(pr_attempts), 2) if pr_attempts else 0.0
        return {
            "total_reviews": len(rows),
            "unique_prs": len(pr_attempts),
            "avg_retries_per_pr": avg_retries,
            "by_decision": by_decision,
            "by_risk_tier": by_risk,
            "by_actor": by_actor,
        }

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
            risk = review.metadata.get("risk") or {}
            provenance = review.metadata.get("provenance") or {}
            remediation = review.metadata.get("remediation") or []

            model = PullRequestReviewModel(
                repo_id=review.pull_request.repo_id,
                pr_number=review.pull_request.pr_number,
                head_sha=review.pull_request.head_sha,
                base_sha=review.pull_request.base_sha,
                profile_version=review.profile_ref.profile_version if review.profile_ref else None,
                profile_base_sha=review.profile_ref.base_sha if review.profile_ref else None,
                decision_status=status_value,
                reason_code=review.decision.reason_code,
                explanation=review.decision.explanation,
                findings_json=json.dumps([
                    {
                        "invariant_id": finding.invariant_id,
                        "summary": finding.summary,
                        "evidence": list(finding.evidence),
                        "severity": finding.severity,
                        "rule_type": finding.rule_type,
                        "line_ranges": list(finding.line_ranges),
                        "fix_hint": finding.fix_hint,
                        "docs_url": finding.docs_url,
                    }
                    for finding in review.findings
                ]),
                remediation_json=json.dumps(remediation),
                policy_version=review.metadata.get("policy_version"),
                policy_source=review.metadata.get("policy_source"),
                risk_tier=risk.get("tier"),
                risk_score=risk.get("score"),
                risk_json=json.dumps(risk) if risk else None,
                actor_type=provenance.get("actor_type"),
                actor_name=provenance.get("actor_name"),
                agent_name=provenance.get("agent_name"),
                provenance_json=json.dumps(provenance) if provenance else None,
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
            session.refresh(model)
            return model
