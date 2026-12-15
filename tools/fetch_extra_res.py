#!/usr/bin/env python3
"""Download extra_res Spine resource groups for com.hotgames.ik.

Reads an inventory produced by tools/extra_res_inventory.py, downloads each
`zbobv1` container, decrypts it in memory to verify plaintext size + MD5 against
the index, and stores:
  - decrypted plaintext files under `--dest` (for offline audit / Spine inspection), and/or
  - raw `zbobv1` containers named by `<cache_path>` under `--raw-cache-dir`
    (ready to be packed as `extra_res2/` and pushed to `/data/data/com.hotgames.ik/files/`).

Examples:
    # 1) Build raw extra_res2/ directory for in-game native playback
    python3 tools/fetch_extra_res.py \
        --inventory data/inventory_live.csv \
        --raw-cache-dir extra_res2 --jobs 8

    # 2) Download & decrypt plaintext assets for offline audit
    python3 tools/fetch_extra_res.py \
        --inventory data/inventory_live.csv \
        --dest remote/extra_res/live --jobs 8
"""
import argparse
import concurrent.futures
import csv
import hashlib
import os
import re
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zbob import decrypt, is_encrypted  # noqa: E402

UA = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 extra-res-audit/1.0"


def md5_file(path, chunk=1 << 20):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def http_get(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read()


def atomic_write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def check_existing_raw(path, exp_size, exp_md5):
    if not os.path.isfile(path) or os.path.getsize(path) != exp_size + 6:
        return False
    raw = open(path, "rb").read()
    if not is_encrypted(raw):
        return False
    plain = decrypt(raw)
    return len(plain) == exp_size and hashlib.md5(plain).hexdigest() == exp_md5


def check_existing_plain(path, exp_size, exp_md5):
    return (os.path.isfile(path)
            and os.path.getsize(path) == exp_size
            and md5_file(path) == exp_md5)


def fetch_one(row, dest, raw_cache_dir, timeout, retries):
    rel = row["rel_path"]
    cache_rel = row["cache_path"]
    url = row["remote_url"]
    exp_size = int(row["size"])
    exp_md5 = row["md5"].lower()
    plain_path = os.path.join(dest, rel) if dest else None
    raw_path = os.path.join(raw_cache_dir, cache_rel) if raw_cache_dir else None
    started = time.time()
    result = {"rel_path": rel, "cache_path": cache_rel, "group": row["group"],
              "url": url, "expected_size": exp_size, "expected_md5": exp_md5,
              "raw_bytes": "", "plain_bytes": "", "plain_md5": "",
              "status": "", "attempts": 0, "elapsed_s": "", "error": ""}

    plain_ok = (not plain_path) or check_existing_plain(plain_path, exp_size, exp_md5)
    raw_ok = (not raw_path) or check_existing_raw(raw_path, exp_size, exp_md5)
    if plain_ok and raw_ok:
        result.update(status="skip", raw_bytes=exp_size + 6,
                      plain_bytes=exp_size, plain_md5=exp_md5,
                      elapsed_s="%.2f" % (time.time() - started))
        return result

    last_err = ""
    for attempt in range(1, retries + 1):
        result["attempts"] = attempt
        try:
            code, raw = http_get(url, timeout)
            if code != 200:
                raise RuntimeError("HTTP %s" % code)
            if not is_encrypted(raw):
                raise RuntimeError("missing zbobv1 trailer (%d bytes)" % len(raw))
            plain = decrypt(raw)
            if len(plain) != exp_size:
                raise RuntimeError("size %d != expected %d" % (len(plain), exp_size))
            got = hashlib.md5(plain).hexdigest()
            if got != exp_md5:
                raise RuntimeError("md5 %s != expected %s" % (got, exp_md5))
            if plain_path:
                atomic_write(plain_path, plain)
            if raw_path:
                atomic_write(raw_path, raw)
            result.update(status="ok", raw_bytes=len(raw),
                          plain_bytes=len(plain), plain_md5=got,
                          elapsed_s="%.2f" % (time.time() - started))
            return result
        except Exception as exc:  # noqa: BLE001 - report per file
            last_err = "%s: %s" % (type(exc).__name__, exc)
            if attempt < retries:
                time.sleep(min(8, 2 ** (attempt - 1)))
    result.update(status="fail", error=last_err,
                  elapsed_s="%.2f" % (time.time() - started))
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inventory", required=True, help="CSV inventory (e.g. data/inventory_live.csv)")
    ap.add_argument("--dest", default=None,
                    help="Directory for decrypted plaintext assets (default: remote/extra_res/live unless --raw-cache-dir is set)")
    ap.add_argument("--raw-cache-dir", default=None,
                    help="Directory for raw zbobv1 files under <cache_path> (e.g. extra_res2 for device push)")
    ap.add_argument("--filter", default="", help="regex on rel_path/group")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--timeout", type=float, default=60.0)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    dest = args.dest
    if dest is None and args.raw_cache_dir is None:
        dest = "remote/extra_res/live"

    rows = list(csv.DictReader(open(args.inventory, encoding="utf-8")))
    if args.filter:
        rx = re.compile(args.filter)
        rows = [r for r in rows if rx.search(r["rel_path"]) or rx.search(r["group"])]
    if args.limit:
        rows = rows[: args.limit]
    total_bytes = sum(int(r["size"]) for r in rows)
    print("candidates=%d  plaintext=%.2f MB  dest=%s  raw_cache_dir=%s  jobs=%d" % (
        len(rows), total_bytes / 1048576, dest or "-", args.raw_cache_dir or "-", args.jobs),
        file=sys.stderr)
    if args.dry_run:
        for r in rows[:10]:
            print("  %s -> %s  %d B  %s" % (
                r["rel_path"], r["cache_path"], int(r["size"]), r["remote_url"]))
        print("(dry-run, %d rows)" % len(rows))
        return 0

    if dest:
        os.makedirs(dest, exist_ok=True)
    if args.raw_cache_dir:
        os.makedirs(args.raw_cache_dir, exist_ok=True)
    index_path = os.path.join(dest, "_fetch_index.csv") if dest else None

    results = []
    done = 0
    t0 = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = [pool.submit(fetch_one, r, dest, args.raw_cache_dir, args.timeout, args.retries)
                   for r in rows]
        for fut in concurrent.futures.as_completed(futures):
            res = fut.result()
            results.append(res)
            done += 1
            print("[%d/%d] %-9s %s" % (done, len(rows), res["status"],
                                       res["rel_path"]), file=sys.stderr)
            if res["status"] == "fail":
                print("        %s" % res["error"], file=sys.stderr)

    if index_path:
        fields = ["rel_path", "cache_path", "group", "url", "expected_size", "expected_md5",
                  "raw_bytes", "plain_bytes", "plain_md5", "status", "attempts",
                  "elapsed_s", "error"]
        with open(index_path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            for res in sorted(results, key=lambda x: x["rel_path"]):
                w.writerow(res)

    ok = sum(1 for r in results if r["status"] in ("ok", "skip"))
    fail = [r for r in results if r["status"] == "fail"]
    got_bytes = sum(int(r["plain_bytes"] or 0) for r in results)
    print("\ndone: ok=%d fail=%d bytes=%.2f MB in %.1fs"
          % (ok, len(fail), got_bytes / 1048576, time.time() - t0), file=sys.stderr)
    if index_path:
        print("index:", index_path)
    return 1 if fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
