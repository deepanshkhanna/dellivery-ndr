// Offline DOM assertions against actual Flask endpoints and shipped assets, not a renderer.
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { join } = require("node:path");
const { createInterface } = require("node:readline");
const { JSDOM, VirtualConsole } = require("jsdom");

const origin = "http://fixture.desk.test";
const opsToken = "fixture-reliability-desk";
const bridge = spawn(
  process.env.PYTHON || (process.platform === "win32" ? "python" : "python3"),
  ["-u", join(__dirname, "reliability_bridge.py")],
);
const errors = [];
const windows = [];
const requestLog = [];
const pending = new Map();
let sequence = 0;

bridge.stderr.pipe(process.stderr);
createInterface({ input: bridge.stdout }).on("line", (line) => {
  const packet = JSON.parse(line);
  const job = pending.get(packet.id);
  if (!job) return;
  pending.delete(packet.id);
  clearTimeout(job.timer);
  job.resolve(packet);
});
function failAll(error) {
  for (const { reject, timer } of pending.values()) {
    clearTimeout(timer);
    reject(error);
  }
  pending.clear();
}
bridge.on("error", failAll);
bridge.stdin.on("error", failAll);
bridge.on("exit", (code) => {
  if (code !== 0 || pending.size) failAll(new Error("Fixture bridge exited: " + code));
});
function raw(path, { method = "GET", headers, body } = {}) {
  return new Promise((resolve, reject) => {
    const id = ++sequence;
    const timer = setTimeout(() => {
      pending.delete(id);
      reject(new Error("Offline Flask fixture timed out"));
    }, 10000);
    pending.set(id, { resolve, reject, timer });
    requestLog.push([method, path]);
    bridge.stdin.write(JSON.stringify({ id, path, method, headers, body }) + "\n");
  });
}
const stats = async () => JSON.parse((await raw("@fixture-stats")).content);
const opsJSON = async (path) => {
  const response = await raw(path, { headers: { Authorization: "Bearer " + opsToken } });
  assert.equal(response.status, 200);
  return JSON.parse(response.content);
};
const until = async (condition, name) => {
  for (let i = 0; i < 150; i++) {
    if (condition()) return;
    await new Promise((done) => setTimeout(done, 20));
  }
  throw new Error("Timed out: " + name);
};

async function open(shellPath, {
  locationPath = shellPath, mobile = false, reducedMotion = false,
  storedTheme = null,
} = {}) {
  const page = await raw(shellPath);
  assert.equal(page.status, 200, "server renders actual HTML shell");
  const console = new VirtualConsole().on("jsdomError", (error) => errors.push(error.message));
  const dom = new JSDOM(page.content, {
    url: origin + locationPath,
    runScripts: "outside-only",
    pretendToBeVisual: true,
    virtualConsole: console,
  });
  windows.push(dom.window);
  const w = dom.window;
  const animateCalls = [], themeTransitions = [];
  w.Element.prototype.animate = function () {
    const metric = this.classList.contains("metric-digit-now")
      ? this.closest(".metric-window")?.querySelector(".metric-value")?.id
      : null;
    animateCalls.push(metric || this.id || this.className);
    return { finished: Promise.resolve(), cancel() {} };
  };
  w.document.startViewTransition = (update) => {
    themeTransitions.push(w.document.documentElement.dataset.theme);
    update();
    return { finished: Promise.resolve(), skipTransition() {} };
  };
  if (storedTheme !== null) w.localStorage.setItem("dellivery-theme", storedTheme);
  w.fetch = async (path, opts) => {
    const url = new URL(path, origin);
    assert.equal(url.origin, origin, "no external requests in UI flow");
    const res = await raw(url.pathname + url.search, opts);
    return {
      ok: res.status >= 200 && res.status < 300,
      status: res.status,
      json: async () => JSON.parse(res.content),
      headers: new Headers(res.headers),
    };
  };
  w.matchMedia = (query) => ({
    media: query,
    matches:
      (mobile && /max-width/.test(query)) ||
      (reducedMotion && /prefers-reduced-motion:\s*reduce/.test(query)),
    addEventListener() {},
    removeEventListener() {},
  });
  w.HTMLElement.prototype.scrollIntoView = function () {};
  w.HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  w.HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
  for (const asset of w.document.querySelectorAll("script[src]")) {
    const url = new URL(asset.src);
    assert.equal(url.origin, origin, "scripts are same-origin");
    const response = await raw(url.pathname);
    assert.equal(response.status, 200);
    w.eval(response.content);
  }
  const $ = (id) => w.document.getElementById(id);
  const submit = (form) =>
    $(form).dispatchEvent(new w.Event("submit", { bubbles: true, cancelable: true }));
  return { w, d: w.document, $, submit, animateCalls, themeTransitions };
}

// Delay one actual fixture fetch's delivery to the UI, without delaying any server action.
function pauseNext(desk, match) {
  const fetch = desk.w.fetch;
  let seen = false, unblock, finish;
  const gate = new Promise((resolve) => { unblock = resolve; });
  const delivered = new Promise((resolve) => { finish = resolve; });
  desk.w.fetch = async (path, options) => {
    const result = fetch(path, options);
    if (seen || !match(path, options)) return result;
    seen = true;
    await gate;
    try {
      return await result;
    } finally {
      finish();
    }
  };
  return {
    reached: () => seen,
    delivered,
    release() {
      desk.w.fetch = fetch;
      unblock();
    },
  };
}

function assertAriaMessage(el) {
  assert.ok(
    ["status", "alert"].includes(el.getAttribute("role")) || el.hasAttribute("aria-live"),
    "asynchronous status has an announcement channel",
  );
}

function queueRow(desk, awb) {
  const row = [...desk.d.querySelectorAll("button[data-id]")].find((el) =>
    el.textContent.includes(awb),
  );
  assert.ok(row, "a queue control exists for " + awb);
  return row;
}

async function choose(desk, awb) {
  queueRow(desk, awb).click();
  await until(() => desk.$("case-awb").textContent.trim() === awb &&
    !desk.$("case-pane").hidden && desk.$("detail").getAttribute("aria-busy") === "false",
  "selected case detail is visible and no longer busy");
  assert.ok([...desk.d.querySelectorAll("button[data-id]")].some((el) =>
    el.textContent.includes(awb) && el.getAttribute("aria-current") === "true"),
  "the active shipment is identified for assistive technology");
}

async function authenticate(desk) {
  const { $, submit } = desk;
  await until(() => $("auth").open, "401 opens sign-in");
  assert.ok($("case-pane").hidden, "private case detail is hidden");
  assert.ok($("auth-key").labels.length, "credential has an accessible label");
  assert.equal(desk.d.activeElement, $("auth-key"), "sign-in focuses the credential control");
  $("auth-key").value = "fixture-wrong-token";
  submit("auth-form");
  await until(() => /not accepted/i.test($("auth-error").textContent), "bad credential rejected");
  assert.ok($("auth").open && $("case-pane").hidden, "bad credential keeps the desk private");
  const initialQueue = pauseNext(desk, (path, opts) =>
    path.startsWith("/api/ops/cases?") &&
    opts.headers.Authorization === "Bearer " + opsToken);
  $("auth-key").value = opsToken;
  submit("auth-form");
  await until(initialQueue.reached, "authorized queue fetch really pending");
  const queue = $("queue-list").closest(".queue");
  assert.equal(queue.getAttribute("aria-busy"), "true");
  assert.ok(!$("queue-skeleton").hidden && $("queue-list").hidden);
  assert.equal($("queue-skeleton").getAttribute("aria-hidden"), "true");
  initialQueue.release();
  await initialQueue.delivered;
  await until(() => !$("auth").open && !$("case-pane").hidden, "authorized cases");
  assert.equal(queue.getAttribute("aria-busy"), "false");
  assert.ok($("queue-skeleton").hidden && !$("queue-list").hidden);
}

async function verifyTheme(desk) {
  const key = "dellivery-theme";
  const toggle = desk.d.querySelector("[data-theme-toggle]");
  const root = desk.d.documentElement;
  const postsBefore = requestLog.filter(([method]) => method === "POST").length;
  assert.equal(root.dataset.theme, "light");
  assert.equal(toggle.getAttribute("aria-pressed"), "false");
  assert.equal(desk.w.localStorage.getItem(key), null, "the default theme is not written");
  toggle.getBoundingClientRect = () => ({ left: 50, top: 20, width: 20, height: 10 });
  toggle.click();
  await until(() => toggle.getAttribute("aria-pressed") === "true", "theme toggle announces dark");
  assert.equal(root.dataset.theme, "dark");
  assert.equal(desk.w.localStorage.getItem(key), "dark");
  assert.deepEqual(desk.themeTransitions, ["light"], "transition wrapper runs only on explicit toggle");
  assert.equal(root.style.getPropertyValue("--theme-origin-x"), "60px");
  assert.equal(root.style.getPropertyValue("--theme-origin-y"), "25px");
  await until(() => !root.hasAttribute("data-theme-transition"), "transition UI state clears");
  const reduced = await open("/", {
    reducedMotion: true, storedTheme: desk.w.localStorage.getItem(key),
  });
  const nextToggle = reduced.d.querySelector("[data-theme-toggle]");
  const nextRoot = reduced.d.documentElement;
  await until(() => nextToggle.getAttribute("aria-pressed") === "true", "stored theme restored");
  assert.equal(nextRoot.dataset.theme, "dark");
  nextToggle.click();
  assert.equal(nextToggle.getAttribute("aria-pressed"), "false");
  assert.equal(nextRoot.dataset.theme, "light");
  assert.equal(reduced.w.localStorage.getItem(key), "light");
  assert.deepEqual(reduced.themeTransitions, [], "reduced motion never starts a view transition");
  assert.equal(nextRoot.hasAttribute("data-theme-transition"), false);
  await until(() => reduced.$("auth").open, "theme preference does not authorize the desk");
  assert.equal(requestLog.filter(([method]) => method === "POST").length, postsBefore,
    "theme preference sends no writes");
  reduced.$("auth-key").value = opsToken;
  reduced.submit("auth-form");
  await until(() => !reduced.$("auth").open && reduced.$("m-resolved").textContent.trim() === "0",
    "reduced-motion desk starts from real pre-action metrics");
  return reduced;
}

async function verifyFiltersAndPending(desk) {
  const { $ } = desk;
  const trigger = $("more-filters-trigger"), panel = $("more-filters-panel");
  assert.equal(trigger.getAttribute("aria-controls"), panel.id);
  assert.ok(panel.hidden && trigger.getAttribute("aria-expanded") === "false");
  trigger.getBoundingClientRect = () => ({
    top: 720, bottom: desk.w.innerHeight - 4, left: 20, width: 100, height: 44,
  });
  panel.getBoundingClientRect = () => ({ left: 8, top: 557, width: 240, height: 160 });
  trigger.click();
  assert.ok(!panel.hidden && trigger.getAttribute("aria-expanded") === "true");
  assert.equal($("more-filters").dataset.placement, "top", "motion origin above a low anchor");
  assert.equal(panel.style.getPropertyValue("--filter-origin-x"), "62px");
  assert.equal(panel.style.getPropertyValue("--filter-origin-y"), "185px");
  assert.ok(panel.hasAttribute("data-filter-reveal"), "placed panel has its own physical origin");
  const language = $("language-filter");
  language.value = "ta";
  language.dispatchEvent(new desk.w.Event("change", { bubbles: true }));
  await until(() => $("case-awb").textContent.trim() === "FIXTURE-HANDOFF" &&
    desk.d.querySelectorAll("button[data-id]").length === 1, "advanced language filter");
  language.focus();
  language.dispatchEvent(new desk.w.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  assert.ok(panel.hidden && trigger.getAttribute("aria-expanded") === "false");
  assert.equal(desk.d.activeElement, trigger, "Escape restores keyboard focus");
  trigger.getBoundingClientRect = () => ({ top: 40, bottom: 60, left: 20, width: 100, height: 20 });
  panel.getBoundingClientRect = () => ({ left: 8, top: 64, width: 240, height: 160 });
  trigger.click();
  assert.equal($("more-filters").dataset.placement, "bottom", "origin below when space permits");
  assert.equal(panel.style.getPropertyValue("--filter-origin-y"), "-14px");
  assert.ok(panel.hasAttribute("data-filter-reveal"));
  assert.equal(language.value, "ta", "disclosure does not reset the live filter");
  language.value = "";
  language.dispatchEvent(new desk.w.Event("change", { bubbles: true }));
  trigger.click();
  await until(() => desk.d.querySelectorAll("button[data-id]").length === 2, "cleared filter");

  await choose(desk, "FIXTURE-REATTEMPT");
  const to = queueRow(desk, "FIXTURE-HANDOFF");
  const detailPath = "/api/ops/cases/" + to.dataset.id;
  const staleDetail = pauseNext(desk, (path) => path === detailPath);
  to.click();
  await until(staleDetail.reached, "new detail request pending");
  assert.equal($("detail").getAttribute("aria-busy"), "true");
  assert.ok(!$("case-skeleton").hidden && $("case-pane").hidden);
  assert.equal($("case-skeleton").getAttribute("aria-hidden"), "true");
  await choose(desk, "FIXTURE-REATTEMPT");
  staleDetail.release();
  await staleDetail.delivered;
  await new Promise((done) => setTimeout(done, 0));
  assert.equal($("case-awb").textContent.trim(), "FIXTURE-REATTEMPT");
  assert.equal($("detail").getAttribute("aria-busy"), "false");
  assert.ok($("case-skeleton").hidden && !$("case-pane").hidden,
    "newest detail replaces its skeleton; late prior details do not reappear");

  const oldCaseId = queueRow(desk, "FIXTURE-REATTEMPT").dataset.id;
  const reviewPath = "/api/ops/cases/" + oldCaseId + "/tms-review";
  const review = pauseNext(desk, (path) => path === reviewPath);
  $("tms-review").click();
  await until(review.reached, "transport check request pending");
  assert.ok($("tms-review").disabled && $("tms-review").getAttribute("aria-busy") === "true");
  await choose(desk, "FIXTURE-HANDOFF");
  review.release();
  await review.delivered;
  await new Promise((done) => setTimeout(done, 0));
  assert.ok($("tms-review-result").hidden && $("tms-review-result").textContent === "");
  assert.equal($("case-awb").textContent.trim(), "FIXTURE-HANDOFF");
  assert.ok(requestLog.some(([method, path]) => path === reviewPath && method === "GET"));
  assert.ok(!requestLog.some(([method, path]) => path === reviewPath && method !== "GET"));
  assert.deepEqual(await stats(), { reattempt_calls: 0, reattempt_effects: 0, optouts: 0 });

  const sync = $("sync");
  const label = sync.textContent.trim();
  const accepted = pauseNext(desk, (path, opts) => path === "/api/ops/sync" && opts.method === "POST");
  sync.click();
  await until(accepted.reached, "sync request pending");
  assert.ok(sync.disabled && sync.getAttribute("aria-busy") === "true");
  assert.match(sync.textContent.trim(), /syncing/i);
  assert.notEqual(sync.textContent.trim(), label);
  const rail = sync.querySelector(".progress-track");
  assert.ok(rail?.querySelector(".progress-slug"));
  assert.equal(rail.getAttribute("aria-hidden"), "true");
  assert.equal(sync.dataset.progress, "true");
  accepted.release();
  await accepted.delivered;
  await until(() => !sync.disabled && /queued/i.test($("notice").textContent), "queue acknowledgment");
  assert.equal(sync.getAttribute("aria-busy"), null);
  assert.equal(sync.querySelector(".progress-track"), null);
  assert.equal(sync.textContent.trim(), label);
  assert.doesNotMatch($("notice").textContent, /complete|finished/i);
  assert.deepEqual(desk.animateCalls, [], "unchanged and first-observed metrics do not roll");
}

async function demonstrate() {
  const desk = await open("/");
  const { $ } = desk;
  await authenticate(desk);
  const baseline = await opsJSON("/api/ops/metrics");
  assert.equal(baseline.contacted, 2);
  assert.equal(baseline.resolved, 0);
  assert.equal(baseline.rescued, 0);
  assert.equal(baseline.median_minutes, null);
  assert.equal($("m-contacted").textContent.trim(), "2");
  assert.equal($("m-resolved").textContent.trim(), "0");
  // Unknown time must not look like an observed zero-time resolution.
  assert.ok(!/\d/.test($("m-time").textContent), "unknown median is not fabricated");
  const reducedDesk = await verifyTheme(desk);
  await verifyFiltersAndPending(desk);

  await choose(desk, "FIXTURE-REATTEMPT");
  const reschedule = await open($("chat-link").pathname);
  const c = reschedule.$;
  const path = "/api/customer/" + reschedule.w.location.pathname.split("/").pop() + "/messages";
  await until(() => !c("cust-input").disabled, "Hinglish chat ready");
  assert.equal(reschedule.d.documentElement.lang, "hi-Latn");
  assert.ok(c("cust-input").labels.length);
  assert.ok(c("cust-send").getAttribute("aria-label"));
  const sending = pauseNext(reschedule, (url, opts) => url === path && opts.method === "POST");
  c("cust-input").value = "aaj shaam ko deliver karo";
  reschedule.submit("cust-form");
  await until(sending.reached, "composer POST pending");
  assert.equal(c("cust-send").dataset.progress, "true");
  assert.equal(c("cust-send").getAttribute("aria-busy"), "true");
  assert.ok(c("cust-send").querySelector(".progress-track"));
  sending.release();
  await sending.delivered;
  await until(() => /2027-01-04.*Sahi hai/i.test(c("cust-messages").textContent),
    "slot proposed for confirmation");
  assert.equal((await stats()).reattempt_calls, 0, "proposal does not touch TMS");
  assert.doesNotMatch(c("cust-messages").textContent, /schedule ho gayi/i);
  c("cust-input").value = "haan";
  reschedule.submit("cust-form");
  await until(() => !c("chat-notice-card").hidden && c("chat-retry")?.hidden === false,
    "503 exposes explicit retry");
  assertAriaMessage(c("chat-notice"));
  if (c("chat-check") && !c("chat-check").hidden && !c("chat-check").disabled) {
    c("chat-check").click();
  }
  await until(() => /haan/i.test(c("cust-messages").textContent),
    "read-only refresh shows the already recorded customer confirmation");
  assert.doesNotMatch(c("cust-messages").textContent, /schedule ho gayi/i);
  assert.equal(requestLog.filter(([method, p]) => method === "POST" && p === path).length, 2,
    "one customer proposal + one customer confirmation; no automatic replay");
  assert.equal((await stats()).reattempt_effects, 1, "simulated upstream committed once");

  $("refresh").click();
  await until(() => /unconfirmed|pending|uncertain|needs review/i.test($("write-state-label").textContent),
    "desk shows TMS unknown, not courier delivery");
  assert.doesNotMatch($("write-state-label").textContent, /delivered/i);
  $("tab-events").click();
  assert.equal($("tab-events").getAttribute("aria-selected"), "true");
  assert.match($("timeline").textContent, /Tms(?: write)? unconfirmed/i);
  assert.doesNotMatch($("timeline").textContent, /Tms applied/i);
  assert.equal((await opsJSON("/api/ops/metrics")).rescued, 0,
    "uncertain confirmation is not counted as acknowledged");
  $("tms-review").click();
  await until(() => $("tms-review-result").textContent.includes("2027-01-04"),
    "separate read-only transport observation");
  assert.equal($("write-state").dataset.state, "unconfirmed",
    "observing the transport does not mark the local journal applied");
  assert.equal((await stats()).reattempt_calls, 1, "read-only transport check does not write");

  await until(() => !c("chat-retry").disabled,
    "retry waits for a fresh read and transport backoff");
  c("chat-retry").click();
  await until(() => /schedule ho gayi/i.test(c("cust-messages").textContent),
    "original approval acknowledged only after explicit safe replay");
  assert.equal(c("cust-input").disabled, true);
  assert.deepEqual(await stats(), { reattempt_calls: 2, reattempt_effects: 1, optouts: 0 });
  $("refresh").click();
  await until(() => /applied|acknowledged/i.test($("write-state-label").textContent),
    "desk shows TMS acknowledged");
  assert.equal(($("timeline").textContent.match(/Tms applied/gi) || []).length, 1);
  assert.doesNotMatch($("write-state-label").textContent, /delivered/i);
  const after = await opsJSON("/api/ops/metrics");
  assert.equal(after.rescued, 1);
  assert.equal(after.rescued_pct, 50);
  await until(() => $("m-rescued").textContent.trim() === "50%", "exact updated KPI");
  assert.equal($("m-resolved").textContent.trim(), "1");
  assert.equal($("m-contacted").textContent.trim(), "2");
  const metricText = $("m-rescued").nextElementSibling;
  assert.equal(metricText.getAttribute("aria-hidden"), "true");
  assert.equal(metricText.textContent.trim(), "50%");
  assert.equal(metricText.querySelector(".metric-static").textContent, "%");
  assert.deepEqual([...metricText.querySelectorAll(".metric-digit")].map((n) => n.dataset.place), ["1", "0"]);
  assert.equal(desk.animateCalls.filter((id) => id === "m-rescued").length, 1,
    "tens roll; unchanged zero units and punctuation do not");
  assert.equal(desk.animateCalls.filter((id) => id === "m-resolved").length, 1);
  assert.ok(!desk.animateCalls.includes("m-contacted"), "unchanged KPI does not roll");
  const previousAnimationCount = desk.animateCalls.length;
  const metricsRefresh = pauseNext(desk, (path) => path === "/api/ops/metrics");
  $("refresh").click();
  await until(metricsRefresh.reached, "repeat metrics read");
  metricsRefresh.release();
  await metricsRefresh.delivered;
  await new Promise((done) => setTimeout(done, 0));
  assert.equal($("m-rescued").textContent.trim(), "50%");
  assert.equal(desk.animateCalls.length, previousAnimationCount,
    "same values do not replay the odometer");
  reducedDesk.$("refresh").click();
  await until(() => reducedDesk.$("m-rescued").textContent.trim() === "50%",
    "reduced-motion metrics update without waiting for animation");
  assert.equal(reducedDesk.$("m-resolved").textContent.trim(), "1");
  assert.deepEqual(reducedDesk.animateCalls, [], "reduced motion bypasses metric animation");
  reducedDesk.w.close();

  await choose(desk, "FIXTURE-HANDOFF");
  const takeover = pauseNext(desk, (path, opts) => path.endsWith("/takeover") && opts.method === "POST");
  $("takeover").click();
  await until(takeover.reached, "takeover POST pending");
  assert.equal($("takeover").dataset.progress, "true");
  assert.equal($("takeover").getAttribute("aria-busy"), "true");
  assert.ok($("takeover").querySelector(".progress-track"));
  takeover.release();
  await takeover.delivered;
  await until(() => !$("ops-composer").hidden, "authenticated human takeover");
  const chatPath = $("chat-link").pathname;
  const tamil = await open(chatPath, { mobile: true });
  const t = tamil.$;
  await until(() => !t("cust-input").disabled, "Tamil chat available");
  assert.equal(tamil.d.documentElement.lang, "ta");
  // The 6s browser refresh interval is not a requirement of this test; refresh the desk explicitly.
  const longText = "வணக்கம், உள்ளூர் சோதனைக்கான நீளமான செய்தி இது. ".repeat(24).trim();
  assert.ok(longText.length < 1500 && longText.length > 1000);
  t("cust-input").value = longText;
  tamil.submit("cust-form");
  await until(() => t("cust-messages").textContent.includes(longText), "long Tamil text kept intact");
  $("refresh").click();
  await until(() => $("messages").textContent.includes(longText), "desk receives Tamil text");

  t("cust-input").value = "STOP";
  tamil.submit("cust-form");
  await until(() => t("cust-input").disabled && /நிறுத்தப்பட்டன/.test(t("cust-messages").textContent),
    "STOP closes Tamil chat after one acknowledgement");
  assert.equal(t("stop-closed").hidden, true);
  assert.equal((await stats()).optouts, 1);

  // An invalid initial link returns real 404; simulate an already loaded shell with a stale
  // capability to test the UI's own accessible API-404 state without pretending Flask served it.
  const missing = "/chat/stale-fixture-link";
  assert.equal((await raw(missing)).status, 404);
  const stale = await open(chatPath, { locationPath: missing, mobile: true });
  await until(() => !stale.$("chat-notice-card").hidden, "API 404 announced");
  assertAriaMessage(stale.$("chat-notice"));
  assert.match(stale.$("chat-notice").textContent.trim(), /invalid|not found|unavailable|no longer/i);
  assert.equal(stale.$("cust-input").disabled, true);
  assert.doesNotMatch(stale.$("cust-messages").textContent, /நிறுத்தப்பட்டன/);

  $("lock-desk").click();
  assert.ok($("auth").open && $("case-pane").hidden, "locking obscures private content");
  assert.equal($("messages").textContent.trim(), "");
  assert.deepEqual(errors, []);
  console.log(
    "PASS: Flask + shipped DOM, with functional error/write states, takeover/STOP, theme persistence and reduced motion, keyboard filters, skeleton handoff, true request progress and exact metric updates. No pixel or timing claim.",
  );
}

demonstrate()
  .catch((error) => {
    console.error(error);
    process.exitCode = 1;
    bridge.kill();
  })
  .finally(() => {
    for (const window of windows) window.close();
    bridge.stdin.end();
  });
