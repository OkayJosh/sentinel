from __future__ import annotations

import os
import time

from app.application.services.llm_invariant_service import LLMInvariantService
from app.application.services.profiling_service import ProfilingService
from app.infrastructure.db import init_db
from app.infrastructure.repo_sync import RepoSyncer
from app.infrastructure.repositories.invariant_repo import InvariantRepository
from app.infrastructure.repositories.job_repo import ProfileJobRepository
from app.infrastructure.repositories.profile_repo import RepositoryProfileRepository


def main() -> None:
    poll_seconds = int(os.getenv("PROFILE_WORKER_POLL_SECONDS", "5"))
    init_db()

    service = ProfilingService(
        job_repo=ProfileJobRepository(),
        profile_repo=RepositoryProfileRepository(),
        invariant_repo=InvariantRepository(),
        llm_invariant_service=LLMInvariantService(),
        repo_syncer=RepoSyncer(),
    )

    while True:
        processed = service.process_next_job()
        if not processed:
            time.sleep(poll_seconds)


if __name__ == "__main__":
    main()
