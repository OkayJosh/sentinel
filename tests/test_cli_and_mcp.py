from __future__ import annotations

from cli.sentinel_cli import build_parser
from mcp_server.server import handle_message


def test_mcp_initialize_and_tools_list():
    init_reply = handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init_reply["result"]["serverInfo"]["name"] == "sentinel-mcp"

    list_reply = handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = {t["name"] for t in list_reply["result"]["tools"]}
    assert names == {"query_invariants", "explain_repo_profile", "dry_run_pr_check", "get_telemetry"}

    assert handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    unknown = handle_message({"jsonrpc": "2.0", "id": 3, "method": "nope"})
    assert unknown["error"]["code"] == -32601


def test_cli_parser_subcommands():
    parser = build_parser()
    args = parser.parse_args(["check", "--repo", "org/repo", "--files", "a.py", "b.py"])
    assert args.command == "check"
    assert args.repo == "org/repo"
    assert args.files == ["a.py", "b.py"]
