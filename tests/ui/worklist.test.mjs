import assert from "node:assert/strict";
import test from "node:test";
import {summarizeSession} from "../../static/v2/worklist.mjs";
const row=(id,reason,status,rescued=false)=>({id,awb:"DEMO-"+id,reason,status,rescued});
const page=cases=>({cases,total:cases.length,has_more:false});
const data=[row("A","ADDRESS_ISSUE","open"),row("B","ADDRESS_ISSUE","escalated"),row("C","X_NEW","opted_out"),row("D","X_NEW","rto"),row("E","COD_NOT_READY","awaiting_payment",true)];
test("count cases once by reason and exact current state; distinguish recovery facts from deliveries",()=>{
  const x=summarizeSession(page(data),0,{q:"",owner:""}); assert.equal(x.total,5); assert.equal(x.recorded,1);
  assert.equal(x.groups.reduce((n,g)=>n+[...g.counts.values()].reduce((a,b)=>a+b,0),0),x.total);
  const other=x.groups.find(g=>g.reason==="Other reason");
  assert.deepEqual([...other.counts],[["Opted out",1],["Return to origin",1]]);
  assert.deepEqual(x.groups.find(g=>g.reason==="Address issue").cases.map(c=>c.id),["A","B"]);
  const next=summarizeSession(page([{...data[0],status:"resolved",rescued:true},...data.slice(1)]),0,{});
  const group=next.groups.find(g=>g.reason==="Address issue"); assert.equal(group.counts.get("Resolved"),1);
  assert.ok(!group.counts.has("Open")); assert.equal(next.total,5); assert.equal(next.recorded,2);
  assert.equal(summarizeSession(page([row("X","__proto__","unknown")]),0,{}).groups[0].cases[0].state,"Other state");
});
test("hide unavailable or filtered snapshots instead of overstating the full sample",()=>{
  for (const f of ["q","reason","status","owner","language"]) assert.equal(summarizeSession(page(data),0,{[f]:"active"}),null);
  for (const p of [{...page(data),has_more:true},{...page(data),total:8},{...page(data),has_more:undefined},page([data[0],data[0]]),page([row("","X","open")])]) assert.equal(summarizeSession(p,0,{}),null);
  assert.equal(summarizeSession(page(data),25,{}),null);
  assert.deepEqual(summarizeSession(page([]),0,{}),{total:0,recorded:0,groups:[]});
});
