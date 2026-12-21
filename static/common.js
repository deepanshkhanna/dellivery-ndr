"use strict";
window.Desk = (() => {
  const $ = (id) => document.getElementById(id);
  function node(tag, text, cls) {
    const element = document.createElement(tag);
    if (text !== undefined && text !== null) element.textContent = String(text);
    if (cls) element.className = cls;
    return element;
  }
  const labels = {
    open: "Open",
    awaiting: "Awaiting reply",
    resolved: "Resolved",
    rto: "Return to origin",
    opted_out: "Opted out",
    escalated: "Escalated",
    awaiting_payment: "Awaiting payment",
    human: "Desk agent",
    closed: "Closed",
    bot: "Recovery agent",
    automated: "Recovery agent",
    automation: "Recovery agent",
    customer: "Customer",
    user: "Customer",
    assistant: "Recovery agent",
    agent: "Recovery agent",
    ops: "Desk agent",
    operator: "Desk agent",
    system: "System",
    CUSTOMER_NOT_REACHABLE: "Customer unreachable",
    ADDRESS_ISSUE: "Address issue",
    CUSTOMER_REFUSED: "Customer refused",
    FUTURE_DELIVERY_REQUESTED: "Later delivery requested",
    COD_NOT_READY: "COD not ready",
    en: "English",
    hi: "हिन्दी",
    hinglish: "Hinglish",
    ta: "தமிழ்",
  };
  function label(v) {
    if (v === null || v === undefined || v === "") return "Not specified";
    return (
      labels[v] ??
      String(v)
        .replace(/[._-]+/g, " ")
        .toLowerCase()
        .replace(/^./, (l) => l.toUpperCase())
    );
  }
  function pill(s) {
    const family =
      {
        resolved: "ok",
        rescued: "ok",
        escalated: "attn",
        awaiting: "hold",
        awaiting_payment: "hold",
        rto: "stop",
        opted_out: "stop",
      }[s] ?? "";
    return node("span", label(s), "pill " + family);
  }
  function instant(raw) {
    if (!raw) return null;
    let val = raw;
    if (typeof val === "number" && val < 1e12) val *= 1000;
    const d = new Date(val);
    return Number.isFinite(d.getTime()) ? d : null;
  }
  const dayfmt = new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "numeric",
    month: "short",
  });
  const timefmt = new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  });
  function time(v, full = false) {
    const d = instant(v);
    return d ? (full ? dayfmt.format(d) + " · " : "") + timefmt.format(d) : "";
  }
  const rendered = new WeakMap();
  function renderMessages(el, arr, viewer) {
    const data = Array.isArray(arr) ? arr : [];
    const keepBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 65,
      first = el.children.length === 0;
    const key = JSON.stringify(data);
    if (rendered.get(el) === key && el.hasChildNodes()) return;
    rendered.set(el, key);
    const frag = document.createDocumentFragment();
    for (const m of data) {
      const role = m.role || m.sender || "system";
      const customer = ["customer", "user"].includes(role);
      const mine =
        viewer === "customer" ? customer : !customer && role !== "system";
      const b = node("article", null, "bubble" + (mine ? " mine" : ""));
      b.append(node("span", label(role), "by"), node("p", m.text || ""));
      const t = time(m.at ?? m.created_at);
      if (t) b.append(node("time", t));
      frag.append(b);
    }
    if (!data.length) {
      const q = node("div", null, "empty");
      q.append(node("strong", "No messages yet"));
      frag.append(q);
    }
    el.replaceChildren(frag);
    if (keepBottom || first) el.scrollTop = el.scrollHeight;
  }
  function banner(el, msg, err = false) {
    if (msg) {
      el.textContent = msg;
      el.hidden = false;
      el.classList.toggle("error", err);
    } else {
      el.hidden = true;
      el.textContent = "";
    }
  }
  async function api(path, { method = "GET", body, token } = {}) {
    const headers = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (token) headers.Authorization = "Bearer " + token;
    let res;
    try {
      res = await fetch(path, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
        cache: "no-store",
        credentials: "same-origin",
        referrerPolicy: "no-referrer",
      });
    } catch {
      throw Object.assign(
        new Error(
          "Could not reach the desk. Check your connection and try again.",
        ),
        { status: 0 },
      );
    }
    if (!res.ok) {
      let detail;
      try {
        detail = (await res.json()).error;
      } catch {}
      const safeMessages = {
        "Configure TMS_API_KEY before syncing.":
          "Shipment sync needs a sandbox key configured on the server.",
        "Refund and discount messages are not permitted in this pilot.":
          "Refund and discount messages cannot be sent in this pilot.",
        "Take over an open case first.":
          "Take over an open case before replying.",
        "TMS couldn't confirm the operation; please retry.":
          "The transport system couldn’t confirm the update. Retry rather than choosing a different action.",
      };
      const message =
        safeMessages[detail] ||
        (res.status === 401 || res.status === 403
          ? "Access was not accepted."
          : res.status === 404
            ? "This conversation was not found."
            : res.status === 409
              ? "The shipment changed. Refresh before trying again."
              : res.status === 429
                ? "Too many requests. Wait a moment and try again."
                : res.status === 422 || res.status === 400
                  ? "The request could not be accepted. Check your input."
                  : "The service is unavailable. Please try again.");
      throw Object.assign(new Error(message), { status: res.status });
    }
    if (res.status === 204) return {};
    return res.json();
  }
  const reduceMotion = () =>
    window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;

  function progressTrack() {
    const rail = node("span", null, "progress-track");
    rail.setAttribute("aria-hidden", "true");
    rail.append(node("span", null, "progress-slug"));
    return rail;
  }

  // Only transition a skeleton the browser had a chance to paint. The real
  // content is already mounted, usable and announced when the ghost fades.
  function skeletonHandoff() {
    let source, frame, paintedHeight, cancelMotion;
    function clearPending() {
      if (frame) window.cancelAnimationFrame(frame);
      source = null;
      frame = 0;
      paintedHeight = 0;
    }
    function cancel() {
      clearPending();
      cancelMotion?.();
    }
    function begin(next) {
      if (!next || source === next || reduceMotion()) return;
      cancel();
      source = next;
      frame = window.requestAnimationFrame(() => {
        frame = window.requestAnimationFrame(() => {
          frame = 0;
          if (source?.isConnected && !source.hidden)
            paintedHeight = source.getBoundingClientRect().height;
        });
      });
    }
    function finish(target) {
      const previous = source, height = paintedHeight;
      clearPending();
      if (!previous || !height || reduceMotion() || !target.animate) return;
      cancelMotion?.();
      const ghost = previous.cloneNode(true);
      ghost.removeAttribute("id");
      ghost.removeAttribute("data-case-loading");
      ghost.setAttribute("aria-hidden", "true");
      ghost.hidden = false;
      ghost.classList.add("skeleton-ghost");
      ghost.style.setProperty("--skeleton-height", height + "px");
      target.classList.add("skeleton-handoff");
      target.prepend(ghost);
      const movement = target.animate(
        [{ opacity: 0.55, transform: "translateY(5px)" }, { opacity: 1, transform: "translateY(0)" }],
        { duration: 300, easing: "cubic-bezier(.18,.68,.25,1)" },
      );
      const fade = ghost.animate([{ opacity: 0.95 }, { opacity: 0 }], {
        duration: 280, easing: "ease-out",
      });
      const preference = window.matchMedia?.("(prefers-reduced-motion: reduce)");
      function onPreference(event) {
        if (event.matches) done();
      }
      function done() {
        if (cancelMotion !== done) return;
        cancelMotion = null;
        preference?.removeEventListener?.("change", onPreference);
        movement.cancel();
        fade.cancel();
        ghost.remove();
        target.classList.remove("skeleton-handoff");
      }
      cancelMotion = done;
      preference?.addEventListener?.("change", onPreference);
      movement.finished.then(done, done);
    }
    return { begin, cancel, finish };
  }

  return {
    $, node, label, labels, pill, time, renderMessages, banner, api,
    reduceMotion, progressTrack, skeletonHandoff,
  };
})();
