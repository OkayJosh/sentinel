from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text, UniqueConstraint

from app.infrastructure.db import Base


class RepositoryProfileModel(Base):
    __tablename__ = "repository_profiles"

    id = Column(Integer, primary_key=True)
    repo_id = Column(String, nullable=False, index=True)
    profile_version = Column(String, nullable=True)
    base_sha = Column(String, nullable=False, index=True)
    generated_at = Column(DateTime, nullable=False)
    status = Column(String, nullable=False)
    facts_json = Column(Text, nullable=False)
    facts_hash = Column(String, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (UniqueConstraint("repo_id", "profile_version", name="uq_repo_profile_version"),)


class ProfileJobModel(Base):
    __tablename__ = "profile_jobs"

    id = Column(Integer, primary_key=True)
    repo_id = Column(String, nullable=False, index=True)
    base_sha = Column(String, nullable=False, index=True)
    status = Column(String, nullable=False, index=True)
    attempts = Column(Integer, nullable=False, default=0)
    max_attempts = Column(Integer, nullable=False, default=3)
    worker_id = Column(String, nullable=True)
    next_run_at = Column(DateTime, nullable=True)
    lease_expires_at = Column(DateTime, nullable=True)
    requested_at = Column(DateTime, nullable=False)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    error = Column(Text, nullable=True)


class RepositoryModel(Base):
    __tablename__ = "repositories"

    id = Column(Integer, primary_key=True)
    repo_id = Column(String, nullable=False, unique=True, index=True)
    remote_url = Column(Text, nullable=False)
    org_id = Column(String, nullable=True, index=True)
    default_branch = Column(String, nullable=False, default="main")
    policy_yaml_path = Column(String, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class OrgPolicyModel(Base):
    __tablename__ = "org_policies"

    id = Column(Integer, primary_key=True)
    org_id = Column(String, nullable=False, index=True)
    version = Column(Integer, nullable=False)
    active = Column(Boolean, nullable=False, default=True)
    floor_invariants_json = Column(Text, nullable=False, default="[]")
    default_invariants_json = Column(Text, nullable=False, default="[]")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (UniqueConstraint("org_id", "version", name="uq_org_policy_version"),)


class InvariantSetModel(Base):
    __tablename__ = "invariant_sets"

    id = Column(Integer, primary_key=True)
    repo_id = Column(String, nullable=False, index=True)
    version = Column(Integer, nullable=False)
    active = Column(Boolean, nullable=False, default=True)
    invariants_json = Column(Text, nullable=False)
    llm_review_json = Column(Text, nullable=False, default="{}")
    source_path = Column(String, nullable=True)
    approved_by = Column(String, nullable=True)
    approved_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (UniqueConstraint("repo_id", "version", name="uq_invariant_set_version"),)


class InvariantDraftModel(Base):
    __tablename__ = "invariant_drafts"

    id = Column(Integer, primary_key=True)
    repo_id = Column(String, nullable=False, index=True)
    profile_version = Column(String, nullable=False)
    version = Column(Integer, nullable=False)
    status = Column(String, nullable=False)
    invariants_json = Column(Text, nullable=False)
    llm_summary = Column(Text, nullable=True)
    llm_confidence = Column(String, nullable=True)
    backtest_json = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (UniqueConstraint("repo_id", "profile_version", "version", name="uq_draft_profile_version"),)


class PullRequestReviewModel(Base):
    __tablename__ = "pull_request_reviews"

    id = Column(Integer, primary_key=True)
    repo_id = Column(String, nullable=False, index=True)
    pr_number = Column(Integer, nullable=False, index=True)
    head_sha = Column(String, nullable=False, index=True)
    base_sha = Column(String, nullable=False)
    profile_version = Column(String, nullable=True)
    profile_base_sha = Column(String, nullable=True)
    decision_status = Column(String, nullable=False)
    reason_code = Column(String, nullable=False)
    explanation = Column(Text, nullable=False)
    findings_json = Column(Text, nullable=False)
    remediation_json = Column(Text, nullable=True)
    policy_version = Column(Integer, nullable=True)
    policy_source = Column(Text, nullable=True)
    risk_tier = Column(String, nullable=True)
    risk_score = Column(Integer, nullable=True)
    risk_json = Column(Text, nullable=True)
    actor_type = Column(String, nullable=True, index=True)
    actor_name = Column(String, nullable=True)
    agent_name = Column(String, nullable=True, index=True)
    provenance_json = Column(Text, nullable=True)
    llm_summary = Column(Text, nullable=True)
    llm_findings_json = Column(Text, nullable=True)
    integration_status = Column(String, nullable=True)
    integration_error = Column(Text, nullable=True)
    integration_external_id = Column(String, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class ReviewOverrideModel(Base):
    __tablename__ = "review_overrides"

    id = Column(Integer, primary_key=True)
    repo_id = Column(String, nullable=False, index=True)
    pr_number = Column(Integer, nullable=False, index=True)
    head_sha = Column(String, nullable=False, index=True)
    rule_id = Column(String, nullable=False)
    approver = Column(String, nullable=False)
    reason = Column(Text, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class IncidentFeedbackModel(Base):
    __tablename__ = "incident_feedback"

    id = Column(Integer, primary_key=True)
    repo_id = Column(String, nullable=False, index=True)
    kind = Column(String, nullable=False)  # waiver | recurring_failure | revert | incident
    rule_id = Column(String, nullable=True)
    summary = Column(Text, nullable=False)
    payload_json = Column(Text, nullable=False, default="{}")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class ReviewDecisionModel(Base):
    __tablename__ = "review_decisions"

    id = Column(Integer, primary_key=True)
    review_id = Column(Integer, nullable=False, index=True)
    status = Column(String, nullable=False)
    reason_code = Column(String, nullable=False)
    explanation = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class ReviewCommentModel(Base):
    __tablename__ = "review_comments"

    id = Column(Integer, primary_key=True)
    review_id = Column(Integer, nullable=False, index=True)
    status = Column(String, nullable=False)
    comment_body = Column(Text, nullable=False)
    external_id = Column(String, nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
