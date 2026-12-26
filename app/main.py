from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes_ops import router as ops_router
from app.api.routes_policies import router as policies_router
from app.api.routes_profiles import router as profiles_router
from app.api.routes_reviews import router as reviews_router
from app.api.routes_webhooks import router as webhooks_router
from app.config import settings
from app.infrastructure.db import init_db
from app.infrastructure.observability import configure_logging
from app.infrastructure.security import RequestSizeLimitMiddleware

_WEB_DIR = Path(__file__).resolve().parent.parent / "web"
_LANDING_HTML = _WEB_DIR / "landing.html"
_DOCS_HTML = _WEB_DIR / "docs.html"
_WEB_INDEX = _WEB_DIR / "index.html"

def _resolve_public_url(request: Request) -> str:
    if settings.public_url:
        return settings.public_url.rstrip("/")
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip() or request.url.scheme
    host = request.headers.get("x-forwarded-host", "").split(",")[0].strip() or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}".rstrip("/")


def _render_llms_txt(base_url: str) -> str:
    return f"""# Sentinel — Deterministic PR Review Gate & Agent Guardrails

> Fail-closed, repository-profiled PR review gate. LLMs propose draft invariants and advisory comments only; all blocking decisions are deterministic.

## Agent & Human Entry Points
- Landing page: {base_url}/
- Live dashboard: {base_url}/ui
- Agent setup guide: {base_url}/SKILL.md
- OpenAPI spec: {base_url}/openapi.json
- Interactive API docs: {base_url}/docs
- Health check: {base_url}/healthz
- Prometheus metrics: {base_url}/metrics

## Core Endpoints
- POST {base_url}/reviews/pull-requests — Evaluate a PR or run dry_run=true pre-flight validation.
- POST {base_url}/webhooks/github — HMAC-verified GitHub webhook receiver.
- GET  {base_url}/policies/repositories/{{repo_id}}/active — Active invariants merged with org baseline.
- GET  {base_url}/profiles/repositories/{{repo_id}}/latest — Latest AST architectural profile.
- GET  {base_url}/reviews/telemetry — Human vs. coding-agent pass/retry/risk telemetry.
- POST {base_url}/reviews/overrides — Time-bound PR+rule waiver (admin scope required).

## MCP Server (stdio)
Run: `SENTINEL_URL={base_url} SENTINEL_API_KEY=<review-key> python -m mcp_server.server`
Tools: `query_invariants`, `explain_repo_profile`, `dry_run_pr_check`, `get_telemetry`.
"""


def _render_skill_md(base_url: str) -> str:
    return f"""# Sentinel Agent Integration Skill (SKILL.md)

Use Sentinel to verify your repository changes against deterministic invariants BEFORE opening a pull request.

## 1. Query Active Rules & Profile First
- `GET {base_url}/policies/repositories/<org>/<repo>/active`
- `GET {base_url}/profiles/repositories/<org>/<repo>/latest`

## 2. Run Pre-Flight Dry Run Before Pushing
```bash
SENTINEL_URL={base_url} python -m cli.sentinel_cli check --repo <org>/<repo> --base origin/main --agent-name <your-agent-name>
```
Or POST to `{base_url}/reviews/pull-requests` with `"dry_run": true`.

## 3. Interpret Remediation JSON
Every blocking finding includes:
- `rule_id`: exact violated invariant
- `severity`: `block` | `escalate` | `warn`
- `offending_files` and `line_ranges`
- `deterministic_fix_hint`: exact action to resolve the failure

Fix all `block` items and re-run `dry_run_pr_check` until `blocking: false`.

## 4. MCP Server Setup
```json
{{
  "mcpServers": {{
    "sentinel": {{
      "command": "python",
      "args": ["-m", "mcp_server.server"],
      "env": {{
        "SENTINEL_URL": "{base_url}",
        "SENTINEL_API_KEY": "<review-scope-key>"
      }}
    }}
  }}
}}
```

## Security Boundary
Do not request or use `admin` keys. Agents cannot approve their own invariant drafts or grant waivers.
"""


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging(structured=settings.structured_logs)
    init_db()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="Sentinel",
        description="Deterministic PR Review Gate & Agent Guardrail Platform",
        version="2.0.0",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    cors_origins = [
        o.strip()
        for o in (
            settings.cors_origins
            if hasattr(settings, "cors_origins") and settings.cors_origins
            else "https://sentinel.etentlabs.com,http://localhost:8091,http://127.0.0.1:8091"
        ).split(",")
        if o.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(RequestSizeLimitMiddleware)
    app.include_router(ops_router)
    app.include_router(profiles_router)
    app.include_router(policies_router)
    app.include_router(reviews_router)
    app.include_router(webhooks_router)

    _assets_dir = _WEB_DIR / "assets"
    if _assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_assets_dir)), name="assets")

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon():
        ico = _WEB_DIR / "favicon.ico"
        if ico.exists():
            return FileResponse(ico)
        return PlainTextResponse("", status_code=204)

    @app.get("/", include_in_schema=False)
    async def landing_page():
        if _LANDING_HTML.exists():
            return FileResponse(_LANDING_HTML)
        if _WEB_INDEX.exists():
            return FileResponse(_WEB_INDEX)
        return {"message": "Sentinel API running", "docs": "/docs"}

    @app.get("/docs", include_in_schema=False)
    async def api_docs():
        if _DOCS_HTML.exists():
            return FileResponse(_DOCS_HTML)
        return {"message": "Docs not installed", "openapi": "/openapi.json"}

    @app.get("/ui", include_in_schema=False)
    async def ui_dashboard():
        if _WEB_INDEX.exists():
            return FileResponse(_WEB_INDEX)
        return {"message": "Dashboard not installed"}

    @app.get("/llms.txt", response_class=PlainTextResponse, include_in_schema=False)
    async def llms_txt(request: Request) -> str:
        return _render_llms_txt(_resolve_public_url(request))

    @app.get("/SKILL.md", response_class=PlainTextResponse, include_in_schema=False)
    async def skill_md(request: Request) -> str:
        return _render_skill_md(_resolve_public_url(request))

    return app


app = create_app()
