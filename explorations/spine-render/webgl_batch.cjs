#!/usr/bin/env node
/**
 * Batch WebGL renderer (spine-webgl 3.7 in headless Chromium).
 * Renders every extra_res group / animation to H.264 MP4.
 *
 *   node webgl_batch.cjs --out ../../cg --jobs 4 --width 480 --fps 24
 */
const fs = require("fs");
const path = require("path");
const http = require("http");
const { spawn } = require("child_process");
const { chromium } = require("playwright");

const ROOT = path.resolve(__dirname, "..", "..");
const MIME = { ".html": "text/html", ".js": "application/javascript", ".json": "application/json",
  ".atlas": "text/plain", ".png": "image/png", ".jpg": "image/jpeg" };
const arg = (n, d) => { const i = process.argv.indexOf("--" + n); return i > -1 ? process.argv[i + 1] : d; };
const flag = (n) => process.argv.includes("--" + n);

function serve() {
  const server = http.createServer((req, res) => {
    const file = path.join(ROOT, decodeURIComponent(req.url.split("?")[0]));
    if (!file.startsWith(ROOT) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) {
      res.writeHead(404); res.end(); return;
    }
    res.writeHead(200, { "Content-Type": MIME[path.extname(file)] || "application/octet-stream" });
    fs.createReadStream(file).pipe(res);
  });
  return new Promise((r) => server.listen(0, "127.0.0.1", () => r(server)));
}

function readTasks() {
  const inv = path.join(ROOT, "remote/extra_res/live/_fetch_index.csv");
  const lines = fs.readFileSync(inv, "utf8").trim().split(/\r?\n/);
  const head = lines[0].split(",");
  const gi = head.indexOf("group"), ri = head.indexOf("rel_path"), si = head.indexOf("status");
  const groups = new Map();
  for (const line of lines.slice(1)) {
    const c = line.split(",");
    if (!["ok", "skip"].includes(c[si])) continue;
    if (!groups.has(c[gi])) groups.set(c[gi], path.posix.dirname(c[ri]));
  }
  const tasks = [];
  for (const [group, dir] of [...groups].sort()) {
    if (!fs.existsSync(path.join(ROOT, "remote/extra_res/live", dir, path.basename(group) + ".json"))) continue;
    for (const anim of ["a1", "a2", "a3", "a4"]) tasks.push({ group, dir, anim });
  }
  return tasks;
}

(async () => {
  const outdir = path.resolve(arg("out", path.join(ROOT, "cg")));
  const jobs = Number(arg("jobs", 4));
  const width = Number(arg("width", 480));
  const fps = Number(arg("fps", 24));
  const crf = arg("crf", "20");
  const cameraFile = arg("camera", "");
  const designW = Number(arg("designW", 640));
  const designH = Number(arg("designH", 1136));
  let camera = null;
  if (cameraFile) {
    camera = {};
    const lines = fs.readFileSync(cameraFile, "utf8").trim().split(/\r?\n/);
    const h = lines[0].split(",");
    for (const line of lines.slice(1)) {
      const c = line.split(",");
      camera[c[0]] = { scale: Number(c[1]), ox: Number(c[2]), oy: Number(c[3]) };
    }
  }
  const limit = Number(arg("limit", 0));
  const filter = arg("filter", "");
  let tasks = readTasks();
  if (filter) tasks = tasks.filter((t) => new RegExp(filter).test(t.group));
  if (limit) tasks = tasks.slice(0, limit);
  fs.mkdirSync(outdir, { recursive: true });

  const server = await serve();
  const port = server.address().port;
  const url = `http://127.0.0.1:${port}/explorations/spine-render/webgl/index.html`;
  const cached = process.env.CHROME_BIN || path.join(require("os").homedir(), "Library/Caches/ms-playwright/chromium-1248/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing");
  const exe = fs.existsSync(cached) ? cached : chromium.executablePath();
  const ffmpeg = require("@ffmpeg-installer/ffmpeg").path;

  console.log(`tasks=${tasks.length} jobs=${jobs} ${width}px ${fps}fps -> ${outdir}`);
  const results = [];
  let cursor = 0;
  const started = Date.now();

  async function worker(id) {
    const browser = await chromium.launch({ headless: true, executablePath: exe });
    while (true) {
      const i = cursor++;
      if (i >= tasks.length) break;
      const { group, dir, anim } = tasks[i];
      const name = path.posix.basename(group);
      const base = "/remote/extra_res/live/" + dir;
      const out = path.join(outdir, `${name}.${anim}.mp4`);
      const tmp = out + ".tmp.mp4";
      const t0 = Date.now();
      if (!flag("force") && fs.existsSync(out) && fs.statSync(out).size > 1024) {
        results.push({ group, anim, status: "skip", bytes: fs.statSync(out).size, ms: 0 });
        continue;
      }
      let page;
      try {
        page = await browser.newPage();
        let qs = "";
        if (camera && camera[group]) {
          const cam = camera[group];
          const pxPerUnit = width / designW;
          const sc = cam.scale * pxPerUnit;
          const x = (designW / 2 + cam.ox) * pxPerUnit;
          const y = cam.oy * pxPerUnit;
          const hgt = Math.round(designH * pxPerUnit / 2) * 2;
          qs = `fixedScale=${sc.toFixed(6)}&fixedX=${x.toFixed(3)}&fixedY=${y.toFixed(3)}&fixedH=${hgt}`;
        }
        await page.goto(url + (qs ? "?" + qs : ""), { waitUntil: "load" });
        const meta = await page.evaluate(([b, n, a, w]) => window.__setup(b, n, a, w), [base, name, anim, width]);
        const frames = Math.max(1, Math.round(meta.duration * fps));
        const ff = spawn(ffmpeg, ["-y", "-loglevel", "error",
          "-f", "image2pipe", "-framerate", String(fps), "-i", "-",
          "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", String(crf),
          "-pix_fmt", "yuv420p", "-movflags", "+faststart", tmp], { stdio: ["pipe", "ignore", "pipe"] });
        let ferr = "";
        ff.stderr.on("data", (d) => (ferr += d));
        const closed = new Promise((res, rej) => ff.on("close", (c) => c === 0 ? res() : rej(new Error("ffmpeg " + c + ": " + ferr.slice(-200)))));
        const dt = 1 / fps;
        for (let f = 0; f < frames; f++) {
          const dataUrl = await page.evaluate((d) => window.__frame(d), dt);
          const buf = Buffer.from(dataUrl.split(",")[1], "base64");
          if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once("drain", r));
        }
        ff.stdin.end();
        await closed;
        fs.renameSync(tmp, out);
        const bytes = fs.statSync(out).size;
        results.push({ group, anim, status: "ok", bytes, ms: Date.now() - t0 });
        if (i % 20 === 0) console.log(`[${results.filter(r => r.status === "ok").length}/${tasks.length}] ${name}.${anim} ${((Date.now() - started) / 60000).toFixed(1)}min`);
      } catch (e) {
        results.push({ group, anim, status: "fail", err: e.message.slice(0, 200), ms: Date.now() - t0 });
        console.error(`fail ${name}.${anim}: ${e.message.slice(0, 160)}`);
      } finally {
        if (page) await page.close().catch(() => {});
      }
    }
    await browser.close();
  }

  await Promise.all(Array.from({ length: jobs }, (_, k) => worker(k)));
  server.close();
  const ok = results.filter((r) => r.status === "ok");
  const fail = results.filter((r) => r.status === "fail");
  fs.writeFileSync(path.join(outdir, "_webgl_index.csv"),
    "group,anim,status,bytes,ms,err\n" + results.map((r) =>
      [r.group, r.anim, r.status, r.bytes || 0, r.ms || 0, (r.err || "").replace(/,/g, " ")].join(",")).join("\n"));
  console.log(`done ok=${ok.length} fail=${fail.length} in ${((Date.now() - started) / 60000).toFixed(1)}min`);
  if (fail.length) console.log("failed:", fail.slice(0, 10).map((f) => `${f.group}/${f.anim}`).join(", "));
})().catch((e) => { console.error("ERR", e.message); process.exit(1); });
