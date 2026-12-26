from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import select, update

from app.domain.models import Invariant, OrgBaselinePolicy
from app.infrastructure.db import SessionLocal
from app.infrastructure.repositories.models import OrgPolicyModel


class OrgPolicyRepository:
    def next_version(self, org_id: str) -> int:
        with SessionLocal() as session:
            row = (
                session.execute(
                    select(OrgPolicyModel)
                    .where(OrgPolicyModel.org_id == org_id)
                    .order_by(OrgPolicyModel.version.desc())
                )
                .scalars()
                .first()
            )
            return 1 if row is None else row.version + 1

    def get_active(self, org_id: str) -> OrgBaselinePolicy | None:
        with SessionLocal() as session:
            row = (
                session.execute(
                    select(OrgPolicyModel)
                    .where(OrgPolicyModel.org_id == org_id)
                    .where(OrgPolicyModel.active.is_(True))
                    .order_by(OrgPolicyModel.version.desc())
                )
                .scalars()
                .first()
            )
            if row is None:
                return None
            return self._to_domain(row)

    def save_active(
        self,
        org_id: str,
        floor_invariants: list[Invariant],
        default_invariants: list[Invariant],
        version: int | None = None,
    ) -> OrgBaselinePolicy:
        ver = version or self.next_version(org_id)
        with SessionLocal() as session:
            session.execute(
                update(OrgPolicyModel).where(OrgPolicyModel.org_id == org_id).values(active=False)
            )
            model = OrgPolicyModel(
                org_id=org_id,
                version=ver,
                active=True,
                floor_invariants_json=json.dumps([self._inv_to_dict(inv, "org_floor") for inv in floor_invariants]),
                default_invariants_json=json.dumps([self._inv_to_dict(inv, "org_default") for inv in default_invariants]),
                created_at=datetime.utcnow(),
            )
            session.add(model)
            session.commit()
            session.refresh(model)
            return self._to_domain(model)

    @staticmethod
    def _inv_to_dict(inv: Invariant, source: str) -> dict:
        return {
            "id": inv.invariant_id,
            "type": inv.invariant_type,
            "summary": inv.summary,
            "paths": list(inv.paths),
            "severity": inv.severity,
            "config": dict(inv.config),
            "fix_hint": inv.fix_hint,
            "docs_url": inv.docs_url,
            "source": source,
        }

    @staticmethod
    def _dict_to_inv(item: dict, default_source: str) -> Invariant:
        return Invariant(
            invariant_id=item.get("id", ""),
            invariant_type=item.get("type", ""),
            summary=item.get("summary", ""),
            paths=list(item.get("paths") or []),
            severity=item.get("severity") or "block",
            config=dict(item.get("config") or {}),
            fix_hint=item.get("fix_hint"),
            docs_url=item.get("docs_url"),
            source=item.get("source") or default_source,
        )

    def _to_domain(self, row: OrgPolicyModel) -> OrgBaselinePolicy:
        floor_items = json.loads(row.floor_invariants_json or "[]")
        default_items = json.loads(row.default_invariants_json or "[]")
        return OrgBaselinePolicy(
            org_id=row.org_id,
            version=row.version,
            floor_invariants=[self._dict_to_inv(i, "org_floor") for i in floor_items],
            default_invariants=[self._dict_to_inv(i, "org_default") for i in default_items],
            created_at=row.created_at,
        )
