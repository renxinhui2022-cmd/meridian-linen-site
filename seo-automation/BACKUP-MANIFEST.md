# Backup Manifest — meridianlinens.com SEO automation & lead radar

_Last updated: 2026-12-31._ This repository mirrors the hotel-linen wholesale independent site bundle, its SEO automation source, and the lead-radar source tree. The local working copy is the source of truth; this mirror is the remote fallback copy.

## Already backed up to this repo

### Static site bundle (`/` root, `assets/`)
- 24 HTML pages, `robots.txt`, `sitemap.xml`, `google<verification>.html`, `.nojekyll`.
- `assets/site.css`, `assets/site.js`, 20 compressed JPEGs in `assets/`.
- CNAME (custom domain) is preserved and never overwritten by the backup routine.

### SEO automation source (`seo-automation/`)
- `articles/` — 12 published article JSON files (compliance-gated, English).
- `scheduler.py` — daily pipeline: health → gsc_report → auto_draft → draft_journal → publish --deploy.
- `auto_draft_articles.py`, `draft_journal.py`, `publish_articles.py` — drafters and compliance-gated static renderer with related-guide internal links.
- `seo_health.py` — local + online sitemap health scanner.
- `gsc_report.py` — GSC readback scaffold; safely skips when no credential.
- `compress_images.py` — two-tier JPEG compression.
- `keywords.json`, `config.json`, `README.md`, `seo_daily.bat`, `startup-seo.vbs`.
- `backup-to-git.ps1` — unattended mirror routine (see below).

### Lead-radar source (`radar/`)
- 33 Python modules (collector, mailer, reply automation, OSM/intl/pallet/CIS buyers, geo, watchdog, boot check, tests), 4 docs, launcher `.bat`/`.vbs`, `notify.ps1`, `desktop_control.cs`.
- `chrome-extension/`, `gmail-extension/` — background/content/popup scripts and manifests (no secrets).

## Deliberately NOT pushed (runtime state / secrets / regenerable)

| Local path | Why excluded |
| --- | --- |
| `radar/*.json` (`mail_queue`, `mail_config`, `mail_sheets_payload`, `mail_styles_payload`, `radar_leads_read`, `radar_style_read`, `mail_build_summary`, `config`) | Live queue and lead data; regenerable from the local DB and collection runs |
| `radar/data/`, `radar/logs/`, `radar/out/`, `radar/runtime/`, `__pycache__/`, `*.exe`, `*.pyc` | Runtime state and build artifacts |
| `seo-automation/logs/`, `drafts/`, `alerts/`, `data/`, `credentials/` | Run state and secret-bearing tokens |
| `lead-keyword-candidates.json` | Derived priority matrix, recomputable from the radar DB |
| `.local-secrets/` (local machine only) | Holds the PAT; never committed, never written to `.git/config` |

## Backup tooling

- Portable MinGit: `site-audit/tools/mingit/cmd/git.exe` (v2.56.1).
- Routine: `site-audit/backup-to-git.ps1`. It reads the PAT from `.local-secrets/github.env`, syncs only `dist-site/` (keeps CNAME), commits when staged files exist, and pushes `main` with the token embedded in the push URL.
- The routine does NOT overwrite `mirror/seo-automation/` or `mirror/radar/` source, so a stale local copy can never roll back the remote source tree. Source-tree updates are committed on demand.
- Remote: `https://github.com/renxinhui2022-cmd/meridian-linen-site`, branch `main`.

## Credential-dependent live steps (pending authorization)

- **Cloudflare Worker deploy:** wrangler OAuth is short-lived and self-refreshing; if refresh fails, re-run `wrangler login` in a browser or set `CLOUDFLARE_API_TOKEN` (Workers-scoped).
- **GSC readback:** provide `GSC_TOKEN` env or `credentials/gsc_token.json`. Scaffold skips safely until authorized. Core landing pages were manually requested for indexing on 2026-12-31.

## Locked site messaging (do not violate)

- Trade MOQ 100 pieces per item; 30% deposit / 70% before loading; all prices on request / per formal quote.
- No unverified GSM/yarn/weight/price/certification/lead-time claims; no own-mill/factory or antibacterial/anti-mite/waterproof claims; no absolute ranking.
