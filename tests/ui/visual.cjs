/* Optional Chromium check against an isolated local fixture; no browser download. */
"use strict";

const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { mkdirSync } = require("node:fs");
const path = require("node:path");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright-core");

const root = path.resolve(__dirname, "../..");
const token = "visual-test-token";
const engine = process.env.BROWSER_PATH;
if (!engine) throw Error("Set BROWSER_PATH to an installed Chrome or Edge executable.");

const fixture = [
  "from datetime import date",
  "from pathlib import Path",
  "from tempfile import TemporaryDirectory",
  "from werkzeug.serving import make_server",
  "from scripts.local_demo import create_demo",
  "with TemporaryDirectory(prefix='dellivery-visual-') as tmp:",
  "    app, _, _ = create_demo(Path(tmp) / 'fixture.sqlite3', testing=True, ops_token='visual-test-token', clock=lambda: date(2027, 1, 4))",
  "    with make_server('127.0.0.1', 0, app, threaded=True) as server:",
  "        print('READY', server.server_port, flush=True)",
  "        server.serve_forever()",
].join("\n");

const server = spawn(process.env.PYTHON || "python", ["-u", "-c", fixture], {
  cwd: root,
  stdio: ["ignore", "pipe", "ignore"],
  windowsHide: true,
});
const ready = new Promise((resolve, reject) => {
  let out = "";
  const deadline = setTimeout(() => reject(Error("Fixture did not start.")), 10000);
  server.stdout.on("data", (bytes) => {
    out += bytes.toString();
    const match = out.match(/READY (\d+)/);
    if (match) {
      clearTimeout(deadline);
      resolve("http://127.0.0.1:" + match[1]);
    }
  });
  server.once("error", reject);
  server.once("exit", () => {
    clearTimeout(deadline);
    reject(Error("Fixture exited."));
  });
});

async function fits(page) {
  assert.ok(
    await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1),
    "Page overflows horizontally",
  );
}

async function shot(page, name) {
  const directory = process.env.SCREENSHOTS_DIR;
  if (!directory) return;
  mkdirSync(directory, { recursive: true });
  await page.screenshot({ path: path.join(directory, name), animations: "disabled" });
}

// Hold one genuine browser request at the local fixture boundary, never
// faking its response or adding latency to the application.
async function pauseRequest(page, match) {
  let reached, release;
  const seen = new Promise((ok) => { reached = ok; });
  const gate = new Promise((ok) => { release = ok; });
  let used = false;
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    if (!used && match(request, new URL(request.url()).pathname)) {
      used = true;
      reached();
      await gate;
    }
    await route.fallback();
  });
  return { release, async wait() {
    let timer;
    try {
      await Promise.race([seen, new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error("Expected real API request did not start")), 7000);
      })]);
    } finally {
      clearTimeout(timer);
    }
  } };
}
async function painted(page) {
  await page.evaluate(() => new Promise((resolve) =>
    requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(resolve))),
  ));
}
async function hasProgress(page, control, motion = true) {
  assert.ok(await control.isDisabled(), "pending request disables the original action");
  assert.equal(await control.getAttribute("aria-busy"), "true");
  const rail = control.locator(".progress-track");
  assert.ok(await rail.isVisible(), "indeterminate rail is visible during the genuine request");
  assert.equal(await rail.getAttribute("aria-hidden"), "true");
  assert.equal(await rail.locator(".progress-slug").evaluate((element) => getComputedStyle(element).animationName),
    motion ? "progress-sweep" : "none");
  await page.waitForFunction((id) => {
    const element = document.getElementById(id);
    return parseFloat(getComputedStyle(element).borderTopLeftRadius) >= 20;
  }, await control.getAttribute("id"));
}
async function filterGeometry(page, expected) {
  const result = await page.locator("#more-filters-panel").evaluate((panel) => {
    const trigger = document.getElementById("more-filters-trigger").getBoundingClientRect();
    const box = panel.getBoundingClientRect();
    const style = getComputedStyle(panel);
    return {
      side: panel.closest(".extra-filters").dataset.placement,
      deltaX: box.left + parseFloat(style.getPropertyValue("--filter-origin-x")) - trigger.left - trigger.width / 2,
      deltaY: box.top + parseFloat(style.getPropertyValue("--filter-origin-y")) - trigger.top - trigger.height / 2,
      animation: style.animationName,
      clip: style.clipPath,
    };
  });
  assert.equal(result.side, expected);
  assert.ok(Math.abs(result.deltaX) < 1 && Math.abs(result.deltaY) < 1, "reveal origin is the actual trigger center");
  assert.equal(result.animation, "filter-popover-reveal");
  assert.match(result.clip, /^circle/);
}

(async () => {
  let browser;
  try {
    const origin = await ready;
    browser = await chromium.launch({ headless: true, executablePath: engine });
    const errors = [];
    const outside = [];
    const track = (page) => {
      page.on("pageerror", (error) => errors.push(error.message));
      page.on("request", (request) => {
        if (!request.url().startsWith(origin + "/") && !request.url().startsWith("data:"))
          outside.push(request.url());
      });
    };

    const ops = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    track(ops);
    await ops.goto(origin);
    const queue = await pauseRequest(ops, (req, pathname) =>
      pathname === "/api/ops/cases" && !!req.headers().authorization);
    await ops.locator("#auth-key").fill(token);
    await ops.locator("#auth-key").press("Enter");
    await queue.wait();
    await ops.locator("#queue-skeleton").waitFor();
    await painted(ops);
    queue.release();
    const queueGhost = ops.locator("#queue-list > .skeleton-ghost");
    await queueGhost.waitFor();
    assert.equal(await queueGhost.getAttribute("aria-hidden"), "true");
    assert.equal(await queueGhost.evaluate((el) => getComputedStyle(el).pointerEvents), "none");
    assert.equal(await ops.locator(".queue").getAttribute("aria-busy"), "false");
    await queueGhost.waitFor({ state: "detached" });
    await ops.locator("#queue-list .row").first().waitFor();
    await fits(ops);
    const firstFold = await ops.locator(".columns").evaluate((el) => el.getBoundingClientRect().top);
    assert.ok(firstFold < 330, "The desk panes, not the hero, own the first fold");
    const themeControl = ops.getByRole("button", { name: "Dark mode", exact: true });
    assert.ok(await themeControl.isVisible());
    const desktopTheme = await themeControl.evaluate((button) => {
      const label = button.querySelector(".theme-label");
      const range = document.createRange();
      range.selectNodeContents(label);
      return {
        textLines: range.getClientRects().length,
        mastHeight: button.closest(".mast").getBoundingClientRect().height,
      };
    });
    assert.equal(desktopTheme.textLines, 1, "Desktop theme label must not wrap");
    assert.ok(desktopTheme.mastHeight <= 72, "Theme label must not inflate the masthead");

    const filters = ops.locator("#more-filters-trigger");
    await filters.press("Enter");
    assert.equal(await filters.getAttribute("aria-expanded"), "true");
    await filterGeometry(ops, "bottom");
    await ops.keyboard.press("Escape");
    assert.equal(await filters.getAttribute("aria-expanded"), "false");
    assert.equal(await ops.evaluate(() => document.activeElement?.id), "more-filters-trigger");

    await ops.evaluate(() => window.scrollTo(0, 0));
    const triggerBottom = await filters.evaluate((element) => element.getBoundingClientRect().bottom);
    await ops.setViewportSize({ width: 1440, height: Math.ceil(triggerBottom + 22) });
    await ops.evaluate(() => window.scrollTo(0, 0));
    await filters.evaluate((element) => element.click());
    await filterGeometry(ops, "top");
    await ops.keyboard.press("Escape");
    await ops.setViewportSize({ width: 1440, height: 900 });

    const sync = ops.locator("#sync");
    const syncGate = await pauseRequest(ops, (req, pathname) => req.method() === "POST" && pathname === "/api/ops/sync");
    await sync.click();
    await syncGate.wait();
    await hasProgress(ops, sync);
    syncGate.release();
    await ops.waitForFunction(() => /queued|accepted/i.test(document.querySelector("#notice")?.textContent || ""));
    assert.doesNotMatch(await ops.locator("#notice").innerText(), /finished|complete/i);

    const stopRow = ops.locator("#queue-list .row").filter({ hasText: "DEMO-STOP" });
    await stopRow.click();
    await ops.waitForFunction(() => document.querySelector("#case-awb")?.textContent === "DEMO-STOP");
    const takeover = await pauseRequest(ops, (req, pathname) => req.method() === "POST" && pathname.endsWith("/takeover"));
    await ops.locator("#takeover").click();
    await takeover.wait();
    await hasProgress(ops, ops.locator("#takeover"));
    takeover.release();
    await ops.waitForFunction(() => /desk agent has control/i.test(document.querySelector("#owner-text")?.textContent || ""));

    const escalatedRow = ops.locator("#queue-list .row").filter({ hasText: "DEMO-NO-REPLY" });
    await escalatedRow.click();
    await ops.waitForFunction(() => document.querySelector("#case-awb")?.textContent === "DEMO-NO-REPLY");
    const releaseDesk = ops.getByRole("button", { name: "Release desk control", exact: true });
    await releaseDesk.click();
    await ops.waitForFunction(() => document.querySelector("#owner-text")?.textContent === "Desk review needed");
    assert.match(await ops.locator("#notice").innerText(), /still needs desk review/i);

    const retryRow = ops.locator("#queue-list .row").filter({ hasText: "DEMO-RETRY" });
    assert.equal(await retryRow.locator(".row-top strong").textContent(), "Later delivery requested");
    const retryId = await retryRow.getAttribute("data-id");
    const detail = await pauseRequest(ops, (req, pathname) => req.method() === "GET" && pathname === "/api/ops/cases/" + retryId);
    await retryRow.click();
    await detail.wait();
    await ops.locator("#case-skeleton").waitFor();
    await painted(ops);
    detail.release();
    const caseGhost = ops.locator("#case-pane > .skeleton-ghost");
    await caseGhost.waitFor();
    assert.equal(await ops.locator("#detail").getAttribute("aria-busy"), "false");
    await caseGhost.waitFor({ state: "detached" });
    await ops.waitForFunction(() => document.querySelector("#case-awb")?.textContent.includes("DEMO-RETRY"));
    assert.ok(await ops.locator("#write-state").evaluate((el) =>
      el.getBoundingClientRect().top < document.querySelector(".case-meta").getBoundingClientRect().top,
    ), "Transport evidence precedes shipping metadata");
    const relativeChat = await ops.locator("#chat-link").getAttribute("href");
    const chatURL = new URL(relativeChat, origin);
    assert.equal(chatURL.origin, origin);
    assert.ok(/^\/chat\/[^/?#]+\/?$/.test(chatURL.pathname));

    const mobile = await browser.newPage({
      viewport: { width: 390, height: 844 },
      isMobile: true,
      hasTouch: true,
    });
    track(mobile);
    const conversation = await pauseRequest(mobile, (req, pathname) => req.method() === "GET" && pathname.startsWith("/api/customer/"));
    await mobile.goto(chatURL.href);
    await conversation.wait();
    await mobile.locator("#chat-loading .case-loading-skeleton").waitFor();
    await painted(mobile);
    conversation.release();
    const chatGhost = mobile.locator("#cust-messages > .skeleton-ghost");
    await chatGhost.waitFor();
    assert.equal(await chatGhost.getAttribute("aria-hidden"), "true");
    await chatGhost.waitFor({ state: "detached" });
    assert.ok(await mobile.locator(".chat-context").isHidden(), "Real transcript takes over the introductory card");
    const sending = await pauseRequest(mobile, (req, pathname) => req.method() === "POST" && pathname.endsWith("/messages"));
    await mobile.locator("#cust-input").fill("Deliver today evening");
    await mobile.locator("#cust-send").click();
    await sending.wait();
    await hasProgress(mobile, mobile.locator("#cust-send"));
    sending.release();
    await mobile.waitForFunction(() =>
      /re-attempt on 2027-01-04, evening\. Is that correct\?/i.test(
        document.querySelector("#cust-messages")?.textContent || "",
      ),
    );
    await mobile.locator("#cust-input").fill("Yes");
    await mobile.locator("#cust-send").click();
    await mobile.locator("#chat-retry").waitFor();
    await ops.locator("#refresh").click();
    await ops.waitForFunction(() =>
      /unconfirmed|pending|not confirmed/i.test(document.querySelector("#write-state-label")?.textContent || ""),
    );
    await fits(mobile);
    await ops.locator("#queue-list").evaluate((list) => { list.scrollTop = 0; });
    await shot(ops, "Dellivery-Desktop.png");
    await shot(mobile, "Dellivery-Mobile.png");

    await mobile.locator("#chat-retry").click();
    await mobile.waitForFunction(() => document.querySelector("#chat-retry")?.hidden);
    await ops.locator("#refresh").click();
    const rolls = ops.locator("#m-rescued + .metric-reading .metric-digit[data-rolling]");
    await rolls.first().waitFor();
    const activePlaces = await rolls.evaluateAll((elements) => elements.map((el) => Number(el.dataset.place)));
    assert.deepEqual(activePlaces, [1, 0, -1]);
    assert.equal(await ops.locator("#m-rescued").textContent(), "14.3%");
    const metricPaint = ops.locator("#m-rescued + .metric-reading");
    assert.equal(await metricPaint.getAttribute("aria-hidden"), "true");
    assert.deepEqual(await metricPaint.locator(".metric-static").allTextContents(), [".", "%"]);
    assert.equal(await metricPaint.locator(".metric-static").evaluateAll((els) => els.some((el) => el.getAnimations().length)), false);
    await rolls.first().waitFor({ state: "detached" });
    await ops.waitForFunction(() =>
      /applied|acknowledged|confirmed/i.test(document.querySelector("#write-state-label")?.textContent || "") &&
      !/unconfirmed|not confirmed/i.test(document.querySelector("#write-state-label")?.textContent || ""),
    );
    assert.ok(!/^delivered$/i.test(await ops.locator("#case-pill").innerText()));

    const theme = ops.locator("[data-theme-toggle]");
    await theme.click();
    await ops.waitForFunction(() => document.documentElement.dataset.theme === "dark");
    await ops.waitForFunction(() => !document.documentElement.hasAttribute("data-theme-transition"));
    assert.equal(await theme.getAttribute("aria-pressed"), "true");
    await ops.locator("#queue-list").evaluate((list) => { list.scrollTop = 0; });
    await shot(ops, "Dellivery-Desktop-Dark.png");
    await ops.emulateMedia({ reducedMotion: "reduce" });
    await theme.click();
    assert.equal(await theme.getAttribute("aria-pressed"), "false");
    await filters.click();
    const panel = ops.locator("#more-filters-panel");
    assert.ok(await panel.isVisible());
    assert.equal(await panel.evaluate((el) => getComputedStyle(el).animationName), "none");
    await ops.keyboard.press("Escape");
    const quietSync = await pauseRequest(ops, (req, pathname) => req.method() === "POST" && pathname === "/api/ops/sync");
    await sync.click();
    await quietSync.wait();
    await hasProgress(ops, sync, false);
    quietSync.release();
    await ops.waitForFunction(() => !document.querySelector("#sync")?.hasAttribute("data-progress"));

    for (const width of [768, 390]) {
      await ops.setViewportSize({ width, height: 880 });
      await fits(ops);
    }

    assert.ok(await themeControl.isVisible(), "Narrow desk retains its accessible theme control");
    assert.ok(await themeControl.locator(".theme-label").isHidden(), "Narrow desk uses an icon-only theme control");
    assert.deepEqual(outside, []);
    assert.deepEqual(errors, []);
    console.log("PASS Chromium: genuine pending controls, numeric digit rolls, painted skeleton handoffs, trigger-origin filters, reduced motion, guarded TMS retry, and responsive light/dark.");
  } finally {
    if (browser) await browser.close();
    server.kill();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
