from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from app.domain.models import ProfileReference, RepositoryProfile, ReviewDecision, ReviewDecisionStatus


@dataclass(frozen=True)
class ProfileValidationResult:
    profile_ref: Optional[ProfileReference]
    decision: Optional[ReviewDecision]


class ProfileValidationService:
    def __init__(self, staleness_days: int) -> None:
        self._staleness_days = staleness_days

    def validate(self, repo_id: str, base_sha: str, profile: RepositoryProfile | None) -> ProfileValidationResult:
        if profile is None:
            return ProfileValidationResult(
                profile_ref=None,
                decision=ReviewDecision(
                    status=ReviewDecisionStatus.FAIL_PROFILE_MISSING,
                    reason_code="PROFILE_NOT_FOUND",
                    explanation=f"No published profile found for repo {repo_id} at base_sha {base_sha}. Trigger profiling.",
                ),
            )

        if profile.base_sha != base_sha:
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

        if self._is_stale(profile.generated_at):
            return ProfileValidationResult(
                profile_ref=None,
                decision=ReviewDecision(
                    status=ReviewDecisionStatus.FAIL_PROFILE_STALE,
                    reason_code="PROFILE_STALE",
                    explanation="Profile is stale. Trigger profiling to refresh repository state.",
                ),
            )

        return ProfileValidationResult(
            profile_ref=ProfileReference(
                repo_id=profile.repo_id,
                profile_version=profile.profile_version,
                base_sha=profile.base_sha,
                generated_at=profile.generated_at,
            ),
            decision=None,
        )

    def _is_stale(self, generated_at: datetime) -> bool:
        return datetime.utcnow() - generated_at > timedelta(days=self._staleness_days)
