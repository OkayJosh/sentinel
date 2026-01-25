from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text, UniqueConstraint

from app.infrastructure.db import Base


class RepositoryProfileModel(Base):
    __tablename__ = "repository_profiles"

    id = Column(Integer, primary_key=True)
    repo_id = Column(String, nullable=False, index=True)
    profile_version = Column(String, nullable=True)
    base_sha = Column(String, nullable=False)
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
    base_sha = Column(String, nullable=False)
    status = Column(String, nullable=False)
    requested_at = Column(DateTime, nullable=False)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    error = Column(Text, nullable=True)

    __table_args__ = (UniqueConstraint("repo_id", "base_sha", "status", name="uq_job_repo_sha_status"),)


class RepositoryModel(Base):
    __tablename__ = "repositories"

    id = Column(Integer, primary_key=True)
    repo_id = Column(String, nullable=False, unique=True, index=True)
    remote_url = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class InvariantSetModel(Base):
    __tablename__ = "invariant_sets"

    id = Column(Integer, primary_key=True)
    repo_id = Column(String, nullable=False, index=True)
    version = Column(Integer, nullable=False)
    active = Column(Boolean, nullable=False, default=True)
    invariants_json = Column(Text, nullable=False)
    llm_review_json = Column(Text, nullable=False, default="{}")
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
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (UniqueConstraint("repo_id", "profile_version", "version", name="uq_draft_profile_version"),)


class PullRequestReviewModel(Base):
    __tablename__ = "pull_request_reviews"

    id = Column(Integer, primary_key=True)
    repo_id = Column(String, nullable=False, index=True)
    pr_number = Column(Integer, nullable=False)
    head_sha = Column(String, nullable=False)
    base_sha = Column(String, nullable=False)
    profile_version = Column(String, nullable=True)
    decision_status = Column(String, nullable=False)
    reason_code = Column(String, nullable=False)
    explanation = Column(Text, nullable=False)
    findings_json = Column(Text, nullable=False)
    policy_version = Column(Integer, nullable=True)
    policy_source = Column(Text, nullable=True)
    llm_summary = Column(Text, nullable=True)
    llm_findings_json = Column(Text, nullable=True)
    integration_status = Column(String, nullable=True)
    integration_error = Column(Text, nullable=True)
    integration_external_id = Column(String, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (UniqueConstraint("repo_id", "pr_number", "head_sha", name="uq_review_pr_head"),)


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
