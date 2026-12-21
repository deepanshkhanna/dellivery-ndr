"""Release fault tests for the generated app; no real network or shipment writes."""

import json
import sqlite3
from datetime import date
from time import monotonic, time
from urllib.parse import urlsplit

import pytest
from cryptography.fernet import Fernet

from app import create_app
from tms import RateLimit, TMSClient, TmsError


class Clock:
    def __init__(self, t=0.0):
        self.t = t
        self.sleeps = []

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.t += seconds


def make_client(transport, clock, *, limiter=None, key="fake-primary", **kwargs):
    return TMSClient(
        key,
        "https://release-fixture.invalid",
        transport=transport,
        limiter=limiter or RateLimit(clock.now, clock.sleep),
        sleep=clock.sleep,
        now=clock.now,
        jitter=lambda: 0,
        **kwargs,
    )


@pytest.mark.parametrize("first_result", [TimeoutError, 408, 502, "bad-json"])
def test_later_definitive_denial_cannot_disprove_earlier_ambiguous_write(first_result):
    clock = Clock()
    calls = []

    def transport(method, url, headers, body, timeout):
        calls.append((method, url, body, headers["Idempotency-Key"]))
        if len(calls) == 1:
            if first_result is TimeoutError:
                raise TimeoutError("synthetic response lost")
            if first_result == "bad-json":
                return 200, {}, b"{"
            return first_result, {}, b""
        # Authentication may be evaluated before the idempotency cache, e.g.
        # when a credential is disabled after the first request reached TMS.
        return 401, {}, b""

    client = make_client(transport, clock)
    with pytest.raises(TmsError) as caught:
        client.reattempt("fixture", "2027-01-05", "morning", "confirmed", "stable")
    assert caught.value.status == 401
    assert not caught.value.transient  # this attempt was definitely denied
    assert caught.value.outcome_unknown  # but an earlier write may have committed
    assert calls == [calls[0]] * 2
    assert clock.sleeps == [0.4]


@pytest.mark.parametrize("denial", [400, 401, 403, 404, 409, 422])
def test_definitive_first_write_denial_is_not_retried_or_marked_unknown(denial):
    clock = Clock()
    calls = []

    def transport(*args):
        calls.append(args)
        return denial, {}, b'{"raw":"synthetic-private-detail"}'

    with pytest.raises(TmsError) as caught:
        make_client(transport, clock).opt_out("fixture", "once")
    assert caught.value.status == denial
    assert not caught.value.transient and not caught.value.outcome_unknown
    assert len(calls) == 1 and not clock.sleeps
    assert "synthetic-private-detail" not in str(caught.value)


def test_budget_exhausted_during_before_attempt_preserves_prior_write_uncertainty():
    clock = Clock()
    guards = []
    sent = []

    def check_authorization():
        guards.append(clock.now())
        if len(guards) == 2:
            clock.t = 1.0  # local consent lookup uses the remaining budget

    def transport(method, url, headers, body, timeout):
        sent.append((timeout, headers["Idempotency-Key"]))
        raise TimeoutError("synthetic")

    client = make_client(transport, clock, before_attempt=check_authorization)
    client.limit_operation_until(1.0)
    with pytest.raises(TmsError) as caught:
        client.opt_out("fixture", "stable")
    assert caught.value.transient and caught.value.outcome_unknown
    assert sent == [(1.0, "stable")]
    assert guards == [0.0, 0.4]


def test_retry_after_applies_across_reserved_lanes_not_across_tenants():
    clock = Clock()
    limiter = RateLimit(clock.now, clock.sleep)
    calls = []

    def transport(method, url, headers, body, timeout):
        calls.append((clock.t, headers["Authorization"], method))
        if len(calls) == 25:  # the first foreground slot reaches actual throttling
            return 429, {"Retry-After": "63"}, b""
        return 200, {}, b"{}"

    background = make_client(transport, clock, limiter=limiter, background=True, budget=10)
    foreground = make_client(transport, clock, limiter=limiter, budget=10)
    another = make_client(transport, clock, limiter=limiter, key="fake-secondary", budget=10)
    for _ in range(24):
        background.get_shipment("fixture")
    with pytest.raises(TmsError) as exhausted_background:
        background.get_shipment("fixture")
    assert exhausted_background.value.status == 429
    with pytest.raises(TmsError) as throttled:
        foreground.opt_out("fixture", "stable")
    assert throttled.value.status == 429 and not throttled.value.outcome_unknown
    for lane in (foreground, background):
        with pytest.raises(TmsError):
            lane.get_shipment("fixture")
    assert len(calls) == 25
    another.get_shipment("fixture")
    assert calls[-1] == (0.0, "Bearer fake-secondary", "GET")
    assert not clock.sleeps
    clock.t = 62.0
    foreground.opt_out("fixture", "stable")
    assert clock.sleeps == [1.0]
    assert calls[-1] == (63.0, "Bearer fake-primary", "POST")


def test_app_holds_ambiguous_first_operation_when_later_denial_requires_readback(tmp_path):
    clock = Clock(monotonic())
    sent = []
    effect = {}
    awb = "FIXTURE-RELEASE-AMBIGUITY"
    tenant = "fixture-release-tenant"
    event = {
        "awb": awb,
        "ndr_id": "fixture-ndr",
        "reason_code": "CUSTOMER_NOT_REACHABLE",
        "brand": "Fixture brand",
        "customer": {"preferred_language": "en"},
        "address": {"city": "Fixture City"},
    }

    def transport(method, url, headers, body, timeout):
        path = urlsplit(url).path
        if method == "GET" and path == "/v1/ndr":
            return 200, {}, json.dumps({"data": [event], "next_page": None}).encode()
        if method == "GET" and path == "/v1/shipments/" + awb:
            data = {
                "opted_out": False,
                "status": "REATTEMPT_SCHEDULED" if effect else "NDR",
                "next_attempt": effect,
                "timeline": [{"event": "REATTEMPT_SCHEDULED", "at": "2027-01-04T00:00:00Z"}]
                if effect
                else [],
            }
            return 200, {}, json.dumps(data).encode()
        assert method == "POST" and path == "/v1/shipments/" + awb + "/reattempt"
        sent.append((headers["Idempotency-Key"], body))
        if len(sent) == 1:
            args = json.loads(body)
            effect.update(date=args["date"], slot=args["slot"])
            raise TimeoutError("synthetic response lost after effect")
        return 401, {}, b""

    def factory(key, base_url=None):
        return make_client(transport, clock, key=key, attempts=2)

    dbfile = tmp_path / "fixture.db"
    app = create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": dbfile,
            "DATA_ENCRYPTION_KEY": Fernet.generate_key(),
            "TMS_FACTORY": factory,
            "TMS_API_KEY": tenant,
            "OPS_TOKEN": "ops",
            "TODAY_IST": lambda: date(2027, 1, 4),
            "INTENT_MODEL_MODE": "off",
        }
    )
    assert app.extensions["dellivery"]["sync"]()["created"] == 1
    client = app.test_client()
    auth = {"Authorization": "Bearer ops"}
    case = client.get("/api/ops/cases", headers=auth).json["cases"][0]
    case_url = "/api/ops/cases/" + case["id"]
    detail = client.get(case_url, headers=auth).json
    url = detail["customer_url"].replace("/chat/", "/api/customer/") + "/messages"
    assert client.post(url, json={"text": "Deliver tomorrow evening"}).status_code == 200
    result = client.post(url, json={"text": "Yes"})
    assert result.status_code == 503 and "messages" not in result.json
    assert sent == [sent[0]] * 2
    assert effect == {"date": "2027-01-05", "slot": "evening"}
    app.extensions["dellivery"]["replay_due"](time() + 61)
    reviewed = client.get(case_url + "/tms-review", headers=auth).json
    assert reviewed["next_attempt"] == effect
    assert reviewed["write_journal"] == [{"kind": "reattempt", "status": "started"}]
    assert reviewed["review"]["reason"] == "tms_replay_rejected_after_uncertain_attempt"
    assert len(sent) == 2  # timer and desk readback never issue another POST
    with sqlite3.connect(dbfile) as con:
        assert con.execute("SELECT count(*) FROM pending").fetchone()[0] == 1
        assert con.execute("SELECT count(*) FROM retry_queue").fetchone()[0] == 0
        assert con.execute("SELECT count(*) FROM messages WHERE role='agent'").fetchone()[0] == 2
