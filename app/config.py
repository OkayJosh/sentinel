from __future__ import annotations

import os
from dataclasses import dataclass


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def _env_csv(name: str) -> tuple[str, ...]:
    raw = os.getenv(name, "")
    return tuple(item.strip() for item in raw.split(",") if item.strip())


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./data/app.db")
    staleness_days: int = _env_int("PROFILE_STALENESS_DAYS", 30)
    profiling_mode: str = os.getenv("PROFILING_MODE", "stub")
    repo_root: str = os.getenv("REPO_ROOT", "./data/repos")
    git_remote_url_template: str | None = os.getenv("GIT_REMOTE_URL_TEMPLATE")
    git_ssh_key_path: str | None = os.getenv("GIT_SSH_KEY_PATH")
    git_ssh_command: str | None = os.getenv("GIT_SSH_COMMAND")
    profile_repos: str | None = os.getenv("PROFILE_REPOS")
    profile_base_sha_mode: str = os.getenv("PROFILE_BASE_SHA_MODE", "head")
    profile_base_sha: str = os.getenv("PROFILE_BASE_SHA", "HEAD")
    profile_match_mode: str = os.getenv("PROFILE_MATCH_MODE", "merge_base")  # exact | merge_base
    profile_max_drift_files: int = _env_int("PROFILE_MAX_DRIFT_FILES", 25)
    github_token: str | None = os.getenv("GITHUB_TOKEN")
    github_api_base: str = os.getenv("GITHUB_API_BASE", "https://api.github.com")
    github_webhook_secret: str | None = os.getenv("GITHUB_WEBHOOK_SECRET")
    github_app_id: str | None = os.getenv("GITHUB_APP_ID")
    github_app_private_key: str | None = os.getenv("GITHUB_APP_PRIVATE_KEY")
    github_app_private_key_path: str | None = os.getenv("GITHUB_APP_PRIVATE_KEY_PATH")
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
    google_ai_timeout_seconds: int = _env_int("GOOGLE_AI_TIMEOUT_SECONDS", 30)
    google_ai_max_retries: int = _env_int("GOOGLE_AI_MAX_RETRIES", 2)
    auth_required: bool = _env_bool("SENTINEL_AUTH_REQUIRED", False)
    review_api_keys: tuple[str, ...] = _env_csv("SENTINEL_REVIEW_API_KEYS")
    admin_api_keys: tuple[str, ...] = _env_csv("SENTINEL_ADMIN_API_KEYS")
    read_api_keys: tuple[str, ...] = _env_csv("SENTINEL_READ_API_KEYS")
    max_request_bytes: int = _env_int("SENTINEL_MAX_REQUEST_BYTES", 5 * 1024 * 1024)
    worker_poll_seconds: int = _env_int("PROFILE_WORKER_POLL_SECONDS", 5)
    worker_max_attempts: int = _env_int("WORKER_MAX_ATTEMPTS", 3)
    worker_lease_seconds: int = _env_int("WORKER_LEASE_SECONDS", 300)
    worker_retry_backoff_seconds: int = _env_int("WORKER_RETRY_BACKOFF_SECONDS", 15)
    analyzers_enabled: bool = _env_bool("SENTINEL_ANALYZERS_ENABLED", False)
    analyzer_timeout_seconds: int = _env_int("SENTINEL_ANALYZER_TIMEOUT_SECONDS", 60)
    default_policy_yaml_path: str = os.getenv("SENTINEL_POLICY_YAML_PATH", ".sentinel/policy.yaml")
    structured_logs: bool = _env_bool("SENTINEL_STRUCTURED_LOGS", True)
    public_url: str | None = os.getenv("SENTINEL_PUBLIC_URL")
    cors_origins: str = os.getenv(
        "SENTINEL_CORS_ORIGINS",
        "https://sentinel.etentlabs.com,http://localhost:8091,http://127.0.0.1:8091",
    )


def load_settings() -> Settings:
    return Settings(
        database_url=os.getenv("DATABASE_URL", "sqlite:///./data/app.db"),
        staleness_days=_env_int("PROFILE_STALENESS_DAYS", 30),
        profiling_mode=os.getenv("PROFILING_MODE", "stub"),
        repo_root=os.getenv("REPO_ROOT", "./data/repos"),
        git_remote_url_template=os.getenv("GIT_REMOTE_URL_TEMPLATE"),
        git_ssh_key_path=os.getenv("GIT_SSH_KEY_PATH"),
        git_ssh_command=os.getenv("GIT_SSH_COMMAND"),
        profile_repos=os.getenv("PROFILE_REPOS"),
        profile_base_sha_mode=os.getenv("PROFILE_BASE_SHA_MODE", "head"),
        profile_base_sha=os.getenv("PROFILE_BASE_SHA", "HEAD"),
        profile_match_mode=os.getenv("PROFILE_MATCH_MODE", "merge_base"),
        profile_max_drift_files=_env_int("PROFILE_MAX_DRIFT_FILES", 25),
        github_token=os.getenv("GITHUB_TOKEN"),
        github_api_base=os.getenv("GITHUB_API_BASE", "https://api.github.com"),
        github_webhook_secret=os.getenv("GITHUB_WEBHOOK_SECRET"),
        github_app_id=os.getenv("GITHUB_APP_ID"),
        github_app_private_key=os.getenv("GITHUB_APP_PRIVATE_KEY"),
        github_app_private_key_path=os.getenv("GITHUB_APP_PRIVATE_KEY_PATH"),
        google_ai_workspace_api_key=os.getenv("GOOGLE_AI_WORKSPACE_API_KEY"),
        google_ai_workspace_endpoint=os.getenv(
            "GOOGLE_AI_WORKSPACE_ENDPOINT",
            "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        ),
        google_ai_model_id=os.getenv("GOOGLE_AI_MODEL_ID", "gemini-2.5-pro"),
        google_ai_thinking_budget=(
            int(os.getenv("GOOGLE_AI_THINKING_BUDGET"))
            if os.getenv("GOOGLE_AI_THINKING_BUDGET")
            else None
        ),
        google_ai_timeout_seconds=_env_int("GOOGLE_AI_TIMEOUT_SECONDS", 30),
        google_ai_max_retries=_env_int("GOOGLE_AI_MAX_RETRIES", 2),
        auth_required=_env_bool("SENTINEL_AUTH_REQUIRED", False),
        review_api_keys=_env_csv("SENTINEL_REVIEW_API_KEYS"),
        admin_api_keys=_env_csv("SENTINEL_ADMIN_API_KEYS"),
        read_api_keys=_env_csv("SENTINEL_READ_API_KEYS"),
        max_request_bytes=_env_int("SENTINEL_MAX_REQUEST_BYTES", 5 * 1024 * 1024),
        worker_poll_seconds=_env_int("PROFILE_WORKER_POLL_SECONDS", 5),
        worker_max_attempts=_env_int("WORKER_MAX_ATTEMPTS", 3),
        worker_lease_seconds=_env_int("WORKER_LEASE_SECONDS", 300),
        worker_retry_backoff_seconds=_env_int("WORKER_RETRY_BACKOFF_SECONDS", 15),
        analyzers_enabled=_env_bool("SENTINEL_ANALYZERS_ENABLED", False),
        analyzer_timeout_seconds=_env_int("SENTINEL_ANALYZER_TIMEOUT_SECONDS", 60),
        default_policy_yaml_path=os.getenv("SENTINEL_POLICY_YAML_PATH", ".sentinel/policy.yaml"),
        structured_logs=_env_bool("SENTINEL_STRUCTURED_LOGS", True),
        public_url=os.getenv("SENTINEL_PUBLIC_URL"),
        cors_origins=os.getenv(
            "SENTINEL_CORS_ORIGINS",
            "https://sentinel.etentlabs.com,http://localhost:8091,http://127.0.0.1:8091",
        ),
    )


settings = load_settings()
