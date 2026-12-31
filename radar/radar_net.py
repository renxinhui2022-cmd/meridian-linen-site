# -*- coding: utf-8 -*-
"""统一网络出口：所有请求走本机代理（Clash 7890），让 Google / Bing / Overpass / TED 全部可达。

在 config.json 里加一行即可开关：
    "proxy": "http://127.0.0.1:7890"
    "proxy": ""            # 留空 = 不走代理
"""
import json
import os
import urllib.request

CFG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")


def proxy_url():
    try:
        with open(CFG, "r", encoding="utf-8") as f:
            return (json.load(f) or {}).get("proxy", "http://127.0.0.1:7890") or ""
    except Exception:
        return "http://127.0.0.1:7890"


def install():
    p = proxy_url()
    if not p:
        return None
    op = urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": p, "https": p}))
    urllib.request.install_opener(op)
    return p
