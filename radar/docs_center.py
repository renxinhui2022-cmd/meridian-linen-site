# -*- coding: utf-8 -*-
"""
外贸票据模板中心（零成本本地模块）

在本地 mailer.db 内建单据表，围绕酒店布草批发 B2B 常用单证做模板：
  - Proforma Invoice (PI) 形式发票 / 报价单
  - Commercial Invoice (CI) 商业发票（清关用）
  - Packing List (PL) 装箱单
  - Sales Contract 销售合同
  - Shipping Advice 发货通知

第三方出具、不能由本系统签发的单据（提单 B/L、原产地证 CO/Form A、汇票、
保险单、银行水单）只在说明里列出，不自动生成。

数据落本地 SQLite；HTML 模板可在浏览器直接打印 / 另存 PDF；明细可导出 xlsx。
价格、MOQ、产地、交期等口径以人工录入为准，模块不编造经营数据。
"""
import json
import os
import sqlite3
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)
DB_PATH = DATA / "mailer.db"
CONFIG_PATH = ROOT / "mail_config.json"

DOC_TYPES = {
    "proforma_invoice": {"en": "Proforma Invoice", "zh": "形式发票（PI）", "prefix": "PI"},
    "commercial_invoice": {"en": "Commercial Invoice", "zh": "商业发票（CI）", "prefix": "CI"},
    "packing_list": {"en": "Packing List", "zh": "装箱单（PL）", "prefix": "PL"},
    "sales_contract": {"en": "Sales Contract", "zh": "销售合同", "prefix": "SC"},
    "shipping_advice": {"en": "Shipping Advice", "zh": "发货通知", "prefix": "SA"},
}

# 第三方出具、本系统不签发的单据（仅说明占位）
THIRD_PARTY_DOCS = [
    ("Bill of Lading (B/L) 海运提单", "由船公司/货代签发，系统只填草稿信息"),
    ("Certificate of Origin (CO / Form A) 原产地证", "由贸促会/海关或使馆认证签发"),
    ("Bill of Exchange 汇票", "由买方银行/议付流程出具"),
    ("Insurance Policy 保险单", "由保险公司签发"),
    ("Bank Receipt / SWIFT 水单", "由收款银行出具"),
]


def _connect():
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    return conn


def init_docs_db():
    with _connect() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS documents(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            doc_no TEXT UNIQUE, doc_type TEXT NOT NULL, lang TEXT DEFAULT 'en',
            buyer_email TEXT DEFAULT '', buyer_company TEXT DEFAULT '',
            buyer_contact TEXT DEFAULT '', buyer_address TEXT DEFAULT '', buyer_country TEXT DEFAULT '',
            incoterm TEXT DEFAULT '', currency TEXT DEFAULT 'USD',
            payment_terms TEXT DEFAULT '', delivery_date TEXT DEFAULT '', packing TEXT DEFAULT '',
            validity TEXT DEFAULT '', origin TEXT DEFAULT '', port TEXT DEFAULT '', remarks TEXT DEFAULT '',
            seller_name TEXT DEFAULT '', seller_company TEXT DEFAULT '',
            seller_website TEXT DEFAULT '', seller_whatsapp TEXT DEFAULT '', bank_info TEXT DEFAULT '',
            status TEXT DEFAULT 'draft', created_at TEXT, updated_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_docs_type ON documents(doc_type, id DESC);
        CREATE TABLE IF NOT EXISTS document_items(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            doc_id INTEGER NOT NULL,
            sku TEXT DEFAULT '', description TEXT DEFAULT '', spec TEXT DEFAULT '',
            qty REAL DEFAULT 0, unit TEXT DEFAULT '', unit_price REAL DEFAULT 0, amount REAL DEFAULT 0,
            gw TEXT DEFAULT '', nw TEXT DEFAULT '', ctn_size TEXT DEFAULT '', ctn_qty TEXT DEFAULT '',
            FOREIGN KEY(doc_id) REFERENCES documents(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_items_doc ON document_items(doc_id);
        """)


def load_seller():
    """从 mail_config.json 读卖方身份；缺失时给空占位，不编造。"""
    cfg = {}
    if CONFIG_PATH.exists():
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            cfg = {}
    return {
        "name": (cfg.get("sender_name") or "").strip(),
        "company": (cfg.get("company_name") or "").strip(),
        "website": (cfg.get("website") or "").strip(),
        "whatsapp": (cfg.get("whatsapp") or "").strip(),
    }


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _today():
    return datetime.now().strftime("%Y-%m-%d")


def _next_doc_no(conn, doc_type):
    prefix = DOC_TYPES[doc_type]["prefix"]
    stamp = datetime.now().strftime("%Y%m%d")
    row = conn.execute("SELECT COUNT(*) n FROM documents WHERE doc_type=?", (doc_type,)).fetchone()
    seq = row["n"] + 1
    return f"{prefix}-{stamp}-{seq:03d}"


def list_customers():
    """从 conversations 拉已回信客户，供单据预填；需求 JSON 一并带回。"""
    with _connect() as conn:
        try:
            rows = conn.execute("""
                SELECT email, company, language, category, stage, requirements, last_reply_at
                FROM conversations ORDER BY COALESCE(last_reply_at, updated_at) DESC""").fetchall()
        except sqlite3.OperationalError:
            return []
    out = []
    for r in rows:
        req = {}
        try:
            req = json.loads(r["requirements"] or "{}")
        except Exception:
            req = {}
        out.append({
            "email": r["email"], "company": r["company"] or "", "language": r["language"] or "",
            "category": r["category"] or "", "stage": r["stage"] or "",
            "requirements": req, "last_reply_at": r["last_reply_at"] or "",
        })
    return out


def list_documents():
    with _connect() as conn:
        rows = conn.execute("""
            SELECT d.id, d.doc_no, d.doc_type, d.lang, d.buyer_company, d.buyer_email,
                   d.currency, d.status, d.created_at, d.updated_at,
                   (SELECT COUNT(*) FROM document_items i WHERE i.doc_id=d.id) AS item_n
            FROM documents d ORDER BY d.id DESC LIMIT 200""").fetchall()
    return [dict(r) for r in rows]


def _serialize(doc, items):
    doc = dict(doc)
    doc["items"] = items
    # 汇总金额
    doc["total_qty"] = round(sum(i["qty"] or 0 for i in items), 3)
    doc["total_amount"] = round(sum(i["amount"] or 0 for i in items), 2)
    return doc


def get_document(doc_id):
    with _connect() as conn:
        doc = conn.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        if not doc:
            return None
        items = conn.execute("SELECT * FROM document_items WHERE doc_id=? ORDER BY id", (doc_id,)).fetchall()
    return _serialize(doc, [dict(i) for i in items])


def save_document(payload):
    """保存单据；payload 含 doc 头字段与 items 明细。返回 doc_id。"""
    doc_type = str(payload.get("doc_type", "")).strip()
    if doc_type not in DOC_TYPES:
        raise ValueError("未知单据类型")
    seller = load_seller()
    head = payload.get("head") or payload
    items = payload.get("items") or []
    now = _now()

    def _g(k, default=""):
        return str(head.get(k, default) or "").strip()

    fields = {
        "doc_type": doc_type,
        "lang": _g("lang", "en") or "en",
        "buyer_email": _g("buyer_email"),
        "buyer_company": _g("buyer_company"),
        "buyer_contact": _g("buyer_contact"),
        "buyer_address": _g("buyer_address"),
        "buyer_country": _g("buyer_country"),
        "incoterm": _g("incoterm"),
        "currency": _g("currency", "USD") or "USD",
        "payment_terms": _g("payment_terms"),
        "delivery_date": _g("delivery_date"),
        "packing": _g("packing"),
        "validity": _g("validity"),
        "origin": _g("origin"),
        "port": _g("port"),
        "remarks": _g("remarks"),
        "seller_name": _g("seller_name") or seller["name"],
        "seller_company": _g("seller_company") or seller["company"],
        "seller_website": _g("seller_website") or seller["website"],
        "seller_whatsapp": _g("seller_whatsapp") or seller["whatsapp"],
        "bank_info": _g("bank_info"),
        "status": _g("status", "draft") or "draft",
    }

    with _connect() as conn:
        existing = conn.execute("SELECT id FROM documents WHERE id=?", (payload.get("id"),)).fetchone() \
            if payload.get("id") else None
        if existing:
            doc_id = existing["id"]
            conn.execute("""UPDATE documents SET doc_type=?,lang=?,buyer_email=?,buyer_company=?,
                buyer_contact=?,buyer_address=?,buyer_country=?,incoterm=?,currency=?,payment_terms=?,
                delivery_date=?,packing=?,validity=?,origin=?,port=?,remarks=?,seller_name=?,
                seller_company=?,seller_website=?,seller_whatsapp=?,bank_info=?,status=?,updated_at=?
                WHERE id=?""",
                (fields["doc_type"], fields["lang"], fields["buyer_email"], fields["buyer_company"],
                 fields["buyer_contact"], fields["buyer_address"], fields["buyer_country"],
                 fields["incoterm"], fields["currency"], fields["payment_terms"], fields["delivery_date"],
                 fields["packing"], fields["validity"], fields["origin"], fields["port"], fields["remarks"],
                 fields["seller_name"], fields["seller_company"], fields["seller_website"],
                 fields["seller_whatsapp"], fields["bank_info"], fields["status"], now, doc_id))
            conn.execute("DELETE FROM document_items WHERE doc_id=?", (doc_id,))
        else:
            doc_no = _g("doc_no") or _next_doc_no(conn, doc_type)
            cur = conn.execute("""INSERT INTO documents(doc_no,doc_type,lang,buyer_email,buyer_company,
                buyer_contact,buyer_address,buyer_country,incoterm,currency,payment_terms,delivery_date,
                packing,validity,origin,port,remarks,seller_name,seller_company,seller_website,
                seller_whatsapp,bank_info,status,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (doc_no, fields["doc_type"], fields["lang"], fields["buyer_email"], fields["buyer_company"],
                 fields["buyer_contact"], fields["buyer_address"], fields["buyer_country"], fields["incoterm"],
                 fields["currency"], fields["payment_terms"], fields["delivery_date"], fields["packing"],
                 fields["validity"], fields["origin"], fields["port"], fields["remarks"], fields["seller_name"],
                 fields["seller_company"], fields["seller_website"], fields["seller_whatsapp"],
                 fields["bank_info"], fields["status"], now, now))
            doc_id = cur.lastrowid

        for it in items:
            def _f(k, default=0.0):
                try:
                    return float(it.get(k) or default)
                except (TypeError, ValueError):
                    return default
            qty = _f("qty")
            unit_price = _f("unit_price")
            amount = round(qty * unit_price, 2)
            conn.execute("""INSERT INTO document_items(doc_id,sku,description,spec,qty,unit,unit_price,amount,
                gw,nw,ctn_size,ctn_qty) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (doc_id, str(it.get("sku", "") or "").strip(), str(it.get("description", "") or "").strip(),
                 str(it.get("spec", "") or "").strip(), qty, str(it.get("unit", "") or "").strip(),
                 unit_price, amount, str(it.get("gw", "") or "").strip(), str(it.get("nw", "") or "").strip(),
                 str(it.get("ctn_size", "") or "").strip(), str(it.get("ctn_qty", "") or "").strip()))
    return doc_id


# ---------------------------------------------------------------- 渲染

def esc(s):
    return str(s if s is not None else "").replace("&", "&amp;").replace("<", "&lt;") \
        .replace(">", "&gt;").replace('"', "&quot;").replace("'", "&#39;")


def money(v, currency):
    try:
        v = float(v or 0)
    except (TypeError, ValueError):
        v = 0
    return f"{currency} {v:,.2f}"


def _seller_block(d):
    lines = [esc(d.get("seller_company") or d.get("seller_name") or "—")]
    if d.get("seller_website"):
        lines.append(esc(d["seller_website"]))
    if d.get("seller_whatsapp"):
        lines.append("WhatsApp: " + esc(d["seller_whatsapp"]))
    if d.get("buyer_email"):
        pass
    return "<br>".join(lines)


def _buyer_block(d):
    lines = [esc(d.get("buyer_company") or "—")]
    if d.get("buyer_contact"):
        lines.append("Attn: " + esc(d["buyer_contact"]))
    if d.get("buyer_address"):
        lines.append(esc(d["buyer_address"]))
    if d.get("buyer_country"):
        lines.append(esc(d["buyer_country"]))
    if d.get("buyer_email"):
        lines.append(esc(d["buyer_email"]))
    return "<br>".join(lines)


def _terms_rows(d):
    rows = [
        ("Incoterm / 贸易术语", esc(d.get("incoterm") or "—")),
        ("Payment Terms / 付款条款", esc(d.get("payment_terms") or "—")),
        ("Delivery / 交期", esc(d.get("delivery_date") or "—")),
        ("Packing / 包装", esc(d.get("packing") or "—")),
        ("Origin / 原产地", esc(d.get("origin") or "—")),
        ("Port / 港口", esc(d.get("port") or "—")),
        ("Validity / 报价有效期", esc(d.get("validity") or "—")),
    ]
    return "".join(
        f'<tr><td class="k">{k}</td><td>{v}</td></tr>' for k, v in rows)


def _money_table(d):
    head = ("<tr><th>#</th><th>Description 品名</th><th>Spec 规格</th><th>Qty 数量</th>"
            "<th>Unit 单位</th><th>Unit Price 单价</th><th>Amount 金额</th></tr>")
    rows = []
    for i, it in enumerate(d["items"], 1):
        rows.append(
            f"<tr><td>{i}</td><td>{esc(it.get('description'))}{(' ('+esc(it.get('sku'))+')') if it.get('sku') else ''}</td>"
            f"<td>{esc(it.get('spec'))}</td><td>{_num(it.get('qty'))}</td><td>{esc(it.get('unit'))}</td>"
            f"<td>{money(it.get('unit_price'), d.get('currency','USD'))}</td>"
            f"<td>{money(it.get('amount'), d.get('currency','USD'))}</td></tr>")
    total = (f'<tr class="total"><td colspan="6">TOTAL 合计</td><td>{money(d.get("total_amount"), d.get("currency","USD"))}</td></tr>')
    return f'<table class="grid">{head}{"".join(rows)}{total}</table>'


def _packing_table(d):
    head = ("<tr><th>#</th><th>Description 品名</th><th>Spec 规格</th><th>Qty 数量</th>"
            "<th>Unit 单位</th><th>GW 毛重</th><th>NW 净重</th><th>Ctn Size 箱规</th><th>CTNs 箱数</th></tr>")
    rows = []
    for i, it in enumerate(d["items"], 1):
        rows.append(
            f"<tr><td>{i}</td><td>{esc(it.get('description'))}{(' ('+esc(it.get('sku'))+')') if it.get('sku') else ''}</td>"
            f"<td>{esc(it.get('spec'))}</td><td>{_num(it.get('qty'))}</td><td>{esc(it.get('unit'))}</td>"
            f"<td>{esc(it.get('gw'))}</td><td>{esc(it.get('nw'))}</td><td>{esc(it.get('ctn_size'))}</td>"
            f"<td>{esc(it.get('ctn_qty'))}</td></tr>")
    return f'<table class="grid">{head}{"".join(rows)}</table>'


def _num(v):
    try:
        v = float(v or 0)
        return f"{v:g}"
    except (TypeError, ValueError):
        return esc(v)


def _title(d):
    t = DOC_TYPES[d["doc_type"]]
    return f"{t['en']} <span class='zh'>{t['zh']}</span>"


def _style():
    return """
    <style>
    @page{size:A4;margin:16mm}
    *{box-sizing:border-box}
    body{font-family:'Segoe UI','Microsoft YaHei',Arial,sans-serif;color:#111;font-size:12.5px;margin:0}
    .doc{max-width:820px;margin:0 auto;padding:24px}
    h1{font-size:20px;margin:0 0 2px}
    .zh{font-size:12px;color:#555;font-weight:400}
    .meta{color:#444;margin:6px 0 16px}
    .parties{display:flex;gap:18px;margin:14px 0}
    .party{flex:1;border:1px solid #cbd2d9;border-radius:8px;padding:10px 12px}
    .party h3{font-size:11px;text-transform:uppercase;color:#64748b;margin:0 0 6px}
    table.grid{width:100%;border-collapse:collapse;margin:12px 0}
    table.grid th,table.grid td{border:1px solid #cbd2d9;padding:6px 8px;font-size:12px}
    table.grid th{background:#f1f5f9;text-align:left}
    td.k{width:34%;color:#334155;font-weight:600;background:#f8fafc}
    tr.total td{font-weight:700;background:#f1f5f9}
    table.terms{width:100%;border-collapse:collapse;margin:10px 0}
    table.terms td{border:1px solid #cbd2d9;padding:6px 8px;vertical-align:top}
    .sign{display:flex;gap:40px;margin-top:42px}
    .sign div{flex:1}
    .line{border-top:1px solid #333;margin-top:26px;padding-top:4px;color:#555}
    .note{margin-top:18px;font-size:11px;color:#64748b}
    .bar{position:sticky;top:0;background:#fff;padding:10px 0;border-bottom:1px solid #e5e8ee;margin-bottom:10px}
    @media print{.bar{display:none}.doc{padding:0}}
    </style>"""


def render_document(d):
    dtype = d["doc_type"]
    if dtype == "packing_list":
        body = _packing_body(d)
    elif dtype == "sales_contract":
        body = _contract_body(d)
    elif dtype == "shipping_advice":
        body = _advice_body(d)
    else:
        body = _invoice_body(d)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">{_style()}</head>
    <body><div class="doc">{body}</div></body></html>"""


def _parties(d):
    return f"""<div class="parties">
      <div class="party"><h3>Seller 卖方</h3>{_seller_block(d)}</div>
      <div class="party"><h3>Buyer 买方</h3>{_buyer_block(d)}</div>
    </div>"""


def _invoice_body(d):
    remarks = f'<div class="note">Remarks: {esc(d.get("remarks"))}</div>' if d.get("remarks") else ""
    bank = f'<div class="note">Bank Details: {esc(d.get("bank_info"))}</div>' if d.get("bank_info") else ""
    return f"""
    <h1>{_title(d)}</h1>
    <div class="meta">No. 单号: {esc(d.get('doc_no'))} &nbsp;|&nbsp; Date 日期: {esc(_today())}</div>
    {_parties(d)}
    {_money_table(d)}
    <table class="terms"><tbody>{_terms_rows(d)}</tbody></table>
    {bank}{remarks}
    <div class="sign"><div>Beneficiary Signature 卖方签字<div class="line">{esc(d.get('seller_company') or '')}</div></div>
    <div>Buyer Confirmation 买方确认<div class="line"></div></div></div>"""


def _packing_body(d):
    remarks = f'<div class="note">Remarks: {esc(d.get("remarks"))}</div>' if d.get("remarks") else ""
    return f"""
    <h1>{_title(d)}</h1>
    <div class="meta">No. 单号: {esc(d.get('doc_no'))} &nbsp;|&nbsp; Date 日期: {esc(_today())}</div>
    {_parties(d)}
    {_packing_table(d)}
    <table class="terms"><tbody>{_terms_rows(d)}</tbody></table>
    {remarks}"""


def _contract_body(d):
    clauses = [
        ("1. Price 价格", "Unit prices and total amount are as listed in the table below. " +
         f"Currency: {esc(d.get('currency','USD'))}."),
        ("2. Payment 付款", esc(d.get("payment_terms") or "To be agreed by both parties.")),
        ("3. Delivery 交期", esc(d.get("delivery_date") or "To be agreed.")),
        ("4. Packing 包装", esc(d.get("packing") or "Export standard packing.")),
        ("5. Origin 原产地", esc(d.get("origin") or "—")),
        ("6. Inspection 验收", "Buyer may inspect goods against the agreed specification; quality claims to be raised within the agreed warranty period."),
        ("7. Force Majeure 不可抗力", "Neither party is liable for delay caused by events beyond reasonable control."),
        ("8. Dispute 争议", "Disputes shall be settled amicably; otherwise referred to the agreed jurisdiction."),
    ]
    clause_html = "".join(f"<p><b>{k}</b><br>{v}</p>" for k, v in clauses)
    return f"""
    <h1>{_title(d)}</h1>
    <div class="meta">Contract No. 合同号: {esc(d.get('doc_no'))} &nbsp;|&nbsp; Date 日期: {esc(_today())}</div>
    {_parties(d)}
    <p>This Sales Contract is made between the Seller and the Buyer on the terms below.</p>
    {_money_table(d)}
    {clause_html}
    <table class="terms"><tbody>{_terms_rows(d)}</tbody></table>
    <div class="sign">
      <div>Seller 卖方<div class="line">{esc(d.get('seller_company') or '')}<br>{esc(d.get('seller_name') or '')}</div></div>
      <div>Buyer 买方<div class="line"></div></div>
    </div>"""


def route(method, raw_path, body=None):
    """供 mailer HTTP handler 转发：返回 {status, body, content_type, filename}。"""
    from urllib.parse import urlparse, parse_qs
    u = urlparse(raw_path)
    q = {k: v[0] for k, v in parse_qs(u.query).items()}
    path = u.path
    method = (method or "GET").upper()

    def json_ok(data, status=200):
        return {"status": status, "body": json.dumps({"ok": True, **data}, ensure_ascii=False),
                "content_type": "application/json; charset=utf-8"}

    if path == "/docs" and method == "GET":
        return {"status": 200, "body": EDITOR_PAGE, "content_type": "text/html; charset=utf-8"}

    if path == "/docs/preview" and method == "GET":
        doc = get_document(int(q.get("id", 0)))
        if not doc:
            return {"status": 404, "body": "{}", "content_type": "application/json"}
        return {"status": 200, "body": render_document(doc), "content_type": "text/html; charset=utf-8"}

    if path == "/api/docs/customers":
        return json_ok({"customers": list_customers()})
    if path == "/api/docs/third_party":
        return json_ok({"docs": THIRD_PARTY_DOCS})
    if path == "/api/docs/list":
        return json_ok({"documents": list_documents()})
    if path == "/api/docs/get":
        doc = get_document(int(q.get("id", 0)))
        return json_ok({"doc": doc}) if doc else (
            {"status": 404, "body": json.dumps({"ok": False, "error": "not found"}),
             "content_type": "application/json"})
    if path == "/api/docs/save" and method == "POST":
        payload = body or {}
        doc_id = save_document(payload)
        doc = get_document(doc_id)
        return json_ok({"id": doc_id, "doc_no": doc["doc_no"]})
    if path == "/api/docs/export.xlsx":
        doc = get_document(int(q.get("id", 0)))
        if not doc:
            return {"status": 404, "body": "{}", "content_type": "application/json"}
        data = export_xlsx(doc)
        fname = f"{doc['doc_no']}.xlsx"
        return {"status": 200, "body": data,
                "content_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "filename": fname}
    return {"status": 404, "body": json.dumps({"ok": False, "error": "not found"}),
            "content_type": "application/json"}


EDITOR_PAGE = r"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>外贸票据中心</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#f3f4f6;color:#0f172a;font:14px/1.6 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif}
header{background:#0f172a;color:#fff;padding:13px 20px;display:flex;align-items:center;gap:14px;flex-wrap:wrap}
header h1{font-size:15px;margin:0}
.wrap{max-width:1080px;margin:0 auto;padding:18px}
.card{background:#fff;border:1px solid #e5e8ee;border-radius:14px;padding:15px 17px;margin-bottom:14px}
.card h2{font-size:13px;margin:0 0 12px;color:#334155}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}
.grid.c2{grid-template-columns:repeat(2,1fr)}
label{display:block;font-size:12px;color:#64748b;margin-bottom:3px}
input,select,textarea{width:100%;border:1px solid #d8dde5;border-radius:8px;padding:7px 9px;font:13px;outline:none;background:#fff}
input:focus,select:focus,textarea:focus{border-color:#94a3b8}
textarea{resize:vertical}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.btn{border:1px solid #334155;background:#1e293b;color:#e2e8f0;border-radius:8px;padding:7px 13px;font-size:13px;cursor:pointer}
.btn.sec{background:#fff;color:#1e293b;border-color:#cbd2d9}
.btn:hover{background:#334155}
table{width:100%;border-collapse:collapse}
th,td{border:1px solid #e5e8ee;padding:6px 8px;font-size:12.5px}
th{background:#f1f5f9;text-align:left}
table input{border:1px solid transparent;padding:5px}
table input:focus{border-color:#94a3b8}
.tag{font-size:11px;background:#eef2ff;color:#4338ca;border-radius:6px;padding:2px 8px}
.list-item{display:flex;gap:10px;align-items:center;padding:8px 4px;border-bottom:1px solid #eef2f6}
.muted{color:#94a3b8;font-size:12px}
.sum{font-weight:700}
</style></head><body>
<header><h1>外贸票据中心 <span class="muted" style="color:#94a3b8">PI / 商业发票 / 装箱单 / 销售合同 / 发货通知</span></h1>
<span style="margin-left:auto" class="row">
<button class="btn" id="btn-save">保存单据</button>
<button class="btn sec" id="btn-preview">预览 / 打印 PDF</button>
<button class="btn sec" id="btn-xlsx">导出 Excel</button>
</span></header>
<div class="wrap">

<div class="card">
<h2>基础信息</h2>
<div class="grid">
  <div><label>单据类型</label><select id="f-type">
    <option value="proforma_invoice">Proforma Invoice 形式发票(PI)</option>
    <option value="commercial_invoice">Commercial Invoice 商业发票(CI)</option>
    <option value="packing_list">Packing List 装箱单(PL)</option>
    <option value="sales_contract">Sales Contract 销售合同</option>
    <option value="shipping_advice">Shipping Advice 发货通知</option>
  </select></div>
  <div><label>已有客户（预填）</label><select id="f-customer"><option value="">— 手动填写 —</option></select></div>
  <div><label>买方公司</label><input id="f-buyer_company"></div>
  <div><label>买方联系人 Attn</label><input id="f-buyer_contact"></div>
  <div><label>买方邮箱</label><input id="f-buyer_email"></div>
  <div><label>买方地址</label><input id="f-buyer_address"></div>
  <div><label>国家/地区</label><input id="f-buyer_country"></div>
  <div><label>币种</label><input id="f-currency" value="USD"></div>
</div>
</div>

<div class="card">
<h2>贸易与条款</h2>
<div class="grid">
  <div><label>贸易术语 Incoterm</label><input id="f-incoterm" placeholder="FOB / CIF / EXW"></div>
  <div><label>付款条款</label><input id="f-payment_terms" placeholder="30% deposit, balance before loading"></div>
  <div><label>交期</label><input id="f-delivery_date"></div>
  <div><label>包装</label><input id="f-packing"></div>
  <div><label>原产地</label><input id="f-origin"></div>
  <div><label>港口</label><input id="f-port"></div>
  <div><label>报价有效期</label><input id="f-validity"></div>
  <div><label>银行信息</label><input id="f-bank_info"></div>
</div>
<div style="margin-top:10px"><label>备注 / 其他条款</label><textarea id="f-remarks" rows="2"></textarea></div>
</div>

<div class="card">
<h2>货描明细 <span class="muted">（装箱单填重量/箱规；其余填单价/金额）</span></h2>
<table id="items">
<thead><tr>
  <th>品名 Description</th><th>SKU</th><th>规格 Spec</th><th>数量</th><th>单位</th>
  <th>单价</th><th>金额</th><th>毛重 GW</th><th>净重 NW</th><th>箱规</th><th>箱数</th><th></th>
</tr></thead><tbody></tbody>
<tfoot><tr><td colspan="5" class="sum">合计</td><td></td><td class="sum" id="t-amount">0.00</td><td colspan="5"></td></tr></tfoot>
</table>
<div class="row" style="margin-top:10px"><button class="btn sec" id="btn-add">+ 添加一行</button></div>
</div>

<div class="card">
<h2>已有单据</h2>
<div id="doc-list"></div>
<div class="note muted" style="margin-top:10px">提单、原产地证、汇票、保险单、银行水单由船公司/贸促会/银行等第三方出具，本中心只做信息留档，不自动签发。</div>
</div>
</div>

<script>
var currentId=null, items=[];
var $=id=>document.getElementById(id);
var HEAD_KEYS=["buyer_company","buyer_contact","buyer_email","buyer_address","buyer_country",
  "incoterm","currency","payment_terms","delivery_date","packing","origin","port","validity","bank_info","remarks"];

function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}

function rowHtml(it){
  it=it||{};
  return "<tr>"
  +"<td><input data-k='description' value='"+esc(it.description||"")+"'></td>"
  +"<td><input data-k='sku' value='"+esc(it.sku||"")+"'></td>"
  +"<td><input data-k='spec' value='"+esc(it.spec||"")+"'></td>"
  +"<td><input data-k='qty' class='n' value='"+esc(it.qty??"")+"'></td>"
  +"<td><input data-k='unit' value='"+esc(it.unit||"")+"'></td>"
  +"<td><input data-k='unit_price' class='n' value='"+esc(it.unit_price??"")+"'></td>"
  +"<td><input data-k='amount' class='n' value='"+esc(it.amount??"")+"'></td>"
  +"<td><input data-k='gw' value='"+esc(it.gw||"")+"'></td>"
  +"<td><input data-k='nw' value='"+esc(it.nw||"")+"'></td>"
  +"<td><input data-k='ctn_size' value='"+esc(it.ctn_size||"")+"'></td>"
  +"<td><input data-k='ctn_qty' value='"+esc(it.ctn_qty||"")+"'></td>"
  +"<td><button class='btn sec' data-del>删</button></td></tr>";
}

function renderRows(){
  var tb=$("items").querySelector("tbody");
  tb.innerHTML=items.map(rowHtml).join("");
  tb.querySelectorAll("input").forEach(i=>i.addEventListener("input",collect));
  tb.querySelectorAll("[data-del]").forEach(b=>b.onclick=()=>{
    var tr=b.closest("tr"); items.splice([...tb.children].indexOf(tr),1); renderRows();
  });
  collect();
}
function collect(){
  var tb=$("items").querySelector("tbody");
  items=[...tb.children].map(tr=>{
    var o={}; tr.querySelectorAll("input").forEach(i=>o[i.dataset.k]=i.value); return o;
  });
  var tot=0; items.forEach(i=>{tot+=(parseFloat(i.qty)||0)*(parseFloat(i.unit_price)||0);});
  $("t-amount").textContent=tot.toFixed(2);
}
function head(){
  var h={}; HEAD_KEYS.forEach(k=>h[k]=$("f-"+k).value.trim()); return h;
}
function collectPayload(){
  return {doc_type:$("f-type").value, head:head(), items:items};
}

$("btn-add").onclick=()=>{items.push({}); renderRows();};
$("btn-save").onclick=async()=>{
  var p=collectPayload(); if(currentId) p.id=currentId;
  var r=await fetch("/api/docs/save",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(p)});
  var j=await r.json(); if(j.ok){currentId=j.id; alert("已保存 "+j.doc_no); refreshList();} else alert(j.error||"保存失败");
};
$("btn-preview").onclick=()=>{if(!currentId){alert("请先保存单据");return;} window.open("/docs/preview?id="+currentId);};
$("btn-xlsx").onclick=()=>{if(!currentId){alert("请先保存单据");return;} location.href="/api/docs/export.xlsx?id="+currentId;};

$("f-type").onchange=()=>{};
$("f-customer").onchange=async e=>{
  var em=e.target.value; if(!em) return;
  var j=await (await fetch("/api/docs/customers")).json();
  var c=(j.customers||[]).find(x=>x.email===em); if(!c) return;
  $("f-buyer_company").value=c.company||""; $("f-buyer_email").value=c.email||"";
  $("f-buyer_country").value="";
};

function fillForm(doc){
  HEAD_KEYS.forEach(k=>$("f-"+k).value=doc[k]||"");
  $("f-type").value=doc.doc_type; items=doc.items||[]; renderRows();
}
async function refreshList(){
  var j=await (await fetch("/api/docs/list")).json();
  var box=$("doc-list"); box.innerHTML="";
  (j.documents||[]).forEach(d=>{
    var div=document.createElement("div"); div.className="list-item";
    div.innerHTML="<span class='tag'>"+esc(d.doc_no)+"</span><span>"+esc(d.buyer_company||d.buyer_email||"—")+
      "</span><span class='muted'>"+esc(d.doc_type)+" · "+esc(d.created_at||"")+"</span><span style='margin-left:auto' class='row'>"+
      "<button class='btn sec' data-open>载入</button></span>";
    div.querySelector("[data-open]").onclick=async()=>{
      var r=await fetch("/api/docs/get?id="+d.id); var x=await r.json();
      currentId=x.doc.id; fillForm(x.doc);
    };
    box.appendChild(div);
  });
}
(async function init(){
  var j=await (await fetch("/api/docs/customers")).json();
  var sel=$("f-customer");
  (j.customers||[]).forEach(c=>{var o=document.createElement("option");o.value=c.email;o.textContent=(c.company||c.email)+" · "+(c.stage||"");sel.appendChild(o);});
  refreshList();
})();
</script></body></html>"""


def export_xlsx(d):
    """把单据明细导出为 xlsx 字节流；PI/CI/合同带金额，装箱单带重量箱规。"""
    import io
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = DOC_TYPES[d["doc_type"]]["en"][:28]

    head_fill = PatternFill("solid", fgColor="F1F5F9")
    bold = Font(bold=True)
    ws.append([f"{DOC_TYPES[d['doc_type']]['en']} ({DOC_TYPES[d['doc_type']]['zh']})"])
    ws.append([f"No.: {d.get('doc_no')}    Date: {_today()}    Buyer: {d.get('buyer_company','')}"])
    ws.append([])

    is_packing = d["doc_type"] == "packing_list"
    if is_packing:
        headers = ["#", "Description 品名", "SKU", "Spec 规格", "Qty 数量", "Unit 单位",
                   "GW 毛重", "NW 净重", "Ctn Size 箱规", "CTNs 箱数"]
    else:
        headers = ["#", "Description 品名", "SKU", "Spec 规格", "Qty 数量", "Unit 单位",
                   "Unit Price 单价", f"Amount ({d.get('currency','USD')})"]
    ws.append(headers)
    for c in ws[ws.max_row]:
        c.font = bold
        c.fill = head_fill

    for i, it in enumerate(d["items"], 1):
        if is_packing:
            ws.append([i, it.get("description", ""), it.get("sku", ""), it.get("spec", ""),
                       it.get("qty", 0), it.get("unit", ""), it.get("gw", ""), it.get("nw", ""),
                       it.get("ctn_size", ""), it.get("ctn_qty", "")])
        else:
            ws.append([i, it.get("description", ""), it.get("sku", ""), it.get("spec", ""),
                       it.get("qty", 0), it.get("unit", ""), it.get("unit_price", 0), it.get("amount", 0)])

    if not is_packing:
        ws.append([])
        ws.append(["", "TOTAL 合计", "", "", d.get("total_qty", 0), "", "", d.get("total_amount", 0)])
        ws[ws.max_row][1].font = bold

    widths = [6, 34, 14, 22, 10, 8, 14, 16, 14, 10]
    for col, w in enumerate(widths[:len(headers)], 1):
        ws.column_dimensions[chr(64 + col)].width = w
    # 装箱单列数少于 10 时不越界
    for col in range(len(headers) + 1, 11):
        ws.column_dimensions[chr(64 + col)].width = 10

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _advice_body(d):
    items = d["items"]
    qty_total = _num(d.get("total_qty"))
    detail = "".join(
        f"<tr><td>{i}</td><td>{esc(it.get('description'))}</td><td>{_num(it.get('qty'))} {esc(it.get('unit'))}</td>"
        f"<td>{esc(it.get('gw'))}</td><td>{esc(it.get('nw'))}</td></tr>"
        for i, it in enumerate(items, 1))
    return f"""
    <h1>{_title(d)}</h1>
    <div class="meta">No. 单号: {esc(d.get('doc_no'))} &nbsp;|&nbsp; Date 日期: {esc(_today())}</div>
    {_parties(d)}
    <p>Dear {esc(d.get('buyer_company') or 'Buyer')},</p>
    <p>We are pleased to advise the shipment of the goods as follows:</p>
    <table class="grid"><tr><th>#</th><th>Description 品名</th><th>Qty 数量</th><th>GW 毛重</th><th>NW 净重</th></tr>
    {detail}</table>
    <table class="terms"><tbody>
      <tr><td class="k">B/L No. 提单号</td><td>{esc(d.get('remarks')) or 'To follow'}</td></tr>
      {_terms_rows(d)}
    </tbody></table>
    <div class="note">Please find attached the Commercial Invoice and Packing List. " +
    "B/L, Certificate of Origin and insurance policy are issued by the respective carriers/authorities.</div>
    <div class="sign"><div>Seller 卖方<div class="line">{esc(d.get('seller_company') or '')}</div></div></div>"""
