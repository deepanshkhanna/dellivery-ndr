// Optional guide for fictional reviewer cases. Navigation only: no API, writes, or storage.
import {requestDays, draftSlot} from "./slot-picker.mjs";
import {summarizeSession} from "./worklist.mjs";

const guides=[
  {awb:"DEMO-SLOT",title:"Reschedule a delivery",inspect:"In customer chat, request a slot. Check the date and time shown before you confirm. The timeline should show an acknowledged reattempt only after confirmation."},
  {awb:"DEMO-RETRY",title:"Recover from a lost response",inspect:"Request a slot and check the confirmation. This fixture simulates a lost carrier response. If the chat offers Retry same message, retry that turn rather than creating another request. Inspect the timeline: an uncertain response is not an acknowledgement."},
  {awb:"DEMO-STOP",title:"Stop future outreach",inspect:"Send STOP in the fictional customer chat only if you want to test opt-out. Inspect the acknowledgement, the case state and the disabled outreach controls. It does not undo any action already accepted by the carrier."},
];
const lookup=new Map(guides.map(g=>[g.awb,g]));
const terminal=new Set(["opted_out","closed","resolved","rto","cancelled"]);
function availability(c,awb) {
  if(!c) return "Case unavailable";
  if(c.resolved_at || terminal.has(c.status)) return "Case closed";
  if(!["open","awaiting"].includes(c.status) && !(awb==="DEMO-STOP" && c.status==="escalated")) return "Not available in this state";
  if(c.owner!=="agent" && !(awb==="DEMO-STOP" && c.owner==="human")) return "Not available for this owner";
  return null;
}
export function guideRows(page,offset,filters) {
  if(!summarizeSession(page,offset,filters)) return null;
  return guides.map(g=>{
    const matches=page.cases.filter(c=>c.awb===g.awb);
    const c=matches.length===1?matches[0]:null;
    return {...g,id:c?.id??null,unavailable:availability(c,g.awb)};
  });
}
export function guideDetail(selection,record,instant=new Date()) {
  if(!selection || !record || selection.id!==record.id || selection.awb!==record.awb) return null;
  const g=lookup.get(record.awb);
  if(!g)return null;
  const unavailable=availability(record,g.awb);
  const prompt=unavailable?null:g.awb==="DEMO-STOP"?"STOP":draftSlot("en",requestDays(instant)[0],"evening",instant);
  return {...g,prompt,unavailable,status:record.status,owner:record.owner};
}
export function bindGuides(root,card,open) {
  const doc=root.ownerDocument;
  const buttons=root.querySelector(".guide-buttons"), title=card.querySelector(".guide-title"),
    inspect=card.querySelector(".guide-inspect"), observed=card.querySelector(".guide-observed"),
    draft=card.querySelector("textarea"), label=card.querySelector(".guide-example");
  let rows=null,fingerprint=null,selection=null,draftKey=null;
  buttons.addEventListener("click",e=>{
    const key=e.target.closest("button")?.dataset.awb;
    const g=rows?.find(row=>row.awb===key);
    if(!g || g.unavailable || !g.id) return;
    open(g.id,g.awb);
  });
  return {
    list(page,offset,filters){
      rows=guideRows(page,offset,filters);
      if(!rows){root.hidden=true;root.open=false;buttons.replaceChildren();fingerprint=null;return;}
      const key=JSON.stringify(rows.map(g=>[g.id,g.unavailable]));
      if(key===fingerprint)return;
      fingerprint=key;
      const focused=doc.activeElement?.dataset.awb;
      const nodes=rows.map(g=>{
        const b=doc.createElement("button");
        b.type="button";b.className="ds-button ds-button--quiet";b.dataset.awb=g.awb;
        b.textContent=g.title+(g.unavailable?" · "+g.unavailable:"");
        b.disabled=!!g.unavailable;return b;
      });
      buttons.replaceChildren(...nodes);root.hidden=false;
      if(focused){(nodes.find(b=>b.dataset.awb===focused&&!b.disabled)??root.querySelector("summary")).focus({preventScroll:true});}
    },
    select(id,awb){
      const g=rows?.find(g=>g.id===id&&g.awb===awb&&!g.unavailable);
      selection=g?{id,awb}:null; card.hidden=true;draft.value="";draftKey=null;
    },
    detail(record){
      const g=guideDetail(selection,record);
      if(!g){card.hidden=true;draft.value="";draftKey=null;return;}
      title.textContent=g.title; inspect.textContent=g.inspect;
      observed.textContent="Latest case state: "+g.status.replaceAll("_"," ")+" · owner: "+g.owner+".";
      if(g.unavailable)observed.textContent+=" "+g.unavailable+"; no new example is offered.";
      if(draftKey!==g.prompt){
        // Never overwrite a reviewer's edit when the existing case is polled.
        if(draft.value==="" || draft.value===draftKey || !g.prompt)draft.value=g.prompt??"";
        draftKey=g.prompt;
      }
      label.hidden=!g.prompt;card.hidden=false;
    }
  };
}
