from __future__ import annotations

import logging
import os
import time

from app.application.services.llm_invariant_service import LLMInvariantService
from app.application.services.profiling_service import ProfilingService
from app.config import settings
from app.infrastructure.db import init_db
from app.infrastructure.repo_sync import RepoSyncer
from app.infrastructure.repositories.invariant_repo import InvariantRepository
from app.infrastructure.repositories.job_repo import ProfileJobRepository
from app.infrastructure.repositories.profile_repo import RepositoryProfileRepository
from app.infrastructure.repositories.repo_repo import RepositoryConfigRepository


def main() -> None:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logger = logging.getLogger("sentinel.worker")
    poll_seconds = int(os.getenv("PROFILE_WORKER_POLL_SECONDS", "5"))
    logger.info("Worker starting (poll_seconds=%s).", poll_seconds)
    init_db()

    service = ProfilingService(
        job_repo=ProfileJobRepository(),
        profile_repo=RepositoryProfileRepository(),
        invariant_repo=InvariantRepository(),
        llm_invariant_service=LLMInvariantService(),
        repo_syncer=RepoSyncer() if settings.profiling_mode == "filesystem" else None,
    )

    _bootstrap_jobs(service, logger)

    while True:
        processed = service.process_next_job()
        if not processed:
            logger.debug("No jobs found. Sleeping for %s seconds.", poll_seconds)
            time.sleep(poll_seconds)
        else:
            logger.info("Processed profile job.")


def _bootstrap_jobs(service: ProfilingService, logger: logging.Logger) -> None:
    repos = []
    if settings.profile_repos:
        repos = [repo.strip() for repo in settings.profile_repos.split(",") if repo.strip()]
    else:
        repo_repo = RepositoryConfigRepository()
        repos = [repo.repo_id for repo in repo_repo.list_all()]
    if not repos:
        return
    for repo_id in repos:
        base_sha = settings.profile_base_sha
        if settings.profile_base_sha_mode.lower() == "head":
            base_sha = "HEAD"
        service.enqueue(repo_id=repo_id, base_sha=base_sha)
        logger.info("Bootstrapped profiling job for repo %s (base_sha=%s).", repo_id, base_sha)


if __name__ == "__main__":
    main()
