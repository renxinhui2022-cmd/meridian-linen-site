# -*- coding: utf-8 -*-
"""
Google Search Console (GSC) search analytics readback scaffold (zero cost, stdlib only).

Pulls real query / clicks / impressions / ctr / position from Search Analytics into local
files, for keyword and topic backfill. Reads only this site's own GSC data; no scraping,
no fabricated metrics.

Credential boundary (safe skip, exit 0, no error):
  - Order: env GSC_TOKEN -> credentials/gsc_token.json ({"access_token": "..."});
  - neither present -> status=skipped, logged, exit 0, pending authorization;
  - token present but API 401/403/unreachable -> status=auth_pending, exit 0 with reason;
  - only on valid auth + 200 does it write data/gsc_metrics.json.

Authorization (either, free of charge):
  1) OAuth desktop flow: authorize once in Google Cloud, store access/refresh token in
     credentials/gsc_token.json;
  2) Service account: add SA email to the GSC property, exchange signed JWT for token.
No client secret or token is embedded here; credential files are not committed.
"""
import json
import os
import sys
import urllib.parse
import urllib.request
import urllib.error
from datetime import datetime, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = json.loads((BASE / "config.json").read_text(encoding="utf-8"))
SITE_URL = CFG["site_url"].rstrip("/")
PROXY = CFG.get("proxy", "")
CRED_DIR = BASE / "credentials"
DATA_DIR = BASE / "data"
LOGS = BASE / "logs"
DATA_DIR.mkdir(exist_ok=True)
LOGS.mkdir(exist_ok=True)

SITE_ID = urllib.parse.quote(SITE_URL + "/", safe="")
API = ("https://www.googleapis.com/webmasters/v3/sites/"
       f"{SITE_ID}/searchAnalytics/query")
DAYS = 28
ROW_LIMIT = 500


def _opener():
    if PROXY:
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def load_token():
    env = os.environ.get("GSC_TOKEN", "").strip()
    if env:
        return env
    cred = CRED_DIR / "gsc_token.json"
    if cred.exists():
        try:
            payload = json.loads(cred.read_text(encoding="utf-8"))
            tok = payload.get("access_token") or payload.get("token")
            if tok:
                return tok
        except Exception:
            return None
    return None


def write_latest(status, note, rows=None, total=None):
    out = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "site": SITE_URL,
        "status": status,
        "note": note,
        "days": DAYS,
        "rows": rows if rows is not None else [],
        "totals": total,
    }
    (LOGS / "gsc-latest.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    md = [f"# GSC readback {out['timestamp']}", "",
          f"- Status: **{status}**", f"- Note: {note}",
          f"- Window: last {DAYS} days"]
    if total:
        md += [f"- Clicks: {total.get('clicks', 0)}  Impressions: {total.get('impressions', 0)}"]
    (LOGS / "gsc-latest.md").write_text("\n".join(md), encoding="utf-8")
    return out


def query(token):
    today = datetime.now().date()
    body = {
        "startDate": (today - timedelta(days=DAYS)).isoformat(),
        "endDate": today.isoformat(),
        "dimensions": ["query"],
        "rowLimit": ROW_LIMIT,
        "type": "web",
    }
    req = urllib.request.Request(
        API,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "MeridianSEO-GSC/1.0",
        },
        method="POST",
    )
    opener = _opener()
    with opener.open(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    token = load_token()
    if not token:
        write_latest("skipped", "No GSC credential (env GSC_TOKEN or credentials/gsc_token.json); pending authorization.")
        print(json.dumps({"status": "skipped", "note": "no GSC credential"}, ensure_ascii=False))
        return 0

    try:
        resp = query(token)
    except urllib.error.HTTPError as e:
        note = f"GSC HTTP {e.code}: insufficient auth or property not authorized for this client/SA."
        write_latest("auth_pending", note)
        print(json.dumps({"status": "auth_pending", "http": e.code}, ensure_ascii=False))
        return 0
    except Exception as e:
        write_latest("auth_pending", f"Request failed: {e}")
        print(json.dumps({"status": "auth_pending", "error": str(e)}, ensure_ascii=False))
        return 0

    rows = []
    for row in resp.get("rows", []):
        keys = row.get("keys", [])
        rows.append({
            "query": keys[0] if keys else "",
            "clicks": row.get("clicks", 0),
            "impressions": row.get("impressions", 0),
            "ctr": round(row.get("ctr", 0) * 100, 2),
            "position": round(row.get("position", 0), 1),
        })
    rows.sort(key=lambda x: x["impressions"], reverse=True)
    totals = {
        "clicks": sum(r["clicks"] for r in rows),
        "impressions": sum(r["impressions"] for r in rows),
    }
    (DATA_DIR / "gsc_metrics.json").write_text(
        json.dumps({"site": SITE_URL, "days": DAYS,
                    "fetched_at": datetime.now().isoformat(timespec="seconds"),
                    "rows": rows, "totals": totals},
                   ensure_ascii=False, indent=2),
        encoding="utf-8")
    write_latest("ok", "GSC search data read back to local.", rows, totals)
    print(json.dumps({"status": "ok", "queries": len(rows),
                      "clicks": totals["clicks"], "impressions": totals["impressions"]},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
