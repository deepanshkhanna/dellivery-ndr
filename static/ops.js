"use strict";
(() => {
  const {
    $, node, label, pill, time, renderMessages, banner, api,
    reduceMotion, progressTrack, skeletonHandoff,
  } = Desk;
  const statuses = [
    "open",
    "awaiting",
    "resolved",
    "rto",
    "opted_out",
    "escalated",
    "awaiting_payment",
  ];
  const reasons = [
    "CUSTOMER_NOT_REACHABLE",
    "ADDRESS_ISSUE",
    "FUTURE_DELIVERY_REQUESTED",
    "CUSTOMER_REFUSED",
    "COD_NOT_READY",
  ];
  for (const [id, vals] of [
    ["status", statuses],
    ["reason", reasons],
  ])
    for (const val of vals) $(id).add(new Option(label(val), val));
  let token = "";
  try {
    token = sessionStorage.getItem("ndr-desk-access") || "";
  } catch {}
  let rows = [],
    selected = null,
    active = null,
    refreshId = 0,
    detailId = 0,
    reviewId = 0,
    authEpoch = 0,
    reviewHeld = false,
    queueLoaded = false,
    searchTimer,
    pageSize = 100,
    more = false,
    total = null,
    acting = false,
    needsAuth = false;
  const progress = new WeakMap();
  const metricValues = new WeakMap();
  const metricMotion = new WeakMap();
  const queueHandoff = skeletonHandoff();
  const caseHandoff = skeletonHandoff();
  function queueLoading(on, incoming = false) {
    const queue = $("queue-list").closest(".queue");
    queue.toggleAttribute("data-queue-loading", on);
    queue.setAttribute("aria-busy", String(on));
    $("queue-skeleton").hidden = !on;
    $("queue-list").hidden = on;
    if (on) queueHandoff.begin($("queue-skeleton"));
    else if (!incoming) queueHandoff.cancel();
  }
  function caseLoading(on, incoming = false) {
    const detail = $("detail");
    detail.toggleAttribute("data-case-loading", on);
    detail.setAttribute("aria-busy", String(on));
    $("case-skeleton").hidden = !on;
    if (on) {
      detail.removeAttribute("aria-labelledby");
      detail.setAttribute("aria-label", "Loading shipment");
      $("blank").hidden = true;
      $("case-pane").hidden = true;
      caseHandoff.begin($("case-skeleton"));
    } else {
      detail.removeAttribute("aria-label");
      if (!incoming) caseHandoff.cancel();
    }
  }
  function beginProgress(button, copy) {
    endProgress(button);
    const width = Math.ceil(button.getBoundingClientRect().width);
    const before = {
      contents: Array.from(button.childNodes),
      disabled: button.disabled,
      busy: button.getAttribute("aria-busy"),
    };
    progress.set(button, before);
    if (width) button.style.setProperty("--progress-base-width", width + "px");
    button.dataset.progress = "true";
    button.setAttribute("aria-busy", "true");
    button.disabled = true;
    const visual = node("span", null, "button-progress");
    visual.append(node("span", copy, "progress-label"), progressTrack());
    button.replaceChildren(visual);
    return () => {
      if (progress.get(button) === before) endProgress(button);
    };
  }
  function endProgress(button) {
    const before = progress.get(button);
    if (!before) return;
    progress.delete(button);
    delete button.dataset.progress;
    button.style.removeProperty("--progress-base-width");
    if (before.busy === null) button.removeAttribute("aria-busy");
    else button.setAttribute("aria-busy", before.busy);
    button.disabled = before.disabled;
    button.replaceChildren(...before.contents);
  }
  // Integer columns align on their units digit and fractions on the decimal
  // point, so grouping separators, the percent sign and time units never roll.
  function metricColumns(text) {
    const items = Array.from(text, (glyph) => ({ glyph }));
    const point = items.findIndex(({ glyph }) => glyph === ".");
    let place = 0;
    for (let i = (point < 0 ? items.length : point) - 1; i >= 0; i--) {
      if (/^\d$/.test(items[i].glyph)) items[i].place = place++;
    }
    place = -1;
    if (point >= 0) {
      for (let i = point + 1; i < items.length; i++) {
        if (/^\d$/.test(items[i].glyph)) items[i].place = place--;
      }
    }
    return items;
  }
  function metric(id, raw, formatted) {
    const value =
      raw === null ||
      raw === undefined ||
      raw === "" ||
      !Number.isFinite(Number(raw))
        ? null
        : Number(raw);
    const el = $(id), last = metricValues.get(el);
    if (last?.formatted === formatted) {
      metricValues.set(el, { ...last, value });
      return;
    }
    metricMotion.get(el)?.();
    let output = last?.output;
    if (!output) {
      output = node("span", null, "metric-reading");
      output.setAttribute("aria-hidden", "true");
      el.classList.add("sr");
      el.after(output);
    }
    metricValues.set(el, { value, formatted, output });
    el.textContent = formatted;
    output.replaceChildren();
    const rolls =
      last?.value != null && value != null && last.value !== value &&
      !reduceMotion() && typeof el.animate === "function";
    const from = new Map(
      rolls ? metricColumns(last.formatted)
        .filter(({ place }) => place !== undefined)
        .map(({ place, glyph }) => [place, glyph]) : [],
    );
    const direction = value > last?.value ? 1 : -1;
    const running = [], changed = [];
    for (const { glyph, place } of metricColumns(formatted)) {
      if (place === undefined) {
        output.append(node("span", glyph, "metric-static"));
        continue;
      }
      const slot = node("span", null, "metric-digit");
      const front = node("span", glyph, "metric-digit-now");
      slot.dataset.place = String(place);
      output.append(slot);
      slot.append(front);
      const before = from.get(place);
      if (!rolls || glyph === before) continue;
      slot.dataset.rolling = "true";
      const back = node("span", before ?? "", "metric-digit-before");
      slot.append(back);
      const timing = {
        duration: 365,
        delay: Math.min(Math.abs(place) * 24, 72),
        easing: "cubic-bezier(.22,.65,.3,1)",
        fill: "both",
      };
      running.push(
        front.animate(
          [{ transform: `translateY(${102 * direction}%)` }, { transform: "translateY(0)" }],
          timing,
        ),
        back.animate(
          [{ transform: "translateY(0)" }, { transform: `translateY(${-102 * direction}%)` }],
          timing,
        ),
      );
      changed.push([slot, back]);
    }
    if (!running.length) return;
    const preference = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    function onPreference(event) {
      if (event.matches) done();
    }
    function done() {
      if (metricMotion.get(el) !== done) return;
      metricMotion.delete(el);
      preference?.removeEventListener?.("change", onPreference);
      for (const [slot, back] of changed) {
        back.remove();
        delete slot.dataset.rolling;
      }
      for (const animation of running) animation.cancel();
    }
    metricMotion.set(el, done);
    preference?.addEventListener?.("change", onPreference);
    Promise.allSettled(running.map((animation) => animation.finished)).then(done);
  }
  function showFilters(open, returnFocus = false) {
    const trigger = $("more-filters-trigger"),
      panel = $("more-filters-panel"),
      wrapper = $("more-filters");
    trigger.setAttribute("aria-expanded", String(open));
    panel.removeAttribute("data-filter-reveal");
    panel.hidden = !open;
    if (open) {
      const anchor = trigger.getBoundingClientRect();
      const below = window.innerHeight - anchor.bottom;
      const above = anchor.top;
      wrapper.dataset.placement =
        below < panel.getBoundingClientRect().height + 12 && above > below
          ? "top"
          : "bottom";
      if (!reduceMotion()) {
        const box = panel.getBoundingClientRect();
        const x = anchor.left + anchor.width / 2 - box.left;
        const y = anchor.top + anchor.height / 2 - box.top;
        const radius = Math.ceil(Math.hypot(
          Math.max(Math.abs(x), Math.abs(box.width - x)),
          Math.max(Math.abs(y), Math.abs(box.height - y)),
        )) + 1;
        panel.style.setProperty("--filter-origin-x", x + "px");
        panel.style.setProperty("--filter-origin-y", y + "px");
        panel.style.setProperty("--filter-radius", radius + "px");
        panel.setAttribute("data-filter-reveal", "");
      }
    } else if (returnFocus) trigger.focus();
  }
  function key(v) {
    return encodeURIComponent(String(v));
  }
  function human(c) {
    return ["human", "manual", "operator", "ops"].includes(c.owner ?? c.mode);
  }
  function ended(c) {
    return ["opted_out", "closed", "rto", "resolved", "cancelled"].includes(
      c.status,
    );
  }
  function clearView() {
    ++authEpoch;
    ++refreshId;
    ++detailId;
    clearTimeout(searchTimer);
    pageSize = 100;
    queueLoaded = false;
    queueLoading(false);
    showFilters(false);
    for (const id of ["sync", "takeover", "reply-send"]) endProgress($(id));
    selected = null;
    active = null;
    rows = [];
    total = null;
    more = false;
    metrics({});
    renderList();
    blank();
    $("messages").replaceChildren();
    $("timeline").replaceChildren();
    $("case-awb").textContent = "";
    $("case-sub").textContent = "";
    $("case-pill").replaceChildren();
    for (const id of [
      "case-brand",
      "case-reason",
      "case-lang",
      "case-payment",
      "case-opened",
    ])
      $(id).textContent = "—";
    $("case-events-preview").replaceChildren();
    renderWriteState([]);
    for (const id of [
      "query",
      "status",
      "reason",
      "owner-filter",
      "language-filter",
    ])
      $(id).value = "";
    selectQueueView();
    $("reply").value = "";
    $("chat-link").removeAttribute("href");
    $("chat-link").hidden = true;
    $("updated").textContent = "Desk locked";
    $("lock-desk").hidden = true;
    banner($("notice"), "");
  }
  function authPrompt() {
    needsAuth = true;
    clearView();
    if (!$("auth").open) {
      if (typeof $("auth").showModal === "function") $("auth").showModal();
      else $("auth").setAttribute("open", "");
    }
    $("auth-key").focus();
  }
  function health(ok) {
    $("health").textContent = ok ? "Live desk" : "Disconnected";
    $("health-dot").className = "dot " + (ok ? "good" : "warn");
  }
  function error(e) {
    if (e.staleView) return;
    if (e.status === 401 || e.status === 403) {
      health(false);
      if (needsAuth || token)
        $("auth-error").textContent = "Token not accepted.";
      token = "";
      try {
        sessionStorage.removeItem("ndr-desk-access");
      } catch {}
      authPrompt();
      return;
    }
    banner($("notice"), e.message, true);
  }
  async function get(p, o = {}) {
    const epoch = authEpoch;
    try {
      const response = await api(p, { ...o, token });
      if (epoch === authEpoch) return response;
    } catch (err) {
      if (epoch === authEpoch) throw err;
    }
    throw Object.assign(new Error("Desk view no longer active."), {
      staleView: true,
    });
  }
  function metrics(m) {
    const fmt = new Intl.NumberFormat("en-IN");
    const n = (x, min = 0) =>
      x === null || x === undefined || !Number.isFinite(Number(x))
        ? "—"
        : fmt.format(Math.max(min, Number(x)));
    metric("m-contacted", m.contacted, n(m.contacted));
    metric("m-resolved", m.resolved, n(m.resolved));
    const pct =
      m.rescued_pct == null
        ? "—"
        : n(Math.round(Number(m.rescued_pct) * 10) / 10);
    metric("m-rescued", m.rescued_pct, pct === "—" ? pct : pct + "%");
    $("m-rescued-count").textContent =
      m.rescued == null
        ? ""
        : "· " + n(m.rescued) + " of " + n(m.contacted) + " contacted";
    const median =
      m.median_minutes == null
        ? "—"
        : n(Math.round(Number(m.median_minutes) * 10) / 10);
    metric("m-time", m.median_minutes, median === "—" ? median : median + "m");
  }
  function renderList() {
    const focusId =
      document.activeElement?.closest?.("button[data-id]")?.dataset.id;
    const frag = document.createDocumentFragment();
    $("queue-count").textContent = total ?? rows.length;
    $("more-wrap").hidden = !more;
    for (const c of rows) {
      const selectedRow = String(c.id) === String(selected);
      const b = node("button", null, "row" + (selectedRow ? " sel" : ""));
      b.type = "button";
      b.dataset.id = c.id;
      b.setAttribute("aria-current", selectedRow ? "true" : "false");
      const top = node("div", null, "row-top");
      const auxiliary = node("div", null, "row-aux");
      if (human(c)) auxiliary.append(node("span", "Desk owned", "row-owner"));
      if (c.language)
        auxiliary.append(node("span", label(c.language), "row-language"));
      top.append(node("strong", c.reason ? label(c.reason) : "Shipment exception"), pill(c.status));
      const mid = node("div", null, "row-mid");
      mid.append(
        node("span", [c.awb || "Shipment", c.brand].filter(Boolean).join(" · ")),
        node("time", time(c.updated_at || c.created_at)),
      );
      b.append(top, mid, auxiliary);
      frag.append(b);
    }
    if (!rows.length) {
      const e = node("div", null, "empty");
      e.append(
        node("strong", "No matching shipments"),
        node(
          "p",
          ["query", "status", "reason", "owner-filter", "language-filter"].some(
            (id) => $(id).value,
          )
            ? "Try another search or clear the filters."
            : "Sync shipments to bring open NDRs into the desk.",
        ),
      );
      frag.append(e);
    }
    $("queue-list").replaceChildren(frag);
    if (focusId) {
      const btn = Array.from($("queue-list").children).find(
        (b) => b.dataset.id === focusId,
      );
      btn?.focus({ preventScroll: true });
    }
  }
  const eventTitles = {
    "ndr.received": "Failed delivery reported",
    "message.agent": "Recovery agent message",
    "message.customer": "Customer message",
    "message.human": "Desk agent message",
    "consent.revoked": "Customer opted out",
    "consent.recovered": "Opt-out processing resumed",
    "outreach.reminder": "Reminder sent",
    "outreach.suppressed": "Outreach suppressed",
    "tms.intent": "TMS write staged",
    "tms.unconfirmed": "TMS write unconfirmed",
    "tms.applied": "TMS applied",
    "tms.pending_superseded": "TMS write superseded",
    "case.review_required": "Human review required",
    "case.escalated": "Case escalated",
    "ops.takeover": "Ops takeover",
    "ops.released": "Released by desk",
    "ops.tms_review_checked": "Transport status checked",
  };
  const actionLabels = {
    reattempt: "Delivery re-attempt",
    address: "Address update",
    payment_mode: "Switch to prepaid",
    rto: "Return to origin",
    opt_out: "Opt-out",
  };
  const reasonLabels = {
    no_reply: "No customer reply",
    policy: "Recovery policy handoff",
    tms_rejection: "Transport system rejected the request",
    existing_opt_out: "Customer already opted out",
    opt_out: "Customer opted out",
    consent_suppressed_or_superseded: "Earlier consent is no longer current",
    new_reply_during_uncertain_write:
      "New instruction arrived during an unconfirmed write",
    previous_slot_expired: "Previously confirmed slot expired",
    tms_replay_rejected_after_uncertain_attempt:
      "A replay was rejected after an unconfirmed attempt",
    tms_uncertain_retry_budget_exhausted: "Automatic retry limit reached",
  };
  function lookup(map, key) {
    return typeof key === "string" && Object.hasOwn(map, key) ? map[key] : "";
  }
  function safeCode(raw) {
    return typeof raw === "string" && /^[a-z][a-z0-9_.-]{0,47}$/i.test(raw)
      ? label(raw)
      : "";
  }
  function actionName(key) {
    return lookup(actionLabels, key);
  }
  function eventName(ev) {
    return ev.type || ev.event;
  }
  function eventInfo(ev, compact = false) {
    const li = node("li");
    const rawType = eventName(ev);
    const heading =
      lookup(eventTitles, rawType) || safeCode(rawType) || "Shipment event";
    li.append(
      node("strong", heading),
      node("time", time(ev.at || ev.created_at, true)),
    );
    const d = ev.detail && typeof ev.detail === "object" ? ev.detail : {};
    const action = actionName(d.action);
    const reason =
      lookup(reasonLabels, d.reason) ||
      (reasons.includes(d.reason) ? label(d.reason) : "");
    const attempt =
      Number.isInteger(d.attempt) && d.attempt >= 1 && d.attempt <= 100
        ? "Attempt " + d.attempt
        : "";
    const pieces = compact ? [action] : [action, reason, attempt];
    if (pieces.some(Boolean))
      li.append(node("small", pieces.filter(Boolean).join(" · ")));
    return li;
  }
  function renderWriteState(events) {
    let write = {
      state: "none",
      label: "No write recorded",
      detail: "A case outcome is not proof of delivery.",
    };
    for (const ev of events) {
      const name = eventName(ev);
      const action = actionName(ev.detail?.action);
      const detailName = action ? action + " · " : "";
      if (name === "tms.intent")
        write = {
          state: "pending",
          label: "Write staged",
          detail:
            detailName +
            "The transport system has not acknowledged this write.",
        };
      if (name === "tms.unconfirmed")
        write = {
          state: "unconfirmed",
          label: "Write unconfirmed",
          detail:
            detailName +
            "The change may already exist in TMS. Check before changing it again.",
        };
      if (name === "tms.applied")
        write = {
          state: "applied",
          label: "Write applied",
          detail:
            detailName +
            "Transport system acknowledged the write. This is not a delivery receipt.",
        };
      if (name === "tms.pending_superseded")
        write = {
          state: "superseded",
          label: "Earlier write superseded",
          detail:
            "The old instruction will not be retried. Check TMS if its earlier result was uncertain.",
        };
      if (name === "case.escalated" && ev.detail?.reason === "tms_rejection")
        write = {
          state: "rejected",
          label: "Write rejected",
          detail:
            "The transport system rejected the request. Desk review is needed.",
        };
      if (name === "case.review_required")
        write = {
          state: "review",
          label: "Human review required",
          detail:
            lookup(reasonLabels, ev.detail?.reason) ||
            "Check the current transport record before taking action.",
        };
    }
    $("write-state").dataset.state = write.state;
    $("write-state-label").textContent = write.label;
    $("write-state-detail").textContent = write.detail;
    reviewHeld = write.state === "review";
    return write;
  }
  function renderCase(c) {
    caseLoading(false, true);
    active = c;
    $("blank").hidden = true;
    $("case-pane").hidden = false;
    $("detail").setAttribute("aria-labelledby", "case-awb");
    $("case-awb").textContent = c.awb || "Shipment";
    $("case-sub").textContent = [c.brand, label(c.reason)]
      .filter(Boolean)
      .join(" · ");
    $("case-pill").replaceChildren(pill(c.status));
    const events = Array.isArray(c.timeline) ? c.timeline : [];
    const write = renderWriteState(events);
    const serious = ["review", "unconfirmed", "rejected"].includes(write.state);
    const alert = $("case-alert");
    alert.hidden = !serious;
    const alertText = serious ? write.label + ". " + write.detail : "";
    if (alert.textContent !== alertText) alert.textContent = alertText;
    alert.dataset.state = write.state;
    $("owner-text").textContent =
      c.status === "opted_out"
        ? "Outreach stopped"
        : ended(c)
          ? "Conversation closed"
          : human(c)
            ? "Desk agent has control"
            : c.status === "escalated"
              ? "Desk review needed"
              : "Recovery agent has control";
    $("takeover").hidden = ended(c);
    if (!progress.has($("takeover")))
      $("takeover").textContent = human(c)
        ? c.status === "escalated" ? "Release desk control" : "Return to agent"
        : "Take over";
    $("takeover").disabled = acting || (human(c) && reviewHeld);
    $("takeover").title =
      human(c) && reviewHeld
        ? "Review the uncertain transport update before releasing this case."
        : "";
    $("ops-composer").hidden = ended(c) || !human(c);
    $("case-brand").textContent = c.brand || "—";
    $("case-reason").textContent = c.reason ? label(c.reason) : "—";
    $("case-lang").textContent = c.language ? label(c.language) : "—";
    $("case-payment").textContent =
      c.payment_mode === "cod"
        ? "Cash on delivery"
        : c.payment_mode === "prepaid"
          ? "Prepaid mode"
          : safeCode(c.payment_mode) || "—";
    $("case-opened").textContent = time(c.created_at, true) || "—";
    renderMessages($("messages"), c.messages, "ops");
    const fr = document.createDocumentFragment();
    for (const ev of events) fr.append(eventInfo(ev));
    if (!fr.childNodes.length) fr.append(node("li", "No events recorded yet."));
    $("timeline").replaceChildren(fr);
    const latest = events
      .filter((ev) => !eventName(ev)?.startsWith?.("message."))
      .slice(-3)
      .reverse();
    $("case-events-preview").replaceChildren(
      ...(latest.length
        ? latest.map((ev) => eventInfo(ev, true))
        : [node("li", "No shipment events yet.")]),
    );
    const a = $("chat-link");
    a.hidden = true;
    a.removeAttribute("href");
    if (typeof c.customer_url === "string") {
      try {
        const link = new URL(c.customer_url, location.origin);
        if (
          link.origin === location.origin &&
          !link.hash &&
          !link.search &&
          /^\/chat\/[^/?#]+\/?$/.test(link.pathname)
        ) {
          a.href = link.href;
          a.hidden = false;
        }
      } catch {}
    }
    caseHandoff.finish($("case-pane"));
  }
  function clearReview() {
    ++reviewId;
    endProgress($("tms-review"));
    $("tms-review").disabled = false;
    $("tms-review-result").hidden = true;
    $("tms-review-result").replaceChildren();
  }
  function blank() {
    caseLoading(false);
    active = null;
    clearReview();
    $("case-pane").hidden = true;
    $("blank").hidden = false;
    $("detail").setAttribute("aria-labelledby", "detail-heading");
  }
  function tab(which, focus = false) {
    for (const name of ["chat", "events"]) {
      const on = name === which,
        b = $("tab-" + name);
      b.setAttribute("aria-selected", String(on));
      b.tabIndex = on ? 0 : -1;
      if (on && focus) b.focus();
    }
    $("chat-panel").hidden = which !== "chat";
    $("event-panel").hidden = which !== "events";
  }
  function selectQueueView() {
    const owner = $("owner-filter").value;
    const status = $("status").value;
    const view =
      owner === "human" && !status
        ? "desk"
        : owner === "" && status === "awaiting"
          ? "waiting"
          : owner === "" && status === "resolved"
            ? "resolved"
            : owner === "" && status === ""
              ? "all"
              : null;
    for (const b of document.querySelectorAll("[data-queue-view]"))
      b.setAttribute("aria-pressed", String(b.dataset.queueView === view));
  }
  async function loadDetail(id, scroll = false) {
    const seq = ++detailId;
    if (id == null) {
      blank();
      return;
    }
    const handoff = active?.id !== id;
    if (handoff) caseLoading(true);
    try {
      const data = await get("/api/ops/cases/" + key(id));
      if (seq !== detailId || selected !== id) return;
      renderCase(data);
      if (scroll && matchMedia("(max-width:670px)").matches) {
        $("detail").scrollIntoView({ block: "start" });
        $("detail").focus({ preventScroll: true });
      }
    } catch (e) {
      if (seq === detailId && !e.staleView) {
        if (handoff) blank();
        error(e);
      }
    }
  }
  async function refresh(notify = false) {
    const seq = ++refreshId;
    if (!queueLoaded) queueLoading(true);
    const qs = new URLSearchParams();
    selectQueueView();
    for (const [name, id] of [
      ["status", "status"],
      ["reason", "reason"],
      ["owner", "owner-filter"],
      ["language", "language-filter"],
      ["q", "query"],
    ])
      if ($(id).value.trim()) qs.set(name, $(id).value.trim());
    try {
      const fetchPage = (offset) => {
        const p = new URLSearchParams(qs);
        p.set("offset", String(offset));
        p.set("limit", String(Math.min(500, pageSize)));
        return get("/api/ops/cases?" + p);
      };
      const [l, m] = await Promise.all([fetchPage(0), get("/api/ops/metrics")]);
      let all = Array.isArray(l.cases) ? l.cases : [],
        hasMore = !!l.has_more,
        offset = all.length;
      while (
        all.length < pageSize &&
        hasMore &&
        all.length &&
        seq === refreshId
      ) {
        const n = await fetchPage(offset);
        if (!n.cases?.length) {
          hasMore = false;
          break;
        }
        offset += n.cases.length;
        const existing = new Set(all.map((c) => String(c.id)));
        const fresh = n.cases.filter((c) => !existing.has(String(c.id)));
        all = all.concat(fresh);
        hasMore = !!n.has_more;
      }
      if (seq !== refreshId) return;
      needsAuth = false;
      const firstQueue = !queueLoaded;
      queueLoaded = true;
      queueLoading(false, firstQueue);
      health(true);
      if ($("auth").open) $("auth").close();
      $("lock-desk").hidden = !token;
      metrics(m);
      rows = Array.isArray(all) ? all : [];
      more = hasMore;
      total = Number.isInteger(l.total) ? l.total : null;
      for (const c of rows)
        for (const [k, s] of [
          ["status", "status"],
          ["reason", "reason"],
        ]) {
          if (c[k] && !Array.from($(s).options).some((o) => o.value === c[k]))
            $(s).add(new Option(label(c[k]), c[k]));
        }
      const picked = rows.some((c) => String(c.id) === String(selected))
        ? selected
        : (rows[0]?.id ?? null);
      if (picked !== selected) {
        selected = picked;
        $("reply").value = "";
        tab("chat");
        blank();
      }
      renderList();
      if (firstQueue) queueHandoff.finish($("queue-list"));
      await loadDetail(selected);
      if (seq !== refreshId) return;
      $("updated").textContent =
        (total != null && rows.length < total
          ? "Showing " + rows.length + " of " + total + " · "
          : "") +
        "Updated " +
        time(Date.now()) +
        " IST";
      if (notify) banner($("notice"), "Desk refreshed.");
    } catch (e) {
      if (seq === refreshId) {
        queueLoading(false);
        health(false);
        error(e);
      }
    }
  }
  $("lock-desk").addEventListener("click", () => {
    ++refreshId;
    ++detailId;
    token = "";
    try {
      sessionStorage.removeItem("ndr-desk-access");
    } catch {}
    $("auth-error").textContent = "";
    $("health").textContent = "Desk locked";
    $("health-dot").className = "dot";
    authPrompt();
  });
  $("auth").addEventListener("cancel", (ev) => ev.preventDefault());
  $("auth-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    ++authEpoch;
    token = $("auth-key").value.trim();
    if (!token) return;
    try {
      sessionStorage.setItem("ndr-desk-access", token);
    } catch {}
    $("auth-key").value = "";
    $("auth-error").textContent = "";
    await refresh();
  });
  $("more-filters-trigger").addEventListener("click", () => {
    showFilters($("more-filters-panel").hidden);
  });
  $("more-filters").addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !$("more-filters-panel").hidden) {
      event.preventDefault();
      showFilters(false, true);
    }
  });
  document.addEventListener("pointerdown", (event) => {
    if (
      !$("more-filters-panel").hidden &&
      !$("more-filters").contains(event.target)
    )
      showFilters(false);
  });
  document.addEventListener("focusin", (event) => {
    if (
      !$("more-filters-panel").hidden &&
      !$("more-filters").contains(event.target)
    )
      showFilters(false);
  });
  $("filters").addEventListener("submit", (e) => {
    e.preventDefault();
    pageSize = 100;
    clearTimeout(searchTimer);
    refresh();
  });
  $("query").addEventListener("input", () => {
    pageSize = 100;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(refresh, 250);
  });
  for (const b of document.querySelectorAll("[data-queue-view]"))
    b.addEventListener("click", () => {
      const view = b.dataset.queueView;
      $("owner-filter").value = view === "desk" ? "human" : "";
      $("status").value =
        view === "waiting" ? "awaiting" : view === "resolved" ? "resolved" : "";
      pageSize = 100;
      refresh();
    });
  for (const id of ["status", "reason", "owner-filter", "language-filter"])
    $(id).addEventListener("change", () => {
      pageSize = 100;
      refresh();
    });
  $("load-more").addEventListener("click", async () => {
    pageSize += 100;
    $("load-more").disabled = true;
    try {
      await refresh();
    } finally {
      $("load-more").disabled = false;
    }
  });
  $("queue-list").addEventListener("click", (e) => {
    const row = e.target.closest("button[data-id]");
    if (!row) return;
    const match = rows.find((c) => String(c.id) === row.dataset.id);
    if (!match) return;
    selected = match.id;
    blank();
    $("reply").value = "";
    tab("chat");
    renderList();
    loadDetail(selected, true);
  });
  $("refresh").addEventListener("click", () => refresh(true));
  $("tab-chat").addEventListener("click", () => tab("chat"));
  $("tab-events").addEventListener("click", () => tab("events"));
  $("show-full-timeline").addEventListener("click", () => tab("events", true));
  $("tms-review").addEventListener("click", async () => {
    if (!active) return;
    const id = selected,
      seq = ++reviewId;
    const box = $("tms-review-result"),
      button = $("tms-review");
    const complete = beginProgress(button, "Checking…");
    box.hidden = false;
    box.textContent = "Checking the transport system…";
    try {
      const data = await get("/api/ops/cases/" + key(id) + "/tms-review");
      if (id !== selected || seq !== reviewId) return;
      const checked = node(
        "p",
        "Checked " + time(Date.now()) + " IST · read-only",
        "muted",
      );
      const rs = node("dl", null, "key-values");
      const slot = data.next_attempt || {};
      const validDate =
        typeof slot.date === "string" && /^\d{4}-\d{2}-\d{2}$/.test(slot.date);
      const values = [
        ["TMS reported status", safeCode(data.status)],
        [
          "Next attempt",
          validDate
            ? [slot.date, safeCode(slot.slot)].filter(Boolean).join(" · ")
            : "",
        ],
        ["Payment mode", safeCode(data.payment_mode)],
        [
          "TMS opt-out",
          typeof data.opted_out === "boolean"
            ? data.opted_out
              ? "Yes"
              : "No"
            : "",
        ],
        [
          "Write hold",
          data.review
            ? lookup(reasonLabels, data.review.reason) || "Review required"
            : "",
        ],
      ];
      for (const [term, value] of values)
        if (value) {
          const pair = node("div");
          pair.append(node("dt", term), node("dd", value));
          rs.append(pair);
        }
      const journal = node("ul", null, "review-journal");
      const journalStates = {
        started: "Unconfirmed",
        applied: "Acknowledged",
        rejected: "Rejected",
      };
      for (const item of Array.isArray(data.write_journal)
        ? data.write_journal
        : []) {
        const action = actionName(item.kind),
          status = lookup(journalStates, item.status);
        if (action && status)
          journal.append(node("li", action + " · " + status));
      }
      box.replaceChildren(checked, rs);
      if (journal.children.length)
        box.append(node("h4", "Write journal"), journal);
      const upstream = node("ul", null, "review-journal");
      const transportEvents = (
        Array.isArray(data.timeline) ? data.timeline : []
      )
        .filter((ev) => safeCode(ev.event) && time(ev.at))
        .sort((a, b) => new Date(b.at) - new Date(a.at))
        .slice(0, 3);
      for (const ev of transportEvents)
        upstream.append(
          node("li", safeCode(ev.event) + " · " + time(ev.at, true)),
        );
      if (upstream.children.length)
        box.append(node("h4", "Latest transport events"), upstream);
      if (
        !rs.children.length &&
        !journal.children.length &&
        !upstream.children.length
      )
        box.append(node("p", "No transport details returned."));
      if (data.review && human(active)) {
        reviewHeld = true;
        $("takeover").disabled = true;
        $("takeover").title =
          "Review the uncertain transport update before releasing this case.";
      }
    } catch (e) {
      if (id !== selected || seq !== reviewId || e.staleView) return;
      if (e.status === 401 || e.status === 403) error(e);
      else
        box.textContent =
          "Transport status could not be checked. This does not change the case.";
    } finally {
      complete();
    }
  });
  for (const id of ["tab-chat", "tab-events"])
    $(id).addEventListener("keydown", (e) => {
      if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) {
        e.preventDefault();
        tab(
          e.key === "Home"
            ? "chat"
            : e.key === "End"
              ? "events"
              : id === "tab-chat"
                ? "events"
                : "chat",
          true,
        );
      }
    });
  async function action(b, copy, fn) {
    if (acting) return;
    const epoch = authEpoch;
    acting = true;
    const complete = beginProgress(b, copy);
    try {
      await fn();
    } catch (e) {
      error(e);
    } finally {
      acting = false;
      complete();
      if (epoch === authEpoch) await refresh();
    }
  }
  $("sync").addEventListener("click", () =>
    action($("sync"), "Syncing…", async () => {
      banner($("notice"), "Syncing NDRs from the transport system…");
      const result = await get("/api/ops/sync", { method: "POST", body: {} });
      banner(
        $("notice"),
        result.queued || ["queued", "scheduled"].includes(result.status)
          ? "Shipment sync queued. The list updates automatically."
          : "Sync request accepted. The list updates automatically.",
      );
    }),
  );
  $("takeover").addEventListener("click", () => {
    if (!active || ended(active) || (human(active) && reviewHeld)) return;
    const id = selected,
      was = human(active),
      stillEscalated = active.status === "escalated";
    action($("takeover"), was ? "Releasing…" : "Taking over…", async () => {
      await get("/api/ops/cases/" + key(id) + "/takeover", {
        method: "POST",
        body: { active: !was },
      });
      banner(
        $("notice"),
        was
          ? stillEscalated
            ? "Desk control released. This escalation still needs desk review."
            : "Released from desk control. Check the case status for next steps."
          : "You now control this conversation.",
      );
    });
  });
  $("reply-form").addEventListener("submit", (e) => {
    e.preventDefault();
    if (!active || !human(active) || ended(active)) return;
    const t = $("reply").value.trim(),
      id = selected;
    if (!t) return;
    action($("reply-send"), "Sending…", async () => {
      await get("/api/ops/cases/" + key(id) + "/messages", {
        method: "POST",
        body: { text: t },
      });
      if (selected === id) $("reply").value = "";
      banner($("notice"), "Reply sent.");
    });
  });
  refresh();
  setInterval(() => {
    if (!document.hidden && !needsAuth && !acting) refresh();
  }, 12000);
})();
