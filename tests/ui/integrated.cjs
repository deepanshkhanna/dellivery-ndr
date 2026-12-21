const { JSDOM, VirtualConsole } = require("jsdom"),
  cp = require("node:child_process"),
  read = require("node:readline"),
  A = require("node:assert/strict");
const bridge = cp.spawn(
  process.env.PYTHON || (process.platform === "win32" ? "python" : "python3"),
  ["-u", require("node:path").join(__dirname, "bridge.py")],
);
bridge.stderr.pipe(process.stderr);
const pending = new Map();
let id = 0;
read.createInterface({ input: bridge.stdout }).on("line", (line) => {
  let r = JSON.parse(line);
  const entry = pending.get(r.id);
  if (!entry) return;
  clearTimeout(entry.timer);
  entry.resolve(r);
  pending.delete(r.id);
});
function failBridge(err) {
  for (const e of pending.values()) {
    clearTimeout(e.timer);
    e.reject(err);
  }
  pending.clear();
  if (!bridge.killed) bridge.kill();
}
bridge.on("error", failBridge);
bridge.stdin.on("error", failBridge);
bridge.on("exit", (code) => {
  if (code !== 0 || pending.size)
    failBridge(new Error("Flask bridge exited unexpectedly: " + code));
});
const raw = (path, opts = {}) =>
  new Promise((resolve, reject) => {
    const i = ++id,
      timer = setTimeout(() => {
        pending.delete(i);
        reject(new Error("Timed out waiting for Flask bridge"));
      }, 10000);
    pending.set(i, { resolve, reject, timer });
    bridge.stdin.write(JSON.stringify({ id: i, path, ...opts }) + "\n");
  });
const fetcher = async (path, opts) => {
  const r = await raw(path, opts);
  return {
    ok: r.status >= 200 && r.status < 300,
    status: r.status,
    json: async () => JSON.parse(r.content),
  };
};
const errors = [];
async function open(path) {
  const server = await raw(path);
  A.equal(server.status, 200);
  const dom = new JSDOM(server.content, {
    url: "http://desk.test" + path,
    runScripts: "outside-only",
    pretendToBeVisual: true,
    virtualConsole: new VirtualConsole().on("jsdomError", (e) =>
      errors.push(e.message),
    ),
  });
  const w = dom.window;
  w.fetch = fetcher;
  w.matchMedia = () => ({ matches: false });
  w.HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  w.HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
  for (const s of w.document.querySelectorAll("script[src]")) {
    const j = await raw(s.getAttribute("src"));
    A.equal(j.status, 200);
    w.eval(j.content);
  }
  return dom;
}
async function until(check, lbl) {
  for (let i = 0; i < 120; i++) {
    if (check()) return;
    await new Promise((r) => setTimeout(r, 25));
  }
  throw Error("timeout: " + lbl);
}
(async () => {
  const ops = await open("/"),
    w = ops.window,
    d = w.document,
    $ = (i) => d.getElementById(i),
    evt = (el, n) =>
      el.dispatchEvent(new w.Event(n, { bubbles: true, cancelable: true }));
  await until(() => $("auth").open, "login");
  $("auth-key").value = "fixture-demo";
  evt($("auth-form"), "submit");
  await until(() => !$("case-pane").hidden, "cases");
  A.equal($("m-contacted").textContent, "2");
  $("reason").value = "ADDRESS_ISSUE";
  evt($("reason"), "change");
  await until(
    () =>
      $("case-awb").textContent === "DEMO-1001" &&
      d.querySelectorAll(".row").length === 1,
    "filtered cases",
  );
  $("takeover").click();
  await until(() => !$("ops-composer").hidden, "takeover");
  $("reply").value = "What can I help with?";
  evt($("reply-form"), "submit");
  await until(
    () =>
      d
        .querySelector("#messages")
        .textContent.includes("What can I help with?"),
    "manual response",
  );
  $("tab-events").click();
  A.match($("timeline").textContent, /Ops takeover/i);
  const cl = $("chat-link").pathname;
  A.ok(cl.startsWith("/chat/"));
  const cu = await open(cl),
    v = cu.window,
    c = (i) => v.document.getElementById(i);
  await until(() => !c("cust-input").disabled, "customer loaded");
  A.match(c("cust-messages").textContent, /What can I help with/);
  c("cust-input").value = "STOP";
  c("cust-form").dispatchEvent(
    new v.Event("submit", { bubbles: true, cancelable: true }),
  );
  await until(
    () => c("cust-hint").textContent === "This conversation is closed.",
    "opted out",
  );
  A.equal(c("cust-input").disabled, true);
  A.equal(c("stop-closed").hidden, true);
  $("refresh").click();
  await until(
    () => $("case-pill").textContent === "Opted out",
    "ops sees opt-out",
  );
  A.match($("timeline").textContent, /Tms applied/i);
  $("lock-desk").click();
  A.equal($("auth").open, true);
  A.equal($("case-pane").hidden, true);
  A.equal($("messages").textContent, "");
  A.equal(w.sessionStorage.getItem("ndr-desk-access"), null);
  A.deepEqual(errors, []);
  console.log(
    "PASS: actual Flask HTTP test client + exact shipped HTML/JS DOM. Seeded 2 synthetic NDRs; live metrics, filter, takeover, manual chat, customer token view, customer STOP during takeover, TMS action, updated ops timeline and closed composer. No JS errors. No actual remote customer or renderer.",
  );
  ops.window.close();
  cu.window.close();
  bridge.stdin.end();
})().catch((e) => {
  console.error(e);
  bridge.kill();
  process.exit(1);
});
