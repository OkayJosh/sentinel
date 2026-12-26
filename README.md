# Sentinel

Deterministic PR Review Gate & Agent Guardrail Platform (FastAPI). Profiles, invariants, org baselines, waivers, and review history are scoped per repository and stored in the database.

## Key Rules
- **Fail-closed & deterministic:** LLMs never make blocking decisions. Blocking outcomes come strictly from approved deterministic invariants and profile validation.
- **Asynchronous profiling only:** Repositories are profiled out-of-band by `python -m app.worker`.
- **Human-in-the-loop governance:** LLM-drafted invariants start as drafts and can be backtested before explicit human approval (`admin` scope).

## What's Included
- **Deep AST & architectural profiler** (`app/infrastructure/profiler.py`): import graphs (Python AST, TS/JS, Go), manifests, FastAPI routes, OpenAPI specs, migration directories, `CODEOWNERS`, CI workflows, test-to-source map, and sensitive paths.
- **Merge-base profile compatibility** (`PROFILE_MATCH_MODE=merge_base`): avoids constantly blocking active repos when unrelated commits land on `main`, while still failing on structural drift or excessive file drift.
- **7 deterministic invariant types** (`app/domain/services/invariant_eval.py`): `path_blocklist`, `path_allowlist`, `co_change_required`, `import_boundary`, `diff_budget`, `forbidden_pattern`, `schema_migration_guard` with `block`, `warn`, and `escalate` severities plus line citations and fix hints.
- **External static-analysis adapters** (`app/infrastructure/analyzers/base.py`): optional Semgrep and Ruff adapters (`SENTINEL_ANALYZERS_ENABLED=true`).
- **Draft backtesting & policy-as-code sync**: simulate drafts against historical PRs (`/drafts/{id}/backtest`) and round-trip `.sentinel/policy.yaml` (`/export-yaml`, `/import-yaml`).
- **Org baseline policies** (`/policies/organizations/{org_id}/baseline`): non-overridable security floors plus overridable defaults merged deterministically with repo rules.
- **GitHub webhooks & Check Runs** (`POST /webhooks/github`): HMAC-SHA256 verification, push-to-default-branch auto-profiling, PR file/diff fetch, failing Check Runs on early blocks, and structured remediation JSON + GitHub annotations.
- **Risk-tiered routing & agent provenance** (`app/domain/services/risk_scoring.py`, `provenance.py`): deterministic `low`/`medium`/`high`/`critical` tiers and human vs coding-agent telemetry (`/reviews/telemetry`).
- **Time-bound waivers** (`POST /reviews/overrides`): auditable, expiring PR+rule waivers (`admin` scope) fed back into advisory invariant learning.
- **Pre-flight CLI & MCP server for AI agents**: `cli/sentinel_cli.py` and `mcp_server/server.py` (zero-dependency JSON-RPC 2.0 stdio server exposing `query_invariants`, `explain_repo_profile`, `dry_run_pr_check`, `get_telemetry`).
- **Web triage dashboard**: served directly at `GET /ui` (zero build step).
- **Hardened worker & observability**: Postgres `SELECT ... FOR UPDATE SKIP LOCKED`, retries with backoff, lease recovery, dead-letter queue, graceful shutdown, structured JSON logs, `/healthz`, `/metrics` (Prometheus text), and `/metrics/json`.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
```

## Database Migrations (Alembic)

```bash
alembic upgrade head
```

## Run Locally

```bash
# API
uvicorn app.main:app --reload

# Profiling worker
python -m app.worker

# Dashboard
open http://localhost:8000/ui
```

Or with Docker Compose (`docker-compose-dev.yaml` publishes fixed ports `8091` for API and `5439` for Postgres):

```bash
docker compose -f docker-compose-dev.yaml up --build
```

## AI Coding Agent Usage

### Pre-flight CLI
```bash
python -m cli.sentinel_cli check --repo org/repo --base origin/main --agent-name claude
python -m cli.sentinel_cli invariants --repo org/repo
python -m cli.sentinel_cli profile --repo org/repo
python -m cli.sentinel_cli telemetry --repo org/repo
```

### MCP Server (stdio)
Point your agent client at:
```bash
SENTINEL_URL=http://localhost:8091 SENTINEL_API_KEY=<review-key> python -m mcp_server.server
```

## Authentication (RBAC)
Auth is enforced whenever `SENTINEL_AUTH_REQUIRED=true` or any key env var is set:
- `SENTINEL_READ_API_KEYS` (`read`): profiles, active policy, drafts, history, telemetry
- `SENTINEL_REVIEW_API_KEYS` (`review`): PR reviews and pre-flight dry runs (cannot approve policies or waivers)
- `SENTINEL_ADMIN_API_KEYS` (`admin`): onboarding, policy approvals, YAML import, org baselines, waivers, feedback

## Tests & CI
```bash
pytest -v
```
CI workflow is defined in `.github/workflows/ci.yml` (compile check, Alembic migration check on fresh SQLite, and `pytest`).
