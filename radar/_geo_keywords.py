# -*- coding: utf-8 -*-
"""
从线索库反推站点 SEO 场景页与地域词候选（只读 radar.db，不改动发信主流程）。
输出：site-audit/seo-automation/lead-keyword-candidates.json
口径：线索是 B2B 名录公司，不是搜索词；本表只决定"为哪些市场/业态准备落地页与内容"，
英文关键词需符合外贸搜索习惯，不直接搬运公司名或本地语标题。
"""
import sqlite3, os, re, json, collections

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, 'data', 'radar.db')
OUT = os.path.normpath(os.path.join(BASE, '..', 'site-audit', 'seo-automation', 'lead-keyword-candidates.json'))

# 站点已 DDP 覆盖市场（站点 trade 页口径），首批地域页只做这些
DDP_MARKETS = {"US", "GB", "AE", "AU", "DE", "FR", "ES", "IT", "CH", "AT", "IE", "NL", "BE", "PT", "GR"}
# 线索主力但暂不做首批落地页（无 DDP/认证/语种未配），仅记词表
LATER = {"NO", "RU", "BY", "KZ", "UZ", "AZ", "KG", "BR", "CO", "CA", "ID", "BR", "RU"}

SEG_PATTERNS = [
    ("boutique_hotel", r"\b(boutique|designer|design hotel|luxury|four-?star)\b", "Boutique hotels & design properties"),
    ("bandb_guesthouse", r"\b(b&b|bed and breakfast|guesthouse|guest house|inn|lodge|motel|hostel|country house)\b", "B&Bs, guesthouses & small hotels"),
    ("serviced_apartment", r"\b(serviced apartment|apartment|residence|extended stay|coliving|co-living|corporate housing)\b", "Serviced apartments & rentals"),
    ("resort_villa", r"\b(resort|villa|spa|charter|yacht|retreat)\b", "Resorts, villas & retreats"),
    ("chain_group", r"\b(chain|group|portfolio|franchise|collection|management company|hospitality group)\b", "Hotel chains & multi-property groups"),
]

c = sqlite3.connect(DB)
c.row_factory = sqlite3.Row
rows = c.execute("select country, source, title, body, org from leads where category='hotel_linen' and archived=0").fetchall()

country_total = collections.Counter()
country_seg = collections.defaultdict(collections.Counter)
source_by_country = collections.defaultdict(collections.Counter)

for r in rows:
    co = r['country'] or "??"
    country_total[co] += 1
    source_by_country[co][r['source']] += 1
    text = ' '.join([str(r['title'] or ''), str(r['body'] or ''), str(r['org'] or '')]).lower()
    for key, pat, _ in SEG_PATTERNS:
        if re.search(pat, text):
            country_seg[co][key] += 1

# 业态建议（站点现有 / 缺口）
existing_seg = {"boutique_hotel", "bandb_guesthouse", "serviced_apartment"}
seg_summary = collections.Counter()
for co in country_seg:
    for k, n in country_seg[co].items():
        seg_summary[k] += n

market_rows = []
for co, n in country_total.most_common():
    tier = "ddp" if co in DDP_MARKETS else ("later" if co != "??" else "unknown")
    segs = country_seg[co].most_common()
    market_rows.append({
        "country": co,
        "leads": n,
        "tier": tier,
        "segments": [{"key": k, "leads": v} for k, v in segs],
        "top_sources": source_by_country[co].most_common(3),
    })

# 业态缺口建议页
seg_pages = []
for key, pat, label in SEG_PATTERNS:
    seg_pages.append({
        "key": key,
        "label": label,
        "leads": seg_summary[key],
        "existing_on_site": key in existing_seg,
        "recommended": "keep" if key in existing_seg else "new-page-after-factcheck",
    })

payload = {
    "note": "由 radar.db 线索反推；仅决定落地页/内容优先级，非搜索词实测排名；关键词需 GSC 数据复核。",
    "total_hotel_linen_leads": len(rows),
    "segment_pages": seg_pages,
    "markets": market_rows,
    "geo_landing_priority": [m["country"] for m in market_rows if m["tier"] == "ddp"][:10],
    "deferred_markets": [m["country"] for m in market_rows if m["tier"] == "later"],
}

os.makedirs(os.path.dirname(OUT), exist_ok=True)
json.dump(payload, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)

print("total:", len(rows))
print("\n业态缺口:")
for s in seg_pages:
    print(f"  {s['key']:20s} leads={s['leads']:5d} existing={s['existing_on_site']} -> {s['recommended']}")
print("\n首批 DDP 市场线索量:")
for m in market_rows:
    if m['tier'] == 'ddp':
        print(f"  {m['country']:4s} {m['leads']:5d}  {[ (x['key'],x['leads']) for x in m['segments'][:3]]}")
print("\n暂缓市场:", [m['country'] for m in market_rows if m['tier']=='later'])
print("\nout:", OUT)
