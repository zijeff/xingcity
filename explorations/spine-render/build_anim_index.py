#!/usr/bin/env python3
"""Build a static HTML preview page for rendered animation clips.

Reads the index.csv written by render_batch.cjs and emits index.html with one
card per resource group, each holding playable <video> elements.

    python3 explorations/spine-render/build_anim_index.py cg
"""
import csv
import html
import os
import sys
from collections import OrderedDict


def _load_rows(root, idx):
    if os.path.isfile(idx):
        rows = list(csv.DictReader(open(idx, encoding="utf-8")))
        if rows and "file" in rows[0]:
            return [r for r in rows if r.get("status") in ("ok", "skip")
                    and os.path.isfile(os.path.join(root, r["file"]))]
    # Fallback: scan rendered *.mp4 files directly (compatible with webgl_batch.cjs output)
    scanned = []
    for fn in sorted(os.listdir(root)):
        if not fn.endswith(".mp4"):
            continue
        stem = fn[:-4]
        if "." not in stem:
            continue
        name, anim = stem.rsplit(".", 1)
        full = os.path.join(root, fn)
        scanned.append({"group": name, "anim": anim, "status": "ok",
                        "bytes": str(os.path.getsize(full)), "file": fn})
    return scanned


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "cg"
    idx = sys.argv[2] if len(sys.argv) > 2 else os.path.join(root, "index.csv")
    rows = _load_rows(root, idx)
    groups = OrderedDict()
    for r in rows:
        groups.setdefault(r["group"].split("/")[-1], []).append(r)

    cards = []
    total = 0
    for name, items in groups.items():
        items.sort(key=lambda r: r["anim"])
        videos = "".join(
            '<figure><figcaption>%s · %.1f MB</figcaption>'
            '<video src="%s" controls loop muted playsinline preload="metadata"></video></figure>'
            % (html.escape(r["anim"]), int(r["bytes"]) / 1048576, html.escape(r["file"]))
            for r in items)
        gb = sum(int(r["bytes"]) for r in items)
        total += gb
        cards.append(
            '<div class="card" data-name="%s"><h2>%s</h2>'
            '<div class="meta">%d clips · %.1f MB · %s</div>'
            '<div class="vids">%s</div></div>'
            % (html.escape(name), html.escape(name), len(items), gb / 1048576,
               html.escape(items[0]["group"].rsplit("/", 1)[0]), videos))

    page = """<!doctype html><meta charset="utf-8">
<title>animation preview</title>
<style>
body{font-family:-apple-system,sans-serif;margin:20px;background:#111;color:#ddd}
h1{font-size:18px}.sub{color:#888;margin-bottom:12px}
input{padding:8px;width:340px;margin:8px 0 16px;background:#222;border:1px solid #444;color:#ddd}
.card{border:1px solid #333;border-radius:8px;padding:12px;margin:14px 0;background:#1a1a1a}
.card h2{font-size:14px;margin:0 0 6px;color:#fff}
.meta{font-size:12px;color:#999;margin-bottom:8px}
.vids{display:flex;flex-wrap:wrap;gap:12px}
figure{margin:0}
figcaption{font-size:12px;color:#888;margin-bottom:4px}
video{width:240px;border:1px solid #333;border-radius:4px;background:#000}
</style>
<h1>animation preview</h1>
<div class="sub">%d groups · %d clips · %.1f MB</div>
<input id="q" placeholder="filter group name..." oninput="filter()">
<div id="list">%s</div>
<script>
function filter(){var q=document.getElementById('q').value.toLowerCase();
document.querySelectorAll('.card').forEach(function(c){
 c.style.display=c.dataset.name.toLowerCase().indexOf(q)>=0?'':'none';});}
</script>""" % (len(groups), len(rows), total / 1048576, "".join(cards))

    out = os.path.join(root, "index.html")
    open(out, "w", encoding="utf-8").write(page)
    print("groups=%d clips=%d -> %s" % (len(groups), len(rows), out))


if __name__ == "__main__":
    raise SystemExit(main())
