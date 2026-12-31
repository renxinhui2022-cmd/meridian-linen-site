import json
from local_ai import analyze_email, health, render_ai_followup
from reply_automation import FOLLOWUP

config = {"ai_model": "qwen2.5:7b", "ai_timeout_seconds": 120}
print(json.dumps({"health": health(config["ai_model"], force=True)}, ensure_ascii=False))
fields = ["quantity", "size", "material", "film_type", "roll_size", "capacity", "fuel", "pressure", "destination", "timeline"]
known = {field: False for field in fields}
partial = analyze_email(category="hotel_linen", language="en", company="Hotel Laundry GmbH",
    text="Please send your best price for hotel bedding.", known_requirements=known,
    missing=["size", "material", "quantity", "destination"], config=config)
print(json.dumps({"partial": partial}, ensure_ascii=False, indent=2))
assert partial["classification"] == "reply"
assert set(partial["questions"]).issubset({"size", "material", "quantity", "destination"})
body = render_ai_followup(partial, ["size", "material", "quantity", "destination"], FOLLOWUP["en"], {"sender_name": "Test Sender", "company_name": "Test Company"})
assert "Delivery country and city" in body or "destination" in partial["questions"]
print(json.dumps({"hybrid_body": body}, ensure_ascii=False, indent=2))
full = analyze_email(category="hotel_linen", language="en", company="Hotel Laundry GmbH",
    text="We need 1200 sets of 240x220 cm cotton duvet covers, delivered to Berlin, Germany. Please quote.",
    known_requirements=known, missing=["size", "material", "quantity", "destination"], config=config)
assert full["requirements"]["quantity"] and full["requirements"]["size"] and full["requirements"]["material"] and full["requirements"]["destination"]
print(json.dumps({"full_requirements": full["requirements"], "confidence": full["confidence"]}, ensure_ascii=False, indent=2))
