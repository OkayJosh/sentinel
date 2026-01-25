from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

from app.config import settings
from app.infrastructure.google_llm import GoogleWorkspaceLLMClient


@dataclass(frozen=True)
class LLMReviewFinding:
    summary: str
    evidence: Sequence[str]
    severity: str


@dataclass(frozen=True)
class LLMReviewResult:
    summary: str
    findings: list[LLMReviewFinding]
    enabled: bool


class LLMReviewService:
    def review(self, context: dict[str, Any], config: dict[str, Any]) -> LLMReviewResult:
        enabled = bool(config.get("enabled", False))
        if not enabled:
            return LLMReviewResult(summary="LLM review disabled by policy.", findings=[], enabled=False)

        changed_files = context.get("changed_files", [])
        diff_text = context.get("diff_text")
        summary = "LLM review placeholder: configure an external provider for real analysis."
        findings: list[LLMReviewFinding] = []
        if settings.google_ai_workspace_api_key:
            prompt = self._build_prompt(context)
            try:
                response = GoogleWorkspaceLLMClient().generate(prompt)
                summary = response.text or summary
            except Exception:  # noqa: BLE001
                summary = "LLM request failed; proceeding with deterministic checks only."
        if changed_files:
            findings.append(
                LLMReviewFinding(
                    summary="Review requested for changed files.",
                    evidence=list(changed_files)[:10],
                    severity="info",
                )
            )
        if diff_text:
            findings.append(
                LLMReviewFinding(
                    summary="Diff text supplied for LLM review.",
                    evidence=["diff_text"],
                    severity="info",
                )
            )
        return LLMReviewResult(summary=summary, findings=findings, enabled=True)

    def _build_prompt(self, context: dict[str, Any]) -> str:
        diff_text = context.get("diff_text") or ""
        changed_files = context.get("changed_files") or []
        profile_facts = context.get("profile_facts") or {}
        invariants = context.get("invariants") or []
        return (
            "You are an internal reviewer. Provide non-authoritative analysis of PR risks.\n"
            "Never decide merge outcomes. Use cautious language.\n\n"
            f"Changed files: {changed_files}\n"
            f"Invariants (per-repo policy): {invariants}\n"
            f"Profile facts: {profile_facts}\n"
            f"Diff:\n{diff_text}\n"
        )

    def format_comment(
        self,
        context: dict[str, Any],
        result: LLMReviewResult,
        invariant_ids: Sequence[str],
        profile_facts: dict[str, Any] | None = None,
    ) -> str:
        repo_id = context.get("repo_id", "unknown")
        pr_number = context.get("pr_number", "unknown")
        diff_text = context.get("diff_text")
        uncertainty = "Uncertainty: Limited context; conclusions are advisory."
        invariant_line = (
            f"Invariants referenced: {', '.join(invariant_ids) if invariant_ids else 'none'}."
        )
        diff_scope = "Diff scope: provided." if diff_text else "Diff scope: not provided."
        profile_summary = ""
        if profile_facts:
            top_dirs = profile_facts.get("top_level_dirs")
            if isinstance(top_dirs, dict):
                top_items = ", ".join(list(top_dirs.keys())[:5])
                profile_summary = f"Profile context: top-level dirs include {top_items}."
        lines = [
            f"LLM Review (advisory) for {repo_id} PR #{pr_number}",
            "",
            "This analysis is non-authoritative and does not affect merge decisions.",
            diff_scope,
            profile_summary,
            invariant_line,
            uncertainty,
            "",
            f"Summary: {result.summary}",
        ]
        if result.findings:
            lines.append("")
            lines.append("Findings (advisory):")
            for finding in result.findings:
                lines.append(f"- {finding.summary} (severity: {finding.severity})")
        return "\n".join(lines)
