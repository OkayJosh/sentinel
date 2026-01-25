from __future__ import annotations

import subprocess
from pathlib import Path

from app.config import settings
from app.infrastructure.repositories.repo_repo import RepositoryConfigRepository


class RepoSyncer:
    def __init__(
        self,
        repo_root: str | None = None,
        remote_template: str | None = None,
        repo_repo: RepositoryConfigRepository | None = None,
    ) -> None:
        self._repo_root = Path(repo_root or settings.repo_root) if (repo_root or settings.repo_root) else None
        self._remote_template = remote_template or settings.git_remote_url_template
        self._repo_repo = repo_repo or RepositoryConfigRepository()

    def ensure_repo(self, repo_id: str) -> Path | None:
        if not self._repo_root:
            return None
        remote_url = self._resolve_remote_url(repo_id)
        if not remote_url:
            return None
        return self._ensure_repo_with_remote(repo_id, remote_url)

    def _ensure_repo_with_remote(self, repo_id: str, remote_url: str) -> Path | None:
        repo_path = self._resolve_existing_path(repo_id)
        if repo_path is None:
            repo_path = self._repo_root / repo_id
            repo_path.parent.mkdir(parents=True, exist_ok=True)
            self._run(["git", "clone", remote_url, str(repo_path)])
            return repo_path
        if (repo_path / ".git").exists():
            self._run(["git", "-C", str(repo_path), "fetch", "--all", "--prune"])
        return repo_path

    def _resolve_remote_url(self, repo_id: str) -> str | None:
        config = self._repo_repo.get(repo_id)
        if config:
            return config.remote_url
        if self._remote_template:
            return self._remote_template.format(repo_id=repo_id)
        return None

    def _resolve_existing_path(self, repo_id: str) -> Path | None:
        if not self._repo_root:
            return None
        direct = self._repo_root / repo_id
        if direct.exists():
            return direct
        normalized = self._repo_root / repo_id.replace("/", "_")
        if normalized.exists():
            return normalized
        return None

    def _run(self, args: list[str]) -> None:
        subprocess.run(args, check=True)
