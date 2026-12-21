"""Release-state checks using generated local records; no deployment or network."""

import json
import sqlite3
from contextlib import closing
from copy import deepcopy
from datetime import date
from urllib.parse import parse_qs, urlsplit

import pytest
from cryptography.fernet import Fernet

from app import create_app
from tms import TMSClient, TmsError

TENANT = "fixture-release-state-tenant"
TOKEN = "fixture-release-state-ops"
OPS = {"Authorization": "Bearer " + TOKEN}
DAY = date(2027, 1, 4)
LEGACY_TEXT = "Generated visible projection retained in an old database."


def event(awb, *, brand="State fixture brand"):
    return {
        "awb": awb,
        "ndr_id": "STATE-NDR-" + awb,
        "brand": brand,
        "reason_code": "CUSTOMER_NOT_REACHABLE",
        "customer": {"preferred_language": "en"},
        "address": {"city": "Fixture City"},
        "attempt_no": 1,
        "opted_out": False,
    }


class MemoryTMS:
    """Retains synthetic idempotent effects when Flask is reconstructed."""

    def __init__(self, events):
        self.feed = list(events)
        self.calls = []
        self.effects = {}
        self.lose_next_optout = False

    def factory(self, key, base_url=None):
        assert key == TENANT
        return self

    def list_ndr(self):
        return iter(deepcopy(self.feed))

    def get_shipment(self, awb):
        return {"opted_out": awb in self.effects.values()}

    def opt_out(self, awb, key):
        self.calls.append((awb, key))
        assert self.effects.setdefault(key, awb) == awb
        if self.lose_next_optout:
            self.lose_next_optout = False
            raise TmsError(502, transient=True)


def config(tmp_path, factory):
    return {
        "TESTING": True,
        "DATABASE_PATH": tmp_path / "release.sqlite3",
        "DATA_ENCRYPTION_KEY": Fernet.generate_key(),
        "TMS_FACTORY": factory,
        "TMS_API_KEY": TENANT,
        "OPS_TOKEN": TOKEN,
        "TODAY_IST": lambda: DAY,
        "ENABLE_EVAL_HOOKS": False,
        "ENABLE_POLLING": False,
        "INTENT_MODEL_MODE": "off",
        "REMINDER_SECONDS": 40,
        "ESCALATION_SECONDS": 90,
    }


def rows(cfg, query, args=()):
    with closing(sqlite3.connect(cfg["DATABASE_PATH"])) as con:
        return con.execute(query, args).fetchall()


def desk(client, awb):
    result = client.get("/api/ops/cases", query_string={"q": awb}, headers=OPS)
    assert result.status_code == 200
    (entry,) = result.json["cases"]
    return desk_by_id(client, entry["id"])


def desk_by_id(client, ident):
    result = client.get("/api/ops/cases/" + ident, headers=OPS)
    assert result.status_code == 200
    return result.json


def customer_path(detail):
    return "/api/customer/" + detail["customer_url"].rsplit("/", 1)[1]


def utterance(client, detail, text):
    return client.post(customer_path(detail) + "/messages", json={"text": text})


@pytest.mark.parametrize("legacy_ack_column", [False, True])
def test_upgrade_preserves_pending_stop_identity_and_encrypted_transcript(
    tmp_path, legacy_ack_column
):
    tms = MemoryTMS([event("UPGRADE-ONE")])
    cfg = config(tmp_path, tms.factory)
    app = create_app(cfg)
    assert app.extensions["dellivery"]["sync"]()["created"] == 1
    initially = app.test_client()
    initial_detail = desk(initially, "UPGRADE-ONE")
    ident = initial_detail["id"]
    tms.lose_next_optout = True
    assert utterance(initially, initial_detail, "STOP").status_code == 503
    key = tms.calls[0][1]
    [(turn, pending_body)] = rows(cfg, "SELECT turn,body FROM pending WHERE id=?", (ident,))
    [(due,)] = rows(cfg, "SELECT due FROM retry_queue WHERE id=?", (ident,))
    immutable_messages = rows(cfg, "SELECT seq,body FROM messages ORDER BY seq")

    # Reconstruct two historical versions of this consent table. A legacy
    # visible projection is synthetic; the authoritative transcript stays encrypted.
    ack = ", acknowledged INTEGER NOT NULL DEFAULT 0" if legacy_ack_column else ""
    cols = "contact,id,at,acknowledged" if legacy_ack_column else "contact,id,at"
    db = cfg["DATABASE_PATH"]
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("ALTER TABLE consent_requests RENAME TO fixture_original")
        con.execute(
            "CREATE TABLE consent_requests(contact TEXT PRIMARY KEY,"
            "id TEXT NOT NULL REFERENCES cases(id),at TEXT NOT NULL" + ack + ")"
        )
        con.execute(f"INSERT INTO consent_requests({cols}) SELECT {cols} FROM fixture_original")
        con.execute("DROP TABLE fixture_original")
        con.execute("UPDATE messages SET visible=?", (LEGACY_TEXT,))
        con.commit()
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()

    upgraded = create_app(cfg)
    assert rows(cfg, "SELECT acknowledged,staged_turn FROM consent_requests") == [(0, None)]
    assert rows(cfg, "SELECT seq,body FROM messages ORDER BY seq") == immutable_messages
    assert set(rows(cfg, "SELECT visible FROM messages")) == {("[Encrypted transcript]",)}
    assert LEGACY_TEXT.encode() not in db.read_bytes()
    wal = db.with_name(db.name + "-wal")
    assert not wal.exists() or LEGACY_TEXT.encode() not in wal.read_bytes()

    upgraded.extensions["dellivery"]["replay_due"](due - 1)
    assert tms.calls == [("UPGRADE-ONE", key)]  # Adopt old turn; no premature retry.
    assert rows(cfg, "SELECT acknowledged,staged_turn FROM consent_requests") == [(0, turn)]
    assert rows(cfg, "SELECT turn,body FROM pending") == [(turn, pending_body)]
    assert rows(cfg, "SELECT kind,status,idem FROM writes") == [("opt_out", "started", key)]

    again = create_app(cfg)
    again.extensions["dellivery"]["replay_due"](due)
    again.extensions["dellivery"]["replay_due"](due + 120)
    assert tms.calls == [("UPGRADE-ONE", key)] * 2
    assert tms.effects == {key: "UPGRADE-ONE"}
    assert rows(cfg, "SELECT acknowledged,staged_turn FROM consent_requests") == [(1, turn)]
    assert rows(cfg, "SELECT kind,status,idem FROM writes") == [("opt_out", "applied", key)]
    for table in ("pending", "retry_queue", "retry_attempts"):
        assert not rows(cfg, "SELECT id FROM " + table)
    assert rows(cfg, "PRAGMA foreign_key_check") == []
    assert rows(cfg, "PRAGMA journal_mode") == [("wal",)]
    post = again.test_client()
    current = desk_by_id(post, ident)
    assert current["status"] == "opted_out"
    assert current["customer_url"] == initial_detail["customer_url"]
    types = [e["type"] for e in current["timeline"]]
    assert types.count("tms.unconfirmed") == types.count("tms.applied") == 1
    assert utterance(post, current, "STOP").json == {"messages": []}


def test_scheduler_exact_boundaries_and_ineligible_cases_across_restart(tmp_path):
    tms = MemoryTMS([event("CLOCK-" + case) for case in ("QUIET", "REPLY", "HUMAN", "STOP")])
    cfg = config(tmp_path, tms.factory)
    orig = create_app(cfg)
    orig.extensions["dellivery"]["sync"]()
    client = orig.test_client()
    quiet = desk(client, "CLOCK-QUIET")
    assert utterance(client, desk(client, "CLOCK-REPLY"), "Hi there").status_code == 200
    human = desk(client, "CLOCK-HUMAN")
    take = client.post(f"/api/ops/cases/{human['id']}/takeover", json={"active": True}, headers=OPS)
    assert take.status_code == 200
    assert utterance(client, desk(client, "CLOCK-STOP"), "STOP").status_code == 200
    ident = quiet["id"]
    [(deadline,)] = rows(cfg, "SELECT reminder_due FROM cases WHERE id=?", (ident,))

    def counts():
        return rows(
            cfg,
            "SELECT type,count(*) FROM events WHERE type IN "
            "('outreach.reminder','case.escalated') GROUP BY type ORDER BY type",
        )

    orig.extensions["dellivery"]["timers"](deadline - 0.001)
    assert counts() == []
    first_restart = create_app(cfg)
    first_restart.extensions["dellivery"]["timers"](deadline)
    assert counts() == [("outreach.reminder", 1)]
    first_restart.extensions["dellivery"]["timers"](deadline)
    assert counts() == [("outreach.reminder", 1)]
    [(escalate,)] = rows(cfg, "SELECT escalates_at FROM cases WHERE id=?", (ident,))
    assert escalate == deadline + cfg["ESCALATION_SECONDS"]

    second_restart = create_app(cfg)
    sweep = second_restart.extensions["dellivery"]["timers"]
    sweep(escalate - 0.001)
    assert counts() == [("outreach.reminder", 1)]
    sweep(escalate)
    sweep(escalate + 9000)
    assert counts() == [("case.escalated", 1), ("outreach.reminder", 1)]
    after = second_restart.test_client()
    detail = desk_by_id(after, ident)
    assert (detail["status"], detail["owner"]) == ("escalated", "human")
    assert [m["role"] for m in detail["messages"]] == ["agent", "agent"]
    assert desk(after, "CLOCK-HUMAN")["owner"] == "human"
    assert desk(after, "CLOCK-STOP")["status"] == "opted_out"
    assert not any(
        item["type"] == "outreach.reminder"
        for awb in ("CLOCK-REPLY", "CLOCK-HUMAN", "CLOCK-STOP")
        for item in desk(after, awb)["timeline"]
    )


def test_stable_ops_pagination_after_paginated_ndr_import_and_reopen(tmp_path):
    # Distinct failures can appear with tied timestamps; the desk must keep a
    # stable tie order and not create a new outreach when the next poll repeats.
    fake_pages = [
        [event(f"BATCH-{i:02d}", brand="State Alpha" if i % 2 else "State Beta") for i in range(7)],
        [
            event(f"BATCH-{i:02d}", brand="State Alpha" if i % 2 else "State Beta")
            for i in range(7, 13)
        ],
    ]
    fetched = []

    def fixture_transport(method, url, headers, body, timeout):
        parsed = urlsplit(url)
        assert method == "GET" and parsed.path == "/v1/ndr"
        page = int(parse_qs(parsed.query)["page"][0])
        fetched.append(page)
        return (
            200,
            {},
            json.dumps(
                {"data": fake_pages[page - 1], "next_page": 2 if page == 1 else None}
            ).encode(),
        )

    def factory(key, base_url=None):
        assert key == TENANT
        return TMSClient(key, "https://fixture.invalid", transport=fixture_transport)

    cfg = config(tmp_path, factory)
    app = create_app(cfg)
    assert app.extensions["dellivery"]["sync"]() == {"created": 13}
    assert fetched == [1, 2]
    with closing(sqlite3.connect(cfg["DATABASE_PATH"])) as con, con:
        con.execute("UPDATE cases SET updated_at='2027-01-04T08:00:00.000+00:00'")

    def scan(client, *, q=None):
        all_ids, offset, totals = [], 0, set()
        while True:
            query = {"offset": offset, "limit": 4}
            if q:
                query["q"] = q
            res = client.get("/api/ops/cases", query_string=query, headers=OPS)
            assert res.status_code == 200
            pp = res.json
            totals.add(pp["total"])
            ids = [row["id"] for row in pp["cases"]]
            assert len(ids) <= 4
            if pp["has_more"]:
                assert len(ids) == 4
            all_ids.extend(ids)
            offset += 4
            if not pp["has_more"]:
                break
        assert totals == {len(all_ids)}
        assert all_ids == sorted(set(all_ids), reverse=True)
        return all_ids

    seen = scan(app.test_client())
    alpha = scan(app.test_client(), q="State Alpha")
    assert len(seen) == 13 and len(alpha) == 6
    assert set(alpha) < set(seen)
    restart = create_app(cfg)
    assert restart.extensions["dellivery"]["sync"]() == {"created": 0}
    assert fetched == [1, 2, 1, 2]
    assert scan(restart.test_client()) == seen
    assert scan(restart.test_client(), q="State Alpha") == alpha
    assert rows(cfg, "SELECT count(*) FROM messages") == [(13,)]
    assert rows(cfg, "SELECT count(*) FROM events WHERE type='ndr.received'") == [(13,)]
