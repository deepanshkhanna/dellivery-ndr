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
    await ops.locator("#auth-key").fill(token);
    await ops.locator("#auth-key").press("Enter");
    await ops.locator("#queue-list .row").first().waitFor();
    await fits(ops);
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
    await filters.click();
    assert.equal(await filters.getAttribute("aria-expanded"), "true");
    await ops.keyboard.press("Escape");
    assert.equal(await filters.getAttribute("aria-expanded"), "false");

    await ops.locator("#queue-list .row").filter({ hasText: "DEMO-RETRY" }).click();
    await ops.waitForFunction(() => document.querySelector("#case-awb")?.textContent.includes("DEMO-RETRY"));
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
    await mobile.goto(chatURL.href);
    await mobile.locator("#cust-input").fill("Deliver today evening");
    await mobile.locator("#cust-send").click();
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
    await shot(ops, "Dellivery-Desktop.png");
    await shot(mobile, "Dellivery-Mobile.png");

    await mobile.locator("#chat-retry").click();
    await mobile.waitForFunction(() => document.querySelector("#chat-retry")?.hidden);
    await ops.locator("#refresh").click();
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
    await shot(ops, "Dellivery-Desktop-Dark.png");
    await ops.emulateMedia({ reducedMotion: "reduce" });
    await theme.click();
    assert.equal(await theme.getAttribute("aria-pressed"), "false");

    for (const width of [768, 390]) {
      await ops.setViewportSize({ width, height: 880 });
      await fits(ops);
    }

    assert.ok(await themeControl.isVisible(), "Narrow desk retains its accessible theme control");
    assert.ok(await themeControl.locator(".theme-label").isHidden(), "Narrow desk uses an icon-only theme control");
    assert.deepEqual(outside, []);
    assert.deepEqual(errors, []);
    console.log("PASS Chromium: desktop/tablet/phone, guarded TMS retry, menu Escape and light/dark behavior.");
  } finally {
    if (browser) await browser.close();
    server.kill();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
