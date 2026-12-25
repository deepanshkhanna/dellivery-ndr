// Text-only suggestions for the operator. No transport, state transition, or storage.
const copy = {
  en: {
    name: "English",
    time: "What date and time of day would work for another delivery attempt?",
    landmark: "Which nearby landmark would help the courier find your address?",
    pending: "We don’t yet have confirmation from the carrier for the requested change."
  },
  hi: {
    name: "Hindi",
    time: "दोबारा डिलीवरी के लिए कौन-सी तारीख और समय आपके लिए ठीक रहेगा?",
    landmark: "आपके पते के पास की कोई पहचान बता सकते हैं, जैसे किसी दुकान का नाम?",
    pending: "आपने जो बदलाव माँगा है, उसकी पुष्टि अभी हमें डिलीवरी कंपनी से नहीं मिली है।"
  },
  hinglish: {
    name: "Hinglish",
    time: "Dobara delivery ke liye kaunsi date aur time aapke liye theek rahega?",
    landmark: "Aapke address ke paas kaunsa landmark hai jisse courier ko jagah mil sake?",
    pending: "Aapne jo change maanga hai, uski confirmation humein delivery company se abhi nahi mili hai."
  },
  ta: {
    name: "Tamil",
    time: "மீண்டும் டெலிவரி செய்ய உங்களுக்கு வசதியான தேதி மற்றும் நேரத்தைச் சொல்ல முடியுமா?",
    landmark: "உங்கள் முகவரியைக் கண்டுபிடிக்க உதவும் அருகிலுள்ள அடையாளம் ஒன்றைச் சொல்ல முடியுமா?",
    pending: "நீங்கள் கேட்ட மாற்றத்திற்கு டெலிவரி நிறுவனத்திடமிருந்து இன்னும் எங்களுக்கு உறுதிப்படுத்தல் கிடைக்கவில்லை."
  }
};
const active = new Set(["open","awaiting","awaiting_payment","escalated"]);
const kindOf = e => e?.type ?? e?.event;

function awaitingCarrier(timeline) {
  let waiting = false;
  for (const e of timeline) {
    const kind = kindOf(e);
    if (kind === "tms.intent" || kind === "tms.unconfirmed") waiting = true;
    if (kind === "tms.applied" || kind === "tms.pending_superseded" ||
        (kind === "case.escalated" && e.detail?.reason === "tms_rejection")) waiting = false;
  }
  return waiting;
}

export function starterView({record, selected, fresh, locked, busy, uncertain, draft}) {
  if (!fresh || locked || !selected || record?.id !== selected || record.owner !== "human" ||
      !active.has(record.status) || record.resolved_at || !Object.hasOwn(copy,record.language) ||
      !Array.isArray(record.timeline) || record.timeline.some(e =>
        ["consent.revoked","outreach.suppressed"].includes(kindOf(e)))) return null;
  const blocked = Boolean(busy || uncertain || draft !== "");
  return {language: copy[record.language].name, blocked, pending: awaitingCarrier(record.timeline)};
}

export function quickReply(state, kind) {
  const view = starterView(state);
  if (!view || view.blocked || !["time","landmark","pending"].includes(kind) ||
      (kind === "pending" && !view.pending)) return null;
  return copy[state.record.language][kind];
}

export function bindReplyStarters(field, input, hint, getState) {
  const pending = field.querySelector('[data-starter="pending"]');
  const read = () => ({...getState(), draft: input.value});
  function refresh() {
    const state = read(), view = starterView(state);
    field.hidden = !view;
    field.disabled = !view || view.blocked;
    if (!view) return;
    pending.hidden = !view.pending;
    hint.textContent = state.uncertain ? "A previous reply is unconfirmed. Check the transcript before drafting another." :
      input.value !== "" ? "Edit your draft below, or clear it to use another starter." :
      `Insert a draft in ${view.language}, review the wording, then send it yourself.`;
  }
  field.addEventListener("click", e => {
    const b = e.target.closest("button[data-starter]");
    if (!b || !field.contains(b)) return;
    const value = quickReply(read(), b.dataset.starter);
    if (!value) return;
    input.value = value;
    input.dispatchEvent(new Event("input", {bubbles:true}));
    input.focus();
  });
  return refresh;
}
