from __future__ import annotations

import hashlib
import hmac
import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib import request

from app.config import settings


def verify_webhook_signature(raw_body: bytes, signature_header: str | None, secret: str | None = None) -> bool:
    signing_secret = secret if secret is not None else settings.github_webhook_secret
    if not signing_secret:
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(signing_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    provided = signature_header[len("sha256="):].strip()
    return hmac.compare_digest(expected, provided)


def parse_pull_request_event(payload: dict[str, Any]) -> dict[str, Any] | None:
    action = payload.get("action")
    if action not in {"opened", "synchronize", "reopened", "ready_for_review"}:
        return None
    pr = payload.get("pull_request") or {}
    repo = payload.get("repository") or {}
    repo_full_name = repo.get("full_name")
    pr_number = pr.get("number") or payload.get("number")
    head = pr.get("head") or {}
    base = pr.get("base") or {}
    head_sha = head.get("sha")
    base_sha = base.get("sha")
    if not (repo_full_name and pr_number and head_sha and base_sha):
        return None
    sender = payload.get("sender") or pr.get("user") or {}
    return {
        "repo_id": repo_full_name,
        "pr_number": int(pr_number),
        "head_sha": head_sha,
        "base_sha": base_sha,
        "branch_name": head.get("ref"),
        "actor_name": sender.get("login"),
        "labels": [lbl.get("name", "") for lbl in (pr.get("labels") or []) if isinstance(lbl, dict)],
        "installation_id": (payload.get("installation") or {}).get("id"),
        "github_check": {
            "repo_full_name": repo_full_name,
            "head_sha": head_sha,
            "check_name": "sentinel/pr-review",
            "details_url": pr.get("html_url"),
        },
    }


def parse_push_default_branch_event(payload: dict[str, Any]) -> dict[str, Any] | None:
    repo = payload.get("repository") or {}
    repo_full_name = repo.get("full_name")
    default_branch = repo.get("default_branch", "main")
    ref = payload.get("ref", "")
    after_sha = payload.get("after")
    if not repo_full_name or not after_sha or ref != f"refs/heads/{default_branch}":
        return None
    return {
        "repo_id": repo_full_name,
        "base_sha": after_sha,
        "remote_url": repo.get("clone_url") or repo.get("ssh_url"),
        "default_branch": default_branch,
    }


class GitHubAppTokenProvider:
    """Mints RS256 GitHub App JWTs and caches installation access tokens.

    Falls back to static `GITHUB_TOKEN` when GitHub App credentials are not configured.
    """

    def __init__(
        self,
        app_id: str | None = None,
        private_key: str | None = None,
        private_key_path: str | None = None,
        api_base: str | None = None,
        fallback_token: str | None = None,
    ) -> None:
        self._app_id = app_id if app_id is not None else settings.github_app_id
        self._private_key = private_key if private_key is not None else settings.github_app_private_key
        self._private_key_path = private_key_path if private_key_path is not None else settings.github_app_private_key_path
        self._api_base = (api_base or settings.github_api_base).rstrip("/")
        self._fallback_token = fallback_token if fallback_token is not None else settings.github_token
        self._lock = threading.Lock()
        self._cache: dict[int, tuple[str, float]] = {}

    def _load_private_key(self) -> str | None:
        if self._private_key:
            # Handle escaped newlines from env vars
            return self._private_key.replace("\\n", "\n")
        if self._private_key_path:
            path = Path(self._private_key_path)
            if path.is_file():
                return path.read_text(encoding="utf-8")
        return None

    def is_app_configured(self) -> bool:
        return bool(self._app_id and self._load_private_key())

    def mint_app_jwt(self, *, now_ts: int | None = None) -> str:
        pem = self._load_private_key()
        if not self._app_id or not pem:
            raise RuntimeError("GitHub App ID and private key are required to mint a JWT")
        try:
            import jwt  # type: ignore[import-untyped]
        except ImportError as exc:
            raise RuntimeError("PyJWT[crypto] is required for GitHub App RS256 JWT signing") from exc

        now = int(time.time()) if now_ts is None else now_ts
        payload = {
            "iat": now - 60,
            "exp": now + 540,  # 9 minutes (GitHub max is 10)
            "iss": str(self._app_id),
        }
        return jwt.encode(payload, pem, algorithm="RS256")

    def get_token(self, installation_id: int | None = None) -> str | None:
        if not installation_id or not self.is_app_configured():
            return self._fallback_token

        now = time.time()
        with self._lock:
            cached = self._cache.get(installation_id)
            if cached and cached[1] - 60 > now:
                return cached[0]

        app_jwt = self.mint_app_jwt()
        url = f"{self._api_base}/app/installations/{installation_id}/access_tokens"
        req = request.Request(url, data=b"{}", method="POST")
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("Authorization", f"Bearer {app_jwt}")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        req.add_header("Content-Type", "application/json")
        with request.urlopen(req, timeout=10) as resp:  # noqa: S310
            payload = json.loads(resp.read().decode("utf-8"))

        token = str(payload["token"])
        expires_raw = payload.get("expires_at")
        if expires_raw:
            exp_ts = datetime.fromisoformat(str(expires_raw).replace("Z", "+00:00")).timestamp()
        else:
            exp_ts = datetime.now(timezone.utc).timestamp() + 3600

        with self._lock:
            self._cache[installation_id] = (token, exp_ts)
        return token


class GitHubAPIClient:
    def __init__(
        self,
        token: str | None = None,
        api_base: str | None = None,
        installation_id: int | None = None,
        token_provider: GitHubAppTokenProvider | None = None,
    ) -> None:
        provider = token_provider or GitHubAppTokenProvider()
        self._token = token or provider.get_token(installation_id)
        self._api_base = (api_base or settings.github_api_base).rstrip("/")

    def fetch_pr_files(self, repo_full_name: str, pr_number: int) -> list[str]:
        if not self._token:
            return []
        url = f"{self._api_base}/repos/{repo_full_name}/pulls/{pr_number}/files?per_page=100"
        req = request.Request(url, method="GET")
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("Authorization", f"Bearer {self._token}")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        try:
            with request.urlopen(req, timeout=10) as resp:  # noqa: S310
                items = json.loads(resp.read().decode("utf-8"))
            return [item["filename"] for item in items if isinstance(item, dict) and "filename" in item]
        except Exception:  # noqa: BLE001
            return []

    def fetch_pr_diff(self, repo_full_name: str, pr_number: int) -> str | None:
        if not self._token:
            return None
        url = f"{self._api_base}/repos/{repo_full_name}/pulls/{pr_number}"
        req = request.Request(url, method="GET")
        req.add_header("Accept", "application/vnd.github.v3.diff")
        req.add_header("Authorization", f"Bearer {self._token}")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        try:
            with request.urlopen(req, timeout=15) as resp:  # noqa: S310
                return resp.read().decode("utf-8", errors="ignore")
        except Exception:  # noqa: BLE001
            return None
