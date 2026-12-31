# -*- coding: utf-8 -*-
"""
俄语区 / 中亚买家名录采集器（复用 osm_buyers 的抓取与入库逻辑）

覆盖：俄罗斯、哈萨克斯坦、乌兹别克斯坦、白俄罗斯、吉尔吉斯斯坦、
      格鲁吉亚、亚美尼亚、阿塞拜疆
品类：酒店（布草）、汽修/贴膜店（玻璃膜）、工厂车间（工业锅炉）

用法：
  python cis_buyers.py            # 每国每类最多 200 家
  python cis_buyers.py 600        # 放大
"""
import sys
import osm_buyers as o

# 俄罗斯横跨 180 度经线，走 area 查询，bbox 只占位
o.COUNTRIES = {
    "Russia": (41.0, 19.0, 82.0, 190.0),
    "Kazakhstan": (40.5, 46.5, 55.5, 87.5),
    "Uzbekistan": (37.1, 55.9, 45.6, 73.2),
    "Belarus": (51.2, 23.1, 56.2, 32.8),
    "Kyrgyzstan": (39.1, 69.2, 43.3, 80.3),
    "Georgia": (41.0, 40.0, 43.6, 46.8),
    "Armenia": (38.8, 43.4, 41.3, 46.6),
    "Azerbaijan": (38.3, 44.7, 41.9, 50.4),
}

o.CATEGORIES = {
    "hotel": ('["tourism"="hotel"]', "酒店/民宿（家纺·布草买家）"),
    "car_repair": ('["shop"="car_repair"]', "汽修/贴膜店（玻璃膜买家）"),
    "works": ('["man_made"="works"]', "工厂/车间（工业锅炉买家）"),
}

if __name__ == "__main__":
    per = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    o.harvest(per_cat=per, workers=5)