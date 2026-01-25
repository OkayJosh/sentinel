from __future__ import annotations

from dataclasses import dataclass

from app.domain.models import ReviewDecision
from app.infrastructure.github_checks import CheckRunRequest, GitHubCheckPublisher
from app.infrastructure.github_comments import CommentRequest, GitHubCommentPublisher


@dataclass(frozen=True)
class IntegrationResult:
    status: str
    error: str | None
    external_id: str | None


class IntegrationService:
    def __init__(self, check_publisher: GitHubCheckPublisher, comment_publisher: GitHubCommentPublisher) -> None:
        self._check_publisher = check_publisher
        self._comment_publisher = comment_publisher

    def publish_check_run(
        self,
        repo_full_name: str,
        head_sha: str,
        check_name: str,
        decision: ReviewDecision,
        details_url: str | None = None,
    ) -> IntegrationResult:
        status = "completed"
        decision_value = decision.status.value if hasattr(decision.status, "value") else str(decision.status)
        conclusion = "success" if decision_value == "Approve" else "failure"
        summary = f"Decision: {decision_value} ({decision.reason_code})"
        payload = CheckRunRequest(
            repo_full_name=repo_full_name,
            head_sha=head_sha,
            check_name=check_name,
            status=status,
            conclusion=conclusion,
            summary=summary,
            details_url=details_url,
        )
        try:
            response = self._check_publisher.publish(payload)
            external_id = str(response.get("id")) if isinstance(response, dict) else None
            return IntegrationResult(status="published", error=None, external_id=external_id)
        except Exception as exc:  # noqa: BLE001
            return IntegrationResult(status="failed", error=str(exc), external_id=None)

    def publish_comment(self, repo_full_name: str, pr_number: int, body: str) -> IntegrationResult:
        payload = CommentRequest(repo_full_name=repo_full_name, pr_number=pr_number, body=body)
        try:
            response = self._comment_publisher.publish(payload)
            external_id = str(response.get("id")) if isinstance(response, dict) else None
            return IntegrationResult(status="published", error=None, external_id=external_id)
        except Exception as exc:  # noqa: BLE001
            return IntegrationResult(status="failed", error=str(exc), external_id=None)
