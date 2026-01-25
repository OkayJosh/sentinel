from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./data/app.db")
    artifact_root: str = os.getenv("ARTIFACT_ROOT", "./data/profiles")
    staleness_days: int = int(os.getenv("PROFILE_STALENESS_DAYS", "30"))
    profiling_mode: str = os.getenv("PROFILING_MODE", "stub")
    invariants_path: str = os.getenv("INVARIANTS_PATH", "./app/policies/invariants.yaml")


settings = Settings()
