# -*- coding: utf-8 -*-
"""
Google Search Console (GSC) 搜索数据回读脚手架（零成本、零第三方依赖）。

作用：把 Search Analytics 里真实的 query / clicks / impressions / ctr / position
拉回本地，供关键词与成文选题回填参考。只读取公开于 GSC 后台的本站数据，不联网抓取、
不伪造指标。

凭证边界（安全跳过，不报错退出）：
  - 凭证存 credentials/gsc_token.json（由 gsc_oauth.py 授权生成，含 access/refresh token）；
  - 也兼容环境变量 GSC_TOKEN（裸 access token，单次有效，不续期）；
  - access 过期时用 refresh_token 自动续期并回写文件；
  - 无凭证 -> status=skipped；刷新失败/401/403 -> status=auth_pending，退出 0。
脚本不内置任何 client secret 或 token，凭证文件不进版本库。
"""
import json
import os
import sys
import time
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
TOKEN_FILE = CRED_DIR / "gsc_token.json"
DATA_DIR = BASE / "data"
LOGS = BASE / "logs"
DATA_DIR.mkdir(exist_ok=True)
LOGS.mkdir(exist_ok=True)

GSC_ID = CFG.get("gsc_site_id") or (SITE_URL + "/")
SITE_ID = urllib.parse.quote(GSC_ID, safe="")
API = ("https://www.googleapis.com/webmasters/v3/sites/"
       f"{SITE_ID}/searchAnalytics/query")
TOKEN_URL = "https://oauth2.googleapis.com/token"
DAYS = 28
ROW_LIMIT = 500


def _opener():
    if PROXY:
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def load_creds():
    """返回 dict：含 access_token，可选 refresh_token/client_id/client_secret/expires_at。"""
    env = os.environ.get("GSC_TOKEN", "").strip()
    if env:
        return {"access_token": env}
    if TOKEN_FILE.exists():
        try:
            return json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


def _save(creds):
    TOKEN_FILE.write_text(json.dumps(creds, ensure_ascii=False, indent=2),
                          encoding="utf-8")


def refresh_access(creds):
    """用 refresh_token 换发新 access_token；成功回写并返回新 dict，失败返回 None。"""
    rt = creds.get("refresh_token")
    cid, csec = creds.get("client_id"), creds.get("client_secret")
    if not (rt and cid and csec):
        return None
    body = urllib.parse.urlencode({
        "grant_type": "refresh_token",
        "refresh_token": rt,
        "client_id": cid,
        "client_secret": csec,
    }).encode()
    req = urllib.request.Request(TOKEN_URL, data=body, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with _opener().open(req, timeout=20) as r:
            tok = json.loads(r.read().decode())
        creds["access_token"] = tok["access_token"]
        creds["expires_at"] = int(time.time()) + int(tok.get("expires_in", 3600)) - 60
        _save(creds)
        return creds
    except Exception:
        return None


def valid_token(creds):
    """返回可用 access token；过期则续期。无/失败返回 None。"""
    if not creds:
        return None
    exp = creds.get("expires_at")
    if exp and int(time.time()) < int(exp):
        return creds["access_token"]
    refreshed = refresh_access(creds)
    return refreshed["access_token"] if refreshed else None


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
    md = [f"# GSC 回读 {out['timestamp']}", "",
          f"- 状态：**{status}**", f"- 说明：{note}",
          f"- 回溯窗口：近 {DAYS} 天"]
    if total:
        md += [f"- 总点击：{total.get('clicks', 0)}　总展现：{total.get('impressions', 0)}"]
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
    creds = load_creds()
    token = valid_token(creds)
    if not token:
        if creds and creds.get("refresh_token"):
            write_latest("auth_pending", "refresh_token 续期失败，需重新运行 gsc_oauth.py 授权。")
            print(json.dumps({"status": "auth_pending", "note": "refresh failed"}))
            return 0
        write_latest("skipped", "未检测到 GSC 凭证（gsc_token.json 或环境变量 GSC_TOKEN），等待授权后再回读。")
        print(json.dumps({"status": "skipped", "note": "no GSC credential"}, ensure_ascii=False))
        return 0

    try:
        resp = query(token)
    except urllib.error.HTTPError as e:
        note = f"GSC 返回 HTTP {e.code}：授权不足或站点未授权该 OAuth 客户端。"
        write_latest("auth_pending", note)
        print(json.dumps({"status": "auth_pending", "http": e.code}, ensure_ascii=False))
        return 0
    except Exception as e:
        write_latest("auth_pending", f"请求失败：{e}")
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
    write_latest("ok", "GSC 搜索数据已回读本地。", rows, totals)
    print(json.dumps({"status": "ok", "queries": len(rows),
                      "clicks": totals["clicks"], "impressions": totals["impressions"]},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
