from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import select, update

from app.domain.models import DraftStatus, Invariant, InvariantDraft, InvariantSet
from app.infrastructure.db import SessionLocal
from app.infrastructure.repositories.models import InvariantDraftModel, InvariantSetModel


def _serialize_invariant(inv: Invariant) -> dict:
    return {
        "id": inv.invariant_id,
        "type": inv.invariant_type,
        "summary": inv.summary,
        "paths": list(inv.paths),
        "severity": inv.severity,
        "config": dict(inv.config),
        "fix_hint": inv.fix_hint,
        "docs_url": inv.docs_url,
        "source": inv.source,
    }


def _deserialize_invariant(item: dict) -> Invariant:
    return Invariant(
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


class InvariantRepository:
    def next_set_version(self, repo_id: str) -> int:
        with SessionLocal() as session:
            row = (
                session.execute(
                    select(InvariantSetModel)
                    .where(InvariantSetModel.repo_id == repo_id)
                    .order_by(InvariantSetModel.version.desc())
                )
                .scalars()
                .first()
            )
            return 1 if row is None else row.version + 1

    def next_draft_version(self, repo_id: str, profile_version: str) -> int:
        with SessionLocal() as session:
            row = (
                session.execute(
                    select(InvariantDraftModel)
                    .where(InvariantDraftModel.repo_id == repo_id)
                    .where(InvariantDraftModel.profile_version == profile_version)
                    .order_by(InvariantDraftModel.version.desc())
                )
                .scalars()
                .first()
            )
            return 1 if row is None else row.version + 1

    def get_active_set(self, repo_id: str) -> InvariantSet | None:
        with SessionLocal() as session:
            row = (
                session.execute(
                    select(InvariantSetModel)
                    .where(InvariantSetModel.repo_id == repo_id)
                    .where(InvariantSetModel.active.is_(True))
                    .order_by(InvariantSetModel.version.desc())
                )
                .scalars()
                .first()
            )
            if row is None:
                return None
            invariants = [_deserialize_invariant(item) for item in json.loads(row.invariants_json)]
            return InvariantSet(repo_id=row.repo_id, version=row.version, invariants=invariants)

    def save_active_set(
        self,
        repo_id: str,
        version: int,
        invariants: list[Invariant],
        llm_review: dict | None = None,
        *,
        source_path: str | None = None,
        approved_by: str | None = None,
    ) -> InvariantSetModel:
        now = datetime.utcnow()
        with SessionLocal() as session:
            session.execute(
                update(InvariantSetModel)
                .where(InvariantSetModel.repo_id == repo_id)
                .values(active=False)
            )
            model = InvariantSetModel(
                repo_id=repo_id,
                version=version,
                active=True,
                invariants_json=json.dumps([_serialize_invariant(inv) for inv in invariants]),
                llm_review_json=json.dumps(llm_review or {}),
                source_path=source_path,
                approved_by=approved_by,
                approved_at=now if approved_by else None,
                created_at=now,
            )
            session.add(model)
            session.commit()
            session.refresh(model)
            return model

    def create_draft(self, draft: InvariantDraft) -> InvariantDraftModel:
        with SessionLocal() as session:
            model = InvariantDraftModel(
                repo_id=draft.repo_id,
                profile_version=draft.profile_version,
                version=draft.version,
                status=draft.status.value,
                invariants_json=json.dumps([_serialize_invariant(inv) for inv in draft.invariants]),
                llm_summary=draft.llm_summary,
                llm_confidence=draft.llm_confidence,
                backtest_json=json.dumps(draft.backtest_summary) if draft.backtest_summary else None,
                created_at=draft.created_at,
                updated_at=draft.updated_at,
            )
            session.add(model)
            session.commit()
            session.refresh(model)
            return model

    def list_drafts(self, repo_id: str) -> list[InvariantDraft]:
        with SessionLocal() as session:
            rows = (
                session.execute(
                    select(InvariantDraftModel)
                    .where(InvariantDraftModel.repo_id == repo_id)
                    .order_by(InvariantDraftModel.created_at.desc())
                )
                .scalars()
                .all()
            )
            return [self._row_to_draft(row) for row in rows]

    def get_draft(self, draft_id: int) -> InvariantDraft | None:
        with SessionLocal() as session:
            row = session.get(InvariantDraftModel, draft_id)
            if row is None:
                return None
            return self._row_to_draft(row)

    def update_draft_status(self, draft_id: int, status: DraftStatus) -> None:
        with SessionLocal() as session:
            row = session.get(InvariantDraftModel, draft_id)
            if row is None:
                return
            row.status = status.value
            row.updated_at = datetime.utcnow()
            session.commit()

    def update_draft_backtest(self, draft_id: int, backtest_summary: dict) -> None:
        with SessionLocal() as session:
            row = session.get(InvariantDraftModel, draft_id)
            if row is None:
                return
            row.backtest_json = json.dumps(backtest_summary)
            row.updated_at = datetime.utcnow()
            session.commit()

    def update_draft(self, draft: InvariantDraft) -> None:
        with SessionLocal() as session:
            row = session.get(InvariantDraftModel, int(draft.draft_id))
            if row is None:
                return
            row.invariants_json = json.dumps([_serialize_invariant(inv) for inv in draft.invariants])
            row.llm_summary = draft.llm_summary
            row.llm_confidence = draft.llm_confidence
            row.updated_at = datetime.utcnow()
            session.commit()

    @staticmethod
    def _row_to_draft(row: InvariantDraftModel) -> InvariantDraft:
        invariants = [_deserialize_invariant(item) for item in json.loads(row.invariants_json)]
        backtest = json.loads(row.backtest_json) if getattr(row, "backtest_json", None) else None
        return InvariantDraft(
            draft_id=str(row.id),
            repo_id=row.repo_id,
            profile_version=row.profile_version,
            version=row.version,
            status=DraftStatus(row.status),
            invariants=invariants,
            llm_summary=row.llm_summary,
            llm_confidence=row.llm_confidence,
            backtest_summary=backtest,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
