# -*- coding: utf-8 -*-
"""
SEO 成文文章自动发布闭环（零成本，不调付费 API）。

流程：
  1) 读取 articles/ 下 status=draft 的成文文章 JSON；
  2) 合规闸口扫描：命中价格 / 工厂身份 / 认证自我宣称 / 性能承诺 / 占位符 等未核实口径，
     该篇标 blocked、记录原因，不生成页面；
  3) 通过闸口：生成独立静态页 <slug>.html（复用站点 header/footer/head 模板），
     同步写入 meridian-site-v2 与 dist-site；更新 journal 列表与 sitemap.xml；
  4) 状态写回 JSON：draft -> published / blocked。
  5) 默认只生成本地文件；加 --deploy 才调用 wrangler 上传 CF Worker。

边界：自动稿只允许行业通用知识（选型方法、术语、流程、采购清单）。
规格克重/纱支/件重/价格/认证/交期等未核实内容不得写死，统一以 per formal quote 口径表述。
"""
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
ART_DIR = BASE / "articles"
ART_DIR.mkdir(exist_ok=True)
V2 = Path(r"C:\Users\Administrator\Doubao\chats\2026-12-09\new-chat\meridian-site-v2")
DIST = Path(r"C:\Users\Administrator\Doubao\chats\2026-12-09\new-chat\dist-site")
DOMAIN = "https://meridianlinens.com"
SITE_NAME = "Meridian Hotel Linen Atelier"
GA = "G-ZGZ89KDD98"

# ---------- 闸口规则：命中即阻断（不发布） ----------
BLOCK_RULES = [
    (r"\$\s?\d", "出现具体美元价格数字"),
    (r"priceCurrency", "出现 priceCurrency 结构化价格"),
    (r"USD\s*\d", "出现 USD 金额"),
    (r"US\$\s?\d", "出现 US$ 金额"),
    (r"own\s+mill", "自称自有织造厂"),
    (r"own\s+factory", "自称自有工厂"),
    (r"we\s+manufacture", "自称生产制造方"),
    (r"our\s+factory", "自称我方工厂"),
    (r"factory\s+direct", "factory direct 工厂直销口径"),
    (r"mill[- ]direct", "mill-direct 织厂直供口径"),
    (r"our\s+mill", "自称我方织厂"),
    (r"mill\s+owner", "自称织厂业主"),
    (r"same\s+mill", "same mill 暗示自有车间"),
    (r"line\s+walk", "承诺车间走线验厂"),
    (r"embroidery\s+floor", "承诺自有刺绣车间"),
    (r"audit\s+(the\s+)?mill", "承诺验厂自有工厂"),
    (r"in-house\s+factory", "自称内部工厂"),
    (r"woven and embroidered in Nantong", "织绣产地自我宣称"),
    (r"OEKO-?TEX\s+(certified|standard\s*100\b)", "本站自我宣称 OEKO-TEX 认证"),
    (r"BSCI\s+certified", "本站自我宣称 BSCI 认证"),
    (r"\bRDS\b", "本站自我宣称 RDS 认证"),
    (r"ISO\s*9001\s+certified", "本站自我宣称 ISO 9001"),
    (r"antibacterial", "抗菌性能承诺"),
    (r"anti-mite|anti\s+mite", "防螨性能承诺"),
    (r"waterproof", "防水性能承诺"),
    (r"anti-static", "抗静电性能承诺"),
    (r"待核对|TODO|\[ \]|XXX", "残留待核对占位符"),
    (r"best\s+hotel\s+linen|number\s+one|#1\b", "绝对化排名宣称"),
]
# 数值类：自动稿不得写死未经核实的克重/纱支区间（白名单：MOQ 100、已核实运费口径）
WARN_RULES = [
    (r"\b\d{2,3}\s?gsm\b", "写死 GSM 数值"),
    (r"\b\d{2,3}s\b", "写死纱支规格"),
]

# 相关文章分组：用于成文页 Related guides 内链（同组优先，跨组补足）
RELATED_GROUPS = {
    "segment": ["boutique-hotel-linen-programme", "bandb-linen-wholesale",
                "serviced-apartment-linen", "resort-villa-linen-programme",
                "hotel-chains-multi-property-linen"],
    "category": ["choose-boutique-hotel-sheets", "hotel-towels-buying-guide",
                 "hotel-duvet-protector-wholesale", "white-label-hotel-towels-logo",
                 "hotel-bed-linen-sets-wholesale", "hotel-bath-mats-rugs"],
    "method": ["hotel-linen-by-pallet", "hotel-linen-rotation-laundry-par",
               "sourcing-hotel-linen-china", "wholesale-hotel-linen-terms",
               "planning-a-hotel-linen-programme", "dye-lot-colour-consistency",
               "hotel-sheet-sizes-mattress-depth", "hotel-linen-quote-request-checklist"],
}


def load_article_meta():
    """slug -> {title, kick, desc} for internal related links."""
    meta = {}
    for jf in ART_DIR.glob("*.json"):
        try:
            a = json.loads(jf.read_text(encoding="utf-8"))
            meta[a["slug"]] = {"title": a["title"], "kick": a.get("kick", "Guide"),
                               "desc": a.get("desc", "")}
        except Exception:
            continue
    return meta


def related_for(slug, meta, limit=3):
    group = next((g for g, slugs in RELATED_GROUPS.items() if slug in slugs), None)
    picks = [s for s in RELATED_GROUPS[group] if s != slug] if group else []
    for g, slugs in RELATED_GROUPS.items():
        if len(picks) >= limit:
            break
        for s in slugs:
            if s != slug and s not in picks:
                picks.append(s)
            if len(picks) >= limit:
                break
    return [{"slug": s, **meta[s]} for s in picks[:limit] if s in meta]


def gate_scan(article):
    """返回 (blocked: list[str], warns: list[str])。"""
    blob = " ".join([
        article.get("title", ""), article.get("desc", ""),
        json.dumps(article.get("sections", []), ensure_ascii=False),
        json.dumps(article.get("faq", []), ensure_ascii=False),
    ]).lower()
    blocked, warns = [], []
    for pat, why in BLOCK_RULES:
        if re.search(pat, blob):
            blocked.append(why)
    for pat, why in WARN_RULES:
        if re.search(pat, blob):
            warns.append(why)
    return blocked, warns


def extract_chrome():
    """从现有 journal.html 抽取 header / footer 复用。"""
    src = (DIST / "journal.html").read_text(encoding="utf-8")
    h_start = src.index("<!-- ============ TOP BAR ============ -->")
    h_end = src.index("<main>")
    header = src[h_start:h_end].strip()
    f_start = src.index("<!-- ============ FOOTER ============ -->")
    f_end = src.index("</footer>", f_start) + len("</footer>")
    footer = src[f_start:f_end].strip()
    return header, footer


def head_html(art):
    slug = art["slug"]
    url = f"{DOMAIN}/{slug}"
    faq = art.get("faq", [])
    graph = [
        {"@type": "Organization", "@id": "#org", "name": SITE_NAME,
         "url": DOMAIN + "/", "email": "sales@meridianlinens.com",
         "address": {"@type": "PostalAddress", "addressLocality": "Nantong",
                     "addressRegion": "Jiangsu", "addressCountry": "CN"},
         "contactPoint": {"@type": "ContactPoint", "contactType": "sales",
                          "telephone": "+86 13437285164",
                          "email": "sales@meridianlinens.com",
                          "availableLanguage": ["English"]},
         "description": "Trade-only supplier of made-to-measure hotel bed and bath linen. MOQ 100 pieces per item, DDP to EU, UK, US, AU and UAE.",
         "sameAs": ["https://enterpriseleague.com/company/meridian-hotel-linen-atelier"]},
        {"@type": "WebSite", "@id": "#site", "publisher": {"@id": "#org"},
         "name": "Meridian", "url": DOMAIN + "/"},
        {"@type": "WebPage", "@id": "#page", "url": url,
         "name": art["title"], "description": art["desc"], "inLanguage": "en",
         "datePublished": art.get("published_at", "")},
    ]
    if faq:
        graph.append({"@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q,
             "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]})
    ld = json.dumps({"@context": "https://schema.org", "@graph": graph},
                    ensure_ascii=False, indent=2)
    return f"""<meta charset="utf-8">
<meta name="google-site-verification" content="fjm9YBejpiDmctzVa6x65OMK-FvKsGiztpUla9MsCsE" />
<script async src="https://www.googletagmanager.com/gtag/js?id={GA}"></script>
<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}gtag('js',new Date());gtag('config','{GA}');</script>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{art['title']}</title>
<meta name="description" content="{art['desc']}">
<meta name="robots" content="index, follow">
<link rel="canonical" href="{url}">
<meta name="keywords" content="{art.get('kw', '')}">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' fill='%2316130F'/%3E%3Ctext x='16' y='23' font-family='Georgia,serif' font-size='18' fill='%23F7F4EE' text-anchor='middle'%3EM%3C/text%3E%3C/svg%3E">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="preload" as="image" href="assets/hero.jpg">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Cormorant+Garamond:ital,wght@0,300;0,400;0,500;1,300;1,400&family=Inter:wght@300;400;500;600&display=swap">
<link rel="stylesheet" href="assets/site.css">
<noscript><style>.rv{{opacity:1;transform:none}}</style></noscript>
<meta property="og:type" content="website">
<meta property="og:locale" content="en_US">
<meta property="og:url" content="{url}">
<meta property="og:title" content="{art['title']}">
<meta property="og:description" content="{art['desc']}">
<meta property="og:image" content="{DOMAIN}/assets/hero.jpg">
<meta property="og:image:width" content="1600">
<meta property="og:image:height" content="900">
<meta property="og:site_name" content="{SITE_NAME}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{art['title']}">
<meta name="twitter:description" content="{art['desc']}">
<meta name="twitter:image" content="{DOMAIN}/assets/hero.jpg">
<script type="application/ld+json">
{ld}
</script>"""


def body_html(art, related=None):
    secs = []
    for i, s in enumerate(art.get("sections", []), 1):
        paras = "".join(f"<p>{p}</p>" for p in s.get("paras", []))
        secs.append(
            f'<article class="art" id="{art["slug"]}-s{i}">'
            f'<span class="kick">{art.get("kick", "Guide")} · {i:02d}</span>'
            f'<h2>{s["h"]}</h2>{paras}</article>')
    faq = art.get("faq", [])
    faq_html = ""
    if faq:
        rows = "".join(
            f'<div class="art"><h4>{q}</h4><p class="small">{a}</p></div>'
            for q, a in faq)
        faq_html = f'<section><div class="wrap jgrid"><div class="arts"><h3 style="margin:18px 0">Questions buyers ask</h3>{rows}</div></div></section>'
    rel = related or []
    rel_html = ""
    if rel:
        cards = "".join(
            f'<article class="art"><span class="kick">{r["kick"]}</span>'
            f'<h2><a href="{r["slug"]}" style="color:inherit">{r["title"]}</a></h2>'
            f'<p class="small">{r["desc"]}</p></article>'
            for r in rel)
        rel_html = ('<section><div class="wrap jgrid"><div class="arts">'
                    '<h3 style="margin:18px 0">Related guides</h3>' + cards +
                    '</div></div></section>')
    return f"""<div class="view" id="v-journal">
  <div class="phero">
    <div class="wrap">
      <span class="eyebrow">Fabric guide · {art.get('kick', '')}</span>
      <h1 class="d1" style="font-size:clamp(34px,4.6vw,58px)">{art['title']}</h1>
      <p class="lead">{art['desc']}</p>
    </div>
  </div>
  <section><div class="wrap jgrid"><div class="arts">{''.join(secs)}</div></div></section>
  {faq_html}
  {rel_html}
  <section class="band" style="padding-bottom:clamp(50px,7vw,90px)">
    <div class="wrap" style="text-align:center">
      <p class="em" style="font-size:clamp(22px,3vw,38px);color:var(--paper);line-height:1.3;max-width:26ch;margin:0 auto">Compare your spec against our programmes.</p>
      <div class="hero-cta" style="justify-content:center;margin-top:34px">
        <a href="quote" class="btn btn--solid-light">Request pricing</a>
        <a href="builder" class="btn btn--light">Build a room set</a>
      </div>
    </div>
  </section>
</div>"""


def render(art, header, footer, related=None):
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
{head_html(art)}
</head>
<body>

{header}

<main>

{body_html(art, related)}

</main>

{footer}

<script src="assets/site.js" defer></script>
</body>
</html>
"""


def update_journal_index(art, header, footer):
    """在 journal.html 文章区末尾追加一张卡片链接（不动现有 j1–j13）。"""
    for root in (V2, DIST):
        j = root / "journal.html"
        html = j.read_text(encoding="utf-8")
        card = (f'<article class="art" id="{art["slug"]}">'
                f'<span class="kick">{art.get("kick", "Guide")}</span>'
                f'<h2><a href="{art["slug"]}" style="color:inherit">{art["title"]}</a></h2>'
                f'<p class="small">{art["desc"]}</p></article>')
        if f'id="{art["slug"]}"' in html:
            continue
        marker = '</div>\n    </div>\n  </section>\n\n  <section class="band"'
        if marker in html:
            html = html.replace(marker, f'{card}\n      </div>\n    </div>\n  </section>\n\n  <section class="band"', 1)
        j.write_text(html, encoding="utf-8", newline="\n")


def update_sitemap(new_slug, title):
    for root in (V2, DIST):
        sm = root / "sitemap.xml"
        text = sm.read_text(encoding="utf-8")
        loc = f"{DOMAIN}/{new_slug}"
        if loc in text:
            continue
        entry = (f'  <url>\n    <loc>{loc}</loc>\n'
                 f'    <changefreq>monthly</changefreq>\n    <priority>0.6</priority>\n  </url>\n')
        text = text.replace("</urlset>", entry + "</urlset>")
        sm.write_text(text, encoding="utf-8", newline="\n")


def main():
    do_deploy = "--deploy" in sys.argv
    rebuild = "--rebuild" in sys.argv
    header, footer = extract_chrome()
    meta = load_article_meta()
    published, blocked, skipped, rebuilt = [], [], [], []

    for jf in sorted(ART_DIR.glob("*.json")):
        art = json.loads(jf.read_text(encoding="utf-8"))
        slug = art.get("slug", jf.stem)
        related = related_for(slug, meta)

        if art.get("status") == "draft":
            reasons, warns = gate_scan(art)
            if reasons:
                art["status"] = "blocked"
                art["block_reason"] = reasons
                art["warns"] = warns
                jf.write_text(json.dumps(art, ensure_ascii=False, indent=2), encoding="utf-8")
                blocked.append((slug, reasons))
                continue

            page = render(art, header, footer, related)
            for root in (V2, DIST):
                (root / f"{slug}.html").write_text(page, encoding="utf-8", newline="\n")
            update_journal_index(art, header, footer)
            update_sitemap(slug, art["title"])
            art["status"] = "published"
            art["published_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            if warns:
                art["warns"] = warns
            jf.write_text(json.dumps(art, ensure_ascii=False, indent=2), encoding="utf-8")
            published.append(slug)
        elif art.get("status") == "published" and rebuild:
            page = render(art, header, footer, related)
            for root in (V2, DIST):
                (root / f"{slug}.html").write_text(page, encoding="utf-8", newline="\n")
            rebuilt.append(slug)
        else:
            skipped.append(slug)

    result = {"published": published, "blocked": blocked, "skipped": skipped,
              "rebuilt": rebuilt, "deploy": do_deploy,
              "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    print(json.dumps(result, ensure_ascii=False, indent=2))

    if do_deploy and (published or rebuilt):
        proc = subprocess.run(
            ["npx", "wrangler", "deploy"], cwd=str(BASE.parent),
            capture_output=True, text=True, encoding="utf-8")
        print("wrangler exit:", proc.returncode)
        print(proc.stdout[-2000:])
        if proc.stderr:
            print(proc.stderr[-1000:])


if __name__ == "__main__":
    main()
