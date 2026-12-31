# -*- coding: utf-8 -*-
"""
Google Search Console (GSC) 搜索数据回读脚手架（零成本、零第三方依赖）。

作用：把 Search Analytics 里真实的 query / clicks / impressions / ctr / position
拉回本地，供关键词与成文选题回填参考。只读取公开于 GSC 后台的本站数据，不联网抓取、
不伪造指标。

凭证边界（安全跳过，不报错退出）：
  - 读取顺序：环境变量 GSC_TOKEN -> credentials/gsc_token.json（{"access_token": "..."}）；
  - 两者都没有 -> status=skipped，留痕后退出 0，等待后续授权；
  - 有 token 但接口返回 401/403/无法访问 -> status=auth_pending，退出 0 并记录原因；
  - 只有拿到有效授权且接口返回 200，才写入 data/gsc_metrics.json。

授权方式（后续二选一，均不产生费用）：
  1) OAuth 桌面授权：在 Google Cloud 控制台为本机 OAuth 客户端跑一次授权，把
     access_token / refresh_token 存入 credentials/gsc_token.json；
  2) 服务账号：在 GSC 资源里加入服务账号邮箱，用其已签 JWT 换取 access_token 后写入。
脚本不内置任何 client secret 或 token，凭证文件不进版本库。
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

# GSC 站点标识：API 要求完整 siteUrl，路径编码后拼进 URL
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
    token = load_token()
    if not token:
        write_latest("skipped", "未检测到 GSC 凭证（环境变量 GSC_TOKEN 或 credentials/gsc_token.json），等待授权后再回读。")
        print(json.dumps({"status": "skipped", "note": "no GSC credential"}, ensure_ascii=False))
        return 0

    try:
        resp = query(token)
    except urllib.error.HTTPError as e:
        note = f"GSC 返回 HTTP {e.code}：授权不足或站点未授权服务账号/OAuth 客户端。"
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
