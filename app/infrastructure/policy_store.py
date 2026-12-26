from __future__ import annotations

import json

from app.domain.models import Invariant, InvariantSet, Policy
from app.infrastructure.db import SessionLocal
from app.infrastructure.repositories.models import InvariantSetModel
from app.infrastructure.repositories.org_policy_repo import OrgPolicyRepository


class PolicyStore:
    def __init__(self, org_policy_repo: OrgPolicyRepository | None = None) -> None:
        self._org_policy_repo = org_policy_repo or OrgPolicyRepository()

    def load(self, repo_id: str) -> Policy:
        org_id = repo_id.split("/", 1)[0] if "/" in repo_id else None
        org_policy = self._org_policy_repo.get_active(org_id) if org_id else None

        with SessionLocal() as session:
            row = (
                session.query(InvariantSetModel)
                .filter(InvariantSetModel.repo_id == repo_id, InvariantSetModel.active.is_(True))
                .order_by(InvariantSetModel.version.desc())
                .first()
            )

        if row is None and org_policy is None:
            raise FileNotFoundError(f"No policy found for repo {repo_id}")

        repo_invariants: list[Invariant] = []
        version = 0
        llm_review: dict = {}
        source_path: str | None = None

        if row is not None:
            repo_invariants = [
                Invariant(
                    invariant_id=item.get("id", ""),
                    invariant_type=item.get("type", ""),
                    summary=item.get("summary", ""),
                    paths=list(item.get("paths") or []),
                    severity=item.get("severity") or "block",
                    config=dict(item.get("config") or {}),
                    fix_hint=item.get("fix_hint"),
                    docs_url=item.get("docs_url"),
                    source=item.get("source") or "repo",
                )
                for item in json.loads(row.invariants_json)
            ]
            version = row.version
            llm_review = json.loads(row.llm_review_json) if row.llm_review_json else {}
            source_path = row.source_path

        merged = self._merge_with_org(org_policy, repo_invariants)
        invariant_set = InvariantSet(
            repo_id=repo_id,
            version=version,
            invariants=merged,
        )
        return Policy(
            repo_id=repo_id,
            version=version,
            invariant_set=invariant_set,
            llm_review=llm_review,
            source_path=source_path or ("org_baseline" if row is None else None),
            org_policy_version=org_policy.version if org_policy else None,
        )

    @staticmethod
    def _merge_with_org(org_policy, repo_invariants: list[Invariant]) -> list[Invariant]:
        if org_policy is None:
            return repo_invariants
        repo_ids = {inv.invariant_id for inv in repo_invariants}
        floor_ids = {inv.invariant_id for inv in org_policy.floor_invariants}

        # Org floor invariants cannot be overridden by repo rules with the same ID
        result: list[Invariant] = list(org_policy.floor_invariants)
        # Org defaults apply unless overridden by repo rules with the same ID
        for default_inv in org_policy.default_invariants:
            if default_inv.invariant_id not in repo_ids and default_inv.invariant_id not in floor_ids:
                result.append(default_inv)
        # Repo rules apply unless shadowed by non-overridable org floor
        for repo_inv in repo_invariants:
            if repo_inv.invariant_id not in floor_ids:
                result.append(repo_inv)
        return result
