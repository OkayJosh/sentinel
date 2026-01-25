from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.application.services.llm_invariant_service import LLMInvariantService
from app.config import settings
from app.domain.models import DraftStatus, InvariantDraft, ProfileStatus, RepositoryProfile
from app.infrastructure.profiler import compute_facts_hash, generate_profile, resolve_repo_path
from app.infrastructure.repo_sync import RepoSyncer
from app.infrastructure.repositories.invariant_repo import InvariantRepository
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
        invariant_repo: InvariantRepository,
        llm_invariant_service: LLMInvariantService,
        repo_syncer: RepoSyncer | None = None,
    ) -> None:
        self._job_repo = job_repo
        self._profile_repo = profile_repo
        self._invariant_repo = invariant_repo
        self._llm_invariant_service = llm_invariant_service
        self._repo_syncer = repo_syncer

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

            if settings.profiling_mode == "filesystem" and self._repo_syncer:
                self._repo_syncer.ensure_repo(job.repo_id)

            payload = generate_profile(job.repo_id, job.base_sha)
            facts_hash = compute_facts_hash(payload)
            profile_version = datetime.utcnow().isoformat() + "Z"
            facts = payload.get("facts", {})

            profile = RepositoryProfile(
                repo_id=job.repo_id,
                profile_version=profile_version,
                base_sha=job.base_sha,
                generated_at=datetime.utcnow(),
                status=ProfileStatus.PUBLISHED,
                facts=facts,
                facts_hash=facts_hash,
            )

            self._profile_repo.save(profile)

            repo_root = resolve_repo_path(job.repo_id)
            proposal = self._llm_invariant_service.propose(
                facts,
                repo_id=job.repo_id,
                repo_root=repo_root,
            )
            if proposal.used_llm:
                next_version = self._invariant_repo.next_draft_version(job.repo_id, profile_version)
                draft = InvariantDraft(
                    draft_id="0",
                    repo_id=job.repo_id,
                    profile_version=profile_version,
                    version=next_version,
                    status=DraftStatus.DRAFT,
                    invariants=proposal.invariants,
                    llm_summary=proposal.summary,
                    llm_confidence=proposal.confidence,
                    created_at=datetime.utcnow(),
                    updated_at=datetime.utcnow(),
                )
                self._invariant_repo.create_draft(draft)

            self._job_repo.mark_succeeded(job.id)
            return True
        except Exception as exc:  # noqa: BLE001
            self._job_repo.mark_failed(job.id, str(exc))
            return False
