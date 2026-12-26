from __future__ import annotations

from datetime import datetime
from pathlib import Path

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app import config
from app.application.services.integration_service import IntegrationResult, format_remediation_comment
from app.application.services.llm_invariant_service import LLMInvariantService
from app.application.services.llm_review_service import LLMReviewService
from app.application.services.profiling_service import ProfilingService
from app.application.services.review_service import ReviewService
from app.domain.models import (
    ProfileStatus,
    RemediationItem,
    RepositoryProfile,
    ReviewDecision,
    ReviewDecisionStatus,
    RiskAssessment,
    RiskTier,
)
from app.domain.services.invariant_eval import InvariantEvaluationService
from app.domain.services.profile_validation import ProfileValidationService
from app.domain.services.review_decision import ReviewDecisionService
from app.infrastructure import db
from app.infrastructure.github_app import GitHubAppTokenProvider
from app.infrastructure.policy_store import PolicyStore
from app.infrastructure.repositories.comment_repo import ReviewCommentRepository
from app.infrastructure.repositories.invariant_repo import InvariantRepository
from app.infrastructure.repositories.job_repo import ProfileJobRepository
from app.infrastructure.repositories.profile_repo import RepositoryProfileRepository
from app.infrastructure.repositories.review_repo import PullRequestReviewRepository


def test_github_app_jwt_minting_and_fallback():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    pub = key.public_key()

    provider = GitHubAppTokenProvider(app_id="12345", private_key=pem, fallback_token="fb-tok")
    assert provider.is_app_configured() is True
    token = provider.mint_app_jwt(now_ts=1700000000)
    decoded = jwt.decode(token, pub, algorithms=["RS256"], options={"verify_exp": False})
    assert decoded["iss"] == "12345"
    assert decoded["iat"] == 1699999940
    assert decoded["exp"] == 1700000540
    live_decoded = jwt.decode(provider.mint_app_jwt(), pub, algorithms=["RS256"])
    assert live_decoded["iss"] == "12345"

    # Falls back cleanly when no installation_id or app credentials
    assert provider.get_token(installation_id=None) == "fb-tok"
    fallback_only = GitHubAppTokenProvider(app_id="", private_key="", fallback_token="static-tok")
    assert fallback_only.is_app_configured() is False
    assert fallback_only.get_token(installation_id=999) == "static-tok"


def test_format_remediation_comment():
    decision = ReviewDecision(
        status=ReviewDecisionStatus.BLOCK,
        reason_code="INVARIANT_VIOLATION",
        explanation="Blocking invariant violation(s): no-secrets.",
    )
    items = [
        RemediationItem(
            rule_id="no-secrets",
            rule_type="path_blocklist",
            severity="block",
            summary="No keys",
            offending_files=["prod.pem"],
            line_ranges=[],
            deterministic_fix_hint="Remove prod.pem and rotate.",
        )
    ]
    risk = RiskAssessment(tier=RiskTier.CRITICAL, score=85, required_approvals=2, auto_merge_eligible=False)
    md = format_remediation_comment("org/repo", 12, decision, items, risk)
    assert "### Sentinel PR Gate — `Block`" in md
    assert "`no-secrets`" in md
    assert "`prod.pem`" in md
    assert "Remove prod.pem and rotate." in md
    assert "critical" in md


def test_policy_yaml_auto_sync_and_block_remediation_comment(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "sync.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setenv("PROFILING_MODE", "stub")
    reloaded = config.load_settings()
    config.settings = reloaded
    db.settings = reloaded
    db.engine = db.create_engine(reloaded.database_url, future=True)
    db.SessionLocal.configure(bind=db.engine)
    db.init_db()

    repo_root = tmp_path / "myrepo"
    (repo_root / ".sentinel").mkdir(parents=True)
    policy_file = repo_root / ".sentinel" / "policy.yaml"
    policy_file.write_text(
        "version: 1\n"
        "invariants:\n"
        "  - id: no-pem\n"
        "    type: path_blocklist\n"
        "    summary: No private keys\n"
        "    severity: block\n"
        "    paths: ['*.pem']\n"
    )

    inv_repo = InvariantRepository()
    prof_svc = ProfilingService(
        job_repo=ProfileJobRepository(),
        profile_repo=RepositoryProfileRepository(),
        invariant_repo=inv_repo,
        llm_invariant_service=LLMInvariantService(),
    )
    # First sync creates v1
    assert prof_svc._maybe_sync_policy_yaml("org/myrepo", repo_root) is True
    assert inv_repo.get_active_set("org/myrepo").version == 1
    # Second sync with identical YAML is a no-op
    assert prof_svc._maybe_sync_policy_yaml("org/myrepo", repo_root) is False
    # Updating YAML bumps to v2
    policy_file.write_text(
        "version: 1\n"
        "invariants:\n"
        "  - id: no-pem\n"
        "    type: path_blocklist\n"
        "    summary: No private keys or env files\n"
        "    severity: block\n"
        "    paths: ['*.pem', '.env']\n"
    )
    assert prof_svc._maybe_sync_policy_yaml("org/myrepo", repo_root) is True
    assert inv_repo.get_active_set("org/myrepo").version == 2

    # Verify ReviewService posts deterministic remediation PR comment on BLOCK
    RepositoryProfileRepository().save(
        RepositoryProfile(
            repo_id="org/myrepo",
            profile_version="pv1",
            base_sha="base1",
            generated_at=datetime.utcnow(),
            status=ProfileStatus.PUBLISHED,
            facts={"mode": "filesystem"},
            facts_hash="h1",
        )
    )

    class FakeIntegration:
        def __init__(self):
            self.checks = []
            self.comments = []
        def publish_check_run(self, **kwargs):
            self.checks.append(kwargs)
            return IntegrationResult(status="published", error=None, external_id="chk-1")
        def publish_comment(self, **kwargs):
            self.comments.append(kwargs)
            return IntegrationResult(status="published", error=None, external_id="cmt-1")

    fake = FakeIntegration()
    rev_svc = ReviewService(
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
    res = rev_svc.review(
        repo_id="org/myrepo",
        pr_number=9,
        head_sha="h9",
        base_sha="base1",
        changed_files=[".env"],
        event_type="pull_request",
        github_check={"repo_full_name": "org/myrepo", "head_sha": "h9"},
    )
    assert res.decision.status == ReviewDecisionStatus.BLOCK
    assert len(fake.checks) == 1
    assert len(fake.comments) == 1
    assert "### Sentinel PR Gate — `Block`" in fake.comments[0]["body"]
    assert "no-pem" in fake.comments[0]["body"]
