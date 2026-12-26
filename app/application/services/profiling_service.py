from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
import logging
from pathlib import Path

from app.application.services.llm_invariant_service import LLMInvariantService
from app.config import settings
from app.domain.models import DraftStatus, InvariantDraft, ProfileStatus, RepositoryProfile
from app.infrastructure.observability import Timer, metrics
from app.infrastructure.policy_sync import load_policy_yaml
from app.infrastructure.profiler import compute_facts_hash, generate_profile, resolve_repo_path
from app.infrastructure.repo_sync import RepoSyncer
from app.infrastructure.repositories.feedback_repo import IncidentFeedbackRepository
from app.infrastructure.repositories.invariant_repo import InvariantRepository
from app.infrastructure.repositories.job_repo import ProfileJobRepository
from app.infrastructure.repositories.profile_repo import RepositoryProfileRepository
from app.infrastructure.repositories.repo_repo import RepositoryConfigRepository
from app.infrastructure.security import sanitize_error_text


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
        feedback_repo: IncidentFeedbackRepository | None = None,
    ) -> None:
        self._job_repo = job_repo
        self._profile_repo = profile_repo
        self._invariant_repo = invariant_repo
        self._llm_invariant_service = llm_invariant_service
        self._repo_syncer = repo_syncer
        self._feedback_repo = feedback_repo or IncidentFeedbackRepository()
        self._logger = logging.getLogger("sentinel.profiling")

    def enqueue(self, repo_id: str, base_sha: str) -> ProfileJobResult:
        job = self._job_repo.enqueue(repo_id=repo_id, base_sha=base_sha)
        metrics.inc("sentinel_profile_jobs_enqueued_total", labels={"repo_id": repo_id})
        self._logger.info(
            "Enqueued profile job (repo_id=%s base_sha=%s job_id=%s status=%s).",
            repo_id,
            base_sha,
            job.id,
            job.status,
            extra={"repo_id": repo_id, "job_id": job.id},
        )
        return ProfileJobResult(job_id=job.id, status=job.status)

    def process_next_job(self, *, worker_id: str = "worker-1") -> bool:
        self._job_repo.recover_expired_leases()
        job = self._job_repo.fetch_next(worker_id=worker_id)
        if job is None:
            return False
        try:
            with Timer("sentinel_profile_job_duration_seconds", labels={"repo_id": job.repo_id}):
                self._logger.info(
                    "Processing profile job (job_id=%s repo_id=%s base_sha=%s attempt=%s).",
                    job.id,
                    job.repo_id,
                    job.base_sha,
                    job.attempts,
                    extra={"repo_id": job.repo_id, "job_id": job.id},
                )
                base_sha = job.base_sha
                repo_root = None
                if settings.profiling_mode == "filesystem" and self._repo_syncer:
                    self._logger.info("Syncing repo before profiling (repo_id=%s).", job.repo_id)
                    repo_root, head_sha = self._repo_syncer.ensure_repo(job.repo_id, base_sha)
                    if base_sha.lower() == "head":
                        base_sha = head_sha

                existing = self._profile_repo.get_by_base_sha(job.repo_id, base_sha)
                if existing is not None:
                    self._job_repo.mark_succeeded(job.id)
                    metrics.inc("sentinel_profile_jobs_total", labels={"status": "skipped_existing"})
                    return True

                payload = generate_profile(job.repo_id, base_sha, repo_root_override=repo_root)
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

                resolved_root = repo_root or resolve_repo_path(job.repo_id)
                self._maybe_sync_policy_yaml(job.repo_id, resolved_root)
                feedback_items = self._feedback_repo.list_recent(job.repo_id, limit=20)
                proposal = self._llm_invariant_service.propose(
                    facts,
                    repo_id=job.repo_id,
                    repo_root=resolved_root,
                    feedback_items=feedback_items,
                )
                if proposal.used_llm and proposal.invariants:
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
                metrics.inc("sentinel_profile_jobs_total", labels={"status": "succeeded"})
                return True
        except Exception as exc:  # noqa: BLE001
            self._logger.exception("Profile job failed (job_id=%s).", job.id)
            next_status = self._job_repo.mark_failed(job.id, sanitize_error_text(str(exc)))
            metrics.inc("sentinel_profile_jobs_total", labels={"status": next_status})
            return False

    def _maybe_sync_policy_yaml(self, repo_id: str, repo_root: Path | None) -> bool:
        """Auto-sync `.sentinel/policy.yaml` into the DB when present and changed."""
        if repo_root is None or not repo_root.exists():
            return False
        repo_cfg = RepositoryConfigRepository().get(repo_id)
        rel_path = (repo_cfg.policy_yaml_path if repo_cfg and repo_cfg.policy_yaml_path else settings.default_policy_yaml_path)
        policy_file = repo_root / rel_path
        if not policy_file.is_file():
            return False
        try:
            loaded = load_policy_yaml(policy_file)
        except Exception as exc:  # noqa: BLE001
            self._logger.warning("Failed to parse %s for %s: %s", rel_path, repo_id, exc)
            return False

        new_invs = loaded["invariants"]
        new_digest = self._invariants_digest(new_invs)
        active = self._invariant_repo.get_active_set(repo_id)
        if active is not None and self._invariants_digest(active.invariants) == new_digest:
            return False

        version = self._invariant_repo.next_set_version(repo_id)
        self._invariant_repo.save_active_set(
            repo_id,
            version,
            new_invs,
            llm_review=loaded.get("llm_review") or {"enabled": False},
            source_path=rel_path,
            approved_by="policy_yaml_sync",
        )
        self._logger.info("Synced %s into active policy v%s for %s.", rel_path, version, repo_id)
        return True

    @staticmethod
    def _invariants_digest(invariants) -> str:
        payload = json.dumps(
            [
                {
                    "id": inv.invariant_id,
                    "type": inv.invariant_type,
                    "summary": inv.summary,
                    "paths": list(inv.paths),
                    "severity": inv.severity,
                    "config": dict(inv.config),
                    "fix_hint": inv.fix_hint,
                }
                for inv in invariants
            ],
            sort_keys=True,
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()
