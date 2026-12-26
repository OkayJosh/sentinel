from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine


def migrate_db(engine: Engine) -> None:
    """Ensure legacy databases created prior to Alembic receive any added columns."""
    inspector = inspect(engine)

    _ensure_columns(engine, inspector, "repository_profiles", {
        "facts_json": "TEXT DEFAULT '{}'",
    })
    _ensure_columns(engine, inspector, "profile_jobs", {
        "attempts": "INTEGER DEFAULT 0",
        "max_attempts": "INTEGER DEFAULT 3",
        "worker_id": "TEXT",
        "next_run_at": "DATETIME",
        "lease_expires_at": "DATETIME",
    })
    _ensure_columns(engine, inspector, "repositories", {
        "org_id": "TEXT",
        "default_branch": "TEXT DEFAULT 'main'",
        "policy_yaml_path": "TEXT",
    })
    _ensure_columns(engine, inspector, "invariant_sets", {
        "llm_review_json": "TEXT DEFAULT '{}'",
        "source_path": "TEXT",
        "approved_by": "TEXT",
        "approved_at": "DATETIME",
    })
    _ensure_columns(engine, inspector, "invariant_drafts", {
        "llm_summary": "TEXT",
        "llm_confidence": "TEXT",
        "backtest_json": "TEXT",
    })
    _ensure_columns(engine, inspector, "pull_request_reviews", {
        "profile_base_sha": "TEXT",
        "remediation_json": "TEXT",
        "policy_version": "INTEGER",
        "policy_source": "TEXT",
        "risk_tier": "TEXT",
        "risk_score": "INTEGER",
        "risk_json": "TEXT",
        "actor_type": "TEXT",
        "actor_name": "TEXT",
        "agent_name": "TEXT",
        "provenance_json": "TEXT",
        "llm_summary": "TEXT",
        "llm_findings_json": "TEXT",
        "integration_status": "TEXT",
        "integration_error": "TEXT",
        "integration_external_id": "TEXT",
    })


def _ensure_columns(engine: Engine, inspector, table: str, desired: dict[str, str]) -> None:
    if not inspector.has_table(table):
        return
    existing = {col["name"] for col in inspector.get_columns(table)}
    for name, col_type in desired.items():
        if name not in existing:
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {col_type}"))
