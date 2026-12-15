#!/usr/bin/env node
/**
 * Reference renderer: spine-webgl 3.7 in headless Chromium via Playwright.
 *
 *   node webgl_render.cjs --group General/HeroMemorySpine/general_71_memory1 \
 *        --anim a1 --width 480 --fps 24 --out /tmp/webgl.mp4
 */
const fs = require("fs");
const path = require("path");
const http = require("http");
const { spawn } = require("child_process");
const { chromium } = require("playwright");

const ROOT = path.resolve(__dirname, "..", "..");
const MIME = { ".html": "text/html", ".js": "application/javascript", ".json": "application/json",
  ".atlas": "text/plain", ".png": "image/png", ".jpg": "image/jpeg", ".mp4": "video/mp4" };

function arg(name, def) {
  const i = process.argv.indexOf("--" + name);
  return i > -1 ? process.argv[i + 1] : def;
}
const flag = (n) => process.argv.includes("--" + n);

function serve() {
  const server = http.createServer((req, res) => {
    const p = decodeURIComponent(req.url.split("?")[0]);
    const file = path.join(ROOT, p);
    if (!file.startsWith(ROOT) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) {
      res.writeHead(404); res.end("not found"); return;
    }
    res.writeHead(200, { "Content-Type": MIME[path.extname(file)] || "application/octet-stream" });
    fs.createReadStream(file).pipe(res);
  });
  return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve(server)));
}

(async () => {
  const group = arg("group"); // e.g. General/HeroMemorySpine/general_71_memory1
  const name = group.split("/").pop();
  const base = "/remote/extra_res/live/" + group.split("/").slice(0, -1).join("/");
  const anim = arg("anim", "a1");
  const width = Number(arg("width", 480));
  const fps = Number(arg("fps", 24));
  const seconds = Number(arg("seconds", 0));
  const out = arg("out", `/tmp/${name}.${anim}.webgl.mp4`);
  const server = await serve();
  const port = server.address().port;

  const cached = process.env.CHROME_BIN || path.join(require("os").homedir(), "Library/Caches/ms-playwright/chromium-1248/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing");
  const exe = fs.existsSync(cached) ? cached : chromium.executablePath();
  const browser = await chromium.launch({ headless: true, executablePath: exe });
  const page = await browser.newPage();
  page.on("console", (m) => { if (m.type() === "error") console.error("page:", m.text()); });
  try {
    const pagePath = arg("page", "index.html");
    const qs = arg("query", "");
    await page.goto(`http://127.0.0.1:${port}/explorations/spine-render/webgl/${pagePath}${qs ? "?" + qs : ""}`);
    const meta = await page.evaluate(([b, n, a, w]) => window.__setup(b, n, a, w),
      [base, name, anim, width]);
    const iso = arg("isolate", "");
    if (iso) await page.evaluate((names) => window.__isolate(names), iso.split(","));
    const hide = arg("hide", "");
    if (hide) await page.evaluate((names) => window.__hide(names), hide.split(","));
    const frames = Math.max(1, Math.round((seconds || meta.duration) * fps));
    console.error(`meta ${JSON.stringify(meta)} frames=${frames}`);

    const ffmpeg = require("@ffmpeg-installer/ffmpeg").path;
    const ff = spawn(ffmpeg, ["-y", "-loglevel", "error",
      "-f", "image2pipe", "-framerate", String(fps), "-i", "-",
      "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
      "-pix_fmt", "yuv420p", "-movflags", "+faststart", out], { stdio: ["pipe", "ignore", "inherit"] });
    const closed = new Promise((res, rej) => ff.on("close", (c) => c === 0 ? res() : rej(new Error("ffmpeg " + c))));

    const dt = 1 / fps;
    for (let i = 0; i < frames; i++) {
      const dataUrl = await page.evaluate((d) => window.__frame(d), dt);
      const buf = Buffer.from(dataUrl.split(",")[1], "base64");
      if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once("drain", r));
    }
    ff.stdin.end();
    await closed;
    console.log(`ok ${name}/${anim} ${meta.width}x${meta.height} frames=${frames} -> ${out}`);
  } finally {
    await browser.close();
    server.close();
  }
})().catch((e) => { console.error("ERR", e.message); process.exit(1); });
