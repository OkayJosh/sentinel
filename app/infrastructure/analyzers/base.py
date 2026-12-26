from __future__ import annotations

import json
import shutil
import subprocess
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Sequence

from app.config import settings
from app.domain.models import ReviewFinding


class StaticAnalyzerAdapter(ABC):
    name: str

    @abstractmethod
    def is_available(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def run(self, repo_root: Path, changed_files: Sequence[str], *, timeout: int = 60) -> list[ReviewFinding]:
        raise NotImplementedError


class SemgrepAdapter(StaticAnalyzerAdapter):
    name = "semgrep"

    def is_available(self) -> bool:
        return shutil.which("semgrep") is not None

    def run(self, repo_root: Path, changed_files: Sequence[str], *, timeout: int = 60) -> list[ReviewFinding]:
        targets = [f for f in changed_files if (repo_root / f).is_file()]
        if not targets or not self.is_available():
            return []
        cmd = ["semgrep", "--json", "--quiet", "--config", "auto", *targets]
        try:
            proc = subprocess.run(
                cmd, cwd=str(repo_root), capture_output=True, text=True, timeout=timeout, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return []
        try:
            payload = json.loads(proc.stdout or "{}")
        except json.JSONDecodeError:
            return []
        findings: list[ReviewFinding] = []
        for item in payload.get("results", []):
            check_id = str(item.get("check_id", "semgrep-finding"))
            path = str(item.get("path", ""))
            start_line = item.get("start", {}).get("line", 1)
            msg = item.get("extra", {}).get("message", "Semgrep finding")
            sev_raw = str(item.get("extra", {}).get("severity", "WARNING")).upper()
            severity = "block" if sev_raw == "ERROR" else "warn"
            findings.append(
                ReviewFinding(
                    invariant_id=f"semgrep:{check_id}",
                    summary=msg,
                    evidence=[f"{path}:{start_line}"],
                    severity=severity,
                    rule_type="external_analyzer:semgrep",
                    line_ranges=[f"{path}:{start_line}"],
                    fix_hint=f"Resolve Semgrep rule '{check_id}' at {path}:{start_line}.",
                )
            )
        return findings


class RuffAdapter(StaticAnalyzerAdapter):
    name = "ruff"

    def is_available(self) -> bool:
        return shutil.which("ruff") is not None

    def run(self, repo_root: Path, changed_files: Sequence[str], *, timeout: int = 60) -> list[ReviewFinding]:
        targets = [f for f in changed_files if f.endswith(".py") and (repo_root / f).is_file()]
        if not targets or not self.is_available():
            return []
        cmd = ["ruff", "check", "--output-format", "json", *targets]
        try:
            proc = subprocess.run(
                cmd, cwd=str(repo_root), capture_output=True, text=True, timeout=timeout, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return []
        try:
            results = json.loads(proc.stdout or "[]")
        except json.JSONDecodeError:
            return []
        findings: list[ReviewFinding] = []
        for item in results:
            code = str(item.get("code", "RUFF"))
            filename = str(item.get("filename", ""))
            rel = filename.replace(str(repo_root) + "/", "")
            row = item.get("location", {}).get("row", 1)
            findings.append(
                ReviewFinding(
                    invariant_id=f"ruff:{code}",
                    summary=str(item.get("message", "Ruff violation")),
                    evidence=[f"{rel}:{row}"],
                    severity="warn",
                    rule_type="external_analyzer:ruff",
                    line_ranges=[f"{rel}:{row}"],
                    fix_hint=f"Fix Ruff rule '{code}' at {rel}:{row} or run `ruff check --fix {rel}`.",
                )
            )
        return findings


def run_enabled_analyzers(
    repo_root: Path | None,
    changed_files: Sequence[str],
    adapters: Sequence[StaticAnalyzerAdapter] | None = None,
) -> list[ReviewFinding]:
    if not settings.analyzers_enabled or repo_root is None or not repo_root.exists():
        return []
    active_adapters = adapters if adapters is not None else [SemgrepAdapter(), RuffAdapter()]
    findings: list[ReviewFinding] = []
    for adapter in active_adapters:
        if adapter.is_available():
            findings.extend(
                adapter.run(repo_root, changed_files, timeout=settings.analyzer_timeout_seconds)
            )
    return findings
