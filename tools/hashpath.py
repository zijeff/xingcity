#!/usr/bin/env python3
"""Obfuscated asset path derivation for com.hotgames.ik (libMyGame.so).

Recovered from AssetHash__toObfuscatedHashPath @ 0x273DEC8:

    <XXH8[0]>/<XXH8><MD5_32>

    XXH8   = uppercase hex (8 chars) of XXH32(rel_path, seed = 0)
    MD5_32 = uppercase hex (32 chars) of MD5(rel_path)
    bucket = first hex char of XXH8

The result is a 42-byte string: 1 (bucket) + 1 ('/') + 8 + 32.
Byte input is the UTF-8 encoding of the relative path without a trailing NUL.
"""
import hashlib
import sys

M32 = 0xFFFFFFFF
P1 = 0x9E3779B1
P2 = 0x85EBCA77
P3 = 0xC2B2AE3D
P4 = 0x27D4EB2F
P5 = 0x165667B1


def _rotl(x: int, r: int) -> int:
    return ((x << r) | (x >> (32 - r))) & M32


def _round(acc: int, lane: int) -> int:
    acc = (acc + lane * P2) & M32
    acc = _rotl(acc, 13)
    return (acc * P1) & M32


def _u32(b: bytes, i: int) -> int:
    return int.from_bytes(b[i:i + 4], "little")


def xxh32(data: bytes, seed: int = 0) -> int:
    n = len(data)
    i = 0
    if n >= 16:
        v1 = (seed + P1 + P2) & M32
        v2 = (seed + P2) & M32
        v3 = seed & M32
        v4 = (seed - P1) & M32
        while i + 16 <= n:
            v1 = _round(v1, _u32(data, i))
            v2 = _round(v2, _u32(data, i + 4))
            v3 = _round(v3, _u32(data, i + 8))
            v4 = _round(v4, _u32(data, i + 12))
            i += 16
        h = (_rotl(v1, 1) + _rotl(v2, 7) + _rotl(v3, 12) + _rotl(v4, 18)) & M32
    else:
        h = (seed + P5) & M32
    h = (h + n) & M32
    while i + 4 <= n:
        h = (h + _u32(data, i) * P3) & M32
        h = (_rotl(h, 17) * P4) & M32
        i += 4
    while i < n:
        h = (h + data[i] * P5) & M32
        h = (_rotl(h, 11) * P1) & M32
        i += 1
    h ^= h >> 15
    h = (h * P2) & M32
    h ^= h >> 13
    h = (h * P3) & M32
    h ^= h >> 16
    return h


def hashed_parts(rel_path: str):
    raw = rel_path.encode("utf-8")
    xxh = "%08X" % xxh32(raw, 0)
    md5 = hashlib.md5(raw).hexdigest().upper()
    return xxh, md5


def derive(rel_path: str) -> str:
    xxh, md5 = hashed_parts(rel_path)
    return "%s/%s%s" % (xxh[0], xxh, md5)


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: hashpath.py <rel/path> [more...]", file=sys.stderr)
        return 2
    for p in sys.argv[1:]:
        xxh, md5 = hashed_parts(p)
        print("%-60s -> %s/%s%s" % (p, xxh[0], xxh, md5))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
