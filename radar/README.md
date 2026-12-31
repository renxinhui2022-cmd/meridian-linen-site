# 采购意向雷达（多源 + 买家联系方式）

7×24 监控「真实的采购需求」，**每条线索都尽量带上买方联系人、邮箱、电话**，出现高分新线索就弹 Windows 系统通知。零成本、零注册、不需要 API Key。

配置已按你的四条线做好：**家纺床上用品 / 酒店布草 / 玻璃膜 / 工业锅炉**。

## 最新自动化（2026-12-10）

日常操作只看 `使用说明.md`。当前已安装本地 Chrome 插件「采购雷达 · 自动找渠道买家」：

- 每 3 分钟后台执行一组 Google 搜索，32 组关键词、6 种语言循环；搜索标签页自动关闭。
- 结果只发送到 `127.0.0.1:8777`，经产品词 + 渠道词双重匹配、平台/文章/协会过滤后写入 `radar.db`。
- 后台补抓公开邮箱、电话与 WhatsApp；中国同行、+86 联系方式、OEM 候选加风险标记并降分。
- 遇验证码自动暂停 60 分钟；本地结果暂存、失败重试；重启后补抓未完成联系方式。
- 已加入 Windows 用户启动项，主程序带防重复启动；Chrome 与代理需保持运行。

**渠道候选不等于正在采购。** 真正带时间性的采购需求仍以 Reddit 求购帖和正式招标公告为准。

---

## 数据从哪来

| 来源 | 状态 | 抓到什么 | 联系方式 |
|---|---|---|---|
| **欧盟 TED 招标库** | 启用，主力 | 欧盟 27 国 + 英国/挪威等，医院、监狱、市政、学校、供热公司正在采购 | 公告官方 XML 里带联系人姓名、邮箱、电话、机构、城市 |
| **Reddit** | 启用 | 卖家、酒店、贴膜店、装修商公开找供应商 | 无（帖子里有就自动识别） |
| **英国 Find a Tender** | 代码已接，默认关闭 | 英国公共采购公告 | API 里带买方联系人 + 邮箱 + 电话 |
| **OpenStreetMap 商家名录** | 启用（独立脚本 `osm_buyers.py`） | 全球酒店、汽修/贴膜店等真实门店，含官网 | 抓门店官网 + Impressum 页，提取邮箱/电话/WhatsApp |
| **托盘级买家（`pallet_buyers.py`）** | 启用，**主力** | 布草租赁/工业洗衣、汽车膜批发商、酒店用品批发商 | 官网 + Impressum 抓邮箱电话 |

### 起订量是一托盘时，客户是谁（核心结论）

一托盘的量：汽车膜 40–60 卷（货值 2400–9000 美元）；布草约 250 套（货值 6000–11000 美元）。

| 客户 | 一年吃几个托盘 | 是否匹配起订量 |
|---|---|---|
| 单家贴膜店 | 0.2–0.5 | 差 20–50 倍 |
| 单家酒店（40 间房） | 0.1–0.2 | 差 5–10 倍 |
| **布草租赁 / 工业洗衣** | **30–100** | 匹配 |
| **汽车膜 / 车衣批发商** | **20–70** | 匹配 |
| **酒店用品批发商** | **20–60** | 匹配 |

所以名单分三级：A 级（常年吃托盘，重点开发）、B 级（项目制，翻新时一次 2–4 托盘）、C 级（单店，只作区域密度证据，用来说服批发商）。
早期抓的 1266 条单店/单酒店已全部降级为 C 级。

### 代理（重要）

`config.json` 里的 `"proxy": "http://127.0.0.1:7890"` 让全部请求走本机 Clash。走代理后 **Google、Bing、DuckDuckGo、Overpass、TED 全部可达**；不需要就改成空字符串。

### 搜索引擎实测（2026-12-10）

- `www.google.com/search` → 纯 JS 渲染，返回 `enablejs` 页，脚本取不到结果（浏览器能开）
- `bing.com/search` → 返回的是跳转壳，结果 URL 全是 `bing.com/ck/a`，解析不出真实域名
- `lite.duckduckgo.com` → **可用**，返回真实域名；但对同 IP 有频次限制，约 10 次后空结果，需冷却 20 秒以上
- Brave 429、Mojeek 403、Startpage 无结果、SearXNG 公共实例几乎全部 429

结论：批量发现批发商用 DDG（已加缓存 + 20 秒节流），要谷歌级别的精度只能走浏览器。

英国源默认关闭的原因（实测）：单次请求要拉 1MB+，耗时 1–2 分钟，12 小时窗口对你的品类 0 命中。要用就把 `config.json` 里 `uk.enabled` 改成 `true`。

### 地图名录（OSM）怎么用

谷歌地图在本机是通的不了（`www.google.com` 和 `maps.googleapis.com` 均 WinError 10054 连接重置），官方 Places API 又要 key 又收费。替代品是 OpenStreetMap 的 Overpass 接口，零注册、免费、可批量：

```powershell
cd C:\Users\Administrator\Doubao\chats\2026-12-09\new-chat\reddit-buyer-radar
python osm_buyers.py          # 每国每类最多 400 家（默认）
python osm_buyers.py 1200     # 放大到 1200 家
```

- 可用镜像：`overpass.osm.ch`（1–4 秒）；`overpass-api.de` 常 502、`kumi.systems` SSL 握手失败，脚本会自动降级轮换
- 覆盖 12 国（德/法/荷/比/奥/瑞士/西/意/波/英/瑞典/丹麦）× 2 类（酒店、汽修贴膜店）
- 抓取逻辑：先取带 `website` 标签的门店 → 依次访问 `/`、`/contact`、`/kontakt`、`/impressum`、`/imprint`（德奥瑞士法定 Impressum 必写邮箱，命中率最高）→ 正则提邮箱、`tel:` 链接提电话、`wa.me` 链接提 WhatsApp 号
- 实测德国 30 家酒店：**21 家挖到邮箱（70%）**，多数带电话
- 结果直接进同一个 `radar.db`，看板里来源筛选「地图名录(OSM)」

### 俄语区 / 中亚模块（`cis_buyers.py`）

```powershell
python cis_buyers.py          # 每国每类最多 200 家
python cis_buyers.py 600      # 放大
```

- 覆盖：俄罗斯、哈萨克斯坦、乌兹别克斯坦、白俄罗斯、吉尔吉斯斯坦、格鲁吉亚、亚美尼亚、阿塞拜疆
- 三类买家：酒店（布草）、汽修贴膜店（玻璃膜）、工厂车间 `man_made=works`（工业锅炉）
- 俄罗斯横跨 180 度经线，改用 `area["ISO3166-1"="RU"]` 查询，不用 bbox
- **镜像真相**：`overpass.osm.ch` 只有中欧数据（波兰、英国、瑞典、丹麦、哈萨克、俄罗斯全返回 0）；全球数据必须走 `overpass-api.de`，该服务器经常「排队满 502」，脚本做了 4 次指数退避（6→12→24→45 秒），实测单次查询 60–100 秒但稳定成功
- 俄企官网邮箱多在 `/kontakty`、`/контакты` 页，已加入抓取路径
- 实测俄罗斯酒店 80 家 → **54 家挖到邮箱（68%）**，多为 `@yandex.ru` / `@mail.ru` 企业邮箱，附带 +7 电话

### 锅炉品类的市场结构（UN Comtrade 2024，中国出口）

| 品类 | 第一大市场 | 说明 |
|---|---|---|
| HS8403 供暖锅炉（民宅/楼宇） | **俄罗斯 8380 万美元，占中国该品类出口 26%** | 加哈萨克 2280 万、乌兹别克 2100 万、白俄 810 万，四国合计 42% |
| HS8402 工业蒸汽锅炉 | **印尼 1.54 亿美元**，越南 4620 万 | 俄罗斯仅 2000 万，工业蒸汽的主战场在东南亚 |

俄罗斯市场总进口约 2.78 亿美元：欧盟 9940 万、中国 7660 万、韩国 5340 万、土耳其 2920 万、哈萨克 1890 万——欧盟份额在退，中国货已占约 28%。

**C 端功率天花板**：俄罗斯 СП 402.1325800.2018 第 5.19 条——≤50 kW 可装厨房/走廊；>50 kW 必须独立房间且该房间锅炉总功率 ≤100 kW；>100 kW 转 СП 281（上限 360 kW），再往上进入工业锅炉房并受工业安全监管。所以民宅端合法上限就是 100 kW，100 kW 以上全是项目制。

---

## 联系方式是怎么挖出来的

以欧盟招标为例，每条公告都有一个官方 XML（`https://ted.europa.eu/en/notice/{公告号}/xml`），里面除了正文还有买方组织、联系人、邮箱、电话、城市。程序做三件事：

1. 遍历 XML 里所有 `efac:Company` 节点，取 `cac:Contact` 下的 `cbc:Name` / `cbc:ElectronicMail` / `cbc:Telephone` / `cbc:WebsiteURI`
2. **剔除不是买家的联系人**：申诉机构（波兰 Krajowa Izba Odwoławcza、德国 Vergabekammer）、发布平台（mercell、eu-supply、eSender）——这些抓了没用
3. 用组织名和招标方名字做相似度匹配，挑最像的那个

实测 10 条线索 **10 条都挖到了邮箱 + 电话**，部分带具体经办人：

```
86 分 爱尔兰监狱管理局      cputenders@irishprisons.ie      +353 433335100
75 分 爱沙尼亚国家房地产    ELIKA MUINAST / info@rkas.ee    +372 57877298
65 分 罗马尼亚监狱采购局    Mihaela Bițu / achizitii.bagr@anp.gov.ro  +40 214570155
65 分 保加利亚瓦尔纳市      Адриана Любенова / op@varna.bg  +359 52820838
65 分 法国 DALKIA          sabine.tuery@dalkia.fr          +33 582082402
```

看板上：邮箱点了直接开邮件客户端，电话点了直接拨，还有一键「复制」，便利贴一样贴到 CRM 或 WhatsApp 里。

---

## 数据怎么对接你自己的系统

线索全部落在 SQLite：`data\radar.db`，表 `leads`。任何语言、任何 BI 工具都能直接连。

| 字段 | 含义 |
|---|---|
| `id` | `ted:810048-2026` / `uk:...` / Reddit 帖子 id |
| `score` | 0–100 意向分 |
| `source` | `ted` / `uk` / `reddit` |
| `subreddit` | 招标=国家；Reddit=板块 |
| `author` | 招标=买方机构；Reddit=发帖人 |
| `org` | 联系人所属组织全称 |
| `person` | 经办人姓名 |
| `email` / `phone` / `website` | 联系方式 |
| `title` / `body` | 标题 / 买方·地点·CPV·截止 |
| `url` | 原文链接（招标详情页） |
| `hits` / `neg` | 命中原因 / 扣分原因 |
| `created` | 发布/发帖时间戳 |
| `first_seen` | 入库时间戳 |
| `notified` | 是否已推送过 |

三种取数方式：

- **直接读库**：`sqlite3 data/radar.db "SELECT * FROM leads WHERE email<>''"`
- **HTTP 接口**：`GET http://127.0.0.1:8777/api/leads` 返回 JSON（含 stats）
- **导出表格**：看板右上角「导出 CSV」，或直接 `GET /api/export.csv`，带 BOM，Excel 双击不乱码

CSV 列：分数、来源、国家/板块、买方、联系人、邮箱、电话、官网、标题、详情、链接、发布时间。

---

## 关于「全球平台的采购信息」（实测结论）

你点名的和市面上主要的批发/采购平台，我逐个试了：

| 平台 | 结果 | 原因 |
|---|---|---|
| 中国制造网 made-in-china.com | 可访问，**无公开买家需求** | 它是供应商展示站，采购需求不发在公开页 |
| 阿里巴巴 RFQ（sourcing.alibaba.com） | 打不开列表 | 登录墙，必须账号 + 付费会员才能看询盘 |
| GlobalSources | 空壳页 | JS 渲染 + 登录 |
| TradeIndia | 202 空响应 | JS 反爬挑战 |
| EC21 / TradeKey / Kompass | 403 | 反爬封禁 |
| Aleaxandria/ExportersIndia | 404 / 410 | 已下架 |
| UNGM（联合国采购） | 页面能开，接口 401 | 数据走授权 API |
| SAM.gov（美国政府） | 超时 | 网络不可达，且需注册 API key |
| AusTender（澳洲） | 403 | 封禁 |
| **TED（欧盟）** | **可用，含联系人** | 官方开放数据，鼓励二次利用 |
| 英国 Find a Tender | 可用，含联系人 | 官方 OCDS 接口，但慢且命中低 |
| Google 搜索（google.com/search） | 连不上 | 直连被强制重置；Bing 被地理劫持（搜 `hotel bed linen supplier` 只返回北京酒店预订）；DuckDuckGo/Brave/Startpage/Searx 全部超时；Yandex 出人机验证；Mojeek 能连但索引太小 |
| Google 地图 / Places API | 连不上 / 要钱 | `google.com/maps` 与 `maps.googleapis.com` 均 WinError 10054；官方 API 需 key + 按量付费 |
| Facebook / Instagram 采购帖 | 不建议 | Meta 条款禁止未授权自动化采集，登录墙 + 频率封号；技术上只能做「已授权的自家页面」 |
| 跨境搜「一键抓 FB/IG 采购信息」 | 页面无依据 | 抓取 `dqxx.com.cn/products/trade-data` 全文 311KB：`Facebook`/`Instagram` 出现 **0 次**；「社媒」仅 2 次且属于「社媒运营」服务分类；「实时」仅 2 次且是手机号输入框的 JS 校验。它卖的是海关贸易数据 + 代运营服务，不含社媒实时抓取 |
| **OpenStreetMap Overpass** | **可用，含邮箱/电话** | 零注册、免费、开放数据许可；`overpass.osm.ch` 镜像 1–4 秒 |

**结论**：B2B 批发平台的询盘本质是「付费会员才能看的私有数据」，没有一条能免费公开抓。真正能免费、合规、批量拿到「谁要买、买什么、找谁」的，是**政府/公共采购的开源数据**——这类买家是医院、监狱、学校、市政、供热公司，单笔金额大、有预算、有截止日、有经办人邮箱。

所以现在这套是：**TED 做量，Reddit 补小单散单**。

---

## 配置：按品类调

**`ted.keywords`**（英文，越具体越好，现在是 14 个）

- 布草/家纺：`bed linen` `bedding` `duvet` `pillow` `bath towel` `mattress` `hotel linen` `textile`
- 锅炉：`boiler` `steam boiler` `industrial boiler`
- 玻璃膜：`window film` `solar control film` `window tinting`

**`subreddits`**（14 个）：Alibaba、smallbusiness、ecommerce、AmazonFBA、FulfillmentByAmazon、dropship、hotels、Housekeeping、laundry、WindowTint、HVAC、Plumbing、Construction、logistics

**`niche_terms`**（30 个品类词）+ `require_niche: true`：Reddit 帖子不出现任何品类词的，直接不进列表。

```
interval_minutes     15     多久扫一次
initial_days         45     首次回溯天数
min_score            45     低于此分不进列表
notify_min_score     60     高于此分弹通知
enrich_max           12     每轮最多抓几条联系方式（每条 1 个请求）
backfill_per_scan    4      每轮给老线索补几条联系方式
```

---

## 打分规则

**招标线索**：基准 45 分 → 标题命中品类 +18 / 仅正文 +10（不命中直接丢）→ 有「供货/采购/框架协议」+8 → 机构买家 +10 → 有数量 +5 → 3 天内发布 +14 → 截止 21 天内 +8。
减分：设备维修保养 −32（你卖新锅炉，不接维修）、园艺花卉 −45（`bedding plants` 是花坛植物）、咨询 −30、洗涤服务 −26、租赁 −22。**截止日已过 → 直接丢弃。**

**Reddit 线索**：必须有硬求购短语（`looking for a supplier` / `need a quote` / `MOQ`）、必须第一人称买家口吻、卖家口吻压到 36 分以下、标题指纹去重。

---

## 实测数据（2026-12-09）

- 单轮扫描：14 板块帖 + 14 个招标关键词 ≈ **68 秒**
- 45 天窗口：**10 条招标线索，10 条都有邮箱+电话**
- 命中样例：爱尔兰监狱管理局床垫/羽绒被/枕头供货（86 分）、爱沙尼亚国家房地产公司宿舍床品（75 分）、罗马尼亚监狱系统床单枕套（65 分）、捷克 Turnov 市学校锅炉房改造（65 分）、立陶宛为乌克兰切尔尼戈夫采购移动锅炉房（65 分）、法国 DALKIA 区域供热锅炉（65 分）

**玻璃膜在招标库里 45 天 0 条**——公共采购几乎不单独买膜。这块的客户是贴膜店、车行、幕墙公司，建议单独做经销商名单，不要指望招标源。

---

## 文件说明

```
启动雷达.bat / 停止雷达.bat / 安装开机自启.bat / 卸载开机自启.bat
monitor.py     主程序（三源引擎 + 联系方式抽取 + 网页看板 + CSV 导出）
osm_buyers.py  地图名录采集器（OSM 门店 → 官网抓邮箱/电话/WhatsApp）
config.json    配置
notify.ps1     Windows 系统通知
data\radar.db  全部线索（SQLite）
data\radar.log 运行日志
```

---

## 合规

- 只读公开数据：Reddit 帖子、欧盟官方招标公告、英国官方招标 API、OpenStreetMap 公开店铺资料，以及这些店铺自己的官网联系页
- 不登录、不破解、不绕付费墙、不群发
- 邮件请一封一封手写：招标的经办人每天收几十封群发模板，能被回的是那些读过他公告、能对上具体条款的