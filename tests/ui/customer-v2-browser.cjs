// Launch only our own temporary synthetic Flask fixture. No account or live carrier.
"use strict";
const assert = require("node:assert/strict");
const {spawn}=require("node:child_process");
const path=require("node:path");
const {chromium}=require(process.env.PLAYWRIGHT_MODULE || "playwright-core");
const appToken="customer-local-test", root=path.resolve(__dirname,"../..");
const fixture=[
  "from datetime import date","from pathlib import Path","from tempfile import TemporaryDirectory",
  "from werkzeug.serving import make_server","from scripts.local_demo import create_demo",
  "with TemporaryDirectory(prefix='dellivery-customer-test-') as d:",
  " app,_,_=create_demo(Path(d)/'chat.sqlite3',testing=True,ops_token='customer-local-test',clock=lambda:date(2027,1,4))",
  " with make_server('127.0.0.1',0,app,threaded=True) as s:",
  "  print(s.server_port,flush=True)","  s.serve_forever()"
].join("\n");
const headers={Authorization:"Bearer "+appToken,"Content-Type":"application/json"};
(async()=>{
  assert(process.env.BROWSER_PATH,"Set BROWSER_PATH to an installed Chrome executable");
  const child=spawn(process.env.PYTHON || "python",["-u","-c",fixture],{cwd:root,windowsHide:true,stdio:["ignore","pipe","ignore"]});
  let browser;
  try{
    const port=await new Promise((ok,no)=>{
      const timeout=setTimeout(()=>no(Error("Synthetic fixture did not start")),10000);
      let out="";child.stdout.on("data",d=>{out+=d;if(/^\d+\s*$/.test(out)){clearTimeout(timeout);ok(Number(out.trim()));}});
      child.once("error",no);child.once("exit",()=>no(Error("Fixture exited")));
    });
    const origin="http://127.0.0.1:"+port;
    const ops=async (route,opts={})=>{const res=await fetch(origin+"/api/ops/"+route,{...opts,headers});
      assert(res.ok,"Fixture setup failed: "+res.status);return res.json();};
    const list=(await ops("cases?limit=50")).cases;
    const info=async awb=>ops("cases/"+list.find(x=>x.awb===awb).id);
    browser=await chromium.launch({headless:true,executablePath:process.env.BROWSER_PATH});
    const page=await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true});
    page.setDefaultTimeout(6500);
    const errors=[],allWrites=[]; page.on("pageerror",e=>errors.push(e.message));
    page.on("request",req=>{assert.equal(new URL(req.url()).origin,origin);if(req.method()==="POST")allWrites.push(req.postDataJSON()?.text);assert(!req.headers().authorization);});
    const open=async awb=>{const rec=await info(awb), u=new URL(rec.customer_url,origin);assert.equal(u.origin,origin);await page.goto(u.href);
      await page.waitForFunction(()=>document.querySelector("#cust-messages article"));return rec;};
    const verifyFrame=async()=>{const dims=await page.evaluate(()=>({width:innerWidth,scroll:document.documentElement.scrollWidth,footer:document.querySelector("footer").getBoundingClientRect().bottom,h:innerHeight}));assert(dims.scroll<=dims.width+1);assert(dims.footer<=dims.h+1);};
    const send=async t=>{await page.locator("#cust-input").fill(t);await page.locator("#cust-send").click();};
    await open("DEMO-PREPAID");assert.equal(await page.locator("html").getAttribute("lang"),"ta");assert.match(await page.locator("#cust-messages").innerText(),/[\u0b80-\u0bff]/u);await verifyFrame();
    await page.waitForFunction(()=>document.documentElement.dataset.theme==="dark");await page.locator("#chat-theme").click();await page.waitForFunction(()=>document.documentElement.dataset.theme==="light");
    await page.locator("#chat-theme").click();await page.waitForFunction(()=>document.documentElement.dataset.theme==="dark");
    await open("DEMO-ADDRESS");assert.equal(await page.locator("html").getAttribute("lang"),"hi-Latn");
    await open("DEMO-RETURN");assert.equal(await page.locator("html").getAttribute("lang"),"hi");await verifyFrame();
    await open("DEMO-RETRY");await page.locator("#chat-draft-time").focus();await page.keyboard.press("Enter");await page.locator("#slot-day").waitFor();assert.equal(await page.locator("#cust-input").inputValue(),"");await verifyFrame();await page.locator("#slot-period").selectOption("evening");await page.locator("#slot-insert").click();assert.match(await page.locator("#cust-input").inputValue(),/\d{4}-\d{2}-\d{2} in the evening/);assert.deepEqual(allWrites,[]);
    await send("Deliver today evening");await page.waitForFunction(()=>/re-attempt on 2027-01-04, evening\. Is that correct\?/i.test(document.querySelector("#cust-messages").innerText));
    await send("Yes");await page.locator("#chat-retry").waitFor();await page.waitForFunction(()=>!document.querySelector("#chat-retry").disabled);
    assert.equal(await page.locator("#cust-input").isDisabled(),true);
    assert.deepEqual(allWrites,["Deliver today evening","Yes"]);
    assert.match(await page.locator("#chat-notice").innerText(),/couldn.t verify/i);
    assert(!(await page.locator("body").innerText()).includes("DEMO-RETRY"),"Customer UI must not invent an AWB");
    if(process.env.CUSTOMER_CAPTURE){await page.screenshot({path:process.env.CUSTOMER_CAPTURE,animations:"disabled"});}
    await page.locator("#chat-retry").click();
    await page.waitForFunction(()=>document.querySelector("#cust-status").textContent==="Chat closed");
    assert.deepEqual(allWrites,["Deliver today evening","Yes","Yes"]);await verifyFrame();
    const seen=await info("DEMO-RETRY");assert.equal(seen.timeline.filter(x=>x.kind==="tms.applied"||x.type==="tms.applied"||x.event==="tms.applied").length,1);
    await page.emulateMedia({reducedMotion:"reduce"});const stop=await open("DEMO-STOP");await ops("cases/"+stop.id+"/takeover",{method:"POST",body:JSON.stringify({active:true})});
    await send("Hello team");await page.waitForFunction(()=>document.querySelector("#cust-messages").textContent.includes("Hello team"));
    await page.locator("#stop-closed").click();await page.waitForFunction(()=>document.querySelector("#cust-status").textContent==="Chat stopped");
    assert(await page.locator("#cust-form").isHidden());assert(await page.locator("#stop-closed").isHidden());
    await require("./customer-v2-recovery.cjs")({page,origin,ops,info,open,send});
    const unavailable=await page.goto(origin+"/chat/unknown-link");assert.equal(unavailable.status(),404);
    assert.equal(await page.locator("#cust-input").count(),0);assert.deepEqual(errors,[]);console.log("PASS: actual Chrome + isolated Flask; 4 languages, mobile fit, draft-only prompts, unknown write → explicit retry → one effect, takeover + STOP, lost customer acknowledgement, concurrent update, stale read, explicit new draft, Unicode length, invalid link, theme and no remote requests.");
  }finally{if(browser)await browser.close();child.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});
