# -*- coding: utf-8 -*-
"""
地域（国家/地区）推断工具
========================================
给线索打一个稳定的国家/地区代码，供看板筛选、CSV 导出与美国定向使用。

推断优先级（从强到弱）：
  1. 显式地域提示（新闻查询的 gl 参数、来源默认国家）
  2. 网站域名 TLD（.us / .co.uk / .de …）
  3. 标题/正文里的地名（美国州名、主要城市等）

取不到时返回空字符串 ""，前端显示「未识别」，不瞎猜。
"""
import re
import urllib.parse

# 代码 -> 中文展示名
COUNTRY_NAMES = {
    "US": "美国", "GB": "英国", "NO": "挪威", "DE": "德国", "FR": "法国",
    "ES": "西班牙", "NL": "荷兰", "BE": "比利时", "AT": "奥地利", "CH": "瑞士",
    "IT": "意大利", "PL": "波兰", "SE": "瑞典", "DK": "丹麦", "RU": "俄罗斯",
    "BR": "巴西", "CO": "哥伦比亚", "CA": "加拿大", "AU": "澳大利亚", "NZ": "新西兰",
    "MX": "墨西哥", "AR": "阿根廷", "CL": "智利", "PE": "秘鲁", "ZA": "南非",
    "AE": "阿联酋", "SA": "沙特", "TR": "土耳其", "EG": "埃及", "IN": "印度",
    "JP": "日本", "KR": "韩国", "TH": "泰国", "VN": "越南", "ID": "印尼",
    "MY": "马来西亚", "SG": "新加坡", "KZ": "哈萨克斯坦", "UZ": "乌兹别克斯坦",
    "BY": "白俄罗斯", "KG": "吉尔吉斯斯坦", "GE": "格鲁吉亚", "AM": "亚美尼亚",
    "AZ": "阿塞拜疆", "TJ": "塔吉克斯坦", "TM": "土库曼斯坦", "UA": "乌克兰",
    "PT": "葡萄牙", "GR": "希腊", "CZ": "捷克", "HU": "匈牙利", "RO": "罗马尼亚",
    "BG": "保加利亚", "RS": "塞尔维亚", "SK": "斯洛伐克", "LT": "立陶宛",
    "LV": "拉脱维亚", "EE": "爱沙尼亚", "FI": "芬兰", "IE": "爱尔兰",
    "PH": "菲律宾", "QA": "卡塔尔", "KW": "科威特", "OM": "阿曼", "JO": "约旦",
    "IL": "以色列", "BH": "巴林", "PK": "巴基斯坦", "BD": "孟加拉国",
    "LK": "斯里兰卡", "BN": "文莱", "ISDB": "伊斯兰开发银行", "UN": "联合国",
    "WB": "世行项目", "EU": "欧盟",
}

# 来源默认国家（该源的线索天然属于这个辖区）
SOURCE_COUNTRY = {
    "ch": "GB", "brreg": "NO", "pncp": "BR", "secop": "CO", "tned": "NL",
    "boamp": "FR", "isdb": "ISDB", "ungm": "UN", "ted": "EU", "wb": "WB",
    "prozorro": "UA",
}

# 新闻查询 gl 参数 -> 代码
_GL = {"US": "US", "GB": "GB", "FR": "FR", "DE": "DE", "ES": "ES", "RU": "RU",
       "TH": "TH", "VN": "VN", "ID": "ID", "SA": "SA", "NL": "NL", "IT": "IT"}

# TLD -> 代码（顺序很重要：先匹配二级域名）
_TLD = [
    (".com.au", "AU"), (".co.nz", "NZ"), (".co.uk", "GB"), (".org.uk", "GB"),
    (".ac.uk", "GB"), (".gov.uk", "GB"), (".com.co", "CO"), (".com.br", "BR"),
    (".co.in", "IN"), (".co.za", "ZA"), (".co.kr", "KR"), (".co.jp", "JP"),
    (".com.sg", "SG"), (".com.my", "MY"), (".com.tr", "TR"), (".com.ar", "AR"),
    (".com.mx", "MX"), (".cl", "CL"), (".pe", "PE"),
    (".us", "US"), (".gb", "GB"), (".uk", "GB"), (".no", "NO"), (".de", "DE"),
    (".fr", "FR"), (".es", "ES"), (".nl", "NL"), (".be", "BE"), (".at", "AT"),
    (".ch", "CH"), (".it", "IT"), (".pl", "PL"), (".se", "SE"), (".dk", "DK"),
    (".ru", "RU"), (".br", "BR"), (".co", "CO"), (".ca", "CA"), (".au", "AU"),
    (".mx", "MX"), (".ae", "AE"), (".sa", "SA"), (".in", "IN"), (".jp", "JP"),
    (".kr", "KR"), (".th", "TH"), (".vn", "VN"), (".id", "ID"), (".my", "MY"),
    (".sg", "SG"), (".tr", "TR"), (".eg", "EG"),
    (".az", "AZ"), (".uz", "UZ"), (".kz", "KZ"), (".kg", "KG"),
    (".ge", "GE"), (".am", "AM"),
    # 中东 / 南亚 / 东南亚
    (".qa", "QA"), (".kw", "KW"), (".om", "OM"), (".jo", "JO"), (".il", "IL"),
    (".bh", "BH"), (".pk", "PK"), (".bd", "BD"), (".lk", "LK"), (".bn", "BN"),
    (".ph", "PH"),
    # 东南欧 / 北欧 / 波罗的海 / 独联体
    (".pt", "PT"), (".gr", "GR"), (".cz", "CZ"), (".hu", "HU"), (".ro", "RO"),
    (".bg", "BG"), (".rs", "RS"), (".sk", "SK"), (".lt", "LT"), (".lv", "LV"),
    (".ee", "EE"), (".fi", "FI"), (".ie", "IE"), (".ua", "UA"), (".by", "BY"),
    (".tj", "TJ"), (".tm", "TM"),
    # 俄语国际化域名（西里尔 .рф 及其 punycode 形态）
    (".рф", "RU"), (".xn--p1ai", "RU"),
    (".swiss", "CH"), (".eu", ""),
]

# 美国州名/缩写（全词，避免把 "GA" 误判到单词里）
_US_STATES = [
    "Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado",
    "Connecticut", "Delaware", "Florida", "Georgia", "Hawaii", "Idaho",
    "Illinois", "Indiana", "Iowa", "Kansas", "Kentucky", "Louisiana", "Maine",
    "Maryland", "Massachusetts", "Michigan", "Minnesota", "Mississippi",
    "Missouri", "Montana", "Nebraska", "Nevada", "Ohio", "Oklahoma", "Oregon",
    "Pennsylvania", "Rhode Island", "Tennessee", "Texas", "Utah", "Vermont",
    "Virginia", "Washington", "Wisconsin", "Wyoming", "New York", "New Jersey",
    "New Mexico", "New Hampshire", "West Virginia", "South Dakota", "North Dakota",
    "South Carolina", "North Carolina", "District of Columbia",
]
_US_CITIES = [
    "Los Angeles", "San Diego", "San Francisco", "San Jose", "San Antonio",
    "San Juan", "Houston", "Dallas", "Austin", "Fort Worth", "El Paso",
    "Miami", "Orlando", "Tampa", "Jacksonville", "Fort Lauderdale", "Naples",
    "Sarasota", "Boca Raton", "Atlanta", "Savannah", "Augusta", "Boston",
    "Chicago", "Detroit", "Denver", "Seattle", "Portland", "Las Vegas",
    "Phoenix", "Scottsdale", "Tucson", "Charlotte", "Raleigh", "Durham",
    "Nashville", "Memphis", "New Orleans", "Baltimore", "Philadelphia",
    "Pittsburgh", "Cleveland", "Columbus", "Cincinnati", "Indianapolis",
    "Milwaukee", "Minneapolis", "Kansas City", "Salt Lake City", "Albuquerque",
    "Oakland", "Long Beach", "Bakersfield", "Anaheim", "Sacramento", "Fresno",
    "Honolulu", "Anchorage", "Newark", "Norfolk", "Virginia Beach", "Richmond",
    "Asheville", "Greenville", "Charleston", "Birmingham", "Louisville",
    "Lexington", "Oklahoma City", "Tulsa", "San Bernardino", "Riverside",
]

_PLACE_RULES = [
    ("US", _US_STATES + _US_CITIES),
    ("GB", ["London", "Manchester", "Birmingham", "Leeds", "Liverpool", "Glasgow",
            "Edinburgh", "Cardiff", "Bristol", "Oxford", "Cambridge", "Brighton",
            "Nottingham", "Sheffield", "Newcastle", "United Kingdom", "Britain"]),
    ("NO", ["Oslo", "Bergen", "Stavanger", "Trondheim", "Norway"]),
    ("DE", ["Berlin", "Munich", "Hamburg", "Cologne", "Frankfurt", "Düsseldorf",
            "Dortmund", "Stuttgart", "Germany", "Deutschland", "Kressbronn", "Garmisch",
            "Nuremberg", "Hanover", "Bremen", "Heidelberg", "Köln"]),
    ("AT", ["Austria", "Österreich", "Vienna", "Innsbruck", "Salzburg", "Galtür",
            "Pontresina", "Tschagguns", "Montafon", "Kitzbühel", "St. Anton", "Graz",
            "Linz", "Klagenfurt", "Serfaus", "Ischgl", "Mayrhofen", "Seefeld"]),
    ("CH", ["Switzerland", "Schweiz", "Suisse", "Zurich", "Zürich", "Geneva", "Basel",
            "Bern", "Lausanne", "Luzern", "St. Moritz", "Gstaad", "Interlaken",
            "Lucerne", "Davos", "Zermatt", "Lugano", "Engadin"]),
    ("IT", ["Italy", "Italia", "Rome", "Milan", "Florence", "Venice", "Naples",
            "Turin", "Siena", "Como", "Tuscany", "Sicily", "Verona"]),
    ("FR", ["Paris", "Lyon", "Marseille", "Bordeaux", "Nice", "France"]),
    ("ES", ["Madrid", "Barcelona", "Sevilla", "Valencia", "Spain", "España",
            "Mallorca", "Ibiza", "Marbella", "Gran Canaria", "Andalusia"]),
    ("NL", ["Amsterdam", "Rotterdam", "The Hague", "Utrecht", "Netherlands"]),
    ("BR", ["São Paulo", "Rio de Janeiro", "Brazil", "Brasil"]),
    ("CO", ["Bogotá", "Medellín", "Colombia"]),
    ("CA", ["Toronto", "Vancouver", "Montreal", "Canada"]),
    ("AU", ["Sydney", "Melbourne", "Brisbane", "Australia"]),
    ("AZ", ["Baku", "Azerbaijan", "Baki"]),
    ("UZ", ["Tashkent", "Samarkand", "Uzbekistan"]),
    ("KZ", ["Almaty", "Astana", "Kazakhstan"]),
    ("KG", ["Bishkek", "Kyrgyzstan"]),
    ("GE", ["Tbilisi", "Georgia"]),
    ("AM", ["Yerevan", "Armenia"]),
    # 中东
    ("AE", ["Dubai", "Abu Dhabi", "Sharjah", "UAE", "United Arab Emirates", "Emirates"]),
    ("SA", ["Riyadh", "Jeddah", "Mecca", "Saudi Arabia", "KSA"]),
    ("TR", ["Istanbul", "Ankara", "Antalya", "Turkey", "Türkiye"]),
    ("EG", ["Cairo", "Alexandria", "Egypt"]),
    ("QA", ["Doha", "Qatar"]),
    ("KW", ["Kuwait City", "Kuwait"]),
    ("OM", ["Muscat", "Oman"]),
    ("JO", ["Amman", "Jordan"]),
    ("IL", ["Tel Aviv", "Jerusalem", "Israel"]),
    # 东南亚
    ("MY", ["Kuala Lumpur", "Petaling Jaya", "Malaysia"]),
    ("PH", ["Manila", "Cebu", "Philippines"]),
    ("VN", ["Ho Chi Minh", "Hanoi", "Vietnam"]),
    ("TH", ["Bangkok", "Chiang Mai", "Thailand"]),
    ("SG", ["Singapore"]),
    # 东南欧 / 东欧 / 北欧 / 爱尔兰
    ("PT", ["Lisbon", "Porto", "Portugal"]),
    ("GR", ["Athens", "Thessaloniki", "Greece"]),
    ("CZ", ["Prague", "Czechia", "Czech Republic"]),
    ("HU", ["Budapest", "Hungary"]),
    ("RO", ["Bucharest", "Romania"]),
    ("UA", ["Kyiv", "Kiev", "Lviv", "Odesa", "Ukraine"]),
    ("BY", ["Minsk", "Belarus"]),
    ("RU", ["Russia", "Moscow", "Saint Petersburg", "St Petersburg", "Novosibirsk",
            "Yekaterinburg", "россия", "москва", "санкт-петербург"]),
    ("FI", ["Helsinki", "Finland"]),
    ("IE", ["Dublin", "Ireland"]),
]


def host_of(url):
    try:
        s = str(url or "").strip()
        if not s:
            return ""
        if "://" not in s:
            s = "http://" + s
        host = (urllib.parse.urlparse(s).hostname or "").lower().strip(".")
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


def _tld_country(host):
    if not host:
        return ""
    if host.endswith("usa.com") or ".usa." in host:
        return "US"
    for suf, code in _TLD:
        if host.endswith(suf):
            return code
    return ""


def _place_country(text):
    low = str(text or "")
    for code, words in _PLACE_RULES:
        for w in words:
            if re.search(re.escape(w), low, re.I):
                return code
    return ""


def geo_country(title="", body="", website="", url="", source="", gl="", email=""):
    """返回国家/地区代码（见 COUNTRY_NAMES）；识别不出返回 ""。"""
    text = " ".join(str(x or "") for x in (title, body))
    host = host_of(website or url)
    if not _tld_country(host):
        host = host_of(email) or host

    # 1) 新闻查询地域参数最强
    if gl and gl.upper() in _GL:
        return _GL[gl.upper()]

    # 2) 来源默认国家（招标/名册类线索辖区明确）
    if source in SOURCE_COUNTRY:
        return SOURCE_COUNTRY[source]

    # 3) 域名 TLD
    code = _tld_country(host)
    if code:
        return code

    # 4) 地名线索
    return _place_country(text)


def country_name(code):
    return COUNTRY_NAMES.get(code or "", "未识别")


# 英文国名 -> 代码（OSM 按国家名拉取时使用）
NAME_TO_CODE = {
    "united states": "US", "usa": "US", "united kingdom": "GB", "uk": "GB",
    "norway": "NO", "germany": "DE", "france": "FR", "spain": "ES",
    "netherlands": "NL", "belgium": "BE", "austria": "AT", "switzerland": "CH",
    "italy": "IT", "poland": "PL", "sweden": "SE", "denmark": "DK", "russia": "RU",
    "kazakhstan": "KZ", "uzbekistan": "UZ", "belarus": "BY", "kyrgyzstan": "KG",
    "georgia": "GE", "armenia": "AM", "azerbaijan": "AZ",
    "ukraine": "UA", "belarus": "BY", "tajikistan": "TJ", "turkmenistan": "TM",
    "united arab emirates": "AE", "uae": "AE", "saudi arabia": "SA", "turkey": "TR",
    "türkiye": "TR", "egypt": "EG", "qatar": "QA", "kuwait": "KW", "oman": "OM",
    "jordan": "JO", "israel": "IL", "malaysia": "MY", "philippines": "PH",
    "portugal": "PT", "greece": "GR", "czechia": "CZ", "czech republic": "CZ",
    "hungary": "HU", "romania": "RO", "bulgaria": "BG", "serbia": "RS",
    "slovakia": "SK", "lithuania": "LT", "latvia": "LV", "estonia": "EE",
    "finland": "FI", "ireland": "IE",
    "australia": "AU", "canada": "CA", "south africa": "ZA",
    "mexico": "MX", "thailand": "TH",
}


def code_from_name(name):
    return NAME_TO_CODE.get(str(name or "").strip().lower(), "")
