// Summarize one complete synthetic visitor session. This module does not fetch or write.
const labels = new Map([
  ["CUSTOMER_NOT_REACHABLE", "Customer unreachable"], ["ADDRESS_ISSUE", "Address issue"],
  ["CUSTOMER_REFUSED", "Delivery refused"], ["FUTURE_DELIVERY_REQUESTED", "Later delivery requested"],
  ["COD_NOT_READY", "Cash not ready"],
]);
const states = new Map([
  ["open", "Open"], ["awaiting", "Awaiting reply"], ["awaiting_payment", "Awaiting payment"],
  ["escalated", "Desk review"], ["resolved", "Resolved"], ["opted_out", "Opted out"],
  ["rto", "Return to origin"], ["cancelled", "Cancelled"], ["closed", "Closed"],
]);

export function summarizeSession(page, offset, filters) {
  if (offset !== 0 || Object.values(filters).some(Boolean) ||
      !page || page.has_more !== false || !Array.isArray(page.cases) ||
      !Number.isSafeInteger(page.total) || page.total !== page.cases.length) return null;
  const ids = new Set(), groups = new Map();
  let recorded = 0;
  for (const c of page.cases) {
    if (!c || typeof c.id !== "string" || !/^[A-Za-z0-9_-]+$/.test(c.id) || ids.has(c.id)) return null;
    ids.add(c.id);
    const reason = labels.get(c.reason) ?? "Other reason";
    const state = states.get(c.status) ?? "Other state";
    if (!groups.has(reason)) groups.set(reason, {reason, counts:new Map(), cases:[]});
    const group = groups.get(reason);
    group.counts.set(state, (group.counts.get(state) ?? 0) + 1);
    group.cases.push({id:c.id, awb:c.awb || "Shipment", state});
    // Historical fact across cases, not a current disposition or a count of deliveries.
    if (c.rescued === true) recorded++;
  }
  return {total:ids.size, recorded, groups:[...groups.values()].sort((a,b) =>
    b.cases.length - a.cases.length || a.reason.localeCompare(b.reason, "en"))};
}

export function bindWorklist(root, openCase) {
  const doc = root.ownerDocument, body = root.querySelector(".mix-groups");
  const note = root.querySelector(".mix-note"), headline = root.querySelector(".mix-size");
  let previous;
  const el = (tag, text) => {const element=doc.createElement(tag); element.textContent=text; return element;};
  return function update(page, offset, filters) {
    const mix = summarizeSession(page, offset, filters);
    // Never leave a prior complete worklist on screen after filtering, pagination or failure.
    if (!mix) {
      previous=undefined; root.hidden=true; root.open=false; body.replaceChildren();
      note.textContent=""; headline.textContent=""; return;
    }
    const key=JSON.stringify([mix.recorded,mix.groups.map(g=>[g.reason,g.cases])]);
    if (previous===key) return;
    previous=key;
    const expanded=new Set(Array.from(body.querySelectorAll("details[open]"), e=>e.dataset.reason));
    const focusKey=doc.activeElement?.dataset?.mixKey;
    headline.textContent=mix.total+" "+(mix.total===1?"case":"cases");
    note.textContent=mix.total
      ? "Only this visitor’s synthetic session. "+mix.recorded+" of "+mix.total+" cases have a recorded recovery action. This is not a count of parcels delivered."
      : "No fictional cases in this session.";
    const fragment=doc.createDocumentFragment();
    for (const group of mix.groups) {
      const details=doc.createElement("details"), summary=doc.createElement("summary");
      details.dataset.reason=group.reason; details.open=expanded.has(group.reason);
      summary.dataset.mixKey="reason:"+group.reason;
      summary.append(el("strong",group.reason+" ("+group.cases.length+")"));
      const counts=el("span",[...group.counts].sort(([a],[b])=>a.localeCompare(b,"en"))
        .map(([label,n])=>label+": "+n).join(" · "));
      counts.className="mix-counts"; summary.append(counts); details.append(summary);
      const list=doc.createElement("ul");
      for (const c of group.cases) {
        const item=doc.createElement("li"), button=el("button",c.awb+" · "+c.state);
        button.type="button"; button.className="ds-button ds-button--quiet";
        button.dataset.mixKey="case:"+c.id;
        button.setAttribute("aria-label","Open "+c.awb+": "+group.reason+", "+c.state);
        button.addEventListener("click",()=>openCase(c.id)); item.append(button); list.append(item);
      }
      details.append(list); fragment.append(details);
    }
    body.replaceChildren(fragment); root.hidden=false;
    if (focusKey) {
      const target=Array.from(body.querySelectorAll("[data-mix-key]")).find(e=>e.dataset.mixKey===focusKey);
      (target ?? root.querySelector("summary")).focus({preventScroll:true});
    }
  };
}
