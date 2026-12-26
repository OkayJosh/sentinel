from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from urllib import request

from app.config import settings


@dataclass(frozen=True)
class CommentRequest:
    repo_full_name: str
    pr_number: int
    body: str


class GitHubCommentPublisher:
    def __init__(self, token: str | None = None, api_base: str | None = None) -> None:
        self._token = token or settings.github_token
        self._api_base = api_base or settings.github_api_base

    def publish(self, payload: CommentRequest, *, token_override: str | None = None) -> dict[str, Any]:
        token = token_override or self._token
        if not token:
            raise RuntimeError("GitHub token is not configured")

        url = f"{self._api_base}/repos/{payload.repo_full_name}/issues/{payload.pr_number}/comments"
        data = json.dumps({"body": payload.body}).encode("utf-8")
        req = request.Request(url, data=data, method="POST")
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("Authorization", f"Bearer {token}")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        req.add_header("Content-Type", "application/json")

        with request.urlopen(req, timeout=10) as resp:  # noqa: S310
            return json.loads(resp.read().decode("utf-8"))
