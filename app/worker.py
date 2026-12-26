from __future__ import annotations

import logging
import os
import signal
import socket
import time

from app.application.services.llm_invariant_service import LLMInvariantService
from app.application.services.profiling_service import ProfilingService
from app.config import settings
from app.infrastructure.db import init_db
from app.infrastructure.observability import configure_logging, metrics
from app.infrastructure.repo_sync import RepoSyncer
from app.infrastructure.repositories.invariant_repo import InvariantRepository
from app.infrastructure.repositories.job_repo import ProfileJobRepository
from app.infrastructure.repositories.profile_repo import RepositoryProfileRepository
from app.infrastructure.repositories.repo_repo import RepositoryConfigRepository

_shutdown_requested = False


def _handle_shutdown(signum, frame) -> None:
    global _shutdown_requested
    _shutdown_requested = True


def main() -> None:
    configure_logging(structured=settings.structured_logs, level=os.getenv("LOG_LEVEL", "INFO"))
    logger = logging.getLogger("sentinel.worker")
    poll_seconds = settings.worker_poll_seconds
    worker_id = os.getenv("WORKER_ID", f"{socket.gethostname()}-{os.getpid()}")

    signal.signal(signal.SIGTERM, _handle_shutdown)
    signal.signal(signal.SIGINT, _handle_shutdown)

    logger.info("Worker starting (worker_id=%s poll_seconds=%s).", worker_id, poll_seconds)
    init_db()

    job_repo = ProfileJobRepository()
    service = ProfilingService(
        job_repo=job_repo,
        profile_repo=RepositoryProfileRepository(),
        invariant_repo=InvariantRepository(),
        llm_invariant_service=LLMInvariantService(),
        repo_syncer=RepoSyncer() if settings.profiling_mode == "filesystem" else None,
    )

    _bootstrap_jobs(service, logger)

    while not _shutdown_requested:
        stats = job_repo.queue_stats()
        for status_name, count in stats.items():
            metrics.set_gauge("sentinel_profile_queue_depth", float(count), labels={"status": status_name})
        processed = service.process_next_job(worker_id=worker_id)
        if not processed:
            time.sleep(poll_seconds)
        else:
            logger.info("Processed profile job (worker_id=%s).", worker_id)

    logger.info("Worker shutting down cleanly (worker_id=%s).", worker_id)


def _bootstrap_jobs(service: ProfilingService, logger: logging.Logger) -> None:
    if settings.profile_repos:
        repos = [repo.strip() for repo in settings.profile_repos.split(",") if repo.strip()]
    else:
        repos = [repo.repo_id for repo in RepositoryConfigRepository().list_all()]
    if not repos:
        return
    for repo_id in repos:
        base_sha = "HEAD" if settings.profile_base_sha_mode.lower() == "head" else settings.profile_base_sha
        service.enqueue(repo_id=repo_id, base_sha=base_sha)
        logger.info("Bootstrapped profiling job for repo %s (base_sha=%s).", repo_id, base_sha)


if __name__ == "__main__":
    main()
