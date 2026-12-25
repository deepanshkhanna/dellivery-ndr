import assert from "node:assert/strict";
import test from "node:test";
import { requestDays,draftSlot,displayDay,slotKeys } from "../../static/v2/slot-picker.mjs";
const before=new Date("2026-12-26T18:29:59Z"), after=new Date("2026-12-26T18:30:00Z");
test("IST midnight, inclusive three-day horizon, Sunday exclusion",()=>{
  assert.deepEqual(requestDays(before),["2026-12-26","2026-12-28","2026-12-29"]);
  assert.deepEqual(requestDays(after),["2026-12-28","2026-12-29","2026-12-30"]);
  assert.deepEqual(requestDays(new Date("2026-12-31T20:00Z")),["2027-01-01","2027-01-02","2027-01-04"]);
});
test("localized draft asks for one specific day and period; stale or invalid choice produces no draft",()=>{
  for(const [lang,words] of Object.entries({en:["morning","afternoon","evening"],hi:["सुबह","दोपहर","शाम"],hinglish:["subah","dopahar","shaam"],ta:["காலை","மதியம்","மாலை"]})){
    for(let i=0;i<slotKeys.length;i++){
      const draft=draftSlot(lang,"2026-12-28",slotKeys[i],before);
      assert.ok(draft.includes("2026-12-28")); assert.ok(draft.includes(words[i]));
    }
    assert.ok(displayDay(lang,"2026-12-28").length>1);
    assert.equal(draftSlot(lang,"2026-12-27","evening",before),null);
    assert.equal(draftSlot(lang,"2026-12-26","evening",after),null);
    assert.equal(draftSlot(lang,"2026-12-28","overnight",before),null);
  }
});
