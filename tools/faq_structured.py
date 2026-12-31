# -*- coding: utf-8 -*-
"""
FAQPage 结构化 + 可见问答块双写（复用页面已有事实，不新增规格/价格/认证承诺）。
- 有可见 <details class="faq"> 时只补齐 JSON-LD；
- 缺可见块时，按 FAQ_QA 内置文案在 </main> 前插入折叠块，再写 JSON-LD。
双目录（meridian-site-v2 / dist-site）同步。
用法: python faq_structured.py <slug> [<slug> ...]
"""
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
V2 = ROOT / "meridian-site-v2"
DIST = ROOT / "dist-site"

LD_RE = re.compile(r'(<script[^>]+type="application/ld\+json"[^>]*>)(.*?)(</script>)', re.S)
FAQ_RE = re.compile(
    r'<details class="faq"[^>]*>\s*<summary>(.*?)</summary>\s*<p>(.*?)</p>\s*</details>', re.S)

# 问答文案全部来自页面已有陈述；不写具体价格/克重/纱支/认证承诺。
FAQ_QA = {
    "quote": [
        ("What information should the brief include?",
         "Property type, room count, bed sizes, and the programme you're after, plus any crest, palette or deadline. Send it through the form on this page or by email or WhatsApp to the direct line."),
        ("What comes back in the quote?",
         "Programme, piece count, embroidery, freight and duty listed separately, with composition and the tolerance sheet where available. Third-party lab reports are arranged per lot, in your company's name, on request."),
        ("Is there a sample plan?",
         "The reply sets out which pieces to sample, the cost, whether any sample credit applies, and how long the sample takes to reach you."),
        ("How is the request handled?",
         "By email or WhatsApp to the direct line. The form opens your mail client; nothing is stored on this site."),
    ],
    "collections": [
        ("How do I choose between the programmes?",
         "Each construction suits a different room and laundry; choose by hand-feel and the wash cycle your property runs. Per-suite and per-piece prices are confirmed on the formal quote."),
        ("What does the bath range include?",
         "Towels, hand towels, bath mats and face cloths in ring-spun cotton with dobby borders and a sewn-in size label; weight and GSM are confirmed on the spec sheet."),
        ("What if I need something not listed here?",
         "Filled duvets, table linen, pool and beach towels, slippers, shower curtains and laundry bags are supplied against enquiry; composition, size and minimum are confirmed on your quote."),
        ("Can colours be matched to our brand?",
         "The six stock colours are stocked greige and dyed to order, so one programme can match another; custom Pantone matching starts from the 100-piece order."),
    ],
    "bespoke": [
        ("What can be customised?",
         "Sizes, crest or monogram, colour and construction. Most properties change two of the four; these are quoted as part of the programme rather than a separate surcharge."),
        ("What artwork formats do you accept?",
         "AI, EPS, PDF or a clean 600 dpi scan. Digitising and setup are quoted with your order."),
        ("Can you make non-standard bed sizes?",
         "US and AU charts are held as standard; antique frames, split-king, yacht berths and oversized European pillows are patterned to your measurements at no tooling cost."),
        ("How are pieces labelled and packed?",
         "Each piece carries a woven care label, property code and size tab; pieces are poly-bagged, baled per size, and cartons labelled by room number on request."),
    ],
    "builder": [
        ("What does the room builder do?",
         "Enter your room count, bed configuration, programme and par level; it assembles the bill of materials and a consolidated freight estimate. Goods and landed total are confirmed on your formal quote."),
        ("How does par level work?",
         "Two par means one on the bed, one in laundry; three par adds one in store, standard for properties with daily turnover."),
        ("What can I add to the set?",
         "Bath and hand linen, waffle robes, crest embroidery and monogram towels can be included as you build."),
        ("Do I need an email to use it?",
         "No. The builder shows the estimated bill of materials; request a quote when you're ready."),
    ],
    "gallery": [
        ("What does the gallery show?",
         "Bed suites, bath linen, robes, pillows, protectors and fabric details for programme reference. Construction, sizes and piece weights are confirmed in your formal quote."),
        ("Are the colours and embroidery adjustable?",
         "Colours and embroidery are matched to your property spec; the gallery shows finish and hand-feel rather than a fixed catalogue."),
        ("What should I check before ordering?",
         "Programme construction, sizes and the laundry cycle your property runs; the spec is locked against your laundry before production."),
    ],
}


def strip_tags(x):
    return html.unescape(re.sub(r"<[^>]+>", "", x)).strip()


def extract_faq(text):
    out = []
    for q, a in FAQ_RE.findall(text):
        out.append({
            "@type": "Question",
            "name": strip_tags(q),
            "acceptedAnswer": {"@type": "Answer", "text": strip_tags(a)},
        })
    return out


def visible_block(qas):
    rows = "".join(
        f'<details class="faq"><summary>{html.escape(q)}</summary><p>{html.escape(a)}</p></details>'
        for q, a in qas)
    return ('<section><div class="wrap"><h2 class="d2" style="margin:18px 0 24px">Questions buyers ask</h2>'
            f'<div class="rv">{rows}</div></div></section>\n')


def inject(page_path: Path):
    text = page_path.read_text(encoding="utf-8")
    m = LD_RE.search(text)
    if not m:
        return "no-jsonld"

    qas = FAQ_QA.get(page_path.stem)
    if not FAQ_RE.search(text) and qas:
        block = visible_block(qas)
        text = text.replace("</main>", block + "</main>", 1)

    data = json.loads(m.group(2))
    graph = data.get("@graph", [])
    if any(n.get("@type") == "FAQPage" for n in graph):
        return "already"
    found = extract_faq(text)
    if not found:
        return "no-faq"
    graph.append({"@type": "FAQPage", "mainEntity": found})
    data["@graph"] = graph
    block = json.dumps(data, ensure_ascii=False, indent=2)
    text = text[:m.start(2)] + "\n" + block + "\n" + text[m.end(2):]
    page_path.write_text(text, encoding="utf-8", newline="\n")
    return f"faq={len(found)}"


def main():
    slugs = sys.argv[1:] or list(FAQ_QA)
    for slug in slugs:
        results = {}
        for label, root in (("v2", V2), ("dist", DIST)):
            fp = root / f"{slug}.html"
            if not fp.exists():
                results[label] = "missing"
                continue
            results[label] = inject(fp)
        print(f"{slug}: {results}")


if __name__ == "__main__":
    main()
