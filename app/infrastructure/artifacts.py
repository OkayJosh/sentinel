from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from app.config import settings


class ProfileArtifactStore:
    def __init__(self, root: str | None = None) -> None:
        self._root = Path(root or settings.artifact_root)

    def write_profile(self, repo_id: str, profile_version: str, payload: dict[str, Any]) -> str:
        repo_path = self._root / repo_id.replace("/", "_") / profile_version
        repo_path.mkdir(parents=True, exist_ok=True)
        path = repo_path / "repo_profile.json"
        with path.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
        return str(path)

    def read_profile(self, artifact_uri: str) -> dict[str, Any]:
        path = Path(artifact_uri)
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)

    def ensure_root(self) -> None:
        os.makedirs(self._root, exist_ok=True)
