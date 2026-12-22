/* Isolated rendered component tests. Uses installed Chrome + supplied Playwright.
 * No customer fixtures, network writes or backend edits. This does not replace
 * end-to-end tests against the real Flask action and its TMS write evidence. */
"use strict";
const http=require("node:http"), fs=require("node:fs"), path=require("node:path"), assert=require("node:assert/strict");
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||"playwright-core");
const dir=path.resolve(__dirname,"../../static/v2");
const shell='<!doctype html><meta charset="utf-8"><link rel="stylesheet" href="/m.css"><style>body{font:16px Arial;margin:16px}#menu{width:210px;padding:12px;border:1px solid}#filter{position:fixed;right:16px;bottom:16px}#host{height:160px}button{padding:8px}.kpi{font:24px Arial;display:inline-block}</style><button id="action" aria-label="Sync"><b>Sync</b></button><p id="kpi" class="kpi"></p><div id="host"><section id="content">Case details</section></div><button id="filter">Filters</button><div id="menu" hidden><label>Owner <input></label></div><script type="module">import * as m from "/m.mjs";window.motion=m;const t=document.querySelector("#filter"),p=document.querySelector("#menu");t.onclick=()=>m.openPopover(t,p);document.onkeydown=e=>{if(e.key==="Escape")m.closePopover(t,p)}</script>';
(async()=>{
 const server=http.createServer((req,res)=>{
   if(req.url==="/"){res.writeHead(200,{"Content-Type":"text/html; charset=utf-8"});res.end(shell);return;}
   const files={"/m.css":["motion.css","text/css"],"/m.mjs":["motion.mjs","text/javascript"]};
   const f=files[req.url]; if(!f){res.writeHead(404);res.end();return;}res.writeHead(200,{"Content-Type":f[1]});res.end(fs.readFileSync(path.join(dir,f[0])));
 });
 await new Promise(r=>server.listen(0,"127.0.0.1",r));let browser;
 try {
  browser=await chromium.launch({executablePath:process.env.BROWSER_PATH,headless:true});
  const url="http://127.0.0.1:"+server.address().port, p=await browser.newPage({viewport:{width:800,height:600}});
  const errors=[];p.on("pageerror",e=>errors.push(e.message));
  await p.goto(url);await p.waitForFunction(()=>!!window.motion);
  const ack=await p.evaluate(()=>{
    const b=document.querySelector("#action"), orig=b.firstElementChild;
    const end=motion.beginPending(b,"Checking…"), now=[b.disabled,b.getAttribute("aria-busy"),b.getAttribute("aria-label"),!!b.querySelector(".dxm-track"),b.textContent.includes("%")];
    const end2=motion.beginPending(b,"Sending…"); end(); const staleSafe=b.getAttribute("aria-label")==="Sending…";end2();
    return {now,staleSafe,clean:b.firstElementChild===orig&&!b.disabled&&b.getAttribute("aria-label")==="Sync"&&!b.hasAttribute("aria-busy")};
  }); assert.deepEqual(ack,{now:[true,"true","Checking…",true,false],staleSafe:true,clean:true});
  const digit=await p.evaluate(()=>{
    const el=document.querySelector("#kpi");motion.setMetric(el,11.3,"11.3%");const initial=!!el.querySelector(".dxm-digit");motion.setMetric(el,12.3,"12.3%");
    return [initial,el.querySelector(".dxm-reading").textContent,[...el.querySelectorAll(".dxm-digit")].map(d=>d.dataset.place),el.querySelector(".dxm-number").getAttribute("aria-hidden"),el.querySelector(".dxm-strip").getAnimations().length];
  }); assert.deepEqual(digit,[false,"12.3%",["0"],"true",1]);
  await p.waitForFunction(()=>!document.querySelector("#kpi .dxm-number"));assert.equal(await p.locator("#kpi").textContent(),"12.3%");
  assert.equal(await p.evaluate(()=>{motion.setMetric(document.querySelector("#kpi"),12.3,"12.3%");return document.querySelectorAll(".dxm-digit").length;}),0);
  const load=await p.evaluate(async()=>{
    const host=document.querySelector("#host"), c=document.querySelector("#content");
    const fast=motion.showSkeleton(host);fast(c);const instant=host.querySelector(".dxm-ghost")==null;
    const superseded=motion.showSkeleton(host), end=motion.showSkeleton(host);superseded(c);
    await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(r))));
    const busy=host.getAttribute("aria-busy"), concealed=getComputedStyle(c).visibility;end(c);
    return [instant,busy,concealed,!!host.querySelector(".dxm-ghost"),!host.hasAttribute("aria-busy"),getComputedStyle(c).visibility];
  });assert.deepEqual(load,[true,"true","hidden",true,true,"visible"]);await p.locator(".dxm-ghost").waitFor({state:"detached"});
  const t=p.locator("#filter"), panel=p.locator("#menu");await t.focus();await p.keyboard.press("Enter");await panel.waitFor();
  assert.equal(await panel.getAttribute("data-dxm-side"),"above"); await p.keyboard.press("Escape");await panel.waitFor({state:"hidden"});assert.equal(await t.evaluate(el=>el===document.activeElement),true);
  await t.evaluate(el=>{el.style.top="16px";el.style.bottom="auto";}); await t.click();assert.equal(await panel.getAttribute("data-dxm-side"),"below");await p.keyboard.press("Escape");
  // Colour changes are real immediately; geometry is only an inert decoration.
  const burst=await p.evaluate(()=>{
    let count=0;const b=document.querySelector("#action");document.documentElement.dataset.theme="light";
    for(let n=0;n<8;n++)motion.changeTheme(b,()=>{
      count++;document.documentElement.dataset.theme=document.documentElement.dataset.theme==="dark"?"light":"dark";
    });
    const ink=document.querySelector(".dxm-ink-veil");
    return [count,document.documentElement.dataset.theme,document.querySelectorAll(".dxm-ink-veil").length,ink.inert,getComputedStyle(ink).pointerEvents];
  });assert.deepEqual(burst,[8,"light",1,true,"none"]);
  await p.evaluate(()=>{const b=document.querySelector("#action");window.themeSwitches=0;b.onclick=e=>motion.changeTheme(e,()=>window.themeSwitches++);});
  const action=p.locator("#action");await action.focus();
  for(let n=0;n<4;n++){await p.keyboard.press("Enter");await p.waitForTimeout(35);}
  const box=await action.boundingBox();
  for(let n=0;n<4;n++){await p.mouse.click(box.x+box.width/2,box.y+box.height/2);await p.waitForTimeout(35);}
  await p.waitForFunction(()=>window.themeSwitches===8&&!document.querySelector(".dxm-ink-veil"));
  await p.setViewportSize({width:390,height:844});await p.emulateMedia({reducedMotion:"reduce"});
  const reduced=await p.evaluate(()=>{
    const k=document.querySelector("#kpi"),b=document.querySelector("#action");motion.setMetric(k,9.9,"9.9%");
    const done=motion.beginPending(b,"Checking");const staticBar=getComputedStyle(b.querySelector(".dxm-slug")).animationName;done();
    let applied=0;motion.changeTheme(b,()=>{document.documentElement.dataset.theme="dark";applied++;});
    return [k.textContent,k.querySelectorAll(".dxm-digit").length,staticBar,applied,document.querySelector(".dxm-ink-veil")===null,document.documentElement.scrollWidth<=innerWidth];
  });assert.deepEqual(reduced,["9.9%",0,"none",1,true,true]);assert.deepEqual(errors,[]);console.log("PASS: installed Chrome rendered v2 motion primitives; request-state cleanup, changed digits only, real painted handoff, menu placement/Escape and reduced motion.");
 }finally{await browser?.close();server.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
