"use strict";
(() => {
  const { $, api, node, progressTrack, skeletonHandoff } = Desk;
  const copy = {
    en: {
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

  const root = document.querySelector("main.phone");
  const form = $("cust-form"),
    input = $("cust-input"),
    sendButton = $("cust-send");
  const chat = $("cust-messages"),
    notice = $("chat-notice");
  const chatHandoff = skeletonHandoff();
  sendButton.append(progressTrack());
  const refreshButton = $("chat-refresh"),
    checkButton = $("chat-check"),
    retryButton = $("chat-retry");
  const stopButton = $("stop-closed");
  const customerRoles = new Set(["customer", "user"]);
  const humanRoles = new Set(["human", "operator", "ops"]);
  const supportRoles = new Set(["agent", "assistant", "bot", "automation"]);
  const terminal = new Set([
    "rto",
    "opted_out",
    "resolved",
    "closed",
    "cancelled",
  ]);
  const languageTags = { en: "en", hinglish: "hi-Latn", hi: "hi", ta: "ta" };
  const formatterTags = {
    en: "en-IN",
    hinglish: "en-IN",
    hi: "hi-IN",
    ta: "ta-IN",
  };
  const calendar = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
  let token = "";
  try {
    const part = location.pathname.split("/").filter(Boolean);
    if (part.length === 2 && part[0] === "chat")
      token = decodeURIComponent(part[1]);
  } catch {}
  const endpoint = "/api/customer/" + encodeURIComponent(token);
  let language = "en",
    renderedLanguage,
    rendered = [];
  let snapshot = null,
    pending = null,
    submitBusy = false,
    composerSending = false,
    syncNeeded = false;
  let readID = 0,
    activeRead = null,
    manualRead = false,
    readFailed = false;
  let invalid = !token,
    sendError = "",
    retryTimer = null;

  const tr = () => copy[language];
  const status = () => snapshot?.status || "";
  const closed = () => terminal.has(status());
  const canCompose = () =>
    Boolean(
      snapshot &&
        !invalid &&
        !closed() &&
        !submitBusy &&
        !pending &&
        !syncNeeded &&
        !readFailed,
    );
  const canStop = () =>
    Boolean(
      snapshot &&
        !invalid &&
        status() !== "opted_out" &&
        !submitBusy &&
        (closed() || pending),
    );
  const setText = (element, value) => {
    if (element.textContent !== value) element.textContent = value;
  };

  function renderControls() {
    const s = status(),
      l = tr(),
      ready = canCompose();
    const phase =
      s === "opted_out"
        ? "opted-out"
        : closed()
          ? "closed"
          : invalid || (!snapshot && readFailed)
            ? "unavailable"
            : pending || syncNeeded || submitBusy || readFailed || manualRead
              ? "reviewing"
              : snapshot
                ? "ready"
                : "loading";
    const badgeText =
      s === "opted_out"
        ? l.opted
        : closed()
          ? l.closed
          : invalid || (!snapshot && readFailed)
            ? l.unavailable
            : phase === "reviewing"
              ? l.reviewing
              : s === "escalated"
                ? l.team
                : snapshot
                  ? l.open
                  : l.connecting;
    root.dataset.state = phase;
    $("cust-status").dataset.state = phase;
    setText($("cust-status"), badgeText);
    setText($("chat-title"), l.title);
    setText($("chat-caption"), l.caption);
    setText($("chat-context-title"), l.context);
    setText($("chat-context-detail"), l.detail);
    root.querySelector(".chat-context").hidden = rendered.length > 0;
    setText($("cust-brand-label"), l.brand);
    setText(
      $("cust-awb"),
      snapshot
        ? snapshot.brand || l.system
        : invalid
          ? "—"
          : l.connecting + "…",
    );
    setText($("cust-label"), l.compose);
    setText($("cust-hint"), closed() ? l.end : invalid ? "" : l.hint);
    setText(checkButton, l.check);
    setText(retryButton, l.retry);
    setText(stopButton, l.stop);
    setText($("chat-draft-address"), l.address);
    setText($("chat-draft-time"), l.time);
    input.placeholder = l.placeholder;
    chat.setAttribute("aria-label", l.conversation);
    $("chat-starters").setAttribute("aria-label", l.suggestions);
    sendButton.setAttribute("aria-label", l.send);
    refreshButton.setAttribute("aria-label", l.check);
    refreshButton.title = l.check;
    input.disabled = !ready;
    sendButton.disabled = !ready;
    if (composerSending) {
      sendButton.dataset.progress = "true";
      sendButton.setAttribute("aria-busy", "true");
    } else {
      delete sendButton.dataset.progress;
      sendButton.removeAttribute("aria-busy");
    }
    refreshButton.disabled = invalid || submitBusy || manualRead;
    checkButton.disabled = refreshButton.disabled;
    stopButton.hidden = !canStop();
    stopButton.disabled = submitBusy;
    $("chat-starters").hidden =
      !ready ||
      s !== "open" ||
      rendered.some(
        ({ role }) => customerRoles.has(role) || humanRoles.has(role),
      );
    form.setAttribute("aria-busy", String(submitBusy));
    if (!snapshot && !invalid) {
      const loading = $("chat-loading");
      if (loading) {
        loading.toggleAttribute("data-case-loading", !readFailed);
        setText(loading.querySelector("p"), readFailed ? l.empty : l.opening);
      } else if (chat.firstChild) {
        setText(chat.firstChild, readFailed ? l.empty : l.opening);
      }
    }

    const note = invalid
      ? "invalid"
      : submitBusy
        ? "busy"
        : pending?.changed
          ? "changed"
          : pending?.stop && s === "opted_out"
            ? "stopUncertain"
            : pending
              ? "uncertain"
              : readFailed
                ? "reconnect"
                : syncNeeded
                  ? "sync"
                  : sendError || (manualRead ? "checking" : "");
    $("chat-notice-card").hidden = !note;
    notice.hidden = !note;
    setText(notice, note ? l[note] : "");
    notice.classList.toggle(
      "error",
      ["invalid", "reconnect", "rejected", "limited"].includes(note),
    );
    checkButton.hidden = invalid || !note || submitBusy || manualRead;
    retryButton.hidden = !pending || pending.changed || submitBusy;
    retryButton.disabled =
      !pending?.canRetry ||
      readFailed ||
      manualRead ||
      Date.now() < (pending?.retryAt || 0);
  }

  function getMessageLanguage(value) {
    if (/[\u0B80-\u0BFF]/.test(value)) return "ta";
    if (/[\u0900-\u097F]/.test(value)) return "hi";
    return /\b(?:haan|nahi|nahin|chahiye|bhej|theek|aap|kal|kaunsa|pata|dobara|shukriya)\b/i.test(
      value,
    )
      ? "hi-Latn"
      : "en";
  }
  const fingerprint = ({ role, at, text }) => JSON.stringify([role, at, text]);
  const roleOf = (m) =>
    customerRoles.has(m.role)
      ? "you"
      : humanRoles.has(m.role)
        ? "staff"
        : supportRoles.has(m.role)
          ? "assistant"
          : "system";

  function renderTranscript(data) {
    const next = (Array.isArray(data) ? data : [])
      .filter((m) => typeof m?.text === "string")
      .map((m) => ({ role: m.role || "system", at: m.at || "", text: m.text }));
    const prefix = rendered.every(
      (m, i) => next[i] && fingerprint(m) === fingerprint(next[i]),
    );
    const reset = !prefix || renderedLanguage !== language || !rendered.length;
    if (!reset && rendered.length === next.length) return;
    const stayLow =
      !rendered.length ||
      chat.scrollHeight - chat.clientHeight - chat.scrollTop < 72;
    const frag = document.createDocumentFragment();
    const dates = new Intl.DateTimeFormat(formatterTags[language], {
      timeZone: "Asia/Kolkata",
      day: "numeric",
      month: "long",
    });
    const times = new Intl.DateTimeFormat(formatterTags[language], {
      timeZone: "Asia/Kolkata",
      hour: "numeric",
      minute: "2-digit",
    });
    let lastDate = reset ? "" : chat.lastElementChild?.dataset?.day || "";
    const start = reset ? 0 : rendered.length;
    for (const m of next.slice(start)) {
      const date = new Date(m.at),
        knownTime = m.at && Number.isFinite(date.getTime());
      const day = knownTime ? calendar.format(date) : "";
      if (day && day !== lastDate) {
        frag.append(node("p", dates.format(date), "chat-day"));
        lastDate = day;
      }
      const mine = customerRoles.has(m.role);
      const bubble = node("article", null, "bubble" + (mine ? " mine" : ""));
      bubble.dataset.day = lastDate;
      bubble.dataset.role = roleOf(m);
      bubble.append(node("span", tr()[roleOf(m)], "by chat-bubble-label"));
      const message = node("p", m.text, "chat-message");
      message.lang = getMessageLanguage(m.text);
      message.dir = "auto";
      bubble.append(message);
      if (knownTime) {
        const timestamp = node("time", times.format(date), "chat-time");
        timestamp.dateTime = date.toISOString();
        bubble.append(timestamp);
      }
      frag.append(bubble);
    }
    if (!next.length) frag.append(node("p", tr().empty, "chat-empty"));
    if (reset) chat.replaceChildren(frag);
    else chat.append(frag);
    rendered = next;
    renderedLanguage = language;
    if (stayLow) chat.scrollTop = chat.scrollHeight;
  }

  function releasePending() {
    if (pending && input.value.trim() === pending.text) input.value = "";
    pending = null;
  }

  function reconcile() {
    if (!pending) return;
    // A customer-state "opted_out" is a local suppression, not upstream ACK.
    // Preserve explicit same-message retry for an uncertain STOP until a reply.
    if (closed() && !(pending.stop && status() === "opted_out")) {
      releasePending();
      return;
    }
    const newer = rendered.slice(pending.prefix.length);
    const prefixIntact = pending.prefix.every(
      (m, i) => rendered[i] && m === fingerprint(rendered[i]),
    );
    const first = newer[0];
    const sameTurn =
      first && customerRoles.has(first.role) && first.text === pending.text;
    if (
      !prefixIntact ||
      (first && !sameTurn) ||
      newer.slice(1).some((m) => customerRoles.has(m.role))
    ) {
      pending.changed = true;
      pending.canRetry = false;
      return;
    }
    if (
      sameTurn &&
      newer
        .slice(1)
        .some((m) => supportRoles.has(m.role) || humanRoles.has(m.role))
    ) {
      // A later support reply superseded the unknown turn. The transcript,
      // not this notice, is the only evidence of what was confirmed.
      releasePending();
      return;
    }
    pending.canRetry = true;
  }

  function refresh({ foreground = false } = {}) {
    if (invalid || submitBusy) return null;
    if (activeRead) return activeRead;
    const read = ++readID;
    manualRead = foreground;
    if (!snapshot) readFailed = false;
    renderControls();
    if (!snapshot) chatHandoff.begin($("chat-loading")?.querySelector(".case-loading-skeleton"));
    activeRead = (async () => {
      try {
        const next = await api(endpoint);
        if (read !== readID) return;
        if (!next || typeof next.status !== "string")
          throw new Error("Missing chat status.");
        snapshot = next;
        if (Object.hasOwn(copy, next.language)) language = next.language;
        document.documentElement.lang = languageTags[language];
        renderTranscript(next.messages);
        chatHandoff.finish(chat);
        reconcile();
        if (closed() && !pending) input.value = "";
        readFailed = false;
        syncNeeded = false;
        sendError = "";
      } catch (error) {
        if (read !== readID) return;
        chatHandoff.cancel();
        invalid = [401, 403, 404].includes(error.status);
        readFailed = !invalid;
        if (pending) pending.canRetry = false;
        if (invalid) {
          snapshot = null;
          releasePending();
          rendered = [];
          input.value = "";
          chat.replaceChildren(node("p", tr().invalid, "chat-empty"));
        }
      } finally {
        if (read === readID) {
          activeRead = null;
          manualRead = false;
          renderControls();
        }
      }
    })();
    return activeRead;
  }

  function stopText(text) {
    return (
      /^(?:stop|unsubscribe|opt[\s-]?out)(?:[\s.!?,;।]|$)/i.test(text) ||
      /(?:संदेश|मैसेज).{0,12}(?:बंद|मत भेज)|(?:செய்தி|மெசேஜ்).{0,20}(?:அனுப்பாத|நிறுத்த)/u.test(
        text,
      )
    );
  }

  async function submit(value, { retry = false, stop = false } = {}) {
    if (!value || submitBusy || invalid) return;
    if (
      retry
        ? retryButton.hidden || retryButton.disabled
        : stop
          ? !canStop()
          : !canCompose()
    )
      return;
    const turn = retry
      ? pending
      : {
          text: value,
          stop: stop || stopText(value),
          prefix: rendered.map(fingerprint),
          canRetry: false,
          changed: false,
          retryAt: 0,
        };
    if (!turn || turn.text !== value) return;
    // Invalidate a GET issued before the POST. It cannot establish a new baseline.
    ++readID;
    activeRead = null;
    manualRead = false;
    submitBusy = true;
    composerSending = !retry && !stop;
    sendError = "";
    renderControls();
    try {
      await api(endpoint + "/messages", {
        method: "POST",
        body: { text: turn.text },
      });
      if (input.value.trim() === turn.text) input.value = "";
      pending = null;
      syncNeeded = true;
    } catch (error) {
      const code = error.status;
      if (!code || code >= 500 || code === 408 || code === 409) {
        pending = turn;
        pending.canRetry = false;
        pending.retryAt = Date.now() + (code === 503 ? 2000 : 0);
        window.clearTimeout(retryTimer);
        retryTimer = window.setTimeout(
          renderControls,
          Math.max(0, pending.retryAt - Date.now()),
        );
      } else if ([401, 403, 404].includes(code)) {
        invalid = true;
        snapshot = null;
        rendered = [];
        releasePending();
        input.value = "";
        chat.replaceChildren(node("p", tr().invalid, "chat-empty"));
      } else {
        // Transport rejected this request; it is distinct from an unclear outcome.
        sendError = code === 429 ? "limited" : "rejected";
      }
    } finally {
      submitBusy = false;
      composerSending = false;
      renderControls();
    }
    if (pending || syncNeeded) await refresh();
    if (canCompose() && !stop && !retry && !sendError) input.focus();
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    submit(input.value.trim());
  });
  input.addEventListener("keydown", (event) => {
    if (
      event.key === "Enter" &&
      !event.shiftKey &&
      !event.isComposing &&
      event.keyCode !== 229 &&
      canCompose() &&
      input.value.trim()
    ) {
      event.preventDefault();
      form.requestSubmit();
    }
  });
  refreshButton.addEventListener("click", () => refresh({ foreground: true }));
  checkButton.addEventListener("click", () => refresh({ foreground: true }));
  retryButton.addEventListener("click", () => {
    if (pending) submit(pending.text, { retry: true });
  });
  stopButton.addEventListener("click", () => submit("STOP", { stop: true }));

  function draft(text) {
    if (!canCompose()) return;
    if (!input.value.trim()) input.value = text;
    input.focus();
  }
  $("chat-draft-address").addEventListener("click", () =>
    draft(tr().addressDraft),
  );
  $("chat-draft-time").addEventListener("click", () => draft(tr().timeDraft));
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && !invalid && (!closed() || pending)) refresh();
  });
  renderControls();
  if (invalid) chat.replaceChildren(node("p", tr().invalid, "chat-empty"));
  else {
    refresh();
    window.setInterval(() => {
      if (!document.hidden && (!closed() || pending)) refresh();
    }, 8000);
  }
})();
