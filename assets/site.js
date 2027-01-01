/* ================= DATA ================= */
const IMG = {
  hero:"assets/hero.jpg", stack:"assets/stack.jpg", bath:"assets/bath.jpg",
  crest:"assets/crest.jpg", texture:"assets/texture.jpg", swatches:"assets/swatches.jpg",
  suite:"assets/suite.jpg", robe:"assets/robe.jpg", set:"assets/set.jpg",
  s120:"assets/s120.jpg", runner:"assets/runner.jpg", protect:"assets/protect.jpg",
  pillow:"assets/pillow.jpg", bathmat:"assets/bathmat.jpg", towel:"assets/towel.jpg"
};

const PROG = {
  s120:{name:"Signature 120s Sateen", short:"SIGNATURE 120s", img:IMG.s120,
        spec:"120s long-staple cotton sateen. The hand a guest notices before they notice anything else.",
        detail:"100% cotton · 120s single-ply · 400TC · 118 gsm",
        prices:[132,119,108], weight:2.7, tag:"Flagship"},
  s100:{name:"Atelier 100s Sateen", short:"ATELIER 100s", img:IMG.set,
        spec:"100s cotton sateen with a clean, quiet lustre. Our most-ordered house programme.",
        detail:"100% cotton · 100s single-ply · 360TC · 112 gsm",
        prices:[104,94,86], weight:2.6, tag:"Best value"},
  s60:{name:"House 60s Sateen", short:"HOUSE 60s", img:IMG.stack,
        spec:"60s cotton sateen. Smooth enough to photograph, priced for a three-par rotation.",
        detail:"100% cotton · 60s single-ply · 300TC · 105 gsm",
        prices:[78,70,62], weight:2.5, tag:"Workhorse"},
  pc:{name:"Estate 6080 Sateen", short:"ESTATE 6080", img:IMG.suite,
        spec:"60/40 poly-cotton sateen for high-turnover rooms and rental stock. Takes bleach, dries fast, holds its white.",
        detail:"poly-cotton sateen · 60s×80s yarn · 128 gsm",
        prices:[42,38,34], weight:2.6, tag:"Entry"}
};

const ACC = [
  {n:"Bed runner", s:"Woven band, 50×160 cm · 12 colourways in stock", p:18, img:IMG.runner, tag:"Visual"},
  {n:"Mattress protector", s:"Quilted, 200 gsm fill · fitted or flat, any depth to 35 cm", p:26, img:IMG.protect, tag:"Replacement"},
  {n:"Pillow", s:"Microfibre, three lofts · memory-foam on request", p:22, img:IMG.pillow, tag:"Guest comfort"},
  {n:"Bath mat", s:"Cotton bath mat, 50×80 cm, dobby border", p:16, img:IMG.bathmat, tag:"Bath"}
];

const BATH = [
  {k:"bathTowel",n:"Bath towel",s:"Ring-spun cotton terry, dobby border, 70×140 cm",p:[14.5,12.8,11.2],w:0.50},
  {k:"handTowel",n:"Hand towel",s:"Cotton terry, dobby border, 35×75 cm",p:[6.8,5.9,5.1],w:0.15},
  {k:"bathMat",n:"Bath mat",s:"Cotton bath mat, 50×80 cm, dobby border",p:[9.5,8.4,7.2],w:0.40},
  {k:"faceCloth",n:"Face cloth",s:"Cotton face cloth, 32×32 cm",p:[2.4,2.1,1.8],w:0.06},
  {k:"robe",n:"Waffle robe",s:"Waffle cotton, shawl collar, S/M & L/XL",p:[46,41,36],w:0.95}
];

const FREIGHT = {sea:3.2, air:7.9};
const RETAIL_PARCEL = 95;
const OCCUPANCY = 0.72;
const money = n => "$" + Math.round(n).toLocaleString("en-US");
const money2 = n => "$" + n.toFixed(2);
const $ = id => document.getElementById(id);

/* ================= SECTOR DATA ================= */
const SECTORS = {
  "#/hotels": {
    kicker: "Sector 01 — Boutique hotels &amp; design-led properties",
    h1: "Three par, one dye lot,<br>your crest on the pillow.",
    lead: "A 30-key property at 78% occupancy runs roughly 24,000 laundry cycles a year across bed and bath. The linen has to still look new in year three — and the year-three reorder has to match what you bought in year one.",
    img: IMG.suite, prog: "s100",
    needs: [
      ["Rotation is the real cost", "Two par means every set washes twice as often and dies at 18 months, not 30. Three par costs 50% more once, then buys two more years. The room builder runs both against your own occupancy."],
      ["One dye lot, bed and bath", "Bed linen and towels ordered six months apart rarely match under 2700K downlights. We hold your dye recipe and batch number, and quote bed and bath together so they leave the same lot."],
      ["The sizes stockists don't carry", "35 cm mattress depth, 200×200 continental, US Queen and King, AU sizes. Cut to your bed spec instead of trimmed to the nearest stocked size."]
    ],
    ex: "A 30-key house, three par, one crest: 90 suite sets plus 90 bath sets. The builder assembles the full BOM; goods and landed total are quoted against your programme, current freight and duty.",
    note: "Sea freight and duty are listed as separate lines on your formal quote; air moves in 8–13 days at a higher rate."
  },
  "#/bandb": {
    kicker: "Sector 02 — B&amp;Bs, guesthouses &amp; small hotels",
    h1: "100 pieces.<br>That is the whole minimum.",
    lead: "Eight rooms at two par is sixteen suites: one order, one invoice, one delivery. Below 100 pieces per item we still quote — we'll just tell you when the freight stops making sense.",
    img: IMG.stack, prog: "s60",
    needs: [
      ["Freight, not linen, is your problem", "One suite sent alone by parcel carries a full per-parcel shipping cost. The same suite inside a consolidated sea shipment is a fraction of that per set. That gap, not the fabric, is why small properties end up buying at retail."],
      ["White that survives guest laundry", "Guests spill, housekeeping bleaches. 60s cotton takes oxygen bleach and comes back white; poly-cotton holds colour longer but thins with every wash. We'll tell you which fits your laundry, not which is dearer."],
      ["Replace the fitted sheet, not the set", "Fitted sheets wear first. Take two spares per par instead of a new set in year two — same dye lot, priced as singles."]
    ],
    ex: "Sixteen suites of House 60s, one order with bath linen included. The retail-parcel equivalent runs across two to three parcels per set; consolidated sea freight is why a small property can buy at trade pricing.",
    note: "Minimum order is 100 pieces per item. Accessories — runners, protectors, pillows, bath mats — can be added to any order with no separate minimum."
  },
  "#/apartments": {
    kicker: "Sector 03 — Serviced apartments, rentals &amp; small groups",
    h1: "Standardised across every unit.<br>Replaceable one at a time.",
    lead: "When sixty apartments have to feel like one product, the risk isn't quality — it's drift. Colour, size, hand-feel, and the third reorder that no longer matches the first.",
    img: IMG.set, prog: "pc",
    needs: [
      ["One spec sheet per unit type", "Studio, one-bed, two-bed: three sizes, one construction, named on the invoice. The next order is a repeat, not a re-spec, and housekeeping stops guessing which sheet fits which bed."],
      ["Cost over the laundry life", "A lighter entry fabric over an 18-month cycle can cost more per occupied night than a heavier 60s over 30 months, once laundry cycles are counted. Compare both constructions side by side in the builder."],
      ["Buffer stock, not a second container", "Order a small buffer alongside the first order and reorder in smaller batches. Consolidated freight keeps a single container from being necessary for a top-up."]
    ],
    ex: "120 unit sets on one spec, one dye lot. The builder consolidates the BOM and freight; goods and landed total are quoted per programme.",
    note: "Group buyers running several properties get one account number, one spec sheet and consolidated invoicing across sites."
  }
};

function sectorHTML(k){
  const s = SECTORS[k]; if(!s) return "";
  const p = PROG[s.prog];
  const tiers = ["10–24","25–49","50+"].map((t)=>`<tr><td>${t} suites</td><td class="n">On request</td></tr>`).join("");
  const needs = s.needs.map(n=>`<div class="rv"><h4 class="d4" style="margin-bottom:8px">${n[0]}</h4><p class="small">${n[1]}</p></div>`).join("");
  return `<section style="padding-top:clamp(100px,13vw,150px);padding-bottom:0">
  <div class="wrap">
    <div class="grid g2" style="gap:clamp(30px,5vw,64px);align-items:center">
      <div class="rv">
        <span class="eyebrow">${s.kicker}</span>
        <h1 class="d2" style="margin:18px 0 22px">${s.h1}</h1>
        <p class="lead" style="max-width:46ch">${s.lead}</p>
        <div class="hero-cta" style="margin-top:30px">
          <a href="builder" class="btn">Build a room set</a>
          <a href="quote" class="btn">Request pricing</a>
        </div>
      </div>
      <div class="rv"><div style="aspect-ratio:4/5;background:url('${s.img}') center/cover"></div></div>
    </div>
  </div>
</section>

<section>
  <div class="wrap">
    <div class="sec-head rv"><div class="sh-l"><span class="eyebrow">What changes for you</span><h2 class="d2" style="margin-top:18px">Three things, specifically.</h2></div></div>
    <div class="grid g3" style="gap:clamp(22px,3vw,42px)">${needs}</div>
  </div>
</section>

<section style="background:var(--paper-2)">
  <div class="wrap">
    <div class="grid g2" style="gap:clamp(30px,5vw,64px);align-items:start">
      <div class="rv">
        <span class="eyebrow">The number</span>
        <h2 class="d3" style="margin:16px 0 18px">What it costs on this scale.</h2>
        <p class="small">${s.ex}</p>
        <p class="note" style="margin-top:16px">${s.note}</p>
      </div>
      <div class="rv">
        <p class="small" style="margin-bottom:14px"><b>${p.name}</b> — ${p.detail}</p>
        <div class="tablewrap">
          <table>
            <thead><tr><th>Order size</th><th class="n">Price</th></tr></thead>
            <tbody>${tiers}</tbody>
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
</section>`;
}

/* ================= STATIC ROUTER ================= */
const ROUTES = {"#/":"/","#/collections":"collections","#/bespoke":"bespoke",
  "#/trade":"trade","#/builder":"builder","#/journal":"journal","#/quote":"quote",
  "#/hotels":"hotels","#/bandb":"bandb","#/apartments":"apartments"};

document.addEventListener("click", e=>{
  const t = e.target.closest("[data-go]");
  if(t){
    const hash = t.getAttribute("data-go");
    const f = ROUTES[hash];
    if(f){ e.preventDefault(); location.href = f; }
  }
});
document.addEventListener("click", e=>{
  const j = e.target.closest("[data-jump]");
  if(j){ e.preventDefault(); const el=$(j.getAttribute("data-jump"));
    if(el) window.scrollTo({top: el.getBoundingClientRect().top + window.scrollY - 80, behavior:"smooth"}); }
});
document.addEventListener("click", e=>{
  const a = e.target.closest('a[href^="https://wa.me"],a[href^="mailto:"]');
  if(a){
    const href = a.getAttribute("href")||"";
    const method = href.indexOf("wa.me")>-1 ? "whatsapp" : "email";
    if(window.gtag){ gtag('event','generate_lead',{method:method, contact_href:href}); }
  }
});

/* ================= RENDER: HOME ================= */
function progCard(k){
  const p = PROG[k];
  return `<article class="pcard rv" data-go="#/collections">
    <div class="ph"><span class="tag">${p.tag}</span><img loading="lazy" src="${p.img}" alt="${p.name}"></div>
    <div class="pb">
      <h3>${p.name}</h3>
      <p class="spec">${p.spec}</p>
      <div class="price"><b>Quote on request</b><span>per suite · bulk order</span></div>
    </div>
  </article>`;
}
let el;
el = $("homeProgs"); if(el) el.innerHTML = ["s120","s100","s60","pc"].map(progCard).join("");
el = $("accGrid"); if(el) el.innerHTML = ACC.map(a=>`<article class="pcard rv">
  <div class="ph"><span class="tag">${a.tag}</span><img loading="lazy" src="${a.img}" alt="${a.n}"></div>
  <div class="pb"><h3>${a.n}</h3><p class="spec">${a.s}</p>
  <div class="price"><b>Quote on request</b><span>per piece · bulk order</span></div></div>
</article>`).join("");

/* ================= RENDER: TABLES ================= */
el = $("priceTableBody"); if(el) el.innerHTML = Object.keys(PROG).map(k=>{
  const p = PROG[k];
  return `<tr><td><b>${p.name}</b></td><td class="small">${p.detail}</td>
    <td class="n">On request</td><td class="n">On request</td><td class="n">On request</td></tr>`;
}).join("");

el = $("bathTable"); if(el) el.innerHTML = BATH.map(b=>
  `<tr><td><b>${b.n}</b></td><td class="small">${b.s}</td>
   <td class="n">On request</td><td class="n">On request</td><td class="n">On request</td>
   <td class="n">${b.w.toFixed(2)} kg</td></tr>`).join("");

/* ================= RENDER: COLLECTIONS ================= */
el = $("collList"); if(el) el.innerHTML = Object.keys(PROG).map((k,i)=>{
  const p = PROG[k];
  return `<div class="split rv" style="margin-bottom:clamp(44px,6vw,86px);${i%2?'direction:rtl':''}">
    <div class="simg" style="aspect-ratio:5/4;direction:ltr"><img loading="lazy" src="${p.img}" alt="${p.name}"></div>
    <div style="direction:ltr">
      <span class="eyebrow">0${i+1} · ${p.tag}</span>
      <h2 class="d3" style="margin:14px 0 16px">${p.name}</h2>
      <p class="small" style="max-width:46ch">${p.spec}</p>
      <div class="tablewrap" style="margin-top:22px">
        <table style="min-width:0">
          <tbody>
            <tr><td class="small">Construction</td><td class="small" style="text-align:right">${p.detail}</td></tr>
            <tr><td class="small">Per suite, 10–24</td><td class="n"><b>On request</b></td></tr>
            <tr><td class="small">Per suite, 25–49</td><td class="n">On request</td></tr>
            <tr><td class="small">Per suite, 50+</td><td class="n">On request</td></tr>
          </tbody>
        </table>
      </div>
      <div style="display:flex;gap:12px;margin-top:24px;flex-wrap:wrap">
        <button class="btn btn--sm btn--solid" data-add="${k}">Add to quote list</button>
        <a href="builder" class="btn btn--sm" data-go="#/builder">Build with this</a>
      </div>
    </div>
  </div>`;
}).join("");

/* ================= QUOTE LIST ================= */
let list = [];
try{ list = JSON.parse(localStorage.getItem("meridian_list")||"[]"); }catch(e){ list = []; }
function saveList(){ try{ localStorage.setItem("meridian_list", JSON.stringify(list)); }catch(e){} }
function renderList(){
  const lc = $("listCount"); if(lc) lc.textContent = list.length;
  const body = $("drawerBody"); if(!body) return;
  if(!list.length){
    body.innerHTML = `<p class="small" style="padding:20px 0">Nothing saved yet. Add a programme from <a href="collections" style="border-bottom:1px solid currentColor">Collections</a>, or build a full room set.</p>`;
    return;
  }
  body.innerHTML = list.map((k,i)=>{
    const p = PROG[k];
    return `<div class="ql-item"><span><b style="font-weight:500">${p.name}</b><br><span class="tiny">Added to enquiry list</span></span>
      <button class="rm" data-rm="${i}" aria-label="Remove">×</button></div>`;
  }).join("");
}
document.addEventListener("click",e=>{
  const add = e.target.closest("[data-add]");
  if(add){
    const k = add.getAttribute("data-add");
    if(!list.includes(k)){ list.push(k); saveList(); renderList(); }
    openDrawer();
  }
  const rm = e.target.closest("[data-rm]");
  if(rm){ list.splice(+rm.getAttribute("data-rm"),1); saveList(); renderList(); }
});
function openDrawer(){ const d=$("drawer"), s=$("scrim"); if(d) d.classList.add("open"); if(s) s.classList.add("on"); }
function closeDrawer(){ const d=$("drawer"), s=$("scrim"); if(d) d.classList.remove("open"); if(s) s.classList.remove("on"); }
const listBtn=$("listBtn"); if(listBtn) listBtn.onclick = openDrawer;
const dClose=$("drawerClose"); if(dClose) dClose.onclick = closeDrawer;
const scrim=$("scrim"); if(scrim) scrim.onclick = closeDrawer;
renderList();

/* ================= BUILDER ================= */
const state = {rooms:12, beds:1, prog:"s120", par:2, bath:true, robe:false, crest:false, towelCrest:false, freight:"sea"};
function tierIndex(rooms){ return rooms>=50?2:rooms>=25?1:0; }

function calc(){
  const t = tierIndex(state.rooms);
  const p = PROG[state.prog];
  const setsPerRoom = state.beds;
  const bedSets = state.rooms * setsPerRoom * state.par;
  const rows = [];
  let goods = 0, weight = 0;
  const bedLine = bedSets * p.prices[t];
  goods += bedLine; weight += bedSets * p.weight;
  rows.push([`${p.name} set × ${bedSets}`, money(bedLine)]);
  if(state.bath){
    const q = {bathTowel:2, handTowel:2, bathMat:1, faceCloth:2};
    BATH.forEach(b=>{
      if(b.k==="robe") return;
      const qty = (q[b.k]||0) * state.rooms * state.par;
      if(!qty) return;
      goods += qty * b.p[t]; weight += qty * b.w;
      rows.push([`${b.n} × ${qty}`, money(qty*b.p[t])]);
    });
  }
  if(state.robe){
    const r = BATH.find(x=>x.k==="robe");
    const qty = state.rooms;
    goods += qty * r.p[t]; weight += qty * r.w;
    rows.push([`Waffle robe × ${qty}`, money(qty*r.p[t])]);
  }
  let emb = 0, embPieces = 0;
  if(state.crest){
    embPieces = bedSets*3 + state.rooms*2;
    emb += embPieces*6.5;
    rows.push([`Crest embroidery × ${embPieces} pcs`, money(embPieces*6.5)]);
  }
  if(state.towelCrest){
    const tp = state.bath ? state.rooms*state.par*2 : 0;
    if(tp){ emb += tp*3.2; rows.push([`Monogram towels × ${tp} pcs`, money(tp*3.2)]); }
  }
  const rate = FREIGHT[state.freight];
  const frt = Math.max(weight*rate, weight>0?300:0);
  const landed = goods + emb + frt;
  return {t, rows, goods, emb, frt, landed, weight,
    per: landed/state.rooms, night: landed/(state.rooms*365*OCCUPANCY),
    retail: state.rooms*RETAIL_PARCEL};
}

function renderBuilder(){
  if(!$("roomsOut")) return;
  const c = calc();
  $("roomsOut").textContent = state.rooms;
  $("tierLabel").textContent = "Tier · " + ["10–24 suites","25–49 suites","50+ suites"][c.t];
  $("bom").innerHTML = c.rows.map(r=>`<li><span>${r[0]}</span></li>`).join("");
  $("tGoods").textContent = "Per formal quote";
  $("tEmb").textContent = c.emb ? "Per formal quote" : "—";
  $("tFrt").textContent = money(c.frt) + " · " + (state.freight==="sea"?"sea":"air") + " · " + c.weight.toFixed(0) + " kg";
  $("tLanded").textContent = "Per formal quote";
  $("tPer").textContent = "—";
  $("tNight").textContent = "—";
  const barCons=$("barCons"); if(barCons) barCons.style.width = 45 + "%";
  const vRetail=$("vRetail"); if(vRetail) vRetail.textContent = "—";
  const vCons=$("vCons"); if(vCons) vCons.textContent = money(c.frt);
  const w = $("warnBox");
  if(w){
    if(state.rooms < 10){
      w.innerHTML = `<p class="warn">Below the 100-piece minimum. Quantities shown are costed on your ${state.rooms} suites, but freight and setup are carried by fewer rooms — a 100-piece order usually lands cheaper per piece.</p>`;
    } else if(state.par === 2){
      w.innerHTML = `<p class="warn" style="background:rgba(22,19,15,.05);color:var(--ink-2)">At 2 par, a laundry turnaround over 24 hours will leave rooms short. Most properties with daily checkout run 3 par.</p>`;
    } else { w.innerHTML = ""; }
  }
  return c;
}
const roomsIn=$("rooms"); if(roomsIn) roomsIn.addEventListener("input",e=>{ state.rooms = +e.target.value; renderBuilder(); });
function seg(id, key, num){
  const box=$(id); if(!box) return;
  box.querySelectorAll("button").forEach(b=>b.onclick=()=>{
    box.querySelectorAll("button").forEach(x=>x.classList.remove("on"));
    b.classList.add("on"); state[key] = num ? +b.dataset.v : b.dataset.v; renderBuilder();
  });
}
seg("segBeds","beds",true); seg("segProg","prog",false); seg("segPar","par",true); seg("segFreight","freight",false);
const optBath=$("optBath"); if(optBath) optBath.onchange = e=>{ state.bath = e.target.checked; renderBuilder(); };
const optRobe=$("optRobe"); if(optRobe) optRobe.onchange = e=>{ state.robe = e.target.checked; renderBuilder(); };
const optCrest=$("optCrest"); if(optCrest) optCrest.onchange = e=>{ state.crest = e.target.checked; renderBuilder(); };
const optTowel=$("optTowelCrest"); if(optTowel) optTowel.onchange = e=>{ state.towelCrest = e.target.checked; renderBuilder(); };

function summaryText(){
  const c = calc();
  return [
    "MERIDIAN — room set enquiry",
    `Property: ${state.rooms} suites, ${state.beds===1?"one king":"two twins"} per room`,
    `Programme: ${PROG[state.prog].name}`,
    `Par level: ${state.par}`,
    `Lines: ${c.rows.map(r=>r[0]).join("; ")}`,
    `Estimated weight: ${c.weight.toFixed(0)} kg · freight: ${state.freight} (consolidated; goods and landed total confirmed on the formal quote)`
  ].join("\n");
}
const copyBtn=$("copyBtn"); if(copyBtn) copyBtn.onclick = ()=>{
  const btn = copyBtn;
  navigator.clipboard.writeText(summaryText()).then(()=>{ btn.textContent="Copied"; setTimeout(()=>btn.textContent="Copy summary",1600); });
};
const toQuote=$("toQuote"); if(toQuote) toQuote.onclick = ()=>{
  try{ sessionStorage.setItem("meridian_draft", summaryText()); sessionStorage.setItem("meridian_rooms", String(state.rooms)); }catch(e){}
  location.href = "quote";
};

/* ================= FORM ================= */
const form=$("quoteForm");
if(form) form.addEventListener("submit",e=>{
  e.preventDefault();
  const f = form;
  const ints = [...f.querySelectorAll('input[name="int"]:checked')].map(x=>x.value).join(", ");
  const body = [
    "Name: " + (f.name.value||"-"),
    "Property: " + (f.property.value||"-"),
    "Email: " + (f.email.value||"-"),
    "Country: " + (f.country.value||"-"),
    "Type: " + f.type.value,
    "Suites: " + (f.rooms.value||"-"),
    "Bed sizes: " + f.sizes.value,
    "Budget per suite: " + f.budget.value,
    "Interest: " + (ints||"-"),
    "", "Notes:", f.notes.value || "-"
  ].join("\n");
  if(window.gtag){ gtag('event','generate_lead',{method:'quote_form', property_type:f.type.value, suites:f.rooms.value||'unknown', interest:ints||'-'}); }
  const url = "mailto:sales@meridianlinens.com?subject=" +
    encodeURIComponent("Quote request — " + (f.property.value||f.name.value||"new property")) +
    "&body=" + encodeURIComponent(body);
  window.location.href = url;
  const btn = f.querySelector('button[type="submit"]');
  btn.textContent = "Opening your mail client…";
  setTimeout(()=>{ btn.textContent = "Send request"; },3000);
});

/* restore builder draft on the quote page */
(function(){
  const notes=$("formNotes"), rooms=$("formRooms");
  try{
    const d=sessionStorage.getItem("meridian_draft");
    if(d && notes) notes.value=d;
    const r=sessionStorage.getItem("meridian_rooms");
    if(r && rooms) rooms.value=r;
    sessionStorage.removeItem("meridian_draft"); sessionStorage.removeItem("meridian_rooms");
  }catch(e){}
})();

/* ================= UI ================= */
const burger=$("burger"); if(burger) burger.onclick = ()=>$("mm").classList.add("open");
const mmClose=$("mmClose"); if(mmClose) mmClose.onclick = ()=>$("mm").classList.remove("open");
window.addEventListener("scroll",()=>{
  const hd=$("hd"); if(hd) hd.classList.toggle("shrink", window.scrollY>40);
},{passive:true});

/* reveal */
let io;
function reveal(){
  if(!("IntersectionObserver" in window)){
    document.querySelectorAll(".rv").forEach(el=>el.classList.add("in")); return;
  }
  if(!io){
    io = new IntersectionObserver(entries=>{
      entries.forEach(en=>{ if(en.isIntersecting){ en.target.classList.add("in"); io.unobserve(en.target); } });
    },{threshold:.12, rootMargin:"0px 0px -8% 0px"});
  }
  document.querySelectorAll(".rv:not(.in)").forEach(el=>io.observe(el));
}

/* init: inject sector page content */
(function init(){
  const secBody=$("sectorBody");
  if(secBody && secBody.dataset.sector){ secBody.innerHTML = sectorHTML(secBody.dataset.sector); }
  renderBuilder();
  reveal();
})();
