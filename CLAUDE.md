# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

JobHunter AI — Spanish-language Python CLI that automates job searching on LinkedIn. It scrapes LinkedIn posts, uses multi-agent AI (Google Gemini) to filter offers and generate personalized CVs/emails, then sends applications via Gmail SMTP.

## Commands

```bash
jobhunter setup                      # Interactive 7-step setup wizard
jobhunter login                      # One-time LinkedIn auth (persistent Chrome session)
jobhunter run                        # Full pipeline: scrape → filter → generate → send
jobhunter run --auto                 # Skip interactive selection, apply to all
jobhunter run --time 24h|week|month  # Date filter for LinkedIn searches
jobhunter --test email@test.com      # Test mode (sends to your email, not recruiters)
jobhunter optimize                   # AI-powered search query optimization
jobhunter optimize "feedback"        # Optimization with custom context
jobhunter apply [link|"texto"]       # Apply to a single posting (paste mode if no arg, sentinel ".")
jobhunter dashboard [--port N]       # Local metrics dashboard (default 4090)
jobhunter sync [--days N]            # Reconcile replies/bounces via Gmail IMAP (default 60)
jobhunter network                    # Assisted recruiter connections (opens profiles, user clicks)
jobhunter history                    # Application history (--last N, --company, --since, --all)
jobhunter blacklist                  # View/add/remove blocked companies
jobhunter status                     # Config & stats dashboard
jobhunter update                     # Git pull latest version
```

Unit tests: `python -m unittest discover -s tests -p "test_*.py"`. Manual E2E: `jobhunter --test your@email.com`.

## Architecture

**Monolithic CLI** — everything orchestrated from `job.py` (~1400 lines). Entry point is `main()` at the bottom.

### Multi-Agent System (4 Gemini Agents)

1. **Filter Agent** — analyzes scraped LinkedIn posts, determines if they're real job offers relevant to user profile. Filters by language requirements vs user proficiency.
2. **CV Writer Agent** — generates personalized CVs (PDF via ReportLab) adapted to each offer's requirements and language. Cannot invent skills/languages/achievements not in profile.
3. **Email Writer Agent** — creates short, human-sounding application emails (~100 words) with concrete achievements. Receives CV data for coherence.
4. **Optimizer Agent** — analyzes profile + history to suggest better search queries

All agents call Gemini via direct HTTP POST (`call_gemini()` / `call_gemini_vision()`), not SDK. Retry logic with exponential backoff handles 429/5xx errors; other 4xx raise `GeminiAPIError` without retrying. A 429 for the daily quota (`quotaId` with `PerDay`) raises `GeminiQuotaExhaustedError` at once: never swallow it in per-post/per-offer loops, `search_offers` stops on it and returns partial results (`stats["quota_error"]`, `stats["posts_not_analyzed"]`). The API key goes in the `x-goog-api-key` header, never in the URL (new AI Studio "auth keys" start with `AQ.`). Models live only in `constants.py` (`DEFAULT_GEMINI_MODEL`, `GEMINI_MODELS`); always read the active one with `config.get_gemini_model(cfg)`, which falls back to the default for retired models.

### Pipeline (6 Phases)

1. **Scrape** — `scrape_posts()`: LinkedIn search, scroll, expand text, extract emails
2. **Analyze** — `agent_filter()`: Gemini filters for real, relevant offers, one call per post using only that post's text (screenshots taken after all queries used to attach another post's content)
3. **Deduplicate** — `service._filter_offers`: drops job-seeker contacts (`offers.looks_like_job_seeker_contact`; the filter agent also rejects `post_type: "job_seeker"`), dedupes the batch by recipient and by normalized title+company, then applies blacklist, a 30-day cooldown per job+company and a 60-day cooldown per recipient email (`OFFER_COOLDOWN_DAYS` / `RECIPIENT_COOLDOWN_DAYS` in `constants.py`). Saved queries phrased like a job seeker ("busco ...") are skipped (`query_generator.is_job_seeker_query`).
4. **Select** — interactive user picks or `--auto`
5. **Generate** — `agent_cv()` + `agent_email()` per selected offer
6. **Send** — SMTP with retries, logs to knowledge.json

### Key Files

- `job.py` — entry point shim (~45 lineas): ensure_deps + delega a jobhunter.cli.main
- `jobhunter/service.py` — fachada sin UI (eventos via on_event): search_offers,
  prepare/send_application, onboarding (validate_gemini_key, verify_smtp,
  extract_profile_from_cv, linkedin_login, regenerate_queries). CLI y desktop la comparten.
- `desktop/` — app de escritorio Windows (pywebview + WebView2): `api.py` (Bridge
  testeable, NUNCA importa webview), `app.py` (ventana + --selftest), `ui/` (HTML/CSS/JS
  vanilla con el design system de la landing, devmock para desarrollo en navegador),
  `packaging/` (PyInstaller spec + Inno Setup + build.ps1). Datos compartidos con el
  CLI via constants.BASE_DIR (JOBHUNTER_HOME / ~/.jobhunter en frozen).
- `jobhunter/` — paquete modular con toda la logica
  - `constants.py`, `ui.py`, `banner.py`, `config.py`, `storage.py` — hojas
  - `ai/base.py` + `ai/gemini.py` — puerto AIProvider + adaptador Gemini
  - `mailer.py`, `browser.py`, `updater.py`, `scraper.py` — infraestructura
  - `agents/filter.py`, `agents/cv.py`, `agents/email.py`, `agents/optimizer.py` — 4 agentes
  - `pipeline.py` — cmd_run (orquestacion de las 3 fases del run)
  - `applying.py` — flujo por oferta (CV + email + preview + envio), compartido por run/apply
  - `metrics.py` — agregados puros para el dashboard
  - `inbox.py` — lectura IMAP + conciliacion de respuestas/rebotes
  - `assets/dashboard.html` — pagina autocontenida del dashboard
  - `cli/apply.py`, `cli/dashboard.py`, `cli/sync.py`, `cli/network.py` — comandos nuevos
  - `cli/main.py` — dispatcher + parse_time_filter
  - `cli/setup.py` + los demas `cli/*.py` — comandos CLI individuales
  - `cv/builder.py` + `cv/templates/` — generacion de CV PDF
  - `offers.py` — deduplicacion, extract_emails, cooldown
- `config.json` — user config (API keys, SMTP credentials, profile, search queries) — **git-ignored**
- `knowledge.json` — execution history and application log — **git-ignored**
- `.session/` — Playwright persistent Chrome session — **git-ignored**
- `output/cvs/` — generated CV PDFs, `output/logs/` — execution logs — **git-ignored**
- `install.sh` / `install.ps1` — platform installers (macOS+Linux / Windows)
- `web/index.html` — GitHub Pages landing page

### Dependencies

Auto-installed by job.py at startup: `rich`, `requests`, `playwright`, `reportlab`.
External: Python 3.10+, Chrome/Edge browser, Git, Gemini API key, Gmail App Password.

## Python Compatibility

**Minimum version: Python 3.10.** Must work on 3.10, 3.11, 3.12, and 3.13.

**CRITICAL: Do NOT use f-strings with nested quotes.** Python 3.10 and 3.11 do not support quotes inside f-string expressions that match the outer quote type. This WILL crash on Ubuntu 22.04 and other systems with Python 3.10.

```python
# WRONG — breaks on Python 3.10:
f"...{l['key']}..."           # single quotes inside single-quoted f-string: OK
f"...{d['a']['b']}..."        # nested dict access: OK
f"""...{l['key']}..."""        # single quotes inside triple-quoted f-string: BREAKS
f"...{f'nested {x}'}..."      # nested f-string: BREAKS
{f"""...""" if cond else ''}   # f-string with triple quotes inside another f-string: BREAKS

# CORRECT — works on all versions:
val = d["key"]                 # pre-compute
f"...{val}..."                 # use variable
"prefix: " + d["key"]         # concatenation
", ".join(x["k"] for x in l)  # generator with concatenation
```

Always test changes with `docker run --rm -v ./job.py:/t.py:ro python:3.10-slim python3 -c "import py_compile; py_compile.compile('/t.py', doraise=True)"` before pushing.

## Language & Localization

All CLI output, prompts, and user-facing text is in **Spanish**. Agent prompts and generated content support ES/EN/PT/FR/DE — auto-detected from offer language.

## CI/CD

- `.github/workflows/deploy.yml` — pushes `web/` to GitHub Pages on changes to `web/` only
- `.github/workflows/release.yml` — on every push to `main` (each merged PR): builds the Windows installer and publishes release `vX.Y.Z` with it. The version is `VERSION` from `constants.py` if it beats the last tag, else the last tag's next patch; it is stamped into the build (constants.py + version_info.txt), not committed. Bump `VERSION` in the PR for a minor/major. The landing and README link to `releases/latest/download/JobHunterSetup-x64.exe`, so the asset name must not change.
