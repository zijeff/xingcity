#!/usr/bin/env python3
"""Patch the unlock gate in libMyGame.so inside the APK (byte-level, no deps).

Target: XZHeroVideoListCell::onTouchEnded (lib/arm64-v8a/libMyGame.so)
  0xAD6068  B.GE -> B   (0x540002AA -> 0x14000054)
  0xAD610C  B.GE -> B   (0x54001BEA -> 0x1400037C)

Usage:
    python3 tools/patch_apk.py path/to/com.hotgames.ik_3.3.39.apk /tmp/patched.apk
Then align & sign, e.g. with uber-apk-signer (bundles zipalign):
    java -jar uber-apk-signer.jar -a /tmp/patched.apk -o /tmp/signed
Or with Android SDK build-tools (libMyGame.so is STORED, so 4 KB page alignment is required):
    zipalign -p -f 4 /tmp/patched.apk /tmp/patched-aligned.apk
    apksigner sign --ks debug.keystore /tmp/patched-aligned.apk
"""
import sys
import zipfile

TARGET = "lib/arm64-v8a/libMyGame.so"
PATCHES = {
    0xAD6068: (bytes.fromhex("aa020054"), bytes.fromhex("54000014")),  # B.GE -> B
    0xAD610C: (bytes.fromhex("ea1b0054"), bytes.fromhex("7c030014")),  # B.GE -> B
    # XZCommonVideoListCell::onTouchEnded (0x103DE3C):
    #   CBZ W8, show_unlock_tip  ->  NOP, so the "locked" flag never diverts to the tip
    0x103DE98: (bytes.fromhex("28040034"), bytes.fromhex("1f2003d5")),
    # XZCommonVideoListCell update: B.LS (no matching "unlocked" entry) -> B to the
    # unlocked visual block at 0x103CCC0, so every cell renders bright/unlocked.
    0x103CC20: (bytes.fromhex("49130054"), bytes.fromhex("28000014")),
}


def _is_v1_sig_entry(name: str) -> bool:
    if not name.startswith("META-INF/"):
        return False
    upper = name.upper()
    return upper == "META-INF/MANIFEST.MF" or upper.endswith((".SF", ".RSA", ".DSA", ".EC"))


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    src, dst = sys.argv[1], sys.argv[2]
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
        patched = 0
        for info in zin.infolist():
            if _is_v1_sig_entry(info.filename):
                continue
            data = zin.read(info.filename)
            if info.filename == TARGET:
                buf = bytearray(data)
                for off, (old, new) in PATCHES.items():
                    cur = bytes(buf[off:off + 4])
                    if cur != old:
                        raise SystemExit("unexpected bytes at 0x%X: %s" % (off, cur.hex()))
                    buf[off:off + 4] = new
                    patched += 1
                    print("patched 0x%X: %s -> %s" % (off, old.hex(), new.hex()))
                data = bytes(buf)
            # keep original compression type (STORED libs must stay uncompressed)
            zout.writestr(info, data)
    print("done: %d patches -> %s" % (patched, dst))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
