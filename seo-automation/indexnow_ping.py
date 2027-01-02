# -*- coding: utf-8 -*-
"""
IndexNow 收录推送（零成本、零第三方依赖）。

发文/页面变更后，把 sitemap 内 URL 一次 POST 到 IndexNow 端点，
同时通知 Bing / Yandex / Naver / Seznam 等参与引擎（Google 不参与，走 GSC）。

边界：
  - 只读本地 sitemap.xml 取 URL，不联网抓取页面；
  - 失败只记日志、返回非零退出码，不抛异常中断调度器；
  - 不提交任何未核实信息，key 文件置于站点根目录供引擎校验。

用法：
  python indexnow_ping.py              # 推送 sitemap 全部 URL
  python indexnow_ping.py --verify-key # 先校验线上 key 文件再推送
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = json.loads((BASE / "config.json").read_text(encoding="utf-8"))
SITE_URL = CFG["site_url"].rstrip("/")
HOST = urllib.parse.urlparse(SITE_URL).hostname
PROXY = CFG.get("proxy", "")
DIST = Path(CFG.get("dist_site", str(BASE.parent / "dist-site")))
IDX = CFG.get("indexnow", {})
KEY = IDX.get("key", "")
ENABLED = IDX.get("enabled", True)
LOGS = BASE / "logs"
LOGS.mkdir(exist_ok=True)
API = "https://api.indexnow.org/indexnow"
SITEMAP = DIST / "sitemap.xml"


def opener():
    if PROXY:
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def load_urls():
    """从 sitemap.xml 取本站 URL，去重并限定同 host。"""
    if not SITEMAP.exists():
        return []
    tree = ET.parse(SITEMAP)
    urls = []
    for loc in tree.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc"):
        u = (loc.text or "").strip()
        if u and urllib.parse.urlparse(u).hostname == HOST and u not in urls:
            urls.append(u)
    return urls


def verify_key(op):
    """线上 key 文件须可访问且内容等于 key。返回 (ok, detail)。"""
    if not KEY:
        return False, "no key in config"
    url = f"https://{HOST}/{KEY}.txt"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "MeridianIndexNow/1.0"})
        with op.open(req, timeout=20) as r:
            body = r.read().decode("utf-8", "replace").strip()
        return (r.status == 200 and body == KEY), f"keyfile {r.status} body-match={body == KEY}"
    except urllib.error.HTTPError as e:
        return False, f"keyfile HTTP {e.code}"
    except Exception as e:
        return False, f"keyfile {type(e).__name__}: {e}"


def ping(op, urls):
    body = json.dumps({"host": HOST, "key": KEY, "urlList": urls}).encode("utf-8")
    req = urllib.request.Request(
        API, data=body, method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json",
                 "User-Agent": "MeridianIndexNow/1.0"})
    try:
        with op.open(req, timeout=30) as r:
            code = r.status
            detail = r.read().decode("utf-8", "replace")[:300]
        return code, detail
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:300]
    except Exception as e:
        return 999, f"{type(e).__name__}: {e}"


def write_latest(status, note, urls, code=None):
    out = {"timestamp": datetime.now().isoformat(timespec="seconds"),
           "host": HOST, "key_present": bool(KEY), "status": status,
           "note": note, "url_count": len(urls), "code": code}
    (LOGS / "indexnow-latest.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def main():
    if not ENABLED:
        write_latest("skipped", "indexnow disabled in config", [])
        print(json.dumps({"status": "skipped", "note": "disabled"}))
        return 0
    if not KEY:
        write_latest("skipped", "indexnow key missing", [])
        print(json.dumps({"status": "skipped", "note": "no key"}))
        return 0

    op = opener()
    urls = load_urls()
    if not urls:
        write_latest("error", "no urls parsed from sitemap", [])
        print(json.dumps({"status": "error", "note": "empty sitemap urls"}))
        return 1

    if "--verify-key" in sys.argv:
        ok, detail = verify_key(op)
        if not ok:
            write_latest("error", f"keyfile verify failed: {detail}", urls)
            print(json.dumps({"status": "error", "note": detail}))
            return 1

    code, detail = ping(op, urls)
    # 200 = 已接收；202 = key 校验中（仍属成功）
    ok = code in (200, 202)
    status = "ok" if ok else "error"
    write_latest(status, detail, urls, code)
    print(json.dumps({"status": status, "code": code, "urls": len(urls),
                      "note": detail[:160]}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
