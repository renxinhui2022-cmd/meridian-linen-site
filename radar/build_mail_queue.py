import csv
import hashlib
import io
import json
import re
from pathlib import Path

from mail_templates import CATEGORY_NAMES, LANGUAGE_NAMES, TEMPLATE_VERSION, category_for, clean_company, language_for, render_email

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "radar_leads_read.json"
OUT = ROOT / "out"
OUT.mkdir(exist_ok=True)
CONFIG_PATH = ROOT / "mail_config.json"
DEFAULT_CONFIG = {
    "sender_name": "",
    "company_name": "",
    "website": "",
    "whatsapp": "",
    "auto_send": False,
    "daily_limit": 10,
    "min_interval_minutes": 8,
    "start_hour": 9,
    "end_hour": 18,
    "minimum_score": 80,
}
if CONFIG_PATH.exists():
    config = {**DEFAULT_CONFIG, **json.loads(CONFIG_PATH.read_text(encoding="utf-8"))}
else:
    config = DEFAULT_CONFIG
    CONFIG_PATH.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")

payload = json.loads(SOURCE.read_text(encoding="utf-8"))
if not payload.get("complete"):
    raise SystemExit("名单读取不完整，停止生成发送队列。")
rows = list(csv.reader(io.StringIO(payload["csv"])))
row_indices = payload["row_indices"]
if len(rows) != len(row_indices):
    raise SystemExit("名单行号映射不一致，停止生成发送队列。")
headers = rows[0][:8]
expected = ["分数", "类别", "企业/页面", "邮箱", "电话/WhatsApp", "官网", "来源页面", "备注"]
if headers != expected:
    raise SystemExit("名单表头发生变化，请重新核对字段。")

queue = []
for idx, row in enumerate(rows[1:], start=1):
    values = (row + [""] * 8)[:8]
    if not any(v.strip() for v in values):
        continue
    score_text, raw_category, raw_name, email, phone, website, source_page, notes = values
    try:
        score = int(float(score_text or 0))
    except ValueError:
        score = 0
    email = email.strip()
    category = category_for(raw_category)
    lang = language_for(website, raw_name + " " + notes)
    company = clean_company(raw_name, website)
    subject, body = render_email(category, lang, company, config)
    valid_email = bool(re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", email))
    lowered = notes.lower()
    review = any(k in lowered for k in ["oem", "制造商", "manufacturer", "fabrication", "fertigt"])
    if not email:
        status, error = "缺邮箱", "等待雷达补抓公开邮箱，不进入自动发送。"
    elif not valid_email:
        status, error = "邮箱异常", "邮箱格式未通过校验，不进入自动发送。"
    elif review:
        status, error = "人工复核", "疑似制造商或同行，默认不外发，确认有外采需求后再启用。"
    elif score < int(config["minimum_score"]):
        status, error = "低分暂缓", "低于当前自动发送最低分数。"
    elif config["sender_name"].strip() and config["company_name"].strip():
        status, error = "待发送", "资料已齐，可在邮件助手中开启自动发送。"
    else:
        status, error = "待补发件资料", "先在邮件助手填写发件人姓名和公司名称。"
    dedup_key = hashlib.sha256(f"{email.lower()}|{category}|{TEMPLATE_VERSION}".encode()).hexdigest()[:20] if email else ""
    queue.append({
        "发送状态": status,
        "品类": CATEGORY_NAMES[category],
        "语言": LANGUAGE_NAMES[lang],
        "分数": score,
        "企业/页面": raw_name,
        "收件邮箱": email,
        "邮件主题": subject,
        "邮件正文": body,
        "官网": website,
        "电话/WhatsApp": phone,
        "来源行号": row_indices[idx],
        "去重键": dedup_key,
        "发送时间": "",
        "错误/备注": error,
        "_category": category,
        "_lang": lang,
        "_source_page": source_page,
    })

fields = ["发送状态", "品类", "语言", "分数", "企业/页面", "收件邮箱", "邮件主题", "邮件正文", "官网", "电话/WhatsApp", "来源行号", "去重键", "发送时间", "错误/备注"]
with (OUT / "开发信发送队列.csv").open("w", encoding="utf-8-sig", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(queue)

queue_sheet = {
    "name": "开发信发送队列",
    "start_cell": "A1",
    "mode": "overwrite",
    "allow_overwrite": True,
    "columns": fields,
    "dtypes": {k: "object" for k in fields} | {"分数": "int64", "来源行号": "int64"},
    "formats": {"分数": "0", "来源行号": "0"},
    "data": [[r[k] for k in fields] for r in queue],
}

template_fields = ["品类", "目标客户", "英文主题", "英文正文", "个性化变量"]
targets = {
    "home_textile": "床品进口商、批发商、自有品牌渠道商",
    "hotel_linen": "布草租赁、工业洗衣、酒店用品分销商",
    "window_film": "汽车膜/建筑膜分销商及专业施工渠道",
    "industrial_boiler": "锅炉经销商、机电工程商、项目采购方",
}
template_rows = []
markdown = ["# 四品类多语言开发信", "", f"模板版本：{TEMPLATE_VERSION}", "", "所有邮件均不包含未经确认的公司资质、产能或证书声明。首次发送前必须填写真实发件资料。", ""]
for category, cn in CATEGORY_NAMES.items():
    subject, body = render_email(category, "en", "{company}", config)
    template_rows.append([cn, targets[category], subject, body, "{company}；发件人；公司名；官网；WhatsApp"])
    markdown.extend([f"## {cn}", "", f"目标客户：{targets[category]}", ""])
    for lang, lang_cn in LANGUAGE_NAMES.items():
        s, b = render_email(category, lang, "{company}", config)
        markdown.extend([f"### {lang_cn}", "", f"主题：{s}", "", "```text", b, "```", ""])
template_sheet = {"name": "开发信模板", "start_cell": "A1", "mode": "overwrite", "allow_overwrite": True, "columns": template_fields, "dtypes": {k: "object" for k in template_fields}, "data": template_rows}
(ROOT / "mail_sheets_payload.json").write_text(json.dumps({"sheets": [queue_sheet, template_sheet]}, ensure_ascii=False), encoding="utf-8")
(OUT / "开发信模板_六语种.md").write_text("\n".join(markdown), encoding="utf-8")
(ROOT / "mail_queue.json").write_text(json.dumps(queue, ensure_ascii=False, indent=2), encoding="utf-8")

last_queue = len(queue) + 1
styles = {"styles": [
    {"name": "开发信发送队列", "freeze": {"rows": 1, "cols": 0},
     "cell_styles": [
         {"range": f"A1:N{last_queue}", "font_family": "Calibri", "font_size": 10, "vertical_alignment": "middle", "word_wrap": "auto-wrap"},
         {"range": "A1:N1", "font_weight": "bold", "font_color": "#FFFFFF", "background_color": "#036356", "horizontal_alignment": "center", "border_styles": {"bottom": {"style": "solid", "weight": "medium", "color": "#036356"}}},
         {"range": f"A2:N{last_queue}", "border_styles": {"bottom": {"style": "solid", "weight": "thin", "color": "#D9E2E1"}}},
         {"range": f"A2:D{last_queue}", "horizontal_alignment": "center"},
         {"range": f"D2:D{last_queue}", "horizontal_alignment": "right", "number_format": "0"},
         {"range": f"K2:K{last_queue}", "horizontal_alignment": "right", "number_format": "0"},
     ],
     "col_sizes": [{"range": "A", "size": 120}, {"range": "B", "size": 130}, {"range": "C", "size": 85}, {"range": "D", "size": 70}, {"range": "E", "size": 250}, {"range": "F", "size": 220}, {"range": "G", "size": 270}, {"range": "H", "size": 580}, {"range": "I", "size": 230}, {"range": "J", "size": 170}, {"range": "K", "size": 90}, {"range": "L", "size": 210}, {"range": "M", "size": 160}, {"range": "N", "size": 280}],
     "row_sizes": [{"range": "1", "size": 34}, {"range": f"2:{last_queue}", "size": 96}]},
    {"name": "开发信模板", "freeze": {"rows": 1, "cols": 0},
     "cell_styles": [
         {"range": "A1:E5", "font_family": "Calibri", "font_size": 10, "vertical_alignment": "middle", "word_wrap": "auto-wrap"},
         {"range": "A1:E1", "font_weight": "bold", "font_color": "#FFFFFF", "background_color": "#036356", "horizontal_alignment": "center"},
         {"range": "A2:E5", "border_styles": {"bottom": {"style": "solid", "weight": "thin", "color": "#D9E2E1"}}},
     ],
     "col_sizes": [{"range": "A", "size": 150}, {"range": "B", "size": 280}, {"range": "C", "size": 280}, {"range": "D", "size": 620}, {"range": "E", "size": 240}],
     "row_sizes": [{"range": "1", "size": 34}, {"range": "2:5", "size": 170}]}
]}
(ROOT / "mail_styles_payload.json").write_text(json.dumps(styles, ensure_ascii=False), encoding="utf-8")
summary = {
    "total": len(queue),
    "with_email": sum(bool(r["收件邮箱"]) for r in queue),
    "pending_identity": sum(r["发送状态"] == "待补发件资料" for r in queue),
    "ready": sum(r["发送状态"] == "待发送" for r in queue),
    "review": sum(r["发送状态"] == "人工复核" for r in queue),
    "by_category": {cn: sum(r["品类"] == cn for r in queue) for cn in CATEGORY_NAMES.values()},
}
(ROOT / "mail_build_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(summary, ensure_ascii=False, indent=2))
