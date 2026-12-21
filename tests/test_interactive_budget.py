"""Synthetic checks for type safety and shared end-to-end retry budgets."""

import unittest

from app import create_app
from tms import RateLimit, TMSClient, TmsError


class OperationBudgetTest(unittest.TestCase):
    def test_multiple_tms_calls_share_deadline(self):
        clock = [5.0]
        timeouts = []

        def transport(method, url, headers, body, timeout):
            timeouts.append(timeout)
            clock[0] += min(6.0, timeout)
            return 200, {}, b'{"ok":true}'

        client = TMSClient(
            "test-tenant", transport=transport, limiter=RateLimit(lambda: clock[0], lambda n: None)
        )
        client.limit_operation_until(13)
        client.get_shipment("fixture")
        client.get_shipment("fixture")
        with self.assertRaises(TmsError):
            client.get_shipment("fixture")
        assert timeouts == [8.0, 2.0]

    def test_latency_budget_does_not_override_lost_write_key(self):
        clock = [0.0]
        attempts = []

        def transport(method, url, headers, body, timeout):
            attempts.append((headers["Idempotency-Key"], body))
            if len(attempts) == 1:
                clock[0] = 3.9
                raise ConnectionResetError("synthetic")
            return 200, {}, b'{"ok":true}'

        def sleep(seconds):
            clock[0] += seconds

        client = TMSClient(
            "test-tenant",
            transport=transport,
            limiter=RateLimit(lambda: clock[0], sleep),
            sleep=sleep,
            jitter=lambda: 0,
        )
        client.limit_operation_until(4.0)
        with self.assertRaises(TmsError):
            client.opt_out("fixture", "stable-key")
        assert len(attempts) == 1
        client.limit_operation_until(10.0)
        assert client.opt_out("fixture", "stable-key")["ok"]
        assert attempts[0] == attempts[1]

    def test_reject_duplicate_json_instead_of_executing_last_value(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            app = create_app(
                {
                    "TESTING": True,
                    "ENABLE_EVAL_HOOKS": True,
                    "DATABASE_PATH": Path(tmp) / "fixture.db",
                }
            )
            with app.test_client() as client:
                result = client.post(
                    "/api/eval/conversations",
                    data='{"awb":"fixture-1","awb":"fixture-2","tms_api_key":"ignored"}',
                    content_type="application/json",
                )
                assert result.status_code == 400
                assert result.json == {"error": "Invalid JSON body."}
