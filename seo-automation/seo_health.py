# -*- coding: utf-8 -*-
"""
Meridian 独立站 SEO 健康巡检（本地静态全量扫描 + 线上 sitemap 逐一可达性）。
零依赖，仅用 Python stdlib。只做检查与留痕，不修改站点、不自动上线。

本地：遍历 dist_site 下每个业务 HTML，检查 title/description/canonical/OG/
      JSON-LD/图片 alt/h1 唯一性/GA 埋点/禁用口径。
线上：基础 home/robots/sitemap 可达性 + sitemap 内全部 URL 逐一返回 200。

输出：
  logs/health-YYYYMMDD-HHMMSS.json   结构化结果
  logs/health-latest.md               最新报告（人读）
  alerts/alert-YYYYMMDD-HHMMSS.md     仅当存在 error 时落盘
退出码：0=通过(可带 warning)，1=存在 error。
"""
import json
import re
import sys
import time
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = json.loads((BASE / "config.json").read_text(encoding="utf-8"))
DIST = Path(CFG["dist_site"])
SITE_URL = CFG["site_url"].rstrip("/")
GA_ID = CFG.get("ga_measurement_id", "")
H = CFG["health"]

LOGS = BASE / "logs"
ALERTS = BASE / "alerts"
LOGS.mkdir(exist_ok=True)
ALERTS.mkdir(exist_ok=True)

errors, warnings, checks = [], [], []


def add(level, code, msg):
    if level == "error":
        errors.append({"code": code, "msg": msg})
    elif level == "warn":
        warnings.append({"code": code, "msg": msg})
    checks.append({"level": level, "code": code, "msg": msg})


PROXY = CFG.get("proxy", "")
_openers = []
if PROXY:
    _openers.append(urllib.request.build_opener(urllib.request.ProxyHandler({"http": PROXY, "https": PROXY})))
_openers.append(urllib.request.build_opener(urllib.request.ProxyHandler({})))


def fetch(url, timeout=H["http_timeout_sec"]):
    req = urllib.request.Request(url, headers={"User-Agent": "MeridianSEO-Health/1.0"})
    t0 = time.time()
    last = None
    for opener in _openers:
        try:
            with opener.open(req, timeout=timeout) as r:
                body = r.read()
                return r.status, len(body), round(time.time() - t0, 2)
        except Exception as e:
            last = e
    raise last


def meta(html, name):
    m = re.search(r'<meta[^>]+(?:name|property)=["\']' + re.escape(name) +
                  r'["\'][^>]*content=["\']([^"\']*)["\']', html)
    if not m:
        m = re.search(r'<meta[^>]+content=["\']([^"\']*)["\'][^>]+(?:name|property)=["\']' +
                      re.escape(name) + r'["\']', html)
    return m.group(1).strip() if m else ""


def scan_local_page(fp):
    html = fp.read_text(encoding="utf-8")
    page = fp.name
    tag = f"[{page}]"

    title = (re.search(r"<title>(.*?)</title>", html, re.S) or [None, ""])[1].strip()
    desc = meta(html, "description")
    robots = meta(html, "robots")
    canonical = (re.search(r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)["\']', html)
                 or [None, ""])[1]
    og_title = meta(html, "og:title")
    og_desc = meta(html, "og:description")

    if not title:
        add("error", "title-missing", f"{tag} 缺少 <title>")
    elif not (H["title_min_len"] <= len(title) <= H["title_max_len"]):
        add("warn", "title-len", f"{tag} title 长度 {len(title)}（建议 {H['title_min_len']}-{H['title_max_len']}）")

    if not desc:
        add("error", "desc-missing", f"{tag} 缺少 meta description")
    elif not (H["description_min_len"] <= len(desc) <= H["description_max_len"]):
        add("warn", "desc-len", f"{tag} description 长度 {len(desc)}（建议 {H['description_min_len']}-{H['description_max_len']}）")

    if "index" not in robots:
        add("warn", "robots", f"{tag} robots 未含 index：{robots or '空'}")
    if not canonical:
        add("error", "canonical-missing", f"{tag} 缺少 canonical")
    if not og_title or not og_desc:
        add("warn", "og", f"{tag} OG title/description 不完整")

    # JSON-LD 合法性
    ld_blocks = re.findall(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', html, re.S)
    if not ld_blocks:
        add("warn", "jsonld", f"{tag} 未发现 JSON-LD 结构化数据")
    for i, block in enumerate(ld_blocks):
        try:
            json.loads(block)
        except Exception as e:
            add("error", "jsonld-invalid", f"{tag} JSON-LD 第 {i+1} 块无法解析：{e}")

    # 图片引用在位 + alt
    imgs = re.findall(r'<img[^>]+>', html)
    asset_refs = []
    missing_img, no_alt = [], []
    for t in imgs:
        src = re.search(r'src=["\']([^"\']+)["\']', t)
        if not src:
            continue
        s = src.group(1)
        if s.startswith("assets/"):
            asset_refs.append(s)
            if not (DIST / s).exists():
                missing_img.append(s)
        if not re.search(r'\balt=["\'][^"\']+["\']', t):
            no_alt.append(s)
    if missing_img:
        add("error", "img-missing", f"{tag} 本地图片缺失：{', '.join(missing_img)}")
    if no_alt:
        add("warn", "img-alt", f"{tag} 缺 alt：{', '.join(no_alt)}")
    add("warn", "img-count", f"{tag} 本地图片引用 {len(asset_refs)} 张")

    # GA 埋点在位
    if GA_ID and GA_ID not in html:
        add("error", "ga-missing", f"{tag} 未发现 GA 测量 ID {GA_ID}")

    # 禁用/未核实口径扫描（大小写不敏感）
    _html_lower = html.lower()
    for bad in H["forbidden_terms"]:
        if bad.lower() in _html_lower:
            add("error", "forbidden-term", f"{tag} 残留未核实/禁用口径：{bad}")
    if H["warn_feishu_domain"] in html:
        add("error", "external-feishu", f"{tag} 仍引用飞书 CDN（海外访问风险）")

    # h1 唯一性
    h1 = len(re.findall(r"<h1", html))
    if h1 == 0:
        add("warn", "h1-missing", f"{tag} 缺少 <h1>")
    elif h1 > 1:
        add("warn", "multi-h1", f"{tag} 存在 {h1} 个 h1（应唯一）")


# ---------- 1. 本地静态全量扫描 ----------
if not DIST.exists():
    add("error", "dist-missing", f"静态产物目录不存在：{DIST}")
else:
    pages = [p for p in sorted(DIST.glob("*.html"))
             if not p.name.startswith("google")]
    if not pages:
        add("error", "dist-empty", "静态产物目录下无业务 HTML")
    for fp in pages:
        scan_local_page(fp)

# ---------- 2. 线上可达性 ----------
online = {}
for label, path in [("home", "/"), ("robots", "/robots.txt"), ("sitemap", "/sitemap.xml")]:
    url = SITE_URL + path
    try:
        status, size, sec = fetch(url)
        online[label] = {"status": status, "bytes": size, "sec": sec}
        if status != 200:
            add("error", f"online-{label}", f"{url} 返回 {status}")
        else:
            add("warn", f"online-{label}", f"{label} {status} · {size}B · {sec}s")
    except Exception as e:
        add("error", f"online-{label}", f"{url} 不可达：{e}")
        online[label] = {"error": str(e)}

# sitemap 解析 + 逐条 URL 核验
sitemap_urls = []
sm = online.get("sitemap", {})
if sm.get("status") == 200:
    raw = None
    for opener in _openers:
        try:
            with opener.open(urllib.request.Request(
                    SITE_URL + "/sitemap.xml",
                    headers={"User-Agent": "MeridianSEO-Health/1.0"}),
                    timeout=H["http_timeout_sec"]) as r:
                raw = r.read()
            break
        except Exception:
            continue
    if raw is None:
        add("error", "sitemap-invalid", "sitemap 不可达")
    else:
        try:
            root = ET.fromstring(raw)
            sitemap_urls = [u.text for u in root.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
            if not sitemap_urls:
                add("error", "sitemap-empty", "sitemap 无 URL")
            else:
                add("warn", "sitemap-count", f"sitemap 收录 {len(sitemap_urls)} 条 URL")
                for u in sitemap_urls:
                    try:
                        st, sz, sc = fetch(u)
                        if st != 200:
                            add("error", "online-url", f"{u} 返回 {st}")
                        else:
                            add("warn", "online-url", f"{u} {st} · {sz}B · {sc}s")
                    except Exception as e:
                        add("error", "online-url", f"{u} 不可达：{e}")
        except Exception as e:
            add("error", "sitemap-invalid", f"sitemap 解析失败：{e}")

# ---------- 3. 落盘 ----------
stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
result = {
    "timestamp": datetime.now().isoformat(timespec="seconds"),
    "site": SITE_URL,
    "pages_local": len(pages) if DIST.exists() else 0,
    "sitemap_urls": len(sitemap_urls),
    "errors": errors,
    "warnings": warnings,
    "checks": checks,
    "online": online,
}
(BASE / "logs" / f"health-{stamp}.json").write_text(
    json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

lines = [f"# SEO 健康巡检 {result['timestamp']}", ""]
lines.append(f"- 本地业务页：**{result['pages_local']}**　sitemap URL：**{result['sitemap_urls']}**")
lines.append(f"- 错误：**{len(errors)}**　警告：**{len(warnings)}**")
lines.append("")
if errors:
    lines.append("## 错误")
    for e in errors:
        lines.append(f"- **[{e['code']}]** {e['msg']}")
    lines.append("")
if warnings:
    lines.append("## 警告")
    for w in warnings:
        lines.append(f"- [{w['code']}] {w['msg']}")
    lines.append("")
lines.append("## 线上可达性")
for k, v in online.items():
    lines.append(f"- {k}: {v}")
(BASE / "logs" / "health-latest.md").write_text("\n".join(lines), encoding="utf-8")

if errors:
    alert = ["# SEO 巡检告警", "", f"时间：{result['timestamp']}", ""]
    alert += [f"- **[{e['code']}]** {e['msg']}" for e in errors]
    (BASE / "alerts" / f"alert-{stamp}.md").write_text("\n".join(alert), encoding="utf-8")

print(json.dumps({"errors": len(errors), "warnings": len(warnings),
                  "pages": result["pages_local"], "stamp": stamp}, ensure_ascii=False))
sys.exit(1 if errors else 0)
