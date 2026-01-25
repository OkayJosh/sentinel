from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import json

from app.config import settings
from app.domain.models import Invariant
from app.infrastructure.google_llm import GoogleWorkspaceLLMClient


@dataclass(frozen=True)
class InvariantDraftProposal:
    invariants: Sequence[Invariant]
    summary: str
    confidence: str
    used_llm: bool


class LLMInvariantService:
    def propose(
        self,
        profile_facts: dict[str, Any],
        repo_id: str | None = None,
        repo_root: Path | None = None,
    ) -> InvariantDraftProposal:
        if not settings.google_ai_workspace_api_key:
            return InvariantDraftProposal(
                invariants=[],
                summary="LLM key not configured. No draft invariants proposed.",
                confidence="none",
                used_llm=False,
            )

        repo_context = self._collect_repo_context(repo_root) if repo_root else {}
        prompt = self._build_prompt(profile_facts, repo_id=repo_id, repo_context=repo_context)
        try:
            response = GoogleWorkspaceLLMClient().generate(prompt)
            invariants = self._parse_invariants(response.text)
            summary = "LLM draft proposal generated from repository profile facts."
            return InvariantDraftProposal(
                invariants=invariants,
                summary=summary,
                confidence="low",
                used_llm=True,
            )
        except Exception:  # noqa: BLE001
            return InvariantDraftProposal(
                invariants=[],
                summary="LLM request failed. No draft invariants proposed.",
                confidence="none",
                used_llm=True,
            )

    def _build_prompt(
        self,
        profile_facts: dict[str, Any],
        repo_id: str | None = None,
        repo_context: dict[str, Any] | None = None,
    ) -> str:
        repo_context = repo_context or {}
        repo_hint = f"Repository: {repo_id}\n" if repo_id else ""
        return (
            "Propose repository invariants based on these profile facts.\n"
            "Return JSON with key 'invariants' as a list of objects with fields:\n"
            "id, type, summary, paths.\n"
            f"{repo_hint}"
            f"Profile facts: {profile_facts}\n"
            f"Repository context: {repo_context}\n"
        )

    def _parse_invariants(self, text: str) -> list[Invariant]:
        if not text:
            return []
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            return []
        items = payload.get("invariants", []) if isinstance(payload, dict) else []
        invariants = []
        for item in items:
            invariants.append(
                Invariant(
                    invariant_id=item.get("id", ""),
                    invariant_type=item.get("type", ""),
                    summary=item.get("summary", ""),
                    paths=item.get("paths", []),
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
