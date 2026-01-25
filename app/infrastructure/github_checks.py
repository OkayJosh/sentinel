from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from urllib import request

from app.config import settings


@dataclass(frozen=True)
class CheckRunRequest:
    repo_full_name: str
    head_sha: str
    check_name: str
    status: str
    conclusion: str
    summary: str
    details_url: str | None


class GitHubCheckPublisher:
    def __init__(self, token: str | None = None, api_base: str | None = None) -> None:
        self._token = token or settings.github_token
        self._api_base = api_base or settings.github_api_base

    def publish(self, payload: CheckRunRequest) -> dict[str, Any]:
        if not self._token:
            raise RuntimeError("GitHub token is not configured")

        url = f"{self._api_base}/repos/{payload.repo_full_name}/check-runs"
        body = {
            "name": payload.check_name,
            "head_sha": payload.head_sha,
            "status": payload.status,
            "conclusion": payload.conclusion,
            "output": {
                "title": payload.check_name,
                "summary": payload.summary,
            },
        }
        if payload.details_url:
            body["details_url"] = payload.details_url

        data = json.dumps(body).encode("utf-8")
        req = request.Request(url, data=data, method="POST")
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("Authorization", f"Bearer {self._token}")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        req.add_header("Content-Type", "application/json")

        with request.urlopen(req, timeout=10) as resp:  # noqa: S310
            return json.loads(resp.read().decode("utf-8"))
