from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine


def migrate_db(engine: Engine) -> None:
    inspector = inspect(engine)
    dialect = engine.dialect.name

    _ensure_repository_profiles(engine, inspector)
    _ensure_invariant_sets(engine, inspector)
    _ensure_invariant_drafts(engine, inspector)
    _ensure_pull_request_reviews(engine, inspector, dialect)


def _ensure_repository_profiles(engine: Engine, inspector) -> None:
    if not inspector.has_table("repository_profiles"):
        return
    columns = {col["name"] for col in inspector.get_columns("repository_profiles")}
    if "facts_json" not in columns:
        _add_column(engine, "repository_profiles", "facts_json", "TEXT")
        _execute(engine, "UPDATE repository_profiles SET facts_json = '{}' WHERE facts_json IS NULL")


def _ensure_invariant_sets(engine: Engine, inspector) -> None:
    if not inspector.has_table("invariant_sets"):
        return
    columns = {col["name"] for col in inspector.get_columns("invariant_sets")}
    if "llm_review_json" not in columns:
        _add_column(engine, "invariant_sets", "llm_review_json", "TEXT")
        _execute(engine, "UPDATE invariant_sets SET llm_review_json = '{}' WHERE llm_review_json IS NULL")


def _ensure_invariant_drafts(engine: Engine, inspector) -> None:
    if not inspector.has_table("invariant_drafts"):
        return
    columns = {col["name"] for col in inspector.get_columns("invariant_drafts")}
    if "llm_summary" not in columns:
        _add_column(engine, "invariant_drafts", "llm_summary", "TEXT")
    if "llm_confidence" not in columns:
        _add_column(engine, "invariant_drafts", "llm_confidence", "TEXT")


def _ensure_pull_request_reviews(engine: Engine, inspector, dialect: str) -> None:
    if not inspector.has_table("pull_request_reviews"):
        return

    columns = inspector.get_columns("pull_request_reviews")
    column_map = {col["name"]: col for col in columns}
    if "profile_version" in column_map:
        nullable = column_map["profile_version"].get("nullable", True)
    else:
        nullable = True

    if dialect == "sqlite" and not nullable:
        _rebuild_pull_request_reviews_sqlite(engine, column_map)
        return

    if dialect != "sqlite" and not nullable:
        _execute(engine, "ALTER TABLE pull_request_reviews ALTER COLUMN profile_version DROP NOT NULL")

    desired_columns = [
        "policy_version",
        "policy_source",
        "llm_summary",
        "llm_findings_json",
        "integration_status",
        "integration_error",
        "integration_external_id",
    ]
    for name in desired_columns:
        if name not in column_map:
            _add_column(engine, "pull_request_reviews", name, "TEXT")


def _rebuild_pull_request_reviews_sqlite(engine: Engine, column_map: dict) -> None:
    desired_columns = [
        "id",
        "repo_id",
        "pr_number",
        "head_sha",
        "base_sha",
        "profile_version",
        "decision_status",
        "reason_code",
        "explanation",
        "findings_json",
        "policy_version",
        "policy_source",
        "llm_summary",
        "llm_findings_json",
        "integration_status",
        "integration_error",
        "integration_external_id",
        "created_at",
    ]
    create_sql = (
        "CREATE TABLE pull_request_reviews_new ("
        "id INTEGER PRIMARY KEY, "
        "repo_id TEXT NOT NULL, "
        "pr_number INTEGER NOT NULL, "
        "head_sha TEXT NOT NULL, "
        "base_sha TEXT NOT NULL, "
        "profile_version TEXT NULL, "
        "decision_status TEXT NOT NULL, "
        "reason_code TEXT NOT NULL, "
        "explanation TEXT NOT NULL, "
        "findings_json TEXT NOT NULL, "
        "policy_version INTEGER NULL, "
        "policy_source TEXT NULL, "
        "llm_summary TEXT NULL, "
        "llm_findings_json TEXT NULL, "
        "integration_status TEXT NULL, "
        "integration_error TEXT NULL, "
        "integration_external_id TEXT NULL, "
        "created_at DATETIME NOT NULL"
        ")"
    )
    _execute(engine, create_sql)

    existing_cols = set(column_map.keys())
    select_cols = []
    for col in desired_columns:
        if col in existing_cols:
            select_cols.append(col)
        else:
            select_cols.append(f"NULL AS {col}")
    _execute(
        engine,
        "INSERT INTO pull_request_reviews_new ({cols}) SELECT {selects} FROM pull_request_reviews".format(
            cols=", ".join(desired_columns),
            selects=", ".join(select_cols),
        ),
    )
    _execute(engine, "DROP TABLE pull_request_reviews")
    _execute(engine, "ALTER TABLE pull_request_reviews_new RENAME TO pull_request_reviews")


def _add_column(engine: Engine, table: str, column: str, col_type: str) -> None:
    _execute(engine, f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")


def _execute(engine: Engine, statement: str) -> None:
    with engine.begin() as conn:
        conn.execute(text(statement))
