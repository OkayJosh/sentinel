from __future__ import annotations

import fcntl
import os
import subprocess
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.config import settings
from app.infrastructure.repositories.repo_repo import RepositoryConfigRepository


class RepoSyncer:
    def __init__(self, repo_root: str | None = None, remote_template: str | None = None) -> None:
        self._repo_root = Path(repo_root or settings.repo_root)
        self._remote_template = remote_template or settings.git_remote_url_template
        self._repo_repo = RepositoryConfigRepository()
        self._ssh_key_path = settings.git_ssh_key_path
        self._ssh_command = settings.git_ssh_command

    def repo_dir(self, repo_id: str) -> Path:
        return self._repo_root / repo_id.replace("/", "_")

    @contextmanager
    def _repo_lock(self, repo_id: str) -> Iterator[None]:
        lock_dir = self._repo_root / ".locks"
        lock_dir.mkdir(parents=True, exist_ok=True)
        lock_file = lock_dir / f"{repo_id.replace('/', '_')}.lock"
        with open(lock_file, "a+") as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)

    def ensure_repo(self, repo_id: str, ref: str) -> tuple[Path, str]:
        with self._repo_lock(repo_id):
            repo_path = self._clone_or_update(repo_id)
            if ref.lower() != "head":
                self._checkout_ref(repo_path, ref)
            head_sha = self._run(["git", "-C", str(repo_path), "rev-parse", "HEAD"]).strip()
            return repo_path, head_sha

    def is_ancestor(self, repo_path: Path, ancestor_sha: str, target_sha: str) -> bool:
        try:
            self._run(["git", "-C", str(repo_path), "merge-base", "--is-ancestor", ancestor_sha, target_sha])
            return True
        except subprocess.CalledProcessError:
            return False

    def changed_files_between(self, repo_path: Path, from_sha: str, to_sha: str) -> list[str]:
        try:
            output = self._run(["git", "-C", str(repo_path), "diff", "--name-only", f"{from_sha}..{to_sha}"])
        except subprocess.CalledProcessError:
            return []
        return [line.strip() for line in output.splitlines() if line.strip()]

    def list_recent_pr_diffs(self, repo_path: Path, limit: int = 20) -> list[dict]:
        """Collect recent commits/merges for historical invariant backtesting."""
        try:
            log = self._run([
                "git", "-C", str(repo_path), "log", f"-n{limit}", "--pretty=format:%H\t%s",
            ])
        except subprocess.CalledProcessError:
            return []
        entries: list[dict] = []
        for line in log.splitlines():
            if not line.strip():
                continue
            sha, _, subject = line.partition("\t")
            try:
                files_out = self._run([
                    "git", "-C", str(repo_path), "diff-tree", "--no-commit-id", "--name-only", "-r", sha,
                ])
                files = [f.strip() for f in files_out.splitlines() if f.strip()]
            except subprocess.CalledProcessError:
                files = []
            entries.append({"sha": sha.strip(), "subject": subject.strip(), "changed_files": files})
        return entries

    def _checkout_ref(self, repo_path: Path, ref: str) -> None:
        try:
            self._run(["git", "-C", str(repo_path), "checkout", ref])
            return
        except subprocess.CalledProcessError:
            pass
        # Fetch specific SHA/ref if not present locally (fixes shallow-clone base_sha failure)
        try:
            self._run(["git", "-C", str(repo_path), "fetch", "origin", ref])
        except subprocess.CalledProcessError:
            # Fallback to unshallow fetch if host refuses SHA fetch
            try:
                self._run(["git", "-C", str(repo_path), "fetch", "--unshallow"])
            except subprocess.CalledProcessError:
                pass
        self._run(["git", "-C", str(repo_path), "checkout", ref])

    def _clone_or_update(self, repo_id: str) -> Path:
        remote_url = None
        repo_config = self._repo_repo.get(repo_id)
        if repo_config is not None:
            remote_url = repo_config.remote_url
        elif self._remote_template:
            remote_url = self._remote_template.format(repo=repo_id)
        if not remote_url:
            raise RuntimeError(f"No remote URL configured for repo {repo_id}")
        self._repo_root.mkdir(parents=True, exist_ok=True)
        repo_path = self.repo_dir(repo_id)
        if repo_path.exists():
            self._run(["git", "-C", str(repo_path), "fetch", "--all", "--prune"])
        else:
            self._run(["git", "clone", remote_url, str(repo_path)])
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
