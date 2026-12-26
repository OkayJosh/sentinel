"""Build static Cloudflare Workers landing/index.html from web/landing.html.

Keeps a single source of truth while pointing API/console/docs/agent links
to the configured backend origin (default: https://api.sentinel.etentlabs.com).
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "web" / "landing.html"
DST = ROOT / "landing" / "index.html"
API_ORIGIN = os.getenv("SENTINEL_API_ORIGIN", "https://api.sentinel.etentlabs.com").rstrip("/")


def build(api_origin: str = API_ORIGIN) -> Path:
    html = SRC.read_text(encoding="utf-8")

    # Point backend-served links to the API origin when hosted statically on Cloudflare Workers
    for path in ("/ui", "/docs", "/openapi.json", "/SKILL.md", "/llms.txt", "/metrics", "/healthz"):
        html = html.replace(f'href="{path}"', f'href="{api_origin}{path}"')

    # Inject explicit API origin into the copyable agent prompt & MCP snippet
    html = html.replace(
        '<span id="originHint">https://your-sentinel-host</span>',
        f'<span id="originHint">{api_origin}</span>',
    )
    html = html.replace(
        '<span id="mcpOrigin">https://your-sentinel-host</span>',
        f'<span id="mcpOrigin">{api_origin}</span>',
    )
    html = html.replace(
        "document.getElementById('originHint').textContent = location.origin;\n"
        "    const mcpOrigin = document.getElementById('mcpOrigin');\n"
        "    if (mcpOrigin) mcpOrigin.textContent = location.origin;",
        f"document.getElementById('originHint').textContent = '{api_origin}';\n"
        "    const mcpOrigin = document.getElementById('mcpOrigin');\n"
        f"    if (mcpOrigin) mcpOrigin.textContent = '{api_origin}';",
    )

    DST.parent.mkdir(parents=True, exist_ok=True)
    DST.write_text(html, encoding="utf-8")
    return DST


if __name__ == "__main__":
    out = build()
    print(f"Built {out} (API_ORIGIN={API_ORIGIN})")
