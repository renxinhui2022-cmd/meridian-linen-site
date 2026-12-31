import re
from urllib.parse import urlparse

TEMPLATE_VERSION = "2026-12-10-v1"
CATEGORY_NAMES = {
    "home_textile": "家纺床上用品",
    "hotel_linen": "酒店布草",
    "window_film": "玻璃膜",
    "industrial_boiler": "工业锅炉",
}
LANGUAGE_NAMES = {"en": "英语", "de": "德语", "fr": "法语", "ru": "俄语", "es": "西班牙语", "it": "意大利语"}
CATEGORY_MAP = {
    "laundry_rental": "hotel_linen",
    "hotel_supply": "hotel_linen",
    "hotel_linen": "hotel_linen",
    "home_textile": "home_textile",
    "bedding": "home_textile",
    "film_wholesale": "window_film",
    "window_film": "window_film",
    "boiler_distribution": "industrial_boiler",
    "industrial_boiler": "industrial_boiler",
}

COPY = {
    "en": {
        "greeting": "Hello {company} team,",
        "signoff": "Best regards,",
        "optout": "If this is not relevant, please reply “Unsubscribe” and I will not contact you again.",
        "categories": {
            "home_textile": ("Bedding supply for {company}", "We supply bedding sets, sheets, duvet covers and pillowcases for importers, wholesalers and private-label programs.", "Our usual starting shipment is one pallet, depending on the product and specification. We can quote against your sizes, fabric requirements and delivery destination.", "Which items are you currently sourcing? Send your specification or a product link and I’ll reply with a focused offer."),
            "hotel_linen": ("Hotel linen supply for {company}", "We supply hotel bedding and terry linen for linen-rental companies, industrial laundries and hospitality distributors.", "Our usual starting shipment is one pallet, depending on the item and specification. We can quote against your sizes, fabric, colour and delivery destination.", "Which items are you currently buying? Please share your specification and approximate pallet quantity, and I’ll prepare a focused offer."),
            "window_film": ("Window film supply for {company}", "We supply automotive and architectural window films for distributors and professional installation businesses.", "We can support B2B orders by roll or pallet and quote against your required film series, roll sizes and destination.", "Which film types and roll sizes are you currently sourcing? Send your specification and estimated volume, and I’ll reply with a focused offer."),
            "industrial_boiler": ("Industrial boiler supply for {company}", "We work with industrial boiler supply requirements for distributors, mechanical contractors and project buyers.", "To assess a suitable proposal, we need the required steam or hot-water capacity, fuel type, working pressure, delivery destination and project timeline.", "Are you currently evaluating a boiler project? Send the basic technical parameters and I’ll reply with a focused supply proposal."),
        },
    },
    "de": {
        "greeting": "Guten Tag,",
        "signoff": "Mit freundlichen Grüßen,",
        "optout": "Falls diese Anfrage nicht relevant ist, antworten Sie bitte mit „Unsubscribe“. Dann kontaktiere ich Sie nicht erneut.",
        "categories": {
            "home_textile": ("Bettwäsche für {company}", "Wir liefern Bettgarnituren, Bettlaken, Bettbezüge und Kissenbezüge für Importeure, Großhändler und Private-Label-Programme.", "Unsere übliche erste Liefermenge beträgt je nach Produkt und Spezifikation eine Palette. Gerne kalkulieren wir nach Ihren Maßen, Materialanforderungen und dem Lieferziel.", "Welche Artikel kaufen Sie derzeit ein? Senden Sie uns Ihre Spezifikation oder einen Produktlink, dann erhalten Sie ein gezieltes Angebot."),
            "hotel_linen": ("Hotelwäsche für {company}", "Wir liefern Hotelbettwäsche und Frottierwaren für Wäscheverleih, Industriewäschereien und Hotelbedarfshändler.", "Unsere übliche erste Liefermenge beträgt je nach Artikel und Spezifikation eine Palette. Wir kalkulieren nach Ihren Maßen, Material, Farbe und Lieferziel.", "Welche Artikel kaufen Sie derzeit ein? Senden Sie uns Spezifikation und ungefähre Palettenmenge für ein gezieltes Angebot."),
            "window_film": ("Folien für {company}", "Wir liefern Autofolien und Fensterfolien für den Fachhandel und professionelle Verarbeitungsbetriebe.", "Wir unterstützen B2B-Bestellungen nach Rolle oder Palette und kalkulieren nach Folientyp, Rollenmaß und Lieferziel.", "Welche Folien und Rollenmaße kaufen Sie derzeit ein? Senden Sie uns Spezifikation und voraussichtliche Menge für ein gezieltes Angebot."),
            "industrial_boiler": ("Industriekessel für {company}", "Wir bearbeiten Anfragen für Industriekessel gemeinsam mit Händlern, Anlagenbauern und Projektkäufern.", "Für ein passendes Angebot benötigen wir Dampf- oder Heißwasserleistung, Brennstoff, Betriebsdruck, Lieferziel und Projektzeitplan.", "Prüfen Sie derzeit ein Kesselprojekt? Senden Sie uns die wichtigsten technischen Daten für ein gezieltes Angebotskonzept."),
        },
    },
    "fr": {
        "greeting": "Bonjour,",
        "signoff": "Cordialement,",
        "optout": "Si ce message ne vous concerne pas, répondez simplement « Unsubscribe » et je ne vous recontacterai pas.",
        "categories": {
            "home_textile": ("Linge de lit pour {company}", "Nous fournissons parures de lit, draps, housses de couette et taies d’oreiller aux importateurs, grossistes et programmes de marque privée.", "Notre premier envoi habituel commence à une palette, selon le produit et les spécifications. Nous pouvons chiffrer selon vos dimensions, matières et destination.", "Quels articles recherchez-vous actuellement ? Envoyez vos spécifications ou un lien produit et je vous répondrai avec une offre ciblée."),
            "hotel_linen": ("Linge hôtelier pour {company}", "Nous fournissons linge de lit et éponge pour locations de linge, blanchisseries industrielles et distributeurs hôteliers.", "Notre premier envoi habituel commence à une palette, selon l’article et les spécifications. Nous chiffrons selon vos dimensions, matières, couleurs et destination.", "Quels articles achetez-vous actuellement ? Indiquez vos spécifications et la quantité approximative en palettes pour recevoir une offre ciblée."),
            "window_film": ("Films pour vitrage pour {company}", "Nous fournissons films automobiles et films architecturaux aux distributeurs et professionnels de la pose.", "Nous pouvons traiter les commandes B2B au rouleau ou à la palette selon la référence du film, les dimensions et la destination.", "Quels types de films et quelles dimensions recherchez-vous ? Envoyez vos spécifications et volumes estimés pour une offre ciblée."),
            "industrial_boiler": ("Chaudières industrielles pour {company}", "Nous répondons aux besoins en chaudières industrielles des distributeurs, installateurs et acheteurs de projets.", "Pour établir une proposition adaptée, nous avons besoin de la capacité vapeur ou eau chaude, du combustible, de la pression, de la destination et du calendrier.", "Étudiez-vous actuellement un projet de chaudière ? Envoyez les principaux paramètres techniques pour recevoir une proposition ciblée."),
        },
    },
    "ru": {
        "greeting": "Здравствуйте!",
        "signoff": "С уважением,",
        "optout": "Если это предложение вам не подходит, ответьте «Unsubscribe», и я больше не буду вас беспокоить.",
        "categories": {
            "home_textile": ("Постельное бельё для {company}", "Мы поставляем комплекты постельного белья, простыни, пододеяльники и наволочки для импортёров, оптовиков и проектов под собственной торговой маркой.", "Обычно стартовая отгрузка начинается от одного паллета в зависимости от товара и спецификации. Рассчитаем предложение по вашим размерам, ткани и направлению доставки.", "Какие позиции вы сейчас закупаете? Отправьте спецификацию или ссылку на товар, и я подготовлю адресное предложение."),
            "hotel_linen": ("Гостиничный текстиль для {company}", "Мы поставляем гостиничное постельное и махровое бельё для служб аренды текстиля, промышленных прачечных и дистрибьюторов.", "Обычно стартовая отгрузка начинается от одного паллета в зависимости от позиции и спецификации. Рассчитаем по размерам, ткани, цвету и направлению доставки.", "Какие позиции вы сейчас закупаете? Укажите спецификацию и примерное количество паллет для адресного предложения."),
            "window_film": ("Плёнка для стекла для {company}", "Мы поставляем автомобильные и архитектурные плёнки для дистрибьюторов и профессиональных установочных компаний.", "Возможны B2B-поставки рулонами или паллетами. Рассчитаем предложение по серии плёнки, размерам рулона и направлению доставки.", "Какие плёнки и размеры рулонов вы сейчас закупаете? Отправьте спецификацию и ориентировочный объём для адресного предложения."),
            "industrial_boiler": ("Промышленные котлы для {company}", "Мы рассматриваем запросы на поставку промышленных котлов от дистрибьюторов, монтажных организаций и проектных заказчиков.", "Для подготовки предложения нужны паропроизводительность или тепловая мощность, вид топлива, рабочее давление, направление поставки и сроки проекта.", "Вы сейчас оцениваете котельный проект? Отправьте основные технические параметры, и я подготовлю адресное предложение."),
        },
    },
    "es": {
        "greeting": "Hola,",
        "signoff": "Saludos cordiales,",
        "optout": "Si este mensaje no es relevante, responda «Unsubscribe» y no volveré a contactarle.",
        "categories": {
            "home_textile": ("Ropa de cama para {company}", "Suministramos juegos de cama, sábanas, fundas nórdicas y fundas de almohada a importadores, mayoristas y programas de marca privada.", "Nuestro envío inicial habitual comienza con un palé, según el producto y sus especificaciones. Cotizamos según medidas, tejido y destino.", "¿Qué artículos compra actualmente? Envíe sus especificaciones o un enlace de producto y le responderé con una oferta concreta."),
            "hotel_linen": ("Ropa de hotel para {company}", "Suministramos ropa de cama y toallas para alquiler textil, lavanderías industriales y distribuidores hoteleros.", "Nuestro envío inicial habitual comienza con un palé, según el artículo y sus especificaciones. Cotizamos según medidas, tejido, color y destino.", "¿Qué artículos compra actualmente? Indique sus especificaciones y cantidad aproximada de palés para recibir una oferta concreta."),
            "window_film": ("Láminas para vidrio para {company}", "Suministramos láminas para automoción y arquitectura a distribuidores y empresas profesionales de instalación.", "Podemos gestionar pedidos B2B por rollo o palé según la serie, las medidas del rollo y el destino.", "¿Qué tipos de lámina y medidas compra actualmente? Envíe sus especificaciones y volumen estimado para recibir una oferta concreta."),
            "industrial_boiler": ("Calderas industriales para {company}", "Atendemos necesidades de calderas industriales para distribuidores, instaladores y compradores de proyectos.", "Para preparar una propuesta necesitamos capacidad de vapor o agua caliente, combustible, presión de trabajo, destino y plazo del proyecto.", "¿Está evaluando un proyecto de caldera? Envíe los parámetros técnicos básicos y le responderé con una propuesta concreta."),
        },
    },
    "it": {
        "greeting": "Buongiorno,",
        "signoff": "Cordiali saluti,",
        "optout": "Se questo messaggio non è pertinente, risponda «Unsubscribe» e non la contatterò più.",
        "categories": {
            "home_textile": ("Biancheria da letto per {company}", "Forniamo set letto, lenzuola, copripiumini e federe a importatori, grossisti e programmi private label.", "La prima spedizione parte normalmente da un bancale, in base al prodotto e alle specifiche. Possiamo quotare in base a misure, tessuto e destinazione.", "Quali articoli state acquistando? Inviate le specifiche o un link prodotto e vi risponderò con un’offerta mirata."),
            "hotel_linen": ("Biancheria alberghiera per {company}", "Forniamo biancheria da letto e spugna per noleggio tessile, lavanderie industriali e distributori alberghieri.", "La prima spedizione parte normalmente da un bancale, in base all’articolo e alle specifiche. Quotiamo in base a misure, tessuto, colore e destinazione.", "Quali articoli state acquistando? Indicate specifiche e quantità approssimativa in bancali per ricevere un’offerta mirata."),
            "window_film": ("Pellicole per vetri per {company}", "Forniamo pellicole automotive e architettoniche a distributori e aziende professionali di installazione.", "Gestiamo ordini B2B a rotolo o bancale in base alla serie, alle misure del rotolo e alla destinazione.", "Quali pellicole e misure state acquistando? Inviate specifiche e volumi stimati per ricevere un’offerta mirata."),
            "industrial_boiler": ("Caldaie industriali per {company}", "Rispondiamo a richieste di caldaie industriali da distributori, installatori e acquirenti di progetti.", "Per una proposta adeguata servono capacità vapore o acqua calda, combustibile, pressione di esercizio, destinazione e tempi del progetto.", "State valutando un progetto di caldaia? Inviate i parametri tecnici principali per ricevere una proposta mirata."),
        },
    },
}


def category_for(raw):
    return CATEGORY_MAP.get((raw or "").strip(), "home_textile")


def language_for(url, text=""):
    sample = (text or "").lower()
    if any("\u0400" <= char <= "\u04ff" for char in sample):
        return "ru"
    host = urlparse(url or "").hostname or ""
    labels = host.lower().split(".")
    tld = labels[-1] if labels else ""
    if tld == "fr" or (labels and labels[0] == "fr"): return "fr"
    if tld in {"de", "at", "ch", "li"} or (labels and labels[0] == "de"): return "de"
    if tld in {"ru", "kz", "uz", "by", "kg"}: return "ru"
    if tld == "es": return "es"
    if tld == "it": return "it"
    if any(k in sample for k in ["großhandel", "hotelwäsche", "bettwäsche", "mietwäsche", "wäscherei", "gmbh"]): return "de"
    if any(k in sample for k in ["blanchisserie", "linge de", "hôtel", "fournisseur"]): return "fr"
    return "en"


def clean_company(name, url):
    name = (name or "").strip()
    if name and len(name) <= 55 and "|" not in name and " - " not in name:
        return name
    host = (urlparse(url or "").hostname or "").replace("www.", "")
    return host or "your company"


def render_email(category, lang, company, settings=None):
    settings = settings or {}
    lang = lang if lang in COPY else "en"
    pack = COPY[lang]
    subject_t, intro, terms, ask = pack["categories"][category]
    subject = subject_t.format(company=company)
    lines = [pack["greeting"].format(company=company), "", intro, "", terms, "", ask, "", pack["signoff"]]
    lines.append(settings.get("sender_name") or "【请填写发件人姓名】")
    lines.append(settings.get("company_name") or "【请填写公司名称】")
    if settings.get("website"):
        lines.append(settings["website"])
    if settings.get("whatsapp"):
        wa = str(settings["whatsapp"]).strip()
        lines.append("WhatsApp: " + wa)
        digits = re.sub(r"\D", "", wa)
        if digits:
            lines.append("https://wa.me/" + digits)
    lines.extend(["", pack["optout"]])
    return subject, "\n".join(lines)
