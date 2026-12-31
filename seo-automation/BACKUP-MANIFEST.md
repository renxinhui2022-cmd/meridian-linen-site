# Backup Manifest — meridianlinens.com SEO automation

_Last updated: 2026-12-31._ This repository is a text backup of the hotel-linen wholesale independent site and its SEO automation. Local working copy is the source of truth until a full `git` push is available.

## Already backed up to this repo

### SEO automation scripts (source of truth, non-rebuildable)
- `seo-automation/articles/` — 12 published article JSON files (compliance-gated, English).
- `seo-automation/scheduler.py` — daily pipeline: health → gsc_report → auto_draft → draft_journal → publish --deploy.
- `seo-automation/auto_draft_articles.py` — deterministic safe-template drafter; consumes only `auto_eligible:true` drafts.
- `seo-automation/gsc_report.py` — GSC Search Analytics readback scaffold; safely skips (exit 0) when no credential.
- `seo-automation/publish_articles.py` — compliance gate + static page renderer + related-guide internal links + deploy step.
- `seo-automation/seo_health.py` — local + online sitemap health scanner (title/meta/canonical/OG/JSON-LD/alt/h1/GA/forbidden terms + online 200 check).
- `seo-automation/draft_journal.py` — long-tail skeleton draft generator; no fabricated specs/prices/certifications.
- `seo-automation/compress_images.py` — two-tier JPEG compression for dist-site and v2 assets (progressive/optimize/4:2:0).
- `seo-automation/keywords.json` — long-tail queue aligned to the 12 published/skip entries.
- `seo-automation/config.json` — site/health/draft configuration.
- `seo-automation/README.md` — system overview, file manifest, automation boundary, stats entry points.
- `seo-automation/seo_daily.bat` — manual one-shot entry (health → draft).
- `seo-automation/startup-seo.vbs` — silent scheduler launcher on login.

## Local assets not synced (paths and reason)

Local root: `C:\Users\Administrator\Doubao\chats\2026-12-09\new-chat`

| Local path | What it is | Why not pushed |
| --- | --- | --- |
| `site-audit/seo-automation/lead-keyword-candidates.json` | Lead-derived segment/market priority matrix | Derived data, recomputable from local `reddit-buyer-radar/` radar.db; text backup deferred |
| `site-audit/seo-automation/logs/`, `drafts/`, `alerts/`, `data/`, `credentials/` | Run state, health reports, drafts, alerts, pending tokens | Runtime state and secret-bearing; not source |
| `dist-site/` (html, `assets/site.css`, `assets/site.js`) | Static deploy bundle | Rebuildable from articles + publish pipeline; live copy is the Cloudflare Worker deployment |
| `meridian-site-v2/`, `meridian-site/`, `meridian-site-inline/` | Site source / working copies / historical versions | Working and legacy copies; live bundle is the Worker deployment |
| `assets/*.jpg`, `*.png` images | Binary media | Text-only channel cannot safely carry raw bytes; originals backed up locally in `seo-automation/backups/assets-orig-20261231/` |
| `reddit-buyer-radar/` | Lead radar, mailer queue DB, watchdog/monitor/mailer scripts and backups (~7 GB) | Separate local system; large binary DB and runtime data; scripts to be sourced in a later full git push |

## Blockers to a full byte-level sync

- No `git` CLI, no `gh`, no `winget`, no `curl`/`tar` on this machine; no `GH_TOKEN` / `.git-credentials` locally.
- The GitHub OAuth connector holds credentials that local scripts cannot read directly; the available push channel carries text only (not raw binary or large DB dumps).

## How to complete the full backup

1. Install a git CLI (or portable git) and authenticate against `renxinhui2022-cmd/meridian-linen-site`.
2. `git add` the local root, commit the unsynced source/scripts and any text config, and push `main`.
3. Binary images and the `dist-site` bundle go in the same push; verify the root `index.html` is the current static home (the old SPA `index.html` currently in the repo root should be replaced; keep `CNAME`).

## Credential-dependent live steps (pending user authorization)

- **Cloudflare Worker deploy:** wrangler OAuth is short-lived and self-refreshing inside wrangler; if refresh fails, re-run `wrangler login` in a browser or create a Workers-scoped API token in the Cloudflare dashboard and set `CLOUDFLARE_API_TOKEN`.
- **GSC readback:** provide `GSC_TOKEN` env or `credentials/gsc_token.json` (OAuth or service-account). Scaffold skips safely until authorized. Core landing pages were manually requested for indexing in GSC on 2026-12-31.

## Locked site messaging (do not violate)

- Trade MOQ 100 pieces per item; 30% deposit / 70% before loading; all prices on request / per formal quote.
- No unverified GSM/yarn/weight/price/certification/lead-time claims; no own-mill/factory or antibacterial/anti-mite/waterproof claims; no absolute ranking.
