"""Release privacy checks with local fixture data and no external requests."""

import sqlite3

import pytest
from cryptography.fernet import Fernet

from app import create_app

OPS = {"Authorization": "Bearer offline-fixture-ops"}
TENANT = "offline-fixture-tenant"
SECRET_TEXT = "Synthetic address detail intended for only the first customer."


class IsolatedFixture:
    def __init__(self):
        self.calls = []

    def factory(self, key, base_url=None):
        assert key == TENANT
        self.calls.append("factory")
        return self

    def list_ndr(self, status="open"):
        assert status == "open"
        self.calls.append("list")
        for index in (1, 2):
            yield {
                "awb": f"PRIVACY-SYNTHETIC-{index}",
                "ndr_id": f"privacy-fixture-ndr-{index}",
                "brand": "Synthetic Fixture",
                "reason_code": "CUSTOMER_NOT_REACHABLE",
                "customer": {"preferred_language": "en", "phone": f"987654321{index}"},
                "address": {"city": "Fixture City"},
                "opted_out": False,
            }


def config(db_path, fake):
    return {
        "TESTING": True,
        "LOCAL_DEV": False,
        "DATABASE_PATH": db_path,
        "DATA_ENCRYPTION_KEY": Fernet.generate_key(),
        "OPS_TOKEN": "offline-fixture-ops",
        "TMS_API_KEY": TENANT,
        "TMS_FACTORY": fake.factory,
        "ENABLE_POLLING": False,
    }


@pytest.mark.parametrize("omitted_secret", ["OPS_TOKEN", "DATA_ENCRYPTION_KEY"])
def test_normal_runtime_cannot_start_without_a_secret(tmp_path, omitted_secret):
    fake = IsolatedFixture()
    db_path = tmp_path / "startup.sqlite3"
    cfg = config(db_path, fake)
    cfg.update(TESTING=False)
    cfg[omitted_secret] = None
    with pytest.raises(RuntimeError, match=r"DATA_ENCRYPTION_KEY and OPS_TOKEN are required"):
        create_app(cfg)
    assert not db_path.exists()
    assert fake.calls == []


def test_eval_disabled_when_flag_unset_and_customer_details_are_case_scoped(tmp_path, monkeypatch):
    monkeypatch.delenv("ENABLE_EVAL_HOOKS", raising=False)
    fake = IsolatedFixture()
    app = create_app(config(tmp_path / "isolation.sqlite3", fake))
    client = app.test_client()
    disabled = client.post(
        "/api/eval/conversations", json={"awb": "PRIVACY-SYNTHETIC-1", "tms_api_key": TENANT}
    )
    assert disabled.status_code == 404
    assert fake.calls == []

    app.extensions["dellivery"]["sync"]()
    cases = client.get("/api/ops/cases", headers=OPS).get_json()["cases"]
    assert len(cases) == 2 and all("customer_url" not in row for row in cases)
    by_awb = {row["awb"]: row["id"] for row in cases}
    one = f"/api/ops/cases/{by_awb['PRIVACY-SYNTHETIC-1']}"
    two = f"/api/ops/cases/{by_awb['PRIVACY-SYNTHETIC-2']}"
    chat_one = client.get(one, headers=OPS).get_json()["customer_url"]
    chat_two = client.get(two, headers=OPS).get_json()["customer_url"]
    paths = [path.replace("/chat/", "/api/customer/") for path in (chat_one, chat_two)]
    assert paths[0] != paths[1]

    assert client.post(one + "/takeover", json={"active": True}, headers=OPS).status_code == 200
    reply = client.post(one + "/messages", json={"text": SECRET_TEXT}, headers=OPS)
    assert reply.status_code == 200
    first = client.get(paths[0])
    second = client.get(paths[1])
    for response in (first, second):
        assert response.status_code == 200
        assert "Set-Cookie" not in response.headers
        assert response.headers["Cache-Control"] == "no-store"
        assert TENANT not in response.get_data(as_text=True)
    assert any(row["text"] == SECRET_TEXT for row in first.get_json()["messages"])
    assert all(row["text"] != SECRET_TEXT for row in second.get_json()["messages"])


def test_legacy_consent_columns_backfill_without_losing_suppression(tmp_path):
    fake = IsolatedFixture()
    db_path = tmp_path / "legacy.sqlite3"
    cfg = config(db_path, fake)
    app = create_app(cfg)
    app.extensions["dellivery"]["sync"]()

    with sqlite3.connect(db_path) as con:
        ident, contact = con.execute(
            "SELECT id,contact FROM contact_links ORDER BY id LIMIT 1"
        ).fetchone()
        now = "2027-01-05T10:00:00+00:00"
        con.execute("DROP TABLE consent_requests")
        con.execute(
            "CREATE TABLE consent_requests(contact TEXT PRIMARY KEY, "
            "id TEXT NOT NULL REFERENCES cases(id), at TEXT NOT NULL)"
        )
        con.execute("INSERT INTO consent_requests VALUES(?,?,?)", (contact, ident, now))
        con.execute("INSERT INTO suppressions VALUES(?,?)", (contact, now))

    # Upgrade is idempotent; startup preserves the initial opt-out.
    create_app(cfg)
    create_app(cfg)
    with sqlite3.connect(db_path) as con:
        assert con.execute(
            "SELECT contact,id,at,acknowledged,staged_turn FROM consent_requests"
        ).fetchall() == [(contact, ident, now, 0, None)]
        assert con.execute("SELECT contact,at FROM suppressions").fetchall() == [(contact, now)]
        assert "consent_unstaged" in {
            row[1] for row in con.execute("PRAGMA index_list(consent_requests)")
        }
    assert fake.calls == ["factory", "list"]


def test_vendor_freeform_fields_are_not_saved_as_audit_metadata(tmp_path):
    class UnnormalizedFixture(IsolatedFixture):
        def list_ndr(self, status="open"):
            for row in super().list_ndr(status):
                yield {
                    **row,
                    "reason_code": "Synthetic free-form vendor note",
                    "attempt_no": "Synthetic free-form vendor attempt",
                }

    app = create_app(config(tmp_path / "vendor-audit.sqlite3", UnnormalizedFixture()))
    app.extensions["dellivery"]["sync"]()
    with app.test_client() as client:
        for case in client.get("/api/ops/cases", headers=OPS).json["cases"]:
            detail = client.get(f"/api/ops/cases/{case['id']}", headers=OPS).json
            assert case["reason"] == "UNKNOWN_NDR"
            incoming = next(
                event for event in detail["timeline"] if event["type"] == "ndr.received"
            )
            assert incoming["detail"] == {"reason": "UNKNOWN_NDR", "attempt": None}
