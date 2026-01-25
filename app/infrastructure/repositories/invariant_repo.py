from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import select, update

from app.domain.models import DraftStatus, Invariant, InvariantDraft, InvariantSet
from app.infrastructure.db import SessionLocal
from app.infrastructure.repositories.models import InvariantDraftModel, InvariantSetModel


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
            if row is None:
                return 1
            return row.version + 1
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
            if row is None:
                return 1
            return row.version + 1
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
            invariants = [
                Invariant(
                    invariant_id=item.get("id", ""),
                    invariant_type=item.get("type", ""),
                    summary=item.get("summary", ""),
                    paths=item.get("paths", []),
                )
                for item in json.loads(row.invariants_json)
            ]
            return InvariantSet(repo_id=row.repo_id, version=row.version, invariants=invariants)

    def save_active_set(
        self,
        repo_id: str,
        version: int,
        invariants: list[Invariant],
        llm_review: dict | None = None,
    ) -> InvariantSetModel:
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
                invariants_json=json.dumps([
                    {
                        "id": inv.invariant_id,
                        "type": inv.invariant_type,
                        "summary": inv.summary,
                        "paths": list(inv.paths),
                    }
                    for inv in invariants
                ]),
                llm_review_json=json.dumps(llm_review or {}),
                created_at=datetime.utcnow(),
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
                invariants_json=json.dumps([
                    {
                        "id": inv.invariant_id,
                        "type": inv.invariant_type,
                        "summary": inv.summary,
                        "paths": list(inv.paths),
                    }
                    for inv in draft.invariants
                ]),
                llm_summary=draft.llm_summary,
                llm_confidence=draft.llm_confidence,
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
            drafts = []
            for row in rows:
                invariants = [
                    Invariant(
                        invariant_id=item.get("id", ""),
                        invariant_type=item.get("type", ""),
                        summary=item.get("summary", ""),
                        paths=item.get("paths", []),
                    )
                    for item in json.loads(row.invariants_json)
                ]
                drafts.append(
                    InvariantDraft(
                        draft_id=str(row.id),
                        repo_id=row.repo_id,
                        profile_version=row.profile_version,
                        version=row.version,
                        status=DraftStatus(row.status),
                        invariants=invariants,
                        llm_summary=row.llm_summary,
                        llm_confidence=row.llm_confidence,
                        created_at=row.created_at,
                        updated_at=row.updated_at,
                    )
                )
            return drafts

    def get_draft(self, draft_id: int) -> InvariantDraft | None:
        with SessionLocal() as session:
            row = session.get(InvariantDraftModel, draft_id)
            if row is None:
                return None
            invariants = [
                Invariant(
                    invariant_id=item.get("id", ""),
                    invariant_type=item.get("type", ""),
                    summary=item.get("summary", ""),
                    paths=item.get("paths", []),
                )
                for item in json.loads(row.invariants_json)
            ]
            return InvariantDraft(
                draft_id=str(row.id),
                repo_id=row.repo_id,
                profile_version=row.profile_version,
                version=row.version,
                status=DraftStatus(row.status),
                invariants=invariants,
                llm_summary=row.llm_summary,
                llm_confidence=row.llm_confidence,
                created_at=row.created_at,
                updated_at=row.updated_at,
            )

    def update_draft_status(self, draft_id: int, status: DraftStatus) -> None:
        with SessionLocal() as session:
            row = session.get(InvariantDraftModel, draft_id)
            if row is None:
                return
            row.status = status.value
            row.updated_at = datetime.utcnow()
            session.commit()

    def update_draft(self, draft: InvariantDraft) -> None:
        with SessionLocal() as session:
            row = session.get(InvariantDraftModel, int(draft.draft_id))
            if row is None:
                return
            row.invariants_json = json.dumps([
                {
                    "id": inv.invariant_id,
                    "type": inv.invariant_type,
                    "summary": inv.summary,
                    "paths": list(inv.paths),
                }
                for inv in draft.invariants
            ])
            row.llm_summary = draft.llm_summary
            row.llm_confidence = draft.llm_confidence
            row.updated_at = datetime.utcnow()
            session.commit()
