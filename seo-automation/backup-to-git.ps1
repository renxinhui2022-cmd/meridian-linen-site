# Unattended GitHub backup: mirror the latest static site bundle to the remote repo.
# Source of truth for the site is dist-site/. SEO scripts and radar source are backed
# on demand; this routine does NOT overwrite mirror/seo-automation or mirror/radar,
# so a stale local copy can never roll back the remote source tree.
# Token is read from .local-secrets/github.env (never committed, never written to git config).

$ErrorActionPreference = 'Stop'
$root = 'C:\Users\Administrator\Doubao\chats\2026-12-09\new-chat'
$mirror = Join-Path $root 'site-audit\github-mirror'
$dist   = Join-Path $root 'dist-site'
$git    = Join-Path $root 'site-audit\tools\mingit\cmd\git.exe'
$envFile = Join-Path $root 'site-audit\.local-secrets\github.env'

$env:HTTPS_PROXY = 'http://127.0.0.1:7890'
$env:HTTP_PROXY  = 'http://127.0.0.1:7890'
$env:GIT_ASKPASS = 'echo'
$env:GCM_INTERACTIVE = 'never'

if (-not (Test-Path -LiteralPath $envFile)) { throw "token file missing: $envFile" }
$tok = (Get-Content -LiteralPath $envFile -Raw).Trim() -replace '^GH_TOKEN=', ''
if ($tok -notmatch '^github_pat_|^ghp_') { throw 'GH_TOKEN invalid' }

# 1. Sync static site bundle (skip CNAME so the Pages custom domain stays intact).
$skip = @('CNAME')
Get-ChildItem -Path $dist -Recurse -File | ForEach-Object {
  $rel = $_.FullName.Substring($dist.Length).TrimStart('\')
  if ($skip -contains $_.Name) { return }
  $dst = Join-Path $mirror $rel
  New-Item -ItemType Directory -Force -Path (Split-Path $dst) | Out-Null
  Copy-Item -LiteralPath $_.FullName -Destination $dst -Force
}

# 2. Stage and commit only if something changed.
& $git -C $mirror add -A
$changed = & $git -C $mirror diff --cached --name-only
if (-not $changed) { Write-Output 'no changes; backup skipped.'; exit 0 }

$stamp = Get-Date -Format 'yyyy-MM-dd HH:mm'
& $git -C $mirror commit -m "backup: sync site bundle ($stamp)" | Out-Null

# 3. Push with token in the URL (token is not written to .git/config).
$url = "https://x-access-token:$tok@github.com/renxinhui2022-cmd/meridian-linen-site.git"
& $git -C $mirror push $url main
if ($LASTEXITCODE -ne 0) { throw 'git push failed' }
Write-Output ("backup pushed: " + $changed.Count + " files")
