from __future__ import annotations

import json

from fastapi import APIRouter, Header, HTTPException, Request

from app.api.routes_reviews import build_review_service
from app.application.services.llm_invariant_service import LLMInvariantService
from app.application.services.profiling_service import ProfilingService
from app.config import settings
from app.infrastructure.github_app import (
    GitHubAPIClient,
    GitHubAppTokenProvider,
    parse_pull_request_event,
    parse_push_default_branch_event,
    verify_webhook_signature,
)
from app.infrastructure.repo_sync import RepoSyncer
from app.infrastructure.repositories.invariant_repo import InvariantRepository
from app.infrastructure.repositories.job_repo import ProfileJobRepository
from app.infrastructure.repositories.profile_repo import RepositoryProfileRepository
from app.infrastructure.repositories.repo_repo import RepositoryConfigRepository

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post("/github")
async def github_webhook(
    request: Request,
    x_github_event: str = Header(default="", alias="X-GitHub-Event"),
    x_hub_signature_256: str | None = Header(default=None, alias="X-Hub-Signature-256"),
) -> dict:
    raw_body = await request.body()
    if not verify_webhook_signature(raw_body, x_hub_signature_256):
        raise HTTPException(status_code=401, detail="Invalid GitHub webhook signature")

    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON payload") from exc

    if x_github_event == "ping":
        return {"status": "pong"}

    if x_github_event == "push":
        push_info = parse_push_default_branch_event(payload)
        if push_info is None:
            return {"status": "ignored", "reason": "non-default branch push"}
        if push_info.get("remote_url"):
            RepositoryConfigRepository().upsert(
                repo_id=push_info["repo_id"],
                remote_url=push_info["remote_url"],
                default_branch=push_info["default_branch"],
            )
        profiling = ProfilingService(
            job_repo=ProfileJobRepository(),
            profile_repo=RepositoryProfileRepository(),
            invariant_repo=InvariantRepository(),
            llm_invariant_service=LLMInvariantService(),
            repo_syncer=RepoSyncer() if settings.profiling_mode == "filesystem" else None,
        )
        job = profiling.enqueue(repo_id=push_info["repo_id"], base_sha=push_info["base_sha"])
        return {"status": "profiling_enqueued", "job_id": job.job_id, "base_sha": push_info["base_sha"]}

    if x_github_event == "pull_request":
        pr_info = parse_pull_request_event(payload)
        if pr_info is None:
            return {"status": "ignored", "reason": "unsupported pull_request action"}
        installation_id = pr_info.get("installation_id")
        token_override = GitHubAppTokenProvider().get_token(installation_id)
        gh_client = GitHubAPIClient(token=token_override)
        changed_files = gh_client.fetch_pr_files(pr_info["repo_id"], pr_info["pr_number"])
        diff_text = gh_client.fetch_pr_diff(pr_info["repo_id"], pr_info["pr_number"])
        result = build_review_service().review(
            repo_id=pr_info["repo_id"],
            pr_number=pr_info["pr_number"],
            head_sha=pr_info["head_sha"],
            base_sha=pr_info["base_sha"],
            changed_files=changed_files,
            event_type="pull_request",
            diff_text=diff_text,
            github_check=pr_info["github_check"],
            actor_name=pr_info.get("actor_name"),
            branch_name=pr_info.get("branch_name"),
            labels=pr_info.get("labels"),
            github_token_override=token_override,
        )
        return {
            "status": "reviewed",
            "decision": result.decision.status.value,
            "reason_code": result.decision.reason_code,
            "blocking": result.blocking,
            "risk_tier": result.risk.tier.value if result.risk else None,
        }

    return {"status": "ignored", "reason": f"event '{x_github_event}' not handled"}
