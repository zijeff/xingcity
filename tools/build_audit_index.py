#!/usr/bin/env python3
"""Build a static HTML audit index for the decrypted extra_res groups.

Reads the fetch inventory (default <root>/_fetch_index.csv), groups rows by
group name, parses Spine metadata and emits <root>/_audit/index.html.

    python3 tools/build_audit_index.py remote/extra_res/live
"""
import csv
import html
import json
import os
import sys


def parse_atlas(path):
    pages, size = [], None
    try:
        for line in open(path, encoding="utf-8", errors="replace"):
            line = line.strip()
            if not line:
                continue
            if line.startswith("size:"):
                size = line.split(":", 1)[1].strip()
            elif line.endswith(".png") and ":" not in line:
                pages.append(line)
    except OSError:
        pass
    return pages, size


def parse_spine(path):
    try:
        d = json.load(open(path, encoding="utf-8"))
    except Exception:
        return {}
    return {
        "version": (d.get("skeleton") or {}).get("spine", ""),
        "slots": len(d.get("slots") or []),
        "animations": sorted((d.get("animations") or {}).keys()),
    }


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "remote/extra_res/live"
    inv = sys.argv[2] if len(sys.argv) > 2 else os.path.join(root, "_fetch_index.csv")
    outdir = os.path.join(root, "_audit")
    os.makedirs(outdir, exist_ok=True)

    rows = [r for r in csv.DictReader(open(inv, encoding="utf-8"))
            if r["status"] in ("ok", "skip")]
    groups = {}
    for r in rows:
        groups.setdefault(r["group"], []).append(r)

    cards, total_bytes = [], 0
    for grp in sorted(groups):
        items = sorted(groups[grp], key=lambda r: r["rel_path"])
        pngs = [r for r in items if r["rel_path"].lower().endswith(".png")]
        jsons = [r for r in items if r["rel_path"].lower().endswith(".json")]
        atlases = [r for r in items if r["rel_path"].lower().endswith(".atlas")]
        gsize = sum(int(r["expected_size"]) for r in items)
        total_bytes += gsize
        meta = parse_spine(os.path.join(root, jsons[0]["rel_path"])) if jsons else {}
        pages, psize = (parse_atlas(os.path.join(root, atlases[0]["rel_path"]))
                        if atlases else ([], None))
        imgs = "".join(
            '<a href="../%(p)s"><img loading="lazy" src="../%(p)s" alt="%(p)s"></a>'
            % {"p": html.escape(r["rel_path"])} for r in pngs)
        anim = ", ".join(meta.get("animations", [])[:14]) or "—"
        cards.append("""
<div class="card" data-name="{name}">
  <h2>{name}</h2>
  <div class="meta">{n} files · {kb:.0f} KB · spine {ver} · slots {slots} · atlas {size} · pages {np}</div>
  <div class="anim">animations: {anim}</div>
  <div class="imgs">{imgs}</div>
</div>""".format(name=html.escape(grp), n=len(items), kb=gsize / 1024,
                 ver=html.escape(str(meta.get("version", "?"))),
                 slots=meta.get("slots", "?"),
                 size=html.escape(str(psize or "?")), np=len(pages),
                 anim=html.escape(anim), imgs=imgs))

    page = """<!doctype html><meta charset="utf-8">
<title>extra_res audit index</title>
<style>
body{{font-family:-apple-system,sans-serif;margin:20px;background:#111;color:#ddd}}
h1{{font-size:18px}} .sub{{color:#888;margin-bottom:12px}}
input{{padding:8px;width:340px;margin:8px 0 16px;background:#222;border:1px solid #444;color:#ddd}}
.card{{border:1px solid #333;border-radius:8px;padding:12px;margin:14px 0;background:#1a1a1a}}
.card h2{{font-size:14px;margin:0 0 6px;color:#fff}} .meta,.anim{{font-size:12px;color:#999}}
.imgs img{{max-width:420px;max-height:420px;margin:8px 8px 0 0;border:1px solid #333;border-radius:4px;background:#000}}
</style>
<h1>extra_res audit index</h1>
<div class="sub">{ng} groups · {nf} files · {mb:.1f} MB plaintext</div>
<input id="q" placeholder="filter group name..." oninput="filter()">
<div id="list">{cards}</div>
<script>
function filter(){{
  var q=document.getElementById('q').value.toLowerCase();
  document.querySelectorAll('.card').forEach(function(c){{
    c.style.display=c.dataset.name.toLowerCase().indexOf(q)>=0?'':'none';
  }});
}}
</script>""".format(ng=len(groups), nf=len(rows), mb=total_bytes / 1048576,
                    cards="".join(cards))
    path = os.path.join(outdir, "index.html")
    open(path, "w", encoding="utf-8").write(page)
    print("groups=%d files=%d bytes=%d" % (len(groups), len(rows), total_bytes))
    print("wrote", path)


if __name__ == "__main__":
    raise SystemExit(main())
