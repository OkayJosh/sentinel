from __future__ import annotations

from datetime import datetime, timedelta

from app.application.services.backtest_service import BacktestService
from app.domain.models import Invariant, ProfileStatus, RepositoryProfile, ReviewDecisionStatus
from app.domain.services.invariant_eval import InvariantEvaluationService
from app.domain.services.profile_validation import ProfileValidationService
from app.domain.services.provenance import detect_actor_provenance
from app.domain.services.review_decision import ReviewDecisionService
from app.domain.services.risk_scoring import RiskScoringService


def test_invariant_types_all_evaluate():
    svc = InvariantEvaluationService()
    profile_facts = {
        "test_map": {"app/billing.py": ["tests/test_billing.py"]},
        "import_graph": {"app/domain/service.py": ["app.infrastructure.db"]},
        "migration_dirs": ["alembic/versions"],
    }
    invariants = [
        Invariant(invariant_id="block-secrets", invariant_type="path_blocklist", summary="No env", paths=["*.env"]),
        Invariant(invariant_id="allow-app", invariant_type="path_allowlist", summary="Only app", paths=["app/*", "tests/*", "alembic/*"]),
        Invariant(invariant_id="co-test", invariant_type="co_change_required", summary="Billing needs test", paths=["app/billing.py"]),
        Invariant(
            invariant_id="domain-boundary",
            invariant_type="import_boundary",
            summary="No infra in domain",
            paths=["app/domain/*.py"],
            config={"forbid_imports": ["app.infrastructure"]},
        ),
        Invariant(
            invariant_id="diff-cap",
            invariant_type="diff_budget",
            summary="Keep PR small",
            config={"max_files": 2, "max_changed_lines": 5},
        ),
        Invariant(
            invariant_id="no-eval",
            invariant_type="forbidden_pattern",
            summary="No eval()",
            config={"patterns": [r"\beval\("]},
        ),
        Invariant(
            invariant_id="safe-migration",
            invariant_type="schema_migration_guard",
            summary="No drop table",
        ),
    ]
    diff = "\n".join([
        "+++ b/app/billing.py",
        "@@ -1,1 +1,4 @@",
        "+eval('1+1')",
        "+a=1",
        "+b=2",
        "+c=3",
        "+d=4",
        "+DROP TABLE users;",
        "+def upgrade(): pass",
    ])
    changed = ["prod.env", "README.md", "app/billing.py", "app/domain/service.py", "alembic/versions/001.py"]
    findings = svc.evaluate(changed, invariants, profile_facts, diff_text=diff)
    hit_ids = {f.invariant_id for f in findings}
    assert hit_ids == {
        "block-secrets",
        "allow-app",
        "co-test",
        "domain-boundary",
        "diff-cap",
        "no-eval",
        "safe-migration",
    }
    eval_finding = next(f for f in findings if f.invariant_id == "no-eval")
    assert eval_finding.line_ranges == ["app/billing.py:1"]
    assert eval_finding.fix_hint


def test_review_decision_severity_and_waiver():
    decision_svc = ReviewDecisionService()
    svc = InvariantEvaluationService()
    invs = [
        Invariant(invariant_id="warn-1", invariant_type="path_blocklist", summary="Warn", paths=["docs/*"], severity="warn"),
        Invariant(invariant_id="esc-1", invariant_type="path_blocklist", summary="Esc", paths=["auth/*"], severity="escalate"),
        Invariant(invariant_id="blk-1", invariant_type="path_blocklist", summary="Blk", paths=["keys/*"], severity="block"),
    ]
    assert decision_svc.decide(svc.evaluate(["docs/a.md"], invs, {})).status == ReviewDecisionStatus.APPROVE
    assert decision_svc.decide(svc.evaluate(["auth/a.py"], invs, {})).status == ReviewDecisionStatus.ESCALATE
    blocked = svc.evaluate(["keys/id.pem"], invs, {})
    assert decision_svc.decide(blocked).status == ReviewDecisionStatus.BLOCK
    assert decision_svc.decide(blocked, waived_rule_ids={"blk-1"}).status == ReviewDecisionStatus.APPROVE_WITH_WAIVER


def test_profile_validation_merge_base_and_drift():
    validator = ProfileValidationService(staleness_days=30, match_mode="merge_base", max_drift_files=2)
    profile = RepositoryProfile(
        repo_id="org/repo",
        profile_version="v1",
        base_sha="aaa",
        generated_at=datetime.utcnow(),
        status=ProfileStatus.PUBLISHED,
        facts={"structural_files": ["pyproject.toml"]},
        facts_hash="hash",
    )
    ok = validator.validate(
        "org/repo", "bbb", profile,
        is_ancestor_fn=lambda a, t: a == "aaa" and t == "bbb",
        drift_files_fn=lambda a, t: ["README.md"],
    )
    assert ok.profile_ref is not None
    assert ok.profile_ref.match_mode == "merge_base"
    assert ok.profile_ref.drift_files == 1

    struct_drift = validator.validate(
        "org/repo", "bbb", profile,
        is_ancestor_fn=lambda a, t: True,
        drift_files_fn=lambda a, t: ["pyproject.toml"],
    )
    assert struct_drift.profile_ref is None
    assert struct_drift.decision.reason_code == "PROFILE_STRUCTURAL_DRIFT"

    stale_profile = profile.model_copy(update={"generated_at": datetime.utcnow() - timedelta(days=40)})
    stale = validator.validate("org/repo", "aaa", stale_profile)
    assert stale.decision.status == ReviewDecisionStatus.FAIL_PROFILE_STALE


def test_risk_scoring_and_provenance():
    risk_svc = RiskScoringService()
    low = risk_svc.assess(["docs/guide.md"], [], {})
    assert low.tier.value == "low"
    assert low.auto_merge_eligible is True

    critical = risk_svc.assess(
        ["auth/login.py", "billing/charge.py"],
        [InvariantEvaluationService()._finding(
            Invariant(invariant_id="r1", invariant_type="path_blocklist", summary="x", paths=["auth/*"]),
            "x", ["auth/login.py"], default_hint="fix",
        )],
        {},
    )
    assert critical.tier.value == "critical"
    assert critical.auto_merge_eligible is False
    assert critical.required_approvals == 2

    prov_agent = detect_actor_provenance(branch_name="claude/fix-bug", actor_name="bot-user")
    assert prov_agent.actor_type == "agent"
    assert prov_agent.agent_name == "claude"
    prov_human = detect_actor_provenance(actor_name="joshua")
    assert prov_human.actor_type == "human"


def test_backtest_service():
    invs = [Invariant(invariant_id="no-env", invariant_type="path_blocklist", summary="No env", paths=["*.env"])]
    prs = [
        {"pr_number": 1, "changed_files": ["app/a.py"]},
        {"pr_number": 2, "changed_files": [".env"]},
    ]
    report = BacktestService().simulate(invs, prs)
    assert report["total_evaluated"] == 2
    assert report["would_block"] == 1
    assert report["block_rate"] == 0.5
    assert report["rule_hits"]["no-env"] == 1
