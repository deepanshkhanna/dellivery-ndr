import { createDeskApi } from "./api.mjs";
import { beginPending, changeTheme, showSkeleton } from "./motion.mjs";
import {requestDays,displayDay,draftSlot,slotCopy,slotKeys} from "./slot-picker.mjs";
const copy = {
    en: {
      recorded: "Your message is in this conversation. You don't need to send it again.",
      fresh: "Write a new message",
      discarded: "The previous message was not resent. Check the conversation before writing a new one.",
      title: "Delivery support",
      caption: "Dellivery customer care",
      brand: "Brand",
      connecting: "Connecting",
      open: "Chat open",
      team: "With support",
      closed: "Chat closed",
      opted: "Chat stopped",
      reviewing: "Checking update",
      unavailable: "Chat unavailable",
      context: "Help with this delivery",
      detail: "Use this chat to discuss a delivery change with support.",
      conversation: "Conversation",
      suggestions: "Suggested messages",
      address: "Change address",
      addressDraft: "I need to update my delivery address.",
      time: "Choose another delivery time",
      timeDraft: "I need to reschedule this delivery.",
      compose: "Message delivery support",
      placeholder: "Write a message…",
      send: "Send message",
      hint: "Type STOP to stop future messages.",
      stop: "Stop future messages",
      end: "This conversation is closed.",
      check: "Check status",
      retry: "Retry same message",
      checking: "Checking the latest chat status…",
      busy: "Sending your message…",
      empty: "No messages yet.",
      opening: "Opening your conversation…",
      invalid: "This chat link is invalid or no longer available.",
      reconnect:
        "We couldn’t load the latest chat. Check your connection, then check status.",
      sync: "Check the latest chat status before sending another message.",
      uncertain:
        "We couldn’t verify the last request. It may already be recorded. Check status before sending anything new.",
      stopUncertain:
        "This chat has stopped. We can’t verify the update in the transport system yet.",
      changed:
        "New activity appeared while we were checking. Don’t resend the previous message.",
      rejected:
        "The message couldn’t be accepted. Check the text and try again.",
      limited: "The service is busy. Wait a moment, then try again.",
      you: "You",
      assistant: "Delivery assistant",
      staff: "Support team",
      system: "Delivery support",
    },
    hinglish: {
      recorded: "Aapka message chat mein aa gaya hai. Ise dobara bhejne ki zaroorat nahi hai.",
      fresh: "Naya message likhein",
      discarded: "Pichhla message dobara nahi bheja gaya. Naya message likhne se pehle chat dekh lein.",
      title: "Delivery help",
      caption: "Dellivery customer care",
      brand: "Brand",
      connecting: "Connect ho raha hai",
      open: "Chat open",
      team: "Support team ke paas",
      closed: "Chat band",
      opted: "Chat messages band",
      reviewing: "Update check ho raha hai",
      unavailable: "Chat available nahi hai",
      context: "Is delivery mein madad",
      detail: "Delivery mein kisi badlav ke liye yahan support se baat karein.",
      conversation: "Baatcheet",
      suggestions: "Suggested messages",
      address: "Pata badlein",
      addressDraft: "Mujhe delivery ka pata badalna hai.",
      time: "Naya delivery time",
      timeDraft: "Is delivery ka time badalna hai.",
      compose: "Support ko message likhein",
      placeholder: "Apna message likhein…",
      send: "Message bhejein",
      hint: "Aage ke messages band karne ke liye STOP likhein.",
      stop: "Aage ke messages band karein",
      end: "Yeh chat band ho gayi hai.",
      check: "Status check karein",
      retry: "Wahi message dobara bhejein",
      checking: "Chat ka latest status check ho raha hai…",
      busy: "Message bheja ja raha hai…",
      empty: "Abhi koi message nahi hai.",
      opening: "Chat khul rahi hai…",
      invalid: "Yeh chat link sahi nahi hai ya ab available nahi hai.",
      reconnect:
        "Chat ka latest status nahi mila. Connection dekhein aur status check karein.",
      sync: "Naya message bhejne se pehle chat ka status check karein.",
      uncertain:
        "Pichhli request confirm nahi hui. Ho sakta hai woh record ho gayi ho. Kuch naya bhejne se pehle status check karein.",
      stopUncertain:
        "Yeh chat bandh hai. Transport system mein update abhi verify nahi hua.",
      changed:
        "Check karte waqt nayi activity aayi. Pichhla message dobara mat bhejein.",
      rejected: "Message accept nahi hua. Text check karke dobara try karein.",
      limited: "Service busy hai. Thodi der baad dobara try karein.",
      you: "Aap",
      assistant: "Delivery assistant",
      staff: "Support team",
      system: "Delivery support",
    },
    hi: {
      recorded: "आपका संदेश बातचीत में दर्ज है। इसे दोबारा भेजने की ज़रूरत नहीं है।",
      fresh: "नया संदेश लिखें",
      discarded: "पिछला संदेश दोबारा नहीं भेजा गया। नया संदेश लिखने से पहले बातचीत देख लें।",
      title: "डिलीवरी सहायता",
      caption: "Dellivery ग्राहक सेवा",
      brand: "ब्रांड",
      connecting: "कनेक्ट हो रहा है",
      open: "चैट खुली है",
      team: "सहायता टीम के पास",
      closed: "चैट बंद है",
      opted: "चैट संदेश बंद हैं",
      reviewing: "अपडेट की जाँच",
      unavailable: "चैट उपलब्ध नहीं है",
      context: "इस डिलीवरी में मदद",
      detail: "डिलीवरी में बदलाव के लिए यहाँ सहायता टीम से बात करें।",
      conversation: "बातचीत",
      suggestions: "सुझाए गए संदेश",
      address: "पता बदलें",
      addressDraft: "मुझे डिलीवरी का पता बदलना है।",
      time: "डिलीवरी का नया समय",
      timeDraft: "मुझे डिलीवरी का समय बदलना है।",
      compose: "सहायता टीम को संदेश लिखें",
      placeholder: "अपना संदेश लिखें…",
      send: "संदेश भेजें",
      hint: "आगे के संदेश बंद करने के लिए STOP लिखें।",
      stop: "आगे के संदेश बंद करें",
      end: "यह बातचीत बंद हो गई है।",
      check: "स्थिति जाँचें",
      retry: "वही संदेश फिर भेजें",
      checking: "चैट की नई स्थिति जाँची जा रही है…",
      busy: "संदेश भेजा जा रहा है…",
      empty: "अभी कोई संदेश नहीं है।",
      opening: "आपकी बातचीत खुल रही है…",
      invalid: "यह चैट लिंक गलत है या अब उपलब्ध नहीं है।",
      reconnect:
        "चैट की नई स्थिति नहीं मिल सकी। कनेक्शन देखें और फिर स्थिति जाँचें।",
      sync: "दूसरा संदेश भेजने से पहले चैट की स्थिति जाँचें।",
      uncertain:
        "पिछले अनुरोध की पुष्टि नहीं हुई। वह दर्ज हो चुका हो सकता है। नया संदेश भेजने से पहले स्थिति जाँचें।",
      stopUncertain:
        "यह चैट बंद है। ट्रांसपोर्ट सिस्टम में अपडेट की पुष्टि अभी नहीं हुई है।",
      changed: "जाँच के दौरान नई गतिविधि हुई। पिछला संदेश दोबारा न भेजें।",
      rejected: "संदेश स्वीकार नहीं हुआ। टेक्स्ट जाँचकर फिर कोशिश करें।",
      limited: "सेवा व्यस्त है। कुछ देर बाद फिर कोशिश करें।",
      you: "आप",
      assistant: "डिलीवरी सहायक",
      staff: "सहायता टीम",
      system: "डिलीवरी सहायता",
    },
    ta: {
      recorded: "உங்கள் செய்தி உரையாடலில் உள்ளது. அதை மீண்டும் அனுப்ப வேண்டியதில்லை.",
      fresh: "புதிய செய்தியை எழுதவும்",
      discarded: "முந்தைய செய்தி மீண்டும் அனுப்பப்படவில்லை. புதிய செய்தியை எழுதும் முன் உரையாடலைப் பார்க்கவும்.",
      title: "டெலிவரி உதவி",
      caption: "Dellivery வாடிக்கையாளர் சேவை",
      brand: "பிராண்ட்",
      connecting: "இணைகிறது",
      open: "உரையாடல் திறந்துள்ளது",
      team: "உதவிக் குழுவிடம்",
      closed: "உரையாடல் முடிந்தது",
      opted: "அரட்டைச் செய்திகள் நிறுத்தப்பட்டன",
      reviewing: "புதுப்பிப்பைச் சரிபார்க்கிறது",
      unavailable: "அரட்டை கிடைக்கவில்லை",
      context: "இந்த டெலிவரிக்கு உதவி",
      detail: "டெலிவரியை மாற்ற உதவிக் குழுவுடன் இங்கே பேசுங்கள்.",
      conversation: "உரையாடல்",
      suggestions: "பரிந்துரைக்கப்பட்ட செய்திகள்",
      address: "முகவரியை மாற்றுங்கள்",
      addressDraft: "என் டெலிவரி முகவரியை மாற்ற வேண்டும்.",
      time: "வேறு டெலிவரி நேரம்",
      timeDraft: "இந்த டெலிவரி நேரத்தை மாற்ற வேண்டும்.",
      compose: "உதவிக் குழுவுக்குச் செய்தி எழுதுங்கள்",
      placeholder: "உங்கள் செய்தியை எழுதுங்கள்…",
      send: "செய்தி அனுப்பு",
      hint: "மேலும் செய்திகள் வேண்டாம் என்றால் STOP என்று எழுதுங்கள்.",
      stop: "மேலும் செய்திகள் வேண்டாம்",
      end: "இந்த உரையாடல் முடிந்துவிட்டது.",
      check: "நிலையைச் சரிபார்க்கவும்",
      retry: "அதே செய்தியை மீண்டும் அனுப்பவும்",
      checking: "அரட்டையின் தற்போதைய நிலையைச் சரிபார்க்கிறது…",
      busy: "உங்கள் செய்தி அனுப்பப்படுகிறது…",
      empty: "இன்னும் செய்திகள் இல்லை.",
      opening: "உங்கள் உரையாடல் திறக்கிறது…",
      invalid: "இந்த அரட்டை இணைப்பு தவறானது அல்லது இப்போது கிடைக்கவில்லை.",
      reconnect:
        "தற்போதைய நிலையைப் பெற முடியவில்லை. இணைப்பைப் பார்த்து மீண்டும் சரிபார்க்கவும்.",
      sync: "வேறொரு செய்தியை அனுப்பும் முன் தற்போதைய நிலையைச் சரிபார்க்கவும்.",
      uncertain:
        "கடைசி கோரிக்கையை உறுதிப்படுத்த முடியவில்லை. அது ஏற்கெனவே பதிவாகியிருக்கலாம். புதிய செய்திக்கு முன் நிலையைச் சரிபார்க்கவும்.",
      stopUncertain:
        "இந்த அரட்டை நிறுத்தப்பட்டது. போக்குவரத்து அமைப்பின் புதுப்பிப்பு இன்னும் உறுதியாகவில்லை.",
      changed:
        "சரிபார்க்கும்போது புதிய தகவல் வந்தது. முந்தைய செய்தியை மீண்டும் அனுப்பாதீர்கள்.",
      rejected:
        "செய்தி ஏற்கப்படவில்லை. எழுதியதைச் சரிபார்த்து மீண்டும் முயலவும்.",
      limited: "சேவை பிஸியாக உள்ளது. சிறிது நேரம் கழித்து மீண்டும் முயலவும்.",
      you: "நீங்கள்",
      assistant: "டெலிவரி உதவியாளர்",
      staff: "உதவிக் குழு",
      system: "டெலிவரி உதவி",
    },
  };

const customerRoles=new Set(["customer","user"]), staffRoles=new Set(["human","operator","ops"]);
const supportRoles=new Set(["agent","assistant","bot","automation",...staffRoles]);
const terminal=new Set(["rto","opted_out","resolved","closed","cancelled"]);
const tags={en:"en",hi:"hi",hinglish:"hi-Latn",ta:"ta"};
const el=id=>document.getElementById(id);
const text=(id,v)=>{if(el(id).textContent!==v) el(id).textContent=v;};
const hidden=(id,hide)=>{el(id).hidden=Boolean(hide);};
const fingerprint=m=>JSON.stringify([m.role,m.at,m.text]);
const stopMessage=raw=>/^(stop|unsubscribe|opt[ -]?out)(?:[\s.!?,;]|$)/i.test(raw)||/(?:संदेश|मैसेज).{0,12}(?:बंद|मत भेज)|(?:செய்தி|தகவல்).{0,20}(?:நிறுத்து|வேண்டாம்)/u.test(raw);
function languageOf(message,fallback){
  if(/[\u0b80-\u0bff]/u.test(message)) return "ta";
  if(/[\u0900-\u097f]/u.test(message)) return "hi";
  if(/\b(haan|nahin?|aap|chahiye|kal|dobara|pata|theek)\b/i.test(message)) return "hi-Latn";
  return fallback==="hi-Latn" ? fallback : "en";
}

export function reconcileTurn(turn, snapshot){
  if(!turn) return "none";
  if(terminal.has(snapshot.status) && !(turn.stop && snapshot.status==="opted_out")) return "settled";
  const events=snapshot.messages;
  if(!turn.prefix.every((item,i)=>events[i] && fingerprint(events[i])===item)) return "checking";
  const newer=events.slice(turn.prefix.length);
  if(!newer.length) return turn.carrierUnconfirmed ? "retry" : "checking";
  if(!customerRoles.has(newer[0].role)||newer[0].text!==turn.text||newer.slice(1).some(m=>customerRoles.has(m.role))) return "changed";
  if(newer.slice(1).some(m=>supportRoles.has(m.role))) return "settled";
  // Human-owned cases may record a normal customer turn without an assistant reply.
  // Retrying that turn duplicates the human inbox entry, not a carrier operation.
  if(turn.carrierUnconfirmed) return "retry";
  return turn.stop ? "checking" : "recorded";
}

export function startChat(){
  if(location.pathname.startsWith("/demo/")) document.getElementById("demo-notice").hidden=false;
  const api=createDeskApi(), path=/^(?:\/demo)?\/chat\/([A-Za-z0-9_-]+)\/?$/.exec(location.pathname);
  const token=path?.[1], input=el("cust-input"), scroll=el("chat-scroll"), log=el("cust-messages");
  let snapshot=null, lang="en", invalid=!token, readBusy=false, sending=false, needsRead=true, epoch=0;
  let pending=null, readFailed=false, errorKey="", latest=[], lastLang="", busyDone=null, handoff=null;
  const tr=()=>copy[lang], closed=()=>terminal.has(snapshot?.status);
  const canWrite=()=>!!snapshot&&!invalid&&!closed()&&!needsRead&&!sending&&!pending&&!readFailed;
  const canRetry=()=>!!pending && pending.decision==="retry" && !readBusy&&!sending&&!readFailed&&!needsRead&&!invalid && Date.now()>=pending.allowedAt;
  const canStartFresh=()=>pending?.decision==="checking" && !pending.stop && !readBusy&&!sending&&!readFailed&&!needsRead&&!invalid&&!closed();
  const canStop=()=>!!snapshot&&!invalid&&!sending&&snapshot.status!=="opted_out";
  const speak=()=>{
    const t=tr(), s=snapshot?.status;
    const badge=invalid?"unavailable":!snapshot?(readFailed?"unavailable":"connecting"):s==="opted_out"?"opted":closed()?"closed":pending||readFailed?"reviewing":s==="escalated"?"team":"open";
    el("cust-status").dataset.kind=badge==="open"?"open":badge==="reviewing"?"review":"neutral";
    text("cust-status",t[badge]); text("chat-title",t.title); document.title=t.title+" · Dellivery";
    text("chat-caption",t.caption);text("receipt-label",t.system);text("cust-brand-label",t.brand);
    text("cust-brand",snapshot?.brand || (invalid||readFailed?"—":"…"));
    text("cust-label",t.compose);input.placeholder=t.placeholder;
    input.disabled=!canWrite();el("cust-send").disabled=!canWrite()||!input.value.trim();
    el("cust-send").setAttribute("aria-label",sending?t.busy:t.send);
    el("cust-form").setAttribute("aria-busy",String(sending));text("cust-hint",closed()?t.end:invalid?"":t.hint);
    el("chat-refresh").setAttribute("aria-label",t.check);el("chat-refresh").title=t.check;
    el("chat-refresh").disabled=invalid||sending||readBusy;el("chat-check").disabled=el("chat-refresh").disabled;
    text("chat-check",t.check);text("chat-retry",t.retry);text("chat-new",t.fresh);text("stop-closed",t.stop);
    hidden("stop-closed",!canStop());el("stop-closed").disabled=!canStop();
    hidden("cust-form",closed()||invalid);
    hidden("chat-loading",!!snapshot||invalid||readFailed);el("chat-loading").querySelector("p").textContent=t.opening;
    log.setAttribute("aria-label",t.conversation);scroll.setAttribute("aria-label",t.conversation);
    const starters=canWrite()&&s==="open"&&!latest.some(m=>customerRoles.has(m.role)||staffRoles.has(m.role));
    hidden("chat-starters",!starters);timeStarter.disabled=!starters||input.value!=="";
    if(timeStarter.disabled)hidePicker();
    text("chat-draft-address",t.address);text("chat-draft-time",t.time);
    const note=invalid?"invalid":readFailed?"reconnect":pending?.decision==="changed"?"changed":pending?.stop&&s==="opted_out"?"stopUncertain":pending?"uncertain":needsRead&&snapshot?"sync":errorKey;
    hidden("chat-receipt",!note);text("chat-notice",t[note]||"");hidden("chat-check",invalid||!note||sending);
    hidden("chat-new",!canStartFresh());el("chat-new").disabled=!canStartFresh();
    hidden("chat-retry",pending?.decision!=="retry"||invalid||readFailed);el("chat-retry").disabled=!canRetry();
  };
  function renderMessages(){
    const t=tr(), messages=snapshot?.messages||[], prefix=lastLang===lang&&latest.every((m,i)=>messages[i]&&fingerprint(m)===fingerprint(messages[i]));
    if(prefix && latest.length===messages.length && lastLang===lang) return;
    const nearBottom=scroll.scrollHeight-scroll.clientHeight-scroll.scrollTop<96;
    const first=prefix?latest.length:0;
    if(!first) log.replaceChildren();
    const df=new Intl.DateTimeFormat(tags[lang],{timeZone:"Asia/Kolkata",month:"long",day:"numeric",year:"numeric"});
    const tf=new Intl.DateTimeFormat(tags[lang],{timeZone:"Asia/Kolkata",hour:"numeric",minute:"2-digit"});
    let previousDay=first ? log.lastElementChild?.dataset.day || "" : "";
    const fragment=document.createDocumentFragment();
    for(const m of messages.slice(first)){
      const date=m.at ? new Date(m.at) : null, known=date && !Number.isNaN(+date), day=known?df.format(date):"";
      if(day&&day!==previousDay){const sep=document.createElement("p");sep.className="cc-day";sep.textContent=day;fragment.append(sep);previousDay=day;}
      const bubble=document.createElement("article"), body=document.createElement("p"), meta=document.createElement("div"), author=document.createElement("span");
      const role=customerRoles.has(m.role)?"you":staffRoles.has(m.role)?"staff":supportRoles.has(m.role)?"assistant":"system";
      bubble.className="cc-bubble";bubble.dataset.role=role;bubble.dataset.day=previousDay;
      body.dir="auto";body.lang=languageOf(m.text,tags[lang]);body.textContent=m.text;
      meta.className="cc-credit";author.textContent=t[role];meta.append(author);
      if(known){const stamp=document.createElement("time");stamp.dateTime=date.toISOString();stamp.textContent=tf.format(date);meta.append(stamp);}
      bubble.append(body,meta);fragment.append(bubble);
    }
    if(!messages.length){const empty=document.createElement("p");empty.className="cc-empty";empty.textContent=t.empty;fragment.append(empty);}
    log.append(fragment);latest=messages.slice();lastLang=lang;
    if(nearBottom||!first) scroll.scrollTop=scroll.scrollHeight;
  }
  function clearPending(){
    if(pending&&input.value.trim()===pending.text) input.value="";
    pending=null;
  }
  function invalidate(){
    invalid=true;snapshot=null;latest=[];input.value="";pending=null;log.replaceChildren();
  }
  async function refresh(){
    if(invalid||sending||readBusy) return;
    const mine=++epoch; readBusy=true;
    if(!snapshot){readFailed=false; if(!handoff) handoff=showSkeleton(scroll);}
    speak();
    try{
      const next=await api.getCustomer(token); if(mine!==epoch) return;
      // The customer transcript is append-only. A lagging read must not hide a confirmed
      // message or undo opt-out; keep the last verified view until a fresh read succeeds.
      const samePrefix=latest.every((m,i)=>next.messages[i] && fingerprint(m)===fingerprint(next.messages[i]));
      if(snapshot && (!samePrefix || (snapshot.status==="opted_out" && next.status!=="opted_out"))){
        needsRead=true;readFailed=true;return;
      }
      snapshot=next;lang=Object.hasOwn(copy,next.language)?next.language:"en";document.documentElement.lang=tags[lang];
      renderMessages();needsRead=false;readFailed=false;
      if(pending){
        const decision=reconcileTurn(pending,next);
        pending.decision=decision;
        if(decision==="settled" || decision==="recorded" || decision==="changed"){
          clearPending();
          errorKey=decision==="settled" ? "" : decision;
        }
      }
      if(closed()&&!pending) input.value="";
      if(handoff){handoff(log);handoff=null;}
    }catch(e){
      if(mine!==epoch)return;
      if(handoff){handoff();handoff=null;}
      if([401,403,404].includes(e.status)) invalidate(); else readFailed=true;
    }finally{if(mine===epoch){readBusy=false;speak(); if(pending||errorKey||readFailed||invalid) el("chat-receipt").scrollIntoView({block:"nearest"});}}
  }
  async function submit(message,intent="send"){
    const exact=message.trim();
    if(!exact || invalid || sending || (intent==="send"&&!canWrite()) || (intent==="stop"&&!canStop()) || (intent==="retry"&&(!canRetry()||exact!==pending?.text))) return;
    ++epoch;readBusy=false;const turn=intent==="retry"?pending:{text:exact,stop:stopMessage(exact),prefix:latest.map(fingerprint)};
    const button=intent==="send"?el("cust-send"):intent==="stop"?el("stop-closed"):el("chat-retry");
    sending=true;errorKey=""; busyDone=beginPending(button,tr().busy);speak();
    try{
      await api.sendCustomer(token,exact);
      if(input.value.trim()===exact) input.value="";
      pending=null;needsRead=true;
    }catch(e){
      if([401,403,404].includes(e.status)) invalidate();
      else if(e.status===409){clearPending();needsRead=true;errorKey="sync";}
      else if(e.uncertainWrite){
        pending=turn;pending.carrierUnconfirmed=e.carrierUnconfirmed===true;pending.decision="wait";pending.allowedAt=Date.now()+(e.status===503?2000:0);needsRead=true;
        window.setTimeout(speak,Math.max(0,pending.allowedAt-Date.now()));
      }else errorKey=e.status===429?"limited":"rejected";
    }finally{sending=false;busyDone?.();busyDone=null;speak();}
    if(!invalid&&(needsRead||pending))await refresh();
    if(canWrite()&&intent==="send"&&!errorKey) input.focus({preventScroll:true});
  }
  el("cust-form").addEventListener("submit",e=>{e.preventDefault();submit(input.value);});
  function syncDraft(event){
    // HTML maxlength counts UTF-16 units. Flask and the API adapter count code points.
    // Keep the native cap as a cheap upper bound and never split a valid surrogate pair.
    if(!event.isComposing && input.value.length>1500){
      const points=Array.from(input.value);
      if(points.length>1500){
        const start=input.selectionStart,end=input.selectionEnd;
        input.value=points.slice(0,1500).join("");
        input.setSelectionRange(Math.min(start,input.value.length),Math.min(end,input.value.length));
      }
    }
    speak();input.style.height="auto";input.style.height=Math.min(100,input.scrollHeight)+"px";
  }
  input.addEventListener("input",syncDraft);
  input.addEventListener("compositionend",syncDraft);
  input.addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229&&canWrite()&&input.value.trim()){e.preventDefault();el("cust-form").requestSubmit();}});
  for(const id of ["chat-refresh","chat-check"])el(id).addEventListener("click",()=>{errorKey="";refresh();});
  el("chat-new").onclick=()=>{
    if(!canStartFresh())return;
    clearPending();input.value="";errorKey="discarded";speak();input.focus();
  };
  el("chat-retry").onclick=()=>pending&&submit(pending.text,"retry");
  el("stop-closed").onclick=()=>submit("STOP","stop");
  const timeStarter=el("chat-draft-time"), picker=el("slot-picker"), daySelect=el("slot-day"), periodSelect=el("slot-period");
  let pickerKey="";
  function hidePicker(){picker.hidden=true;timeStarter.setAttribute("aria-expanded","false");}
  function fillPicker(){
    const days=requestDays(), key=lang+days.join(",");
    if(key===pickerKey)return;
    const oldDay=daySelect.value, oldPeriod=periodSelect.value, t=slotCopy(lang);
    const option=(value,label)=>{const opt=document.createElement("option");opt.value=value;opt.textContent=label;return opt;};
    daySelect.replaceChildren(...days.map(d=>option(d,displayDay(lang,d))));
    periodSelect.replaceChildren(...slotKeys.map((s,i)=>option(s,t.parts[i])));
    if(days.includes(oldDay))daySelect.value=oldDay;
    if(slotKeys.includes(oldPeriod))periodSelect.value=oldPeriod;
    text("slot-day-label",t.day);text("slot-period-label",t.slot);text("slot-insert",t.add);text("slot-cancel",t.cancel);text("slot-hint",t.hint);
    pickerKey=key;
  }
  timeStarter.onclick=()=>{
    if(timeStarter.disabled||!canWrite()||el("chat-starters").hidden||input.value!=="")return;
    if(!picker.hidden){hidePicker();return;}
    fillPicker();picker.hidden=false;timeStarter.setAttribute("aria-expanded","true");daySelect.focus();
  };
  el("slot-insert").onclick=()=>{
    if(picker.hidden||!canWrite()||el("chat-starters").hidden||input.value!=="")return;
    const value=draftSlot(lang,daySelect.value,periodSelect.value);
    if(!value){fillPicker();daySelect.focus();return;}
    hidePicker();input.value=value;input.dispatchEvent(new Event("input"));input.focus();
  };
  const cancelPicker=()=>{hidePicker();timeStarter.focus();};
  el("slot-cancel").onclick=cancelPicker;
  picker.addEventListener("keydown",e=>{if(e.key==="Escape"){e.preventDefault();cancelPicker();}});
  el("chat-draft-address").onclick=()=>{if(canWrite()&&!input.value.trim()){hidePicker();input.value=tr().addressDraft;input.dispatchEvent(new Event("input"));}input.focus();};
  const themeButton=el("chat-theme");
  const applyTheme=v=>{document.documentElement.dataset.theme=v;themeButton.setAttribute("aria-pressed",String(v==="dark"));};
  try{applyTheme(localStorage.getItem("dellivery-theme")==="light"?"light":"dark");}catch{applyTheme("dark");}
  themeButton.onclick=e=>changeTheme(e,()=>{const v=document.documentElement.dataset.theme==="dark"?"light":"dark";applyTheme(v);try{localStorage.setItem("dellivery-theme",v);}catch{}});
  const poll=()=>{if(!document.hidden&&(!closed()||pending)) refresh();};
  document.addEventListener("visibilitychange",poll);
  speak();if(!invalid){refresh();window.setInterval(poll,8000);}
}
if(typeof document!=="undefined"&&document.getElementById("cust-form")) startChat();
