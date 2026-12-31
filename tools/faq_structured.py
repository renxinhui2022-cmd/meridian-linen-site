# -*- coding: utf-8 -*-
"""
把页面正文可见的 <details class="faq"> 问答序列化为 FAQPage JSON-LD。
仅复用页面已有文案，不新增问答；双目录（meridian-site-v2 / dist-site）同步。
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


def inject(page_path: Path):
    text = page_path.read_text(encoding="utf-8")
    m = LD_RE.search(text)
    if not m:
        return "no-jsonld"
    data = json.loads(m.group(2))
    graph = data.get("@graph", [])
    if any(n.get("@type") == "FAQPage" for n in graph):
        return "already"
    qas = extract_faq(text)
    if not qas:
        return "no-faq"
    graph.append({"@type": "FAQPage", "mainEntity": qas})
    data["@graph"] = graph
    block = json.dumps(data, ensure_ascii=False, indent=2)
    text = text[:m.start(2)] + "\n" + block + "\n" + text[m.end(2):]
    page_path.write_text(text, encoding="utf-8", newline="\n")
    return f"faq={len(qas)}"


def main():
    slugs = sys.argv[1:]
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
