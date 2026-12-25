/* Installed Chrome only. Isolated synthetic Flask instance; no live carrier. */
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const fs=require("node:fs"),path=require("node:path");
const {chromium}=require(process.env.PLAYWRIGHT_MODULE || "playwright-core");
const root=path.resolve(__dirname,"../.."),token="local-desk-v2-tests";
const src=[
 "from tempfile import TemporaryDirectory","from pathlib import Path","from datetime import date",
 "from werkzeug.serving import make_server","from scripts.local_demo import create_demo",
 "with TemporaryDirectory() as temp:",
 " app, _, _=create_demo(Path(temp)/'desk.sqlite',testing=True,ops_token='"+token+"',clock=lambda:date(2027,1,4))",
 " with make_server('127.0.0.1',0,app,threaded=True) as server:",
 "  print(server.server_port,flush=True)","  server.serve_forever()"
].join("\n");
async function main(){
 const server=spawn(process.env.PYTHON||"python",["-u","-c",src],{cwd:root,windowsHide:true,stdio:["ignore","pipe","ignore"]});
 let browser;
 try{
 const port=await new Promise((resolve,reject)=>{let buf="";const t=setTimeout(()=>reject(new Error("Fixture not ready")),10000);server.stdout.on("data",b=>{buf+=b;if(/^\d+\s*$/.test(buf)){clearTimeout(t);resolve(Number(buf))}});server.once("exit",()=>{clearTimeout(t);reject(new Error("Fixture exited"))})});
 browser=await chromium.launch({executablePath:process.env.BROWSER_PATH,headless:true});
 const page=await browser.newPage({viewport:{width:1366,height:768}});page.setDefaultTimeout(6000);
 const errors=[];page.on("pageerror",e=>errors.push(e.message));
 const u="http://127.0.0.1:"+port;
 async function shot(n){if(process.env.SCREENSHOTS_DIR){await page.waitForFunction(()=>!document.querySelector(".dxm-loading,.dxm-skeleton,.dxm-ghost"));await page.evaluate(()=>Promise.allSettled(document.getAnimations().filter(a=>a.effect?.getTiming().iterations!==Infinity).map(a=>a.finished)));await page.evaluate(()=>window.scrollTo({top:0,behavior:"instant"}));fs.mkdirSync(process.env.SCREENSHOTS_DIR,{recursive:true});await page.screenshot({path:path.join(process.env.SCREENSHOTS_DIR,n+".png")})}}
 await page.goto(u);await page.locator("#token").fill("wrong");await page.locator("#unlock").click();await page.locator("#auth-error").waitFor();
 await page.locator("#token").fill(token);await page.locator("#unlock").click();await page.locator("#rows button").first().waitFor();assert.equal(await page.locator("#rows tr").count(),7);
 assert.equal(await page.locator("#m-contacted").getAttribute("aria-label")||await page.locator("#m-contacted").innerText(),"7");
 assert.ok(await page.locator("#rows tr").nth(5).evaluate(el=>el.getBoundingClientRect().bottom<innerHeight));await page.waitForFunction(()=>document.querySelectorAll(".dxm-ghost").length===0);await shot("desk-ledger");
 await page.locator("#view-desk").click();await page.waitForFunction(()=>[...document.querySelectorAll(".owner-cell")].every(e=>e.textContent==="Ops desk"));
 await page.locator("#view-all").click();await page.waitForFunction(()=>document.querySelectorAll("#rows tr").length===7);
 await page.locator("#filters").focus();await page.keyboard.press("Enter");await page.locator("#language").waitFor();await page.keyboard.press("Escape");assert.equal(await page.evaluate(()=>document.activeElement.id),"filters");
 await page.locator("#query").fill("DEMO-SLOT");await page.waitForFunction(()=>document.querySelectorAll("#rows tr").length===1);
 await page.locator("#rows button").first().click();await page.locator("#case-title").waitFor();assert.equal(await page.locator("#case-id").textContent(),"Case file / DEMO-SLOT");
 await page.locator("#takeover").click();await page.locator("#compose").waitFor();await page.locator("#reply").fill("Please confirm the preferred slot.");await page.locator("#send").click();await page.getByText("Please confirm the preferred slot.",{exact:true}).waitFor();
 await page.locator("#timeline-tab").click();await page.getByText("Operator took over",{exact:true}).waitFor();await page.locator("#review").click();await page.locator("#review-result").waitFor();await shot("desk-case");
 await page.locator("#back").click();await page.locator("#ledger-title").waitFor();assert.equal(await page.locator("#query").inputValue(),"DEMO-SLOT");assert.equal(await page.locator("#rows tr").count(),1);
 await page.waitForFunction(()=>document.documentElement.dataset.theme==="dark");await page.locator("#theme").click();await page.waitForFunction(()=>document.documentElement.dataset.theme==="light");await page.setViewportSize({width:390,height:844});await page.locator("#query").fill("");await page.waitForFunction(()=>document.querySelectorAll("#rows tr").length===7);
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await shot("desk-compact");
 await page.locator("#lock").click();await page.locator("#token").waitFor();assert.equal(await page.locator("#rows tr").count(),0);assert.equal(await page.locator("#messages").innerText(),"");
 assert.deepEqual(errors,[]);console.log("PASS: Windows browser desk v2 — auth, real metrics/ledger, local filters & focus, case/Back restoration, takeover, manual reply, timeline, carrier review, dark, mobile fit, lock.");
 }finally{await browser?.close();server.kill()}
}
main().catch(e=>{console.error(e);process.exitCode=1});

