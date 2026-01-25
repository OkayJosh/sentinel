from __future__ import annotations

import os
import subprocess
from pathlib import Path

from app.config import settings
from app.infrastructure.repositories.repo_repo import RepositoryConfigRepository


class RepoSyncer:
    def __init__(self, repo_root: str | None = None, remote_template: str | None = None) -> None:
        self._repo_root = Path(repo_root or settings.repo_root)
        self._remote_template = remote_template or settings.git_remote_url_template
        self._repo_repo = RepositoryConfigRepository()
        self._ssh_key_path = settings.git_ssh_key_path
        self._ssh_command = settings.git_ssh_command

    def ensure_repo(self, repo_id: str, ref: str) -> tuple[Path, str]:
        repo_path = self._clone_or_update(repo_id)
        if ref.lower() != "head":
            self._run(["git", "-C", str(repo_path), "checkout", ref])
        head_sha = self._run(["git", "-C", str(repo_path), "rev-parse", "HEAD"]).strip()
        return repo_path, head_sha

    def _clone_or_update(self, repo_id: str) -> Path:
        remote_url = None
        repo_config = self._repo_repo.get(repo_id)
        if repo_config is not None:
            remote_url = repo_config.remote_url
        elif self._remote_template:
            remote_url = self._remote_template.format(repo=repo_id)
        if not remote_url:
            raise RuntimeError("No remote URL configured for repo")
        self._repo_root.mkdir(parents=True, exist_ok=True)
        repo_path = self._repo_root / repo_id.replace("/", "_")
        if repo_path.exists():
            self._run(["git", "-C", str(repo_path), "fetch", "--all", "--prune"])
        else:
            self._run(["git", "clone", "--depth", "1", remote_url, str(repo_path)])
        return repo_path

    def _run(self, cmd: list[str]) -> str:
        env = os.environ.copy()
        if self._ssh_command:
            env["GIT_SSH_COMMAND"] = self._ssh_command
        elif self._ssh_key_path:
            env["GIT_SSH_COMMAND"] = (
                f"ssh -i {self._ssh_key_path} -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"
            )
        result = subprocess.run(cmd, check=True, capture_output=True, text=True, env=env)
        return result.stdout
