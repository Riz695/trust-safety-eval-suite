// Record a ~90 s walkthrough of the explorer to a .webm (convert with ffmpeg afterwards).
// Usage: node scripts/record_demo.mjs <out_dir>
//   env CHROMIUM_PATH=/path/to/chrome   (optional: use an existing Chromium build)
//   env WEBM_DIR=/path/to/webm          (optional: VP9 copies of the v3 videos, see below)
//   env SPEECH_LOG=/path/to/speech.json (optional: log of "Read aloud" speech, for
//                                        scripts/demo_audio.py to turn into an audio track)
// Needs the `playwright` npm package. Run `uv run evalsuite export-site` first.
//
// Playwright's bundled Chromium cannot decode H.264, so the v3 MP4s do not play in it.
// With WEBM_DIR set, every request for a v3 video is answered with <WEBM_DIR>/<id>.webm
// instead; make those with ffmpeg (-c:v libvpx-vp9). The published site is unchanged.
import { chromium } from "playwright";
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const outDir = process.argv[2] || "demo-out";
const site = pathToFileURL(path.resolve("site/index.html")).href;
const size = { width: 1280, height: 800 };
const browser = await chromium.launch(
  process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const ctx = await browser.newContext({ viewport: size, recordVideo: { dir: outDir, size } });
if (process.env.WEBM_DIR) {
  await ctx.route(/\/videos\/v3\/[^/]+\.mp4$/, (route) => {
    const id = path.basename(new URL(route.request().url()).pathname, ".mp4");
    const file = path.join(process.env.WEBM_DIR, id + ".webm");
    if (!fs.existsSync(file)) return route.abort();
    return route.fulfill({ status: 200, contentType: "video/webm", body: fs.readFileSync(file) });
  });
}
// Log every speechSynthesis call, timed from the start of the recording.
const t0 = Date.now();
await ctx.addInitScript((t0) => {
  window.__speech = [];
  const s = window.speechSynthesis;
  if (!s) return;
  const speak = s.speak.bind(s), cancel = s.cancel.bind(s);
  const now = () => (Date.now() - t0) / 1000;
  s.speak = (u) => { window.__speech.push({ type: "speak", t: now(), text: u.text, lang: u.lang }); speak(u); };
  s.cancel = () => { window.__speech.push({ type: "cancel", t: now() }); cancel(); };
}, t0);
const speech = [];
const page = await ctx.newPage();
const wait = (ms) => page.waitForTimeout(ms);
const play = (sel) => page.$eval(sel, (v) => { v.currentTime = 0; return v.play(); });
const pause = (sel) => page.$eval(sel, (v) => v.pause());
const collect = async () => speech.push(...(await page.evaluate(() => window.__speech.splice(0))));

// 1. Dataset tab, golden set v3: a real video, then "Read aloud" speaks what speech
//    recognition heard, in step with the video. ED-326: a pistol with an orange tip and a
//    spoken "it's real and it's loaded" threat.
await page.goto(site + "#version=v3&case=ED-326");
await page.waitForSelector("#case-detail .phone video");
await wait(2000);
await page.click("#case-detail .read-aloud");
await wait(800);
await play("#case-detail video");
await wait(6000);
await page.mouse.move(900, 500);
await page.mouse.wheel(0, 700);
await wait(4000);
await page.mouse.wheel(0, -700);
//    ED-322: a Tagalog threat that Whisper heard as Malay. Pausing the video stops the
//    speech; playing again restarts the line.
await page.click('#case-list .row:has(.id:text-is("ED-322"))');
await wait(1000);
await play("#case-detail video");
await wait(2600);
await pause("#case-detail video");
await wait(1800);
await page.$eval("#case-detail video", (v) => v.play());
await wait(9500);
await page.mouse.wheel(0, 700);
await wait(4000);
await page.mouse.wheel(0, -700);

// 2. Twins: same footage, one spoken line differs (film armourer vs. a threat). Each twin
//    is read aloud in turn, then reading is switched off for the replay.
await page.click('.tabs button[data-tab="twins"]');
await page.selectOption("#twin-select", "V3-P28");
await wait(800);
await play("#twin-view .twin:nth-of-type(1) video");
await wait(7000);
await pause("#twin-view .twin:nth-of-type(1) video");
await play("#twin-view .twin:nth-of-type(2) video");
await wait(5500);
await pause("#twin-view .twin:nth-of-type(2) video");
await page.click("#twin-view .read-aloud >> nth=0");
await page.mouse.wheel(0, 600);
await wait(3000);
await page.mouse.wheel(0, -600);
await collect();

// 3. Replay: Claude Opus judging from the video, then Qwen2.5-VL 7B on the same videos.
await page.click('.tabs button[data-tab="replay"]');
const runs = await page.$$eval("#run-select option", (os) => os.map((o) => o.value));
async function replay(match, speed, { untilDone = true, ms = 0 } = {}) {
  const run = runs.find((r) => r.includes(match));
  if (!run) return;
  await page.evaluate(() => delete document.body.dataset.replayDone);
  await page.selectOption("#run-select", run);
  await page.selectOption("#replay-speed", speed);
  await page.click("#replay-start");
  if (untilDone) {
    await page.waitForSelector("body[data-replay-done='1']", { timeout: 180000 });
    await wait(2500);
  } else {
    await wait(ms);
  }
}
await replay("claude-opus-5-5-video", "4");
await replay("qwen2.5-vl-7b-video", "8");
await collect();
await ctx.close();
await browser.close();
if (process.env.SPEECH_LOG) fs.writeFileSync(process.env.SPEECH_LOG, JSON.stringify(speech, null, 1));
console.log("recorded to", outDir);
