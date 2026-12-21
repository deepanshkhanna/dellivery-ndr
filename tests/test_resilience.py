"""Deterministic multi-request fault tests through the Flask API; no external calls."""

import json
import sqlite3
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import date
from threading import Event, Lock

import pytest
from cryptography.fernet import Fernet
from flask import request

from app import create_app
from tms import TmsError

EVAL = "/api/eval/conversations"
OPS = {"Authorization": "Bearer operator-fixture-token"}
TENANT = "fixture-tenant-A"
OTHER_TENANT = "fixture-tenant-B"
AWB = "FIXTURE-ONE"
AWB2 = "FIXTURE-TWO"


def shipping_event(awb=AWB, *, phone="+91 98765 43210", reason="CUSTOMER_NOT_REACHABLE"):
    return {
        "awb": awb,
        "ndr_id": "NDR-" + awb,
        "brand": "Fixture brand",
        "reason_code": reason,
        "customer": {"preferred_language": "en", "phone": phone},
        "address": {"city": "Fixture City", "line1": "Fixture initial address"},
    }


class InMemoryTms:
    """Single synthetic backend sharing idempotency results across its clients."""

    def __init__(self):
        self.today = date(2027, 1, 4)
        self.events = {(TENANT, AWB): shipping_event()}
        self.calls = []
        self.applied = {}
        self.state = defaultdict(dict)
        self.phase = None
        self.pins = []
        self.pin_failure_once = False
        self.pin_result = {"110020": True, "110021": False}
        self.block_request = False
        self.request_arrived = Event()
        self.finish_request = Event()
        self.lock = Lock()

    def factory(self, key, base_url=None):
        return TmsBinding(self, key)

    def write(self, tenant, awb, kind, key, payload):
        with self.lock:
            self.calls.append((tenant, awb, kind, key, deepcopy(payload)))
            if (tenant, key) in self.applied:
                return deepcopy(self.state[(tenant, awb)])
            fault, self.phase = self.phase, None
        if self.block_request:
            self.request_arrived.set()
            if not self.finish_request.wait(5):
                raise AssertionError("fixture did not release first TMS write")
        if fault == "before-commit":
            raise TmsError(502, transient=True)
        with self.lock:
            s = self.state[(tenant, awb)]
            self.applied[(tenant, key)] = (awb, kind, deepcopy(payload))
            if kind == "reattempt":
                s.update(
                    status="REATTEMPT_SCHEDULED",
                    next_attempt={
                        "date": payload["date"],
                        "slot": payload["slot"],
                    },
                )
            elif kind == "opt_out":
                s["opted_out"] = True
            elif kind == "address":
                s["address"] = deepcopy(payload)
            s.setdefault("timeline", []).append(
                {
                    "event": {
                        "reattempt": "REATTEMPT_SCHEDULED",
                        "address": "ADDRESS_UPDATED",
                        "opt_out": "OPTED_OUT",
                    }[kind],
                    "at": "2027-01-04T08:00:00Z",
                    "detail": "Synthetic event",
                }
            )
            result = deepcopy(s)
        if fault == "after-commit":
            raise TmsError(502, transient=True)
        return result


class TmsBinding:
    def __init__(self, backend, tenant):
        self.backend, self.tenant = backend, tenant

    def get_ndr(self, awb):
        return self.backend.events.get((self.tenant, awb))

    def list_ndr(self, status="open"):
        return (
            event for (tenant, _), event in self.backend.events.items() if tenant == self.tenant
        )

    def get_shipment(self, awb):
        s = self.backend.state[(self.tenant, awb)]
        return {
            "awb": awb,
            "opted_out": False,
            "next_attempt": None,
            "status": "NDR",
            "timeline": [],
            **deepcopy(s),
        }

    def pincode(self, pin):
        self.backend.pins.append(pin)
        if self.backend.pin_failure_once:
            self.backend.pin_failure_once = False
            raise TmsError(502, transient=True)
        return {"valid": True, "serviceable": self.backend.pin_result[pin]}

    def reattempt(self, awb, date, slot, note, key):
        return self.backend.write(
            self.tenant, awb, "reattempt", key, {"date": date, "slot": slot, "note": note}
        )

    def opt_out(self, awb, key):
        return self.backend.write(self.tenant, awb, "opt_out", key, {})

    def address(self, awb, line1, landmark, city, pincode, key):
        return self.backend.write(
            self.tenant,
            awb,
            "address",
            key,
            dict(line1=line1, landmark=landmark, city=city, pincode=pincode),
        )


@pytest.fixture
def env(tmp_path):
    tms = InMemoryTms()
    app = create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": tmp_path / "resilience.sqlite3",
            "DATA_ENCRYPTION_KEY": Fernet.generate_key(),
            "OPS_TOKEN": "operator-fixture-token",
            "TMS_API_KEY": TENANT,
            "TMS_FACTORY": tms.factory,
            "ENABLE_EVAL_HOOKS": True,
            "TODAY_IST": lambda: tms.today,
        }
    )
    return app, tms


def kickoff(client, awb=AWB, tenant=TENANT):
    response = client.post(EVAL, json={"awb": awb, "tms_api_key": tenant})
    assert response.status_code == 200
    return response.get_json()


def endpoint(kickoff_body):
    return f"{EVAL}/{kickoff_body['conversation_id']}/messages"


def send(client, path, text, status=200, headers=None):
    response = client.post(path, json={"text": text}, headers=headers)
    assert response.status_code == status
    data = response.get_json()
    if status == 200:
        assert set(data) == {"messages"}
        assert all(set(m) == {"text"} for m in data["messages"])
    return data


def visible_rows(app, ident):
    with sqlite3.connect(app.config["DATABASE_PATH"]) as con:
        return {
            "case": con.execute("SELECT owner,status FROM cases WHERE id=?", (ident,)).fetchone(),
            "events": dict(
                con.execute("SELECT type,count(*) FROM events WHERE id=? GROUP BY type", (ident,))
            ),
            "message_count": con.execute(
                "SELECT count(*) FROM messages WHERE id=?", (ident,)
            ).fetchone()[0],
        }


def test_same_confirmation_from_two_concurrent_requests_writes_once(env):
    app, tms = env
    second_in_app = Event()

    @app.before_request
    def observe_parallel_entry():
        if request.headers.get("X-Fixture-Concurrency") == "second":
            second_in_app.set()

    client = app.test_client()
    conversation = kickoff(client)
    path = endpoint(conversation)
    assert send(client, path, "Can you come tomorrow morning?")["messages"]
    tms.block_request = True

    def confirm(which):
        return send(
            app.test_client(), path, "Yes, correct", headers={"X-Fixture-Concurrency": which}
        )["messages"]

    with ThreadPoolExecutor(max_workers=2) as executor:
        future1 = executor.submit(confirm, "first")
        try:
            assert tms.request_arrived.wait(5)
            future2 = executor.submit(confirm, "second")
            assert second_in_app.wait(5), "second request did not reach the server"
        finally:
            tms.finish_request.set()
        results = [future1.result(timeout=5), future2.result(timeout=5)]
    assert sorted(map(len, results)) == [0, 1]
    assert len(tms.applied) == len(tms.calls) == 1
    assert visible_rows(app, conversation["conversation_id"])["events"]["tms.applied"] == 1


def test_clarification_during_uncertain_after_commit_queues_human_review(env):
    app, tms = env
    client = app.test_client()
    convo = kickoff(client)
    path = endpoint(convo)
    send(client, path, "Can you come tomorrow morning?")
    tms.phase = "after-commit"
    send(client, path, "Yes", 503)
    assert len(tms.applied) == 1
    send(client, path, "Wait. I meant a different day, not that slot.")
    saved = visible_rows(app, convo["conversation_id"])
    assert saved["case"][0] == "human"
    assert saved["events"].get("case.review_required", 0) == 1
    assert saved["events"].get("message.customer", 0) == 3
    app.extensions["dellivery"]["replay_due"](10**11)
    assert len(tms.applied) == 1  # effect exists, but never two schedules
    assert tms.state[(TENANT, AWB)]["next_attempt"]["slot"] == "morning"


def test_retraction_during_uncertain_before_commit_does_not_replay_old_consent(env):
    app, tms = env
    client = app.test_client()
    convo = kickoff(client)
    path = endpoint(convo)
    send(client, path, "Can you come tomorrow morning?")
    tms.phase = "before-commit"
    send(client, path, "Yes", 503)
    assert not tms.applied
    send(client, path, "Do not schedule that delivery. I selected the wrong day.")
    assert visible_rows(app, convo["conversation_id"])["case"][0] == "human"
    app.extensions["dellivery"]["replay_due"](10**11)
    assert not tms.applied, "a stale confirmation was applied after the customer withdrew it"


def test_stop_suppresses_same_customer_on_second_awb_but_not_another_tenant(env):
    app, tms = env
    tms.events[(TENANT, AWB2)] = shipping_event(AWB2, phone="9876543210")
    tms.events[(TENANT, "FIXTURE-THREE")] = shipping_event("FIXTURE-THREE")
    tms.events[(TENANT, "DIFFERENT-CUSTOMER")] = shipping_event(
        "DIFFERENT-CUSTOMER", phone="9876543211"
    )
    tms.events[(OTHER_TENANT, AWB)] = shipping_event(AWB)
    client = app.test_client()
    first = kickoff(client)
    second = kickoff(client, AWB2)
    assert first["messages"] and second["messages"]
    assert send(client, endpoint(first), "STOP")["messages"]
    assert send(client, endpoint(first), "STOP")["messages"] == []
    assert send(client, endpoint(second), "Hello, is anyone available?")["messages"] == []
    assert kickoff(client, "FIXTURE-THREE")["messages"] == []
    assert kickoff(client, "DIFFERENT-CUSTOMER")["messages"]
    assert kickoff(client, AWB, OTHER_TENANT)["messages"]
    app.extensions["dellivery"]["timers"](10**11)
    second_state = visible_rows(app, second["conversation_id"])
    assert "outreach.reminder" not in second_state["events"]
    assert [c[2] for c in tms.calls] == ["opt_out"]


def test_stop_discards_other_awb_unsent_pending_business_write(env):
    app, tms = env
    tms.events[(TENANT, AWB2)] = shipping_event(AWB2, phone="9876543210")
    client = app.test_client()
    first = kickoff(client)
    second = kickoff(client, AWB2)
    send(client, endpoint(second), "Can you come tomorrow morning?")
    tms.phase = "before-commit"
    send(client, endpoint(second), "Yes", 503)
    assert not tms.applied
    send(client, endpoint(first), "STOP")
    app.extensions["dellivery"]["replay_due"](10**11)
    assert send(client, endpoint(second), "Yes")["messages"] == []
    assert [action for _, action, _ in tms.applied.values()] == ["opt_out"]


def test_transient_pincode_failure_is_not_a_negative_serviceability_result(env):
    app, tms = env
    tms.events[(TENANT, AWB)] = shipping_event(reason="ADDRESS_ISSUE")
    client = app.test_client()
    path = endpoint(kickoff(client))
    tms.pin_failure_once = True
    text = "New address: Flat 5, Lake Road, near Clock Tower, PIN 110021"
    assert "messages" not in send(client, path, text, 503)
    assert not tms.applied
    negative = send(client, path, text)["messages"][0]["text"]
    assert "can’t deliver" in negative or "can't deliver" in negative
    positive = send(client, path, "110020")["messages"][0]["text"]
    assert "110020" in positive and "Clock Tower" in positive
    assert not tms.applied
    send(client, path, "Yes")
    assert tms.pins == ["110021", "110021", "110020"]
    assert [p["pincode"] for _, action, p in tms.applied.values() if action == "address"] == [
        "110020"
    ]


def test_sunday_and_midnight_expiry_cant_be_confirmed(env):
    app, tms = env
    client = app.test_client()
    tms.today = date(2027, 1, 9)  # Saturday in IST
    path = endpoint(kickoff(client))
    rejected = send(client, path, "Can you come tomorrow morning?")["messages"][0]["text"]
    assert "isn’t available" in rejected or "isn't available" in rejected
    valid = send(client, path, "Can you come today morning?")["messages"][0]["text"]
    assert "2027-01-09" in valid
    tms.today = date(2027, 1, 10)  # confirm after crossing midnight
    late = send(client, path, "Yes")["messages"][0]["text"]
    assert "isn’t available" in late or "isn't available" in late
    assert tms.calls == []


def test_retry_from_previous_ist_day_cannot_apply_expired_slot(env):
    app, tms = env
    client = app.test_client()
    convo = kickoff(client)
    path = endpoint(convo)
    send(client, path, "Can you come today morning?")
    tms.phase = "before-commit"
    send(client, path, "Yes", 503)
    tms.today = date(2027, 1, 5)
    app.extensions["dellivery"]["replay_due"](10**11)
    assert not tms.applied
    assert visible_rows(app, convo["conversation_id"])["case"][0] == "human"


def test_ops_can_read_authorized_transcript_but_not_pii_in_timeline_or_logs(env, caplog):
    app, tms = env
    tms.events[(TENANT, AWB)] = shipping_event(reason="ADDRESS_ISSUE")
    app.extensions["dellivery"]["sync"]()
    client = app.test_client()
    case = client.get("/api/ops/cases", headers=OPS).get_json()["cases"][0]
    ops_case = f"/api/ops/cases/{case['id']}"
    assert client.get(ops_case).status_code == 401
    authorized = client.get(ops_case, headers=OPS).get_json()
    path = authorized["customer_url"].replace("/chat/", "/api/customer/") + "/messages"
    private_bits = (
        "Flat 5, Lake Road",
        "Clock Tower",
        "110020",
        "+91 98765 43210",
        "fixture.user@example.invalid",
        TENANT,
    )
    send(client, path, "New address: Flat 5, Lake Road, near Clock Tower, PIN 110020")
    send(client, path, "Yes")
    send(client, path, "My number is +91 98765 43210 and email fixture.user@example.invalid")
    finished = client.get(ops_case, headers=OPS).get_json()
    assert "tms.applied" in {item["type"] for item in finished["timeline"]}
    assert "Flat 5, Lake Road" in json.dumps(finished["messages"])
    visible = json.dumps(finished["timeline"]) + caplog.text
    with sqlite3.connect(app.config["DATABASE_PATH"]) as con:
        visible += repr(con.execute("SELECT visible,body FROM messages").fetchall())
        visible += repr(con.execute("SELECT secret,state FROM cases").fetchall())
    assert all(private not in visible for private in private_bits)


def test_tms_review_uses_read_only_sanitized_shipment_and_uncertain_journal(env):
    app, tms = env
    app.extensions["dellivery"]["sync"]()
    client = app.test_client()
    case = client.get("/api/ops/cases", headers=OPS).get_json()["cases"][0]
    ops_case = f"/api/ops/cases/{case['id']}"
    authorized = client.get(ops_case, headers=OPS).get_json()
    path = authorized["customer_url"].replace("/chat/", "/api/customer/") + "/messages"
    send(client, path, "Can you come tomorrow morning?")
    tms.phase = "after-commit"
    send(client, path, "Yes", 503)
    send(client, path, "Please hold on. I meant a different date.")
    raw = tms.state[(TENANT, AWB)]
    raw["payment_link"] = "https://example.invalid/private-payment"
    raw["address"] = {"line1": "Fixture secret street"}
    raw["next_attempt"]["note"] = "Customer phone 9876543210"
    raw["timeline"][0]["detail"] = "Fixture secret email: fixture@example.invalid"

    review_path = ops_case + "/tms-review"
    assert client.get(review_path).status_code == 401
    checked = client.get(review_path, headers=OPS)
    assert checked.status_code == 200
    view = checked.get_json()
    assert view["status"] == "REATTEMPT_SCHEDULED"
    assert view["next_attempt"] == {"date": "2027-01-05", "slot": "morning"}
    assert view["timeline"] == [{"at": "2027-01-04T08:00:00Z", "event": "REATTEMPT_SCHEDULED"}]
    assert view["write_journal"] == [{"kind": "reattempt", "status": "started"}]
    assert view["review"]["reason"] == "new_reply_during_uncertain_write"
    public_json = json.dumps(view)
    assert all(
        s not in public_json
        for s in (
            "payment_link",
            "Fixture secret",
            "9876543210",
            "example.invalid",
            TENANT,
            tms.calls[0][3],
        )
    )
    assert len(tms.calls) == len(tms.applied) == 1
