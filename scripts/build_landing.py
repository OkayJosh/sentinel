"""Build the complete static Cloudflare Workers bundle under landing/.

Bundles:
  - landing/index.html        (landing page with Run Locally modal + same-origin /docs)
  - landing/docs/index.html   (full API/MCP/CLI docs portal with editable target server)
  - landing/openapi.json      (generated directly from FastAPI app.openapi() — zero drift)
  - landing/SKILL.md          (agent integration instructions)
  - landing/llms.txt          (agent discovery index)
  - landing/install.sh        (macOS / Linux / Fedora Docker-ready installer)
  - landing/install.ps1       (Windows 10/11 Docker-ready PowerShell installer)
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SITE_ORIGIN = os.getenv("SENTINEL_SITE_ORIGIN", "https://sentinel.etentlabs.com").rstrip("/")
LOCAL_API_ORIGIN = os.getenv("SENTINEL_LOCAL_API_ORIGIN", "http://127.0.0.1:8091").rstrip("/")
LANDING_DIR = ROOT / "landing"

RUN_LOCAL_MODAL_HTML = f"""
  <dialog id="runLocalDialog" closedby="any" style="background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:14px;padding:26px;width:min(640px,94vw);box-shadow:0 24px 70px rgba(0,0,0,0.22);">
    <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;margin-bottom:14px;">
      <div>
        <h3 style="margin:0;font-size:20px;font-weight:500;letter-spacing:-0.02em;">Run Sentinel locally</h3>
        <p style="margin:4px 0 0;font-size:13.5px;color:var(--fg-2);">Installs Docker dependencies automatically, starts Postgres 16 + API + Worker, and opens your live dashboard at <code class="mono">http://127.0.0.1:8091/ui</code>.</p>
      </div>
      <button type="button" class="icon-btn" style="flex-shrink:0;" onclick="document.getElementById('runLocalDialog').close()" aria-label="Close">×</button>
    </div>

    <div style="display:flex;gap:6px;margin-bottom:12px;flex-wrap:wrap;" role="tablist" aria-label="Operating system">
      <button type="button" class="story-pill" id="osTabUnix" aria-pressed="true" onclick="switchInstallOs('unix')">macOS / Linux / Fedora</button>
      <button type="button" class="story-pill" id="osTabWin" aria-pressed="false" onclick="switchInstallOs('win')">Windows (PowerShell)</button>
      <button type="button" class="story-pill" id="osTabManual" aria-pressed="false" onclick="switchInstallOs('manual')">Manual Docker</button>
    </div>

    <pre id="installCmdBox" style="margin:0 0 12px;background:var(--bg-2);border:1px solid var(--line);border-radius:8px;padding:14px;font-family:var(--font-mono);font-size:12.5px;line-height:1.55;white-space:pre-wrap;overflow-wrap:anywhere;color:var(--fg);">curl -fsSL {SITE_ORIGIN}/install.sh | bash</pre>

    <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
      <div style="display:flex;gap:8px;flex-wrap:wrap;">
        <button type="button" class="pill pill-primary pill-sm" onclick="copyInstallCmd(this)">Copy command</button>
        <a class="pill pill-secondary pill-sm" href="{LOCAL_API_ORIGIN}/ui" target="_blank" rel="noopener">Open 127.0.0.1:8091/ui ↗</a>
      </div>
      <a href="/install.sh" style="font-size:12px;color:var(--fg-3);text-decoration:underline;">Inspect install.sh</a>
    </div>
  </dialog>
  <script>
    const INSTALL_CMDS = {{
      unix: 'curl -fsSL {SITE_ORIGIN}/install.sh | bash',
      win: 'irm {SITE_ORIGIN}/install.ps1 | iex',
      manual: 'git clone https://github.com/OkayJosh/sentinel.git\\ncd sentinel\\ncp .env.sample .env\\ndocker compose -f docker-compose.local.yaml up --build -d'
    }};
    function openRunLocal() {{
      document.getElementById('runLocalDialog').showModal();
    }}
    function switchInstallOs(os) {{
      document.getElementById('osTabUnix').setAttribute('aria-pressed', String(os === 'unix'));
      document.getElementById('osTabWin').setAttribute('aria-pressed', String(os === 'win'));
      document.getElementById('osTabManual').setAttribute('aria-pressed', String(os === 'manual'));
      document.getElementById('installCmdBox').textContent = INSTALL_CMDS[os];
    }}
    function copyInstallCmd(btn) {{
      copyText(document.getElementById('installCmdBox').textContent.trim(), btn, 'Install command');
    }}
    document.getElementById('runLocalDialog').addEventListener('click', (e) => {{
      if (e.target === e.currentTarget) e.currentTarget.close();
    }});
  </script>
"""


def build_landing_html() -> None:
    html = (ROOT / "web" / "landing.html").read_text(encoding="utf-8")

    # Docs, schema, and agent files stay on same origin (sentinel.etentlabs.com) — zero dead links!
    # /ui buttons open the Run Locally modal (with one-line Docker installer + direct 127.0.0.1:8091/ui link)
    html = html.replace(
        '<a class="pill pill-primary pill-sm" href="/ui">Open dashboard</a>',
        '<button type="button" class="pill pill-primary pill-sm" onclick="openRunLocal()">Run locally</button>',
    )
    html = html.replace(
        '<a class="pill pill-primary" href="/ui">Open live dashboard</a>',
        '<button type="button" class="pill pill-primary" onclick="openRunLocal()">Run locally</button>',
    )
    html = html.replace(
        '<li><a href="/ui">Live dashboard</a></li>',
        '<li><a href="#run-local" onclick="event.preventDefault();openRunLocal()">Run locally</a></li>',
    )
    html = html.replace(
        '<a href="/metrics">Metrics</a>',
        f'<a href="{LOCAL_API_ORIGIN}/metrics">Metrics (local)</a>',
    )
    html = html.replace(
        '<a href="/healthz">Health check</a>',
        f'<a href="{LOCAL_API_ORIGIN}/healthz">Health check (local)</a>',
    )

    # Dynamic prompt/MCP snippets point to static SKILL.md on site origin + local runtime URL
    html = html.replace(
        '<span id="originHint">https://your-sentinel-host</span>',
        f'<span id="originHint">{SITE_ORIGIN}</span>',
    )
    html = html.replace(
        '<span id="mcpOrigin">https://your-sentinel-host</span>',
        f'<span id="mcpOrigin">{LOCAL_API_ORIGIN}</span>',
    )
    html = html.replace(
        "document.getElementById('originHint').textContent = location.origin;\n"
        "    const mcpOrigin = document.getElementById('mcpOrigin');\n"
        "    if (mcpOrigin) mcpOrigin.textContent = location.origin;",
        f"document.getElementById('originHint').textContent = '{SITE_ORIGIN}';\n"
        "    const mcpOrigin = document.getElementById('mcpOrigin');\n"
        f"    if (mcpOrigin) mcpOrigin.textContent = '{LOCAL_API_ORIGIN}';",
    )

    # Inject Run Locally modal right before </body>
    html = html.replace("</body>", RUN_LOCAL_MODAL_HTML + "\n</body>")

    (LANDING_DIR / "index.html").write_text(html, encoding="utf-8")


def build_docs_html() -> None:
    docs_dir = LANDING_DIR / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    html = (ROOT / "web" / "docs.html").read_text(encoding="utf-8")
    # Update dashboard links on static docs to point to local runtime /ui
    html = html.replace('href="/ui"', f'href="{LOCAL_API_ORIGIN}/ui"')
    (docs_dir / "index.html").write_text(html, encoding="utf-8")


def build_openapi_and_agent_files() -> None:
    os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
    from app.main import _render_llms_txt, _render_skill_md, app

    spec = app.openapi()
    (LANDING_DIR / "openapi.json").write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")

    skill = _render_skill_md(LOCAL_API_ORIGIN).replace(
        f"GET {LOCAL_API_ORIGIN}/policies", f"GET {LOCAL_API_ORIGIN}/policies"
    )
    skill = (
        f"<!-- Hosted docs: {SITE_ORIGIN}/docs | Local installer: curl -fsSL {SITE_ORIGIN}/install.sh | bash -->\n\n"
        + skill
    )
    (LANDING_DIR / "SKILL.md").write_text(skill, encoding="utf-8")

    llms = _render_llms_txt(SITE_ORIGIN).replace(
        f"POST {SITE_ORIGIN}/reviews/pull-requests", f"POST {LOCAL_API_ORIGIN}/reviews/pull-requests"
    ).replace(
        f"POST {SITE_ORIGIN}/webhooks/github", f"POST {LOCAL_API_ORIGIN}/webhooks/github"
    ).replace(
        f"GET  {SITE_ORIGIN}/policies/", f"GET  {LOCAL_API_ORIGIN}/policies/"
    ).replace(
        f"GET  {SITE_ORIGIN}/profiles/", f"GET  {LOCAL_API_ORIGIN}/profiles/"
    ).replace(
        f"GET  {SITE_ORIGIN}/reviews/", f"GET  {LOCAL_API_ORIGIN}/reviews/"
    ).replace(
        f"POST {SITE_ORIGIN}/reviews/", f"POST {LOCAL_API_ORIGIN}/reviews/"
    ).replace(
        f"SENTINEL_URL={SITE_ORIGIN}", f"SENTINEL_URL={LOCAL_API_ORIGIN}"
    )
    llms += (
        f"\n## Local Self-Host Installers\n"
        f"- macOS / Linux / Fedora: `curl -fsSL {SITE_ORIGIN}/install.sh | bash`\n"
        f"- Windows (PowerShell): `irm {SITE_ORIGIN}/install.ps1 | iex`\n"
    )
    (LANDING_DIR / "llms.txt").write_text(llms, encoding="utf-8")


def copy_installers() -> None:
    shutil.copyfile(ROOT / "scripts" / "install.sh", LANDING_DIR / "install.sh")
    shutil.copyfile(ROOT / "scripts" / "install.ps1", LANDING_DIR / "install.ps1")
    src_assets = ROOT / "web" / "assets"
    if src_assets.is_dir():
        dst_assets = LANDING_DIR / "assets"
        dst_assets.mkdir(parents=True, exist_ok=True)
        for item in src_assets.iterdir():
            if item.is_file():
                shutil.copyfile(item, dst_assets / item.name)
    favicon = ROOT / "web" / "favicon.ico"
    if favicon.is_file():
        shutil.copyfile(favicon, LANDING_DIR / "favicon.ico")


def main() -> None:
    LANDING_DIR.mkdir(parents=True, exist_ok=True)
    build_landing_html()
    build_docs_html()
    build_openapi_and_agent_files()
    copy_installers()
    print(f"Built static site bundle at {LANDING_DIR} (SITE={SITE_ORIGIN}, LOCAL_API={LOCAL_API_ORIGIN})")


if __name__ == "__main__":
    main()
