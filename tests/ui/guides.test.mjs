import test from "node:test";
import assert from "node:assert/strict";
import {guideRows,guideDetail} from "../../static/v2/guides.mjs";
const row=(awb,id="a",status="open",owner="agent")=>({awb,id,status,owner,reason:"CUSTOMER_NOT_REACHABLE"});
const page=cases=>({total:cases.length,has_more:false,cases});
test("guides bind only exact fictional AWBs in the current complete unfiltered page",()=>{
 const data=[row("DEMO-SLOT"),row("DEMO-RETRY","b"),row("DEMO-STOP","c","escalated","human")];
 assert.deepEqual(guideRows(page(data),0,{}).map(g=>[g.id,g.unavailable]),[["a",null],["b",null],["c",null]]);
 assert.equal(guideRows(page(data),0,{q:"slot"}),null);
 assert.equal(guideRows(page(data),1,{}),null);
 assert.equal(guideRows({...page(data),has_more:true},0,{}),null);
 assert.equal(guideRows({...page(data),total:4},0,{}),null);
 assert.equal(guideRows(page([row("DEMO-SLOT"),row("DEMO-SLOT","b")]),0,{})[0].id,null);
 assert.equal(guideRows(page([row("NOT-DEMO")]),0,{})[0].unavailable,"Case unavailable");
 assert.equal(guideRows(page([row("DEMO-SLOT","a","resolved")]),0,{})[0].unavailable,"Case closed");
});
test("expected guidance stays separate from server state; stale records and sessions cannot supply a draft",()=>{
 const s={awb:"DEMO-RETRY",id:"a"},now=new Date("2026-12-26T20:30:00Z");
 const view=guideDetail(s,row(s.awb),now);
 assert.match(view.prompt,/2026-12-28/); assert.match(view.inspect,/If the chat offers/); assert.equal(view.status,"open");
 for(const record of [null,row(s.awb,"other-session-id"),row("DEMO-SLOT")])assert.equal(guideDetail(s,record),null);
 for(const c of [row(s.awb,"a","closed"),row(s.awb,"a","open","human"),{...row(s.awb),resolved_at:"date"}])assert.equal(guideDetail(s,c,now).prompt,null);
 assert.equal(guideDetail({awb:"DEMO-STOP",id:"a"},row("DEMO-STOP","a","escalated","human")).prompt,"STOP");
});
