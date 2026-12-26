from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy import select

from app.infrastructure.db import SessionLocal
from app.infrastructure.repositories.models import IncidentFeedbackModel


class IncidentFeedbackRepository:
    def record(
        self,
        *,
        repo_id: str,
        kind: str,
        summary: str,
        rule_id: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with SessionLocal() as session:
            model = IncidentFeedbackModel(
                repo_id=repo_id,
                kind=kind,
                rule_id=rule_id,
                summary=summary,
                payload_json=json.dumps(payload or {}),
                created_at=datetime.utcnow(),
            )
            session.add(model)
            session.commit()
            session.refresh(model)
            return {
                "id": model.id,
                "repo_id": model.repo_id,
                "kind": model.kind,
                "rule_id": model.rule_id,
                "summary": model.summary,
                "payload": payload or {},
                "created_at": model.created_at.isoformat(),
            }

    def list_recent(self, repo_id: str, limit: int = 30) -> list[dict[str, Any]]:
        with SessionLocal() as session:
            rows = (
                session.execute(
                    select(IncidentFeedbackModel)
                    .where(IncidentFeedbackModel.repo_id == repo_id)
                    .order_by(IncidentFeedbackModel.created_at.desc())
                    .limit(limit)
                )
                .scalars()
                .all()
            )
            return [
                {
                    "id": row.id,
                    "repo_id": row.repo_id,
                    "kind": row.kind,
                    "rule_id": row.rule_id,
                    "summary": row.summary,
                    "payload": json.loads(row.payload_json or "{}"),
                    "created_at": row.created_at.isoformat(),
                }
                for row in rows
            ]
