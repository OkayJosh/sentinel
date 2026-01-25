from __future__ import annotations

from datetime import datetime

from sqlalchemy import Column, DateTime, Integer, String, Text, UniqueConstraint

from app.infrastructure.db import Base


class RepositoryProfileModel(Base):
    __tablename__ = "repository_profiles"

    id = Column(Integer, primary_key=True)
    repo_id = Column(String, nullable=False, index=True)
    profile_version = Column(String, nullable=False)
    base_sha = Column(String, nullable=False)
    generated_at = Column(DateTime, nullable=False)
    status = Column(String, nullable=False)
    artifact_uri = Column(String, nullable=False)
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


class PullRequestReviewModel(Base):
    __tablename__ = "pull_request_reviews"

    id = Column(Integer, primary_key=True)
    repo_id = Column(String, nullable=False, index=True)
    pr_number = Column(Integer, nullable=False)
    head_sha = Column(String, nullable=False)
    base_sha = Column(String, nullable=False)
    profile_version = Column(String, nullable=False)
    decision_status = Column(String, nullable=False)
    reason_code = Column(String, nullable=False)
    explanation = Column(Text, nullable=False)
    findings_json = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (UniqueConstraint("repo_id", "pr_number", "head_sha", name="uq_review_pr_head"),)
