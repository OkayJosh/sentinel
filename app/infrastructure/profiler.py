from __future__ import annotations

import ast
import hashlib
import json
import os
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from app.config import settings

_EXCLUDED_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", "dist", "build"}
_MANIFEST_FILES = {
    "pyproject.toml", "requirements.txt", "requirements-dev.txt", "setup.py", "setup.cfg",
    "package.json", "tsconfig.json", "go.mod", "Cargo.toml", "pom.xml", "build.gradle",
    "Dockerfile", "docker-compose.yml", "docker-compose.yaml", "docker-compose-dev.yaml",
    ".sentinel/policy.yaml",
}
_JS_IMPORT_RE = re.compile(r"""(?:import\s+.*?\s+from\s+|require\(\s*)['"]([^'"]+)['"]""")
_GO_IMPORT_RE = re.compile(r"""^\s*"([^"]+)"\s*$""")
_FASTAPI_ROUTE_RE = re.compile(r"""@\w+\.(get|post|put|patch|delete)\(\s*['"]([^'"]+)['"]""")


def generate_profile(repo_id: str, base_sha: str, repo_root_override: Path | None = None) -> dict[str, Any]:
    if repo_root_override is not None and repo_root_override.exists():
        return _profile_from_filesystem(repo_id, base_sha, repo_root_override)
    if settings.profiling_mode == "filesystem":
        repo_root = resolve_repo_path(repo_id)
        if repo_root is not None and repo_root.exists():
            return _profile_from_filesystem(repo_id, base_sha, repo_root)

    return _profile_stub(repo_id, base_sha)


def _profile_stub(repo_id: str, base_sha: str) -> dict[str, Any]:
    return {
        "repo_id": repo_id,
        "base_sha": base_sha,
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "facts": {
            "mode": "stub",
            "note": "Stub profile generated without repository access.",
        },
    }


def _iter_repo_files(repo_root: Path) -> list[str]:
    files: list[str] = []
    for root, dirnames, filenames in os.walk(repo_root):
        dirnames[:] = sorted(d for d in dirnames if d not in _EXCLUDED_DIRS)
        for filename in sorted(filenames):
            full = Path(root) / filename
            if full.is_file():
                rel = str(full.relative_to(repo_root)).replace("\\", "/")
                files.append(rel)
    return files


def _read_text_safe(path: Path, max_bytes: int = 200_000) -> str | None:
    try:
        if path.stat().st_size > max_bytes:
            return None
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None


def _profile_from_filesystem(repo_id: str, base_sha: str, repo_root: Path) -> dict[str, Any]:
    files = _iter_repo_files(repo_root)
    ext_counts = Counter(Path(path).suffix or "<none>" for path in files)
    top_dirs = Counter(path.split("/")[0] for path in files if "/" in path)

    manifests = [f for f in files if f in _MANIFEST_FILES or Path(f).name in _MANIFEST_FILES]
    ci_workflows = [f for f in files if f.startswith(".github/workflows/") and f.endswith((".yml", ".yaml"))]
    migration_dirs = sorted({
        str(Path(f).parent).replace("\\", "/")
        for f in files
        if any(seg in {"migrations", "alembic"} for seg in Path(f).parts)
    })
    codeowners = _parse_codeowners(repo_root, files)
    test_files = [
        f for f in files
        if "/tests/" in f or f.startswith("tests/") or Path(f).name.startswith("test_") or ".test." in f or ".spec." in f
    ]
    source_files = [f for f in files if f not in set(test_files)]
    test_map = _build_test_map(source_files, test_files)
    import_graph, api_routes, openapi_specs = _extract_architecture(repo_root, files)
    structural_files = sorted(set(manifests + ci_workflows + codeowners.get("files", []) + openapi_specs))

    return {
        "repo_id": repo_id,
        "base_sha": base_sha,
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "facts": {
            "mode": "filesystem",
            "file_count": len(files),
            "extensions": dict(ext_counts.most_common(20)),
            "top_level_dirs": dict(top_dirs.most_common(20)),
            "manifests": manifests,
            "ci_workflows": ci_workflows,
            "migration_dirs": migration_dirs,
            "openapi_specs": openapi_specs,
            "api_routes": api_routes[:100],
            "codeowners": codeowners.get("entries", []),
            "test_files_count": len(test_files),
            "test_map": test_map,
            "import_graph": import_graph,
            "structural_files": structural_files,
            "sensitive_paths": _detect_sensitive_paths(files),
        },
    }


def _parse_codeowners(repo_root: Path, files: list[str]) -> dict[str, Any]:
    candidates = [f for f in files if f in {"CODEOWNERS", ".github/CODEOWNERS", "docs/CODEOWNERS"}]
    entries: list[dict[str, Any]] = []
    for rel in candidates:
        text = _read_text_safe(repo_root / rel)
        if not text:
            continue
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            parts = stripped.split()
            if len(parts) >= 2:
                entries.append({"pattern": parts[0], "owners": parts[1:]})
    return {"files": candidates, "entries": entries[:100]}


def _build_test_map(source_files: list[str], test_files: list[str]) -> dict[str, list[str]]:
    test_index: dict[str, list[str]] = {}
    for tf in test_files:
        stem = Path(tf).stem
        for prefix in ("test_",):
            if stem.startswith(prefix):
                stem = stem[len(prefix):]
        for suffix in ("_test", ".test", ".spec"):
            if stem.endswith(suffix):
                stem = stem[: -len(suffix)]
        test_index.setdefault(stem.lower(), []).append(tf)

    mapping: dict[str, list[str]] = {}
    for sf in source_files:
        if Path(sf).suffix not in {".py", ".ts", ".tsx", ".js", ".jsx", ".go"}:
            continue
        stem = Path(sf).stem.lower()
        if stem in test_index:
            mapping[sf] = sorted(test_index[stem])
        if len(mapping) >= 200:
            break
    return mapping


def _extract_architecture(
    repo_root: Path, files: list[str]
) -> tuple[dict[str, list[str]], list[dict[str, str]], list[str]]:
    import_graph: dict[str, list[str]] = {}
    api_routes: list[dict[str, str]] = []
    openapi_specs: list[str] = []

    for rel in files:
        lower = rel.lower()
        if lower.endswith(("openapi.yaml", "openapi.yml", "openapi.json", "swagger.yaml", "swagger.json")):
            openapi_specs.append(rel)

        suffix = Path(rel).suffix
        if suffix not in {".py", ".ts", ".tsx", ".js", ".jsx", ".go"}:
            continue
        text = _read_text_safe(repo_root / rel)
        if text is None:
            continue

        if suffix == ".py":
            imports = _python_imports(text)
            for method, route in _FASTAPI_ROUTE_RE.findall(text):
                api_routes.append({"method": method.upper(), "path": route, "file": rel})
        elif suffix in {".ts", ".tsx", ".js", ".jsx"}:
            imports = sorted(set(_JS_IMPORT_RE.findall(text)))
        else:
            imports = _go_imports(text)

        if imports:
            import_graph[rel] = imports[:50]
        if len(import_graph) >= 500:
            break

    return import_graph, api_routes, openapi_specs


def _python_imports(source: str) -> list[str]:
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
            prefix = "." * (node.level or 0)
            module = node.module or ""
            imports.add(f"{prefix}{module}" if (prefix or module) else "")
    imports.discard("")
    return sorted(imports)


def _go_imports(source: str) -> list[str]:
    imports: set[str] = set()
    in_block = False
    for line in source.splitlines():
        stripped = line.strip()
        if stripped.startswith("import ("):
            in_block = True
            continue
        if in_block and stripped == ")":
            in_block = False
            continue
        if in_block:
            match = _GO_IMPORT_RE.match(stripped)
            if match:
                imports.add(match.group(1))
        elif stripped.startswith("import "):
            match = _GO_IMPORT_RE.match(stripped[len("import "):].strip())
            if match:
                imports.add(match.group(1))
    return sorted(imports)


def _detect_sensitive_paths(files: list[str]) -> list[str]:
    keywords = ("auth", "billing", "payment", "security", "crypto", "secret", "migration", "infra", "terraform", "k8s")
    return [f for f in files if any(kw in f.lower() for kw in keywords)][:100]


def compute_facts_hash(payload: dict[str, Any]) -> str:
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
    return digest


def resolve_repo_path(repo_id: str) -> Path | None:
    repo_root = os.getenv("REPO_ROOT") or settings.repo_root
    if not repo_root:
        return None
    normalized = repo_id.replace("/", "_")
    candidate = Path(repo_root) / normalized
    if candidate.exists():
        return candidate
    candidate = Path(repo_root) / repo_id
    if candidate.exists():
        return candidate
    return None
