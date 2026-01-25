from __future__ import annotations

from app.domain.models import ReviewDecision, ReviewDecisionStatus, ReviewFinding


class ReviewDecisionService:
    def decide(self, findings: list[ReviewFinding]) -> ReviewDecision:
        if findings:
            return ReviewDecision(
                status=ReviewDecisionStatus.BLOCK,
                reason_code="INVARIANT_VIOLATION",
                explanation="One or more invariants were violated.",
            )

        return ReviewDecision(
            status=ReviewDecisionStatus.APPROVE,
            reason_code="NO_VIOLATIONS",
            explanation="No invariant violations detected.",
        )
