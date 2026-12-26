from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from app.config import settings
from app.domain.models import Invariant
from app.infrastructure.google_llm import GoogleWorkspaceLLMClient, extract_json_object


@dataclass(frozen=True)
class InvariantDraftProposal:
    invariants: Sequence[Invariant]
    summary: str
    confidence: str
    used_llm: bool
    error: str | None = None


_DRAFT_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "summary": {"type": "STRING"},
        "confidence": {"type": "STRING"},
        "invariants": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "id": {"type": "STRING"},
                    "type": {"type": "STRING"},
                    "summary": {"type": "STRING"},
                    "severity": {"type": "STRING"},
                    "paths": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "fix_hint": {"type": "STRING"},
                },
                "required": ["id", "type", "summary", "paths"],
            },
        },
    },
    "required": ["invariants"],
}


class LLMInvariantService:
    def propose(
        self,
        profile_facts: dict[str, Any],
        repo_id: str | None = None,
        repo_root: Path | None = None,
        feedback_items: Sequence[dict[str, Any]] | None = None,
    ) -> InvariantDraftProposal:
        if not settings.google_ai_workspace_api_key:
            return InvariantDraftProposal(
                invariants=[],
                summary="LLM key not configured. No draft invariants proposed.",
                confidence="none",
                used_llm=False,
            )

        repo_context = self._collect_repo_context(repo_root) if repo_root else {}
        prompt = self._build_prompt(
            profile_facts,
            repo_id=repo_id,
            repo_context=repo_context,
            feedback_items=feedback_items or [],
        )
        try:
            response = GoogleWorkspaceLLMClient().generate(
                prompt,
                response_mime_type="application/json",
                response_schema=_DRAFT_SCHEMA,
            )
            payload = extract_json_object(response.text)
            if payload is None:
                return InvariantDraftProposal(
                    invariants=[],
                    summary="LLM returned invalid JSON; draft skipped.",
                    confidence="none",
                    used_llm=True,
                    error="INVALID_JSON",
                )
            invariants = self._parse_invariants(payload)
            summary = str(payload.get("summary") or "LLM draft proposal generated from repository profile facts.")
            confidence = str(payload.get("confidence") or "low")
            return InvariantDraftProposal(
                invariants=invariants,
                summary=summary,
                confidence=confidence,
                used_llm=True,
            )
        except Exception as exc:  # noqa: BLE001
            return InvariantDraftProposal(
                invariants=[],
                summary="LLM request failed. No draft invariants proposed.",
                confidence="none",
                used_llm=True,
                error=str(exc),
            )

    def _build_prompt(
        self,
        profile_facts: dict[str, Any],
        repo_id: str | None = None,
        repo_context: dict[str, Any] | None = None,
        feedback_items: Sequence[dict[str, Any]] = (),
    ) -> str:
        repo_context = repo_context or {}
        repo_hint = f"Repository: {repo_id}\n" if repo_id else ""
        feedback_section = (
            f"Historical waivers/incidents/recurring failures (refine rules to avoid noise and catch regressions):\n{list(feedback_items)[:20]}\n"
            if feedback_items
            else ""
        )
        return (
            "Propose deterministic repository invariants for PR gating based on these profile facts.\n"
            "Allowed types: path_blocklist, path_allowlist, co_change_required, import_boundary, diff_budget, forbidden_pattern, schema_migration_guard.\n"
            "Allowed severities: block, warn, escalate.\n"
            "Return strict JSON matching the schema with key 'invariants'.\n"
            f"{repo_hint}"
            f"Profile facts: {profile_facts}\n"
            f"Repository context: {repo_context}\n"
            f"{feedback_section}"
        )

    def _parse_invariants(self, payload: dict[str, Any]) -> list[Invariant]:
        items = payload.get("invariants", [])
        if not isinstance(items, list):
            return []
        invariants: list[Invariant] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            inv_id = str(item.get("id", "")).strip()
            inv_type = str(item.get("type", "")).strip()
            if not inv_id or not inv_type:
                continue
            invariants.append(
                Invariant(
                    invariant_id=inv_id,
                    invariant_type=inv_type,
                    summary=str(item.get("summary", "")),
                    paths=list(item.get("paths") or []),
                    severity=str(item.get("severity") or "block"),
                    config=dict(item.get("config") or {}),
                    fix_hint=item.get("fix_hint"),
                    docs_url=item.get("docs_url"),
                )
            )
        return invariants

    def _collect_repo_context(self, repo_root: Path) -> dict[str, Any]:
        if not repo_root.exists():
            return {}
        file_paths = self._list_repo_files(repo_root, limit=250)
        readme = self._read_text_file(repo_root / "README.md", limit=4000)
        return {
            "file_paths": file_paths,
            "readme_excerpt": readme,
        }

    def _list_repo_files(self, repo_root: Path, limit: int) -> list[str]:
        excluded_dirs = {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache"}
        files: list[str] = []
        for path in repo_root.rglob("*"):
            if path.is_dir() and path.name in excluded_dirs:
                continue
            if not path.is_file():
                continue
            rel = str(path.relative_to(repo_root))
            if any(part in excluded_dirs for part in Path(rel).parts):
                continue
            files.append(rel)
            if len(files) >= limit:
                break
        return files

    def _read_text_file(self, path: Path, limit: int) -> str | None:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            return None
        return text[:limit]
