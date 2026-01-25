from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.domain.models import ProfileStatus, RepositoryProfile
from app.infrastructure.artifacts import ProfileArtifactStore
from app.infrastructure.profiler import compute_facts_hash, generate_profile
from app.infrastructure.repositories.job_repo import ProfileJobRepository
from app.infrastructure.repositories.profile_repo import RepositoryProfileRepository


@dataclass(frozen=True)
class ProfileJobResult:
    job_id: int
    status: str


class ProfilingService:
    def __init__(
        self,
        job_repo: ProfileJobRepository,
        profile_repo: RepositoryProfileRepository,
        artifact_store: ProfileArtifactStore,
    ) -> None:
        self._job_repo = job_repo
        self._profile_repo = profile_repo
        self._artifact_store = artifact_store

    def enqueue(self, repo_id: str, base_sha: str) -> ProfileJobResult:
        job = self._job_repo.enqueue(repo_id=repo_id, base_sha=base_sha)
        return ProfileJobResult(job_id=job.id, status=job.status)

    def process_next_job(self) -> bool:
        job = self._job_repo.fetch_next()
        if job is None:
            return False
        try:
            existing = self._profile_repo.get_by_base_sha(job.repo_id, job.base_sha)
            if existing is not None:
                self._job_repo.mark_succeeded(job.id)
                return True

            payload = generate_profile(job.repo_id, job.base_sha)
            facts_hash = compute_facts_hash(payload)
            profile_version = datetime.utcnow().isoformat() + "Z"
            artifact_uri = self._artifact_store.write_profile(job.repo_id, profile_version, payload)

            profile = RepositoryProfile(
                repo_id=job.repo_id,
                profile_version=profile_version,
                base_sha=job.base_sha,
                generated_at=datetime.utcnow(),
                status=ProfileStatus.PUBLISHED,
                artifact_uri=artifact_uri,
                facts_hash=facts_hash,
            )

            self._profile_repo.save(profile)
            self._job_repo.mark_succeeded(job.id)
            return True
        except Exception as exc:  # noqa: BLE001
            self._job_repo.mark_failed(job.id, str(exc))
            return False
