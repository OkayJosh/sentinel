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


class ProfileMetadataResponse(BaseModel):
    repo_id: str
    profile_version: str
    base_sha: str
    generated_at: datetime
    status: str
    artifact_uri: str


class ReviewRequest(BaseModel):
    repo_id: str
    pr_number: int
    head_sha: str
    base_sha: str
    changed_files: List[str] = Field(default_factory=list)


class ReviewFindingResponse(BaseModel):
    invariant_id: str
    summary: str
    evidence: List[str]


class ReviewDecisionResponse(BaseModel):
    status: str
    reason_code: str
    explanation: str


class ReviewResponse(BaseModel):
    decision: ReviewDecisionResponse
    findings: List[ReviewFindingResponse]
    blocking: bool
    reused: bool
