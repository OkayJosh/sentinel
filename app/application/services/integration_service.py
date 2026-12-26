from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Sequence

from app.domain.models import RemediationItem, ReviewDecision, ReviewDecisionStatus, RiskAssessment
from app.infrastructure.github_checks import CheckRunRequest, GitHubCheckPublisher
from app.infrastructure.github_comments import CommentRequest, GitHubCommentPublisher
from app.infrastructure.security import sanitize_error_text


@dataclass(frozen=True)
class IntegrationResult:
    status: str
    error: str | None
    external_id: str | None


def format_remediation_comment(
    repo_id: str,
    pr_number: int,
    decision: ReviewDecision,
    remediation: Sequence[RemediationItem],
    risk: RiskAssessment | None = None,
) -> str:
    status_val = decision.status.value if hasattr(decision.status, "value") else str(decision.status)
    risk_line = f" | Risk: **{risk.tier.value}** ({risk.score}/100)" if risk else ""
    lines = [
        f"### Sentinel PR Gate — `{status_val}` (`{decision.reason_code}`){risk_line}",
        "",
        decision.explanation,
    ]
    if remediation:
        lines.extend([
            "",
            "| Rule | Severity | Location | How to fix |",
            "|---|---|---|---|",
        ])
        for item in remediation:
            locs = ", ".join((item.line_ranges or item.offending_files)[:3]) or "-"
            hint = item.deterministic_fix_hint.replace("|", "\\|").replace("\n", " ")
            lines.append(f"| `{item.rule_id}` | `{item.severity}` | `{locs}` | {hint} |")
    lines.extend([
        "",
        f"<sub>Repo: `{repo_id}` PR #{pr_number} · Deterministic policy check (no LLM blocking)</sub>",
    ])
    return "\n".join(lines)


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
        remediation: Sequence[RemediationItem] | None = None,
        token_override: str | None = None,
    ) -> IntegrationResult:
        status = "completed"
        decision_value = decision.status.value if hasattr(decision.status, "value") else str(decision.status)
        if decision_value in {ReviewDecisionStatus.APPROVE.value, ReviewDecisionStatus.APPROVE_WITH_WAIVER.value}:
            conclusion = "success"
        elif decision_value == ReviewDecisionStatus.ESCALATE.value:
            conclusion = "action_required"
        else:
            conclusion = "failure"

        summary = f"Decision: {decision_value} ({decision.reason_code})\n\n{decision.explanation}"
        text: str | None = None
        annotations: list[dict] = []
        if remediation:
            payload = {
                "schema_version": "1.0",
                "decision": decision_value,
                "reason_code": decision.reason_code,
                "remediation": [item.model_dump() for item in remediation],
            }
            text = "```json\n" + json.dumps(payload, indent=2) + "\n```"
            for item in remediation:
                for ref in (item.line_ranges or item.offending_files)[:5]:
                    path, _, line_str = str(ref).partition(":")
                    try:
                        line_no = max(1, int(line_str)) if line_str else 1
                    except ValueError:
                        line_no = 1
                    annotations.append({
                        "path": path.split(" -> ")[0],
                        "start_line": line_no,
                        "end_line": line_no,
                        "annotation_level": "failure" if item.severity == "block" else "warning",
                        "title": item.rule_id,
                        "message": f"{item.summary} Hint: {item.deterministic_fix_hint}",
                    })

        req = CheckRunRequest(
            repo_full_name=repo_full_name,
            head_sha=head_sha,
            check_name=check_name,
            status=status,
            conclusion=conclusion,
            summary=summary,
            details_url=details_url,
            text=text,
            annotations=annotations,
        )
        try:
            response = self._check_publisher.publish(req, token_override=token_override) if token_override else self._check_publisher.publish(req)
            external_id = str(response.get("id")) if isinstance(response, dict) else None
            return IntegrationResult(status="published", error=None, external_id=external_id)
        except Exception as exc:  # noqa: BLE001
            return IntegrationResult(status="failed", error=sanitize_error_text(str(exc)), external_id=None)

    def publish_comment(
        self,
        repo_full_name: str,
        pr_number: int,
        body: str,
        token_override: str | None = None,
    ) -> IntegrationResult:
        req = CommentRequest(repo_full_name=repo_full_name, pr_number=pr_number, body=body)
        try:
            response = self._comment_publisher.publish(req, token_override=token_override) if token_override else self._comment_publisher.publish(req)
            external_id = str(response.get("id")) if isinstance(response, dict) else None
            return IntegrationResult(status="published", error=None, external_id=external_id)
        except Exception as exc:  # noqa: BLE001
            return IntegrationResult(status="failed", error=sanitize_error_text(str(exc)), external_id=None)
