// Same-origin wire adapter. The UI owns drafts, focus, polling and explicit retry.
export class ApiError extends Error {
  constructor(status, message, uncertainWrite = false, carrierUnconfirmed = false) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.uncertainWrite = uncertainWrite;
    this.carrierUnconfirmed = carrierUnconfirmed;
  }
}

const carrierPending = "TMS couldn't confirm the operation; please retry.";
const knownErrors = new Map([
  ["Configure TMS_API_KEY before syncing.", "The server needs a sandbox key before it can sync."],
  ["Take over an open case first.", "Take over the open case before sending a reply."],
  ["Customer opted out.", "This customer opted out. No further outreach is permitted."],
  ["Case has closed.", "This case has closed. Refresh its details."],
  ["Resolve the uncertain TMS action manually before returning the case.", "This case needs desk review before it can be released."],
  ["Refund and discount messages are not permitted in this pilot.", "Refund and discount messages are not permitted in this pilot."],
  [carrierPending, "The carrier update is unconfirmed. Check the latest state before retrying."],
]);

const statusCopy = new Map([
  [400, "The request could not be accepted. Check your input."],
  [401, "Desk access was not accepted."],
  [403, "Access was not accepted."],
  [404, "This resource is unavailable."],
  [409, "The case state changed. Refresh its details."],
  [429, "Too many requests. Wait before trying again."],
]);

function segment(value) {
  // Both identifiers are server-issued URL-safe opaque values, never whole URLs.
  if (typeof value !== "string" || !/^[A-Za-z0-9_-]+$/.test(value)) {
    throw new TypeError("A valid case identifier or customer link token is required.");
  }
  return value;
}

function messageBody(text) {
  if (typeof text !== "string" || !text.trim() || Array.from(text).length > 1500) {
    throw new TypeError("Enter a message of 1–1,500 characters.");
  }
  return { text };
}

const listKeys = new Set(["status", "reason", "language", "owner", "q", "limit", "offset"]);
function query(filters) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (!listKeys.has(key)) throw new TypeError("Unsupported ledger filter.");
    if (value === undefined || value === null || value === "") continue;
    if (key === "limit" || key === "offset") {
      if (!Number.isInteger(value) || value < (key === "limit" ? 1 : 0)) {
        throw new TypeError("Invalid pagination value.");
      }
    } else if (typeof value !== "string") {
      throw new TypeError("Invalid ledger filter.");
    }
    params.set(key, String(value));
  }
  const encoded = params.toString();
  return encoded ? "?" + encoded : "";
}

export function createDeskApi({ getOpsToken = () => "", fetchImpl = globalThis.fetch } = {}) {
  if (typeof fetchImpl !== "function" || typeof getOpsToken !== "function") {
    throw new TypeError("A fetch function and token getter are required.");
  }
  const prefix = globalThis.location?.pathname?.startsWith("/demo/") ? "/demo" : "";
  async function request(path, ops, body, signal, accepts) {
    const writing = body !== undefined;
    const headers = { Accept: "application/json" };
    if (writing) headers["Content-Type"] = "application/json";
    if (ops) {
      const token = getOpsToken();
      if (token) {
        if (typeof token !== "string" || /[\r\n]/.test(token)) throw new TypeError("Invalid desk access token.");
        headers.Authorization = "Bearer " + token;
      }
    }
    let response;
    try {
      response = await fetchImpl(prefix + path, {
        method: writing ? "POST" : "GET", headers, body: writing ? JSON.stringify(body) : undefined,
        mode: "same-origin", credentials: "same-origin", referrerPolicy: "no-referrer",
        cache: "no-store", redirect: "error", signal,
      });
    } catch {
      if (!writing && signal?.aborted) throw new DOMException("Read cancelled.", "AbortError");
      throw new ApiError(0, writing ? "No response was received. Check the latest state before retrying." : "The desk could not be reached.", writing);
    }
    let value;
    try {
      value = await response.json();
    } catch {
      if (!writing && signal?.aborted) throw new DOMException("Read cancelled.", "AbortError");
    }
    if (!response.ok) {
      const unknown = writing && (response.status >= 500 || response.status === 408);
      // A lost HTTP response is not evidence that the carrier rejected a write.
      const carrierRetry = writing && !ops && response.status === 503 && value?.error === carrierPending;
      throw new ApiError(response.status, knownErrors.get(value?.error) ?? statusCopy.get(response.status) ??
        (unknown ? "The request could not be confirmed. Check the latest state before retrying." : "The service did not return the requested data."), unknown, carrierRetry);
    }
    if (!value || typeof value !== "object" || Array.isArray(value) || !accepts(value)) {
      throw new ApiError(response.status, "The server returned an unreadable response.", writing);
    }
    return value;
  }

  const op = (suffix, signal, accepts) => request("/api/ops/" + suffix, true, undefined, signal, accepts);
  const opWrite = (suffix, body, accepts) => request("/api/ops/" + suffix, true, body, undefined, accepts);
  const messages = value => Array.isArray(value.messages) && value.messages.every(m => m && typeof m.text === "string");
  const oneCase = value => value != null && typeof value.id === "string" && typeof value.status === "string" && typeof value.owner === "string";
  const casePath = (id) => "cases/" + segment(id);
  const customerPath = (token) => "/api/customer/" + segment(token);

  return Object.freeze({
    listCases: (filters = {}, { signal } = {}) => op("cases" + query(filters), signal, v => Array.isArray(v.cases) && v.cases.every(oneCase) && Number.isInteger(v.total) && typeof v.has_more === "boolean"),
    getCase: (id, { signal } = {}) => op(casePath(id), signal, v => oneCase(v) && v.id === id && messages(v) && Array.isArray(v.timeline)),
    getMetrics: ({ signal } = {}) => op("metrics", signal, v => ["contacted", "resolved", "rescued", "rescued_pct"].every(k => Number.isFinite(v[k])) && (v.median_minutes === null || Number.isFinite(v.median_minutes))),
    reviewCase: (id, { signal } = {}) => op(casePath(id) + "/tms-review", signal, v => Array.isArray(v.timeline) && Array.isArray(v.write_journal)),
    sync: () => opWrite("sync", {}, v => v.status === "scheduled"),
    takeover(id, active) {
      if (typeof active !== "boolean") throw new TypeError("Takeover requires an explicit boolean.");
      return opWrite(casePath(id) + "/takeover", { active }, v => oneCase(v) && v.id === id);
    },
    sendOperator: (id, text) => opWrite(casePath(id) + "/messages", messageBody(text), messages),
    getCustomer: (token, { signal } = {}) => request(customerPath(token), false, undefined, signal, v => typeof v.status === "string" && messages(v)),
    sendCustomer: (token, text) => request(customerPath(token) + "/messages", false, messageBody(text), undefined, messages),
  });
}
