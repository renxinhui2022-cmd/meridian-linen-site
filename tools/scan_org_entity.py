# -*- coding: utf-8 -*-
import os, re, json, glob, io, sys

root = r"C:\Users\Administrator\Doubao\chats\2026-12-09\new-chat\dist-site"
files = sorted(glob.glob(os.path.join(root, "*.html")))

def walk(node, out):
    if isinstance(node, dict):
        if "@graph" in node:
            for g in node["@graph"]:
                walk(g, out)
        else:
            out.append(node)
    elif isinstance(node, list):
        for x in node:
            walk(x, out)

def org_keys(org):
    if not isinstance(org, dict):
        return set()
    keys = set(org.keys())
    return keys

missing_list = []
for f in files:
    h = io.open(f, encoding="utf-8").read()
    blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', h, re.S)
    org = None
    for b in blocks:
        try:
            d = json.loads(b)
            items = []
            walk(d, items)
            for it in items:
                if it.get("@type") == "Organization":
                    org = it
        except Exception:
            pass
    if org is None:
        print(f"{os.path.basename(f):42s} NO-ORG")
        continue
    keys = org_keys(org)
    want = {"address", "contactPoint", "description"}
    miss = sorted(want - keys)
    flag = "OK" if not miss else "MISS " + ",".join(miss)
    print(f"{os.path.basename(f):42s} {flag}")
    if miss:
        missing_list.append((os.path.basename(f), miss))

print("\n--- summary ---")
print("pages missing:", len(missing_list))
for n, m in missing_list:
    print(n, m)
