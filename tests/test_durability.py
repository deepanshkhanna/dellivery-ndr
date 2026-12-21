"""Generated-backend durability tests; synthetic transport and no network."""

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier, Event, Lock
from time import time
from urllib.parse import urlsplit

import pytest
from cryptography.fernet import Fernet

from app import create_app
from tms import TMSClient, TmsError

TENANT = "fixture-tenant-durability"
EVAL = "/api/eval/conversations"
OPS = {"Authorization": "Bearer fixture-durability-ops"}
DAY = date(2027, 1, 4)


def ndr(awb, suffix="1", attempt=1, phone="9876543210"):
    return {
        "awb": awb,
        "ndr_id": awb + "-ndr-" + suffix,
        "attempt_no": attempt,
        "reason_code": "CUSTOMER_NOT_REACHABLE",
        "brand": "Fixture brand",
        "customer": {"preferred_language": "en", "phone": phone},
        "address": {"city": "Fixture City"},
    }


class StubTMS:
    def __init__(self, events):
        self.feed = list(events)
        self.by_awb = {row["awb"]: row for row in events}
        self.fail_after = None
        self.needs_retry = set()
        self.calls = []
        self.effects = {}
        self.gate = Lock()

    def factory(self, key, base_url=None):
        assert key == TENANT
        return self

    def list_ndr(self):
        for i, event in enumerate(self.feed):
            if i == self.fail_after:
                raise TmsError(transient=True)
            yield event

    def get_ndr(self, awb):
        return self.by_awb.get(awb)

    def get_shipment(self, awb):
        return {"opted_out": False}

    def reattempt(self, awb, date, slot, note, key):
        with self.gate:
            self.calls.append(("reattempt", awb, key))
            if awb in self.needs_retry:
                self.needs_retry.remove(awb)
                raise TmsError(transient=True)
            self.effects.setdefault(key, {"awb": awb, "date": date, "slot": slot})

    def opt_out(self, awb, key):
        with self.gate:
            self.calls.append(("opt_out", awb, key))
            self.effects.setdefault(key, {"awb": awb, "opted_out": True})


def config(tmp_path, factory):
    return {
        "TESTING": True,
        "DATABASE_PATH": tmp_path / "fixture.sqlite3",
        "DATA_ENCRYPTION_KEY": Fernet.generate_key(),
        "TMS_FACTORY": factory,
        "TMS_API_KEY": TENANT,
        "OPS_TOKEN": "fixture-durability-ops",
        "TODAY_IST": lambda: DAY,
        "ENABLE_EVAL_HOOKS": True,
        "ENABLE_POLLING": False,
        "INTENT_MODEL_MODE": "off",
    }


def kickoff(http, awb):
    response = http.post(EVAL, json={"awb": awb, "tms_api_key": TENANT})
    assert response.status_code == 200
    return response.json["conversation_id"]


def reply(http, ident, text, status=200):
    response = http.post(f"{EVAL}/{ident}/messages", json={"text": text})
    assert response.status_code == status
    return response.json


def db_scalar(app, query, bind=()):
    with sqlite3.connect(app.config["DATABASE_PATH"]) as con:
        return con.execute(query, bind).fetchone()[0]


def test_partial_ndr_poll_reordered_duplicate_and_next_ndr_for_same_awb(tmp_path):
    a, b, later_a = ndr("FIXTURE-A"), ndr("FIXTURE-B"), ndr("FIXTURE-A", "2", attempt=2)
    tms = StubTMS([a, b, later_a])
    app = create_app(config(tmp_path, tms.factory))
    tms.fail_after = 2
    with pytest.raises(TmsError):
        app.extensions["dellivery"]["sync"]()
    assert db_scalar(app, "SELECT count(*) FROM cases") == 2
    # Next poll can return recent events first, old pages and exact duplicates.
    tms.fail_after = None
    tms.feed = [later_a, b, a, later_a, b, a]
    assert app.extensions["dellivery"]["sync"]()["created"] == 1
    tms.feed = list(reversed(tms.feed))
    assert app.extensions["dellivery"]["sync"]()["created"] == 0
    ops = app.test_client().get("/api/ops/cases", headers=OPS)
    assert ops.status_code == 200
    assert ops.json["total"] == 3
    assert {r["awb"] for r in ops.json["cases"]} == {"FIXTURE-A", "FIXTURE-B"}
    with sqlite3.connect(app.config["DATABASE_PATH"]) as con:
        assert con.execute(
            "SELECT awb,count(*) FROM cases GROUP BY awb ORDER BY awb"
        ).fetchall() == [("FIXTURE-A", 2), ("FIXTURE-B", 1)]
        assert con.execute("SELECT count(*) FROM messages WHERE role='agent'").fetchone()[0] == 3
        assert (
            con.execute("SELECT count(*) FROM events WHERE type='ndr.received'").fetchone()[0] == 3
        )
    assert not tms.effects


def test_timeout_after_acceptance_recovers_via_worker_without_customer_retry(tmp_path):
    event = ndr("FIXTURE-TIMEOUT")
    attempts = []
    effects = {}

    def transport(method, url, headers, body, timeout):
        path = urlsplit(url).path
        if path == "/v1/ndr":
            return 200, {}, json.dumps({"data": [event]}).encode()
        if path == "/v1/shipments/" + event["awb"]:
            return 200, {}, b'{"opted_out":false}'
        assert method == "POST" and path.endswith("/reattempt")
        key = headers["Idempotency-Key"]
        attempts.append((key, bytes(body)))
        if key not in effects:
            effects[key] = json.loads(body)
            raise TimeoutError("synthetic timeout after accepting the write")
        return 200, {}, b"{}"

    def factory(key, base_url=None):
        return TMSClient(key, "https://fixture.invalid", transport=transport, attempts=1)

    cfg = config(tmp_path, factory)
    app = create_app(cfg)
    http = app.test_client()
    ident = kickoff(http, event["awb"])
    assert reply(http, ident, "Deliver tomorrow evening")["messages"]
    assert "messages" not in reply(http, ident, "Yes", 503)
    assert len(effects) == len(attempts) == 1
    assert (
        db_scalar(app, "SELECT count(*) FROM messages WHERE id=? AND role='agent'", (ident,)) == 2
    )
    after_restart = create_app(cfg)
    after_restart.extensions["dellivery"]["replay_due"](time() + 31)
    assert len(effects) == 1 and attempts == [attempts[0]] * 2
    assert list(effects.values())[0]["date"] == "2027-01-05"
    assert list(effects.values())[0]["slot"] == "evening"
    assert db_scalar(after_restart, "SELECT count(*) FROM events WHERE type='tms.applied'") == 1
    assert (
        db_scalar(
            after_restart, "SELECT count(*) FROM messages WHERE id=? AND role='agent'", (ident,)
        )
        == 3
    )
    assert reply(after_restart.test_client(), ident, "Yes")["messages"] == []


def test_retry_worker_drains_recoverable_backlog_in_bounded_sweeps(tmp_path):
    batch = [ndr(f"FIXTURE-QUEUE-{i}") for i in range(9)]
    tms = StubTMS(batch)
    tms.needs_retry = {row["awb"] for row in batch}
    app = create_app(config(tmp_path, tms.factory))
    http = app.test_client()
    for row in batch:
        ident = kickoff(http, row["awb"])
        assert reply(http, ident, "Deliver tomorrow evening")["messages"]
        reply(http, ident, "Yes", 503)
    assert db_scalar(app, "SELECT count(*) FROM retry_queue") == 9
    assert len(tms.calls) == 9 and not tms.effects
    now = time() + 31
    for step, expected in enumerate([4, 8, 9, 9]):
        app.extensions["dellivery"]["replay_due"](now + step)
        assert len(tms.effects) == expected
        assert db_scalar(app, "SELECT count(*) FROM retry_queue") == 9 - expected
    assert len(tms.calls) == 18
    keys_per_awb = {}
    for kind, awb, key in tms.calls:
        assert kind == "reattempt"
        assert keys_per_awb.setdefault(awb, key) == key


def test_simultaneous_stop_on_two_shipments_one_contact_has_one_tms_effect(tmp_path):
    tms = StubTMS(
        [ndr("FIXTURE-STOP-A", phone="+91 98765 43210"), ndr("FIXTURE-STOP-B", phone="9876543210")]
    )
    app = create_app(config(tmp_path, tms.factory))
    http = app.test_client()
    ids = [kickoff(http, awb) for awb in tms.by_awb]
    together = Barrier(2, timeout=5)

    def worker(ident):
        together.wait()
        return reply(app.test_client(), ident, "STOP")["messages"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, ident) for ident in ids]
        assert sorted(len(f.result(timeout=6)) for f in futures) == [0, 1]
    assert len(tms.calls) == len(tms.effects) == 1
    assert tms.calls[0][0] == "opt_out"
    assert db_scalar(app, "SELECT count(*) FROM consent_requests WHERE acknowledged=1") == 1
    assert db_scalar(app, "SELECT count(*) FROM events WHERE type='consent.revoked'") == 1
    app.extensions["dellivery"]["timers"](time() + 86400)
    assert db_scalar(app, "SELECT count(*) FROM events WHERE type='outreach.reminder'") == 0
    for ident in ids:
        assert reply(http, ident, "Hello")["messages"] == []


def test_health_and_ops_reads_progress_during_blocked_tms_call(tmp_path):
    started, release = Event(), Event()

    class BlockedTMS(StubTMS):
        def reattempt(self, awb, date, slot, note, key):
            started.set()
            assert release.wait(8)
            return super().reattempt(awb, date, slot, note, key)

    event = ndr("FIXTURE-BENIGN-LOAD")
    tms = BlockedTMS([event])
    app = create_app(config(tmp_path, tms.factory))
    app.extensions["dellivery"]["sync"]()
    http = app.test_client()
    ident = kickoff(http, event["awb"])
    reply(http, ident, "Deliver tomorrow evening")

    def read_routes(_):
        client = app.test_client()
        health = client.get("/health")
        ops = client.get("/api/ops/cases", headers=OPS)
        return health.status_code, health.json, ops.status_code, ops.json["total"]

    with ThreadPoolExecutor(max_workers=5) as pool:
        request = pool.submit(lambda: reply(app.test_client(), ident, "Yes"))
        try:
            assert started.wait(5)
            probes = [pool.submit(read_routes, i) for i in range(12)]
            assert [f.result(timeout=5) for f in probes] == [(200, {"status": "ok"}, 200, 1)] * 12
            assert not request.done()
        finally:
            release.set()
        assert request.result(timeout=5)["messages"]
    assert len(tms.calls) == len(tms.effects) == 1
