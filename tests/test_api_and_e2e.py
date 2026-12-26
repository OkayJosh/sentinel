from __future__ import annotations

import hashlib
import hmac
import importlib
import json
import subprocess
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

from app import config
from app.domain.models import ProfileStatus, RepositoryProfile
from app.infrastructure import db
from app.infrastructure.google_llm import extract_json_object
from app.infrastructure.observability import metrics
from app.infrastructure.policy_sync import export_policy_yaml, load_policy_yaml
from app.infrastructure.profiler import generate_profile
from app.infrastructure.repositories.job_repo import ProfileJobRepository
from app.infrastructure.repositories.profile_repo import RepositoryProfileRepository
from app.infrastructure.security import sanitize_error_text


def _setup_isolated_app(tmp_path: Path, monkeypatch, *, auth_required: bool = False):
    db_path = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setenv("PROFILING_MODE", "filesystem")
    monkeypatch.setenv("REPO_ROOT", str(tmp_path / "repos"))
    monkeypatch.setenv("SENTINEL_AUTH_REQUIRED", "true" if auth_required else "false")
    if auth_required:
        monkeypatch.setenv("SENTINEL_ADMIN_API_KEYS", "adm-secret")
        monkeypatch.setenv("SENTINEL_REVIEW_API_KEYS", "rev-secret")
        monkeypatch.setenv("SENTINEL_READ_API_KEYS", "read-secret")
    else:
        monkeypatch.delenv("SENTINEL_ADMIN_API_KEYS", raising=False)
        monkeypatch.delenv("SENTINEL_REVIEW_API_KEYS", raising=False)
        monkeypatch.delenv("SENTINEL_READ_API_KEYS", raising=False)
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "whsec-test")

    reloaded = config.load_settings()
    config.settings = reloaded
    from app.infrastructure import security, github_app
    security.settings = reloaded
    github_app.settings = reloaded
    db.settings = reloaded
    db.engine = db.create_engine(reloaded.database_url, future=True)
    db.SessionLocal.configure(bind=db.engine)
    db.init_db()
    metrics.reset()

    from app import main as app_main
    importlib.reload(app_main)
    return TestClient(app_main.app)


def test_full_api_flow_org_policy_waiver_backtest_and_metrics(tmp_path: Path, monkeypatch):
    with _setup_isolated_app(tmp_path, monkeypatch) as client:
        # Health, Landing, Agent docs & UI
        assert client.get("/healthz").json() == {"status": "ok"}
        assert "Don't just trust" in client.get("/").text
        assert "What the PR Gate API does" in client.get("/docs").text
        assert "Sentinel" in client.get("/ui").text
        assert "dry_run_pr_check" in client.get("/llms.txt").text
        assert "SKILL.md" in client.get("/SKILL.md").text
        # Forwarded headers dynamically set public URL in deployed environments
        fwd = {"X-Forwarded-Proto": "https", "X-Forwarded-Host": "sentinel.example.com"}
        assert "https://sentinel.example.com/SKILL.md" in client.get("/llms.txt", headers=fwd).text
        assert '"SENTINEL_URL": "https://sentinel.example.com"' in client.get("/SKILL.md", headers=fwd).text

        # Seed profile
        RepositoryProfileRepository().save(
            RepositoryProfile(
                repo_id="acme/api",
                profile_version="pv1",
                base_sha="base1",
                generated_at=datetime.utcnow(),
                status=ProfileStatus.PUBLISHED,
                facts={"mode": "filesystem", "test_map": {}, "import_graph": {}},
                facts_hash="h1",
            )
        )

        # Org baseline floor rule cannot be overridden by repo policy
        r_org = client.post("/policies/organizations/acme/baseline", json={
            "floor_invariants": [{
                "invariant_id": "org-no-secret",
                "invariant_type": "path_blocklist",
                "summary": "Never commit secrets",
                "paths": ["*.pem"],
                "severity": "block",
            }],
        })
        assert r_org.status_code == 200

        # Draft -> backtest -> approve
        r_draft = client.post("/policies/repositories/acme/api/drafts", json={
            "profile_version": "pv1",
            "invariants": [{
                "invariant_id": "no-env",
                "invariant_type": "path_blocklist",
                "summary": "Do not edit .env",
                "paths": [".env"],
                "severity": "block",
            }],
        })
        draft_id = r_draft.json()["draft_id"]
        r_bt = client.post(f"/policies/repositories/acme/api/drafts/{draft_id}/backtest", json={
            "historical_prs": [{"pr_number": 1, "changed_files": [".env"]}, {"pr_number": 2, "changed_files": ["a.py"]}],
        })
        assert r_bt.json()["would_block"] == 1
        r_app = client.post(f"/policies/repositories/acme/api/drafts/{draft_id}/approve", json={"draft_id": draft_id})
        assert r_app.status_code == 200

        # Review blocked by org floor rule with structured remediation
        r_rev = client.post("/reviews/pull-requests", json={
            "repo_id": "acme/api",
            "pr_number": 7,
            "head_sha": "h7",
            "base_sha": "base1",
            "changed_files": ["server.pem"],
            "branch_name": "claude/rotate-key",
        })
        body = r_rev.json()
        assert body["blocking"] is True
        assert body["decision"]["status"] == "Block"
        assert body["provenance"]["actor_type"] == "agent"
        assert body["provenance"]["agent_name"] == "claude"
        assert body["remediation"][0]["rule_id"] == "org-no-secret"
        assert body["remediation"][0]["deterministic_fix_hint"]

        # Create time-bound waiver -> re-review approves with waiver
        r_ov = client.post("/reviews/overrides", json={
            "repo_id": "acme/api",
            "pr_number": 7,
            "head_sha": "h7",
            "rule_id": "org-no-secret",
            "approver": "tech-lead",
            "reason": "Emergency cert rotation",
            "expires_in_hours": 12,
        })
        assert r_ov.status_code == 200

        r_rev2 = client.post("/reviews/pull-requests", json={
            "repo_id": "acme/api",
            "pr_number": 7,
            "head_sha": "h7",
            "base_sha": "base1",
            "changed_files": ["server.pem"],
            "branch_name": "claude/rotate-key",
        })
        assert r_rev2.json()["decision"]["status"] == "ApproveWithWaiver"
        assert r_rev2.json()["blocking"] is False

        # Export & import YAML round-trip
        yaml_text = client.get("/policies/repositories/acme/api/export-yaml").text
        assert "no-env" in yaml_text
        r_imp = client.post("/policies/repositories/acme/api/import-yaml", json={"yaml_content": yaml_text})
        assert r_imp.status_code == 200

        # Policy version changed -> old review is NOT blindly reused
        r_rev3 = client.post("/reviews/pull-requests", json={
            "repo_id": "acme/api",
            "pr_number": 8,
            "head_sha": "h8",
            "base_sha": "base1",
            "changed_files": ["README.md"],
        })
        assert r_rev3.json()["reused"] is False
        assert r_rev3.json()["decision"]["status"] == "Approve"

        # Telemetry & metrics
        tel = client.get("/reviews/telemetry?repo_id=acme/api").json()
        assert tel["total_reviews"] == 3
        assert "claude" in tel["by_actor"]
        assert "sentinel_reviews_total" in client.get("/metrics").text


def test_auth_rbac_and_webhook_hmac(tmp_path: Path, monkeypatch):
    with _setup_isolated_app(tmp_path, monkeypatch, auth_required=True) as client:
        # Unauthenticated blocked
        assert client.post("/profiles/repositories/a/b/generate", json={"base_sha": "abc"}).status_code == 401
        # Review key cannot approve policy
        assert client.post(
            "/policies/repositories/a/b/invariant-sets",
            headers={"Authorization": "Bearer rev-secret"},
            json={"invariants": []},
        ).status_code == 403
        # Admin key allowed
        assert client.post(
            "/policies/repositories/a/b/invariant-sets",
            headers={"Authorization": "Bearer adm-secret"},
            json={"invariants": []},
        ).status_code == 200

        # Webhook HMAC check
        payload = json.dumps({"zen": "keep it deterministic"}).encode("utf-8")
        assert client.post(
            "/webhooks/github",
            content=payload,
            headers={"X-GitHub-Event": "ping", "X-Hub-Signature-256": "sha256=bad"},
        ).status_code == 401
        sig = "sha256=" + hmac.new(b"whsec-test", payload, hashlib.sha256).hexdigest()
        res = client.post(
            "/webhooks/github",
            content=payload,
            headers={"X-GitHub-Event": "ping", "X-Hub-Signature-256": sig},
        )
        assert res.status_code == 200
        assert res.json() == {"status": "pong"}


def test_profiler_ast_and_worker_retry_dead_letter(tmp_path: Path, monkeypatch):
    repo_dir = tmp_path / "sample_repo"
    (repo_dir / "app" / "domain").mkdir(parents=True)
    (repo_dir / "tests").mkdir(parents=True)
    (repo_dir / ".github" / "workflows").mkdir(parents=True)
    (repo_dir / "app" / "domain" / "billing.py").write_text("from fastapi import APIRouter\nimport os\nrouter = APIRouter()\n@router.get('/bill')\ndef bill(): pass\n")
    (repo_dir / "tests" / "test_billing.py").write_text("def test_ok(): pass\n")
    (repo_dir / "CODEOWNERS").write_text("*.py @team-core\n")
    (repo_dir / "pyproject.toml").write_text("[project]\nname='sample'\n")
    (repo_dir / ".github" / "workflows" / "ci.yml").write_text("name: ci\n")

    facts = generate_profile("org/sample", "sha1", repo_root_override=repo_dir)["facts"]
    assert "pyproject.toml" in facts["manifests"]
    assert facts["codeowners"][0]["owners"] == ["@team-core"]
    assert facts["test_map"]["app/domain/billing.py"] == ["tests/test_billing.py"]
    assert "fastapi" in facts["import_graph"]["app/domain/billing.py"]
    assert facts["api_routes"][0]["path"] == "/bill"

    # Worker job retry -> dead_letter
    with _setup_isolated_app(tmp_path, monkeypatch):
        jrepo = ProfileJobRepository()
        job = jrepo.enqueue("org/sample", "sha1", max_attempts=2)
        fetched = jrepo.fetch_next(worker_id="w1")
        assert fetched.id == job.id
        status1 = jrepo.mark_failed(job.id, "boom", backoff_seconds=0)
        assert status1 == "queued"
        fetched2 = jrepo.fetch_next(worker_id="w2")
        assert fetched2 is not None and fetched2.attempts == 2
        status2 = jrepo.mark_failed(job.id, "boom2", backoff_seconds=0)
        assert status2 == "dead_letter"

    # Helpers: fenced JSON parsing & secret redaction
    assert extract_json_object('```json\n{"invariants": []}\n```') == {"invariants": []}
    assert "ghp_" not in sanitize_error_text("err token ghp_1234567890abcdef") or "***" in sanitize_error_text("err token ghp_1234567890abcdef")


def test_policy_yaml_and_early_check_run_publishing(tmp_path: Path, monkeypatch):
    from app.application.services.integration_service import IntegrationResult
    from app.application.services.review_service import ReviewService
    from app.application.services.llm_review_service import LLMReviewService
    from app.domain.services.invariant_eval import InvariantEvaluationService
    from app.domain.services.profile_validation import ProfileValidationService
    from app.domain.services.review_decision import ReviewDecisionService
    from app.infrastructure.policy_store import PolicyStore
    from app.infrastructure.repositories.comment_repo import ReviewCommentRepository
    from app.infrastructure.repositories.review_repo import PullRequestReviewRepository

    class FakeIntegration:
        def __init__(self):
            self.checks = []
        def publish_check_run(self, **kwargs):
            self.checks.append(kwargs)
            return IntegrationResult(status="published", error=None, external_id="chk-1")
        def publish_comment(self, **kwargs):
            return IntegrationResult(status="published", error=None, external_id="cmt-1")

    with _setup_isolated_app(tmp_path, monkeypatch):
        fake = FakeIntegration()
        svc = ReviewService(
            profile_repo=RepositoryProfileRepository(),
            review_repo=PullRequestReviewRepository(),
            profile_validation=ProfileValidationService(30),
            invariant_eval=InvariantEvaluationService(),
            decision_service=ReviewDecisionService(),
            policy_store=PolicyStore(),
            llm_review_service=LLMReviewService(),
            integration_service=fake,
            comment_repo=ReviewCommentRepository(),
        )
        res = svc.review(
            repo_id="org/missing",
            pr_number=1,
            head_sha="h1",
            base_sha="b1",
            changed_files=["a.py"],
            event_type="pull_request",
            github_check={"repo_full_name": "org/missing", "head_sha": "h1"},
        )
        assert res.blocking is True
        assert res.decision.status.value == "FailProfileMissing"
        assert len(fake.checks) == 1  # Check run published on early block!

    # Policy YAML export/import
    from app.domain.models import Invariant
    yml = export_policy_yaml([Invariant(invariant_id="r1", invariant_type="path_blocklist", summary="s", paths=["*.key"])])
    p = tmp_path / "policy.yaml"
    p.write_text(yml)
    loaded = load_policy_yaml(p)
    assert loaded["invariants"][0].invariant_id == "r1"
