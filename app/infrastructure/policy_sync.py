from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from app.domain.models import Invariant


def load_policy_yaml(path: Path) -> dict[str, Any]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Policy YAML at {path} must be a mapping")
    items = raw.get("invariants") or []
    invariants: list[Invariant] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        invariants.append(
            Invariant(
                invariant_id=str(item.get("id") or item.get("invariant_id") or ""),
                invariant_type=str(item.get("type") or item.get("invariant_type") or ""),
                summary=str(item.get("summary") or ""),
                paths=list(item.get("paths") or []),
                severity=str(item.get("severity") or "block"),
                config=dict(item.get("config") or {}),
                fix_hint=item.get("fix_hint"),
                docs_url=item.get("docs_url"),
                source="policy_yaml",
            )
        )
    return {
        "invariants": invariants,
        "llm_review": dict(raw.get("llm_review") or {"enabled": False}),
        "source_path": str(path),
    }


def export_policy_yaml(invariants: list[Invariant], llm_review: dict[str, Any] | None = None) -> str:
    payload = {
        "version": 1,
        "llm_review": llm_review or {"enabled": True},
        "invariants": [
            {
                "id": inv.invariant_id,
                "type": inv.invariant_type,
                "summary": inv.summary,
                "severity": inv.severity,
                "paths": list(inv.paths),
                **({"config": dict(inv.config)} if inv.config else {}),
                **({"fix_hint": inv.fix_hint} if inv.fix_hint else {}),
                **({"docs_url": inv.docs_url} if inv.docs_url else {}),
            }
            for inv in invariants
        ],
    }
    return yaml.safe_dump(payload, sort_keys=False)
