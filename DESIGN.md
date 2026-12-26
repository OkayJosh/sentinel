# Sentinel — Design System & Landing Page Specification (`DESIGN.md`)

Inspired by the editorial calm, light-first precision, and agent-native ergonomics of `past.dev`, adapted authentically for **Sentinel: Deterministic PR Review Gate & Agent Guardrails**.

---

## 1. Visual Direction & Persona
- **Persona:** *Precision Gate Instrument* — calm, crisp, editorial engineering clarity. Zero dark-slate/indigo AI-slop gradients, zero marketing fluff, zero fabricated customer logos or fake compliance seals.
- **Core Metaphor:** An architectural plane cutting through incoming pull requests: probabilistic coding agents propose freely; Sentinel's deterministic invariants sit at the merge plane and decide pass/fail with exact citations.
- **Themes:** Light-first (`color-scheme: light dark`) with a clean manual theme toggle persisted in `localStorage`.

---

## 2. Color Tokens
### Light Mode (Default)
- `--bg`: `#ffffff` (canvas)
- `--bg-2`: `#fafafa` (soft tonal surface / secondary pill / code wells)
- `--bg-3`: `#f4f4f5` (elevated chip / hover surface)
- `--fg`: `#171717` (primary ink — obsidian, WCAG AAA on white)
- `--fg-2`: `#595959` (secondary prose — high contrast AA+)
- `--fg-3`: `#737373` (muted metadata / indices / grid labels)
- `--line`: `#e6e6e6` (primary hairline border)
- `--line-soft`: `#efefef` (subtle structural divider)
- `--accent`: `#c2410c` (burnt signal orange — reserved sparingly for semantic highlights, rule IDs, active gate plane)
- `--accent-soft`: `rgba(194, 65, 12, 0.08)`
- `--verb-post`: `#0f766e` (`POST` badge)
- `--verb-get`: `#1d4ed8` (`GET` badge)
- `--status-ok`: `#15803d` (Approve / Approved with Waiver)
- `--status-warn`: `#b45309` (Escalate / Warn)
- `--status-bad`: `#b91c1c` (Block / Missing Profile)

### Dark Mode (`[data-theme="dark"]`)
- `--bg`: `#0a0a0a`
- `--bg-2`: `#111111`
- `--bg-3`: `#18181b`
- `--fg`: `#ededed`
- `--fg-2`: `#a3a3a3`
- `--fg-3`: `#8f8f8f`
- `--line`: `#262626`
- `--line-soft`: `#1b1b1b`
- `--accent`: `#fb923c`
- `--accent-soft`: `rgba(251, 146, 60, 0.12)`
- `--status-ok`: `#5fcf94`
- `--status-warn`: `#e6a94f`
- `--status-bad`: `#f87171`

---

## 3. Typography Pairing
- **Display & UI Sans:** `"DM Sans", system-ui, -apple-system, "Segoe UI", sans-serif`
  - Hero `h1`: `clamp(2.5rem, 4.4vw, 3.6rem)`, `font-weight: 450`, `line-height: 1.02`, `letter-spacing: -0.03em`
  - Section `h2`: `clamp(1.75rem, 2.6vw, 2.125rem)`, `font-weight: 450`, `line-height: 1.2`, `letter-spacing: -0.025em`
  - Body prose: `16px`, `line-height: 1.62`, reading measure capped at `62ch`
- **Technical / Monospace:** `"JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace`
  - Used for API verbs/endpoints, rule IDs, SHAs, MCP config, CLI commands, and inline metrics
  - Always set `font-variant-numeric: tabular-nums` on numbers, scores, counters, and latency/version readouts

---

## 4. Layout Architecture & Spatial Rhythm
- **Grid:** 8px spacing base, max container width `1180px`, generous section breathing room (`88px–112px` vertical rhythm).
- **Sticky Frosted Top Bar (`64px`):** Brand mark (`Sentinel`) + concise nav links (`How it works`, `Invariants`, `API`, `MCP`, `FAQ`) + secondary pill (`Open Console`) + primary pill (`Copy agent prompt`) + light/dark toggle.
- **Hero (Asymmetric 50/50 Split):**
  - Left: Short headline (*"One gate for all your agents."*), crisp 2-sentence thesis, collapsible **"Set up in 2 minutes with your agent"** copy-prompt box (points to real `/SKILL.md`), dual pill CTAs (`Open Console →` / `View API Docs`), 3-metric inline factual strip (`7 invariant types`, `0 LLM blocking calls`, `4 MCP tools`).
  - Right: Technical hairline diagram of Sentinel's **Deterministic Gate Plane** — incoming agent PR streams (`Claude`, `Codex`, `Copilot`) flowing across a `BASE SHA` + `INVARIANT` gate, with interactive scenario toggles (`Blocked`, `Self-fixed`, `Escalated`, `Waived`).
- **On-Page Section Strip:** Minimal horizontal hairline jump links (`Problem`, `Solution`, `Compare`, `Invariants`, `API`, `MCP`, `FAQ`).
- **Content Sections:**
  1. **The Problem:** 3 crisp columns (no card clutter—hairline top rules).
  2. **The Solution:** 4-column metric/principle grid.
  3. **With vs. Without Sentinel:** Interactive story switcher (3 realistic PR scenarios: secret/pem leak, missing companion test, destructive migration).
  4. **Seven Deterministic Invariants:** Clean ruled grid with monospace rule types, severities, and exact remediation hints.
  5. **Core API Endpoints:** Clean monospace endpoint list (`POST /reviews/pull-requests`, `POST /webhooks/github`, `POST /policies/.../approve`, `POST /reviews/overrides`).
  6. **Using MCP?** Copyable stdio configuration block + tool list.
  7. **FAQ:** Numbered `01`–`06` native `<details>` accordions with clean hairline dividers.
  8. **Final CTA & Honest Footer:** Links to live `/ui`, `/docs` (FastAPI Swagger), `/openapi.json`, `/llms.txt`, `/SKILL.md`, `/metrics`.

---

## 5. Interaction & Accessibility Standards
- Full keyboard navigation with crisp `:focus-visible` outlines (`2px solid var(--accent)`, offset `2px`).
- Live copy feedback inside `aria-live="polite"` status region (`Copied`).
- Native `<details>` / `<summary>` disclosures for FAQ and collapsible agent prompt.
- `prefers-reduced-motion: reduce` disables transitions and diagram pulse effects.
- Skip-to-content link (`#main`) at top of document.
- Zero external heavy JS bundles; fast single-file HTML/CSS/JS served directly from FastAPI.
