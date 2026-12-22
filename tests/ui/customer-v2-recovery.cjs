"use strict";

const assert = require("node:assert/strict");

// All mutations are confined to the caller's private loopback Flask test DB.
// The network shim controls when responses arrive; the real app owns the transcript.
module.exports = async function checkRecovery({ page, origin, ops, info, open, send }) {
  const demo = await open("DEMO-SLOT");
  const url = new URL(demo.customer_url, origin);
  assert.equal(url.origin, origin);
  const api = url.pathname.replace("/chat/", "/api/customer/");
  const compose = page.locator("#cust-input");
  const retry = page.locator("#chat-retry");
  const fresh = page.locator("#chat-new");
  const note = page.locator("#chat-notice");
  const snapshot = async () => (await fetch(origin + api)).json();
  const count = async text => (await snapshot()).messages.filter(m=>m.role==="customer" && m.text===text).length;
  const stats = () => ops("metrics");
  const metricsBefore = await stats();
  await ops("cases/"+demo.id+"/takeover", {method:"POST",body:JSON.stringify({active:true})});

  const check = async () => {
    const response = page.waitForResponse(r => new URL(r.url()).pathname === api && r.request().method()==="GET");
    await page.locator("#chat-refresh").click();
    await response;
    await page.waitForFunction(()=>!document.querySelector("#chat-refresh").disabled);
  };
  const writes = [];
  const observe = r => { if(r.method()==="POST" && new URL(r.url()).pathname===api+"/messages") writes.push(r.postDataJSON().text); };
  page.on("request",observe);
  try {
    // The operator owns the case. The server accepted the message but no bot is due to reply.
    const accepted = "Can the desk check the gate?";
    await page.route("**/api/customer/*/messages",async route=>{
      assert.equal((await route.fetch()).status(),200);
      await route.abort("failed");
    },{times:1});
    await send(accepted);
    await page.waitForFunction(()=>document.querySelector("#chat-notice").innerText.includes("is in this conversation"));
    assert.equal(await count(accepted),1);
    assert(await retry.isHidden()); assert(await fresh.isHidden());
    assert.equal(await compose.inputValue(),""); assert(await compose.isEnabled());
    await check(); assert.equal(await count(accepted),1);

    // A second session records a different message before the first tab can reconcile.
    const staleDraft = "Please check which entrance.", newer = "The north entrance is open.";
    await page.route("**/api/customer/*/messages",async route=>{
      const r=await fetch(origin+api+"/messages",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text:newer})});
      assert.equal(r.status,200);
      await route.abort("failed");
    },{times:1});
    await send(staleDraft);
    await page.waitForFunction(()=>document.querySelector("#chat-notice").innerText.includes("New activity appeared"));
    assert.equal(await count(staleDraft),0); assert.equal(await count(newer),1);
    assert(await retry.isHidden()); assert(await compose.isEnabled()); assert.equal(await compose.inputValue(),"");
    await check(); assert(await compose.isEnabled());

    // Generic failure (including a generic 503) is NOT the carrier's explicit retry contract.
    for(const method of ["disconnect","generic-503"]){
      const abandoned = "Please check later: "+method;
      await page.route("**/api/customer/*/messages", route=>method==="disconnect" ? route.abort("failed")
        : route.fulfill({status:503,json:{error:"Service temporarily unavailable."}}),{times:1});
      await send(abandoned); await fresh.waitFor();
      assert(await retry.isHidden()); assert(await compose.isDisabled()); assert.equal(await count(abandoned),0);
      const posts=writes.length;
      await fresh.click();
      assert(await compose.isEnabled()); assert.equal(await compose.inputValue(),"");
      assert.equal(writes.length,posts); assert.equal(await count(abandoned),0);
    }

    // A genuine input event respects the 1,500-code-point contract, not 1,500 UTF-16 units.
    const parcel="\u{1f4e6}", full=parcel.repeat(1500);
    await compose.focus(); await page.keyboard.insertText(full+parcel);
    assert.equal(await compose.inputValue(),full); await compose.fill("");
    const mixed="Delivery <north> & \u0627\u0644\u0628\u0627\u0628 \u0926\u0930\u0935\u093e\u091c\u093e \u0b95\u0ba4\u0bb5\u0bc1 "+parcel.repeat(800);
    await compose.focus(); await page.keyboard.insertText(mixed);
    assert.equal(await compose.inputValue(),mixed);
    await page.evaluate(()=>{
      const button=document.querySelector("#cust-send");button.click();button.click();document.querySelector("#cust-form").requestSubmit();
    });
    await page.waitForFunction(t=>Array.from(document.querySelectorAll("#cust-messages article p")).some(p=>p.textContent===t),mixed);
    assert.equal(await count(mixed),1); assert.equal(writes.filter(t=>t===mixed).length,1);
    const literal=await page.evaluate(t=>{const p=Array.from(document.querySelectorAll("#cust-messages article p")).find(p=>p.textContent===t);return [p.childElementCount,p.dir];},mixed);
    assert.deepEqual(literal,[0,"auto"]);
    assert.deepEqual(await stats(),metricsBefore,"an ordinary human conversation cannot rescue/resolve a shipment");
    assert.equal((await info("DEMO-SLOT")).timeline.filter(e=>(e.kind??e.type??e.event)==="tms.applied").length,0);

    // An older successful GET must not erase a verified later message or re-enable a write.
    const current=await snapshot();
    await page.route("**/api/customer/*",r=>r.fulfill({json:{...current,messages:current.messages.slice(0,-1)}}),{times:1});
    await check(); assert(await compose.isDisabled());
    assert.match(await note.innerText(),/couldn.t load the latest chat/i);
    assert(await page.getByText(mixed,{exact:true}).isVisible()); await check(); assert(await compose.isEnabled());
    await page.setViewportSize({width:320,height:430}); await compose.focus();
    const display=await page.evaluate(()=>{const rect=document.querySelector("#cust-input").getBoundingClientRect(),reader=document.querySelector("#chat-scroll");return {fits:document.documentElement.scrollWidth<=innerWidth,visible:rect.top>=0&&rect.bottom<=innerHeight,scrolls:reader.scrollHeight>reader.clientHeight};});
    assert.deepEqual(display,{fits:true,visible:true,scrolls:true});
    await page.setViewportSize({width:390,height:844});
  } finally {
    page.off("request",observe);
  }
};
