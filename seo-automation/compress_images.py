# -*- coding: utf-8 -*-
"""
零成本静态图压缩：JPEG 渐进式重编码 + 等比缩放，覆盖站点两份 assets。
- 宽幅首屏图（原宽 >=1600）上限 1600 / q78；其余卡图上限 900 / q72。
- progressive，optimize，4:2:0 子采样。
- 原图已在 backups/assets-orig-20261231 留存，可回滚。
用法: python compress_images.py [--dry]
"""
import glob
import os
import sys
from PIL import Image

ROOT = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(os.path.dirname(ROOT))
DIRS = [
    os.path.join(SITE, "dist-site", "assets"),
    os.path.join(SITE, "meridian-site-v2", "assets"),
]
LARGE_W = 1600
LARGE_Q = 78
NORMAL_W = 900
NORMAL_Q = 72
DRY = "--dry" in sys.argv


def process(path):
    im = Image.open(path)
    im = im.convert("RGB")
    w, h = im.size
    large = w >= LARGE_W
    max_w = LARGE_W if large else NORMAL_W
    q = LARGE_Q if large else NORMAL_Q
    if w > max_w:
        nw = max_w
        nh = round(h * max_w / w)
        im = im.resize((nw, nh), Image.LANCZOS)
    before = os.path.getsize(path)
    if not DRY:
        im.save(path, "JPEG", quality=q, progressive=True,
                optimize=True, subsampling=2)
    after = os.path.getsize(path)
    return before, after, im.size


def main():
    total_before = total_after = 0
    for d in DIRS:
        if not os.path.isdir(d):
            continue
        print(f"== {d}")
        for f in sorted(glob.glob(os.path.join(d, "*.jpg"))):
            b, a, size = process(f)
            total_before += b
            total_after += a
            print(f"  {os.path.basename(f):20s} {b/1024:7.1f} -> {a/1024:7.1f} KB  {size}")
    print(f"\nTOTAL {total_before/1024:.1f} -> {total_after/1024:.1f} KB "
          f"(-{(1-total_after/total_before)*100:.1f}%)")


if __name__ == "__main__":
    main()
