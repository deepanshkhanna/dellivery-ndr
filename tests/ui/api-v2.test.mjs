import { test } from "node:test";
import assert from "node:assert/strict";
import { ApiError, createDeskApi } from "../../static/v2/api.mjs";

const metrics = {contacted:0, resolved:0, rescued:0, rescued_pct:0, median_minutes:null};
function good(c) {
  if (c.path.includes("cases?")) return Response.json({cases:[], total:0, has_more:false});
  if (c.path.endsWith("metrics")) return Response.json(metrics);
  if (c.path.endsWith("sync")) return Response.json({status:"scheduled"}, {status:202});
  if (c.path.endsWith("tms-review")) return Response.json({write_journal:[],timeline:[]});
  if (c.path.includes("customer-example") || c.path.endsWith("messages")) return Response.json({status:"open", messages:[]});
  return Response.json({id:"CASE_1", status:"open", owner:"agent", messages:[], timeline:[]});
}
function fake(handler = good) {
  const calls = [];
  let token = "local-example-token";
  let tokenReads = 0;
  const api = createDeskApi({
    getOpsToken: () => { tokenReads++; return token; },
    fetchImpl: async (path, init) => {
      const call = { path, ...init };
      calls.push(call);
      return handler(call);
    },
  });
  return { api, calls, changeToken: x => { token = x; }, tokenReads: () => tokenReads };
}

test("no fetch on construction; routes, query filters and scopes match Flask", async () => {
  const f = fake();
  assert.equal(f.calls.length, 0);
  await f.api.listCases({ q: "Case & Co", status:"open", reason:"ADDRESS_ISSUE", owner:"human", language:"ta", limit:10, offset:0 });
  assert.equal(f.calls[0].path, "/api/ops/cases?q=Case+%26+Co&status=open&reason=ADDRESS_ISSUE&owner=human&language=ta&limit=10&offset=0");
  const ctrl = new AbortController();
  await f.api.getCase("CASE_1", { signal: ctrl.signal });
  await f.api.getMetrics();
  await f.api.reviewCase("CASE_1");
  await f.api.sync();
  await f.api.takeover("CASE_1", false);
  await f.api.sendOperator("CASE_1", "Vanakkam");
  await f.api.getCustomer("customer-example");
  await f.api.sendCustomer("customer-example", "STOP");
  assert.deepEqual(f.calls.slice(1).map(c => [c.method,c.path,c.body]), [
    ["GET","/api/ops/cases/CASE_1",undefined], ["GET","/api/ops/metrics",undefined],
    ["GET","/api/ops/cases/CASE_1/tms-review",undefined], ["POST","/api/ops/sync","{}"],
    ["POST","/api/ops/cases/CASE_1/takeover",'{"active":false}'],
    ["POST","/api/ops/cases/CASE_1/messages",'{"text":"Vanakkam"}'],
    ["GET","/api/customer/customer-example",undefined],
    ["POST","/api/customer/customer-example/messages",'{"text":"STOP"}'],
  ]);
  assert.equal(f.calls[1].signal, ctrl.signal);
  for (const c of f.calls) {
    assert.equal(c.cache, "no-store");
    assert.equal(c.mode, "same-origin");
    assert.equal(c.redirect, "error");
    assert.equal(c.referrerPolicy, "no-referrer");
    assert.equal(c.credentials, "same-origin");
    assert.equal(c.headers.Authorization, c.path.startsWith("/api/ops/") ? "Bearer local-example-token" : undefined);
    assert.equal(c.headers["Content-Type"], c.method === "POST" ? "application/json" : undefined);
  }
  assert.equal(f.tokenReads(), 7);
  f.changeToken("");
  await f.api.getMetrics();
  assert.equal(f.calls.at(-1).headers.Authorization, undefined);
});

test("preserve server truth: 202 queued, null median, empty closed-customer reply", async () => {
  const f = fake(c => c.path.endsWith("/sync")
    ? Response.json({ status:"scheduled" }, { status:202 })
    : c.path.endsWith("/metrics") ? Response.json(metrics) : Response.json({ messages:[] }));
  assert.deepEqual(await f.api.sync(), { status:"scheduled" });
  assert.deepEqual(await f.api.getMetrics(), metrics);
  assert.deepEqual(await f.api.sendCustomer("customer-example","STOP"), { messages:[] });
});

test("a lost or malformed write response is never retried or called success", async () => {
  for (const handler of [
    () => { throw new Error("internal transport description"); },
    () => Response.json({ error:"private example" },{status:503}),
    () => new Response("not JSON",{status:200}),
    () => Response.json({}),
  ]) {
    const f = fake(handler);
    await assert.rejects(f.api.sendCustomer("customer-example","Yes"), e =>
      e instanceof ApiError && e.uncertainWrite && !/internal transport|private example/.test(e.message));
    assert.equal(f.calls.length, 1);
  }
});

test("auth, missing case, conflict and input rejection never surface backend details", async () => {
  for (const status of [400,401,403,404,409,429]) {
    const f = fake(() => Response.json({ error:"private example" },{status}));
    await assert.rejects(f.api.takeover("CASE_1",true), e =>
      e instanceof ApiError && e.status === status && !e.uncertainWrite && !e.message.includes("private example"));
    assert.equal(f.calls.length,1);
  }
});

test("inputs outside the public contract never issue requests", () => {
  const f = fake();
  for (const exec of [
    () => f.api.getCase(""), () => f.api.getCustomer("https://example.invalid/"),
    () => f.api.takeover("CASE_1","false"), () => f.api.sendOperator("CASE_1","  "),
    () => f.api.sendCustomer("x","a".repeat(1501)), () => f.api.listCases({ limit: 0 }),
    () => f.api.listCases({ token:"not-a-filter" }),
  ]) assert.throws(exec, TypeError);
  assert.equal(f.calls.length, 0);
});

test("cancelled reads can be dropped silently without losing stale-case protection", async () => {
  const controller = new AbortController();
  controller.abort();
  const f = fake(() => { throw new DOMException("cancelled", "AbortError"); });
  await assert.rejects(f.api.getCase("CASE_1",{signal:controller.signal}), { name:"AbortError" });
  assert.equal(f.calls.length,1);
});
