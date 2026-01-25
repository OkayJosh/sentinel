from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Sequence

from pydantic import BaseModel, ConfigDict, Field

class ProfileStatus(str, Enum):
    PUBLISHED = "Published"
    DEPRECATED = "Deprecated"


class ReviewDecisionStatus(str, Enum):
    APPROVE = "Approve"
    BLOCK = "Block"
    FAIL_PROFILE_MISSING = "FailProfileMissing"
    FAIL_PROFILE_STALE = "FailProfileStale"
    FAIL_PROFILE_MISMATCH = "FailProfileMismatch"
    FAIL_INTEGRATION = "FailIntegration"
    FAIL_UNSUPPORTED_EVENT = "FailUnsupportedEvent"
    FAIL_POLICY_MISSING = "FailPolicyMissing"


class DraftStatus(str, Enum):
    DRAFT = "Draft"
    APPROVED = "Approved"
    REJECTED = "Rejected"


class ReviewCommentStatus(str, Enum):
    PENDING = "Pending"
    PUBLISHED = "Published"
    FAILED = "Failed"


class Invariant(BaseModel):
    model_config = ConfigDict(frozen=True)

    invariant_id: str
    invariant_type: str
    summary: str
    paths: Sequence[str]


class InvariantSet(BaseModel):
    model_config = ConfigDict(frozen=True)

    repo_id: str
    version: int
    invariants: Sequence[Invariant]


class Policy(BaseModel):
    model_config = ConfigDict(frozen=True)

    repo_id: str
    version: int
    invariant_set: InvariantSet
    llm_review: dict[str, Any]
    source_path: str | None = None


class RepositoryProfile(BaseModel):
    model_config = ConfigDict(frozen=True)

    repo_id: str
    profile_version: str
    base_sha: str
    generated_at: datetime
    status: ProfileStatus
    facts: dict[str, Any]
    facts_hash: str


class ProfileReference(BaseModel):
    model_config = ConfigDict(frozen=True)

    repo_id: str
    profile_version: str
    base_sha: str
    generated_at: datetime


class PullRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    repo_id: str
    pr_number: int
    head_sha: str
    base_sha: str


class ReviewFinding(BaseModel):
    model_config = ConfigDict(frozen=True)

    invariant_id: str
    summary: str
    evidence: Sequence[str]


class ReviewDecision(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: ReviewDecisionStatus
    reason_code: str
    explanation: str


class PullRequestReview(BaseModel):
    model_config = ConfigDict(frozen=True)

    pull_request: PullRequest
    profile_ref: ProfileReference | None
    decision: ReviewDecision
    findings: Sequence[ReviewFinding]
    created_at: datetime
    metadata: dict[str, Any]


class InvariantDraft(BaseModel):
    model_config = ConfigDict(frozen=True)

    draft_id: str
    repo_id: str
    profile_version: str
    version: int
    status: DraftStatus
    invariants: Sequence[Invariant]
    llm_summary: str | None = None
    llm_confidence: str | None = None
    created_at: datetime
    updated_at: datetime


class ReviewComment(BaseModel):
    model_config = ConfigDict(frozen=True)

    review_id: str
    comment_body: str
    status: ReviewCommentStatus
    external_id: str | None = None
    created_at: datetime
    error: str | None = None


class ReviewDecisionRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    review_id: str
    decision: ReviewDecision
    created_at: datetime


class ProfileGenerationJob(BaseModel):
    model_config = ConfigDict(frozen=True)

    job_id: str
    repo_id: str
    base_sha: str
    status: str
    requested_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error: str | None = None


class RepositoryConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    repo_id: str
    remote_url: str
