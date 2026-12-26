<!-- Hosted docs: https://sentinel.etentlabs.com/docs | Local installer: curl -fsSL https://sentinel.etentlabs.com/install.sh | bash -->

# Sentinel Agent Integration Skill (SKILL.md)

Use Sentinel to verify your repository changes against deterministic invariants BEFORE opening a pull request.

## 1. Query Active Rules & Profile First
- `GET http://127.0.0.1:8091/policies/repositories/<org>/<repo>/active`
- `GET http://127.0.0.1:8091/profiles/repositories/<org>/<repo>/latest`

## 2. Run Pre-Flight Dry Run Before Pushing
```bash
SENTINEL_URL=http://127.0.0.1:8091 python -m cli.sentinel_cli check --repo <org>/<repo> --base origin/main --agent-name <your-agent-name>
```
Or POST to `http://127.0.0.1:8091/reviews/pull-requests` with `"dry_run": true`.

## 3. Interpret Remediation JSON
Every blocking finding includes:
- `rule_id`: exact violated invariant
- `severity`: `block` | `escalate` | `warn`
- `offending_files` and `line_ranges`
- `deterministic_fix_hint`: exact action to resolve the failure

Fix all `block` items and re-run `dry_run_pr_check` until `blocking: false`.

## 4. MCP Server Setup
```json
{
  "mcpServers": {
    "sentinel": {
      "command": "python",
      "args": ["-m", "mcp_server.server"],
      "env": {
        "SENTINEL_URL": "http://127.0.0.1:8091",
        "SENTINEL_API_KEY": "<review-scope-key>"
      }
    }
  }
}
```

## Security Boundary
Do not request or use `admin` keys. Agents cannot approve their own invariant drafts or grant waivers.
