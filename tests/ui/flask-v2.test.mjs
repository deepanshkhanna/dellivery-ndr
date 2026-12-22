import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { fileURLToPath } from "node:url";
import { createInterface } from "node:readline";
import test from "node:test";
import { JSDOM } from "jsdom";
import { createDeskApi } from "../../static/v2/api.mjs";

const fixture = fileURLToPath(new URL("./integration_fixture.py", import.meta.url));
const python = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");

test("shipped v2 client operates both pages and their Flask APIs over local HTTP", {timeout: 45000}, async t => {
  const child = spawn(python, ["-u", fixture], {
    windowsHide: true, stdio: ["pipe", "pipe", "inherit"],
    env: {...process.env, PYTHONUTF8:"1", PYTHONIOENCODING:"utf-8"},
  });
  const exit = once(child, "exit");
  exit.catch(()=>{}); // errors are also picked up by the launch guard below
  t.after(async () => {
    if (child.exitCode === null && child.pid) child.stdin.end("\n");
    if (child.pid) await exit;
  });
  const io = createInterface({input:child.stdout});
  const port = await Promise.race([
    once(io, "line").then(([line])=>line),
    exit.then(()=>{throw new Error("Synthetic fixture exited before reporting its port")}),
  ]);
  assert.match(port, /^\d+$/);
  const origin = "http://127.0.0.1:"+port;
  const request = async (p, opts={}) => {
    const url = new URL(p, origin);
    assert.equal(url.origin, origin, "Block external destinations in this fixture");
    return fetch(url, {...opts, signal:opts.signal ?? AbortSignal.timeout(5000)});
  };
  let auth = "";
  const api = createDeskApi({getOpsToken:()=>auth, fetchImpl:request});
  const kind = row=>row.kind ?? row.type ?? row.event;
  const link = detail=>new URL(detail.customer_url, origin).pathname;
  const capability = detail=>link(detail).split("/").at(-1);
  const counts = async ()=>(await request("/_fixture/counters")).json();
  async function checkShell(route, entry) {
    const http = await request(route);
    assert.equal(http.status,200);
    const dom=new JSDOM(await http.text(),{url:origin+route});
    try {
      const doc=dom.window.document;
      assert.ok(doc.querySelector('script[type="module"][src="/static/v2/'+entry+'.mjs"]'));
      for(const el of doc.querySelectorAll('link[rel="stylesheet"],script[src]')){
        const asset=await request(el.getAttribute("href")??el.getAttribute("src"));
        assert.equal(asset.status,200);
      }
    } finally { dom.window.close(); }
  }
  await checkShell("/", "desk");
  await assert.rejects(api.getMetrics(),e=>e.status===401);
  auth="fixture-ops";
  const page1=await api.listCases({limit:2,offset:0}),page2=await api.listCases({limit:2,offset:2});
  assert.equal(page1.total,7);assert.equal(page1.has_more,true);assert.equal(page1.cases.length,2);
  assert.ok(page1.cases.every(x=>!page2.cases.some(y=>x.id===y.id)));
  assert.equal((await api.listCases({q:"no-such-demo"})).total,0);
  const initial=await api.getMetrics();assert.equal(initial.rescued,0);
  const info=async awb=>{const cases=await api.listCases({q:awb});assert.equal(cases.total,1);return api.getCase(cases.cases[0].id)};
  const stop=await info("DEMO-PREPAID"),c=capability(stop);
  await checkShell(link(stop),"customer");
  assert.equal((await api.takeover(stop.id,true)).owner,"human");
  const longText="வணக்கம் நண்பரே. ".repeat(65).trim();
  await api.sendCustomer(c,longText);
  assert((await api.getCase(stop.id)).messages.some(m=>m.text===longText));
  await api.sendOperator(stop.id,"The desk is checking.");
  assert((await api.getCustomer(c)).messages.some(m=>m.text==="The desk is checking."));
  await api.sendCustomer(c,"STOP");
  assert.equal((await api.getCustomer(c)).status,"opted_out");
  await assert.rejects(api.sendOperator(stop.id,"Must not send"),e=>e.status===409);
  assert.equal((await api.sendCustomer(c,"Hello again")).messages.length,0);

  const lost=await info("DEMO-RETRY"),l=capability(lost);
  const propose=await api.sendCustomer(l,"Deliver today evening");
  assert.match(propose.messages.at(-1).text,/2027-01-04, evening/i);
  await assert.rejects(api.sendCustomer(l,"Yes"),e=>e.status===503&&e.uncertainWrite);
  assert.deepEqual(await counts(),{attempts:1,effects:1});
  await api.reviewCase(lost.id);
  assert.equal((await api.getMetrics()).rescued,0);
  assert.deepEqual(await counts(),{attempts:1,effects:1});
  await api.sendCustomer(l,"Yes");
  assert.deepEqual(await counts(),{attempts:2,effects:1});
  assert.equal((await api.getCase(lost.id)).timeline.filter(e=>kind(e)==="tms.applied").length,1);
  assert.equal((await api.getMetrics()).rescued,1);
  assert.equal((await api.sync()).status,"scheduled");
  await assert.rejects(api.getCustomer("nonexistent-synthetic-capability"),e=>e.status===404);
  auth="";await assert.rejects(api.listCases(),e=>e.status===401);
});
