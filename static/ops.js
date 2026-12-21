"use strict";
(() => {
  const { $, node, label, pill, time, renderMessages, banner, api } = Desk;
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
    searchTimer,
    pageSize = 100,
    more = false,
    total = null,
    acting = false,
    needsAuth = false;
  function key(v) {
    return encodeURIComponent(String(v));
  }
  function human(c) {
    return ["human", "manual", "operator", "ops"].includes(c.mode);
  }
  function ended(c) {
    return ["opted_out", "closed", "rto", "resolved", "cancelled"].includes(
      c.status,
    );
  }
  function clearView() {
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
    $("query").value = "";
    $("reply").value = "";
    $("chat-link").removeAttribute("href");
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
    if (e.status === 401 || e.status === 403) {
      health(false);
      if (needsAuth) $("auth-error").textContent = "Token not accepted.";
      authPrompt();
      return;
    }
    banner($("notice"), e.message, true);
  }
  function get(p, o = {}) {
    return api(p, { ...o, token });
  }
  function metrics(m) {
    const fmt = new Intl.NumberFormat("en-IN");
    const n = (x, min = 0) =>
      x === null || x === undefined || !Number.isFinite(Number(x))
        ? "—"
        : fmt.format(Math.max(min, Number(x)));
    $("m-contacted").textContent = n(m.contacted);
    $("m-resolved").textContent = n(m.resolved);
    $("m-rescued").textContent =
      m.rescued_pct == null
        ? "—"
        : n(Math.round(Number(m.rescued_pct) * 10) / 10) + "%";
    $("m-rescued-count").textContent =
      m.rescued == null
        ? ""
        : "· " + n(m.rescued) + " of " + n(m.contacted) + " contacted";
    $("m-time").textContent =
      m.median_minutes == null
        ? "—"
        : n(Math.round(Number(m.median_minutes) * 10) / 10) + "m";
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
      top.append(node("strong", c.awb || "Shipment"), pill(c.status));
      const mid = node("div", null, "row-mid");
      mid.append(
        node("span", [c.brand, label(c.reason)].filter(Boolean).join(" · ")),
        node("time", time(c.updated_at || c.created_at)),
      );
      b.append(top, mid);
      frag.append(b);
    }
    if (!rows.length) {
      const e = node("div", null, "empty");
      e.append(
        node("strong", "No matching shipments"),
        node(
          "p",
          $("query").value || $("status").value || $("reason").value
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
  function renderCase(c) {
    active = c;
    $("blank").hidden = true;
    $("case-pane").hidden = false;
    $("detail").setAttribute("aria-labelledby", "case-awb");
    $("case-awb").textContent = c.awb || "Shipment";
    $("case-sub").textContent = [c.brand, label(c.reason)]
      .filter(Boolean)
      .join(" · ");
    $("case-pill").replaceChildren(pill(c.status));
    $("owner-text").textContent = ended(c)
      ? "Conversation closed"
      : human(c)
        ? "Desk agent has control"
        : "Recovery agent has control";
    $("takeover").hidden = ended(c);
    $("takeover").textContent = human(c) ? "Return to agent" : "Take over";
    $("takeover").disabled = acting;
    $("ops-composer").hidden = ended(c) || !human(c);
    $("case-lang").textContent = label(c.language);
    renderMessages($("messages"), c.messages, "ops");
    const fr = document.createDocumentFragment();
    for (const ev of c.timeline || []) {
      const li = node("li");
      li.append(
        node("strong", label(ev.type || ev.event)),
        node("time", time(ev.at || ev.created_at, true)),
      );
      const details =
        typeof ev.detail === "string"
          ? ev.detail
          : ev.detail && typeof ev.detail === "object"
            ? ["action", "reason", "attempt"]
                .filter(
                  (k) => ev.detail[k] !== null && ev.detail[k] !== undefined,
                )
                .map((k) => label(k) + ": " + label(ev.detail[k]))
                .join(" · ")
            : "";
      if (details) li.append(node("small", details));
      fr.append(li);
    }
    if (!fr.childNodes.length) fr.append(node("li", "No events recorded yet."));
    $("timeline").replaceChildren(fr);
    const a = $("chat-link");
    a.hidden = true;
    a.removeAttribute("href");
    if (typeof c.customer_url === "string") {
      try {
        const link = new URL(c.customer_url, location.origin);
        if (
          link.origin === location.origin &&
          /^\/chat\/[^/?#]+\/?$/.test(link.pathname)
        ) {
          a.href = link.href;
          a.hidden = false;
        }
      } catch {}
    }
  }
  function blank() {
    active = null;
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
  async function loadDetail(id, scroll = false) {
    const seq = ++detailId;
    if (id == null) {
      blank();
      return;
    }
    try {
      const data = await get("/api/ops/cases/" + key(id));
      if (seq !== detailId || selected !== id) return;
      renderCase(data);
      if (scroll && matchMedia("(max-width:670px)").matches) {
        $("detail").scrollIntoView({ block: "start" });
        $("detail").focus({ preventScroll: true });
      }
    } catch (e) {
      if (seq === detailId) {
        blank();
        error(e);
      }
    }
  }
  async function refresh(notify = false) {
    const seq = ++refreshId;
    const qs = new URLSearchParams();
    for (const [name, id] of [
      ["status", "status"],
      ["reason", "reason"],
      ["q", "query"],
    ])
      if ($(id).value.trim()) qs.set(name, $(id).value.trim());
    try {
      const fetchPage = (offset) => {
        const p = new URLSearchParams(qs);
        p.set("offset", String(offset));
        p.set("limit", "100");
        return get("/api/ops/cases?" + p);
      };
      const [l, m] = await Promise.all([fetchPage(0), get("/api/ops/metrics")]);
      let all = l.cases || [],
        hasMore = !!l.has_more;
      while (
        all.length < pageSize &&
        hasMore &&
        all.length &&
        seq === refreshId
      ) {
        const n = await fetchPage(all.length);
        if (!n.cases?.length) break;
        const existing = new Set(all.map((c) => String(c.id)));
        const fresh = n.cases.filter((c) => !existing.has(String(c.id)));
        if (!fresh.length) break;
        all = all.concat(fresh);
        hasMore = !!n.has_more;
      }
      if (seq !== refreshId) return;
      needsAuth = false;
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
    token = $("auth-key").value.trim();
    if (!token) return;
    try {
      sessionStorage.setItem("ndr-desk-access", token);
    } catch {}
    $("auth-key").value = "";
    $("auth-error").textContent = "";
    await refresh();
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
  for (const id of ["status", "reason"])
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
  async function action(b, fn) {
    if (acting) return;
    acting = true;
    b.disabled = true;
    try {
      await fn();
    } catch (e) {
      error(e);
    } finally {
      acting = false;
      b.disabled = false;
      await refresh();
    }
  }
  $("sync").addEventListener("click", () =>
    action($("sync"), async () => {
      banner($("notice"), "Syncing NDRs from the transport system…");
      const result = await get("/api/ops/sync", { method: "POST", body: {} });
      banner(
        $("notice"),
        result.queued || result.status === "queued"
          ? "Shipment sync queued. The list updates automatically."
          : "Sync request accepted. The list updates automatically.",
      );
    }),
  );
  $("takeover").addEventListener("click", () => {
    if (!active) return;
    const id = selected,
      was = human(active);
    action($("takeover"), async () => {
      await get("/api/ops/cases/" + key(id) + "/takeover", {
        method: "POST",
        body: { active: !was },
      });
      banner(
        $("notice"),
        was
          ? "Control returned to the recovery agent."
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
    action($("reply-send"), async () => {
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
