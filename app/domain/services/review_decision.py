from __future__ import annotations

from typing import Sequence

from app.domain.models import InvariantSeverity, ReviewDecision, ReviewDecisionStatus, ReviewFinding


class ReviewDecisionService:
    def decide(
        self,
        findings: Sequence[ReviewFinding],
        *,
        waived_rule_ids: set[str] | None = None,
    ) -> ReviewDecision:
        waived = waived_rule_ids or set()
        active_blocking = [
            f for f in findings
            if f.severity == InvariantSeverity.BLOCK.value and f.invariant_id not in waived
        ]
        waived_blocking = [
            f for f in findings
            if f.severity == InvariantSeverity.BLOCK.value and f.invariant_id in waived
        ]
        escalations = [
            f for f in findings
            if f.severity == InvariantSeverity.ESCALATE.value and f.invariant_id not in waived
        ]
        warnings = [f for f in findings if f.severity == InvariantSeverity.WARN.value]

        if active_blocking:
            rule_ids = ", ".join(sorted({f.invariant_id for f in active_blocking}))
            return ReviewDecision(
                status=ReviewDecisionStatus.BLOCK,
                reason_code="INVARIANT_VIOLATION",
                explanation=f"Blocking invariant violation(s): {rule_ids}.",
            )

        if escalations:
            rule_ids = ", ".join(sorted({f.invariant_id for f in escalations}))
            return ReviewDecision(
                status=ReviewDecisionStatus.ESCALATE,
                reason_code="HUMAN_REVIEW_REQUIRED",
                explanation=f"Escalation rule(s) triggered requiring owner review: {rule_ids}.",
            )

        if waived_blocking:
            rule_ids = ", ".join(sorted({f.invariant_id for f in waived_blocking}))
            return ReviewDecision(
                status=ReviewDecisionStatus.APPROVE_WITH_WAIVER,
                reason_code="WAIVER_APPLIED",
                explanation=f"Approved with active waiver(s) for rule(s): {rule_ids}.",
            )

        if warnings:
            return ReviewDecision(
                status=ReviewDecisionStatus.APPROVE,
                reason_code="APPROVED_WITH_WARNINGS",
                explanation=f"No blocking violations ({len(warnings)} advisory warning(s)).",
            )

        return ReviewDecision(
            status=ReviewDecisionStatus.APPROVE,
            reason_code="NO_VIOLATIONS",
            explanation="No invariant violations detected.",
        )
