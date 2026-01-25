from __future__ import annotations

from datetime import datetime
from typing import List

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
    reason: str | None = None


class ProfileMetadataResponse(BaseModel):
    repo_id: str
    profile_version: str
    base_sha: str
    generated_at: datetime
    status: str
    facts_hash: str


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
    github_check: GitHubCheckRequest | None = None


class ReviewFindingResponse(BaseModel):
    invariant_id: str
    summary: str
    evidence: List[str]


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
    llm: LLMReviewResponse | None = None
    integration: IntegrationResponse | None = None


class InvariantDraftItem(BaseModel):
    invariant_id: str
    invariant_type: str
    summary: str
    paths: List[str]


class InvariantDraftResponse(BaseModel):
    draft_id: str
    repo_id: str
    profile_version: str
    version: int
    status: str
    llm_summary: str | None
    llm_confidence: str | None
    invariants: List[InvariantDraftItem]
    created_at: datetime
    updated_at: datetime


class ApproveDraftRequest(BaseModel):
    draft_id: int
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
