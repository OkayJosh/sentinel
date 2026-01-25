from __future__ import annotations

import json

from app.domain.models import Invariant, InvariantSet, Policy
from app.infrastructure.db import SessionLocal
from app.infrastructure.repositories.models import InvariantSetModel


class PolicyStore:
    def load(self, repo_id: str) -> Policy:
        with SessionLocal() as session:
            row = (
                session.query(InvariantSetModel)
                .filter(InvariantSetModel.repo_id == repo_id, InvariantSetModel.active.is_(True))
                .order_by(InvariantSetModel.version.desc())
                .first()
            )
            if row is None:
                raise FileNotFoundError(f"No policy found for repo {repo_id}")

            invariants = [
                Invariant(
                    invariant_id=item.get("id", ""),
                    invariant_type=item.get("type", ""),
                    summary=item.get("summary", ""),
                    paths=list(item.get("paths", [])),
                )
                for item in json.loads(row.invariants_json)
            ]
            invariant_set = InvariantSet(
                repo_id=row.repo_id,
                version=row.version,
                invariants=invariants,
            )
            llm_review = json.loads(row.llm_review_json) if row.llm_review_json else {}
            return Policy(
                repo_id=row.repo_id,
                version=row.version,
                invariant_set=invariant_set,
                llm_review=llm_review,
                source_path=None,
            )
