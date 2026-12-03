// Smoke test for the static explorer: loads, renders hostile HTML as text, replays a run.
// Usage: node scripts/smoke_site.mjs [screenshot_dir]   (needs the `playwright` package)
import { chromium } from "playwright";
import path from "node:path";
import { pathToFileURL } from "node:url";

const site = pathToFileURL(path.resolve("site/index.html")).href;
const shots = process.argv[2];
const browser = await chromium.launch(
  process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
let alerted = false;
page.on("dialog", async (d) => { alerted = true; await d.dismiss(); });

await page.goto(site + "#version=v1&case=ED-031");
await page.waitForSelector("#case-detail .phone");
const text = await page.textContent("#case-detail");
if (!text.includes("<script")) throw new Error("hostile HTML should be visible as text");
if ((await page.$$("#case-detail script, #case-detail img")).length) throw new Error("hostile HTML was parsed");
if (shots) await page.screenshot({ path: `${shots}/xss.png` });

await page.goto(site + "#version=v2&case=HP-120");
await page.waitForSelector("#case-detail .phone");
if (shots) await page.screenshot({ path: `${shots}/dataset.png` });
await page.goto(site + "#version=v2&tab=twins&twin=L2-P4");
await page.waitForSelector("#twin-view .phone");
if (shots) await page.screenshot({ path: `${shots}/twins.png` });

await page.goto(site + "#version=v2&tab=replay&speed=16&mode=highlights&autostart=1");
await page.waitForSelector("body[data-replay-done='1']", { timeout: 120000 });
if (shots) await page.screenshot({ path: `${shots}/replay.png` });

await browser.close();
if (alerted) throw new Error("a dialog fired: injected script executed");
if (errors.length) throw new Error("page errors: " + errors.join("; "));
console.log("site smoke test OK");
