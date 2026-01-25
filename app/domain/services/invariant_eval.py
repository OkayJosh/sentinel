from __future__ import annotations

from fnmatch import fnmatch
from typing import Iterable, Sequence

from app.domain.models import ReviewFinding


class InvariantEvaluationService:
    def evaluate(
        self,
        changed_files: Sequence[str],
        invariants: Sequence[dict],
        profile_facts: dict,
    ) -> list[ReviewFinding]:
        findings: list[ReviewFinding] = []
        for invariant in invariants:
            inv_type = invariant.get("type")
            if inv_type == "path_blocklist":
                findings.extend(self._eval_blocklist(invariant, changed_files))
            elif inv_type == "path_allowlist":
                findings.extend(self._eval_allowlist(invariant, changed_files))
            else:
                continue
        return findings

    def _eval_blocklist(self, invariant: dict, changed_files: Sequence[str]) -> list[ReviewFinding]:
        patterns = invariant.get("paths", [])
        matched = self._match_any(changed_files, patterns)
        if not matched:
            return []
        return [
            ReviewFinding(
                invariant_id=invariant["id"],
                summary=invariant.get("summary", "Blocked path change"),
                evidence=matched[:10],
            )
        ]

    def _eval_allowlist(self, invariant: dict, changed_files: Sequence[str]) -> list[ReviewFinding]:
        patterns = invariant.get("paths", [])
        if not patterns:
            return []
        outside = [path for path in changed_files if not self._matches(path, patterns)]
        if not outside:
            return []
        return [
            ReviewFinding(
                invariant_id=invariant["id"],
                summary=invariant.get("summary", "Change outside allowlist"),
                evidence=outside[:10],
            )
        ]

    def _match_any(self, changed_files: Sequence[str], patterns: Iterable[str]) -> list[str]:
        return [path for path in changed_files if self._matches(path, patterns)]

    def _matches(self, path: str, patterns: Iterable[str]) -> bool:
        return any(fnmatch(path, pattern) for pattern in patterns)
