from __future__ import annotations

import ast
import re
from fnmatch import fnmatch
from typing import Iterable, Sequence

from app.domain.models import Invariant, ReviewFinding


class InvariantEvaluationService:
    """Deterministic evaluator supporting 7 typed invariant rules plus analyzer findings."""

    def evaluate(
        self,
        changed_files: Sequence[str],
        invariants: Sequence[Invariant],
        profile_facts: dict,
        *,
        diff_text: str | None = None,
        file_contents: dict[str, str] | None = None,
    ) -> list[ReviewFinding]:
        findings: list[ReviewFinding] = []
        contents = file_contents or {}
        for invariant in invariants:
            t = invariant.invariant_type
            if t == "path_blocklist":
                findings.extend(self._eval_blocklist(invariant, changed_files))
            elif t == "path_allowlist":
                findings.extend(self._eval_allowlist(invariant, changed_files))
            elif t == "co_change_required":
                findings.extend(self._eval_co_change(invariant, changed_files, profile_facts))
            elif t == "import_boundary":
                findings.extend(self._eval_import_boundary(invariant, changed_files, profile_facts, contents))
            elif t == "diff_budget":
                findings.extend(self._eval_diff_budget(invariant, changed_files, diff_text))
            elif t == "forbidden_pattern":
                findings.extend(self._eval_forbidden_pattern(invariant, changed_files, diff_text, contents))
            elif t == "schema_migration_guard":
                findings.extend(self._eval_schema_migration_guard(invariant, changed_files, diff_text, profile_facts))
        return findings

    def _finding(
        self,
        invariant: Invariant,
        default_summary: str,
        evidence: Sequence[str],
        *,
        default_hint: str,
        line_ranges: Sequence[str] = (),
    ) -> ReviewFinding:
        return ReviewFinding(
            invariant_id=invariant.invariant_id,
            summary=invariant.summary or default_summary,
            evidence=list(evidence)[:20],
            severity=invariant.severity or "block",
            rule_type=invariant.invariant_type,
            line_ranges=list(line_ranges)[:20],
            fix_hint=invariant.fix_hint or default_hint,
            docs_url=invariant.docs_url,
        )

    def _eval_blocklist(self, invariant: Invariant, changed_files: Sequence[str]) -> list[ReviewFinding]:
        matched = self._match_any(changed_files, invariant.paths)
        if not matched:
            return []
        return [
            self._finding(
                invariant,
                "Blocked path change",
                matched,
                default_hint=f"Revert edits to protected paths matching {list(invariant.paths)} or request an explicit waiver.",
            )
        ]

    def _eval_allowlist(self, invariant: Invariant, changed_files: Sequence[str]) -> list[ReviewFinding]:
        if not invariant.paths:
            return []
        outside = [path for path in changed_files if not self._matches(path, invariant.paths)]
        if not outside:
            return []
        return [
            self._finding(
                invariant,
                "Change outside allowlist",
                outside,
                default_hint=f"Restrict changes to approved path patterns: {list(invariant.paths)}.",
            )
        ]

    def _eval_co_change(
        self,
        invariant: Invariant,
        changed_files: Sequence[str],
        profile_facts: dict,
    ) -> list[ReviewFinding]:
        cfg = invariant.config or {}
        trigger_patterns = cfg.get("when_changed") or list(invariant.paths)
        required_patterns = cfg.get("require_changed") or []
        triggered = self._match_any(changed_files, trigger_patterns)
        if not triggered:
            return []

        if required_patterns:
            if not self._match_any(changed_files, required_patterns):
                return [
                    self._finding(
                        invariant,
                        "Required companion files were not updated",
                        triggered,
                        default_hint=f"Update at least one file matching {required_patterns} alongside changes to {triggered[:3]}.",
                    )
                ]
            return []

        # If no explicit require_changed, leverage profiled test_map!
        test_map = profile_facts.get("test_map") or {}
        missing_tests: list[str] = []
        changed_set = set(changed_files)
        for path in triggered:
            mapped_tests = test_map.get(path) or []
            if mapped_tests and not (changed_set & set(mapped_tests)):
                missing_tests.append(f"{path} -> {mapped_tests[0]}")
        if missing_tests:
            return [
                self._finding(
                    invariant,
                    "Source file changed without corresponding test update",
                    missing_tests,
                    default_hint="Update or add tests mapped to the modified source files.",
                )
            ]
        return []

    def _eval_import_boundary(
        self,
        invariant: Invariant,
        changed_files: Sequence[str],
        profile_facts: dict,
        file_contents: dict[str, str],
    ) -> list[ReviewFinding]:
        cfg = invariant.config or {}
        source_patterns = cfg.get("from_paths") or list(invariant.paths)
        forbidden_targets = cfg.get("forbid_imports") or []
        if not forbidden_targets:
            return []

        import_graph = profile_facts.get("import_graph") or {}
        violations: list[str] = []
        for path in self._match_any(changed_files, source_patterns):
            imports: list[str] = []
            if path in file_contents and path.endswith(".py"):
                imports = _extract_python_imports(file_contents[path])
            else:
                imports = list(import_graph.get(path) or [])
            for imp in imports:
                if any(imp == target or imp.startswith(target + ".") or fnmatch(imp, target) for target in forbidden_targets):
                    violations.append(f"{path} imports {imp}")
        if not violations:
            return []
        return [
            self._finding(
                invariant,
                "Forbidden cross-layer import detected",
                violations,
                default_hint=f"Remove imports matching {forbidden_targets} from files under {source_patterns} to preserve architectural boundaries.",
            )
        ]

    def _eval_diff_budget(
        self,
        invariant: Invariant,
        changed_files: Sequence[str],
        diff_text: str | None,
    ) -> list[ReviewFinding]:
        cfg = invariant.config or {}
        max_files = cfg.get("max_files")
        max_lines = cfg.get("max_changed_lines")
        evidence: list[str] = []
        if max_files is not None and len(changed_files) > int(max_files):
            evidence.append(f"changed_files={len(changed_files)} > max_files={max_files}")
        if max_lines is not None and diff_text:
            changed_lines = sum(
                1 for line in diff_text.splitlines()
                if (line.startswith("+") and not line.startswith("+++"))
                or (line.startswith("-") and not line.startswith("---"))
            )
            if changed_lines > int(max_lines):
                evidence.append(f"changed_lines={changed_lines} > max_changed_lines={max_lines}")
        if not evidence:
            return []
        return [
            self._finding(
                invariant,
                "PR exceeds configured diff budget",
                evidence,
                default_hint="Split the PR into smaller, focused changes within the repository diff budget.",
            )
        ]

    def _eval_forbidden_pattern(
        self,
        invariant: Invariant,
        changed_files: Sequence[str],
        diff_text: str | None,
        file_contents: dict[str, str],
    ) -> list[ReviewFinding]:
        cfg = invariant.config or {}
        patterns = cfg.get("patterns") or []
        if not patterns:
            return []
        scoped_files = self._match_any(changed_files, invariant.paths) if invariant.paths else list(changed_files)
        compiled = [(p, re.compile(p)) for p in patterns]
        hits: list[str] = []
        line_ranges: list[str] = []

        if diff_text:
            current_file = "<diff>"
            line_no = 0
            for raw_line in diff_text.splitlines():
                if raw_line.startswith("+++ b/"):
                    current_file = raw_line[6:].strip()
                    line_no = 0
                    continue
                if raw_line.startswith("@@"):
                    match = re.search(r"\+(\d+)", raw_line)
                    line_no = int(match.group(1)) - 1 if match else 0
                    continue
                if raw_line.startswith("+") and not raw_line.startswith("+++"):
                    line_no += 1
                    if invariant.paths and not self._matches(current_file, invariant.paths):
                        continue
                    added = raw_line[1:]
                    for pat_str, regex in compiled:
                        if regex.search(added):
                            hits.append(f"{current_file}:{line_no} matched /{pat_str}/")
                            line_ranges.append(f"{current_file}:{line_no}")
        else:
            for path in scoped_files:
                text = file_contents.get(path)
                if not text:
                    continue
                for idx, line in enumerate(text.splitlines(), start=1):
                    for pat_str, regex in compiled:
                        if regex.search(line):
                            hits.append(f"{path}:{idx} matched /{pat_str}/")
                            line_ranges.append(f"{path}:{idx}")
        if not hits:
            return []
        return [
            self._finding(
                invariant,
                "Forbidden code pattern introduced",
                hits,
                default_hint=f"Remove or replace added lines matching forbidden patterns: {patterns}.",
                line_ranges=line_ranges,
            )
        ]

    def _eval_schema_migration_guard(
        self,
        invariant: Invariant,
        changed_files: Sequence[str],
        diff_text: str | None,
        profile_facts: dict,
    ) -> list[ReviewFinding]:
        cfg = invariant.config or {}
        migration_dirs = cfg.get("migration_dirs") or profile_facts.get("migration_dirs") or ["migrations", "alembic"]
        migration_files = [
            f for f in changed_files
            if any(f.startswith(d.rstrip("/") + "/") or f"/{d.strip('/')}/" in f for d in migration_dirs)
        ]
        if not migration_files:
            return []

        destructive_re = re.compile(
            r"\b(DROP\s+TABLE|DROP\s+COLUMN|TRUNCATE\s+TABLE|op\.drop_table|op\.drop_column)\b",
            re.IGNORECASE,
        )
        require_downgrade = bool(cfg.get("require_downgrade", True))
        issues: list[str] = []
        if diff_text and destructive_re.search(diff_text):
            issues.append("Destructive schema operation detected in migration diff")
        if diff_text and require_downgrade and "def downgrade" not in diff_text and "ROLLBACK" not in diff_text.upper():
            # Only flag if a new upgrade() is added without downgrade()
            if "def upgrade" in diff_text:
                issues.append("Migration defines upgrade() without a downgrade() path")
        if not issues and cfg.get("always_escalate", False):
            issues.extend(migration_files)
        if not issues:
            return []
        return [
            self._finding(
                invariant,
                "Unsafe database migration change detected",
                issues + migration_files[:5],
                default_hint="Avoid destructive DROP/TRUNCATE operations without expand/contract rollout, and include a reversible downgrade().",
            )
        ]

    def _match_any(self, changed_files: Sequence[str], patterns: Iterable[str]) -> list[str]:
        return [path for path in changed_files if self._matches(path, patterns)]

    def _matches(self, path: str, patterns: Iterable[str]) -> bool:
        return any(fnmatch(path, pattern) for pattern in patterns)


def _extract_python_imports(source: str) -> list[str]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if module:
                imports.add(module)
    return sorted(imports)
