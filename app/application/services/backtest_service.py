from __future__ import annotations

from typing import Any, Sequence

from app.domain.models import Invariant, InvariantSeverity
from app.domain.services.invariant_eval import InvariantEvaluationService


class BacktestService:
    """Simulates a draft invariant set against historical PRs/commits before enforcement."""

    def __init__(self, invariant_eval: InvariantEvaluationService | None = None) -> None:
        self._eval = invariant_eval or InvariantEvaluationService()

    def simulate(
        self,
        invariants: Sequence[Invariant],
        historical_prs: Sequence[dict[str, Any]],
        profile_facts: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        facts = profile_facts or {}
        total = len(historical_prs)
        would_block = 0
        would_escalate = 0
        would_warn = 0
        rule_hits: dict[str, int] = {inv.invariant_id: 0 for inv in invariants}
        samples: list[dict[str, Any]] = []

        for pr in historical_prs:
            changed_files = pr.get("changed_files") or []
            diff_text = pr.get("diff_text")
            findings = self._eval.evaluate(changed_files, invariants, facts, diff_text=diff_text)
            if not findings:
                continue
            has_block = any(f.severity == InvariantSeverity.BLOCK.value for f in findings)
            has_escalate = any(f.severity == InvariantSeverity.ESCALATE.value for f in findings)
            has_warn = any(f.severity == InvariantSeverity.WARN.value for f in findings)
            if has_block:
                would_block += 1
            elif has_escalate:
                would_escalate += 1
            elif has_warn:
                would_warn += 1
            for f in findings:
                rule_hits[f.invariant_id] = rule_hits.get(f.invariant_id, 0) + 1
            if len(samples) < 10:
                samples.append({
                    "ref": pr.get("pr_number") or pr.get("sha") or "unknown",
                    "subject": pr.get("subject", ""),
                    "triggered_rules": sorted({f.invariant_id for f in findings}),
                })

        return {
            "total_evaluated": total,
            "would_block": would_block,
            "would_escalate": would_escalate,
            "would_warn": would_warn,
            "block_rate": round(would_block / total, 4) if total else 0.0,
            "rule_hits": rule_hits,
            "sample_matches": samples,
        }
