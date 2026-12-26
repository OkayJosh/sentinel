"""Zero-dependency MCP (Model Context Protocol) stdio server for Sentinel.

Exposes deterministic guardrails to AI coding agents via JSON-RPC 2.0:
  - query_invariants
  - explain_repo_profile
  - dry_run_pr_check
  - get_telemetry
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any
from urllib import error, request

SENTINEL_URL = os.getenv("SENTINEL_URL", "http://localhost:8091").rstrip("/")
SENTINEL_API_KEY = os.getenv("SENTINEL_API_KEY", "")

TOOLS: list[dict[str, Any]] = [
    {
        "name": "query_invariants",
        "description": "Fetch the active deterministic invariants and org baseline rules for a repository before editing code.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_id": {"type": "string", "description": "Repository identifier (org/repo)"},
            },
            "required": ["repo_id"],
        },
    },
    {
        "name": "explain_repo_profile",
        "description": "Fetch the latest published architectural profile (import graph, manifests, sensitive paths, test map, CODEOWNERS).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_id": {"type": "string", "description": "Repository identifier (org/repo)"},
            },
            "required": ["repo_id"],
        },
    },
    {
        "name": "dry_run_pr_check",
        "description": "Validate proposed changed_files and optional diff_text against Sentinel invariants before opening a PR. Returns structured remediation hints.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_id": {"type": "string"},
                "base_sha": {"type": "string"},
                "head_sha": {"type": "string"},
                "changed_files": {"type": "array", "items": {"type": "string"}},
                "diff_text": {"type": "string"},
                "agent_name": {"type": "string"},
            },
            "required": ["repo_id", "base_sha", "changed_files"],
        },
    },
    {
        "name": "get_telemetry",
        "description": "Fetch PR review pass/block/retry telemetry segmented by human vs coding agent actor.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_id": {"type": "string"},
            },
        },
    },
]


def _http_call(path: str, method: str = "GET", payload: dict | None = None) -> Any:
    url = SENTINEL_URL + path
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if SENTINEL_API_KEY:
        req.add_header("Authorization", f"Bearer {SENTINEL_API_KEY}")
    try:
        with request.urlopen(req, timeout=20) as resp:  # noqa: S310
            return json.loads(resp.read().decode("utf-8"))
    except error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        return {"error": f"HTTP {exc.code}", "detail": body}


def execute_tool(name: str, arguments: dict[str, Any]) -> Any:
    if name == "query_invariants":
        return _http_call(f"/policies/repositories/{arguments['repo_id']}/active")
    if name == "explain_repo_profile":
        return _http_call(f"/profiles/repositories/{arguments['repo_id']}/latest")
    if name == "dry_run_pr_check":
        payload = {
            "event_type": "pull_request",
            "repo_id": arguments["repo_id"],
            "pr_number": 0,
            "base_sha": arguments["base_sha"],
            "head_sha": arguments.get("head_sha") or "PREFLIGHT",
            "changed_files": arguments.get("changed_files") or [],
            "diff_text": arguments.get("diff_text"),
            "actor_type": "agent",
            "agent_name": arguments.get("agent_name"),
            "dry_run": True,
        }
        return _http_call("/reviews/pull-requests", method="POST", payload=payload)
    if name == "get_telemetry":
        repo_id = arguments.get("repo_id")
        return _http_call(f"/reviews/telemetry?repo_id={repo_id}" if repo_id else "/reviews/telemetry")
    raise ValueError(f"Unknown tool: {name}")


def handle_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "sentinel-mcp", "version": "1.0.0"},
            },
        }
    if method == "notifications/initialized":
        return None
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        tool_name = params.get("name", "")
        arguments = params.get("arguments") or {}
        try:
            output = execute_tool(tool_name, arguments)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(output, indent=2)}],
                    "isError": False,
                },
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": str(exc)}],
                    "isError": True,
                },
            }
    if msg_id is not None:
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
    return None


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        reply = handle_message(msg)
        if reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
