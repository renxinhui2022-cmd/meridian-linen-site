# -*- coding: utf-8 -*-
"""
Build static multi-page site from the SPA single-file index.html.
Outputs meridian-site-v2/ : 10 standalone HTML pages + shared site.css/site.js.
"""
import re, os, shutil, json, io

BASE = r"C:\Users\Administrator\Doubao\chats\2026-12-09\new-chat"
SRC = os.path.join(BASE, "meridian-site", "index.html")
V2  = os.path.join(BASE, "meridian-site-v2")
ASSETS = os.path.join(V2, "assets")

raw = io.open(SRC, encoding="utf-8").read()

# ---------- extract CSS ----------
css_m = re.search(r"<style>(.*?)</style>", raw, re.S)
css_text = css_m.group(1)
# Static multi-page: only one view per page, so show the view by default (no SPA active toggle).
css_text = css_text.replace(".view{display:none}", ".view{display:block}")
io.open(os.path.join(ASSETS, "site.css"), "w", encoding="utf-8", newline="\n").write(css_text)

# ---------- slice shared blocks ----------
def between(start_mark, end_mark, text):
    i = text.index(start_mark)
    j = text.index(end_mark, i)
    return text[i:j]

# header block: topbar -> just before <main>
header_block = between("<!-- ============ TOP BAR ============ -->", "<main>", raw).strip()

# footer block: footer comment -> just before the <script> tag
footer_block = between("<!-- ============ FOOTER ============ -->", "<script>", raw).strip()

# ---------- slice view blocks ----------
main_i = raw.index("<main>")
main_e = raw.index("</main>", main_i)
main_body = raw[main_i:main_e]

def slice_view(vid):
    start = re.search(r'<div class="view[^"]*" id="%s">' % re.escape(vid), main_body)
    if not start:
        raise SystemExit("view not found: " + vid)
    s = start.start()
    nxt = re.search(r'<div class="view', main_body[start.end():])
    e = start.end() + nxt.start() if nxt else len(main_body)
    return main_body[s:e].strip()

views = {vid: slice_view(vid) for vid in
         ["v-home","v-collections","v-bespoke","v-trade","v-sector",
          "v-journal","v-builder","v-quote"]}

# ---------- internal link rewrite ----------
ROUTE_FILE = {
    "#/": "/", "#/collections": "collections", "#/bespoke": "bespoke",
    "#/trade": "trade", "#/builder": "builder", "#/journal": "journal",
    "#/quote": "quote", "#/hotels": "hotels", "#/bandb": "bandb",
    "#/apartments": "apartments", "#/gallery": "gallery",
}
def rewrite_links(html):
    return re.sub(r'href="#(/[^"]*)"',
                  lambda m: 'href="%s"' % ROUTE_FILE.get("#"+m.group(1), "#"+m.group(1)), html)

header_block = rewrite_links(header_block)
footer_block = rewrite_links(footer_block)

# Inject Gallery nav link (desktop nav + mobile menu share the same anchor text)
_gal_nav = '<a href="journal" data-go="#/journal">Fabric Guide</a>'
_gal_nav_new = _gal_nav + '\n      <a href="gallery" data-go="#/gallery">Gallery</a>'
header_block = header_block.replace(_gal_nav, _gal_nav_new)
footer_block = footer_block.replace(
    '<a href="collections" data-go="#/collections">Bath &amp; robes</a>',
    '<a href="collections" data-go="#/collections">Bath &amp; robes</a>\n        <a href="gallery" data-go="#/gallery">Linen gallery</a>')

for k in views:
    views[k] = rewrite_links(views[k])

# ---------- page meta ----------
SITE = "Meridian Hotel Linen Atelier"
DOMAIN = "https://meridianlinens.com"
PAGES = [
    dict(file="index.html", view="v-home", sector=None, priority="1.0", changefreq="weekly",
         title="Meridian — Wholesale Hotel Linen, Bulk Sheets, Towels and Robes",
         desc="Wholesale trade-only hotel linen for boutiques and apartments: bulk sheets, towels, robes, pillows, MOQ 100, crest embroidery, freight to EU, UK, US, AU, UAE.",
         kw="wholesale hotel linen, hotel bedding supplier, bulk bed sheets, commercial hotel towels, boutique hotel linens, sateen bed linen, hotel robe supplier, trade bed linen",
         page_name="Wholesale Hotel Linen — Bed Sheets, Towels, Robes & Bedding",
         page_desc="Trade-only hotel linen supplier for boutique hotels, B&Bs and serviced apartments."),
    dict(file="collections.html", view="v-collections", sector=None, priority="0.9", changefreq="weekly",
         title="Hotel Linen Programmes — Sateen Sheets, Towels & Robes | Meridian",
         desc="Four trade-only hotel linen programmes for commercial laundry: 120s, 100s, 60s sateen and poly-cotton. Bulk sheets, towels, robes and accessories, MOQ 100 per item.",
         kw="hotel bedding programmes, bulk sateen sheets, commercial hotel towels, wholesale hotel robes, bed linen collection",
         page_name="Hotel Linen Programmes",
         page_desc="Four trade-only bed and bath linen programmes specified for commercial laundry."),
    dict(file="bespoke.html", view="v-bespoke", sector=None, priority="0.7", changefreq="monthly",
         title="Bespoke Hotel Linen — Sizes, Crest, Colour & Embroidery | Meridian",
         desc="Made-to-measure hotel linen: custom sizes, embroidered crest, colourways and construction. Adjusted to your property spec, quoted on request. MOQ 100 per item.",
         kw="custom hotel linen, embroidered bed linen, crest embroidery, bespoke bedding supplier, custom sizes hotel sheets",
         page_name="Bespoke Hotel Linen",
         page_desc="Sizes, crest, colour and construction built around your property specification."),
    dict(file="trade.html", view="v-trade", sector=None, priority="0.8", changefreq="monthly",
         title="Trade Programme — Terms, Tiers, Freight & Lead Times | Meridian",
         desc="Trade terms, bulk pricing tiers, freight and Incoterms, samples, lead times and reorder policy for hotel buyers. DDP to EU, UK, US, AU and UAE; MOQ 100 per item.",
         kw="hotel linen trade terms, wholesale bedding supplier, DDP hotel linen, bulk linen pricing, hotel buyer FAQ",
         page_name="Trade Programme",
         page_desc="Terms, tiers, freight, samples, lead times and reorder policy in one place."),
    dict(file="builder.html", view="v-builder", sector=None, priority="0.7", changefreq="monthly",
         title="Room Builder — Assemble a Hotel Linen Bill of Materials | Meridian",
         desc="Enter room count to assemble a bill of materials and consolidated freight estimate for your hotel, B&B or apartments. Landed total confirmed on your formal quote.",
         kw="hotel linen calculator, room set builder, bed linen bill of materials, bulk linen quantity planner",
         page_name="Room Builder",
         page_desc="Assemble a bill of materials and consolidated freight estimate for your property."),
    dict(file="quote.html", view="v-quote", sector=None, priority="0.6", changefreq="monthly",
         title="Request Pricing — Hotel Linen Quote & Samples | Meridian",
         desc="Request a formal itemised hotel linen quote with certificates attached. Tell us about the property; swatch box and sample plan outlined in the reply. Email or WhatsApp.",
         kw="hotel linen quote, bulk bedding quotation, request samples hotel linen, wholesale linen inquiry",
         page_name="Request Pricing",
         page_desc="Formal itemised quote with certificates attached; samples and swatch box on request."),
    dict(file="journal.html", view="v-journal", sector=None, priority="0.8", changefreq="weekly",
         title="Fabric Guide — Read the Label Like a Hotel Buyer | Meridian",
         desc="Thread count, gsm, yarn, weave and dye-lot notes for ordering white hotel linen: the checklist we use when inspecting a lot. Trade knowledge for buyers.",
         kw="hotel linen guide, thread count guide, gsm towels, cotton sateen bedding, fabric buying guide",
         page_name="Fabric Guide",
         page_desc="Thread count, gsm, yarn, weave and dye-lot notes for ordering white hotel linen."),
    dict(file="hotels.html", view="v-sector", sector="#/hotels", priority="0.6", changefreq="monthly",
         title="Hotel Linen for Boutique Hotels & Design Properties | Meridian",
         desc="Three par, one dye lot, your crest on the pillow. Bed and bath linen matched to one lot for boutique hotels; rotation, Queen/King sizes and reorder consistency.",
         kw="boutique hotel bedding, hotel linen supply, crest hotel sheets, matched bed bath linen",
         page_name="Hotel Linen for Boutique Hotels",
         page_desc="Rotation, one dye lot bed and bath, and year-three reorder consistency for design-led properties."),
    dict(file="bandb.html", view="v-sector", sector="#/bandb", priority="0.6", changefreq="monthly",
         title="Linen for B&Bs, Guesthouses & Small Hotels | Meridian",
         desc="Trade-priced linen for small properties from 100 pieces per item. Consolidated sea freight keeps B&Bs and guesthouses away from retail parcel costs.",
         kw="B&B bedding supply, guesthouse linen, small hotel bedding, wholesale linen small order",
         page_name="Linen for B&Bs and Guesthouses",
         page_desc="Trade-priced linen for small properties, consolidated freight, white that survives guest laundry."),
    dict(file="apartments.html", view="v-sector", sector="#/apartments", priority="0.6", changefreq="monthly",
         title="Linen for Serviced Apartments & Rentals | Meridian",
         desc="One spec sheet per unit type, standardised colour and hand-feel across every serviced apartment; buffer stock and repeat orders matching the first delivery.",
         kw="serviced apartment linen, rental property bedding, short stay linen supply, standardised bed linen",
         page_name="Linen for Serviced Apartments",
         page_desc="One spec per unit type, standardised across every apartment, buffer stock and matching reorders."),
    dict(file="gallery.html", view=None, sector=None, priority="0.6", changefreq="monthly", static="gallery",
         title="Linen Gallery — Bedding, Bath, Robes & Fabric Details | Meridian",
         desc="Trade hotel linen details: bed suites, towels, robes, pillows, protectors, embroidery and production, stocking and loading scenes; samples per formal quote.",
         kw="hotel linen gallery, bedding details, hotel towel images, robe detail, fabric close-up, embroidery crest, textile workshop, linen warehouse, container loading, hotel linen supply chain",
         page_name="Linen Gallery",
         page_desc="Bed suites, bath linen, robes, protection and fabric details for programme reference."),
]

# ---------- JSON-LD builders ----------
ORG = {
  "@type":"Organization","@id":"#org","name":SITE,
  "url":DOMAIN+"/","email":"sales@meridianlinens.com",
  "address":{"@type":"PostalAddress","addressLocality":"Nantong","addressRegion":"Jiangsu","addressCountry":"CN"},
  "contactPoint":{"@type":"ContactPoint","contactType":"sales","telephone":"+86 13437285164",
    "email":"sales@meridianlinens.com","availableLanguage":["English"]},
  "description":"Trade-only supplier of made-to-measure hotel bed and bath linen. MOQ 100 pieces per item, DDP to EU, UK, US, AU and UAE.",
  "sameAs":["https://enterpriseleague.com/company/meridian-hotel-linen-atelier"]
}
PRODUCTS = [
  ("Signature 120s Sateen Suite Set","120s long-staple cotton sateen. Duvet cover, fitted sheet, two pillowcases. 118 gsm, 400 thread count equivalent."),
  ("Atelier 100s Sateen Suite Set","100s cotton sateen. 112 gsm, 360 thread count equivalent."),
  ("House 60s Sateen Suite Set","60s cotton sateen. 105 gsm, 300 thread count equivalent."),
  ("Estate 6080 Poly-Cotton Suite Set","Poly-cotton sateen, 60s by 80s yarn. 128 gsm. For high-turnover and rental rooms."),
  ("Hotel Bath Towel","Ring-spun cotton terry, dobby border, 70×140 cm, piece weight per spec."),
  ("Hotel Hand Towel","Cotton terry hand towel for guest bathrooms."),
  ("Waffle Cotton Robe","Waffle cotton robe, shawl collar, S/M and L/XL."),
  ("Bed Runner","Woven decorative bed runner, 50×160 cm, colourways in stock."),
  ("Mattress Protector","Quilted protector, 200 gsm fill, fitted or flat, any depth to 35 cm."),
  ("Hotel Pillow","Microfibre pillow, three lofts; memory-foam on request."),
]
FAQ = [
  ("What is the minimum order?","100 pieces per item, consolidated into a scheduled white-goods run so you get run pricing without a 500-set minimum."),
  ("Do you ship duty paid?","Yes, DDP to the EU, UK, US, AU and UAE. Sea freight from $3.20 per kg, minimum $300 per shipment."),
  ("How long is production?","Production time is confirmed per programme in your formal quote; ocean transit runs 28–38 days."),
]

# ---------- sector pages: static HTML injected so crawlers see h1/lead/imgs without JS ----------
SECTOR_DATA = {
    "#/hotels": {
        "kicker": "Sector 01 — Boutique hotels &amp; design-led properties",
        "h1": "Three par, one dye lot,<br>your crest on the pillow.",
        "lead": "A 30-key property at 78% occupancy runs roughly 24,000 laundry cycles a year across bed and bath. The linen has to still look new in year three — and the year-three reorder has to match what you bought in year one.",
        "img": "assets/suite.jpg", "alt": "Boutique hotel bed suite with matching bath linen",
        "prog": "s100",
        "needs": [
            ["Rotation is the real cost", "Two par means every set washes twice as often and dies at 18 months, not 30. Three par costs 50% more once, then buys two more years. The room builder runs both against your own occupancy."],
            ["One dye lot, bed and bath", "Bed linen and towels ordered six months apart rarely match under 2700K downlights. We hold your dye recipe and batch number, and quote bed and bath together so they leave the same lot."],
            ["The sizes stockists don't carry", "35 cm mattress depth, 200×200 continental, US Queen and King, AU sizes. Cut to your bed spec instead of trimmed to the nearest stocked size."],
        ],
        "ex": "A 30-key house, three par, one crest: 90 suite sets plus 90 bath sets. The builder assembles the full BOM; goods and landed total are quoted against your programme, current freight and duty.",
        "note": "Sea freight and duty are listed as separate lines on your formal quote; air moves in 8–13 days at a higher rate.",
    },
    "#/bandb": {
        "kicker": "Sector 02 — B&amp;Bs, guesthouses &amp; small hotels",
        "h1": "100 pieces.<br>That is the whole minimum.",
        "lead": "Eight rooms at two par is sixteen suites: one order, one invoice, one delivery. Below 100 pieces per item we still quote — we'll just tell you when the freight stops making sense.",
        "img": "assets/stack.jpg", "alt": "Stacked white hotel bedding for small B&Bs and guesthouses",
        "prog": "s60",
        "needs": [
            ["Freight, not linen, is your problem", "One suite sent alone by parcel carries a full per-parcel shipping cost. The same suite inside a consolidated sea shipment is a fraction of that per set. That gap, not the fabric, is why small properties end up buying at retail."],
            ["White that survives guest laundry", "Guests spill, housekeeping bleaches. 60s cotton takes oxygen bleach and comes back white; poly-cotton holds colour longer but thins with every wash. We'll tell you which fits your laundry, not which is dearer."],
            ["Replace the fitted sheet, not the set", "Fitted sheets wear first. Take two spares per par instead of a new set in year two — same dye lot, priced as singles."],
        ],
        "ex": "Sixteen suites of House 60s, one order with bath linen included. The retail-parcel equivalent runs across two to three parcels per set; consolidated sea freight is why a small property can buy at trade pricing.",
        "note": "Minimum order is 100 pieces per item. Accessories — runners, protectors, pillows, bath mats — can be added to any order with no separate minimum.",
    },
    "#/apartments": {
        "kicker": "Sector 03 — Serviced apartments, rentals &amp; small groups",
        "h1": "Standardised across every unit.<br>Replaceable one at a time.",
        "lead": "When sixty apartments have to feel like one product, the risk isn't quality — it's drift. Colour, size, hand-feel, and the third reorder that no longer matches the first.",
        "img": "assets/set.jpg", "alt": "Matching bed linen set for serviced apartments and rentals",
        "prog": "pc",
        "needs": [
            ["One spec sheet per unit type", "Studio, one-bed, two-bed: three sizes, one construction, named on the invoice. The next order is a repeat, not a re-spec, and housekeeping stops guessing which sheet fits which bed."],
            ["Cost over the laundry life", "A lighter entry fabric over an 18-month cycle can cost more per occupied night than a heavier 60s over 30 months, once laundry cycles are counted. Compare both constructions side by side in the builder."],
            ["Buffer stock, not a second container", "Order a small buffer alongside the first order and reorder in smaller batches. Consolidated freight keeps a single container from being necessary for a top-up."],
        ],
        "ex": "120 unit sets on one spec, one dye lot. The builder consolidates the BOM and freight; goods and landed total are quoted per programme.",
        "note": "Group buyers running several properties get one account number, one spec sheet and consolidated invoicing across sites.",
    },
}

SECTOR_PROG = {
    "s100": ("Atelier 100s Sateen", "100% cotton · 100s single-ply · 360TC · 112 gsm"),
    "s60": ("House 60s Sateen", "100% cotton · 60s single-ply · 300TC · 105 gsm"),
    "pc": ("Estate 6080 Sateen", "poly-cotton sateen · 60s×80s yarn · 128 gsm"),
}


def sector_static(sector):
    s = SECTOR_DATA[sector]
    pname, pdetail = SECTOR_PROG[s["prog"]]
    needs = "".join(
        '<div class="rv"><h4 class="d4" style="margin-bottom:8px">%s</h4><p class="small">%s</p></div>' % (a, b)
        for a, b in s["needs"])
    tiers = "".join(
        '<tr><td>%s suites</td><td class="n">On request</td></tr>' % t
        for t in ["10–24", "25–49", "50+"])
    return f"""<section style="padding-top:clamp(100px,13vw,150px);padding-bottom:0">
  <div class="wrap">
    <div class="grid g2" style="gap:clamp(30px,5vw,64px);align-items:center">
      <div class="rv">
        <span class="eyebrow">{s['kicker']}</span>
        <h1 class="d2" style="margin:18px 0 22px">{s['h1']}</h1>
        <p class="lead" style="max-width:46ch">{s['lead']}</p>
        <div class="hero-cta" style="margin-top:30px">
          <a href="builder" class="btn">Build a room set</a>
          <a href="quote" class="btn">Request pricing</a>
        </div>
      </div>
      <div class="rv"><img src="{s['img']}" alt="{s['alt']}" loading="lazy" style="width:100%;aspect-ratio:4/5;object-fit:cover;border-radius:2px"></div>
    </div>
  </div>
</section>

<section>
  <div class="wrap">
    <div class="sec-head rv"><div class="sh-l"><span class="eyebrow">What changes for you</span><h2 class="d2" style="margin-top:18px">Three things, specifically.</h2></div></div>
    <div class="grid g3" style="gap:clamp(22px,3vw,42px)">{needs}</div>
  </div>
</section>

<section style="background:var(--paper-2)">
  <div class="wrap">
    <div class="grid g2" style="gap:clamp(30px,5vw,64px);align-items:start">
      <div class="rv">
        <span class="eyebrow">The number</span>
        <h2 class="d3" style="margin:16px 0 18px">What it costs on this scale.</h2>
        <p class="small">{s['ex']}</p>
        <p class="note" style="margin-top:16px">{s['note']}</p>
      </div>
      <div class="rv">
        <p class="small" style="margin-bottom:14px"><b>{pname}</b> — {pdetail}</p>
        <div class="tablewrap">
          <table>
            <thead><tr><th>Order size</th><th class="n">Price</th></tr></thead>
            <tbody>{tiers}</tbody>
          </table>
        </div>
        <p class="note" style="margin-top:12px">A suite is one duvet cover, one fitted sheet and two pillowcases. Bath linen, protectors and embroidery are quoted as separate lines.</p>
        <a href="collections" class="tlink" style="display:inline-block;margin-top:16px">All programmes →</a>
      </div>
    </div>
  </div>
</section>

<section class="band">
  <div class="wrap" style="text-align:center">
    <h2 class="d2" style="color:var(--paper);max-width:22ch;margin:0 auto">Tell us the room count. We'll send the number back.</h2>
    <div class="hero-cta" style="justify-content:center;margin-top:34px">
      <a href="builder" class="btn btn--solid-light">Build a room set</a>
      <a href="quote" class="btn btn--light">Request a quote</a>
    </div>
    <p class="note" style="color:rgba(245,242,236,.55);margin-top:26px">Reply by email or WhatsApp · Samples quoted on request</p>
  </div>
</section>"""


def gallery_static():
    def card(img, alt, cap, ratio="4/3"):
        return ('<figure class="rv" style="margin:0">'
                '<img src="assets/%s" alt="%s" loading="lazy" style="width:100%%;aspect-ratio:%s;object-fit:cover;border-radius:2px">'
                '<figcaption class="small" style="margin-top:10px">%s</figcaption></figure>' % (img, alt, ratio, cap))

    bedding = "".join([
        card("set.jpg", "White hotel suite set with sateen finish", "White suite set, sateen finish"),
        card("s120.jpg", "Sateen hotel suite against a deep-tone headboard", "Sateen suite, deep-tone headboard"),
        card("suite.jpg", "Boutique bedroom with matching white bed linen", "Boutique bedroom, white bed linen"),
        card("hero.jpg", "Sunlit guest room dressed with a white suite", "Sunlit guest room with white suite"),
        card("stack.jpg", "Folded bed linen stacked with a plain pillow", "Folded bed linen and pillow"),
        card("runner.jpg", "Decorative bed runner and matching cushions", "Decorative bed runner and cushions"),
    ])
    bath = "".join([
        card("bath.jpg", "Folded white bath towels and a robe in a guest bathroom", "Bath towels and robe in guest bathroom"),
        card("towel.jpg", "Rolled cotton towel with dobby woven border", "Cotton towel, dobby border"),
        card("bathmat.jpg", "Cotton bath mat laid in a bright bathroom", "Cotton bath mat, bathroom scene"),
        card("robe.jpg", "White waffle cotton robe on a wall hook", "Waffle cotton robe, shawl collar"),
    ])
    protect = "".join([
        card("pillow.jpg", "Two plain hotel pillows in a bright room", "Hotel pillows, plain weave"),
        card("protect.jpg", "Quilted mattress protector fitted on a bed", "Quilted mattress protector on bed"),
    ])
    fabric = "".join([
        card("texture.jpg", "Jacquard woven cotton fabric close-up", "Jacquard fabric close-up"),
        card("weave.jpg", "Sateen, herringbone and plain white weaves", "Sateen, herringbone and plain weaves"),
        card("swatches.jpg", "Colour and construction swatches laid out", "Colour and construction swatches"),
        card("crest.jpg", "Embroidered crest shown as a sample detail", "Embroidered crest, sample detail"),
    ])
    supply = "".join([
        card("workshop.jpg", "Finishing area in a partnered textile workshop with white linen rolls", "Production finishing, partnered network"),
        card("warehouse.jpg", "Warehouse racks with folded hotel linen and plain cartons", "Programme stock, sorted by order"),
        card("loading.jpg", "Cartons and packed linen prepared for container loading", "Consolidated packing and container loading"),
    ])
    return f"""<section style="padding-top:clamp(100px,13vw,150px);padding-bottom:0">
  <div class="wrap">
    <div class="rv" style="max-width:62ch">
      <span class="eyebrow">Gallery</span>
      <h1 class="d2" style="margin:18px 0 22px">The linen, in detail.</h1>
      <p class="lead">Bed suites, bath linen, robes, pillows, protectors and fabric details shown for programme reference. Construction, sizes and piece weights are confirmed in your formal quote; colours and embroidery are matched to your property spec.</p>
    </div>
  </div>
</section>

<section>
  <div class="wrap">
    <div class="sec-head rv"><div class="sh-l"><span class="eyebrow">Bedding</span><h2 class="d2" style="margin-top:18px">Suite sets.</h2></div></div>
    <div class="grid g3" style="gap:clamp(22px,3vw,42px)">{bedding}</div>
  </div>
</section>

<section style="background:var(--paper-2)">
  <div class="wrap">
    <div class="sec-head rv"><div class="sh-l"><span class="eyebrow">Bath linen</span><h2 class="d2" style="margin-top:18px">Towels, mats and robes.</h2></div></div>
    <div class="grid g3" style="gap:clamp(22px,3vw,42px)">{bath}</div>
  </div>
</section>

<section>
  <div class="wrap">
    <div class="sec-head rv"><div class="sh-l"><span class="eyebrow">Pillows &amp; protection</span><h2 class="d2" style="margin-top:18px">Insulation and protection.</h2></div></div>
    <div class="grid g3" style="gap:clamp(22px,3vw,42px)">{protect}</div>
  </div>
</section>

<section style="background:var(--paper-2)">
  <div class="wrap">
    <div class="sec-head rv"><div class="sh-l"><span class="eyebrow">Fabric &amp; embroidery</span><h2 class="d2" style="margin-top:18px">Weave, hand-feel and crest.</h2></div></div>
    <div class="grid g3" style="gap:clamp(22px,3vw,42px)">{fabric}</div>
  </div>
</section>

<section>
  <div class="wrap">
    <div class="sec-head rv"><div class="sh-l"><span class="eyebrow">Supply &amp; fulfilment</span><h2 class="d2" style="margin-top:18px">Sourced, prepared and shipped.</h2></div></div>
    <p class="lead small" style="max-width:62ch;margin:14px 0 26px">Our partnered production network and sourcing desk prepare programme stock, consolidate packing and load container orders. Production capacity, certificates and lead times are confirmed in your formal quote.</p>
    <div class="grid g3" style="gap:clamp(22px,3vw,42px)">{supply}</div>
  </div>
</section>

<section>
  <div class="wrap">
    <div class="grid g2" style="gap:clamp(30px,5vw,64px);align-items:center">
      <div class="rv"><img src="assets/laundry.jpg" alt="White linen prepared for commercial laundry cycles" loading="lazy" style="width:100%;aspect-ratio:4/3;object-fit:cover;border-radius:2px"></div>
      <div class="rv">
        <span class="eyebrow">Built for the laundry</span>
        <h2 class="d3" style="margin:16px 0 18px">White that returns to the wash.</h2>
        <p class="small">Every programme is specified around commercial laundry cycles: oxygen-bleach tolerance, repeat wash appearance and year-three reorder matching are checked against your laundry before the spec is locked.</p>
        <p class="note" style="margin-top:16px">Samples and current lead times are outlined in your formal quote.</p>
      </div>
    </div>
  </div>
</section>

<section class="band">
  <div class="wrap" style="text-align:center">
    <h2 class="d2" style="color:var(--paper);max-width:24ch;margin:0 auto">Want these to your spec? Send the property brief.</h2>
    <div class="hero-cta" style="justify-content:center;margin-top:34px">
      <a href="quote" class="btn btn--solid-light">Request pricing</a>
      <a href="builder" class="btn btn--light">Build a room set</a>
    </div>
    <p class="note" style="color:rgba(245,242,236,.55);margin-top:26px">Reply by email or WhatsApp · Samples quoted on request</p>
  </div>
</section>"""


def ldjson(page, home):
    pslug = page["file"][:-5] if page["file"].endswith(".html") else page["file"]
    purl = DOMAIN + ("/" if pslug=="index" else "/"+pslug)
    graph = [ORG,
      {"@type":"WebSite","@id":"#site","publisher":{"@id":"#org"},"name":"Meridian","url":DOMAIN+"/"},
      {"@type":"WebPage","@id":"#page","url":purl,
       "name":page["page_name"],"description":page["page_desc"],"inLanguage":"en"}]
    if home:
        # Product/Offer schema 暂不输出：站点为询盘制、不公开报价，Offer 缺 price；产品暂无单品图，
        # Product 缺 image。强行输出会持续触发 GSC 结构化数据报错。待规格/单品图/定价口径经厂家取证落实后，
        # 再补完整 Product schema（含 image、合规的 offers/price）。PRODUCTS 列表保留供后续复用。
        graph.append({"@type":"FAQPage","mainEntity":[
          {"@type":"Question","name":q,"acceptedAnswer":{"@type":"Answer","text":a}} for q,a in FAQ]})
    return {"@context":"https://schema.org","@graph":graph}

# ---------- head template ----------
def head(page, home):
    slug = page["file"][:-5] if page["file"].endswith(".html") else page["file"]
    url = DOMAIN + ("/" if slug=="index" else "/"+slug)
    ld = json.dumps(ldjson(page, home), ensure_ascii=False, indent=2)
    return f"""<meta charset="utf-8">
<meta name="google-site-verification" content="fjm9YBejpiDmctzVa6x65OMK-FvKsGiztpUla9MsCsE" />
<script async src="https://www.googletagmanager.com/gtag/js?id=G-ZGZ89KDD98"></script>
<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}gtag('js',new Date());gtag('config','G-ZGZ89KDD98');</script>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{page['title']}</title>
<meta name="description" content="{page['desc']}">
<meta name="robots" content="index, follow">
<link rel="canonical" href="{url}">
<meta name="keywords" content="{page['kw']}">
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
<meta property="og:title" content="{page['title']}">
<meta property="og:description" content="{page['desc']}">
<meta property="og:image" content="https://meridianlinens.com/assets/hero.jpg">
<meta property="og:image:width" content="1600">
<meta property="og:image:height" content="900">
<meta property="og:site_name" content="{SITE}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{page['title']}">
<meta name="twitter:description" content="{page['desc']}">
<meta name="twitter:image" content="https://meridianlinens.com/assets/hero.jpg">
<script type="application/ld+json">
{ld}
</script>"""

# ---------- assemble pages ----------
for p in PAGES:
    home = p["file"]=="index.html"
    if p.get("static")=="gallery":
        view_html = gallery_static()
    else:
        view_html = views[p["view"]]
        if p["sector"]:
            static = sector_static(p["sector"])
            view_html = view_html.replace('<div id="sectorBody"></div>',
                                          '<div id="sectorBody" data-sector="%s">%s</div>' % (p["sector"], static))
    body_attr = ' data-sector="%s"' % p["sector"] if p["sector"] else ""
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
{head(p, home)}
</head>
<body{body_attr}>

{header_block}

<main>

{view_html}

</main>

{footer_block}

<script src="assets/site.js" defer></script>
</body>
</html>
"""
    io.open(os.path.join(V2, p["file"]), "w", encoding="utf-8", newline="\n").write(html)
    print("written", p["file"])

# ---------- sitemap ----------
sm = ['<?xml version="1.0" encoding="UTF-8"?>',
      '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
for p in PAGES:
    slug = p["file"][:-5] if p["file"].endswith(".html") else p["file"]
    loc = DOMAIN + ("/" if slug=="index" else "/"+slug)
    sm += [f"  <url>", f"    <loc>{loc}</loc>",
           f"    <changefreq>{p['changefreq']}</changefreq>",
           f"    <priority>{p['priority']}</priority>", "  </url>"]
sm.append("</urlset>")
io.open(os.path.join(V2, "sitemap.xml"), "w", encoding="utf-8", newline="\n").write("\n".join(sm)+"\n")

io.open(os.path.join(V2, "robots.txt"), "w", encoding="utf-8", newline="\n").write(
    "User-agent: *\nAllow: /\n\nSitemap: https://meridianlinens.com/sitemap.xml\n")

# verification file copied as-is
src_verify = os.path.join(BASE, "meridian-site", "google15693276f5c009ec.html")
if os.path.exists(src_verify):
    shutil.copy(src_verify, os.path.join(V2, "google15693276f5c009ec.html"))
src_yandex = os.path.join(BASE, "meridian-site", "yandex_bd0625fde4f014e5.html")
if os.path.exists(src_yandex):
    shutil.copy(src_yandex, os.path.join(V2, "yandex_bd0625fde4f014e5.html"))

print("DONE")
