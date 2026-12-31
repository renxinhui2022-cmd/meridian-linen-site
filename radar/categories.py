"""品类统一定义与关键词分类。

三个在跑的品类（酒店布草 / 玻璃膜 / 工业锅炉）共用一套口径：
雷达线索、开发信队列、回信进展、控制中心都从这里取名字和排序。
新增品类只需在 CATEGORIES 里加一项，并在 mail_config.json 的 categories 里加同名配置。
"""

import unicodedata

CATEGORY_ORDER = ["hotel_linen", "window_film", "industrial_boiler"]

CATEGORIES = {
    "hotel_linen": {
        "label": "酒店布草",
        "short": "布草",
        "accent": "#0f6b5c",
        "tint": "#e6f3ef",
        "desc": "酒店 / 民宿 / 布草租赁 / 洗衣厂",
    },
    "window_film": {
        "label": "玻璃膜",
        "short": "膜",
        "accent": "#1f5f8b",
        "tint": "#e7f0f8",
        "desc": "窗膜分销 / 贴膜施工 / 建材批发",
    },
    "industrial_boiler": {
        "label": "工业锅炉",
        "short": "锅炉",
        "accent": "#8a4b16",
        "tint": "#f8efe4",
        "desc": "锅炉代理 / 工程商 / 工厂设备",
    },
    "home_textile": {
        "label": "家纺床上用品",
        "short": "家纺",
        "accent": "#6b4b8a",
        "tint": "#f1ecf7",
        "desc": "家纺批发 / 电商 / 零售自有品牌",
    },
}

# 分类关键词：越具体的品类放前面，避免 "linen" 抢走锅炉、膜的单子。
# 多语种（英/葡/西/法/德）都写进来 —— 巴西、哥伦比亚、联合国、欧洲的标是本地语言。
_RULES = [
    ("industrial_boiler", [
        "boiler", "steam boiler", "hot water boiler", "industrial boiler", "burner",
        "thermal oil", "heat exchanger", "steam plant", "biomass boiler", "coal boiler",
        "gas boiler", "caldeira", "caldera", "chaudiere", "caldaia", "kessel",
        "ketel", "stoomketel",
        "锅炉", "蒸汽", "燃烧器", "导热油",
    ]),
    ("window_film", [
        "window film", "window tint", "tint film", "solar film", "solar control film",
        "glazing film", "ppf", "paint protection film", "privacy film", "frosted film",
        "architectural film", "car film", "pelicula de controle solar", "pelicula solar",
        "pelicula de control solar", "control solar", "lamina de control solar",
        "insulfilm", "pelicula de seguridad", "film solaire", "sonnenschutzfolie",
        "folie", "raamfolie", "zonnefolie",
        "玻璃膜", "窗膜", "贴膜",
    ]),
    ("hotel_linen", [
        "hotel linen", "hotel supply", "hospitality", "guest room", "housekeeping",
        "laundry", "linen rental", "linen service", "hospital linen", "bath towel",
        "bed linen", "duvet cover", "pillowcase", "serviced apartment", "boutique hotel",
        "resort", "guesthouse", "lençol", "lencol", "fronha", "toalha", "roupa de cama",
        "enxoval", "sabana", "toalla", "ropa de cama", "funda de almohada", "lavanderia",
        "lavandería", "blanchisserie", "linge de lit", "linge plat", "linge hôtelier",
        "linge", "draps", "wäscherei", "bettwäsche",
        "handtuch", "colchão", "colchon", "mattress",
        "布草", "客房", "洗涤", "hotel",
        "linnen", "handdoek", "beddengoed", "laken", "dekbed", "kussen", "wasserij",
        "โรงแรม", "ผ้าปู", "ปลอกหมอน", "ผ้าขนหนู",
        "khách sạn", "ga giường", "vỏ gối", "khăn tắm",
        "فندق", "ملاءات", "وسائد", "مناشف",
    ]),
    ("home_textile", [
        "bedding", "bed sheet", "duvet", "pillow", "mattress protector",
        "textile", "fabric", "quilt", "sheet set", "home textile", "comforter",
        "edredom", "cobertor", "travesseiro", "jogo de cama", "kit cama", "mosquiteiro",
        "mosquitero", "edredón", "cobija", "almohada", "colcha", "cortina", "blanket",
        "家纺", "床品", "蚊帐",
    ]),
]


def _fold(s):
    """去重音、小写：lençol→lencol、sábana→sabana，让多语种关键词能对上。"""
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return s.lower()


_FOLDED = [(cat, [_fold(w) for w in words]) for cat, words in _RULES]


def label(category):
    return CATEGORIES.get(category, {}).get("label", category or "未分类")


def classify(*texts):
    """按标题/正文/备注判断品类；命中多个时取最具体的那条。没命中返回空串。"""
    blob = _fold(" ".join(str(t or "") for t in texts))
    if not blob.strip():
        return ""
    for category, words in _FOLDED:
        for word in words:
            if word in blob:
                return category
    return ""


def normalize(category):
    """把库里各种历史写法收敛到标准 key。"""
    key = (category or "").strip()
    if key in CATEGORIES:
        return key
    alias = {"laundry_rental": "hotel_linen", "hotel_supply": "hotel_linen",
             "film_wholesale": "window_film", "boiler": "industrial_boiler",
             "bedding": "home_textile"}
    return alias.get(key, key)


def order_index(category):
    try:
        return CATEGORY_ORDER.index(category)
    except ValueError:
        return len(CATEGORY_ORDER)