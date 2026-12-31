import json
import re
import threading
import time
import urllib.request
from functools import lru_cache

API = "http://127.0.0.1:11434"
AI_LOCK = threading.Lock()
HEALTH_CACHE = {"at": 0, "value": {"online": False, "model": "", "status": "not_checked"}}


def _request(path, payload=None, timeout=5):
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(API + path, data=data, headers={"Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def health(model="qwen2.5:7b", force=False):
    if not force and time.time() - HEALTH_CACHE["at"] < 45:
        return dict(HEALTH_CACHE["value"])
    try:
        data = _request("/api/tags", timeout=2)
        models = [item.get("name", "") for item in data.get("models", [])]
        ready = any(name == model or name.startswith(model + ":") for name in models)
        value = {"online": True, "model": model, "model_ready": ready, "status": "ready" if ready else "model_missing", "models": models}
    except Exception as exc:
        value = {"online": False, "model": model, "model_ready": False, "status": "offline", "error": str(exc)[:300]}
    HEALTH_CACHE.update({"at": time.time(), "value": value})
    return dict(value)


def _parse_json(text):
    value = (text or "").strip()
    value = re.sub(r"^```(?:json)?\s*|\s*```$", "", value, flags=re.I).strip()
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", value, re.S)
        if not match:
            raise
        return json.loads(match.group(0))


def _valid_questions(questions, missing):
    if not isinstance(questions, dict):
        return False
    for field in missing:
        if field not in questions:
            continue
        text = questions.get(field)
        if not isinstance(text, str) or not 3 <= len(text.strip()) <= 500:
            return False
        if re.search(r"\d+\s*(?:USD|EUR|RMB|CNY|dollars?|euros?)|[$€¥]\s*\d", text, re.I):
            return False
    return True


def analyze_email(*, category, language, company, text, known_requirements, missing, config):
    """Return structured understanding. Raises on any failure so the caller can use deterministic fallback."""
    model = config.get("ai_model", "qwen2.5:7b")
    timeout = max(20, min(180, int(config.get("ai_timeout_seconds", 90))))
    fields = ["quantity", "size", "material", "film_type", "roll_size", "capacity", "fuel", "pressure", "destination", "timeline"]
    prompt = f"""You are the cautious email-understanding engine for an international B2B wholesale workflow.
Analyze ONLY the customer's latest message below. Quoted history has already been removed by the host.
Product category: {category}. Reply language: {language}. Customer company: {company or 'unknown'}.
Known requirement signals: {json.dumps(known_requirements, ensure_ascii=False)}.
Fields still missing: {json.dumps(missing, ensure_ascii=False)}.

Return ONE JSON object with exactly these keys:
- classification: one of reply, acknowledgement, needs_human. Use acknowledgement only for a pure thank-you/acknowledgement that needs no answer. Use needs_human for payment terms, warranties, certifications, contracts, legal/customs commitments, or requests that require unknown company facts. A normal request for a price or quotation is classification reply while required fields are missing: ask for the missing details instead of escalating it.
- confidence: number from 0 to 1.
- reason: short English reason.
- requirements: object containing every field from {json.dumps(fields)} with boolean values. Set true ONLY when the customer explicitly provides a usable value or a clear product choice. Never mark a field true merely because our previous email asked for it.
- opening: one short polite sentence in language {language}, acknowledging the customer's latest message without inventing facts.
- questions: object with one key for EACH missing field and a concise natural question/request in language {language}. Do not add keys for fields that are already known.

Strict rules: no prices, discounts, delivery promises, payment terms, certifications, factory claims, warranties, signatures, URLs, placeholders or invented customer details. Do not claim to have reviewed attachments that are not present in the text.

CUSTOMER LATEST MESSAGE:
---
{(text or '')[:14000]}
---"""
    payload = {"model": model, "prompt": prompt, "stream": False, "format": "json", "options": {"temperature": 0.1, "num_predict": 1100}}
    with AI_LOCK:
        raw = _request("/api/generate", payload, timeout=timeout)
    result = _parse_json(raw.get("response", ""))
    classification = result.get("classification")
    if classification not in {"reply", "acknowledgement", "needs_human"}:
        raise ValueError("AI returned an invalid classification")
    confidence = float(result.get("confidence", 0))
    if not 0 <= confidence <= 1:
        raise ValueError("AI returned invalid confidence")
    requirements = result.get("requirements")
    if not isinstance(requirements, dict):
        raise ValueError("AI requirements are missing")
    cleaned_requirements = {field: requirements.get(field) is True for field in fields}
    questions = result.get("questions")
    opening = str(result.get("opening", "")).strip()
    lower_text = (text or "").lower()
    quote_request = any(k in lower_text for k in ["price", "quotation", "quote", "offer", "preis", "angebot", "prix", "devis", "цена", "предложение", "precio", "cotización", "prezzo", "preventivo"])
    hard_risk = any(k in lower_text for k in ["payment", "warranty", "guarantee", "certificate", "contract", "customs", "factory audit", "business license", "company registration", "zahlungs", "garantie", "paiement", "оплат", "гарант", "сертификат"])
    if classification == "needs_human" and missing and quote_request and not hard_risk:
        classification = "reply"
    valid_body = classification != "reply" or (bool(opening) and len(opening) <= 500 and _valid_questions(questions, missing))
    if classification == "reply" and not valid_body:
        raise ValueError("AI questions failed deterministic validation")
    cleaned_questions = {field: questions[field].strip() for field in missing if isinstance(questions, dict) and isinstance(questions.get(field), str)}
    return {"classification": classification, "confidence": confidence, "reason": str(result.get("reason", ""))[:500],
        "requirements": cleaned_requirements, "opening": opening, "questions": cleaned_questions,
        "model": model, "validated": True}


def render_ai_followup(ai_result, missing, pack, config):
    lines = [ai_result["opening"], ""]
    for index, field in enumerate(missing, 1):
        question = ai_result["questions"].get(field) or pack["fields"][field]
        lines.append(f"{index}. {question.strip()}")
    lines.extend(["", pack["close"], "", pack["signoff"], config.get("sender_name") or "【请填写发件人姓名】", config.get("company_name") or "【请填写公司名称】"])
    if config.get("website"):
        lines.append(config["website"])
    if config.get("whatsapp"):
        lines.append("WhatsApp: " + config["whatsapp"])
    lines.extend(["", pack["optout"]])
    body = "\n".join(lines)
    if re.search(r"\d+\s*(?:USD|EUR|RMB|CNY)|[$€¥]\s*\d|【请填写.*】.*\?+", body, re.I):
        raise ValueError("Generated body failed final safety validation")
    return body
