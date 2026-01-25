from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import logging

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
        self._logger = logging.getLogger("sentinel.profiling")

    def enqueue(self, repo_id: str, base_sha: str) -> ProfileJobResult:
        job = self._job_repo.enqueue(repo_id=repo_id, base_sha=base_sha)
        self._logger.info(
            "Enqueued profile job (repo_id=%s base_sha=%s job_id=%s status=%s).",
            repo_id,
            base_sha,
            job.id,
            job.status,
        )
        return ProfileJobResult(job_id=job.id, status=job.status)

    def process_next_job(self) -> bool:
        job = self._job_repo.fetch_next()
        if job is None:
            return False
        try:
            self._logger.info(
                "Processing profile job (job_id=%s repo_id=%s base_sha=%s).",
                job.id,
                job.repo_id,
                job.base_sha,
            )
            base_sha = job.base_sha
            if settings.profiling_mode == "filesystem" and self._repo_syncer:
                self._logger.info("Syncing repo before profiling (repo_id=%s).", job.repo_id)
                _, head_sha = self._repo_syncer.ensure_repo(job.repo_id, base_sha)
                if base_sha.lower() == "head":
                    base_sha = head_sha

            existing = self._profile_repo.get_by_base_sha(job.repo_id, base_sha)
            if existing is not None:
                self._logger.info(
                    "Profile already exists (repo_id=%s base_sha=%s).",
                    job.repo_id,
                    base_sha,
                )
                self._job_repo.mark_succeeded(job.id)
                return True

            payload = generate_profile(job.repo_id, base_sha)
            facts_hash = compute_facts_hash(payload)
            profile_version = datetime.utcnow().isoformat() + "Z"
            facts = payload.get("facts", {})

            profile = RepositoryProfile(
                repo_id=job.repo_id,
                profile_version=profile_version,
                base_sha=base_sha,
                generated_at=datetime.utcnow(),
                status=ProfileStatus.PUBLISHED,
                facts=facts,
                facts_hash=facts_hash,
            )

            self._profile_repo.save(profile)
            self._logger.info(
                "Profile saved (repo_id=%s base_sha=%s profile_version=%s).",
                job.repo_id,
                base_sha,
                profile_version,
            )

            repo_root = resolve_repo_path(job.repo_id)
            proposal = self._llm_invariant_service.propose(
                facts,
                repo_id=job.repo_id,
                repo_root=repo_root,
            )
            if proposal.used_llm:
                self._logger.info(
                    "LLM invariant proposal generated (repo_id=%s invariants=%s).",
                    job.repo_id,
                    len(proposal.invariants),
                )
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
            else:
                self._logger.info("LLM invariant proposal skipped (repo_id=%s).", job.repo_id)

            self._job_repo.mark_succeeded(job.id)
            self._logger.info("Profile job succeeded (job_id=%s).", job.id)
            return True
        except Exception as exc:  # noqa: BLE001
            self._logger.exception("Profile job failed (job_id=%s).", job.id)
            self._job_repo.mark_failed(job.id, str(exc))
            return False
