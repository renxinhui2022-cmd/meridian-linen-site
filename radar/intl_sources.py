#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全球采购情报源（全部免密钥、免注册，标准库实现）

三路接入，互相补位：

  1) World Bank 采购公告 API —— 世行贷款项目在亚非拉的「Invitation for Bids」，
     带买方国别、项目名、公告类型。这是真正正在招标的机构买家。
  2) Google News RSS —— 全球新闻搜索，按语种/国家分区抓「扩张信号」：
     新酒店开业、洗衣厂投产、锅炉改造、窗膜厂扩产。新闻里点名的公司=未来 3-12 个月的采购方。
  3) Bing News RSS —— 备用通道，Google 抽风时兜底。

跑不通的方向已在实践中排除：AusTender 的 OCDS 只有合同授予、没有招标标题；
GDELT 免费接口对长查询常返回空；LinkedIn / Facebook / X 均需登录或付费。

任何一路失败都只影响自己，不影响其它源。
"""

import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

WB_API = "https://search.worldbank.org/api/v2/procnotices"
PROZORRO_API = "https://public.api.openprocurement.org/api/2.5/tenders"
MRGOVIL_BASE = "https://mr.gov.il/ilgstorefront/en"
MRGOVIL_SITE = "https://mr.gov.il"
GNEWS = "https://news.google.com/rss/search"
BNEWS = "https://www.bing.com/news/search"

# 国内直连 Google 新闻会 URLError，需要走本机代理（config.json 的 proxy 字段）
PROXY = None


def set_proxy(url):
    """由 monitor 从 config.json 注入，例如 http://127.0.0.1:7890。"""
    global PROXY
    PROXY = (url or "").strip() or None

# 只保留「还在招」的公告类型；Contract Award 是已经定标，等于废纸
WB_KEEP = (
    "invitation for bids", "request for expression of interest",
    "general procurement notice", "invitation for prequalification",
    "request for proposals", "specific procurement notice",
)


def _get(url, timeout=25, retries=3):
    last = None
    opener = None
    if PROXY:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))
    for i in range(retries):
        req = urllib.request.Request(url, headers={
            "User-Agent": UA,
            "Accept": "application/json, application/rss+xml, application/xml, text/xml, */*",
            "Accept-Language": "en-US,en;q=0.9",
        })
        try:
            if opener is not None:
                with opener.open(req, timeout=timeout) as r:
                    return r.read().decode("utf-8", "replace")
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            last = "HTTP %s" % e.code
            if e.code in (400, 403, 404):
                return None
            time.sleep(1.5 * (i + 1))
        except Exception as e:  # noqa: BLE001
            last = type(e).__name__
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(last or "network error")


def _clean(s, limit=300):
    s = html.unescape(str(s or ""))        # 先解转义，否则 &lt;a&gt; 会还原成真标签
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:limit]


def _rfc822_ts(s):
    try:
        return int(parsedate_to_datetime(str(s)).timestamp())
    except Exception:  # noqa: BLE001
        return 0


# ------------------------------------------------------------------ 世行公告

def worldbank(keywords, days=30, rows=100):
    """世行采购公告：关键词 + 公告类型 双条件，再按日期与正文做硬校验。

    实测：strdate/enddate 参数不生效（返回全库），所以日期在本地过滤；
    qterm 单用会命中无关项目（solar power 也能被 linen 搜到），必须用 notice_text 复核。
    """
    kws = [k for k in (keywords or []) if k]
    if not kws:
        return []
    cutoff = time.time() - days * 86400
    out, seen = [], set()
    for kw in kws:
        for ntype in ("Invitation for Bids", "Request for Quotation"):
            url = "%s?format=json&rows=%d&page=1&qterm=%s&notice_type=%s&fl=%s" % (
                WB_API, rows, urllib.parse.quote(kw), urllib.parse.quote(ntype),
                "id,notice_type,noticedate,project_ctry_name,project_name,notice_lang_name,notice_text",
            )
            try:
                raw = _get(url, timeout=30)
            except Exception:  # noqa: BLE001
                continue
            if not raw:
                continue
            try:
                data = json.loads(raw)
            except Exception:  # noqa: BLE001
                continue
            for n in (data.get("procnotices") or []):
                nid = str(n.get("id") or "")
                if not nid or nid in seen:
                    continue
                country = _clean(n.get("project_ctry_name"), 40) or "—"
                project = _clean(n.get("project_name"), 120)
                notice = _clean(n.get("notice_text"), 700)
                if kw.lower() not in (notice + " " + project).lower():
                    continue
                try:
                    ts = int(datetime.strptime(str(n.get("noticedate") or "")[:11],
                                               "%d-%b-%Y").replace(tzinfo=timezone.utc).timestamp())
                except Exception:  # noqa: BLE001
                    continue
                if ts < cutoff:
                    continue
                seen.add(nid)
                body = "类型：%s\n国别：%s\n项目：%s\n摘要：%s" % (
                    ntype, country, project or "—", notice or "—")
                out.append({
                    "id": "wb:" + nid,
                    "title": ("[%s] %s" % (country, project or _clean(notice, 80) or ntype))[:300],
                    "body": body,
                    "url": "https://projects.worldbank.org/en/projects-operations/procurement-detail/" + nid,
                    "ts": ts,
                    "buyer": country,
                    "country": country,
                    "deadline_ts": 0,
                    "kw": kw,
                    "source": "wb",
                })
    return out


# ------------------------------------------------------------------ 新闻 RSS

_ITEM = re.compile(r"<item>(.*?)</item>", re.S)


def _rss_items(xml, limit=25):
    out = []
    for block in _ITEM.findall(xml or "")[:limit]:
        def pick(tag):
            m = re.search(r"<%s[^>]*>(.*?)</%s>" % (tag, tag), block, re.S)
            if not m:
                return ""
            v = m.group(1)
            m2 = re.search(r"<!\[CDATA\[(.*?)\]\]>", v, re.S)
            return _clean(m2.group(1) if m2 else v, 400)
        title = pick("title")
        link = pick("link")
        if not title or not link:
            continue
        out.append({
            "title": title,
            "link": link,
            "ts": _rfc822_ts(pick("pubDate")),
            "desc": pick("description"),
            "publisher": pick("source"),
        })
    return out


def gnews(query, hl="en-US", gl="US", ceid="US:en", limit=25):
    url = "%s?q=%s&hl=%s&gl=%s&ceid=%s" % (
        GNEWS, urllib.parse.quote(query), hl, gl, ceid)
    xml = _get(url, timeout=25)
    return _rss_items(xml, limit)


def bnews(query, limit=20):
    url = "%s?q=%s&format=RSS" % (BNEWS, urllib.parse.quote_plus(query))
    xml = _get(url, timeout=25)
    return _rss_items(xml, limit)


# ------------------------------------------------------------------ 公司注册库
# 这两路给的是「在营公司名册」：公司名 + 注册地址 + 行业码，没有邮箱。
# 拿到名册后再用域名直猜补官网/邮箱，是补齐「谁是买家」的最干净来源。

CH_API = "https://api.company-information.service.gov.uk/advanced-search/companies"
CH_SITE = "https://find-and-update.company-information.service.gov.uk/company/"
BRREG_API = "https://data.brreg.no/enhetsregisteret/api/enheter"


def _get_auth(url, key, timeout=30, retries=2):
    """Basic 认证 GET（Companies House 的 key 当用户名，密码留空）。"""
    import base64
    last = None
    token = base64.b64encode((str(key) + ":").encode("utf-8")).decode("ascii")
    for i in range(retries):
        req = urllib.request.Request(url, headers={
            "User-Agent": UA, "Authorization": "Basic " + token,
            "Accept": "application/json",
        })
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            last = "HTTP %s" % e.code
            if e.code in (400, 401, 404):
                return None
            time.sleep(1.5 * (i + 1))
        except Exception as e:  # noqa: BLE001
            last = type(e).__name__
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(last or "network error")


def companies_house(key, sic, category="", size=50, start=0, status="active"):
    """英国 Companies House：按 SIC 码拉在营公司（免费 API，需 key）。

    返回的是名录，不含邮箱 —— 邮箱由后续「域名直猜 + 标题校验」补。
    """
    if not key or not sic:
        return []
    qs = urllib.parse.urlencode({
        "sic_codes": sic, "company_status": status,
        "size": max(1, min(int(size), 100)), "start_index": max(0, int(start)),
    })
    try:
        raw = _get_auth(CH_API + "?" + qs, key)
    except Exception:  # noqa: BLE001
        return []
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for it in (data.get("items") or []):
        num = str(it.get("company_number") or "").strip()
        name = _clean(it.get("company_name"), 120)
        if not num or not name:
            continue
        if str(it.get("company_status") or "") != "active":
            continue
        addr = it.get("registered_office_address") or {}
        loc = ", ".join([x for x in (addr.get("address_line_1"), addr.get("locality"),
                                     addr.get("postal_code")) if x])
        sic_list = it.get("sic_codes") or [sic]
        created = str(it.get("date_of_creation") or "")
        try:
            ts = int(datetime.strptime(created, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
        except Exception:  # noqa: BLE001
            ts = 0
        out.append({
            "id": "ch:" + num,
            "title": name,
            "body": "英国在营公司 · SIC %s\n注册地址：%s\n成立：%s" % (
                "/".join(sic_list)[:40], loc or "—", created or "—"),
            "url": CH_SITE + num,
            "ts": ts,
            "buyer": name,
            "country": "United Kingdom",
            "deadline_ts": 0,
            "kw": category or sic,
            "category": category,
            "source": "ch",
        })
    return out


def brreg(naeringskode, category="", size=50, page=0):
    """挪威 Brønnøysund 开放注册库：零密钥、零注册，按 NACE 行业码拉在营公司。"""
    if not naeringskode:
        return []
    qs = urllib.parse.urlencode({"naeringskode": naeringskode,
                                 "size": max(1, min(int(size), 100)),
                                 "page": max(0, int(page))})
    try:
        raw = _get(BRREG_API + "?" + qs, timeout=30)
    except Exception:  # noqa: BLE001
        return []
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for e in ((data.get("_embedded") or {}).get("enheter") or []):
        num = str(e.get("organisasjonsnummer") or "")
        name = _clean(e.get("navn"), 120)
        if not num or not name:
            continue
        if e.get("konkurs") or e.get("underAvvikling"):
            continue
        addr = e.get("forretningsadresse") or {}
        loc = ", ".join([x for x in ((addr.get("adresse") or [""])[0],
                                     addr.get("postnummer"), addr.get("poststed")) if x])
        nk = e.get("naeringskode1") or {}
        site = _clean(e.get("hjemmeside"), 120)
        out.append({
            "id": "brreg:" + num,
            "title": name,
            "body": "挪威在营公司 · %s\n地址：%s\n官网：%s" % (
                _clean(nk.get("beskrivelse"), 60) or naeringskode, loc or "—", site or "—"),
            "url": "https://data.brreg.no/enhetsregisteret/api/enheter/" + num,
            "ts": 0,
            "buyer": name,
            "country": "Norway",
            "deadline_ts": 0,
            "kw": category or naeringskode,
            "category": category,
            "website": ("https://" + site) if site and not site.startswith("http") else site,
            "source": "brreg",
        })
    return out


# ================================================================== 世界采购平台
# 三路新增，全部免密钥、免注册：
#   巴西 PNCP  —— 联邦/州/市电子采购，搜索接口直接返回采购标的、采购机构、投标截止时间
#   哥伦比亚 SECOP II —— 国家开放数据平台，按关键词查在招项目（Socrata SoQL）
#   联合国 UNGM —— 32 个联合国机构的采购公告，HTML 列表，需带防伪令牌 POST
# 三路各自独立：monitor 里分别 try/except，任何一路挂掉只记日志，不影响其它源。

import http.cookiejar
import unicodedata

PNCP_SEARCH = "https://pncp.gov.br/api/search/"
PNCP_SITE = "https://pncp.gov.br"
SECOP_API = "https://www.datos.gov.co/resource/p6dx-8zbt.json"
UNGM_ROOT = "https://www.ungm.org"
ISDB_ROOT = "https://www.isdb.org"
ISDB_TENDERS = ISDB_ROOT + "/project-procurement/tenders"
TNED_API = "https://www.tenderned.nl/papi/tenderned-rs-tns/v2/publicaties"
TNED_SITE = "https://www.tenderned.nl"
BOAMP_API = "https://boamp-datadila.opendatasoft.com/api/records/1.0/search/"


def _fold(s):
    """去重音、转小写：lençol→lencol、sábanas→sabanas，跨语种匹配的底座。"""
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", s).lower().strip()


def _day(s, fmt="%Y-%m-%dT%H:%M:%S"):
    """尽量宽容地解析日期，失败返回 0。"""
    t = str(s or "").strip()
    if not t:
        return 0
    for f in (fmt, "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d",
              "%d-%b-%Y %H:%M", "%d-%b-%Y", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
        try:
            return int(datetime.strptime(t, f).replace(tzinfo=timezone.utc).timestamp())
        except Exception:  # noqa: BLE001
            continue
    try:
        return int(datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp())
    except Exception:  # noqa: BLE001
        return 0


def _session_opener():
    """带 cookie 的 opener（UNGM 的搜索接口要求先取页面令牌）。"""
    cj = http.cookiejar.CookieJar()
    handlers = [urllib.request.HTTPCookieProcessor(cj)]
    if PROXY:
        handlers.append(urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))
    return urllib.request.build_opener(*handlers)


# ------------------------------------------------------------------ 巴西 PNCP

def pncp(keywords, pages=1, days=15, budget=90):
    """巴西 PNCP 电子采购：按葡语关键词搜「edital」，返回正在收标的采购项目。

    搜索接口是模糊匹配（搜 toalha 也会返回家具标），所以本地按关键词做严格复核；
    截止时间取 data_fim_recebimento_propostas，已截止的直接丢弃。
    budget：整源时间预算（秒），超时带着已有结果返回。
    """
    out, seen = [], set()
    now = time.time()
    t0 = now
    cutoff = now - days * 86400
    for kw in [k for k in (keywords or []) if k]:
        if time.time() - t0 > budget:
            break
        fk = _fold(kw)
        for page in range(1, max(1, int(pages)) + 1):
            if time.time() - t0 > budget:
                break
            qs = urllib.parse.urlencode({"q": kw, "tipos_documento": "edital",
                                         "ordenacao": "-data", "pagina": page})
            try:
                raw = _get(PNCP_SEARCH + "?" + qs, timeout=25)
            except Exception:  # noqa: BLE001
                break
            if not raw:
                break
            try:
                data = json.loads(raw)
            except Exception:  # noqa: BLE001
                break
            items = data.get("items") or []
            if not items:
                break
            for it in items:
                key = str(it.get("numero_controle_pncp") or it.get("item_url") or "")
                if not key or key in seen:
                    continue
                desc = _clean(it.get("description"), 700)
                title_raw = _clean(it.get("title"), 160)
                blob = _fold(desc + " " + title_raw)
                if fk not in blob:
                    continue
                # 关键词必须在采购标的的开头出现，避免「餐会服务」这类长清单顺带提到 toalha
                if fk not in _fold(desc[:200]) and fk not in _fold(title_raw):
                    continue
                if it.get("cancelado"):
                    continue
                sit = _clean(it.get("situacao_nome"), 40).lower()
                if any(x in sit for x in ("anulad", "revogad", "suspens")):
                    continue
                pub = _day(it.get("data_publicacao_pncp") or it.get("createdAt"))
                if pub and pub < cutoff:
                    continue
                deadline = _day(it.get("data_fim_recebimento_propostas")
                                or it.get("data_inicio_recebimento_propostas"))
                if deadline and deadline < now:
                    continue
                org = _clean(it.get("orgao_nome"), 120)
                uf = _clean(it.get("uf"), 4)
                city = _clean(it.get("municipio_nome"), 60)
                val = it.get("valor_total_estimado")
                seen.add(key)
                body = "采购标的：%s\n采购机构：%s\n地点：%s %s\n截止投标：%s\n编号：%s" % (
                    desc or "—", org or "—", uf or "—", city or "",
                    (datetime.fromtimestamp(deadline, timezone.utc).strftime("%Y-%m-%d")
                     if deadline else "见公告"),
                    str(it.get("numero_controle_pncp") or "—"))
                if isinstance(val, (int, float)) and val > 0:
                    body += "\n预算：BRL %.0f" % float(val)
                out.append({
                    "id": "pncp:" + str(it.get("numero_controle_pncp") or key),
                    "title": ("[巴西·%s] %s" % (uf or "BR", desc or title_raw))[:300],
                    "body": body,
                    "url": PNCP_SITE + str(it.get("item_url") or ""),
                    "ts": pub or int(now),
                    "buyer": org or title_raw or "—",
                    "country": "Brazil",
                    "deadline_ts": deadline,
                    "kw": kw,
                    "source": "pncp",
                })
    return out


# ------------------------------------------------------------------ 哥伦比亚 SECOP

_SECOP_SASH = re.compile(r"sabana[s]?\s+(de\s+)?(grado|graduacion|graduación)|sash", re.I)
# 「sábana」在西语里还是地名（Alto de Sabanas、Vía Sabanas），也会出现在无关服务里。
_SECOP_NOISE = re.compile(
    r"alto de sabanas|sabanas de grado|mantenimiento de la via|"
    r"prestaci[oó]n de servicios profesionales|administrador de empresas|"
    r"toalla[s]?\s+desechable|sabana[s]?\s+de\s+(grado|graduaci)", re.I)
# 床单/毛巾类必须带住宿或医疗场景词，否则多半是地名或无关服务。
_SECOP_CTX = re.compile(
    r"\bcama[s]?\b|hotel|hospital|lavander|lencer|dormitorio|habitaci|alojamiento", re.I)
# 采购动作词：正文里出现关键词还不够，得是在「买」它，不是在描述护士/司机的职责
_SECOP_BUY = re.compile(
    r"adquisici|compra|suministro|dotaci|provisi|proveer|contrat", re.I)
# 已经完结的流程不再看
_SECOP_DEAD = ("cancelado", "adjudicado", "celebrado", "desierto", "terminado",
               "liquidado", "revocado")


def secop(keywords, days=20, limit=40, budget=100):
    """哥伦比亚 SECOP II：开放数据 SoQL 按关键词查项目描述，本地再复核。

    「sábana」在西语里既是床单也是毕业绶带，必须把绶带类排除掉。
    budget：整源时间预算（秒），超时就带着已抓到的结果返回，
    绝不让一个慢源把整轮扫描拖死。
    """
    out, seen = [], set()
    now = time.time()
    t0 = now
    cutoff = now - days * 86400
    for kw in [k for k in (keywords or []) if k]:
        if time.time() - t0 > budget:
            break
        fk = _fold(kw)
        variants = []
        for v in (kw.lower().strip(), fk):
            if v and v not in variants:
                variants.append(v)
        for v in variants:
            if time.time() - t0 > budget:
                break
            where = ("lower(descripci_n_del_procedimiento) like '%%%s%%'"
                     % v.replace("'", "''"))
            qs = urllib.parse.urlencode({"$limit": max(1, min(int(limit), 100)),
                                         "$order": "fecha_de_publicacion_del DESC",
                                         "$where": where})
            try:
                raw = _get(SECOP_API + "?" + qs, timeout=30)
            except Exception:  # noqa: BLE001
                continue
            if not raw:
                continue
            try:
                items = json.loads(raw)
            except Exception:  # noqa: BLE001
                continue
            for it in items or []:
                pid = str(it.get("id_del_proceso") or "")
                if not pid or pid in seen:
                    continue
                desc = _clean(it.get("descripci_n_del_procedimiento"), 700)
                name = _clean(it.get("nombre_del_procedimiento"), 200)
                plain = desc + " " + name
                blob = _fold(plain)
                name_fold = _fold(name)
                if fk not in blob:
                    continue
                # 关键词只在正文里出现时，要求它同时是「采购标的」且有场景词
                if fk not in name_fold:
                    if not _SECOP_BUY.search(plain):
                        continue
                    if not _SECOP_CTX.search(plain):
                        continue
                if _SECOP_SASH.search(plain) and "cama" not in blob:
                    continue
                if _SECOP_NOISE.search(plain):
                    continue
                if fk in ("sabana", "sabanas", "toalla", "toallas") \
                        and not _SECOP_CTX.search(plain):
                    continue
                estado = _clean(it.get("estado_del_procedimiento"), 30)
                if any(d in estado.lower() for d in _SECOP_DEAD):
                    continue
                pub = _day(it.get("fecha_de_publicacion_del"))
                if pub and pub < cutoff:
                    continue
                deadline = _day(it.get("fecha_de_recepcion_de"))
                if deadline and deadline < now:
                    continue
                ent = _clean(it.get("entidad"), 120)
                dep = _clean(it.get("departamento_entidad"), 40)
                city = _clean(it.get("ciudad_entidad"), 40)
                url = ""
                up = it.get("urlproceso")
                if isinstance(up, dict):
                    url = str(up.get("url") or "")
                elif isinstance(up, str):
                    url = up
                seen.add(pid)
                body = "采购标的：%s\n采购机构：%s\n地点：%s %s\n状态：%s\n截止：%s\n编号：%s" % (
                    desc or name or "—", ent or "—", dep or "—", city or "",
                    _clean(it.get("estado_del_procedimiento"), 30) or "—",
                    (datetime.fromtimestamp(deadline, timezone.utc).strftime("%Y-%m-%d")
                     if deadline else "见公告"), pid)
                out.append({
                    "id": "secop:" + pid,
                    "title": ("[哥伦比亚·%s] %s" % (dep or "CO",
                                                   (desc or name or ent or "采购")))[:300],
                    "body": body,
                    "url": url or ("https://www.colombiacompra.gov.co/buscador-de-eventos/"
                                   "?id_del_proceso=" + urllib.parse.quote(pid)),
                    "ts": pub or int(now),
                    "buyer": ent or "—",
                    "country": "Colombia",
                    "deadline_ts": deadline,
                    "kw": kw,
                    "source": "secop",
                })
    return out


# ------------------------------------------------------------------ 联合国 UNGM

_UNGM_SEARCH = UNGM_ROOT + "/Public/Notice/Search"
_UNGM_ROW = re.compile(r'class="tableRow dataRow(.*?)(?=class="tableRow dataRow|$)', re.S)
_UNGM_TITLE = re.compile(r'class="ungm-title[^"]*"\s*>\s*(.*?)\s*</span>', re.S)
_UNGM_DEADLINE = re.compile(
    r'class="tableCell resultInfo1 deadline"[^>]*>\s*<span>\s*(.*?)\s*</span>', re.S)
_UNGM_AGENCY = re.compile(r'class="tableCell resultAgency"[^>]*>\s*<span>\s*(.*?)\s*</span>', re.S)
_UNGM_REF = re.compile(
    r'data-description="Reference"[^>]*>\s*<span>\s*(.*?)\s*</span>', re.S)
_UNGM_TYPE = re.compile(r"<label for='([^']+)'>", re.S)
_UNGM_PUB = re.compile(
    r'resultInfo1 deadline.*?</div>\s*<div role="cell" class="tableCell">\s*<span>\s*'
    r"(\d{2}-[A-Za-z]{3}-\d{4})", re.S)
_UNGM_COUNTRY = re.compile(
    r'data-description="Reference"[^>]*>\s*<span>.*?</span>\s*</div>\s*'
    r'<div role="cell" class="tableCell">\s*<span>\s*([^<]+?)\s*</span>', re.S)


def _ungm_pick(rx, block, limit=60):
    """从一行公告里按正则取一个字段，取不到返回空串。"""
    m = rx.search(block)
    if not m:
        return ""
    return _clean(m.group(1), limit)


def _ungm_body(payload):
    opener = _session_opener()
    req = urllib.request.Request(UNGM_ROOT + "/Public/Notice", headers={
        "User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
    with opener.open(req, timeout=30) as r:
        page = r.read().decode("utf-8", "replace")
    m = re.search(r'name="__RequestVerificationToken"[^>]*value="([^"]+)"', page)
    token = m.group(1) if m else ""
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(_UNGM_SEARCH, data=data, headers={
        "User-Agent": UA, "Content-Type": "application/json",
        "RequestVerificationToken": token, "Accept": "*/*",
    })
    with opener.open(req, timeout=40) as r:
        return r.read().decode("utf-8", "replace")


def ungm(keywords, pages=6, days=10, page_size=15, budget=100):
    """联合国全球采购平台：按发布时间倒序翻页，本地按关键词过滤。

    服务端只接受 PageSize=15；关键词筛选在标题上不可靠（标题常写“Supply of …”），
    所以整页取回后在本地匹配，宁可多翻两页也不漏标。
    budget：整源时间预算（秒），超时带着已有结果返回。
    """
    cut = _fold  # 局部别名，纯粹为了少打字
    kws = [cut(k) for k in (keywords or []) if k]
    if not kws:
        return []
    cutoff = time.time() - days * 86400
    t0 = time.time()
    out, seen = [], set()
    for p in range(0, max(1, int(pages))):
        if time.time() - t0 > budget:
            break
        payload = {
            "PageIndex": p, "PageSize": int(page_size), "Title": "", "Description": "",
            "Reference": "", "PublishedFrom": "", "PublishedTo": "", "DeadlineFrom": "",
            "DeadlineTo": "", "Countries": [], "Agencies": [], "UNSPSCs": [],
            "NoticeTypes": [], "SortField": "DatePublished", "SortAscending": False,
            "isPicker": False, "IsSustainable": False, "IsActive": True,
            "NoticeSearchTotalLabelId": "noticeSearchTotal",
            "TypeOfCompetitions": [], "NoticeDisplayType": None,
        }
        try:
            page = _ungm_body(payload)
        except Exception:  # noqa: BLE001
            break
        rows = _UNGM_ROW.findall(page)
        if not rows:
            break
        oldest = 0
        for block in rows:
            nid = re.search(r'data-noticeid="(\d+)"', block)
            mt = _UNGM_TITLE.search(block)
            if not nid or not mt:
                continue
            title = _clean(mt.group(1), 300)
            blob = cut(title)
            hit = next((k for k in kws if k in blob), "")
            m_pub = _UNGM_PUB.search(block)
            pub = _day(m_pub.group(1) if m_pub else "", "%d-%b-%Y")
            if pub:
                oldest = min(oldest or pub, pub)
            if not hit:
                continue
            if pub and pub < cutoff:
                continue
            agency = _ungm_pick(_UNGM_AGENCY, block, 40)
            country = _ungm_pick(_UNGM_COUNTRY, block, 40)
            ref = _ungm_pick(_UNGM_REF, block, 60)
            ntype = _ungm_pick(_UNGM_TYPE, block, 40)
            dl = _ungm_pick(_UNGM_DEADLINE, block, 60)
            deadline = _day(re.sub(r"\(.*?\)", "", dl).strip(), "%d-%b-%Y %H:%M")
            if not deadline:
                deadline = _day(re.sub(r"\(.*?\)", "", dl).strip(), "%d-%b-%Y")
            if deadline and deadline < time.time():
                continue
            if nid.group(1) in seen:
                continue
            seen.add(nid.group(1))
            body = "机构：%s\n国别：%s\n类型：%s\n截止：%s\n编号：%s" % (
                agency or "联合国", country or "—", ntype or "—", dl or "—", ref or "—")
            out.append({
                "id": "ungm:" + nid.group(1),
                "title": "[联合国·%s] %s" % (agency or "UN", title)[:300],
                "body": body,
                "url": "%s/Public/Notice/%s" % (UNGM_ROOT, nid.group(1)),
                "ts": pub or int(time.time()),
                "buyer": agency or "United Nations",
                "country": country or "UN",
                "deadline_ts": deadline,
                "kw": hit,
                "source": "ungm",
            })
        # 这一页最老的公告已经早于窗口，后面更老，不用再翻
        if oldest and oldest < cutoff:
            break
    return out


def _day_en(s):
    """解析英文长日期「25 August 2025」，失败返回 0。"""
    t = _clean(s, 40)
    for f in ("%d %B %Y", "%d %b %Y"):
        try:
            return int(datetime.strptime(t, f).replace(tzinfo=timezone.utc).timestamp())
        except Exception:  # noqa: BLE001
            continue
    return 0


# ------------------------------------------------------------------ 伊斯兰开发银行 IsDB

def isdb(keywords, pages=3, days=120, budget=100):
    """伊斯兰开发银行公开招标：覆盖中东、北非及伊斯兰成员国。

    列表是服务端渲染的卡片（标题/类型/国家/截止日），不需要登录。
    已关闭（Closed）和截止日已过的直接丢弃；关键词在标题上本地复核。
    budget：整源时间预算（秒），超时带着已有结果返回。
    """
    out, seen = [], set()
    now = time.time()
    t0 = now
    kws = [k for k in (_fold(x) for x in (keywords or []) if x) if k]
    if not kws:
        return []
    for p in range(max(1, int(pages))):
        if time.time() - t0 > budget:
            break
        try:
            raw = _get(ISDB_TENDERS + "?page=%d" % p, timeout=25)
        except Exception:  # noqa: BLE001
            break
        if not raw:
            continue
        for m in re.finditer(r'<article[^>]*data-nid="(\d+)"[^>]*>(.*?)</article>',
                             raw, re.S):
            nid, card = m.group(1), m.group(2)
            if nid in seen:
                continue
            tm = re.search(r'<h2>\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', card, re.S)
            if not tm:
                continue
            href, title = tm.group(1), _clean(tm.group(2), 220)
            # 已关闭：状态 slug 或文字都是 Closed
            if re.search(r"slug-closed|>\s*Closed\s*<", card):
                continue
            ty = re.search(r"vocabulary-tender-type\s+slug-(\w+)", card)
            ttype = ty.group(1).upper() if ty else ""
            cm = re.search(r"field-world-country[^>]*>\s*([^<]+)<", card)
            country = _clean(cm.group(1), 40) if cm else ""
            dm = re.search(r"<time[^>]*>([^<]+)</time>", card)
            deadline = _day_en(dm.group(1)) if dm else 0
            if deadline and deadline < now:
                continue
            hit = next((k for k in kws if k in _fold(title)), "")
            if not hit:
                continue
            seen.add(nid)
            dl_txt = (datetime.fromtimestamp(deadline, timezone.utc).strftime("%Y-%m-%d")
                      if deadline else "见公告")
            body = "类型：%s\n国别：%s\n截止投标：%s\n编号：IsDB-%s" % (
                ttype or "—", country or "—", dl_txt, nid)
            out.append({
                "id": "isdb:" + nid,
                "title": ("[IsDB·%s] %s" % (country or "Member", title))[:300],
                "body": body,
                "url": ISDB_ROOT + href,
                "ts": deadline or int(now),
                "buyer": "IsDB · " + (country or "Member State"),
                "country": country or "ME",
                "deadline_ts": deadline,
                "kw": hit,
                "source": "isdb",
            })
    return out


# ------------------------------------------------------------------ 荷兰 TenderNed

def tned(keywords, pages=2, days=30, budget=90):
    """荷兰 TenderNed 公开 REST：拉最新公告，本地按荷兰语关键词复核。

    服务端 search 按相关性排序会返回大量历史标，默认列表才是按发布时间倒序；
    所以取最新几页，本地匹配关键词、日期与截止日。
    budget：整源时间预算（秒），超时带着已有结果返回。
    """
    out, seen = [], set()
    now = time.time()
    t0 = now
    cutoff = now - days * 86400
    kws = [k for k in (_fold(x) for x in (keywords or []) if x) if k]
    for page in range(max(1, int(pages))):
        if time.time() - t0 > budget:
            break
        qs = urllib.parse.urlencode({"page": page, "size": 20})
        try:
            raw = _get(TNED_API + "?" + qs, timeout=25)
        except Exception:  # noqa: BLE001
            break
        if not raw:
            break
        try:
            data = json.loads(raw)
        except Exception:  # noqa: BLE001
            break
        items = data.get("content") or []
        if not items:
            break
        for it in items:
            pid = str(it.get("publicatieId") or "")
            if not pid or pid in seen:
                continue
            status = (it.get("publicatiestatus") or {}).get("code", "")
            if status and status != "PUB":
                continue
            title = _clean(it.get("aanbestedingNaam"), 220)
            desc = _clean(it.get("opdrachtBeschrijving"), 700)
            blob = _fold(title + " " + desc)
            hit = next((k for k in kws if k in blob), "")
            if not hit:
                continue
            pub = _day(it.get("publicatieDatum"))
            if pub and pub < cutoff:
                continue
            deadline = _day(it.get("sluitingsDatum"))
            if deadline and deadline < now:
                continue
            buyer = _clean(it.get("opdrachtgeverNaam"), 120)
            ttype = (it.get("typePublicatie") or {}).get("omschrijving", "")
            link = it.get("link") or {}
            href = link.get("href") if isinstance(link, dict) else str(link or "")
            seen.add(pid)
            body = "采购标的：%s\n采购方：%s\n类型：%s\n截止投标：%s\n编号：TNED-%s" % (
                desc or title, buyer or "—", ttype or "—",
                (datetime.fromtimestamp(deadline, timezone.utc).strftime("%Y-%m-%d")
                 if deadline else "见公告"), pid)
            out.append({
                "id": "tned:" + pid,
                "title": ("[荷兰] %s" % title)[:300],
                "body": body,
                "url": href or (TNED_SITE + "/aankondigingen/overzicht/" + pid),
                "ts": pub or int(now),
                "buyer": buyer or title or "—",
                "country": "Netherlands",
                "deadline_ts": deadline,
                "kw": hit,
                "source": "tned",
            })
    return out


# ------------------------------------------------------------------ 法国 BOAMP

def boamp(keywords, rows=20, days=30, budget=90):
    """法国 BOAMP 开放数据（Opendatasoft）：按法语关键词查公告，本地复核。

    只保留 INITIAL（正在招标）；已授标/已关闭的记录丢弃。
    budget：整源时间预算（秒），超时带着已有结果返回。
    """
    out, seen = [], set()
    now = time.time()
    t0 = now
    cutoff = now - days * 86400
    for kw in [k for k in (keywords or []) if k]:
        if time.time() - t0 > budget:
            break
        fk = _fold(kw)
        qs = urllib.parse.urlencode({"dataset": "boamp", "rows": max(1, int(rows)),
                                    "sort": "dateparution", "q": kw})
        try:
            raw = _get(BOAMP_API + "?" + qs, timeout=25)
        except Exception:  # noqa: BLE001
            continue
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except Exception:  # noqa: BLE001
            continue
        for rec in data.get("records") or []:
            f = rec.get("fields") or {}
            rid = str(f.get("idweb") or f.get("id") or "")
            if not rid or rid in seen:
                continue
            if str(f.get("etat") or "").upper() not in ("INITIAL", ""):
                continue
            objet = _clean(f.get("objet"), 220)
            desc = _clean(f.get("descripteur_libelle"), 200)
            buyer = _clean(f.get("nomacheteur"), 120)
            blob = _fold(objet + " " + desc + " " + buyer)
            if fk not in blob:
                continue
            pub = _day(f.get("dateparution"))
            if pub and pub < cutoff:
                continue
            deadline = _day(f.get("datelimitereponse"))
            if deadline and deadline < now:
                continue
            seen.add(rid)
            dept = _clean(f.get("code_departement"), 10)
            nature = _clean(f.get("nature_libelle"), 40)
            url = str(f.get("url_avis") or "")
            body = "采购标的：%s\n采购方：%s\n类型：%s\n地区：%s\n截止投标：%s\n编号：BOAMP-%s" % (
                objet or desc or "—", buyer or "—", nature or "—", dept or "—",
                (datetime.fromtimestamp(deadline, timezone.utc).strftime("%Y-%m-%d")
                 if deadline else "见公告"), rid)
            out.append({
                "id": "boamp:" + rid,
                "title": ("[法国·%s] %s" % (dept or "FR", objet or desc))[:300],
                "body": body,
                "url": url,
                "ts": pub or int(now),
                "buyer": buyer or objet or "—",
                "country": "France",
                "deadline_ts": deadline,
                "kw": kw,
                "source": "boamp",
            })
    return out


# ------------------------------------------------------------------ 乌克兰 Prozorro

def prozorro(keywords, pages=1, days=30, budget=90):
    """乌克兰 Prozorro 公开采购 API（免注册 JSON）。

    列表 feed 按更新倒序，active/closed 混排，需逐条拉详情判状态；
    只保留 active.*（正在招标），关键词命中标题/标的/标包。
    budget：整源时间预算（秒），超时带已有结果返回。
    """
    out, seen = [], set()
    now = time.time()
    t0 = now
    cutoff = now - days * 86400
    kws = [k for k in (_fold(x) for x in (keywords or []) if x) if k]
    for page in range(max(1, int(pages))):
        if time.time() - t0 > budget:
            break
        qs = urllib.parse.urlencode({"limit": 20, "offset": page * 20})
        try:
            raw = _get(PROZORRO_API + "?" + qs, timeout=25)
        except Exception:  # noqa: BLE001
            break
        if not raw:
            break
        try:
            feed = json.loads(raw)
        except Exception:  # noqa: BLE001
            break
        for entry in feed.get("data") or []:
            if time.time() - t0 > budget:
                break
            tid = str(entry.get("id") or "")
            if not tid or tid in seen:
                continue
            try:
                d = (json.loads(_get(PROZORRO_API + "/" + tid, timeout=25)) or {}).get("data") or {}
            except Exception:  # noqa: BLE001
                continue
            status = str(d.get("status") or "")
            if not status.startswith("active"):
                continue
            pe = d.get("procuringEntity") or {}
            items = d.get("items") or []
            lots = d.get("lots") or []
            title = _clean(d.get("title"), 220)
            blob = _fold(" ".join(
                [title] + [i.get("description") or "" for i in items]
                + [l.get("title") or l.get("description") or "" for l in lots]))
            hit = next((k for k in kws if k in blob), "")
            if kws and not hit:
                continue
            pub = _day(d.get("dateModified") or d.get("date"))
            if pub and pub < cutoff:
                continue
            buyer = _clean(pe.get("name"), 120)
            descs = "；".join(i.get("description") or "" for i in items)[:300]
            cp = pe.get("contactPoint") or {}
            contact = _clean(cp.get("name") or "", 60)
            deadline = _day((d.get("period") or {}).get("endDate") or "")
            seen.add(tid)
            body = "采购标的：%s\n采购方：%s\n联系人：%s\n编号：PROZORRO-%s" % (
                descs or title, buyer or "—", contact or "—", tid[:12])
            out.append({
                "id": "prozorro:" + tid,
                "title": ("[乌克兰] %s" % title)[:300],
                "body": body,
                "url": "https://prozorro.gov.ua/tender/" + tid,
                "ts": pub or int(now),
                "buyer": buyer or title or "—",
                "country": "Ukraine",
                "deadline_ts": deadline,
                "kw": hit,
                "source": "prozorro",
            })
    return out


# ------------------------------------------------------------------ 以色列政府采购（mr.gov.il）

# 布草/家纺分类码（facet category）：ZD010006 = Sheets, blankets and towels
_MRGOVIL_LINEN_CAT = "ZD010006"
# 希伯来语「已过提交期」状态前缀，出现即丢弃
_MRGOVIL_PAST = "חלף"


def mrgovil(keywords, pages=1, days=30, budget=60):
    """以色列政府采购管理局公告（mr.gov.il，免登录公开 HTML）。

    按布草分类 ZD010006 拉列表，逐条进详情取采购方邮箱与截止日；
    只留仍在投标期的公告，已过截止/已过提交期丢弃。
    招标类只进雷达、不进自动发信队列（口径同 ungm/prozorro）。
    budget：整源时间预算（秒），超时带已有结果返回。
    """
    out, seen = [], set()
    now = time.time()
    t0 = now
    cutoff = now - days * 86400
    kws = [k for k in (_fold(x) for x in (keywords or []) if x) if k]
    cat_q = urllib.parse.quote(":updateDate:category:" + _MRGOVIL_LINEN_CAT, safe="")

    for page in range(max(1, int(pages))):
        if time.time() - t0 > budget:
            break
        url = "%s/search/?q=%s&text=&s=TENDER" % (MRGOVIL_BASE, cat_q)
        if page > 0:
            url += "&page=%d" % (page + 1)
        try:
            h = _get(url, timeout=25)
        except Exception:  # noqa: BLE001
            break
        if not h:
            continue
        for blk in re.split(r'<div class="result-container">', h)[1:]:
            if time.time() - t0 > budget:
                break
            m = re.search(r'<a href="(/ilgstorefront/en/p/(\d+))"[^>]*>\s*<h2[^>]*>(.*?)</h2>',
                          blk, re.S)
            if not m:
                continue
            sid = m.group(2)
            path = "/ilgstorefront/en/p/" + sid
            if sid in seen:
                continue
            title = _clean(m.group(3), 220)
            bm = re.search(r'Publisher:&nbsp;</span><span[^>]*>(.*?)</span>', blk, re.S)
            buyer = _clean(bm.group(1)) if bm else ""
            sm = re.search(r'Status:&nbsp;</span><span[^>]*>(.*?)</span>', blk, re.S)
            status = _clean(sm.group(1)) if sm else ""
            if _MRGOVIL_PAST in status:
                continue
            email, deadline = "", 0
            try:
                dh = _get(MRGOVIL_SITE + path, timeout=25)
                em = re.search(r'mailto:([\w.+-]+@[\w-]+\.[\w.-]+)', dh)
                if em:
                    email = em.group(1)
                dm = re.search(r'id="lastDate">\s*([\d/]+\s*,?\s*[\d:]+)?', dh)
                if dm:
                    deadline = _day(dm.group(1))
            except Exception:  # noqa: BLE001
                dh = ""
            if deadline and deadline < now:
                continue
            blob = _fold("%s %s sheets blankets towels linen bedding textile" % (title, buyer))
            hit = next((k for k in kws if k in blob), "")
            if kws and not hit:
                continue
            pub = _day(re.search(r'\d{2}/\d{2}/\d{4}', blk).group(0)) if re.search(
                r'\d{2}/\d{2}/\d{4}', blk) else 0
            if pub and pub < cutoff:
                continue
            seen.add(sid)
            dl = datetime.fromtimestamp(deadline, timezone.utc).strftime("%Y-%m-%d") if deadline else "见公告"
            body = "采购标的：%s\n采购方：%s\n品类：Sheets, blankets and towels（床单/毯/毛巾）\n截止投标：%s\n编号：MRGOVIL-%s" % (
                title or "—", buyer or "—", dl, sid)
            if email:
                body += "\n邮箱：" + email
            out.append({
                "id": "mrgovil:" + sid,
                "title": ("[以色列] %s" % title)[:300],
                "body": body,
                "url": MRGOVIL_SITE + path,
                "ts": pub or int(now),
                "buyer": buyer or title or "—",
                "country": "Israel",
                "deadline_ts": deadline,
                "kw": hit or "towel",
                "source": "mrgovil",
            })
    return out


# ------------------------------------------------------------------ 社媒公开监听（Bluesky）

BSKY_API = "https://api.bsky.app/xrpc/app.bsky.feed.searchPosts"


SOCIAL_BUSINESS = re.compile(
    r"\b(?:supplier|supply|supplies|wholesale|bulk|order(?:ing)?|buy(?:ing)?|purchase|"
    r"hotel|resort|hospitality|b&b|bed and breakfast|lodge|inn|restaurant|clinic|hospital|"
    r"linen hire|linen service|distributor|distribution|stockist|"
    r"manufacturer|manufacturing|oem|tender|quote|pricing|contract|commercial|catering|"
    r"guest room|guest rooms|bedding supplier|linen supplier|textile supplier)\b", re.I)


def bsky(keywords, limit=10, days=7, budget=60):
    """Bluesky 公开 AT Protocol 关键词监听（匿名、免登录、免密钥）。

    实测：api.bsky.app 的 searchPosts 公开可读，无需 JWT；返回帖文/作者/主页。
    定位：社媒舆情观察，只进雷达线索库、不进发信队列（import_sources 不含 bsky）。
    Bluesky 以英文 C 端讨论为主，B2B 采购密度低，分数在 score_social 里压到 62 以下。
    """
    out, seen = [], set()
    now = time.time()
    t0 = now
    cutoff = now - days * 86400
    for kw in [k for k in (keywords or []) if k]:
        if time.time() - t0 > budget:
            break
        qs = urllib.parse.urlencode({"q": kw, "limit": max(1, min(30, int(limit)))})
        try:
            raw = _get(BSKY_API + "?" + qs, timeout=15)
        except Exception:  # noqa: BLE001
            continue
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except Exception:  # noqa: BLE001
            continue
        for p in data.get("posts") or []:
            a = p.get("author") or {}
            rec = p.get("record") or {}
            uri = str(p.get("uri") or "")
            rkey = uri.rsplit("/", 1)[-1]
            handle = str(a.get("handle") or "").strip()
            if not handle or uri in seen:
                continue
            text = _clean(rec.get("text") or "", 400)
            if not text or kw.lower() not in text.lower():
                continue
            if not SOCIAL_BUSINESS.search(text):
                continue
            created = str(rec.get("createdAt") or "")
            ts = _day(created)
            if ts and ts < cutoff:
                continue
            display = _clean(a.get("displayName"), 80) or handle
            desc = _clean(a.get("description"), 200)
            url = "https://bsky.app/profile/%s/post/%s" % (handle, rkey)
            body = "作者：%s\n简介：%s\n帖文：%s" % (display, desc or "—", text)
            seen.add(uri)
            out.append({
                "id": "bsky:" + uri,
                "title": ("[Bluesky·%s] %s" % (handle, text))[:300],
                "body": body,
                "url": url,
                "ts": ts or int(now),
                "buyer": display,
                "country": "Bluesky",
                "deadline_ts": 0,
                "kw": kw,
                "source": "bsky",
            })
    return out


# ------------------------------------------------------------------ 信号打分

# 扩张/新建/改造 = 未来要买；这些是「预采购信号」
SIGNAL_UP = re.compile(
    r"\b(?:opens?|opening|opened|launch(?:es|ed)?|expand(?:s|ing|ed)?|invest(?:s|ing|ed)?|"
    r"new (?:hotel|plant|factory|facility|laundry|property|resort|branch)|"
    r"to build|breaks? ground|undergo(?:es|ing)?|renovat(?:e|ion|ing)|refurbish\w*|"
    r"retrofit\w*|upgrade\w* (?:the )?plant|"
    r"award\w*|seek\w* supplier|looking for (?:a )?supplier|request for (?:quotation|proposal))\b",
    re.I)

# 这些是多语言版本的关键动作词
SIGNAL_UP_LOCAL = re.compile(
    r"(ouvre|inaugur|investi|rénovation|extension|nouvel hôtel|blanchisserie|"
    r"eröffnet|erweitert|investiert|neubau|sanierung|wäscherei|"
    r"inaugura|invierte|ampliación|reforma|nuevo hotel|lavandería|"
    r"открыл|строит|модернизац|прачечная|"
    r"เปิดใหม่|ปรับปรุง|ขยาย|khai trương|cải tạo|mở rộng|"
    r"pembukaan|renovasi|ekspansi|افتتاح|ترميم|جديد)", re.I)

NOISE = re.compile(
    r"obituar|appoint|award ceremony|stock|shares|dividend|earnings|revenue|"
    r"how to|tips|guide|review|recipe|celebrity|royal|sports|"
    r"market report|market size|forecast to 20\d\d|price trend|"
    r"job|hiring|vacanc", re.I)


def score_signal(title, body, pub_ts, kw):
    """新闻信号打分。刻意压低上限（<=78），不让新闻挤掉真招标和真买家。"""
    text = (title or "") + " " + (body or "")
    low = text.lower()
    if kw and kw.lower() not in low:
        return 0, [], []
    s, hits, neg = 44.0, ["信号·" + (kw or "情报")], []
    if kw and kw.lower() in (title or "").lower():
        s += 12
        hits.append("标题命中")
    if SIGNAL_UP.search(text) or SIGNAL_UP_LOCAL.search(text):
        s += 12
        hits.append("扩张/改造动作")
    m = NOISE.search(text)
    if m:
        s -= 26
        neg.append(m.group(0)[:20])
    age = max(0.0, (time.time() - (pub_ts or time.time())) / 86400.0)
    for lim, bonus in ((2, 12), (5, 9), (10, 5), (30, 2)):
        if age <= lim:
            s += bonus
            break
    return max(0, min(78, round(s))), hits, neg


def score_social(title, body, pub_ts, kw):
    """社媒线索打分：密度低、噪声大，无商业/采购语境直接归零；分数上限压到 56。"""
    text = (title or "") + " " + (body or "")
    low = text.lower()
    if kw and kw.lower() not in low:
        return 0, [], []
    if not SOCIAL_BUSINESS.search(text):
        return 0, [], ["非商业/采购语境"]
    s, hits, neg = 30.0, ["社媒·" + (kw or "情报")], []
    if kw and kw.lower() in (title or "").lower():
        s += 8
        hits.append("标题命中")
    s += 16
    hits.append("商业/买家语境")
    if SIGNAL_UP.search(text) or SIGNAL_UP_LOCAL.search(text):
        s += 10
        hits.append("采购/扩张动作")
    m = NOISE.search(text)
    if m:
        s -= 22
        neg.append(m.group(0)[:20])
    age = max(0.0, (time.time() - (pub_ts or time.time())) / 86400.0)
    for lim, bonus in ((2, 6), (5, 4), (10, 2), (30, 1)):
        if age <= lim:
            s += bonus
            break
    return max(0, min(56, round(s))), hits, neg