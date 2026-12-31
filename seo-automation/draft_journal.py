# -*- coding: utf-8 -*-
"""
按长尾词队列起草 Fabirc Guide 指南草稿（Markdown）。
边界：只生成骨架与待核对占位，不联网、不编造规格/克重/价格/认证/交期；
草稿存本地 drafts/，人工核对后再上站，脚本不自动发布。
状态：draft -> drafted（草稿已生成）。
"""
import json
import re
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = json.loads((BASE / "config.json").read_text(encoding="utf-8"))
KW_FILE = BASE / CFG["draft"]["keywords_file"]
DRAFTS = BASE / CFG["draft"]["drafts_dir"]
DRAFTS.mkdir(exist_ok=True)
MAX_PER_RUN = CFG["draft"]["max_per_run"]

data = json.loads(KW_FILE.read_text(encoding="utf-8"))
kws = [k for k in data["keywords"] if k["status"] == "draft"]
kws = kws[:MAX_PER_RUN]

if not kws:
    print(json.dumps({"drafted": 0, "msg": "无待起草草稿"}, ensure_ascii=False))
    raise SystemExit(0)

TPL = """# {title}

> **未核对草稿 — 禁止直接上线。** 所有规格、克重、尺寸、价格、认证、交期与起订量均须供货核对后再发布；带 [待核对] 的条目不得保留到线上版本。

**Target keyword:** {kw}
**Group:** {group}
**Audit:** 生成于 {stamp}，状态：drafted（待人工核对）

## 1. Why this matters to a hospitality buyer

[intro: 2–3 句说明该主题对精品酒店 / B&B / 服务式公寓采购的实际意义，避免空泛口号。]

## 2. What to specify before you ask for a quote

- [待核对] Item range and construction (yarn count, weave, fibre blend) — confirm with supply.
- [待核对] Finished piece dimensions and any mattress/pillow depth to fit.
- [待核对] Weight / GSM and loop density where relevant.
- [待核对] Colourway, embroidery or crest placement, thread colour.
- [待核对] Par level and repeat-order plan.

## 3. How the options compare

| Option | Best fit | Trade-off | [待核对] spec |
| --- | --- | --- | --- |
| [待核对] Construction A | [待核对] | [待核对] | [待核对] |
| [待核对] Construction B | [待核对] | [待核对] | [待核对] |

## 4. Sourcing and trade terms

- Minimum order: 100 pieces per spec (final terms confirmed on the formal quote).
- Samples: colour swatch vs finished sample; sample cost and courier quoted per style.
- Freight: consolidated sea / air; rate and minimum charge confirmed in the formal quote.
- Payment and Incoterms: written into the quote per shipment.
- [待核对] Lead time for this category.

## 5. FAQ

**Q: [待核对] 客户最常问的问题？**
A: [待核对] 答复，数值与口径以正式报价为准。

**Q: [待核对] 起订量能否混批？**
A: [待核对] 以正式报价为准。

## 6. Internal links to add after fact-check

- Collections: `#/collections`
- Trade programme: `#/trade`
- Room builder: `#/builder`
- Related guide: [待核对] 关联已发布的面料/采购指南。

## 7. 发布前核对清单（中文）

- [ ] 规格、纱支、织物、纤维比例与供货一致，无未核实数值。
- [ ] 克重 / 尺寸 / 件重区间有来源，删除 [待核对] 占位。
- [ ] 未宣称未取证的认证（OEKO-TEX/BSCI/RDS 等）与性能（防水/抗菌/防螨）。
- [ ] 价格、样品费、交期、账期均与供货一致，未写死未核实承诺。
- [ ] 图片有版权与可用素材授权；alt 描述与内容一致。
- [ ] 内链指向现存路由；标题、描述含目标关键词且不堆砌。
"""

drafted = []
for k in kws:
    slug = re.sub(r"[^a-z0-9]+", "-", k["kw"].lower()).strip("-")[:60]
    title = k["topic"]
    body = TPL.format(
        title=title,
        kw=k["kw"],
        group=k["group"],
        stamp=datetime.now().strftime("%Y-%m-%d %H:%M"),
    )
    out = DRAFTS / f"{k['id']}.md"
    out.write_text(body, encoding="utf-8")
    k["status"] = "drafted"
    drafted.append(k["id"])

KW_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"drafted": len(drafted), "ids": drafted}, ensure_ascii=False))
