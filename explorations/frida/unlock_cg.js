// Frida script: bypass the local unlock gate of XZHeroVideoListCell.
//
// Usage:
//   frida -U -f com.hotgames.ik -l tools/frida/unlock_cg.js --no-pause
//
// The gate lives in XZHeroVideoListCell::onTouchEnded (libMyGame.so, 0xAD5C44):
//   * 0xAD6068  B.GE  -> taken when playerStat(+0xC0) >= required  (else popup)
//   * 0xAD610C  B.GE  -> taken when playerStat(+0x144) >= required (else popup)
// We turn both conditional branches into unconditional B, so the checks always
// pass and execution continues to the cooldown/playback path.

const OFFSETS = [0xAD6068, 0xAD610C];

function patchBCond(mod, off) {
  const addr = mod.base.add(off);
  const ins = addr.readU32();
  // B.cond: 0101 0100 imm19 0 cond  -> (ins & 0xFF000010) === 0x54000000
  if ((ins & 0xFF000010) !== 0x54000000) {
    console.log(`[!] 0x${off.toString(16)}: unexpected insn 0x${ins.toString(16)}`);
    return;
  }
  let imm19 = (ins >> 5) & 0x7FFFF;
  if (imm19 & (1 << 18)) imm19 -= 1 << 19;
  const neu = (0x14000000 | ((imm19 << 2) & 0x3FFFFFF)) >>> 0;
  Memory.patchCode(addr, 4, (code) => code.writeU32(neu));
  console.log(`[+] 0x${off.toString(16)}: 0x${ins.toString(16)} -> 0x${neu.toString(16)} (B 0x${addr.add(imm19 * 4).sub(mod.base).toString(16)})`);
}

function patchAll(mod) {
  console.log(`[*] libMyGame.so base = ${mod.base}`);
  OFFSETS.forEach((off) => patchBCond(mod, off));

  Interceptor.attach(mod.base.add(0xAD5C44), {
    onEnter() {
      console.log('[*] XZHeroVideoListCell::onTouchEnded hit (unlock gate bypassed)');
    },
  });
}

function waitForModule() {
  const existing = Process.findModuleByName('libMyGame.so');
  if (existing) {
    patchAll(existing);
    return;
  }
  const timer = setInterval(() => {
    const mod = Process.findModuleByName('libMyGame.so');
    if (mod) {
      clearInterval(timer);
      patchAll(mod);
    }
  }, 200);
}

setImmediate(waitForModule);
