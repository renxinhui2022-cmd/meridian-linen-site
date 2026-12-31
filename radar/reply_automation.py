import csv
import hashlib
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

from local_ai import analyze_email, render_ai_followup

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
NOTIFY = ROOT / "notify.ps1"


def now():
    return datetime.now().isoformat(timespec="seconds")


def init_reply_tables(conn):
    queue_columns = {row[1] for row in conn.execute("PRAGMA table_info(queue)")}
    if "kind" not in queue_columns:
        conn.execute("ALTER TABLE queue ADD COLUMN kind TEXT DEFAULT 'initial'")
    if "thread_url" not in queue_columns:
        conn.execute("ALTER TABLE queue ADD COLUMN thread_url TEXT DEFAULT ''")
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS replies(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fingerprint TEXT UNIQUE NOT NULL,
        email TEXT NOT NULL, thread_id TEXT, thread_url TEXT,
        subject TEXT, snippet TEXT, full_text TEXT DEFAULT '', received_at TEXT,
        classification TEXT DEFAULT 'reply', read_attempts INTEGER DEFAULT 0,
        read_error TEXT DEFAULT '', processed_at TEXT, created_at TEXT,
        ai_status TEXT DEFAULT '', ai_model TEXT DEFAULT '', ai_confidence REAL, ai_reason TEXT DEFAULT ''
    );
    CREATE INDEX IF NOT EXISTS idx_replies_email ON replies(email,id DESC);
    CREATE INDEX IF NOT EXISTS idx_replies_unprocessed ON replies(processed_at,id);
    CREATE TABLE IF NOT EXISTS conversations(
        email TEXT PRIMARY KEY,
        category TEXT, language TEXT, company TEXT,
        stage TEXT DEFAULT 'initial_sent', initial_subject TEXT,
        first_reply_at TEXT, last_reply_at TEXT,
        followup_queue_id INTEGER, reply_count INTEGER DEFAULT 0,
        round_count INTEGER DEFAULT 0, requirements TEXT DEFAULT '{}',
        needs_human INTEGER DEFAULT 0, pi_pending_at TEXT, updated_at TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_conversation_stage ON conversations(stage,updated_at DESC);
    """)
    reply_columns = {row[1] for row in conn.execute("PRAGMA table_info(replies)")}
    for name, definition in {"full_text": "TEXT DEFAULT ''", "read_attempts": "INTEGER DEFAULT 0", "read_error": "TEXT DEFAULT ''", "processed_at": "TEXT", "ai_status": "TEXT DEFAULT ''", "ai_model": "TEXT DEFAULT ''", "ai_confidence": "REAL", "ai_reason": "TEXT DEFAULT ''"}.items():
        if name not in reply_columns:
            conn.execute(f"ALTER TABLE replies ADD COLUMN {name} {definition}")
    conversation_columns = {row[1] for row in conn.execute("PRAGMA table_info(conversations)")}
    for name, definition in {"round_count": "INTEGER DEFAULT 0", "requirements": "TEXT DEFAULT '{}'", "needs_human": "INTEGER DEFAULT 0"}.items():
        if name not in conversation_columns:
            conn.execute(f"ALTER TABLE conversations ADD COLUMN {name} {definition}")


def watchlist(conn):
    return [r[0].lower() for r in conn.execute("SELECT DISTINCT lower(email) FROM queue WHERE status='sent'")]


def classify_reply(email, subject, text):
    value = f"{subject or ''} {text or ''}".lower()
    sender = (email or "").lower()
    if sender.startswith(("mailer-daemon@", "postmaster@")) or any(k in value for k in ["delivery status notification", "undeliverable", "delivery failed", "address not found", "邮件发送失败"]):
        return "bounce"
    if any(k in value for k in ["unsubscribe", "remove me", "stop emailing", "not interested", "no thanks", "退订", "不再联系", "abmelden", "désabonner", "отписаться"]):
        return "unsubscribe"
    if any(k in value for k in ["out of office", "automatic reply", "auto-reply", "autoreply", "on vacation", "abwesenheit", "absence", "réponse automatique", "автоответ"]):
        return "out_of_office"
    return "reply"


def canonical_subject(subject):
    value = str(subject or "").strip()
    for _ in range(4):
        value = re.sub(r"^(?:re|fw|fwd|aw|答复|回复)\s*[:：]\s*", "", value, flags=re.I).strip()
    return value.lower()


def extract_requirements(text):
    value = (text or "").lower()
    number = r"\d+(?:[.,]\d+)?"
    return {
        "quantity": bool(re.search(rf"\b{number}[\s,.]*\d*\s*(pcs?|pieces?|sets?|rolls?|pallets?|units?|tons?|шт|паллет|rollen|paletten|pièces?|rouleaux?)\b", value)),
        "size": bool(re.search(rf"\b{number}\s*(?:mm|cm|m|inch|inches|\")", value) or re.search(rf"\b{number}\s*[x×]\s*{number}", value) or any(k in value for k in ["king size", "queen size", "single size", "double size"])),
        "material": any(k in value for k in ["cotton", "polyester", "microfiber", "sateen", "percale", "linen", "gsm", "thread count", "baumwolle", "coton", "хлопок", "полиэстер", "algodón", "cotone"]),
        "film_type": any(k in value for k in ["ceramic", "carbon", "dyed", "metallized", "sputter", "nano ceramic", "safety film", "decorative film", "privacy film", "vlt", "uv rejection", "ir rejection", "керамик", "металлиз", "céramique", "keramik"]),
        "roll_size": bool(re.search(rf"\b{number}\s*(?:mm|cm|m)\s*[x×]\s*{number}\s*(?:m|ft|feet)?", value) or re.search(rf"roll[^.\n]{{0,30}}{number}", value)),
        "capacity": bool(re.search(rf"\b{number}\s*(?:kg/h|t/h|ton/h|tons/h|kw|mw|kcal/h|hp)\b", value)),
        "fuel": any(k in value for k in ["natural gas", "diesel", "heavy oil", "light oil", "biomass", "coal", "electric boiler", "wood pellet", "pellet", "lpg", "lng", "erdgas", "brennstoff", "газ", "дизель", "уголь", "пеллет", "gaz naturel", "gas natural"]),
        "pressure": bool(re.search(rf"\b{number}\s*(?:bar|mpa|psi)\b", value)),
        "destination": any(k in value for k in ["delivery to", "ship to", "shipping to", "destination", "delivery address", "lieferung nach", "livraison", "доставка", "russia", "kazakhstan", "uzbekistan", "germany", "france", "spain", "italy", "netherlands", "belgium", "poland", "saudi", "emirates", "dubai", "turkey", "united states", "canada", "mexico", "brazil", "australia", "united kingdom"]),
        "timeline": any(k in value for k in ["delivery time", "lead time", "required by", "needed by", "urgent", "lieferzeit", "délai", "срок поставки", "plazo", "tempi di consegna"]),
    }


REQUIRED = {
    "home_textile": ["size", "material", "quantity", "destination"],
    "hotel_linen": ["size", "material", "quantity", "destination"],
    "window_film": ["film_type", "roll_size", "quantity", "destination"],
    "industrial_boiler": ["capacity", "fuel", "pressure", "destination"],
}


FOLLOWUP = {
    "en": {"thanks": "Thank you for your reply and the details.", "intro": "To prepare an accurate offer, could you still confirm the following?", "close": "If available, please attach your current specification or a product photo/link. Once these details are clear, we can move to quotation and proforma invoice.", "signoff": "Best regards,", "optout": "If you prefer not to continue, reply “Unsubscribe” and I will not contact you again.", "fields": {"size": "Exact item sizes", "material": "Fabric/material, colours and washing or packaging requirements", "film_type": "Film type/series and required VLT, IR or UV performance", "roll_size": "Roll width and length", "capacity": "Steam or hot-water capacity", "fuel": "Fuel type", "pressure": "Working pressure", "quantity": "Estimated order quantity", "destination": "Delivery country and city", "timeline": "Required delivery time"}},
    "de": {"thanks": "Vielen Dank für Ihre Rückmeldung und die Angaben.", "intro": "Für ein genaues Angebot bestätigen Sie bitte noch folgende Punkte:", "close": "Gerne können Sie Ihre aktuelle Spezifikation oder ein Produktfoto/einen Link anhängen. Danach können wir Angebot und Proforma-Rechnung vorbereiten.", "signoff": "Mit freundlichen Grüßen,", "optout": "Wenn Sie keine weitere Kontaktaufnahme wünschen, antworten Sie bitte mit „Unsubscribe“.", "fields": {"size": "Genaue Maße", "material": "Stoff/Material, Farben sowie Wasch- oder Verpackungsanforderungen", "film_type": "Folientyp/Serie und gewünschte VLT-, IR- oder UV-Werte", "roll_size": "Rollenbreite und -länge", "capacity": "Dampf- oder Heißwasserleistung", "fuel": "Brennstoff", "pressure": "Betriebsdruck", "quantity": "Voraussichtliche Bestellmenge", "destination": "Lieferland und Stadt", "timeline": "Gewünschte Lieferzeit"}},
    "fr": {"thanks": "Merci pour votre réponse et ces précisions.", "intro": "Afin de préparer une offre précise, pourriez-vous encore confirmer les éléments suivants ?", "close": "Si possible, joignez votre spécification actuelle ou une photo/un lien produit. Nous pourrons ensuite préparer le devis et la facture proforma.", "signoff": "Cordialement,", "optout": "Si vous ne souhaitez plus être contacté, répondez simplement « Unsubscribe ».", "fields": {"size": "Dimensions exactes", "material": "Tissu/matière, couleurs et exigences de lavage ou d’emballage", "film_type": "Type/série de film et performances VLT, IR ou UV requises", "roll_size": "Largeur et longueur du rouleau", "capacity": "Capacité vapeur ou eau chaude", "fuel": "Type de combustible", "pressure": "Pression de service", "quantity": "Quantité estimée de commande", "destination": "Pays et ville de livraison", "timeline": "Délai de livraison souhaité"}},
    "ru": {"thanks": "Спасибо за ваш ответ и информацию.", "intro": "Чтобы подготовить точное предложение, пожалуйста, дополнительно уточните:", "close": "Если возможно, приложите вашу спецификацию или фото/ссылку на товар. После этого мы сможем подготовить коммерческое предложение и проформу-инвойс.", "signoff": "С уважением,", "optout": "Если вы не хотите продолжать переписку, ответьте «Unsubscribe».", "fields": {"size": "Точные размеры изделий", "material": "Ткань/материал, цвета и требования к стирке или упаковке", "film_type": "Тип/серия плёнки и требуемые показатели VLT, IR или UV", "roll_size": "Ширина и длина рулона", "capacity": "Паропроизводительность или тепловая мощность", "fuel": "Вид топлива", "pressure": "Рабочее давление", "quantity": "Ориентировочный объём заказа", "destination": "Страна и город доставки", "timeline": "Желаемые сроки поставки"}},
    "es": {"thanks": "Gracias por su respuesta y por los detalles.", "intro": "Para preparar una oferta precisa, ¿podría confirmar también lo siguiente?", "close": "Si es posible, adjunte su especificación actual o una foto/enlace del producto. Después podremos preparar la cotización y la factura proforma.", "signoff": "Saludos cordiales,", "optout": "Si no desea continuar, responda «Unsubscribe» y no volveré a contactarle.", "fields": {"size": "Medidas exactas", "material": "Tejido/material, colores y requisitos de lavado o embalaje", "film_type": "Tipo/serie de lámina y valores VLT, IR o UV requeridos", "roll_size": "Ancho y largo del rollo", "capacity": "Capacidad de vapor o agua caliente", "fuel": "Tipo de combustible", "pressure": "Presión de trabajo", "quantity": "Cantidad estimada del pedido", "destination": "País y ciudad de entrega", "timeline": "Plazo de entrega requerido"}},
    "it": {"thanks": "Grazie per la risposta e per i dettagli.", "intro": "Per preparare un’offerta precisa, può confermare anche i seguenti dati?", "close": "Se disponibile, alleghi la specifica attuale o una foto/un link del prodotto. Potremo quindi preparare preventivo e fattura proforma.", "signoff": "Cordiali saluti,", "optout": "Se non desidera continuare, risponda «Unsubscribe» e non la contatterò più.", "fields": {"size": "Misure esatte", "material": "Tessuto/materiale, colori e requisiti di lavaggio o imballaggio", "film_type": "Tipo/serie di pellicola e valori VLT, IR o UV richiesti", "roll_size": "Larghezza e lunghezza del rotolo", "capacity": "Capacità vapore o acqua calda", "fuel": "Tipo di combustibile", "pressure": "Pressione di esercizio", "quantity": "Quantità stimata dell’ordine", "destination": "Paese e città di consegna", "timeline": "Tempi di consegna richiesti"}},
}


def render_followup(category, language, company, config, missing):
    pack = FOLLOWUP.get(language, FOLLOWUP["en"])
    fields = pack["fields"]
    lines = [pack["thanks"], "", pack["intro"]]
    for index, field in enumerate(missing, 1):
        lines.append(f"{index}. {fields.get(field, field)}")
    lines.extend(["", pack["close"], "", pack["signoff"], config.get("sender_name") or "【请填写发件人姓名】", config.get("company_name") or "【请填写公司名称】"])
    if config.get("website"):
        lines.append(config["website"])
    if config.get("whatsapp"):
        lines.append("WhatsApp: " + config["whatsapp"])
    lines.extend(["", pack["optout"]])
    return "\n".join(lines)


def notify_user(title, email, company):
    if email.endswith(".example.com") or not NOTIFY.exists():
        return
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(NOTIFY),
            "-Title", title, "-Body", f"{company or email}：请打开 Gmail 开发信中心查看并处理。"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        pass


def on_mail_sent(conn, row):
    email = row["email"].lower()
    if row["kind"] == "followup":
        conn.execute("UPDATE conversations SET followup_queue_id=?,updated_at=?,stage=CASE WHEN stage IN ('pi_pending','needs_human','unsubscribed','bounced') THEN stage ELSE 'collecting_requirements' END WHERE email=?", (row["id"], now(), email))
        return
    conn.execute("""INSERT INTO conversations(email,category,language,company,stage,initial_subject,updated_at)
        VALUES(?,?,?,?,?,?,?) ON CONFLICT(email) DO UPDATE SET category=excluded.category,language=excluded.language,
        company=excluded.company,initial_subject=excluded.initial_subject,updated_at=excluded.updated_at""",
        (email, row["category"], row["language"], row["company"], "initial_sent", row["subject"], now()))


def process_reply(conn, reply, text, config):
    email = reply["email"]
    initial = conn.execute("SELECT * FROM queue WHERE lower(email)=? AND kind='initial' AND status='sent' ORDER BY sent_at DESC,id DESC LIMIT 1", (email,)).fetchone()
    if not initial:
        return {}
    classification = classify_reply(email, reply["subject"], text)
    conn.execute("UPDATE replies SET classification=? WHERE id=?", (classification, reply["id"]))
    conn.execute("UPDATE conversations SET reply_count=(SELECT COUNT(*) FROM replies WHERE email=? AND classification='reply') WHERE email=?", (email, email))
    conversation = conn.execute("SELECT * FROM conversations WHERE email=?", (email,)).fetchone()
    if classification == "unsubscribe":
        conn.execute("INSERT OR REPLACE INTO suppression(email,reason,created_at) VALUES(?,?,?)", (email, "客户回复退订", now()))
        conn.execute("UPDATE queue SET status='suppressed',error='客户已退订' WHERE lower(email)=? AND status IN ('ready','held','failed')", (email,))
        conn.execute("UPDATE conversations SET stage='unsubscribed',updated_at=? WHERE email=?", (now(), email))
        return {"suppressed": 1}
    if classification == "bounce":
        conn.execute("INSERT OR REPLACE INTO suppression(email,reason,created_at) VALUES(?,?,?)", (email, "硬退信，停止继续发送", now()))
        conn.execute("UPDATE conversations SET stage='bounced',updated_at=? WHERE email=?", (now(), email))
        return {}
    if classification == "out_of_office":
        conn.execute("UPDATE conversations SET stage='out_of_office',updated_at=? WHERE email=?", (now(), email))
        return {}
    if conversation["stage"] in {"unsubscribed", "bounced", "pi_pending", "needs_human"}:
        return {}
    requirements = json.loads(conversation["requirements"] or "{}")
    new_signals = extract_requirements(text)
    requirements.update({k: bool(requirements.get(k)) or value for k, value in new_signals.items()})
    ai_result = None
    ai_status = "disabled"
    ai_model = ""
    ai_confidence = None
    ai_reason = ""
    if config.get("local_ai_enabled", True):
        missing_before = [field for field in REQUIRED.get(initial["category"], REQUIRED["home_textile"]) if not requirements.get(field)]
        try:
            ai_result = analyze_email(category=initial["category"], language=initial["language"], company=initial["company"], text=text,
                known_requirements=requirements, missing=missing_before, config=config)
            ai_status = "success"
            ai_model = ai_result["model"]
            ai_confidence = ai_result["confidence"]
            ai_reason = ai_result["reason"]
        except Exception as exc:
            ai_status = "fallback"
            ai_reason = str(exc)[:500]
    conn.execute("UPDATE replies SET ai_status=?,ai_model=?,ai_confidence=?,ai_reason=? WHERE id=?", (ai_status, ai_model, ai_confidence, ai_reason, reply["id"]))
    ai_trusted = bool(ai_result and ai_result["confidence"] >= 0.55)
    if ai_trusted:
        requirements.update({k: bool(requirements.get(k)) or value for k, value in ai_result["requirements"].items()})
    missing = [field for field in REQUIRED.get(initial["category"], REQUIRED["home_textile"]) if not requirements.get(field)]
    conn.execute("UPDATE conversations SET requirements=?,updated_at=? WHERE email=?", (json.dumps(requirements, ensure_ascii=False), now(), email))
    rule_needs_human = any(k in text.lower() for k in ["payment terms", "letter of credit", "l/c", "t/t", "warranty", "guarantee", "certificate", "certification", "factory audit", "contract", "customs clearance", "условия оплаты", "гарантия", "сертификат", "zahlungsbedingungen", "garantie", "conditions de paiement", "garantie"])
    if rule_needs_human or (ai_trusted and ai_result["classification"] == "needs_human"):
        conn.execute("UPDATE conversations SET stage='needs_human',needs_human=1,updated_at=? WHERE email=?", (now(), email))
        notify_user("客户提到付款、质保、认证或需确认的信息，需要人工接管", email, initial["company"])
        return {"needs_human": 1}
    if not missing:
        conn.execute("UPDATE conversations SET stage='pi_pending',pi_pending_at=COALESCE(pi_pending_at,?),updated_at=? WHERE email=?", (now(), now(), email))
        notify_user("客户资料已齐全，进入报价 / PI", email, initial["company"])
        return {"pi_pending": 1}
    if not config.get("auto_followup", True):
        conn.execute("UPDATE conversations SET stage='replied',updated_at=? WHERE email=?", (now(), email))
        return {}
    acknowledgement = len(text.strip()) < 180 and "?" not in text and not any(new_signals.values()) and any(k in text.lower() for k in ["thank", "thanks", "ok", "noted", "danke", "merci", "спасибо", "gracias", "grazie"])
    if acknowledgement or (ai_trusted and ai_result["classification"] == "acknowledgement"):
        conn.execute("UPDATE conversations SET stage='collecting_requirements',updated_at=? WHERE email=?", (now(), email))
        return {}
    body = render_followup(initial["category"], initial["language"], initial["company"], config, missing)
    if ai_trusted and ai_result["classification"] == "reply":
        try:
            body = render_ai_followup(ai_result, missing, FOLLOWUP.get(initial["language"], FOLLOWUP["en"]), config)
        except Exception as exc:
            conn.execute("UPDATE replies SET ai_status='fallback_validation',ai_reason=? WHERE id=?", (str(exc)[:500], reply["id"]))
    pending = conn.execute("SELECT * FROM queue WHERE lower(email)=? AND kind='followup' AND status IN ('ready','sending') ORDER BY id DESC LIMIT 1", (email,)).fetchone()
    if pending:
        if pending["status"] == "ready":
            conn.execute("UPDATE queue SET subject=?,body=?,error=?,thread_url=? WHERE id=?", ("Re: " + re.sub(r"^Re:\s*", "", initial["subject"], flags=re.I), body, "根据最新回信更新，仅追问仍缺少的信息", reply["thread_url"], pending["id"]))
            conn.execute("UPDATE conversations SET stage='collecting_requirements',followup_queue_id=?,updated_at=? WHERE email=?", (pending["id"], now(), email))
        return {}
    key = hashlib.sha256(f"followup|{email}|{reply['id']}".encode()).hexdigest()[:20]
    cur = conn.execute("""INSERT OR IGNORE INTO queue(dedup_key,category,language,score,company,email,subject,body,website,phone,source_row,status,created_at,error,kind,thread_url)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (key, initial["category"], initial["language"], initial["score"], initial["company"], email,
        "Re: " + re.sub(r"^Re:\s*", "", initial["subject"], flags=re.I), body, initial["website"], initial["phone"], 0, "ready", now(), "按最新回信自动生成，仅追问缺失信息", "followup", reply["thread_url"]))
    if cur.rowcount == 1:
        conn.execute("UPDATE conversations SET stage='collecting_requirements',followup_queue_id=?,round_count=round_count+1,updated_at=? WHERE email=?", (cur.lastrowid, now(), email))
        return {"followups": 1}
    return {}


def ingest_replies(conn, records, config):
    totals = {"inserted": 0, "followups": 0, "pi_pending": 0, "suppressed": 0, "needs_human": 0}
    for record in records or []:
        raw_email = str(record.get("email", "")).strip().lower()
        if "@" not in raw_email:
            continue
        subject = str(record.get("subject", ""))[:500]
        snippet = str(record.get("snippet", ""))[:4000]
        classification = classify_reply(raw_email, subject, snippet)
        email = raw_email
        if classification == "bounce" and raw_email.startswith(("mailer-daemon@", "postmaster@")):
            possible = set(re.findall(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", subject + " " + snippet))
            matched = None
            for candidate in possible:
                matched = conn.execute("SELECT email FROM queue WHERE lower(email)=? AND status='sent' LIMIT 1", (candidate.lower(),)).fetchone()
                if matched:
                    email = candidate.lower()
                    break
            if not matched:
                for candidate in conn.execute("SELECT email,subject FROM queue WHERE kind='initial' AND status='sent'"):
                    clean_subject = re.sub(r"^Re:\s*", "", candidate["subject"] or "", flags=re.I).strip()
                    if clean_subject and clean_subject.lower() in (subject + " " + snippet).lower():
                        email = candidate["email"].lower()
                        matched = candidate
                        break
            if matched:
                snippet = "Delivery Status Notification (Failure). " + snippet
        initial = conn.execute("SELECT * FROM queue WHERE lower(email)=? AND kind='initial' AND status='sent' ORDER BY sent_at DESC,id DESC LIMIT 1", (email,)).fetchone()
        if not initial:
            continue
        if classification == "reply":
            expected_subject = canonical_subject(initial["subject"])
            received_subject = canonical_subject(subject)
            if expected_subject and received_subject and expected_subject not in received_subject and received_subject not in expected_subject:
                continue
        thread_id = str(record.get("thread_id", ""))[:200]
        thread_url = str(record.get("thread_url", ""))[:1000]
        if thread_url and not thread_url.startswith("https://mail.google.com/"):
            thread_url = ""
        fingerprint_text = re.sub(r"^\s*unread\s*,\s*", "", snippet, flags=re.I)
        fingerprint_text = re.sub(r"\s+", " ", fingerprint_text).strip()
        fingerprint = hashlib.sha256(f"{email}|{thread_id}|{subject}|{fingerprint_text}".encode()).hexdigest()
        cur = conn.execute("""INSERT OR IGNORE INTO replies(fingerprint,email,thread_id,thread_url,subject,snippet,received_at,classification,created_at)
            VALUES(?,?,?,?,?,?,?,?,?)""", (fingerprint, email, thread_id, thread_url, subject, snippet, str(record.get("received_at") or now()), classification, now()))
        if cur.rowcount != 1:
            continue
        totals["inserted"] += 1
        conn.execute("""INSERT INTO conversations(email,category,language,company,stage,initial_subject,first_reply_at,last_reply_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(email) DO UPDATE SET last_reply_at=excluded.last_reply_at,updated_at=excluded.updated_at""",
            (email, initial["category"], initial["language"], initial["company"], "initial_sent", initial["subject"], now(), now(), now()))
        reply = conn.execute("SELECT * FROM replies WHERE id=?", (cur.lastrowid,)).fetchone()
        if classification != "reply" or not thread_url:
            outcome = process_reply(conn, reply, snippet, config)
            conn.execute("UPDATE replies SET processed_at=? WHERE id=?", (now(), reply["id"]))
            for key, value in outcome.items():
                totals[key] = totals.get(key, 0) + value
    return totals


def next_reply_to_read(conn):
    row = conn.execute("SELECT * FROM replies WHERE classification='reply' AND processed_at IS NULL AND thread_url<>'' AND read_attempts<2 ORDER BY id ASC LIMIT 1").fetchone()
    if not row:
        return None
    conn.execute("UPDATE replies SET read_attempts=read_attempts+1 WHERE id=?", (row["id"],))
    return {"id": row["id"], "email": row["email"], "thread_url": row["thread_url"]}


def complete_reply_read(conn, reply_id, full_text, error, config):
    reply = conn.execute("SELECT * FROM replies WHERE id=?", (int(reply_id),)).fetchone()
    if not reply:
        return {"ok": False, "error": "reply not found"}
    if reply["processed_at"]:
        return {"ok": True, "idempotent": True}
    if error and reply["read_attempts"] < 2:
        conn.execute("UPDATE replies SET read_error=? WHERE id=?", (str(error)[:1000], reply_id))
        return {"ok": True, "retry": True}
    text = (full_text or "").strip()[:20000] or reply["snippet"]
    outcome = process_reply(conn, reply, text, config)
    conn.execute("UPDATE replies SET full_text=?,read_error=?,processed_at=? WHERE id=?", (text, str(error or "")[:1000], now(), reply_id))
    return {"ok": True, **outcome}


def reply_stats(conn):
    initial_contacts = conn.execute("SELECT COUNT(DISTINCT lower(email)) FROM queue WHERE kind='initial' AND status='sent'").fetchone()[0]
    reply_contacts = conn.execute("SELECT COUNT(DISTINCT email) FROM replies WHERE classification='reply'").fetchone()[0]
    stats = {
        "replies": conn.execute("SELECT COUNT(*) FROM replies WHERE classification='reply'").fetchone()[0],
        "reply_contacts": conn.execute("SELECT COUNT(DISTINCT email) FROM replies WHERE classification='reply'").fetchone()[0],
        "initial_contacts": initial_contacts,
        "response_rate": round(reply_contacts * 100 / initial_contacts, 1) if initial_contacts else 0,
        "followup_pending": conn.execute("SELECT COUNT(*) FROM queue WHERE kind='followup' AND status IN ('ready','sending')").fetchone()[0],
        "auto_replies_sent": conn.execute("SELECT COUNT(*) FROM queue WHERE kind='followup' AND status='sent'").fetchone()[0],
        "collecting": conn.execute("SELECT COUNT(*) FROM conversations WHERE stage='collecting_requirements'").fetchone()[0],
        "needs_human": conn.execute("SELECT COUNT(*) FROM conversations WHERE stage='needs_human'").fetchone()[0],
        "pi_pending": conn.execute("SELECT COUNT(*) FROM conversations WHERE stage='pi_pending'").fetchone()[0],
        "unsubscribed": conn.execute("SELECT COUNT(*) FROM conversations WHERE stage='unsubscribed'").fetchone()[0],
        "ai_processed": conn.execute("SELECT COUNT(*) FROM replies WHERE ai_status='success'").fetchone()[0],
        "ai_fallback": conn.execute("SELECT COUNT(*) FROM replies WHERE ai_status LIKE 'fallback%'").fetchone()[0],
    }
    stats["pi_rate"] = round(stats["pi_pending"] * 100 / initial_contacts, 1) if initial_contacts else 0
    by_category = []
    for row in conn.execute("SELECT DISTINCT category FROM queue WHERE category<>'' ORDER BY category"):
        category = row[0]
        sent = conn.execute("SELECT COUNT(DISTINCT lower(email)) FROM queue WHERE kind='initial' AND status='sent' AND category=?", (category,)).fetchone()[0]
        replied = conn.execute("SELECT COUNT(*) FROM conversations WHERE category=? AND reply_count>0", (category,)).fetchone()[0]
        pi = conn.execute("SELECT COUNT(*) FROM conversations WHERE category=? AND stage='pi_pending'", (category,)).fetchone()[0]
        by_category.append({"category": category, "sent_contacts": sent, "reply_contacts": replied, "pi_pending": pi,
            "response_rate": round(replied * 100 / sent, 1) if sent else 0})
    stats["by_category"] = by_category
    latest = [dict(r) for r in conn.execute("SELECT id,email,subject,snippet,received_at,classification,thread_url,ai_status,ai_model,ai_confidence,ai_reason FROM replies ORDER BY id DESC LIMIT 50")]
    conversations = [dict(r) for r in conn.execute("SELECT email,company,category,stage,reply_count,round_count,requirements,last_reply_at,pi_pending_at FROM conversations ORDER BY updated_at DESC LIMIT 50")]
    return stats, latest, conversations


def export_reply_progress(conn):
    path = OUT / "回信与PI进展.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["邮箱", "企业", "品类", "阶段", "有效回信数", "自动回复轮次", "已采集需求", "最近回信", "进入PI待办"])
        for row in conn.execute("SELECT * FROM conversations ORDER BY updated_at DESC"):
            writer.writerow([row["email"], row["company"], row["category"], row["stage"], row["reply_count"], row["round_count"], row["requirements"], row["last_reply_at"], row["pi_pending_at"]])
