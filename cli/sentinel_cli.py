"""Sentinel pre-flight CLI for humans and AI coding agents."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from typing import Any
from urllib import error, request


def _api_request(base_url: str, path: str, method: str = "GET", payload: dict | None = None, api_key: str | None = None) -> Any:
    url = base_url.rstrip("/") + path
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if api_key:
        req.add_header("Authorization", f"Bearer {api_key}")
    try:
        with request.urlopen(req, timeout=20) as resp:  # noqa: S310
            text = resp.read().decode("utf-8")
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return text
    except error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"HTTP {exc.code}: {body}") from exc


def _git_changed_files(base_ref: str) -> list[str]:
    out = subprocess.check_output(["git", "diff", "--name-only", base_ref], text=True)
    return [line.strip() for line in out.splitlines() if line.strip()]


def _git_diff(base_ref: str) -> str:
    return subprocess.check_output(["git", "diff", base_ref], text=True)


def _git_rev(ref: str) -> str:
    return subprocess.check_output(["git", "rev-parse", ref], text=True).strip()


def cmd_check(args: argparse.Namespace) -> int:
    changed_files = args.files if args.files else _git_changed_files(args.base)
    diff_text = _git_diff(args.base) if not args.files else None
    base_sha = args.base_sha or _git_rev(args.base)
    head_sha = args.head_sha or _git_rev("HEAD")
    payload = {
        "event_type": "pull_request",
        "repo_id": args.repo,
        "pr_number": args.pr,
        "head_sha": head_sha,
        "base_sha": base_sha,
        "changed_files": changed_files,
        "diff_text": diff_text,
        "actor_type": args.actor_type,
        "agent_name": args.agent_name,
        "dry_run": True,
    }
    res = _api_request(args.url, "/reviews/pull-requests", method="POST", payload=payload, api_key=args.api_key)
    print(json.dumps(res, indent=2))
    return 1 if res.get("blocking") else 0


def cmd_invariants(args: argparse.Namespace) -> int:
    res = _api_request(args.url, f"/policies/repositories/{args.repo}/active", api_key=args.api_key)
    print(json.dumps(res, indent=2))
    return 0


def cmd_profile(args: argparse.Namespace) -> int:
    res = _api_request(args.url, f"/profiles/repositories/{args.repo}/latest", api_key=args.api_key)
    print(json.dumps(res, indent=2))
    return 0


def cmd_telemetry(args: argparse.Namespace) -> int:
    suffix = f"?repo_id={args.repo}" if args.repo else ""
    res = _api_request(args.url, f"/reviews/telemetry{suffix}", api_key=args.api_key)
    print(json.dumps(res, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sentinel", description="Sentinel PR Gate pre-flight CLI")
    parser.add_argument("--url", default=os.getenv("SENTINEL_URL", "http://localhost:8091"))
    parser.add_argument("--api-key", default=os.getenv("SENTINEL_API_KEY"))

    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="Run a dry-run pre-flight check against local git diff")
    p_check.add_argument("--repo", required=True, help="Repository ID (e.g. org/repo)")
    p_check.add_argument("--base", default="origin/main", help="Git base ref for diff")
    p_check.add_argument("--base-sha", default=None)
    p_check.add_argument("--head-sha", default=None)
    p_check.add_argument("--pr", type=int, default=0)
    p_check.add_argument("--files", nargs="*", help="Explicit changed files list")
    p_check.add_argument("--actor-type", default="agent")
    p_check.add_argument("--agent-name", default=os.getenv("SENTINEL_AGENT_NAME"))
    p_check.set_defaults(func=cmd_check)

    p_inv = sub.add_parser("invariants", help="Show active invariants for a repository")
    p_inv.add_argument("--repo", required=True)
    p_inv.set_defaults(func=cmd_invariants)

    p_prof = sub.add_parser("profile", help="Inspect latest published repository profile")
    p_prof.add_argument("--repo", required=True)
    p_prof.set_defaults(func=cmd_profile)

    p_tel = sub.add_parser("telemetry", help="Show human vs agent review telemetry")
    p_tel.add_argument("--repo", default=None)
    p_tel.set_defaults(func=cmd_telemetry)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
