import assert from "node:assert/strict";
import test from "node:test";
import {starterView, quickReply} from "../../static/v2/reply-starters.mjs";
const record={id:"a",language:"en",status:"escalated",owner:"human",timeline:[]};
const ready={selected:"a",record,fresh:true,locked:false,busy:false,uncertain:false,draft:""};
test("operator can insert localized neutral drafts only in an eligible conversation",()=>{
  const seen=new Set();
  for(const language of ["en","hi","hinglish","ta"]){
    const state={...ready,record:{...record,language,timeline:[{type:"tms.unconfirmed"}]}};
    for(const kind of ["time","landmark","pending"]){
      const v=quickReply(state,kind);
      assert.ok(typeof v==="string"&&v.length>15&&v.length<300);
      if(language==="hi")assert.match(v,/[\u0900-\u097f]/u);
      if(language==="ta")assert.match(v,/[\u0b80-\u0bff]/u);
      seen.add(v);
    }
  }
  assert.equal(seen.size,12);
});
test("fail closed for any nonblank composer, unknown/closed case, suppression, stale or uncertain state",()=>{
  for(const delta of [{busy:true},{uncertain:true},{draft:"x"},{draft:" "},{locked:true},{fresh:false},{selected:"b"},{selected:null}])
    assert.equal(quickReply({...ready,...delta},"time"),null);
  for(const delta of [{owner:"agent"},{status:"closed"},{status:"rto"},{status:"opted_out"},{status:"resolved"},{status:"cancelled"},{status:"new-unrecognized-state"},{language:"unsupported"},{language:"__proto__"},{resolved_at:"2026-12-25"},{timeline:[{type:"outreach.suppressed"}]},{timeline:[{type:"consent.revoked"}]}])
    assert.equal(starterView({...ready,record:{...record,...delta}}),null);
  assert.equal(quickReply(ready,"constructor"),null);
});
test("never draft unconfirmed carrier status without current supporting evidence",()=>{
  const pending = timeline => quickReply({...ready,record:{...record,timeline}},"pending");
  assert.equal(pending([]),null);
  for(const e of [{type:"tms.intent"},{type:"tms.unconfirmed"}]){
    assert.ok(pending([e,{type:"message.human"}]));
    for(const reset of [{type:"tms.applied"},{type:"tms.pending_superseded"},{type:"case.escalated",detail:{reason:"tms_rejection"}}])
      assert.equal(pending([e,reset]),null);
  }
});
