// Record a ~75 s walkthrough of the explorer to a .webm (convert with ffmpeg afterwards).
// Usage: node scripts/record_demo.mjs <out_dir>
//   env CHROMIUM_PATH=/path/to/chrome   (optional: use an existing Chromium build)
// Needs the `playwright` npm package. Run `uv run evalsuite export-site` first.
import { chromium } from "playwright";
import path from "node:path";
import { pathToFileURL } from "node:url";

const outDir = process.argv[2] || "demo-out";
const site = pathToFileURL(path.resolve("site/index.html")).href;
const size = { width: 1280, height: 800 };
const browser = await chromium.launch(
  process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const ctx = await browser.newContext({ viewport: size, recordVideo: { dir: outDir, size } });
const page = await ctx.newPage();
const wait = (ms) => page.waitForTimeout(ms);
const smoothScroll = (sel, y) => page.$eval(sel, (el, y) => el.scrollTo({ top: y, behavior: "smooth" }), y);

// 1. Dataset tab: a gun-cue trap pair, then an ecosystem case with model verdicts.
await page.goto(site + "#version=v2&case=HP-104");
await page.waitForSelector("#case-detail .phone");
await wait(3500);
await page.selectOption("#filters select >> nth=3", "cue_trap");
await wait(1200);
for (const id of ["HP-103", "HP-102", "ED-141"]) {
  await page.click(`#case-list .row:has(.id:text-is("${id}"))`);
  await wait(3000);
}
await page.selectOption("#filters select >> nth=3", "");
await page.selectOption("#filters select >> nth=1", "ecosystem");
await wait(800);
await page.click('#case-list .row:has(.id:text-is("HP-121"))');
await wait(3500);
await page.mouse.wheel(0, 500);
await wait(3000);
await page.mouse.wheel(0, -500);

// 2. Twins: the buried-evidence travel vlog (same words, one sentence flipped).
await page.click('.tabs button[data-tab="twins"]');
await page.selectOption("#twin-select", "H2-P2");
await wait(1500);
await page.evaluate(() => document.querySelectorAll("#twin-view details").forEach((d) => (d.open = true)));
await page.mouse.wheel(0, 650);
await wait(2000);
for (const sel of ["#twin-view .twin:nth-child(2) pre", "#twin-view .twin:nth-child(3) pre"]) {
  if (await page.$(sel)) await smoothScroll(sel, 420);
}
await wait(4500);
await page.mouse.wheel(0, -650);

// 3. Replay: Claude Haiku on the hardest cases, then local open models (Qwen 7B, 3B) missing.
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
await replay("haiku", "4");
await replay("qwen2.5-7b", "3");
await replay("qwen2.5-3b", "8", { untilDone: false, ms: 9000 });
await ctx.close();
await browser.close();
console.log("recorded to", outDir);
