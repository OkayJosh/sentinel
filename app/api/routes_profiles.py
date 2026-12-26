from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.application.services.llm_invariant_service import LLMInvariantService
from app.application.services.profiling_service import ProfilingService
from app.config import settings
from app.infrastructure.repo_sync import RepoSyncer
from app.infrastructure.repositories.invariant_repo import InvariantRepository
from app.infrastructure.repositories.job_repo import ProfileJobRepository
from app.infrastructure.repositories.profile_repo import RepositoryProfileRepository
from app.infrastructure.repositories.repo_repo import RepositoryConfigRepository
from app.infrastructure.security import SCOPE_ADMIN, SCOPE_READ, AuthPrincipal, require_scope
from app.schemas import (
    ProfileGenerateRequest,
    ProfileGenerateResponse,
    ProfileMetadataResponse,
    RepositoryOnboardRequest,
)

router = APIRouter(prefix="/profiles", tags=["profiles"])


def _profiling_service() -> ProfilingService:
    return ProfilingService(
        job_repo=ProfileJobRepository(),
        profile_repo=RepositoryProfileRepository(),
        invariant_repo=InvariantRepository(),
        llm_invariant_service=LLMInvariantService(),
        repo_syncer=RepoSyncer() if settings.profiling_mode == "filesystem" else None,
    )


@router.get("/repositories", dependencies=[Depends(require_scope(SCOPE_READ))])
async def list_repositories() -> list[dict]:
    repos = RepositoryConfigRepository().list_all()
    return [repo.model_dump() for repo in repos]


@router.post("/repositories/{repo_id:path}/generate", response_model=ProfileGenerateResponse)
async def generate_profile(
    repo_id: str,
    request: ProfileGenerateRequest,
    principal: AuthPrincipal = Depends(require_scope(SCOPE_ADMIN)),
) -> ProfileGenerateResponse:
    service = _profiling_service()
    result = service.enqueue(repo_id=repo_id, base_sha=request.base_sha)
    return ProfileGenerateResponse(job_id=result.job_id, status=result.status)


@router.post("/repositories/{repo_id:path}/onboard", response_model=ProfileGenerateResponse)
async def onboard_repository(
    repo_id: str,
    request: RepositoryOnboardRequest,
    principal: AuthPrincipal = Depends(require_scope(SCOPE_ADMIN)),
) -> ProfileGenerateResponse:
    repo_repo = RepositoryConfigRepository()
    repo_repo.upsert(
        repo_id=repo_id,
        remote_url=request.remote_url,
        org_id=request.org_id,
        default_branch=request.default_branch,
        policy_yaml_path=request.policy_yaml_path,
    )
    service = _profiling_service()
    result = service.enqueue(repo_id=repo_id, base_sha=request.base_sha)
    return ProfileGenerateResponse(job_id=result.job_id, status=result.status)


@router.get("/repositories/{repo_id:path}/latest", response_model=ProfileMetadataResponse, dependencies=[Depends(require_scope(SCOPE_READ))])
async def get_latest_profile(repo_id: str) -> ProfileMetadataResponse:
    repo = RepositoryProfileRepository()
    profile = repo.get_latest(repo_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="No published profile found")
    return ProfileMetadataResponse(
        repo_id=profile.repo_id,
        profile_version=profile.profile_version,
        base_sha=profile.base_sha,
        generated_at=profile.generated_at,
        status=profile.status.value if hasattr(profile.status, "value") else str(profile.status),
        facts_hash=profile.facts_hash,
        facts=profile.facts,
    )
