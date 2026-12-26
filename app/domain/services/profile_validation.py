from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable, Optional

from app.domain.models import ProfileReference, RepositoryProfile, ReviewDecision, ReviewDecisionStatus


@dataclass(frozen=True)
class ProfileValidationResult:
    profile_ref: Optional[ProfileReference]
    decision: Optional[ReviewDecision]


class ProfileValidationService:
    def __init__(
        self,
        staleness_days: int,
        match_mode: str = "exact",
        max_drift_files: int = 25,
    ) -> None:
        self._staleness_days = staleness_days
        self._match_mode = match_mode
        self._max_drift_files = max_drift_files

    def validate(
        self,
        repo_id: str,
        base_sha: str,
        profile: RepositoryProfile | None,
        *,
        is_ancestor_fn: Callable[[str, str], bool] | None = None,
        drift_files_fn: Callable[[str, str], list[str]] | None = None,
    ) -> ProfileValidationResult:
        if profile is None:
            return ProfileValidationResult(
                profile_ref=None,
                decision=ReviewDecision(
                    status=ReviewDecisionStatus.FAIL_PROFILE_MISSING,
                    reason_code="PROFILE_NOT_FOUND",
                    explanation=f"No published profile found for repo {repo_id} at base_sha {base_sha}. Trigger profiling.",
                ),
            )

        if self._is_stale(profile.generated_at):
            return ProfileValidationResult(
                profile_ref=None,
                decision=ReviewDecision(
                    status=ReviewDecisionStatus.FAIL_PROFILE_STALE,
                    reason_code="PROFILE_STALE",
                    explanation="Profile is stale. Trigger profiling to refresh repository state.",
                ),
            )

        if profile.base_sha == base_sha:
            return ProfileValidationResult(
                profile_ref=ProfileReference(
                    repo_id=profile.repo_id,
                    profile_version=profile.profile_version,
                    base_sha=profile.base_sha,
                    generated_at=profile.generated_at,
                    match_mode="exact",
                    drift_files=0,
                ),
                decision=None,
            )

        if self._match_mode == "merge_base":
            ancestor_ok = is_ancestor_fn(profile.base_sha, base_sha) if is_ancestor_fn else False
            if ancestor_ok:
                drift = drift_files_fn(profile.base_sha, base_sha) if drift_files_fn else []
                structural_files = set(profile.facts.get("structural_files") or [])
                structural_drift = [f for f in drift if f in structural_files]
                if not structural_drift and len(drift) <= self._max_drift_files:
                    return ProfileValidationResult(
                        profile_ref=ProfileReference(
                            repo_id=profile.repo_id,
                            profile_version=profile.profile_version,
                            base_sha=profile.base_sha,
                            generated_at=profile.generated_at,
                            match_mode="merge_base",
                            drift_files=len(drift),
                        ),
                        decision=None,
                    )
                if structural_drift:
                    return ProfileValidationResult(
                        profile_ref=None,
                        decision=ReviewDecision(
                            status=ReviewDecisionStatus.FAIL_PROFILE_MISMATCH,
                            reason_code="PROFILE_STRUCTURAL_DRIFT",
                            explanation=(
                                f"Structural files changed since profile {profile.base_sha}: "
                                f"{', '.join(structural_drift[:5])}. Refresh profile."
                            ),
                        ),
                    )
                return ProfileValidationResult(
                    profile_ref=None,
                    decision=ReviewDecision(
                        status=ReviewDecisionStatus.FAIL_PROFILE_MISMATCH,
                        reason_code="PROFILE_DRIFT_EXCEEDED",
                        explanation=(
                            f"{len(drift)} files changed since profile {profile.base_sha} "
                            f"(limit {self._max_drift_files}). Refresh profile."
                        ),
                    ),
                )

        return ProfileValidationResult(
            profile_ref=None,
            decision=ReviewDecision(
                status=ReviewDecisionStatus.FAIL_PROFILE_MISMATCH,
                reason_code="PROFILE_BASE_SHA_MISMATCH",
                explanation=(
                    "Profile base_sha does not match PR base_sha. "
                    f"profile={profile.base_sha} pr={base_sha}."
                ),
            ),
        )

    def _is_stale(self, generated_at: datetime) -> bool:
        return datetime.utcnow() - generated_at > timedelta(days=self._staleness_days)
