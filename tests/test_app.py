import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Event
from time import monotonic, sleep
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import pytest
from cryptography.fernet import Fernet

import conversation as policy
import intent_model
from app import create_app
from tms import TMSClient, TmsError

OPS = {"Authorization": "Bearer test-ops"}
KEY = "isolated-fixture-tenant"
AWB = "TEST-AWB-1"
EVAL = "/api/eval/conversations"
EVENT = {
    "awb": AWB,
    "ndr_id": "NDR1",
    "brand": "Fixture brand",
    "reason_code": "CUSTOMER_NOT_REACHABLE",
    "customer": {"preferred_language": "en", "phone": "9999999999"},
    "address": {"city": "Delhi", "line1": "PII Fixture"},
}


class FakeTMS:
    def __init__(self, event=None):
        self.event = event or EVENT
        self.calls = []
        self.applied = {}
        self.lose_response = False
        self.reject = False
        self.post_pins = []

    def __call__(self, key, base_url=None):
        assert key == KEY
        return self

    def get_ndr(self, awb):
        return self.event if awb == AWB else None

    def list_ndr(self):
        return iter([self.event])

    def get_shipment(self, awb):
        return {"opted_out": False}

    def pincode(self, pin):
        self.post_pins.append(pin)
        return {"valid": True, "serviceable": pin == "110020"}

    def reattempt(self, awb, date, slot, note, key):
        self.calls.append(("reattempt", key))
        if self.reject:
            raise TmsError(422)
        self.applied.setdefault(key, {"date": date, "slot": slot})
        if self.lose_response:
            self.lose_response = False
            raise TmsError(transient=True)

    def address(self, awb, line1, landmark, city, pincode, key):
        self.calls.append(("address", key))
        self.applied.setdefault(
            key, {"line1": line1, "landmark": landmark, "city": city, "pincode": pincode}
        )

    def opt_out(self, awb, key):
        self.calls.append(("opt_out", key))
        self.applied.setdefault(key, {"opted_out": True})

    def rto(self, awb, reason, key):
        self.calls.append(("rto", key))
        self.applied.setdefault(key, {"reason": reason})

    def payment_mode(self, awb, key):
        self.calls.append(("payment_mode", key))
        self.applied.setdefault(key, {"mode": "prepaid"})


def config(tmp, fake):
    return dict(
        TESTING=True,
        DATABASE_PATH=tmp / "db.sqlite3",
        DATA_ENCRYPTION_KEY=Fernet.generate_key(),
        ENABLE_EVAL_HOOKS=True,
        TMS_API_KEY=KEY,
        TMS_FACTORY=fake,
        OPS_TOKEN="test-ops",
    )


def start(client):
    r = client.post(EVAL, json={"awb": AWB, "tms_api_key": KEY})
    assert r.status_code == 200, r.json
    assert set(r.json) == {"conversation_id", "messages"}
    assert set(r.json["messages"][0]) == {"text"}
    return EVAL + "/" + r.json["conversation_id"] + "/messages"


def send(client, path, text, status=200):
    r = client.post(path, json={"text": text})
    assert r.status_code == status, r.json
    if status == 200:
        assert set(r.json) == {"messages"}
    return r.json


def day_phrase():
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    word = "tomorrow" if today.weekday() == 6 else "today"
    target = today + timedelta(days=int(word == "tomorrow"))
    return f"Deliver {word} evening", target.isoformat()


def test_lost_write_reopens_after_process_restart(tmp_path):
    tms = FakeTMS()
    cfg = config(tmp_path, tms)
    a = create_app(cfg).test_client()
    path = start(a)
    text, expected_date = day_phrase()
    assert send(a, path, text)["messages"]
    assert not tms.applied
    tms.lose_response = True
    send(a, path, "Yes", 503)
    assert len(tms.applied) == 1
    b = create_app(cfg).test_client()
    assert send(b, path, "Yes")["messages"]
    assert len(tms.calls) == 2
    assert tms.calls[0] == tms.calls[1]
    assert list(tms.applied.values()) == [{"date": expected_date, "slot": "evening"}]
    assert send(b, path, "Yes")["messages"] == []
    assert len(tms.calls) == 2


def test_hooks_disabled_and_ops_protected(tmp_path):
    cfg = config(tmp_path, FakeTMS())
    cfg["ENABLE_EVAL_HOOKS"] = False
    a = create_app(cfg).test_client()
    assert a.post(EVAL, json={"awb": AWB, "tms_api_key": KEY}).status_code == 404
    assert a.get("/api/ops/cases").status_code == 401
    assert a.get("/health").json == {"status": "ok"}


def test_stop_suppresses_reminders_and_automation(tmp_path):
    tms = FakeTMS()
    app = create_app(config(tmp_path, tms))
    a = app.test_client()
    path = start(a)
    assert send(a, path, "STOP")["messages"]
    app.extensions["dellivery"]["timers"](10**11)
    assert send(a, path, "Deliver tomorrow evening")["messages"] == []
    assert len(tms.calls) == 1
    assert tms.calls[0][0] == "opt_out"
    with sqlite3.connect(app.config["DATABASE_PATH"]) as con:
        assert not con.execute("SELECT 1 FROM events WHERE type='outreach.reminder'").fetchone()
        assert con.execute("SELECT status FROM cases").fetchone()[0] == "opted_out"


def test_one_reminder_then_takeover_and_timeline(tmp_path):
    tms = FakeTMS()
    app = create_app(config(tmp_path, tms))
    app.extensions["dellivery"]["sync"]()
    a = app.test_client()
    cases = a.get("/api/ops/cases?offset=0&limit=1", headers=OPS).json
    assert cases["total"] == 1 and not cases["has_more"]
    ident = cases["cases"][0]["id"]
    ops = "/api/ops/cases/" + ident
    case = a.get(ops, headers=OPS).json
    customer = case["customer_url"].replace("/chat/", "/api/customer/")
    assert a.get(case["customer_url"]).status_code == 200
    now = 10**10
    for time in (now, now + 1, now + 7200, now + 10000):
        app.extensions["dellivery"]["timers"](time)
    case = a.get(ops, headers=OPS).json
    assert case["owner"] == "human"
    assert case["status"] == "escalated"
    assert [e["type"] for e in case["timeline"]].count("outreach.reminder") == 1
    assert send(a, customer + "/messages", "Can I speak to someone?")["messages"] == []
    assert (
        a.post(
            ops + "/messages", headers=OPS, json={"text": "I can help you with your delivery."}
        ).status_code
        == 200
    )
    assert len(a.get(customer).json["messages"]) == 4
    assert (
        a.post(ops + "/messages", headers=OPS, json={"text": "We promise a refund."}).status_code
        == 400
    )
    assert send(a, customer + "/messages", "STOP")["messages"]
    assert a.post(ops + "/messages", headers=OPS, json={"text": "Hello again"}).status_code == 409


def test_rejected_write_never_says_confirmed(tmp_path):
    tms = FakeTMS()
    tms.reject = True
    a = create_app(config(tmp_path, tms)).test_client()
    path = start(a)
    send(a, path, day_phrase()[0])
    send(a, path, "Yes", 503)
    assert not tms.applied
    assert send(a, path, "Yes")["messages"] == []
    assert len(tms.calls) == 1


def test_serviceability_before_confirmed_address(tmp_path):
    tms = FakeTMS({**EVENT, "reason_code": "ADDRESS_ISSUE"})
    a = create_app(config(tmp_path, tms)).test_client()
    path = start(a)
    send(a, path, "My correct address is Flat 12, landmark Metro Station, pincode 110021")
    assert tms.post_pins == ["110021"] and not tms.applied
    send(a, path, "110020")
    assert tms.post_pins[-1] == "110020" and not tms.applied
    send(a, path, "Yes")
    assert len(tms.calls) == 1 and tms.calls[0][0] == "address"
    assert list(tms.applied.values())[0]["pincode"] == "110020"


def test_callback_does_not_drop_distinct_correction(tmp_path):
    tms = FakeTMS()
    app = create_app(config(tmp_path, tms))
    a = app.test_client()
    path = start(a)
    send(a, path, day_phrase()[0])
    tms.lose_response = True
    send(a, path, "Yes", 503)
    send(a, path, "Wait, I meant a different day")
    with sqlite3.connect(app.config["DATABASE_PATH"]) as con:
        assert con.execute("SELECT owner FROM cases").fetchone()[0] == "human"
        assert con.execute("SELECT COUNT(*) FROM messages WHERE role='customer'").fetchone()[0] == 3
        assert "different day" not in repr(con.execute("SELECT visible FROM messages").fetchall())
    app.extensions["dellivery"]["replay_due"](10**11)
    assert len(tms.applied) == 1 and len(tms.calls) == 1


def test_stop_suppresses_second_case_and_restarted_hook(tmp_path):
    tms = FakeTMS()
    app = create_app(config(tmp_path, tms))
    a = app.test_client()
    path = start(a)
    send(a, path, "STOP")
    assert a.post(EVAL, json={"awb": AWB, "tms_api_key": KEY}).json["messages"] == []
    tms.event = {**EVENT, "ndr_id": "NDR2"}
    app.extensions["dellivery"]["sync"]()
    case = a.get("/api/ops/cases", headers=OPS).json["cases"][0]
    assert case["status"] == "opted_out"
    assert a.get("/api/ops/metrics", headers=OPS).json["contacted"] == 0


@pytest.mark.parametrize(
    "mode,template,calls",
    [
        ("off", "redirect", 0),
        ("shadow", "redirect", 1),
        ("clarify", "slot", 1),
    ],
)
def test_local_intent_can_clarify_but_cannot_collect_consent_or_write(
    tmp_path, monkeypatch, mode, template, calls
):
    tms = FakeTMS({**EVENT, "reason_code": "COD_NOT_READY"})
    cfg = {**config(tmp_path, tms), "INTENT_MODEL_MODE": mode}
    model_calls = []

    def predict(text):
        model_calls.append(text)
        return intent_model.IntentPrediction(label="reattempt", confidence=1.0)

    monkeypatch.setattr(intent_model, "classify", predict)
    client = create_app(cfg).test_client()
    path = start(client)
    text = "Please advise on this parcel"
    assert send(client, path, text)["messages"] == [{"text": policy.msg(template, "en")}]
    before_stop = send(client, path, "Yes")
    assert before_stop["messages"] and not tms.calls
    assert model_calls == [text] * calls
    assert send(client, path, "STOP")["messages"]
    assert send(client, path, "Please advise on this parcel")["messages"] == []
    assert [kind for kind, _ in tms.calls] == ["opt_out"]
    assert model_calls == [text] * calls
    with sqlite3.connect(cfg["DATABASE_PATH"]) as con:
        labels = [
            json.loads(row[0])
            for row in con.execute("SELECT detail FROM events WHERE type='intent.hint'")
        ]
        assert labels == [{"label": "reattempt", "mode": mode}] * calls


def test_unknown_intent_mode_fails_closed(tmp_path):
    with pytest.raises(RuntimeError, match="INTENT_MODEL_MODE"):
        create_app({**config(tmp_path, FakeTMS()), "INTENT_MODEL_MODE": "unrecognized"})


def test_local_model_errors_do_not_displace_policy_or_log_input(tmp_path, monkeypatch, caplog):
    tms = FakeTMS()
    cfg = {**config(tmp_path, tms), "INTENT_MODEL_MODE": "clarify"}

    def broken(text):
        raise ValueError("synthetic-private-error " + text)

    monkeypatch.setattr(intent_model, "classify", broken)
    client = create_app(cfg).test_client()
    path = start(client)
    text = "Please advise on this parcel"
    assert send(client, path, text)["messages"] == [{"text": policy.msg("redirect", "en")}]
    assert not tms.calls
    assert "Local intent classifier unavailable (ValueError)" in caplog.text
    assert text not in caplog.text and "synthetic-private-error" not in caplog.text


def test_unhandled_errors_log_type_only_and_hide_private_request(tmp_path, caplog):
    app = create_app(config(tmp_path, FakeTMS()))

    @app.post("/api/fixture/<private>")
    def unexpected(private):
        raise ValueError("private exception content " + private)

    response = app.test_client().post(
        "/api/fixture/synthetic-secret-path", json={"secret": "synthetic-secret-payload"}
    )
    assert response.status_code == 500
    assert response.json == {"error": "Unexpected server error."}
    assert "Unexpected application error (ValueError)" in caplog.text
    for private in (
        "private exception content",
        "synthetic-secret-path",
        "synthetic-secret-payload",
    ):
        assert private not in caplog.text and private not in response.get_data(as_text=True)


def test_startup_purges_legacy_plaintext_projection_not_encrypted_transcript(tmp_path):
    cfg = config(tmp_path, FakeTMS())
    app = create_app(cfg)
    start(app.test_client())
    with sqlite3.connect(cfg["DATABASE_PATH"]) as con:
        original = con.execute("SELECT body FROM messages").fetchone()[0]
        con.execute("UPDATE messages SET visible='synthetic-legacy-visible'")
    create_app(cfg)
    with sqlite3.connect(cfg["DATABASE_PATH"]) as con:
        assert con.execute("SELECT body,visible FROM messages").fetchall() == [
            (original, "[Encrypted transcript]"),
        ]


def test_definitive_rejection_after_ambiguous_write_keeps_uncertain_journal(tmp_path):
    tms = FakeTMS()
    cfg = config(tmp_path, tms)
    a = create_app(cfg).test_client()
    path = start(a)
    send(a, path, day_phrase()[0])
    tms.lose_response = True
    send(a, path, "Yes", 503)
    tms.reject = True
    send(a, path, "Yes", 503)
    assert len(tms.calls) == 2 and tms.calls[0] == tms.calls[1]
    assert len(tms.applied) == 1
    with sqlite3.connect(cfg["DATABASE_PATH"]) as con:
        assert con.execute("SELECT reason FROM action_holds").fetchone()[0] == (
            "tms_replay_rejected_after_uncertain_attempt"
        )
        assert con.execute("SELECT status FROM writes").fetchone()[0] == "started"
        assert con.execute("SELECT count(*) FROM pending").fetchone()[0] == 1
        assert con.execute("SELECT count(*) FROM retry_queue").fetchone()[0] == 0


@pytest.mark.parametrize("first_http_status", [200, 502])
def test_stop_committed_while_tms_inflight_blocks_retry_and_still_opts_out(
    tmp_path, first_http_status
):
    started = Event()
    release = Event()
    post_paths = []

    def transport(method, url, headers, body, timeout):
        path = urlsplit(url).path
        if path == "/v1/ndr":
            return 200, {}, json.dumps({"data": [EVENT]}).encode()
        if path == "/v1/shipments/" + AWB:
            return 200, {}, b'{"opted_out":false}'
        assert method == "POST"
        post_paths.append(path.rsplit("/", 1)[1])
        if path.endswith("/reattempt"):
            started.set()
            assert release.wait(5)
            return first_http_status, {}, b"{}"
        assert path.endswith("/opt-out")
        return 200, {}, b'{"opted_out":true}'

    def factory(key, base_url=None):
        return TMSClient(
            key,
            "https://fixture.invalid",
            transport=transport,
            attempts=2,
            sleep=lambda _: None,
            jitter=lambda: 0,
        )

    cfg = config(tmp_path, factory)
    app = create_app(cfg)
    a = app.test_client()
    path = start(a)
    send(a, path, day_phrase()[0])
    with ThreadPoolExecutor(max_workers=2) as executor:
        submitting = executor.submit(lambda: send(app.test_client(), path, "Yes"))
        try:
            assert started.wait(5)
            stopping = executor.submit(lambda: send(app.test_client(), path, "STOP"))
            deadline = monotonic() + 5
            while monotonic() < deadline:
                with sqlite3.connect(cfg["DATABASE_PATH"]) as con:
                    local_stop = con.execute("SELECT count(*) FROM suppressions").fetchone()[0]
                if local_stop:
                    break
                sleep(0.01)
            assert local_stop == 1, "STOP did not persist before awaiting in-flight request"
        finally:
            release.set()
        assert submitting.result(timeout=5)["messages"] == []
        assert stopping.result(timeout=5)["messages"]
    assert send(a, path, "STOP")["messages"] == []
    assert post_paths == ["reattempt", "opt-out"]
    with sqlite3.connect(cfg["DATABASE_PATH"]) as con:
        assert con.execute("SELECT acknowledged FROM consent_requests").fetchone()[0] == 1


@pytest.mark.parametrize("lose_optout_response", [False, True])
def test_restart_recovers_original_stop_committed_before_outbox_without_outreach(
    tmp_path, lose_optout_response
):
    class OptoutFixture(FakeTMS):
        def opt_out(self, awb, key):
            assert awb == AWB
            super().opt_out(awb, key)
            if lose_optout_response and len(self.calls) == 1:
                raise TmsError(502, transient=True)

    tms = OptoutFixture()
    cfg = config(tmp_path, tms)
    original = create_app(cfg)
    path = start(original.test_client())
    ident = path.split("/")[-2]
    stamp = datetime.now(timezone.utc)

    # Crash boundary: durable local block and receipt exist, no HTTP write or
    # pending outbox row. Exactly these durable effects survive the interruption.
    with sqlite3.connect(cfg["DATABASE_PATH"]) as con:
        contact = con.execute("SELECT contact FROM contact_links WHERE id=?", (ident,)).fetchone()[
            0
        ]
        at = stamp.isoformat(timespec="milliseconds")
        con.execute("INSERT INTO suppressions VALUES(?,?)", (contact, at))
        con.execute(
            "INSERT INTO consent_requests(contact,id,at) VALUES(?,?,?)", (contact, ident, at)
        )
        assert not con.execute("SELECT 1 FROM pending").fetchone()

    restarted = create_app(cfg)
    a = restarted.test_client()
    assert a.post(EVAL, json={"awb": AWB, "tms_api_key": KEY}).json["messages"] == []
    assert send(a, path, "Can you come tomorrow?")["messages"] == []
    sweep = restarted.extensions["dellivery"]["replay_due"]
    sweep(stamp.timestamp() + 10)
    assert not tms.calls  # leave the live handler a grace period
    sweep(stamp.timestamp() + 20)
    assert len(tms.applied) == len(tms.calls) == 1
    if lose_optout_response:
        # Lose the first response, then restart again: same stable write key.
        restarted = create_app(cfg)
        restarted.extensions["dellivery"]["replay_due"](stamp.timestamp() + 81)
        assert len(tms.applied) == 1 and tms.calls == [tms.calls[0]] * 2
    restarted.extensions["dellivery"]["replay_due"](stamp.timestamp() + 164)
    assert send(restarted.test_client(), path, "STOP")["messages"] == []
    assert len(tms.calls) == (2 if lose_optout_response else 1)
    with sqlite3.connect(cfg["DATABASE_PATH"]) as con:
        assert (
            con.execute("SELECT acknowledged,staged_turn FROM consent_requests").fetchone()[0] == 1
        )
        assert con.execute("SELECT role FROM messages ORDER BY seq").fetchall() == [("agent",)]
        assert (
            con.execute("SELECT status FROM cases WHERE id=?", (ident,)).fetchone()[0]
            == "opted_out"
        )
        assert (
            con.execute("SELECT count(*) FROM events WHERE type='consent.recovered'").fetchone()[0]
            == 1
        )
