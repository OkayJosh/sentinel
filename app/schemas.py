from __future__ import annotations

from datetime import datetime
from typing import Any, List

from pydantic import BaseModel, Field


class ProfileGenerateRequest(BaseModel):
    base_sha: str
    reason: str | None = None


class ProfileGenerateResponse(BaseModel):
    job_id: int
    status: str


class RepositoryOnboardRequest(BaseModel):
    remote_url: str
    base_sha: str
    org_id: str | None = None
    default_branch: str = "main"
    policy_yaml_path: str | None = None
    reason: str | None = None


class ProfileMetadataResponse(BaseModel):
    repo_id: str
    profile_version: str
    base_sha: str
    generated_at: datetime
    status: str
    facts_hash: str
    facts: dict[str, Any] = Field(default_factory=dict)


class GitHubCheckRequest(BaseModel):
    repo_full_name: str
    head_sha: str
    check_name: str = Field(default="sentinel/pr-review")
    details_url: str | None = None


class ReviewRequest(BaseModel):
    event_type: str = Field(default="pull_request")
    repo_id: str
    pr_number: int
    head_sha: str
    base_sha: str
    changed_files: List[str] = Field(default_factory=list)
    diff_text: str | None = None
    file_contents: dict[str, str] | None = None
    github_check: GitHubCheckRequest | None = None
    actor_type: str | None = None
    actor_name: str | None = None
    agent_name: str | None = None
    branch_name: str | None = None
    commit_messages: List[str] | None = None
    labels: List[str] | None = None
    dry_run: bool = False


class ReviewFindingResponse(BaseModel):
    invariant_id: str
    summary: str
    evidence: List[str]
    severity: str = "block"
    rule_type: str | None = None
    line_ranges: List[str] = Field(default_factory=list)
    fix_hint: str | None = None
    docs_url: str | None = None


class RemediationItemResponse(BaseModel):
    rule_id: str
    rule_type: str
    severity: str
    summary: str
    offending_files: List[str] = Field(default_factory=list)
    line_ranges: List[str] = Field(default_factory=list)
    deterministic_fix_hint: str
    docs_url: str | None = None


class RiskAssessmentResponse(BaseModel):
    tier: str
    score: int
    factors: List[str] = Field(default_factory=list)
    required_approvals: int = 0
    auto_merge_eligible: bool = False


class ActorProvenanceResponse(BaseModel):
    actor_type: str
    actor_name: str | None = None
    agent_name: str | None = None
    signals: List[str] = Field(default_factory=list)


class ReviewDecisionResponse(BaseModel):
    status: str
    reason_code: str
    explanation: str


class LLMReviewFindingResponse(BaseModel):
    summary: str
    evidence: List[str]
    severity: str


class LLMReviewResponse(BaseModel):
    summary: str
    findings: List[LLMReviewFindingResponse]
    enabled: bool


class IntegrationResponse(BaseModel):
    status: str
    error: str | None
    external_id: str | None


class ReviewResponse(BaseModel):
    decision: ReviewDecisionResponse
    findings: List[ReviewFindingResponse]
    blocking: bool
    reused: bool
    remediation: List[RemediationItemResponse] = Field(default_factory=list)
    risk: RiskAssessmentResponse | None = None
    provenance: ActorProvenanceResponse | None = None
    profile_match_mode: str | None = None
    policy_version: int | None = None
    llm: LLMReviewResponse | None = None
    integration: IntegrationResponse | None = None


class InvariantDraftItem(BaseModel):
    invariant_id: str
    invariant_type: str
    summary: str
    paths: List[str] = Field(default_factory=list)
    severity: str = "block"
    config: dict[str, Any] = Field(default_factory=dict)
    fix_hint: str | None = None
    docs_url: str | None = None


class InvariantDraftResponse(BaseModel):
    draft_id: str
    repo_id: str
    profile_version: str
    version: int
    status: str
    llm_summary: str | None
    llm_confidence: str | None
    backtest_summary: dict[str, Any] | None = None
    invariants: List[InvariantDraftItem]
    created_at: datetime
    updated_at: datetime


class ApproveDraftRequest(BaseModel):
    draft_id: int
    approved_by: str | None = None
    llm_review: dict | None = None


class UpdateDraftRequest(BaseModel):
    invariants: List[InvariantDraftItem]
    llm_summary: str | None = None
    llm_confidence: str | None = None


class CreateDraftRequest(BaseModel):
    profile_version: str
    version: int | None = None
    invariants: List[InvariantDraftItem]
    llm_summary: str | None = None
    llm_confidence: str | None = None


class CreateInvariantSetRequest(BaseModel):
    version: int | None = None
    invariants: List[InvariantDraftItem]
    llm_review: dict | None = None
    approved_by: str | None = None


class BacktestRequest(BaseModel):
    historical_prs: List[dict[str, Any]] = Field(default_factory=list)
    limit: int = 20


class PolicySyncImportRequest(BaseModel):
    yaml_content: str
    source_path: str = ".sentinel/policy.yaml"
    approved_by: str | None = None


class OrgPolicyRequest(BaseModel):
    floor_invariants: List[InvariantDraftItem] = Field(default_factory=list)
    default_invariants: List[InvariantDraftItem] = Field(default_factory=list)
    version: int | None = None


class CreateOverrideRequest(BaseModel):
    repo_id: str
    pr_number: int
    head_sha: str
    rule_id: str
    approver: str
    reason: str
    expires_in_hours: int = Field(default=24, ge=1, le=720)


class RecordFeedbackRequest(BaseModel):
    kind: str  # waiver | recurring_failure | revert | incident
    summary: str
    rule_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
