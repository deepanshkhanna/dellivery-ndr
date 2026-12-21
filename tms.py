"""Dellivery TMS adapter. The caller owns a durable idempotency key per business action."""

import email.utils
import hashlib
import http.client
import json
import os
import random
import re
import threading
import time
from collections import deque
from urllib import error, parse, request

SANDBOX = "https://d2fx6o52qv8n2b.cloudfront.net"


class TmsError(RuntimeError):
    """Deliberately omit URLs, payloads, raw messages and credentials."""

    def __init__(
        self, status=None, *, transient=False, outcome_unknown=False, reason="request failed"
    ):
        self.status = self.status_code = status
        self.transient = transient
        self.outcome_unknown = outcome_unknown
        super().__init__(f"TMS {reason}" + (f" ({status})" if status else ""))


class RateLimit:
    """Rolling window shared by threads/clients. Deploy one app worker per tenant."""

    def __init__(self, clock=time.monotonic, sleep=time.sleep):
        self.clock, self.sleep = clock, sleep
        self.lock = threading.Lock()
        self.state = {}

    def acquire(self, scope, *, deadline=None, background=False):
        while True:
            with self.lock:
                t = self.clock()
                if len(self.state) > 1024:
                    self.state = {
                        k: v
                        for k, v in self.state.items()
                        if v[1] > t or (v[0] and v[0][-1] + 60 > t)
                    }
                q, block = self.state.setdefault(scope, [deque(), 0])
                while q and q[0] + 60 <= t:
                    q.popleft()
                cap = 24 if background else 30
                wait = max(block - t, q[len(q) - cap] + 60 - t if len(q) >= cap else 0)
                if deadline is not None and t + max(0, wait) >= deadline:
                    raise TmsError(429, transient=True, reason="rate limit wait exceeds budget")
                if wait <= 0:
                    q.append(t)
                    return
            self.sleep(wait)

    def defer(self, scope, seconds):
        with self.lock:
            row = self.state.setdefault(scope, [deque(), 0])
            row[1] = max(row[1], self.clock() + seconds)


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_POOL = RateLimit()


def _http(method, url, headers, body, timeout):
    r = request.Request(url, data=body, method=method, headers=headers)
    try:
        with request.build_opener(_NoRedirect()).open(r, timeout=timeout) as resp:
            return resp.status, resp.headers, resp.read()
    except error.HTTPError as exc:
        try:
            return exc.code, exc.headers, b""
        finally:
            exc.close()


def _retry_after(value, now):
    try:
        n = int(value)
        return max(0.0, float(n))
    except (ValueError, TypeError, OverflowError):
        try:
            ts = email.utils.parsedate_to_datetime(value)
            return max(0.0, ts.timestamp() - now())
        except (TypeError, ValueError, OverflowError, OSError, AttributeError):
            return 0.0


class TMSClient:
    def __init__(
        self,
        api_key,
        base_url=None,
        *,
        transport=_http,
        limiter=None,
        sleep=time.sleep,
        now=time.time,
        jitter=random.random,
        attempts=5,
        timeout=12,
        budget=75,
        background=False,
        before_attempt=None,
    ):
        if not isinstance(api_key, str) or not api_key.strip() or any(c in api_key for c in "\r\n"):
            raise TmsError(401, reason="credential missing or invalid")
        self.base_url = (base_url or os.environ.get("TMS_BASE_URL") or SANDBOX).rstrip("/")
        self._key = api_key
        self._scope = hashlib.sha256((self.base_url + "\0" + api_key).encode()).digest()
        self._transport, self._limit = transport, limiter or _POOL
        self._sleep, self._now, self._jitter = sleep, now, jitter
        self._attempts, self._timeout = max(1, attempts), timeout
        self._budget, self.background = float(budget), bool(background)
        self.before_attempt = before_attempt
        self._operation_deadline = None

    def limit_operation_until(self, deadline):
        """Use an absolute deadline on the rate limiter's monotonic clock."""
        self._operation_deadline = float(deadline)

    def _call(self, path, payload=None, key=None):
        h = {"Authorization": "Bearer " + self._key, "Accept": "application/json"}
        body, method = None, "GET"
        if payload is not None:
            if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9:.@_/-]{1,200}", key):
                raise TmsError(reason="valid idempotency key required")
            h.update({"Content-Type": "application/json", "Idempotency-Key": key})
            body, method = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode(), "POST"
        deadline = self._limit.clock() + self._budget
        if self._operation_deadline is not None:
            deadline = min(deadline, self._operation_deadline)
        outcome_unknown = False
        for i in range(self._attempts):
            try:
                self._limit.acquire(self._scope, deadline=deadline, background=self.background)
                guard = self.before_attempt
                if guard is not None:
                    # Guard failure must not trigger another attempt.
                    guard()
            except TmsError as exc:
                exc.outcome_unknown = exc.outcome_unknown or outcome_unknown
                raise
            remaining = deadline - self._limit.clock()
            if remaining <= 0:
                raise TmsError(
                    transient=True,
                    outcome_unknown=outcome_unknown,
                    reason="request budget exhausted",
                )
            status, headers = None, {}
            try:
                status, headers, data = self._transport(
                    method, self.base_url + path, h.copy(), body, min(self._timeout, remaining)
                )
                if 200 <= status < 300:
                    obj = json.loads(data) if data else {}
                    if isinstance(obj, dict):
                        return obj
                    raise ValueError("not an object")
                if status not in (408, 425, 429) and not 500 <= status < 600:
                    # A denial of this attempt does not prove an earlier
                    # dispatched request didn't already commit.
                    raise TmsError(status, outcome_unknown=outcome_unknown)
                if method == "POST" and (status == 408 or 500 <= status < 600):
                    outcome_unknown = True
            except TmsError as exc:
                exc.outcome_unknown = exc.outcome_unknown or outcome_unknown
                raise
            except (OSError, http.client.HTTPException, UnicodeError, ValueError):
                # Connection lost after commit or truncated JSON: same body and key next time.
                status, headers = None, {}
                outcome_unknown = outcome_unknown or method == "POST"
            retry = _retry_after(
                headers.get("Retry-After") or headers.get("retry-after"), self._now
            )
            backoff = min(8.0, 0.4 * 2**i) * (1 + 0.25 * self._jitter())
            if status == 429:
                self._limit.defer(self._scope, max(retry, backoff))
            delay = max(backoff, retry)
            if i + 1 == self._attempts or self._limit.clock() + delay >= deadline:
                raise TmsError(status, transient=True, outcome_unknown=outcome_unknown)
            self._sleep(delay)
        raise AssertionError("unreachable")

    @staticmethod
    def _part(s):
        if not isinstance(s, str) or not s or s in (".", ".."):
            raise TmsError(reason="invalid resource ID")
        return parse.quote(s, safe="")

    def get_ndr(self, awb):
        p = self._call("/v1/ndr?" + parse.urlencode({"awb": awb}))
        rows = p.get("data")
        if not isinstance(rows, list):
            raise TmsError(reason="invalid NDR response")
        return next((x for x in rows if isinstance(x, dict) and x.get("awb") == awb), None)

    def list_ndr(self, status="open"):
        if status not in {"open", "closed"}:
            raise ValueError("NDR status must be open or closed")
        page = 1
        while True:
            p = self._call(
                "/v1/ndr?" + parse.urlencode({"status": status, "page": page, "per_page": 50})
            )
            rows = p.get("data")
            if not isinstance(rows, list) or "next_page" not in p:
                raise TmsError(reason="invalid NDR response")
            for row in rows:
                if not isinstance(row, dict):
                    raise TmsError(reason="invalid NDR event")
                yield row
            nxt = p["next_page"]
            if nxt is None:
                return
            if type(nxt) is not int or nxt <= page:
                raise TmsError(reason="invalid pagination cursor")
            page = nxt

    def get_shipment(self, awb):
        return self._call("/v1/shipments/" + self._part(awb))

    def _write(self, awb, action, payload, key):
        return self._call("/v1/shipments/" + self._part(awb) + "/" + action, payload, key)

    def reattempt(self, awb, date, slot, note, key):
        return self._write(awb, "reattempt", {"date": date, "slot": slot, "note": note}, key)

    def address(self, awb, line1, landmark, city, pincode, key):
        return self._write(
            awb, "address", dict(line1=line1, landmark=landmark, city=city, pincode=pincode), key
        )

    def payment_mode(self, awb, key):
        return self._write(awb, "payment-mode", {"mode": "prepaid"}, key)

    def rto(self, awb, reason, key):
        return self._write(awb, "rto", {"reason": reason}, key)

    def opt_out(self, awb, key):
        return self._write(awb, "opt-out", {}, key)

    def pincode(self, pincode):
        if not isinstance(pincode, str) or not re.fullmatch(r"[1-9][0-9]{5}", pincode):
            return {"valid": False, "serviceable": False}
        return self._call("/v1/pincodes/" + pincode)
