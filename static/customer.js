"use strict";
(() => {
  const { $, api, label, renderMessages, banner } = Desk;
  let token;
  try {
    token = decodeURIComponent(
      location.pathname.split("/").filter(Boolean).pop() || "",
    );
  } catch {
    token = "";
  }
  const endpoint = "/api/customer/" + encodeURIComponent(token),
    closed = ["rto", "opted_out", "resolved", "closed", "cancelled"];
  let sending = false,
    done = false,
    seq = 0,
    lastLang = "en";
  const text = {
    en: [
      "Delivery support",
      "Message delivery support…",
      "You can type STOP at any time to opt out.",
      "This conversation is closed.",
    ],
    hi: [
      "डिलीवरी सहायता",
      "अपना संदेश लिखें…",
      "संदेश बंद करने के लिए STOP लिखें।",
      "यह बातचीत बंद हो गई है।",
    ],
    hinglish: [
      "Delivery help",
      "Apna message likhein…",
      "Messages band karne ke liye STOP likhein.",
      "Yeh chat band ho gayi hai.",
    ],
    ta: [
      "டெலிவரி உதவி",
      "உங்கள் செய்தியை எழுதுங்கள்…",
      "செய்திகளை நிறுத்த STOP என்று அனுப்பலாம்.",
      "இந்த உரையாடல் முடிந்துவிட்டது.",
    ],
  };
  function enable(ok) {
    $("cust-input").disabled = !ok;
    $("cust-send").disabled = !ok;
  }
  async function load() {
    const n = ++seq;
    try {
      const c = await api(endpoint);
      if (n !== seq) return;
      lastLang = c.language || lastLang;
      const lang = text[lastLang] ? lastLang : "en",
        l = text[lang];
      document.documentElement.lang = lang === "hinglish" ? "hi-Latn" : lang;
      $("chat-caption").textContent = l[0];
      $("cust-awb").textContent =
        [c.brand, c.awb].filter(Boolean).join(" · ") || "Delivery update";
      $("cust-input").placeholder = l[1];
      done = closed.includes(c.status);
      $("cust-hint").textContent = done ? l[3] : l[2];
      $("stop-closed").hidden = !done || c.status === "opted_out";
      $("stop-closed").disabled = sending;
      $("stop-closed").textContent = {
        en: "Stop future messages",
        hi: "आगे के संदेश बंद करें",
        hinglish: "Aage ke messages band karein",
        ta: "மேலும் செய்திகள் வேண்டாம்",
      }[lang];
      enable(!done && !sending);
      renderMessages($("cust-messages"), c.messages, "customer");
      banner($("chat-notice"), "");
    } catch (e) {
      if (n !== seq) return;
      enable(false);
      banner(
        $("chat-notice"),
        e.status === 401 || e.status === 403 || e.status === 404
          ? "This chat link is invalid or no longer available."
          : e.message,
        true,
      );
    }
  }
  $("cust-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (done || sending) return;
    const t = $("cust-input").value.trim();
    if (!t) return;
    sending = true;
    enable(false);
    try {
      await api(endpoint + "/messages", { method: "POST", body: { text: t } });
      $("cust-input").value = "";
      sending = false;
      await load();
      if (!done) $("cust-input").focus();
    } catch (e) {
      sending = false;
      enable(!done);
      banner($("chat-notice"), e.message, true);
    }
  });
  $("stop-closed").addEventListener("click", async () => {
    if (sending) return;
    sending = true;
    $("stop-closed").disabled = true;
    try {
      await api(endpoint + "/messages", {
        method: "POST",
        body: { text: "STOP" },
      });
      sending = false;
      await load();
    } catch (e) {
      sending = false;
      $("stop-closed").disabled = false;
      banner($("chat-notice"), e.message, true);
    }
  });
  if (!token) {
    banner($("chat-notice"), "Missing conversation link.", true);
    return;
  }
  load();
  setInterval(() => {
    if (!document.hidden && !sending && !done) load();
  }, 6000);
})();
