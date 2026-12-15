#!/usr/bin/env python3
"""Encoder / decoder for the "zbobv1" asset container used by com.hotgames.ik.

Format:    <payload> + b"zbobv1"
Cipher:    repeating 8-byte key, per-position XOR followed by 8-bit rotate-right
           by (position % 8) + 1.

    p[i] = ror8(c[i] ^ KEY[i % 8], (i % 8) + 1)
    c[i] = rol8(p[i], (i % 8) + 1) ^ KEY[i % 8]

Verified against the APK: decrypting assets/4/4779F0... yields extra_res3.json
and the plaintext MD5 matches the "hash" field stored in extra_res3.json.
"""
import itertools
import sys

SIGN = b"zbobv1"
KEY = bytes([0x78, 0x21, 0x7A, 0x40, 0x6F, 0x23, 0x62, 0x24])


def _ror8(v: int, n: int) -> int:
    n %= 8
    return ((v >> n) | (v << (8 - n))) & 0xFF


def _rol8(v: int, n: int) -> int:
    n %= 8
    return ((v << n) | (v >> (8 - n))) & 0xFF


def is_encrypted(data: bytes) -> bool:
    return data.endswith(SIGN)


def decrypt(data: bytes) -> bytes:
    if not data.endswith(SIGN):
        return data
    body = data[: -len(SIGN)]
    return bytes(
        _ror8(b ^ k, j + 1)
        for b, (j, k) in zip(body, itertools.cycle(enumerate(KEY)))
    )


def encrypt(data: bytes) -> bytes:
    if data.endswith(SIGN):
        return data
    body = bytes(
        _rol8(b, j + 1) ^ k
        for b, (j, k) in zip(data, itertools.cycle(enumerate(KEY)))
    )
    return body + SIGN


def main() -> int:
    args = sys.argv[1:]
    enc = False
    if args and args[0] in ("-e", "--encrypt"):
        enc = True
        args = args[1:]
    if len(args) < 2:
        print("usage: zbob.py [-e|--encrypt] <input.bin> <output.bin>", file=sys.stderr)
        return 2
    raw = open(args[0], "rb").read()
    out = encrypt(raw) if enc else decrypt(raw)
    open(args[1], "wb").write(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
