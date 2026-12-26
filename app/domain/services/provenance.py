from __future__ import annotations

from app.domain.models import ActorProvenance

_AGENT_TOKENS = {
    "copilot": "copilot",
    "claude": "claude",
    "codex": "codex",
    "cursor": "cursor",
    "devin": "devin",
    "sweep": "sweep",
    "renovate": "renovate",
    "dependabot": "dependabot",
    "gemini": "gemini",
    "antigravity": "antigravity",
}


def detect_actor_provenance(
    *,
    explicit_actor_type: str | None = None,
    actor_name: str | None = None,
    agent_name: str | None = None,
    branch_name: str | None = None,
    commit_messages: list[str] | None = None,
    labels: list[str] | None = None,
) -> ActorProvenance:
    signals: list[str] = []
    detected_agent = agent_name

    if explicit_actor_type in {"human", "agent"}:
        signals.append(f"explicit:{explicit_actor_type}")
        return ActorProvenance(
            actor_type=explicit_actor_type,
            actor_name=actor_name,
            agent_name=detected_agent,
            signals=signals,
        )

    haystacks = [
        ("actor", actor_name or ""),
        ("branch", branch_name or ""),
        ("label", " ".join(labels or [])),
        ("trailer", " ".join(commit_messages or [])),
    ]
    for source, text in haystacks:
        lower = text.lower()
        if not lower:
            continue
        if "[bot]" in lower or "co-authored-by: claude" in lower or "generated-by:" in lower:
            signals.append(f"{source}:bot_marker")
        for token, canonical in _AGENT_TOKENS.items():
            if token in lower:
                detected_agent = detected_agent or canonical
                signals.append(f"{source}:{canonical}")

    if detected_agent or signals:
        return ActorProvenance(
            actor_type="agent",
            actor_name=actor_name,
            agent_name=detected_agent or "unknown-agent",
            signals=sorted(set(signals)),
        )

    if actor_name:
        return ActorProvenance(
            actor_type="human",
            actor_name=actor_name,
            agent_name=None,
            signals=["default:human_actor"],
        )

    return ActorProvenance(actor_type="unknown", actor_name=None, agent_name=None, signals=[])
