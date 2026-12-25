import {bindReplyStarters} from "./reply-starters.mjs";
import {bindGuides} from "./guides.mjs";
import {bindWorklist} from "./worklist.mjs";
import { createDeskApi } from "./api.mjs";
import {beginPending, setMetric, showSkeleton, openPopover, closePopover, changeTheme, revealCase} from "./motion.mjs";

const $ = id => document.getElementById(id);
const set = (id, v) => { $(id).textContent = String(v ?? "—"); };
const hide = (id, yes) => { $(id).hidden = yes; };
function node(tag, v, cls) { const el = document.createElement(tag); if(v != null) el.textContent=v; if(cls) el.className=cls; return el; }
function ic(name) { const ns="http://www.w3.org/2000/svg",s=document.createElementNS(ns,"svg"),u=document.createElementNS(ns,"use"); s.setAttribute("class","ic");s.setAttribute("aria-hidden","true");u.setAttribute("href","#"+name);s.append(u);return s; }
const reasonNames={CUSTOMER_NOT_REACHABLE:"Customer unreachable",ADDRESS_ISSUE:"Address issue",CUSTOMER_REFUSED:"Delivery refused",FUTURE_DELIVERY_REQUESTED:"Later delivery requested",COD_NOT_READY:"Cash not ready"};
const statusNames={open:"Open",awaiting:"Awaiting reply",awaiting_payment:"Awaiting payment",escalated:"Desk review",rto:"Return to origin",resolved:"Resolved",opted_out:"Opted out",closed:"Closed"};
const langNames={en:"English",hi:"Hindi",hinglish:"Hinglish",ta:"Tamil"};
const ownerNames={agent:"Recovery agent",human:"Ops desk"};
const actionNames={reattempt:"Re-attempt",address:"Address update",payment_mode:"Payment mode change",rto:"Return to origin",opt_out:"Opt-out"};
const icons={CUSTOMER_NOT_REACHABLE:"phone",ADDRESS_ISSUE:"pin",CUSTOMER_REFUSED:"icon-back",FUTURE_DELIVERY_REQUESTED:"clock",COD_NOT_READY:"cash"};
const eventNames={"ndr.received":"Delivery exception received","message.agent":"Recovery agent message","message.customer":"Customer message","message.human":"Operator reply","consent.revoked":"Customer opted out","consent.recovered":"Opt-out processing resumed","outreach.reminder":"Reminder sent","outreach.suppressed":"Outreach suppressed","tms.intent":"Carrier write staged","tms.unconfirmed":"Carrier response unconfirmed","tms.applied":"Carrier write acknowledged","tms.pending_superseded":"Previous instruction superseded","case.review_required":"Desk review required","case.escalated":"Case escalated","ops.takeover":"Operator took over","ops.released":"Desk control released","ops.tms_review_checked":"Carrier record checked"};
const own=(map,k)=>Object.hasOwn(map,k)?map[k]:null;
const pretty = (v, map={}) => own(map,v) ?? (typeof v === "string" && /^[\w.-]{1,64}$/.test(v) ? v.replace(/[_.-]+/g," ").toLowerCase().replace(/^./, x=>x.toUpperCase()) : "Not specified");
const shortD=new Intl.DateTimeFormat("en-GB",{timeZone:"Asia/Kolkata",day:"2-digit",month:"short",hour:"2-digit",minute:"2-digit",hour12:false});
function stamp(v) { if(v==null||v==="")return "—"; let d=new Date(typeof v==="number"&&v<1e12?v*1000:v);return Number.isNaN(+d)?"—":shortD.format(d); }
const closed = c => c && ["opted_out","closed","resolved","rto","cancelled"].includes(c.status);
const tone = c => c.status==="escalated"?"attention":c.rescued?"success":"neutral";
const code = e => e?.type ?? e?.event;
const validId = v => typeof v==="string" && /^[a-zA-Z0-9_-]+$/.test(v);
function getSaved(store,key) {try{return window[store].getItem(key)??""}catch{return ""}}
function save(store,key,value) {try{if(value)window[store].setItem(key,value);else window[store].removeItem(key)}catch{}}
const isDemo=location.pathname.startsWith("/demo/");
let token=isDemo?"":getSaved("sessionStorage","ndr-desk-access"), theme=getSaved("localStorage","dellivery-theme")==="light"?"light":"dark";
if(isDemo){const label=document.querySelector(".top-title");label.textContent="Reviewer demo · synthetic data only";document.querySelector(".ledger-intro p").textContent="Interactive fictional shipments. Do not enter real customer data. Demo session expires after 30 minutes.";}
function applyTheme(){document.documentElement.dataset.theme=theme;$("theme").setAttribute("aria-pressed",String(theme==="dark"))}
applyTheme();$("theme").addEventListener("click",e=>changeTheme(e,()=>{theme=theme==="dark"?"light":"dark";applyTheme();save("localStorage","dellivery-theme",theme)}));
const api=createDeskApi({getOpsToken:()=>token});
const limit=25; let offset=0,rows=[],selected=null,current=null,locked=false,epoch=0,lists=0,details=0,reviews=0,busy=false,reviewHold=false,lastCase="",lastList="",lastMetric="",restoreY=0,searchTimer,filters={q:"",status:"",reason:"",owner:"",language:""};
let listSkeleton=null,caseSkeleton=null,listRead=0,fileRead=0;
const uncertainReplies=new Map(); // In-memory, per-case; never written to browser storage.
const updateMix = isDemo ? bindWorklist($("reason-worklist"), id => openCase(id)) : null;
const guides=isDemo?bindGuides($("review-guides"),$("case-guide"),(id,awb)=>openCase(id,true,awb)):null;
let starterFresh=false;
const refreshStarters=bindReplyStarters($("reply-starters"),$("reply"),$("starter-hint"),()=>({
  record:current,selected,fresh:starterFresh,locked,busy:busy||$("review").getAttribute("aria-busy")==="true",uncertain:uncertainReplies.has(selected)
}));
function clearShortcut(){
 hide("review-shortcut",true);set("review-preview","");$("review-shortcut").onclick=null;
}
function clearRows(){
 updateMix?.(null,0,{});guides?.list(null,0,{});
 lastList="";rows=[];$("rows").replaceChildren();clearShortcut();hide("empty",true);
 hide("prev",true);hide("next",true);set("range","");
}
function humanEchoCount(c,text){return c.messages.filter(m=>(m.role??m.sender)==="human"&&m.text===text).length}
function replyGuard(){
 refreshStarters();
 const txt=$("reply").value.trim(),hold=uncertainReplies.get(selected)?.has(txt);
 $("send").disabled=!!hold;
 if(hold)set("reply-note","That reply is unconfirmed. The desk will check the transcript without resending it.");
 hide("reply-note",!hold);
}
$("reply").addEventListener("input",replyGuard);
function reconcileReplies(c){
 const pending=uncertainReplies.get(c.id);if(!pending)return;
 for(const [text,prior] of pending){
  if(humanEchoCount(c,text)<=prior)continue;
  pending.delete(text);
  if($("reply").value.trim()===text)$("reply").value="";
  banner("A matching operator reply is present in the refreshed conversation. It was not sent again.");
 }
 if(!pending.size)uncertainReplies.delete(c.id);
}
function endList(target){listSkeleton?.(target);listSkeleton=null}
function endFile(target){caseSkeleton?.(target);caseSkeleton=null}
function banner(text="",kind="neutral"){const el=$("notice");el.textContent=text;el.dataset.tone=kind;el.hidden=!text;}
function badge(el,v,t){el.textContent=v;el.dataset.tone=t}
function chooseTab(t,focus=false){for(const x of ["conversation","timeline"]){const on=x===t,b=$(x+"-tab");b.setAttribute("aria-selected",String(on));b.tabIndex=on?0:-1;hide(x+"-panel",!on);if(on&&focus)b.focus()}}
function resetForm(values){for(const [id,map] of Object.entries({status:statusNames,reason:reasonNames,owner:ownerNames,language:langNames})){const s=$(id);if(!s.options.length){s.add(new Option("Any "+({status:"state",reason:"reason",owner:"owner",language:"language"}[id]),""));for(const [k,v] of Object.entries(map))s.add(new Option(v,k))}s.value=values[id]||""}}
resetForm(filters);
function filterUI(){const n=["status","reason","owner","language"].filter(k=>filters[k]).length;set("filter-count",n?String(n):"");$("view-desk").setAttribute("aria-pressed",String(filters.owner==="human"));$("view-all").setAttribute("aria-pressed",String(!filters.owner));}
filterUI();
function hideFilters(focus=false){if(!$("filter-form").hidden)closePopover($("filters"),$("filter-form"),{restoreFocus:focus})}
$("filters").onclick=()=>{if(!$("filter-form").hidden){hideFilters(true);return}resetForm(filters);openPopover($("filters"),$("filter-form"));$("status").focus()};
document.addEventListener("pointerdown",e=>{if(!$("filter-host").contains(e.target))hideFilters()});
document.addEventListener("focusin",e=>{if(!$("filter-host").contains(e.target))hideFilters()});
function filtered(){offset=0;clearRows();filterUI();loadList(true)}
$("filter-form").onsubmit=e=>{e.preventDefault();for(const k of ["status","reason","owner","language"])filters[k]=$(k).value;hideFilters(true);filtered()};
$("clear-filters").onclick=()=>{for(const k of ["status","reason","owner","language"])filters[k]="";resetForm(filters);hideFilters(true);filtered()};
$("view-all").onclick=()=>{filters.owner="";filtered()};$("view-desk").onclick=()=>{filters.owner="human";filtered()};
$("query").oninput=()=>{clearTimeout(searchTimer);++lists;clearRows();searchTimer=setTimeout(()=>{filters.q=$("query").value.trim();filtered()},160)};
$("prev").onclick=()=>{offset=Math.max(0,offset-limit);clearRows();loadList(true)};$("next").onclick=()=>{offset+=limit;clearRows();loadList(true)};
$("refresh").onclick=()=>loadList(false,true);
const formatter = new Intl.NumberFormat("en-IN",{maximumFractionDigits:1});
function renderMetrics(m){if(JSON.stringify(m)===lastMetric)return;lastMetric=JSON.stringify(m);
for(const [id,v,suffix] of [["m-contacted",m.contacted,""],["m-resolved",m.resolved,""],["m-recovered",m.rescued_pct,"%"],["m-time",m.median_minutes,"m"]])
 setMetric($(id),v??null,v==null?"—":formatter.format(v)+suffix);
$("m-recovered").parentElement.title=m.rescued+" confirmed recoveries out of "+m.contacted+" conversations started. Not completed deliveries."; }
function drawList(l){guides?.list(l,offset,filters);updateMix?.(l,offset,filters);const fingerprint=JSON.stringify([l.cases,l.total,offset,filters]);if(lastList!==fingerprint){
 const focused=document.activeElement?.closest?.("[data-case]")?.dataset.case;lastList=fingerprint;rows=l.cases;const review=rows.find(c=>c.status==="escalated")??rows.find(c=>c.owner==="human"&&!closed(c));set("review-label",review?.status==="escalated"?"Open a case in desk review":"Open a desk-owned case");hide("review-shortcut",!review);set("review-preview",review?[review.awb,pretty(review.reason,reasonNames)].filter(Boolean).join(" · "):"");$("review-shortcut").onclick=review?()=>openCase(review.id):null;
 const frag=document.createDocumentFragment();
 for(const c of rows){const row=node("tr");row.dataset.id=c.id;const a=node("td"),b=node("button",null,"row-link");b.type="button";b.dataset.case=c.id;b.setAttribute("aria-label","Open "+(c.awb||"shipment")+": "+pretty(c.reason,reasonNames));const icon=node("span",null,"reason-icon");icon.append(ic(own(icons,c.reason)||"waybill"));b.append(icon,node("strong",pretty(c.reason,reasonNames)));a.append(b);
 const sh=node("td",null,"shipment-cell");sh.append(node("span",c.awb||"—","ds-mono"),node("small",c.brand||""));
 const st=node("td",null,"state-cell"),label=node("span",pretty(c.status,statusNames),"state-tag");label.dataset.tone=tone(c);st.append(label);
 const owner=node("td",pretty(c.owner,ownerNames),"owner-cell"),time=node("td",stamp(c.updated_at),"time-cell ds-mono"),chev=node("td",null,"chev");chev.append(ic("arrow"));row.append(a,sh,st,owner,time,chev);frag.append(row)}
 $("rows").replaceChildren(frag);if(focused)rowButton(focused)?.focus({preventScroll:true});
 const n=rows.length;hide("empty",n>0);set("empty",Object.values(filters).some(Boolean)?"No matching shipments. Change the search or reset the filters.":"No cases yet. Sync shipments to retrieve delivery exceptions.");
 set("range",l.total?(offset+1)+"–"+(offset+n)+" of "+l.total+" shipments":"0 shipments");
 hide("prev",offset===0);hide("next",!l.has_more);
}}
function rowButton(id){return Array.from($("rows").querySelectorAll("[data-case]")).find(b=>b.dataset.case===id)}
$("rows").addEventListener("click",e=>{const id=e.target.closest("tr")?.dataset.id;if(id)openCase(id)});
function fail(e){if(isDemo&&(e.status===401||e.status===403)){banner("Demo session expired. Reload the page to start again.","attention");set("connection","Demo expired");return}if(e.status===401||e.status===403){lockDesk(token?"Token not accepted. Enter a valid ops token.":"");return}banner(e.message||"Could not load this workspace.","attention");set("connection","Last read failed")}
function lockDesk(message=""){++epoch;++lists;++details;++reviews;busy=false;locked=true;token="";save("sessionStorage","ndr-desk-access","");selected=current=null;rows=[];offset=0;filters={q:"",status:"",reason:"",owner:"",language:""};$("query").value="";filterUI();lastList=lastCase=lastMetric="";endList();endFile();hideFilters();hide("lock",true);hide("access",false);hide("ledger",true);hide("file",true);$("rows").replaceChildren();$("messages").replaceChildren();$("timeline").replaceChildren();$("details").replaceChildren();$("review-result").replaceChildren();$("customer-link").removeAttribute("href");for(const key of ["reply","token"])$(key).value="";for(const key of ["case-id","case-sub","case-title","customer-evidence","customer-note","case-status","write-state","write-note","next-action","ownership","range"])set(key,"");renderMetrics({});uncertainReplies.clear();clearShortcut();set("reply-note","");hide("reply-note",true);set("connection","Desk locked");set("auth-error",message);hide("auth-error",!message);banner();history.replaceState(null,"",location.pathname);$("token").focus()}
$("lock").onclick=()=>lockDesk();$("auth-form").onsubmit=async e=>{e.preventDefault();token=$("token").value.trim();$("token").value="";if(!token)return;locked=false;const stop=beginPending($("unlock"),"Unlocking");try{await loadList(true);if(!locked&&token)save("sessionStorage","ndr-desk-access",token)}finally{stop()}};
async function loadList(skeleton=false,manual=false){
 if(locked||selected)return;const seq=++lists,auth=epoch;listRead=seq;
 if(skeleton&&!listSkeleton)listSkeleton=showSkeleton($("ledger-surface"));
 try{const [l,m]=await Promise.all([api.listCases({...filters,offset,limit}),api.getMetrics()]);
 if(seq!==lists||auth!==epoch||selected||locked)return;
 if(l.total>0&&offset>=l.total){offset=Math.floor((l.total-1)/limit)*limit;return loadList(true)}
 if(!l.total)offset=0;
 hide("ledger",false);hide("access",true);hide("lock",!token);set("connection",isDemo?"Demo online":"Desk online");drawList(l);renderMetrics(m);if(manual)banner("Ledger refreshed.");else if($("notice").dataset.source==="read")banner();delete $("notice").dataset.source;
 }catch(e){if(seq===lists&&auth===epoch&&!selected){clearRows();fail(e);if(!locked){$("notice").dataset.source="read";set("empty","Could not load the current queue. Refresh to try again.");hide("empty",false)}}}
 finally{if(listRead===seq)listRead=0;if(seq===lists&&!selected)endList($("ledger-table"))}
}
function customerMessage(c){return [...c.messages].reverse().find(m=>["customer","user"].includes(m.role||m.sender))}
function evidence(events){
 let state={title:"No carrier write recorded",note:"No transport update appears in the case timeline.",next:"Review the conversation for the next recovery step.",tone:"neutral",held:false};
 for(const e of events){const type=code(e),action=own(actionNames,e.detail?.action)||"Transport update";
 if(type==="tms.intent")state={title:action+" staged",note:"The request was recorded locally. The carrier has not acknowledged it.",next:"Wait for carrier confirmation.",tone:"attention",held:false};
 else if(type==="tms.unconfirmed")state={title:"Carrier update unconfirmed",note:action+" may already exist in the transport system.",next:"Check the carrier record before requesting another change.",tone:"attention",held:false};
 else if(type==="tms.applied")state={title:action+" acknowledged",note:"The carrier acknowledged the write. This is not proof of delivery.",next:"Use the timeline to inspect the recorded outcome.",tone:"success",held:false};
 else if(type==="tms.pending_superseded")state={title:"Earlier instruction superseded",note:"The old request will not be automatically retried.",next:"Check the current carrier record.",tone:"attention",held:false};
 else if(type==="case.escalated"&&e.detail?.reason==="tms_rejection")state={title:"Carrier rejected the request",note:"The change was not accepted by the carrier.",next:"Review the case before another action.",tone:"attention",held:false};
 else if(type==="case.review_required")state={title:"Carrier update needs review",note:"Automatic handling is on hold. No successful write should be assumed.",next:"Check the carrier record; do not create a second booking.",tone:"attention",held:true};
 }return state}
const eventTitle = e=>pretty(code(e),eventNames);
function pair(list,k,v){const div=node("div");div.append(node("dt",k),node("dd",String(v??"—")));list.append(div)}
function ledgerLink(c){const a=$("customer-link");a.removeAttribute("href");a.hidden=true;
 if(typeof c.customer_url!=="string")return;try{const u=new URL(c.customer_url,location.origin);if(u.origin===location.origin&&!u.username&&!u.password&&!u.search&&!u.hash&&/^\/chat\/[a-zA-Z0-9_-]+\/?$/.test(u.pathname)){a.href=isDemo?"/demo"+u.pathname:u.href;a.hidden=false}}catch{}}
function drawCase(c){const stampKey=JSON.stringify(c);if(stampKey===lastCase)return;lastCase=stampKey;current=c;const write=evidence(c.timeline),cm=customerMessage(c),human=c.owner==="human",done=closed(c),reason=pretty(c.reason,reasonNames);
 set("case-id","Case file / "+(c.awb||"Shipment"));set("case-title",reason);set("case-sub",[c.brand,pretty(c.payment_mode,{cod:"Cash on delivery",prepaid:"Prepaid"}),pretty(c.language,langNames)].filter(Boolean).join(" · "));badge($("case-status"),pretty(c.status,statusNames),tone(c));
 set("customer-evidence",cm?cm.text:"No customer response recorded");set("customer-note",cm?"Latest customer message · "+stamp(cm.at??cm.created_at)+" IST":"The agent’s opening message does not establish consent.");
 set("write-state",write.title);set("write-note",write.note);$("carrier-record").dataset.tone=write.tone;set("next-action",c.status==="opted_out"?"Outreach stopped. Do not message this customer.":"Next action: "+write.next);
 const info=document.createDocumentFragment();for(const [k,v] of [["Shipment / AWB",c.awb],["Owner",pretty(c.owner,ownerNames)],["Brand",c.brand],["Payment",pretty(c.payment_mode,{cod:"Cash on delivery",prepaid:"Prepaid"})],["Language",pretty(c.language,langNames)],["Opened · IST",stamp(c.created_at)]])pair(info,k,v);
 $("details").replaceChildren(info);ledgerLink(c);
 const frag=document.createDocumentFragment();for(const m of c.messages){const role=m.role??m.sender??"system",a=node("article",null,"msg");a.dataset.role=role;const top=node("header");top.append(node("strong",pretty(role,{agent:"Recovery agent",human:"Ops desk",customer:"Customer",user:"Customer",system:"System"})),node("time",stamp(m.at??m.created_at)));const p=node("p",m.text);p.dir="auto";a.append(top,p);frag.append(a)}$("messages").replaceChildren(frag);if(!c.messages.length)$("messages").append(node("p","No messages yet.","ds-caption"));
 const events=document.createDocumentFragment();for(const ev of [...c.timeline].reverse()){const li=node("li");li.append(node("time",stamp(ev.at??ev.created_at)),node("span",eventTitle(ev)));const action=own(actionNames,ev.detail?.action);if(action)li.append(node("small",action));events.append(li)}$("timeline").replaceChildren(events);if(!c.timeline.length)$("timeline").append(node("li","No events recorded."));
 hide("takeover",done);if(!$("takeover").hasAttribute("aria-busy")||$("takeover").getAttribute("aria-busy")!=="true")set("takeover",!human?"Take over":c.status==="escalated"?"Release desk control":"Return to agent");
 $("takeover").disabled=busy||(human&&(write.held||reviewHold));hide("compose",done||!human);
 if(done||!human)$("reply").value="";reconcileReplies(c);replyGuard();set("ownership",done?"This conversation is closed.":human&&(write.held||reviewHold)?"Transport review hold: release is unavailable.":c.status==="escalated"?"This case needs desk review. Releasing ownership does not resume automation.":human?"The desk controls this conversation.":"The recovery agent is handling this conversation.");
 hide("case-content",false);hide("case-error",true);
}
async function detail(id,first=false,origin=null){const seq=++details,auth=epoch;fileRead=seq;
 if(first&&!caseSkeleton)caseSkeleton=showSkeleton($("case-surface"));
 try{const c=await api.getCase(id);if(selected!==id||seq!==details||auth!==epoch)return;starterFresh=true;guides?.detail(c);drawCase(c);refreshStarters();set("connection",isDemo?"Demo online":"Desk online");endFile($("case-content"));if(first){revealCase(origin,$("case-content"));$("case-title").focus({preventScroll:true})}}catch(e){if(selected!==id||seq!==details||auth!==epoch)return;starterFresh=false;guides?.detail(null);refreshStarters();if(first){hide("case-error",false);set("case-error","Case unavailable. Go back to the ledger to retry.")}fail(e)}finally{if(fileRead===seq)fileRead=0;if(seq===details)endFile($("case-content"))}}
function openCase(id,push=true,guide=null){if(locked||!validId(id))return;guides?.select(id,guide);const origin=rowButton(id)?.getBoundingClientRect();restoreY=window.scrollY;++lists;endList();hideFilters();lastCase="";reviewHold=false;++reviews;current=null;selected=id;$("reply").value="";hide("review-result",true);$("review-result").replaceChildren();hide("case-content",true);hide("case-error",true);hide("ledger",true);hide("file",false);banner();chooseTab("conversation");if(push)history.pushState({delliveryFile:id},"",location.pathname);window.scrollTo(0,0);detail(id,true,origin)}
async function returnToLedger(){guides?.select(null,null);guides?.list(null,0,{});const id=selected;selected=current=null;++details;++reviews;endFile();lastCase="";hide("file",true);hide("ledger",false);$("reply").value="";hide("review-result",true);banner();window.scrollTo(0,restoreY);(rowButton(id)||$("query")).focus({preventScroll:true});await loadList()}
function back(){if(history.state?.delliveryFile)history.back();else returnToLedger()}
$("back").onclick=back;
window.addEventListener("popstate",e=>{if(locked)return;if(validId(e.state?.delliveryFile))openCase(e.state.delliveryFile,false);else if(selected)returnToLedger()});
document.addEventListener("keydown",e=>{if(e.key==="Escape"){if(!$("filter-form").hidden){e.preventDefault();hideFilters(true)}else if(selected&&!["TEXTAREA","INPUT","SELECT"].includes(e.target.tagName)){e.preventDefault();back()}}});
for(const key of ["conversation","timeline"]){const t=$(key+"-tab");t.onclick=()=>chooseTab(key);t.onkeydown=e=>{if(["ArrowLeft","ArrowRight","Home","End"].includes(e.key)){e.preventDefault();chooseTab(e.key==="Home"?"conversation":e.key==="End"?"timeline":key==="conversation"?"timeline":"conversation",true)}}}
async function act(button,copy,fn){if(busy||locked)return;const auth=epoch,id=selected;busy=true;starterFresh=false;refreshStarters();const stop=beginPending(button,copy);
 try{const msg=await fn();if(auth===epoch&&id===selected)banner(msg)}catch(e){if(auth===epoch&&id===selected)fail(e)}finally{stop();if(auth===epoch){busy=false;if(selected){lastCase="";await detail(selected)}else await loadList()}}}
$("sync").onclick=()=>act($("sync"),"Queueing",async()=>{await api.sync();return "Sync queued. Cases update when the transport feed is processed."});
$("takeover").onclick=()=>{if(!current||closed(current))return;const id=selected,claim=current.owner!=="human";if(!claim&&(reviewHold||evidence(current.timeline).held))return;
 act($("takeover"),claim?"Taking over":"Releasing",async()=>{const updated=await api.takeover(id,claim);return claim?"Desk control confirmed.":updated.status==="escalated"?"Desk control released. This case still needs review.":"Case returned to the recovery agent."})};
$("compose").onsubmit=e=>{e.preventDefault();if(!current||current.owner!=="human"||closed(current))return;
 const id=selected,txt=$("reply").value.trim(),auth=epoch;
 if(!txt||uncertainReplies.get(id)?.has(txt))return;
 const baseline=humanEchoCount(current,txt);
 act($("send"),"Sending",async()=>{
  try{await api.sendOperator(id,txt)}
  catch(err){
   if(err.uncertainWrite&&epoch===auth){
    if(!uncertainReplies.has(id))uncertainReplies.set(id,new Map());
    uncertainReplies.get(id).set(txt,baseline);
    if(selected===id)replyGuard();
   }throw err;
  }
  if(selected===id&&$("reply").value.trim()===txt)$("reply").value="";
  return "Reply added to the conversation.";
 })};
$("review").onclick=async()=>{const id=selected,seq=++reviews,auth=epoch;if(!id)return;const stop=beginPending($("review"),"Checking");refreshStarters();hide("review-result",true);
 try{const r=await api.reviewCase(id);if(selected!==id||seq!==reviews||auth!==epoch)return;
 const d=node("dl");pair(d,"Carrier status",pretty(r.status));if(r.next_attempt?.date)pair(d,"Next attempt",[r.next_attempt.date,r.next_attempt.slot].filter(Boolean).join(" · "));if(typeof r.opted_out==="boolean")pair(d,"Opted out",r.opted_out?"Yes":"No");
 if(r.review){pair(d,"Write hold","Review required");reviewHold=true}
 const list=node("ul");for(const j of r.write_journal){if(own(actionNames,j.kind))list.append(node("li",pretty(j.kind,actionNames)+" · "+pretty(j.status,{applied:"Acknowledged",started:"Unconfirmed",rejected:"Rejected"})))}
 $("review-result").replaceChildren(node("h3","Carrier record"),node("p","Read-only check · "+stamp(Date.now())+" IST","ds-caption"),d);if(list.childElementCount)$("review-result").append(list);hide("review-result",false);lastCase="";await detail(id);
 }catch(e){if(seq===reviews&&auth===epoch&&selected===id)fail(e)}finally{stop();refreshStarters()}};
loadList(true).then(()=>{const id=history.state?.delliveryFile;if(!locked&&validId(id))openCase(id,false)});
window.setInterval(()=>{if(locked||busy||document.hidden)return;if(selected){if(!fileRead)detail(selected)}else if(!listRead)loadList()},10000);

