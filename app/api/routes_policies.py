from __future__ import annotations

from datetime import datetime
from typing import Any

import yaml
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse

from app.application.services.backtest_service import BacktestService
from app.domain.models import DraftStatus, Invariant, InvariantDraft
from app.infrastructure.policy_store import PolicyStore
from app.infrastructure.policy_sync import export_policy_yaml
from app.infrastructure.profiler import resolve_repo_path
from app.infrastructure.repo_sync import RepoSyncer
from app.infrastructure.repositories.feedback_repo import IncidentFeedbackRepository
from app.infrastructure.repositories.invariant_repo import InvariantRepository
from app.infrastructure.repositories.org_policy_repo import OrgPolicyRepository
from app.infrastructure.repositories.profile_repo import RepositoryProfileRepository
from app.infrastructure.security import SCOPE_ADMIN, SCOPE_READ, AuthPrincipal, require_scope
from app.schemas import (
    ApproveDraftRequest,
    BacktestRequest,
    CreateDraftRequest,
    CreateInvariantSetRequest,
    InvariantDraftItem,
    InvariantDraftResponse,
    OrgPolicyRequest,
    PolicySyncImportRequest,
    RecordFeedbackRequest,
    UpdateDraftRequest,
)

router = APIRouter(prefix="/policies", tags=["policies"])


def _to_invariant(item: InvariantDraftItem, source: str = "repo") -> Invariant:
    return Invariant(
        invariant_id=item.invariant_id,
        invariant_type=item.invariant_type,
        summary=item.summary,
        paths=list(item.paths),
        severity=item.severity,
        config=dict(item.config),
        fix_hint=item.fix_hint,
        docs_url=item.docs_url,
        source=source,
    )


def _to_draft_item(inv: Invariant) -> InvariantDraftItem:
    return InvariantDraftItem(
        invariant_id=inv.invariant_id,
        invariant_type=inv.invariant_type,
        summary=inv.summary,
        paths=list(inv.paths),
        severity=inv.severity,
        config=dict(inv.config),
        fix_hint=inv.fix_hint,
        docs_url=inv.docs_url,
    )


@router.get("/repositories/{repo_id:path}/active", dependencies=[Depends(require_scope(SCOPE_READ))])
async def get_active_policy(repo_id: str) -> dict[str, Any]:
    try:
        policy = PolicyStore().load(repo_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "repo_id": policy.repo_id,
        "version": policy.version,
        "org_policy_version": policy.org_policy_version,
        "source_path": policy.source_path,
        "llm_review": policy.llm_review,
        "invariants": [inv.model_dump() for inv in policy.invariant_set.invariants],
    }


@router.get("/repositories/{repo_id:path}/export-yaml", response_class=PlainTextResponse, dependencies=[Depends(require_scope(SCOPE_READ))])
async def export_policy(repo_id: str) -> str:
    try:
        policy = PolicyStore().load(repo_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return export_policy_yaml(list(policy.invariant_set.invariants), policy.llm_review)


@router.post("/repositories/{repo_id:path}/import-yaml")
async def import_policy(
    repo_id: str,
    request: PolicySyncImportRequest,
    principal: AuthPrincipal = Depends(require_scope(SCOPE_ADMIN)),
) -> dict[str, Any]:
    try:
        raw = yaml.safe_load(request.yaml_content)
    except yaml.YAMLError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise HTTPException(status_code=400, detail="Policy YAML must be a mapping")
    invariants: list[Invariant] = []
    for item in raw.get("invariants") or []:
        if not isinstance(item, dict):
            continue
        invariants.append(
            Invariant(
                invariant_id=str(item.get("id") or item.get("invariant_id") or ""),
                invariant_type=str(item.get("type") or item.get("invariant_type") or ""),
                summary=str(item.get("summary") or ""),
                paths=list(item.get("paths") or []),
                severity=str(item.get("severity") or "block"),
                config=dict(item.get("config") or {}),
                fix_hint=item.get("fix_hint"),
                docs_url=item.get("docs_url"),
                source="policy_yaml",
            )
        )
    repo = InvariantRepository()
    version = repo.next_set_version(repo_id)
    repo.save_active_set(
        repo_id,
        version,
        invariants,
        llm_review=dict(raw.get("llm_review") or {"enabled": False}),
        source_path=request.source_path,
        approved_by=request.approved_by or principal.subject,
    )
    return {"status": "imported", "version": version, "invariant_count": len(invariants)}


@router.get("/repositories/{repo_id:path}/drafts", response_model=list[InvariantDraftResponse], dependencies=[Depends(require_scope(SCOPE_READ))])
async def list_drafts(repo_id: str) -> list[InvariantDraftResponse]:
    drafts = InvariantRepository().list_drafts(repo_id)
    return [
        InvariantDraftResponse(
            draft_id=draft.draft_id,
            repo_id=draft.repo_id,
            profile_version=draft.profile_version,
            version=draft.version,
            status=draft.status.value,
            llm_summary=draft.llm_summary,
            llm_confidence=draft.llm_confidence,
            backtest_summary=draft.backtest_summary,
            invariants=[_to_draft_item(inv) for inv in draft.invariants],
            created_at=draft.created_at,
            updated_at=draft.updated_at,
        )
        for draft in drafts
    ]


@router.post("/repositories/{repo_id:path}/drafts/{draft_id}/backtest", dependencies=[Depends(require_scope(SCOPE_READ))])
async def backtest_draft(repo_id: str, draft_id: int, request: BacktestRequest) -> dict[str, Any]:
    repo = InvariantRepository()
    draft = repo.get_draft(draft_id)
    if draft is None or draft.repo_id != repo_id:
        raise HTTPException(status_code=404, detail="Draft not found")

    profile = RepositoryProfileRepository().get_latest(repo_id)
    facts = profile.facts if profile else {}

    historical = request.historical_prs
    if not historical:
        repo_root = resolve_repo_path(repo_id)
        if repo_root is not None and repo_root.exists():
            historical = RepoSyncer().list_recent_pr_diffs(repo_root, limit=request.limit)

    report = BacktestService().simulate(draft.invariants, historical, profile_facts=facts)
    repo.update_draft_backtest(draft_id, report)
    return report


@router.post("/repositories/{repo_id:path}/drafts/{draft_id}/approve")
async def approve_draft(
    repo_id: str,
    draft_id: int,
    request: ApproveDraftRequest,
    principal: AuthPrincipal = Depends(require_scope(SCOPE_ADMIN)),
) -> dict:
    if draft_id != request.draft_id:
        raise HTTPException(status_code=400, detail="Draft ID mismatch")
    repo = InvariantRepository()
    draft = repo.get_draft(draft_id)
    if draft is None or draft.repo_id != repo_id:
        raise HTTPException(status_code=404, detail="Draft not found")
    version = repo.next_set_version(repo_id)
    repo.save_active_set(
        repo_id,
        version,
        list(draft.invariants),
        llm_review=request.llm_review or {"enabled": True},
        approved_by=request.approved_by or principal.subject,
    )
    repo.update_draft_status(draft_id, status=DraftStatus.APPROVED)
    return {"status": "approved", "draft_id": draft_id, "active_version": version}


@router.post("/repositories/{repo_id:path}/drafts")
async def create_draft(
    repo_id: str,
    request: CreateDraftRequest,
    principal: AuthPrincipal = Depends(require_scope(SCOPE_ADMIN)),
) -> dict:
    repo = InvariantRepository()
    version = request.version or repo.next_draft_version(repo_id, request.profile_version)
    draft = InvariantDraft(
        draft_id="0",
        repo_id=repo_id,
        profile_version=request.profile_version,
        version=version,
        status=DraftStatus.DRAFT,
        invariants=[_to_invariant(item) for item in request.invariants],
        llm_summary=request.llm_summary,
        llm_confidence=request.llm_confidence,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    model = repo.create_draft(draft)
    return {"status": "created", "draft_id": model.id, "draft_version": version}


@router.post("/repositories/{repo_id:path}/invariant-sets")
async def create_invariant_set(
    repo_id: str,
    request: CreateInvariantSetRequest,
    principal: AuthPrincipal = Depends(require_scope(SCOPE_ADMIN)),
) -> dict:
    repo = InvariantRepository()
    version = request.version or repo.next_set_version(repo_id)
    repo.save_active_set(
        repo_id,
        version,
        [_to_invariant(item) for item in request.invariants],
        llm_review=request.llm_review or {"enabled": True},
        approved_by=request.approved_by or principal.subject,
    )
    return {"status": "created", "version": version}


@router.put("/repositories/{repo_id:path}/drafts/{draft_id}")
async def update_draft(
    repo_id: str,
    draft_id: int,
    request: UpdateDraftRequest,
    principal: AuthPrincipal = Depends(require_scope(SCOPE_ADMIN)),
) -> dict:
    repo = InvariantRepository()
    draft = repo.get_draft(draft_id)
    if draft is None or draft.repo_id != repo_id:
        raise HTTPException(status_code=404, detail="Draft not found")
    if draft.status != DraftStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Draft is not editable")
    updated = InvariantDraft(
        draft_id=draft.draft_id,
        repo_id=draft.repo_id,
        profile_version=draft.profile_version,
        version=draft.version,
        status=draft.status,
        invariants=[_to_invariant(item) for item in request.invariants],
        llm_summary=request.llm_summary or draft.llm_summary,
        llm_confidence=request.llm_confidence or draft.llm_confidence,
        created_at=draft.created_at,
        updated_at=draft.updated_at,
    )
    repo.update_draft(updated)
    return {"status": "updated", "draft_id": draft_id}


@router.post("/organizations/{org_id}/baseline")
async def set_org_baseline(
    org_id: str,
    request: OrgPolicyRequest,
    principal: AuthPrincipal = Depends(require_scope(SCOPE_ADMIN)),
) -> dict[str, Any]:
    saved = OrgPolicyRepository().save_active(
        org_id=org_id,
        floor_invariants=[_to_invariant(i, source="org_floor") for i in request.floor_invariants],
        default_invariants=[_to_invariant(i, source="org_default") for i in request.default_invariants],
        version=request.version,
    )
    return {
        "org_id": saved.org_id,
        "version": saved.version,
        "floor_count": len(saved.floor_invariants),
        "default_count": len(saved.default_invariants),
    }


@router.get("/organizations/{org_id}/baseline", dependencies=[Depends(require_scope(SCOPE_READ))])
async def get_org_baseline(org_id: str) -> dict[str, Any]:
    policy = OrgPolicyRepository().get_active(org_id)
    if policy is None:
        raise HTTPException(status_code=404, detail="No org baseline policy found")
    return policy.model_dump()


@router.post("/repositories/{repo_id:path}/feedback")
async def record_feedback(
    repo_id: str,
    request: RecordFeedbackRequest,
    principal: AuthPrincipal = Depends(require_scope(SCOPE_ADMIN)),
) -> dict[str, Any]:
    return IncidentFeedbackRepository().record(
        repo_id=repo_id,
        kind=request.kind,
        rule_id=request.rule_id,
        summary=request.summary,
        payload=request.payload,
    )


@router.get("/repositories/{repo_id:path}/feedback", dependencies=[Depends(require_scope(SCOPE_READ))])
async def list_feedback(repo_id: str, limit: int = 30) -> list[dict[str, Any]]:
    return IncidentFeedbackRepository().list_recent(repo_id, limit=limit)
