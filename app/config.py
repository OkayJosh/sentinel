from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./data/app.db")
    staleness_days: int = int(os.getenv("PROFILE_STALENESS_DAYS", "30"))
    profiling_mode: str = os.getenv("PROFILING_MODE", "stub")
    repo_root: str | None = os.getenv("REPO_ROOT")
    git_remote_url_template: str | None = os.getenv("GIT_REMOTE_URL_TEMPLATE")
    github_token: str | None = os.getenv("GITHUB_TOKEN")
    github_api_base: str = os.getenv("GITHUB_API_BASE", "https://api.github.com")
    google_ai_workspace_api_key: str | None = os.getenv("GOOGLE_AI_WORKSPACE_API_KEY")
    google_ai_workspace_endpoint: str = os.getenv(
        "GOOGLE_AI_WORKSPACE_ENDPOINT",
        "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
    )
    google_ai_model_id: str = os.getenv("GOOGLE_AI_MODEL_ID", "gemini-2.5-pro")
    google_ai_thinking_budget: int | None = (
        int(os.getenv("GOOGLE_AI_THINKING_BUDGET"))
        if os.getenv("GOOGLE_AI_THINKING_BUDGET")
        else None
    )


settings = Settings()
