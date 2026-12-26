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
    APPROVE_WITH_WAIVER = "ApproveWithWaiver"
    BLOCK = "Block"
    ESCALATE = "Escalate"
    FAIL_PROFILE_MISSING = "FailProfileMissing"
    FAIL_PROFILE_STALE = "FailProfileStale"
    FAIL_PROFILE_MISMATCH = "FailProfileMismatch"
    FAIL_INTEGRATION = "FailIntegration"
    FAIL_UNSUPPORTED_EVENT = "FailUnsupportedEvent"
    FAIL_POLICY_MISSING = "FailPolicyMissing"


class InvariantSeverity(str, Enum):
    BLOCK = "block"
    WARN = "warn"
    ESCALATE = "escalate"


class RiskTier(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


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
    paths: Sequence[str] = Field(default_factory=list)
    severity: str = InvariantSeverity.BLOCK.value
    config: dict[str, Any] = Field(default_factory=dict)
    fix_hint: str | None = None
    docs_url: str | None = None
    source: str = "repo"  # repo | org_floor | org_default


class InvariantSet(BaseModel):
    model_config = ConfigDict(frozen=True)

    repo_id: str
    version: int
    invariants: Sequence[Invariant]


class OrgBaselinePolicy(BaseModel):
    model_config = ConfigDict(frozen=True)

    org_id: str
    version: int
    floor_invariants: Sequence[Invariant] = Field(default_factory=list)
    default_invariants: Sequence[Invariant] = Field(default_factory=list)
    created_at: datetime


class Policy(BaseModel):
    model_config = ConfigDict(frozen=True)

    repo_id: str
    version: int
    invariant_set: InvariantSet
    llm_review: dict[str, Any]
    source_path: str | None = None
    org_policy_version: int | None = None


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
    match_mode: str = "exact"
    drift_files: int = 0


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
    evidence: Sequence[str] = Field(default_factory=list)
    severity: str = InvariantSeverity.BLOCK.value
    rule_type: str | None = None
    line_ranges: Sequence[str] = Field(default_factory=list)
    fix_hint: str | None = None
    docs_url: str | None = None


class ReviewDecision(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: ReviewDecisionStatus
    reason_code: str
    explanation: str


class RiskAssessment(BaseModel):
    model_config = ConfigDict(frozen=True)

    tier: RiskTier
    score: int
    factors: Sequence[str] = Field(default_factory=list)
    required_approvals: int = 0
    auto_merge_eligible: bool = False


class ActorProvenance(BaseModel):
    model_config = ConfigDict(frozen=True)

    actor_type: str = "unknown"  # human | agent | unknown
    actor_name: str | None = None
    agent_name: str | None = None
    signals: Sequence[str] = Field(default_factory=list)


class RemediationItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    rule_id: str
    rule_type: str
    severity: str
    summary: str
    offending_files: Sequence[str] = Field(default_factory=list)
    line_ranges: Sequence[str] = Field(default_factory=list)
    deterministic_fix_hint: str
    docs_url: str | None = None


class ReviewOverride(BaseModel):
    model_config = ConfigDict(frozen=True)

    override_id: str
    repo_id: str
    pr_number: int
    head_sha: str
    rule_id: str
    approver: str
    reason: str
    expires_at: datetime
    created_at: datetime


class PullRequestReview(BaseModel):
    model_config = ConfigDict(frozen=True)

    pull_request: PullRequest
    profile_ref: ProfileReference | None
    decision: ReviewDecision
    findings: Sequence[ReviewFinding]
    created_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)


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
    backtest_summary: dict[str, Any] | None = None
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
    attempts: int = 0
    max_attempts: int = 3


class RepositoryConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    repo_id: str
    remote_url: str
    org_id: str | None = None
    default_branch: str = "main"
    policy_yaml_path: str | None = None
