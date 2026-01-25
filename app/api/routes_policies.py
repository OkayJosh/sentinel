from __future__ import annotations

from fastapi import APIRouter, HTTPException

from datetime import datetime

from app.domain.models import DraftStatus, Invariant, InvariantDraft
from app.infrastructure.repositories.invariant_repo import InvariantRepository
from app.schemas import (
    ApproveDraftRequest,
    CreateDraftRequest,
    CreateInvariantSetRequest,
    InvariantDraftResponse,
    InvariantDraftItem,
    UpdateDraftRequest,
)

router = APIRouter(prefix="/policies", tags=["policies"])


def _repo() -> InvariantRepository:
    return InvariantRepository()


@router.get("/repositories/{repo_id:path}/drafts", response_model=list[InvariantDraftResponse])
async def list_drafts(repo_id: str) -> list[InvariantDraftResponse]:
    drafts = _repo().list_drafts(repo_id)
    return [
        InvariantDraftResponse(
            draft_id=draft.draft_id,
            repo_id=draft.repo_id,
            profile_version=draft.profile_version,
            version=draft.version,
            status=draft.status.value,
            llm_summary=draft.llm_summary,
            llm_confidence=draft.llm_confidence,
            invariants=[
                InvariantDraftItem(
                    invariant_id=inv.invariant_id,
                    invariant_type=inv.invariant_type,
                    summary=inv.summary,
                    paths=list(inv.paths),
                )
                for inv in draft.invariants
            ],
            created_at=draft.created_at,
            updated_at=draft.updated_at,
        )
        for draft in drafts
    ]


@router.post("/repositories/{repo_id:path}/drafts/{draft_id}/approve")
async def approve_draft(repo_id: str, draft_id: int, request: ApproveDraftRequest) -> dict:
    if draft_id != request.draft_id:
        raise HTTPException(status_code=400, detail="Draft ID mismatch")
    repo = _repo()
    draft = repo.get_draft(draft_id)
    if draft is None or draft.repo_id != repo_id:
        raise HTTPException(status_code=404, detail="Draft not found")
    repo.save_active_set(
        repo_id,
        draft.version,
        list(draft.invariants),
        llm_review=request.llm_review or {"enabled": True},
    )
    repo.update_draft_status(draft_id, status=DraftStatus.APPROVED)
    return {"status": "approved", "draft_id": draft_id}


@router.post("/repositories/{repo_id:path}/drafts")
async def create_draft(repo_id: str, request: CreateDraftRequest) -> dict:
    repo = _repo()
    version = request.version or repo.next_draft_version(repo_id, request.profile_version)
    draft = InvariantDraft(
        draft_id="0",
        repo_id=repo_id,
        profile_version=request.profile_version,
        version=version,
        status=DraftStatus.DRAFT,
        invariants=[
            Invariant(
                invariant_id=item.invariant_id,
                invariant_type=item.invariant_type,
                summary=item.summary,
                paths=item.paths,
            )
            for item in request.invariants
        ],
        llm_summary=request.llm_summary,
        llm_confidence=request.llm_confidence,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    repo.create_draft(draft)
    return {"status": "created", "draft_version": version}


@router.post("/repositories/{repo_id:path}/invariant-sets")
async def create_invariant_set(repo_id: str, request: CreateInvariantSetRequest) -> dict:
    repo = _repo()
    version = request.version or repo.next_set_version(repo_id)
    repo.save_active_set(
        repo_id,
        version,
        [
            Invariant(
                invariant_id=item.invariant_id,
                invariant_type=item.invariant_type,
                summary=item.summary,
                paths=item.paths,
            )
            for item in request.invariants
        ],
        llm_review=request.llm_review or {"enabled": True},
    )
    return {"status": "created", "version": version}


@router.put("/repositories/{repo_id:path}/drafts/{draft_id}")
async def update_draft(repo_id: str, draft_id: int, request: UpdateDraftRequest) -> dict:
    repo = _repo()
    draft = repo.get_draft(draft_id)
    if draft is None or draft.repo_id != repo_id:
        raise HTTPException(status_code=404, detail="Draft not found")
    if draft.status != DraftStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Draft is not editable")
    invariants = [
        Invariant(
            invariant_id=item.invariant_id,
            invariant_type=item.invariant_type,
            summary=item.summary,
            paths=item.paths,
        )
        for item in request.invariants
    ]
    updated = InvariantDraft(
        draft_id=draft.draft_id,
        repo_id=draft.repo_id,
        profile_version=draft.profile_version,
        version=draft.version,
        status=draft.status,
        invariants=invariants,
        llm_summary=request.llm_summary or draft.llm_summary,
        llm_confidence=request.llm_confidence or draft.llm_confidence,
        created_at=draft.created_at,
        updated_at=draft.updated_at,
    )
    repo.update_draft(updated)
    return {"status": "updated", "draft_id": draft_id}
