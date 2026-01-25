from __future__ import annotations

import os
import time

from app.application.services.profiling_service import ProfilingService
from app.infrastructure.artifacts import ProfileArtifactStore
from app.infrastructure.db import init_db
from app.infrastructure.repositories.job_repo import ProfileJobRepository
from app.infrastructure.repositories.profile_repo import RepositoryProfileRepository


def main() -> None:
    poll_seconds = int(os.getenv("PROFILE_WORKER_POLL_SECONDS", "5"))
    init_db()
    artifact_store = ProfileArtifactStore()
    artifact_store.ensure_root()

    service = ProfilingService(
        job_repo=ProfileJobRepository(),
        profile_repo=RepositoryProfileRepository(),
        artifact_store=artifact_store,
    )

    while True:
        processed = service.process_next_job()
        if not processed:
            time.sleep(poll_seconds)


if __name__ == "__main__":
    main()
