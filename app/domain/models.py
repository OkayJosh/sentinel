from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Sequence


class ProfileStatus(str, Enum):
    PUBLISHED = "Published"
    DEPRECATED = "Deprecated"


class ReviewDecisionStatus(str, Enum):
    APPROVE = "Approve"
    BLOCK = "Block"
    FAIL_PROFILE_MISSING = "FailProfileMissing"
    FAIL_PROFILE_STALE = "FailProfileStale"
    FAIL_PROFILE_MISMATCH = "FailProfileMismatch"


@dataclass(frozen=True)
class RepositoryProfile:
    repo_id: str
    profile_version: str
    base_sha: str
    generated_at: datetime
    status: ProfileStatus
    artifact_uri: str
    facts_hash: str


@dataclass(frozen=True)
class ProfileReference:
    repo_id: str
    profile_version: str
    base_sha: str
    generated_at: datetime


@dataclass(frozen=True)
class PullRequest:
    repo_id: str
    pr_number: int
    head_sha: str
    base_sha: str


@dataclass(frozen=True)
class ReviewFinding:
    invariant_id: str
    summary: str
    evidence: Sequence[str]


@dataclass(frozen=True)
class ReviewDecision:
    status: ReviewDecisionStatus
    reason_code: str
    explanation: str


@dataclass(frozen=True)
class PullRequestReview:
    pull_request: PullRequest
    profile_ref: ProfileReference
    decision: ReviewDecision
    findings: Sequence[ReviewFinding]
    created_at: datetime
    metadata: dict[str, Any]
