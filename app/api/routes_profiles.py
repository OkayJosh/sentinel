from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.application.services.profiling_service import ProfilingService
from app.infrastructure.artifacts import ProfileArtifactStore
from app.infrastructure.repositories.job_repo import ProfileJobRepository
from app.infrastructure.repositories.profile_repo import RepositoryProfileRepository
from app.schemas import ProfileGenerateRequest, ProfileGenerateResponse, ProfileMetadataResponse

router = APIRouter(prefix="/profiles", tags=["profiles"])


def _profiling_service() -> ProfilingService:
    return ProfilingService(
        job_repo=ProfileJobRepository(),
        profile_repo=RepositoryProfileRepository(),
        artifact_store=ProfileArtifactStore(),
    )


@router.post("/repositories/{repo_id:path}/generate", response_model=ProfileGenerateResponse)
async def generate_profile(repo_id: str, request: ProfileGenerateRequest) -> ProfileGenerateResponse:
    service = _profiling_service()
    result = service.enqueue(repo_id=repo_id, base_sha=request.base_sha)
    return ProfileGenerateResponse(job_id=result.job_id, status=result.status)


@router.get("/repositories/{repo_id:path}/latest", response_model=ProfileMetadataResponse)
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
        status=profile.status,
        artifact_uri=profile.artifact_uri,
    )
