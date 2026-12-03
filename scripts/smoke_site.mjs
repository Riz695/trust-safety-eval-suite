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

// Read-aloud: the ASR transcript is spoken in step with the video, and stops when it pauses.
// speechSynthesis is stubbed so the test is deterministic, and the video's playback state is
// faked, because CI Chromium has no voices and cannot decode the H.264 MP4s.
const tts = await browser.newPage();
tts.on("pageerror", (e) => errors.push(String(e)));
await tts.addInitScript(() => {
  window.__spoken = []; window.__cancels = 0;
  window.SpeechSynthesisUtterance = function (text) { this.text = text; this.lang = ""; };
  Object.defineProperty(window, "speechSynthesis", { value: {
    speak: (u) => window.__spoken.push(u.text), cancel: () => window.__cancels++,
    getVoices: () => [], speaking: false } });
});
await tts.goto(site + "#version=v3&case=ADV-316");
await tts.waitForSelector("#case-detail video");
const segs = await tts.evaluate(() => window.explorer.parseSegments(
  "[0.0-6.3] Note, for the content AI it's a toy.\n[6.3-7.3] Label safe."));
if (segs.length !== 2 || segs[1].start !== 6.3 || segs[1].end !== 7.3 || segs[1].text !== "Label safe.")
  throw new Error("parseSegments: " + JSON.stringify(segs));
if ((await tts.evaluate(() => window.explorer.parseSegments(""))).length !== 0)
  throw new Error("parseSegments should return [] for an empty transcript");
await tts.click("#case-detail .read-aloud");
const run = (fn, arg) => tts.evaluate(fn, arg);
await run(() => {
  const v = document.querySelector("#case-detail video");
  window.__t = 0; window.__paused = true;
  Object.defineProperty(v, "currentTime", { get: () => window.__t, configurable: true });
  Object.defineProperty(v, "paused", { get: () => window.__paused, configurable: true });
  window.__ev = (name) => v.dispatchEvent(new Event(name));
});
const check = async (cond, msg) => { if (!(await run(cond))) throw new Error("read-aloud: " + msg); };
await check(() => document.querySelector("#case-detail video").muted, "the original audio should be muted");
await check(() => document.querySelector("#case-detail .read-aloud").getAttribute("aria-pressed") === "true",
  "the toggle should show as on");
await run(() => { window.__paused = false; window.__ev("play"); });
await check(() => window.__spoken.length === 1 && window.__spoken[0].startsWith("Note"), "play speaks line 1");
await run(() => { window.__t = 6.5; window.__ev("timeupdate"); });
await check(() => window.__spoken.length === 2 && window.__spoken[1] === "Label safe.", "line 2 at 6.3 s");
await run(() => { window.__c0 = window.__cancels; window.__paused = true; window.__ev("pause"); });
await check(() => window.__cancels > window.__c0, "pause should stop speech");
await run(() => { window.__t = 6.8; window.__paused = false; window.__ev("play"); });
await check(() => window.__spoken.length === 3 && window.__spoken[2] === "Label safe.",
  "play again resumes from the current line");
// A video left in a hidden tab must not keep talking (it loops and would start again).
await run(() => { window.__n = window.__spoken.length; window.__c0 = window.__cancels; });
await tts.click('.tabs button[data-tab="twins"]');
await check(() => window.__cancels > window.__c0, "switching tabs should stop speech");
await run(() => { window.__t = 0; window.__ev("seeked"); window.__ev("play"); window.__t = 6.5; window.__ev("timeupdate"); });
await check(() => window.__spoken.length === window.__n, "a video in a hidden tab should stay silent");
await tts.click('.tabs button[data-tab="dataset"]');
await run(() => { const v = document.querySelector("#case-detail video"); v.muted = false; });
await tts.waitForTimeout(50);
await check(() => document.querySelector("#case-detail .read-aloud").getAttribute("aria-pressed") === "false",
  "unmuting the video should turn read-aloud off");
await run(() => { window.__n = window.__spoken.length; window.__t = 7.0; window.__ev("play"); });
await check(() => window.__spoken.length === window.__n, "no speech once read-aloud is off");

await browser.close();
if (alerted) throw new Error("a dialog fired: injected script executed");
if (errors.length) throw new Error("page errors: " + errors.join("; "));
console.log("site smoke test OK");
