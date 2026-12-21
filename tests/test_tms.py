"""Deterministic contract tests, including commit-before-disconnect."""

import json
import unittest
from email.utils import formatdate
from urllib.parse import parse_qs, urlsplit

from tms import RateLimit, TMSClient, TmsError


class FakeTime:
    def __init__(self):
        self.t = 100.0
        self.sleeps = []

    def now(self):
        return self.t

    def sleep(self, n):
        self.sleeps.append(n)
        self.t += n


def client(transport, clock=None, limiter=None, key="tenant-example", **opts):
    clock = clock or FakeTime()
    return TMSClient(
        key,
        "https://test.invalid",
        transport=transport,
        limiter=limiter or RateLimit(clock.now, clock.sleep),
        sleep=clock.sleep,
        now=clock.now,
        jitter=lambda: 0,
        **opts,
    )


def replies(*sequence):
    calls = iter(sequence)
    return lambda *args: next(calls)


class ClientTest(unittest.TestCase):
    def test_committed_write_with_lost_response_is_not_duplicated(self):
        seen, history, attempts = {}, [], []

        def transport(method, url, headers, body, timeout):
            k = headers["Idempotency-Key"]
            attempts.append((method, url, k, body))
            if k not in seen:
                seen[k] = {"ok": True}
                history.append(json.loads(body))
                raise ConnectionResetError("response lost")
            return 200, {}, json.dumps(seen[k]).encode()

        c = client(transport)
        args = ("synthetic-awb", "2027-01-05", "morning", "customer confirmed", "decision-unique-1")
        self.assertEqual(c.reattempt(*args), {"ok": True})
        # Restart app and replay durable outbox with persisted key and body.
        self.assertEqual(client(transport).reattempt(*args), {"ok": True})
        self.assertEqual(len(history), 1)
        self.assertEqual(attempts, [attempts[0]] * 3)

    def test_truncated_success_reuses_key(self):
        calls = []

        def transport(method, url, headers, body, timeout):
            calls.append(headers["Idempotency-Key"])
            return (200, {}, b"{") if len(calls) == 1 else (200, {}, b'{"ok":true}')

        self.assertTrue(client(transport).opt_out("a", "optout-1")["ok"])
        self.assertEqual(calls, ["optout-1", "optout-1"])

    def test_lost_success_retry_checks_updated_authorization(self):
        t = FakeTime()
        sent, checked_at = [], []
        authorized = True
        denied = TmsError(reason="action no longer authorized")

        def guard():
            checked_at.append(t.now())
            if not authorized:
                raise denied

        def transport(method, url, headers, body, timeout):
            nonlocal authorized
            sent.append((headers["Idempotency-Key"], json.loads(body)))
            # The first request applied; the caller loses its acknowledgement.
            # Consent then changes before another transport attempt is admitted.
            authorized = False
            raise ConnectionResetError("response lost after commit")

        c = client(transport, t, before_attempt=guard)
        with self.assertRaises(TmsError) as caught:
            c.reattempt("synthetic-awb", "2027-01-05", "morning", "confirmed", "decision-1")
        self.assertIs(caught.exception, denied)
        self.assertEqual(checked_at, [100.0, 100.4])
        self.assertEqual(len(sent), 1)

    def test_new_authorization_check_runs_after_waiting_for_quota(self):
        t = FakeTime()
        lim = RateLimit(t.now, t.sleep)
        calls = []

        def transport(*args):
            calls.append(args)
            return 200, {}, b"{}"

        a = client(transport, t, lim)
        for _ in range(30):
            a.get_shipment("synthetic-awb")

        def guard():
            self.assertEqual(t.now(), 160.0)
            raise TmsError(reason="action no longer authorized")

        a.before_attempt = guard
        with self.assertRaisesRegex(TmsError, "action no longer authorized"):
            a.reattempt("synthetic-awb", "2027-01-05", "morning", "confirmed", "decision-2")
        self.assertEqual(len(calls), 30)

    def test_429_then_503_honor_retry_after_seconds_and_http_date(self):
        t = FakeTime()
        date = formatdate(t.now() + 13, usegmt=True)
        c = client(
            replies(
                (429, {"Retry-After": "7"}, b""),
                (503, {"Retry-After": date}, b""),
                (200, {}, b'{"awb":"a"}'),
            ),
            t,
        )
        self.assertEqual(c.get_shipment("a"), {"awb": "a"})
        self.assertEqual(t.sleeps, [7, 6])

    def test_per_key_limit_crosses_clients_but_not_tenants(self):
        t = FakeTime()
        lim = RateLimit(t.now, t.sleep)

        def transport(*_args):
            return 200, {}, b"{}"

        a, b = (client(transport, t, lim) for _ in range(2))
        for _ in range(15):
            a.get_shipment("a")
            b.get_shipment("b")
        client(transport, t, lim, key="different").get_shipment("c")
        self.assertEqual(t.sleeps, [])
        a.get_shipment("a")
        self.assertEqual(t.sleeps, [60.0])

    def test_retry_after_defers_other_clients(self):
        t = FakeTime()
        lim = RateLimit(t.now, t.sleep)
        with self.assertRaises(TmsError):
            client(replies((429, {"Retry-After": "65"}, b"")), t, lim, attempts=1).get_shipment("a")
        client(replies((200, {}, b"{}")), t, lim).get_shipment("b")
        self.assertEqual(t.sleeps, [65.0])

    def test_filtered_awb_and_pagination(self):
        paths = []

        def transport(method, url, *args):
            query = parse_qs(urlsplit(url).query)
            paths.append(query)
            page = int(query.get("page", [1])[0])
            result = {
                "data": [{"awb": "a/b"}] if page == 1 else [{"awb": "x"}],
                "next_page": 2 if page == 1 else None,
            }
            return 200, {}, json.dumps(result).encode()

        c = client(transport)
        self.assertEqual(c.get_ndr("a/b")["awb"], "a/b")
        self.assertIsNone(c.get_ndr("no-match"))
        self.assertEqual([i["awb"] for i in c.list_ndr("closed")], ["a/b", "x"])
        self.assertEqual(paths[0], {"awb": ["a/b"]})
        self.assertEqual(paths[-1], {"status": ["closed"], "page": ["2"], "per_page": ["50"]})

    def test_wrong_cursor_is_rejected(self):
        c = client(replies((200, {}, b'{"data":[],"next_page":1}')))
        with self.assertRaises(TmsError):
            list(c.list_ndr())

    def test_write_endpoints_and_payloads(self):
        records = []

        def transport(method, url, headers, body, timeout):
            records.append(
                (
                    method,
                    urlsplit(url).path,
                    headers.get("Idempotency-Key"),
                    json.loads(body) if body else None,
                )
            )
            return 200, {}, b"{}"

        c = client(transport)
        c.address("a/b", "example", "park", "City", "560001", "k1")
        c.payment_mode("a/b", "k2")
        c.rto("a/b", "refused", "k3")
        c.opt_out("a/b", "k4")
        c.pincode("560001")
        self.assertEqual(
            records[0],
            (
                "POST",
                "/v1/shipments/a%2Fb/address",
                "k1",
                {"line1": "example", "landmark": "park", "city": "City", "pincode": "560001"},
            ),
        )
        self.assertEqual(
            records[1][1:], ("/v1/shipments/a%2Fb/payment-mode", "k2", {"mode": "prepaid"})
        )
        self.assertEqual(records[2][3], {"reason": "refused"})
        self.assertEqual(records[3][3], {})
        self.assertEqual(records[4], ("GET", "/v1/pincodes/560001", None, None))
        self.assertEqual(c.pincode("oops"), {"valid": False, "serviceable": False})

    def test_error_sanitization_and_permanent_failure_not_retried(self):
        c = client(replies((422, {}, b'{"message":"secret: fake-person"}')))
        with self.assertRaises(TmsError) as ctx:
            c.rto("a", "private reason", "k")
        self.assertEqual(ctx.exception.status, 422)
        self.assertFalse(ctx.exception.transient)
        self.assertNotIn("private", str(ctx.exception))
        self.assertNotIn("fake-person", repr(ctx.exception))

    def test_bounded_retries_and_missing_write_key(self):
        c = client(replies((500, {}, b""), (502, {}, b"")), attempts=2)
        with self.assertRaises(TmsError) as err:
            c.get_shipment("a")
        self.assertTrue(err.exception.transient)
        self.assertEqual(err.exception.status, 502)
        with self.assertRaises(TmsError):
            c.opt_out("a", None)


class BudgetTest(unittest.TestCase):
    def test_polling_leaves_quota_for_interactive_calls(self):
        t = FakeTime()
        limit = RateLimit(t.now, t.sleep)

        def transport(*_args):
            return 200, {}, b"{}"

        poll = client(transport, t, limit, background=True, budget=10)
        interactive = client(transport, t, limit, budget=10)
        for _ in range(24):
            poll.get_shipment("awb")
        with self.assertRaises(TmsError):
            poll.get_shipment("awb")
        for _ in range(6):
            interactive.get_shipment("awb")
        with self.assertRaises(TmsError):
            interactive.get_shipment("awb")
        self.assertEqual(t.sleeps, [])

    def test_extreme_retry_after_is_not_an_extreme_request_time(self):
        t = FakeTime()
        c = client(replies((429, {"Retry-After": "1800"}, b"")), t, budget=50)
        with self.assertRaises(TmsError) as result:
            c.get_shipment("awb")
        self.assertTrue(result.exception.transient)
        self.assertEqual(t.sleeps, [])
