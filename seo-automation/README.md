# Meridian 独立站 SEO 自动化系统（本地、零成本）

> 目标：在不买服务、不碰灰帽的前提下，把可固化的站内检查与内容起草做成每日自动流程；
> 发布、外链、报价与认证口径仍由人工把关。站点：https://meridianlinens.com/

## 一、这套系统每天自动做什么

| 环节 | 脚本 | 自动/人工 | 产出 |
| --- | --- | --- | --- |
| 站点健康巡检 | `seo_health.py` | 自动 | 遍历 dist-site 全部业务页查 title/description/canonical/OG/JSON-LD/图片 alt/h1 唯一/GA 埋点/禁用口径；线上解析 sitemap 全 URL 逐一返回 200；报告落 `logs/` |
| 指南草稿起草 | `draft_journal.py` | 自动起草候选素材 | 长尾词指南 Markdown 草稿存 `drafts/`，带 `[待核对]` 占位与发布前清单 |
| 成文发布闭环 | `publish_articles.py` | 自动，**合规闸口兜底** | 读 `articles/*.json` 成文 → 闸口扫描价格/工厂身份/认证宣称/性能承诺/占位符 → 通过则生成静态页、更新 journal 索引与 sitemap、同步 v2 与 dist-site；命中闸口标 `blocked` 不上站 |
| 定时调度 | `scheduler.py` + `startup-seo.vbs` | 自动 | 每天 09:00 依次触发巡检 → 草稿 → 发布；当天只跑一次，锁文件防重复启动 |

- 手动跑一次：双击 `seo_daily.bat`（或在本目录执行 `python seo_health.py`、`python draft_journal.py`、`python publish_articles.py`）。
- 发布脚本默认只生成本地文件；加 `--deploy` 才调 `wrangler deploy` 上传 CF Worker。
- 闸口规则见 `publish_articles.py` 内 `BLOCK_RULES`/`WARN_RULES`；自动稿只写行业通用知识，规格克重/纱支/价格/认证/交期不写死，统一 per formal quote 口径。
- 定时入口：HKCU 启动项 `Meridian-SEO-Daily` → `startup-seo.vbs` → `pythonw scheduler.py`。
- 日志：`logs/daily.log`（调度流水）、`logs/health-latest.md`（最新体检）、`logs/scheduler.log`（调度器）、`logs/alert-*.md`（仅出错误时）。

## 二、文件清单

```
seo-automation/
├── config.json          # 站点 URL、本地目录、巡检阈值、每轮草稿数
├── keywords.json        # 长尾词队列与状态机 draft→drafted→published/skip
├── lead-keyword-candidates.json  # radar.db 线索反推的场景/市场优先级（可由本地 radar.db 重算）
├── seo_health.py        # 健康巡检（本地静态检查 + 线上可达性）
├── draft_journal.py     # 按队列起草指南草稿候选素材，不联网、不编造数值
├── publish_articles.py  # 成文发布闭环：闸口扫描 → 静态页 → 索引/sitemap → 同步部署包
├── articles/            # 成文文章 JSON（slug/title/desc/kw/sections/faq/status）
├── scheduler.py         # 轻量常驻调度器，每天定点触发，锁文件防重入
├── seo_daily.bat        # 手动一次性执行入口
├── startup-seo.vbs      # 开机静默拉起 scheduler.py
├── logs/                # 巡检报告、调度流水、告警
├── drafts/              # 指南草稿候选素材（待成文后入 articles/）
└── alerts/              # 巡检错误告警
```

## 三、关键词队列状态机

`keywords.json` 每条词：`draft`（待起草）→ `drafted`（草稿已生成待核对）→ `published`（已上站）/ `skip`（暂不做）。
- 每轮最多起草 `config.json → draft.max_per_run`（当前 2）篇，避免一次性堆太多待核对稿。
- 草稿核对无误并上站后，把对应条目改为 `published`；暂不做的标 `skip`。

## 四、能自动 / 不能自动（边界）

### 可自动
- 站内可达性、死链与资源在位检查；meta/结构化数据/图片 alt 完整性巡检。
- 按长尾词起草指南骨架与待核对清单；成文通过闸口后自动上站、更新索引与 sitemap。
- 到点触发、留痕、异常告警。

### 不能自动 / 不建议做（违规或高风险）
- 自动发外链、批量注册目录、刷排名/点击、伪造评价；Reddit/社区不机器人批量发帖。
- 闸口未放行的内容不上站：规格克重/纱支/件重/价格/认证/交期等未核实口径，命中即标 blocked。
- 关键词堆砌、隐藏文本、桥页；未取证的认证（OEKO-TEX/BSCI/RDS）与性能（防水/抗菌/防螨）宣称。

## 五、搜索/访客统计现状

- **GA4**：已接入，测量 ID `G-ZGZ89KDD98`；业务页均已埋点，巡检脚本校验每页埋点在位。询盘事件 `generate_lead` 待首报后在 GA4 事件页星标为关键事件。
- **GSC**：网域资源 `sc-domain:meridianlinens.com` 已验证，sitemap 已提交；核心落地页已通过“请求编入索引”进入优先抓取队列，其余页面由 sitemap 自动抓取。在 Search Console 查看搜索查询、展示/点击与收录页面。
- **查看入口**：GA4 `analytics.google.com` → 实时 / 获取流量报告；GSC `search.google.com/search-console` → 效果。本地巡检报告见 `logs/health-latest.md`。
- 后续可在 `scheduler.py` 的 `run_step` 后追加定时拉取 GSC/GA4 周报步骤，不影响现有巡检与草稿流程。

## 六、停止 / 卸载自启

1. 结束调度器进程（任务管理器结束 `pythonw.exe` 中跑 `scheduler.py` 的进程），删除 `logs/scheduler.lock`。
2. 删除注册表启动项：`HKCU\Software\Microsoft\Windows\CurrentVersion\Run` → `Meridian-SEO-Daily`。

## 七、当前已知巡检警告（非错误）

- 巡检仅剩 `img-count` 信息项：纯文案/组件页本就无产品图，0 图属正常。
- 图片文件名偏通用；alt 已描述内容，后续可改关键词文件名以增强图片 SEO。
- 各页 title 30–70、description 70–170、h1 唯一、canonical/OG/JSON-LD/alt 均在位；hotels/bandb/apartments 已静态化，爬虫无需执行 JS 即可见 h1/正文/主图。
