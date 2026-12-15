#!/usr/bin/env python3
"""Build a CSV inventory of the extra_res Spine resource groups.

Input: decrypted extra_res3.json (see tools/zbob.py).
Output: inventory.csv (one row per remote file) and groups.csv (per group).

Remote URL rule (XZHeroVideoDownloadingView__download @ 0xB21F20):
    ob  -> https://cdn.kowfan.xyz/images/extra_res/Android/<bucket>/<XXH8><MD5_32>
    not ob -> https://cdn.kowfan.xyz/images/extra_res/Android/<rel_path>
All entries in the current index have ob == true.
"""
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hashpath import derive  # noqa: E402

BASE = "https://cdn.kowfan.xyz/images/extra_res/Android/"
CATEGORY = {
    "HeroMemorySpine": "hero",
    "DragonMemorySpine": "dragon",
    "SoldierMemorySpine": "soldier",
    "ActivityMemorySpine": "activity",
}


def main() -> int:
    if len(sys.argv) < 4:
        print("usage: extra_res_inventory.py <extra_res3.json> <outdir> <tag>",
              file=sys.stderr)
        return 2
    index_path, outdir, tag = sys.argv[1:4]
    os.makedirs(outdir, exist_ok=True)
    data = json.load(open(index_path, encoding="utf-8"))

    inv_path = os.path.join(outdir, "inventory_%s.csv" % tag)
    grp_path = os.path.join(outdir, "groups_%s.csv" % tag)
    total = 0
    nrows = 0
    with open(inv_path, "w", newline="", encoding="utf-8") as fi:
        w = csv.writer(fi)
        w.writerow(["group", "category", "rel_path", "ext", "type", "ob",
                    "size", "md5", "remote_url", "cache_path", "local_path"])
        for group, items in data.items():
            parts = group.split("/")
            category = CATEGORY.get(parts[1] if len(parts) > 1 else "", "other")
            for rel, meta in items.items():
                hashed = derive(rel)
                url = BASE + hashed
                ext = rel.rsplit(".", 1)[-1].lower()
                w.writerow([group, category, rel, ext, meta.get("type", ""),
                            meta.get("ob", ""), meta.get("size", 0),
                            meta.get("hash", ""), url, hashed,
                            "remote/extra_res/%s/%s" % (tag, rel)])
                total += int(meta.get("size", 0))
                nrows += 1

    with open(grp_path, "w", newline="", encoding="utf-8") as fg:
        wg = csv.writer(fg)
        wg.writerow(["group", "category", "files", "bytes",
                     "json", "atlas", "png"])
        for group, items in sorted(data.items()):
            parts = group.split("/")
            category = CATEGORY.get(parts[1] if len(parts) > 1 else "", "other")
            exts = [r.rsplit(".", 1)[-1].lower() for r in items]
            wg.writerow([group, category, len(items),
                         sum(int(v.get("size", 0)) for v in items.values()),
                         exts.count("json"), exts.count("atlas"),
                         exts.count("png")])

    print("groups=%d files=%d bytes=%d (%.1f MB)" % (
        len(data), nrows, total, total / 1048576))
    print("wrote", inv_path)
    print("wrote", grp_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
