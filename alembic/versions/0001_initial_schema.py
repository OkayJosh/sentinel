"""Initial Sentinel schema covering profiles, jobs, policies, reviews, overrides, org baselines, and feedback.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-26 00:00:00
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "repository_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("repo_id", sa.String(), nullable=False),
        sa.Column("profile_version", sa.String(), nullable=True),
        sa.Column("base_sha", sa.String(), nullable=False),
        sa.Column("generated_at", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("facts_json", sa.Text(), nullable=False),
        sa.Column("facts_hash", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("repo_id", "profile_version", name="uq_repo_profile_version"),
    )
    op.create_index("ix_repository_profiles_repo_id", "repository_profiles", ["repo_id"])
    op.create_index("ix_repository_profiles_base_sha", "repository_profiles", ["base_sha"])

    op.create_table(
        "profile_jobs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("repo_id", sa.String(), nullable=False),
        sa.Column("base_sha", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("worker_id", sa.String(), nullable=True),
        sa.Column("next_run_at", sa.DateTime(), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(), nullable=True),
        sa.Column("requested_at", sa.DateTime(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
    )
    op.create_index("ix_profile_jobs_repo_id", "profile_jobs", ["repo_id"])
    op.create_index("ix_profile_jobs_base_sha", "profile_jobs", ["base_sha"])
    op.create_index("ix_profile_jobs_status", "profile_jobs", ["status"])

    op.create_table(
        "repositories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("repo_id", sa.String(), nullable=False, unique=True),
        sa.Column("remote_url", sa.Text(), nullable=False),
        sa.Column("org_id", sa.String(), nullable=True),
        sa.Column("default_branch", sa.String(), nullable=False, server_default="main"),
        sa.Column("policy_yaml_path", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_repositories_repo_id", "repositories", ["repo_id"])
    op.create_index("ix_repositories_org_id", "repositories", ["org_id"])

    op.create_table(
        "org_policies",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("org_id", sa.String(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("floor_invariants_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("default_invariants_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("org_id", "version", name="uq_org_policy_version"),
    )
    op.create_index("ix_org_policies_org_id", "org_policies", ["org_id"])

    op.create_table(
        "invariant_sets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("repo_id", sa.String(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("invariants_json", sa.Text(), nullable=False),
        sa.Column("llm_review_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("source_path", sa.String(), nullable=True),
        sa.Column("approved_by", sa.String(), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("repo_id", "version", name="uq_invariant_set_version"),
    )
    op.create_index("ix_invariant_sets_repo_id", "invariant_sets", ["repo_id"])

    op.create_table(
        "invariant_drafts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("repo_id", sa.String(), nullable=False),
        sa.Column("profile_version", sa.String(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("invariants_json", sa.Text(), nullable=False),
        sa.Column("llm_summary", sa.Text(), nullable=True),
        sa.Column("llm_confidence", sa.String(), nullable=True),
        sa.Column("backtest_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("repo_id", "profile_version", "version", name="uq_draft_profile_version"),
    )
    op.create_index("ix_invariant_drafts_repo_id", "invariant_drafts", ["repo_id"])

    op.create_table(
        "pull_request_reviews",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("repo_id", sa.String(), nullable=False),
        sa.Column("pr_number", sa.Integer(), nullable=False),
        sa.Column("head_sha", sa.String(), nullable=False),
        sa.Column("base_sha", sa.String(), nullable=False),
        sa.Column("profile_version", sa.String(), nullable=True),
        sa.Column("profile_base_sha", sa.String(), nullable=True),
        sa.Column("decision_status", sa.String(), nullable=False),
        sa.Column("reason_code", sa.String(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("findings_json", sa.Text(), nullable=False),
        sa.Column("remediation_json", sa.Text(), nullable=True),
        sa.Column("policy_version", sa.Integer(), nullable=True),
        sa.Column("policy_source", sa.Text(), nullable=True),
        sa.Column("risk_tier", sa.String(), nullable=True),
        sa.Column("risk_score", sa.Integer(), nullable=True),
        sa.Column("risk_json", sa.Text(), nullable=True),
        sa.Column("actor_type", sa.String(), nullable=True),
        sa.Column("actor_name", sa.String(), nullable=True),
        sa.Column("agent_name", sa.String(), nullable=True),
        sa.Column("provenance_json", sa.Text(), nullable=True),
        sa.Column("llm_summary", sa.Text(), nullable=True),
        sa.Column("llm_findings_json", sa.Text(), nullable=True),
        sa.Column("integration_status", sa.String(), nullable=True),
        sa.Column("integration_error", sa.Text(), nullable=True),
        sa.Column("integration_external_id", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_pull_request_reviews_repo_id", "pull_request_reviews", ["repo_id"])
    op.create_index("ix_pull_request_reviews_pr_number", "pull_request_reviews", ["pr_number"])
    op.create_index("ix_pull_request_reviews_head_sha", "pull_request_reviews", ["head_sha"])
    op.create_index("ix_pull_request_reviews_actor_type", "pull_request_reviews", ["actor_type"])
    op.create_index("ix_pull_request_reviews_agent_name", "pull_request_reviews", ["agent_name"])

    op.create_table(
        "review_overrides",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("repo_id", sa.String(), nullable=False),
        sa.Column("pr_number", sa.Integer(), nullable=False),
        sa.Column("head_sha", sa.String(), nullable=False),
        sa.Column("rule_id", sa.String(), nullable=False),
        sa.Column("approver", sa.String(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_review_overrides_repo_id", "review_overrides", ["repo_id"])
    op.create_index("ix_review_overrides_pr_number", "review_overrides", ["pr_number"])
    op.create_index("ix_review_overrides_head_sha", "review_overrides", ["head_sha"])

    op.create_table(
        "incident_feedback",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("repo_id", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("rule_id", sa.String(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_incident_feedback_repo_id", "incident_feedback", ["repo_id"])

    op.create_table(
        "review_decisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("review_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("reason_code", sa.String(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_review_decisions_review_id", "review_decisions", ["review_id"])

    op.create_table(
        "review_comments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("review_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("comment_body", sa.Text(), nullable=False),
        sa.Column("external_id", sa.String(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_review_comments_review_id", "review_comments", ["review_id"])


def downgrade() -> None:
    for table in (
        "review_comments",
        "review_decisions",
        "incident_feedback",
        "review_overrides",
        "pull_request_reviews",
        "invariant_drafts",
        "invariant_sets",
        "org_policies",
        "repositories",
        "profile_jobs",
        "repository_profiles",
    ):
        op.drop_table(table)
