# -*- coding: utf-8 -*-
"""
深度技术 SEO 补充诊断（只读，不改站）。
覆盖 health 脚本未覆盖项：跨页 title/description 重复、canonical 错配、
站内死链、og:image 在位、JSON-LD 类型分布、每页内链数、h1 文本。
零依赖 stdlib。
"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
CFG = json.loads((BASE / "seo-automation" / "config.json").read_text(encoding="utf-8"))
DIST = Path(CFG["dist_site"])
SITE = CFG["site_url"].rstrip("/")

pages = sorted(p for p in DIST.glob("*.html") if not p.name.startswith("google"))

by_title, by_desc = defaultdict(list), defaultdict(list)
report = {"pages": [], "duplicate_title": [], "duplicate_desc": [], "dead_links": [],
          "canonical_mismatch": [], "missing_og_image": [], "missing_h1": [], "ld_types": defaultdict(list)}

slug_to_file = {p.stem: p.name for p in pages}

def resolve(href):
    """站内 clean URL -> 本地文件名；返回 None 表示外链/锚点。"""
    if href.startswith(("http://", "https://", "mailto:", "tel:", "whatsapp:", "#", "data:")):
        return None
    path = href.split("?")[0].split("#")[0]
    if path in ("/", ""):
        return "index.html"
    path = path.lstrip("/")
    if path.endswith(".html"):
        return path
    if path in slug_to_file:
        return slug_to_file[path]
    return None

for p in pages:
    html = p.read_text(encoding="utf-8")
    slug = p.stem
    title = (re.search(r"<title>(.*?)</title>", html, re.S) or [None, ""])[1].strip()
    desc_m = re.search(r'<meta[^>]+name="description"[^>]*content="([^"]*)"', html)
    desc = desc_m.group(1).strip() if desc_m else ""
    canon = (re.search(r'<link[^>]+rel="canonical"[^>]*href="([^"]+)"', html) or [None, ""])[1]
    og_img = (re.search(r'<meta[^>]+property="og:image"[^>]*content="([^"]*)"', html) or [None, ""])[1]
    h1s = re.findall(r"<h1[^>]*>(.*?)</h1>", html, re.S)
    h1_text = " ".join(re.sub(r"<[^>]+>", "", x).strip() for x in h1s).strip()

    by_title[title].append(slug)
    by_desc[desc].append(slug)

    # canonical 一致性
    expected = f"{SITE}/{slug}"
    if slug == "index":
        expected = SITE + "/"
    if canon.rstrip("/") != expected.rstrip("/"):
        report["canonical_mismatch"].append({"page": p.name, "canonical": canon, "expected": expected})

    # og:image 文件在位
    if og_img:
        rel = og_img.replace(SITE, "").lstrip("/")
        if not (DIST / rel).exists():
            report["missing_og_image"].append({"page": p.name, "og_image": og_img})
    else:
        report["missing_og_image"].append({"page": p.name, "og_image": None})

    if not h1_text:
        report["missing_h1"].append(p.name)

    # 站内链接
    hrefs = re.findall(r'href="([^"]+)"', html)
    internal, dead = 0, []
    for h in hrefs:
        fn = resolve(h)
        if fn is None:
            continue
        internal += 1
        if not (DIST / fn).exists():
            dead.append(h)
    if dead:
        report["dead_links"].append({"page": p.name, "dead": sorted(set(dead))})

    # JSON-LD 类型（展开 @graph / 数组）
    def walk(node, acc):
        if isinstance(node, list):
            for x in node:
                walk(x, acc)
        elif isinstance(node, dict):
            if "@graph" in node:
                walk(node["@graph"], acc)
            if "@type" in node:
                acc.append(node["@type"])
            for k, v in node.items():
                if k not in ("@type", "@id"):
                    walk(v, acc)

    for block in re.findall(r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>', html, re.S):
        try:
            data = json.loads(block)
            types = []
            walk(data, types)
            for t in types:
                report["ld_types"][t].append(slug)
        except Exception:
            pass

    report["pages"].append({"page": p.name, "title": title, "desc_len": len(desc),
                            "internal_links": internal, "h1": h1_text[:60]})

for t, slugs in by_title.items():
    if len(slugs) > 1 and t:
        report["duplicate_title"].append({"title": t, "pages": slugs})
for d, slugs in by_desc.items():
    if len(slugs) > 1 and d:
        report["duplicate_desc"].append({"desc": d[:80], "pages": slugs})

report["ld_types"] = {k: sorted(set(v)) for k, v in report["ld_types"].items()}

print(json.dumps({
    "pages": len(pages),
    "dup_title": len(report["duplicate_title"]),
    "dup_desc": len(report["duplicate_desc"]),
    "dead_links": len(report["dead_links"]),
    "canonical_mismatch": len(report["canonical_mismatch"]),
    "missing_og_image": len(report["missing_og_image"]),
    "missing_h1": len(report["missing_h1"]),
    "ld_types": report["ld_types"],
}, ensure_ascii=False, indent=2))

out = BASE / "tools" / "seo-deep-latest.json"
out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print("\nwritten:", out)
