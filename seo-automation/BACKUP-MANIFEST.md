# Backup Manifest — meridianlinens.com SEO automation

_Last updated: 2026-12-31._ This repository is a text backup of the hotel-linen wholesale independent site and its SEO automation. Local working copy is the source of truth until a full `git` push is available.

## Already backed up to this repo

- `seo-automation/articles/` — 12 published article JSON files (compliance-gated, English).
- `seo-automation/scheduler.py` — daily pipeline: health → gsc_report → auto_draft → draft_journal → publish --deploy.
- `seo-automation/auto_draft_articles.py` — deterministic safe-template drafter; consumes only `auto_eligible:true` drafts.
- `seo-automation/gsc_report.py` — GSC Search Analytics readback scaffold; safely skips (exit 0) when no credential.
- `seo-automation/keywords.json` — long-tail queue aligned to the 12 published/skip entries.
- `seo-automation/config.json` — site/health/draft configuration.

## Local assets not yet synced (paths, for the next full push)

Local root: `C:\Users\Administrator\Doubao\chats\2026-12-09\new-chat`

| Local path | What it is | Why not pushed yet |
| --- | --- | --- |
| `site-audit/seo-automation/publish_articles.py` | Compliance gate + static page renderer + deploy step | Larger source file; kept intact locally, pending full git push |
| `site-audit/seo-automation/seo_health.py` | Local + online sitemap health scanner | Same |
| `site-audit/seo-automation/draft_journal.py` | Skeleton draft generator (legacy) | Same |
| `site-audit/seo-automation/lead-keyword-candidates.json` | Lead-derived candidate keyword matrix | Same |
| `site-audit/seo-automation/logs/`, `drafts/` | Run state, health reports, old skeleton drafts | Runtime data, not source |
| `dist-site/` (24 html, `assets/site.css`, `assets/site.js`) | Static deploy bundle | Rebuildable from articles + build pipeline; live copy is the Cloudflare Worker deployment |
| `meridian-site-v2/` | Site source/V2 working copy | Full copy pending git |
| `assets/*.jpg` images | Binary media | Text-only MCP channel cannot safely carry raw bytes |
| `reddit-buyer-radar/` | Lead radar, mailer queue DB, watchdog/monitor/mailer scripts and backups | Separate local system; pending full git push |

## Blockers to a full sync

- No `git` CLI, no `gh`, no `winget` installed on this machine; no `GH_TOKEN` / `.git-credentials` locally.
- The GitHub OAuth connector holds credentials that local scripts cannot read directly; available push channel carries text only (not raw binary).

## How to complete the full backup

1. Install a git CLI (or portable git) and authenticate against `renxinhui2022-cmd/meridian-linen-site`.
2. `git add` the local root, commit the unsynced source/scripts above, and push `main`.
3. Binary images and the `dist-site` bundle go in the same push; verify the root `index.html` is the current static home (the old SPA `index.html` currently in the repo root should be replaced).

## Credential-dependent live steps (pending user authorization)

- **Cloudflare Worker deploy:** wrangler OAuth expired and refresh returned `invalid_client`. Options: re-run `wrangler login` in a browser, or create a Workers-scoped API token in the Cloudflare dashboard and set `CLOUDFLARE_API_TOKEN`. Until then the 5 new article pages are rendered locally in `dist-site/` but not yet uploaded.
- **GSC readback:** provide `GSC_TOKEN` env or `credentials/gsc_token.json` (OAuth or service-account). Scaffold skips safely until authorized.

## Locked site messaging (do not violate)

- Trade MOQ 100 pieces per item; 30% deposit / 70% before loading; all prices on request / per formal quote.
- No unverified GSM/yarn/weight/price/certification/lead-time claims; no own-mill/factory or antibacterial/anti-mite/waterproof claims; no absolute ranking.
