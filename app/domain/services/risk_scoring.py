from __future__ import annotations

from typing import Sequence

from app.domain.models import InvariantSeverity, ReviewFinding, RiskAssessment, RiskTier

_SENSITIVE_KEYWORDS = (
    "auth", "security", "crypto", "secret", "billing", "payment",
    "migration", "alembic", "terraform", "infra", "k8s", "rbac", "policy",
)


class RiskScoringService:
    """Computes deterministic PR risk tiers to drive fast-lane vs human review routing."""

    def assess(
        self,
        changed_files: Sequence[str],
        findings: Sequence[ReviewFinding],
        profile_facts: dict,
        *,
        diff_text: str | None = None,
    ) -> RiskAssessment:
        score = 0
        factors: list[str] = []

        # 1. File count blast radius
        if len(changed_files) > 25:
            score += 30
            factors.append(f"large_file_count:{len(changed_files)}")
        elif len(changed_files) > 10:
            score += 15
            factors.append(f"moderate_file_count:{len(changed_files)}")

        # 2. Diff line volume
        if diff_text:
            changed_lines = sum(
                1 for line in diff_text.splitlines()
                if (line.startswith("+") and not line.startswith("+++"))
                or (line.startswith("-") and not line.startswith("---"))
            )
            if changed_lines > 500:
                score += 25
                factors.append(f"large_diff:{changed_lines}_lines")
            elif changed_lines > 150:
                score += 10
                factors.append(f"moderate_diff:{changed_lines}_lines")

        # 3. Sensitive surfaces touched
        profile_sensitive = set(profile_facts.get("sensitive_paths") or [])
        sensitive_hits = [
            f for f in changed_files
            if f in profile_sensitive or any(kw in f.lower() for kw in _SENSITIVE_KEYWORDS)
        ]
        if sensitive_hits:
            score += 30
            factors.append(f"sensitive_paths:{len(sensitive_hits)}")

        # 4. Dependency fan-out (how many other files import the changed files' modules)
        import_graph = profile_facts.get("import_graph") or {}
        changed_stems = {f.rsplit("/", 1)[-1].rsplit(".", 1)[0] for f in changed_files}
        fan_in = sum(
            1 for importer, imports in import_graph.items()
            if importer not in changed_files and any(stem in imp for stem in changed_stems for imp in imports if len(stem) > 3)
        )
        if fan_in >= 10:
            score += 25
            factors.append(f"high_fan_in:{fan_in}")
        elif fan_in >= 4:
            score += 10
            factors.append(f"moderate_fan_in:{fan_in}")

        # 5. Findings severity contribution
        block_count = sum(1 for f in findings if f.severity == InvariantSeverity.BLOCK.value)
        escalate_count = sum(1 for f in findings if f.severity == InvariantSeverity.ESCALATE.value)
        warn_count = sum(1 for f in findings if f.severity == InvariantSeverity.WARN.value)
        if block_count:
            score += 40
            factors.append(f"blocking_findings:{block_count}")
        if escalate_count:
            score += 30
            factors.append(f"escalation_findings:{escalate_count}")
        if warn_count:
            score += 5
            factors.append(f"warnings:{warn_count}")

        if score >= 80 or block_count > 0:
            tier = RiskTier.CRITICAL
            required_approvals = 2
            auto_merge = False
        elif score >= 45 or escalate_count > 0:
            tier = RiskTier.HIGH
            required_approvals = 1
            auto_merge = False
        elif score >= 20:
            tier = RiskTier.MEDIUM
            required_approvals = 1
            auto_merge = False
        else:
            tier = RiskTier.LOW
            required_approvals = 0
            auto_merge = block_count == 0 and escalate_count == 0

        return RiskAssessment(
            tier=tier,
            score=min(100, score),
            factors=factors,
            required_approvals=required_approvals,
            auto_merge_eligible=auto_merge,
        )
