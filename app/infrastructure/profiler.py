from __future__ import annotations

import hashlib
import json
import os
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from app.config import settings


def generate_profile(repo_id: str, base_sha: str) -> dict[str, Any]:
    if settings.profiling_mode == "filesystem":
        repo_root = _resolve_repo_path(repo_id)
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


def _profile_from_filesystem(repo_id: str, base_sha: str, repo_root: Path) -> dict[str, Any]:
    files = [
        str(path.relative_to(repo_root))
        for path in repo_root.rglob("*")
        if path.is_file()
    ]
    ext_counts = Counter(Path(path).suffix or "<none>" for path in files)
    top_dirs = Counter(path.split(os.sep)[0] for path in files if os.sep in path)

    return {
        "repo_id": repo_id,
        "base_sha": base_sha,
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "facts": {
            "mode": "filesystem",
            "file_count": len(files),
            "extensions": dict(ext_counts.most_common(20)),
            "top_level_dirs": dict(top_dirs.most_common(20)),
        },
    }


def compute_facts_hash(payload: dict[str, Any]) -> str:
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
    return digest


def _resolve_repo_path(repo_id: str) -> Path | None:
    repo_root = os.getenv("REPO_ROOT")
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
