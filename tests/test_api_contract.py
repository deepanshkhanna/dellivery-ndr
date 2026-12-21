"""Defensive Flask contract checks: synthetic fixtures, no external I/O."""

import logging
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet

from app import create_app
from tms import TmsError

EVAL = "/api/eval/conversations"
EVAL_TENANT = "fixture-eval-tenant"
OPS_TENANT = "fixture-ops-tenant"
OPS_HEADERS = {"Authorization": "Bearer fixture-ops-bearer"}
AWB = "FIXTURE-AWB-01"
UNKNOWN = "fixture-unassigned-reference"


class SandboxFixture:
    def __init__(self):
        self.lookups = []
        self.writes = []
        self.lookup_error = None

    def client(self, key, base_url=None):
        self.lookups.append(("client", key))
        return ShipmentFixture(self, key)


class ShipmentFixture:
    def __init__(self, source, key):
        self.source, self.key = source, key

    def get_ndr(self, awb):
        self.source.lookups.append(("ndr", self.key, awb))
        if self.source.lookup_error:
            raise self.source.lookup_error
        if awb != AWB:
            return None
        return {
            "awb": awb,
            "ndr_id": "fixture-ndr-01",
            "brand": "O'Brien Fixture",
            "reason_code": "CUSTOMER_NOT_REACHABLE",
            "attempt_no": 1,
            "customer": {"preferred_language": "en", "phone": "9876543210"},
            "address": {"city": "Fixture City", "line1": "Private synthetic address"},
        }

    def list_ndr(self, status="open"):
        return iter([self.get_ndr(AWB)])

    def get_shipment(self, awb):
        self.source.lookups.append(("shipment", self.key, awb))
        return {"awb": awb, "status": "NDR", "opted_out": False, "timeline": []}

    def opt_out(self, awb, key):
        self.source.writes.append(("opt_out", awb, key))
        return {"opted_out": True}


@pytest.fixture
def backend(tmp_path):
    fake = SandboxFixture()
    app = create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": tmp_path / "http-contract.sqlite3",
            "DATA_ENCRYPTION_KEY": Fernet.generate_key(),
            "OPS_TOKEN": "fixture-ops-bearer",
            "TMS_FACTORY": fake.client,
            "ENABLE_EVAL_HOOKS": True,
            "TMS_API_KEY": OPS_TENANT,
        }
    )
    return app, fake


def opening(client):
    result = client.post(EVAL, json={"awb": AWB, "tms_api_key": EVAL_TENANT})
    assert result.status_code == 200
    payload = result.get_json()
    assert set(payload) == {"conversation_id", "messages"}
    assert payload["messages"] and set(payload["messages"][0]) == {"text"}
    return payload["conversation_id"]


@pytest.mark.parametrize("bad_body", ["null", "[]", "true", "42", '"plain string"', '{"awb":'])
def test_eval_open_requires_complete_json_object(backend, bad_body):
    app, fake = backend
    result = app.test_client().post(EVAL, data=bad_body, content_type="application/json")
    assert result.status_code == 400
    assert set(result.get_json()) == {"error"}
    assert not fake.lookups and not fake.writes


@pytest.mark.parametrize(
    "bad_body",
    [
        {},
        {"awb": AWB},
        {"tms_api_key": EVAL_TENANT},
        {"awb": None, "tms_api_key": EVAL_TENANT},
        {"awb": [AWB], "tms_api_key": EVAL_TENANT},
        {"awb": "a" * 81, "tms_api_key": EVAL_TENANT},
        {"awb": " ", "tms_api_key": EVAL_TENANT},
        {"awb": AWB, "tms_api_key": ""},
        {"awb": AWB, "tms_api_key": "k" * 257},
        {"awb": AWB, "tms_api_key": 3},
    ],
)
def test_invalid_eval_fields_rejected_before_tms(backend, bad_body):
    app, fake = backend
    result = app.test_client().post(EVAL, json=bad_body)
    assert result.status_code == 400
    assert set(result.get_json()) == {"error"}
    assert not fake.lookups and not fake.writes


def test_mimetype_and_excessive_content_rejected_before_tms(backend):
    app, fake = backend
    client = app.test_client()
    wrong_type = client.post(EVAL, data="ordinary text", content_type="text/plain")
    assert wrong_type.status_code == 415 and set(wrong_type.get_json()) == {"error"}
    too_large = client.post(EVAL, json={"note": "x" * app.config["MAX_CONTENT_LENGTH"]})
    assert too_large.status_code == 413 and set(too_large.get_json()) == {"error"}
    assert not fake.lookups and not fake.writes


@pytest.mark.parametrize(
    "bad_body",
    [
        {},
        {"text": None},
        {"text": False},
        {"text": ["yes"]},
        {"text": ""},
        {"text": " "},
        {"text": "x" * 1501},
    ],
)
def test_invalid_customer_fields_do_not_add_messages_or_writes(backend, bad_body):
    app, fake = backend
    client = app.test_client()
    ident = opening(client)
    path = f"{EVAL}/{ident}/messages"
    lookups = list(fake.lookups)
    response = client.post(path, json=bad_body)
    assert response.status_code == 400 and set(response.get_json()) == {"error"}
    assert fake.lookups == lookups and not fake.writes


def test_boundary_customer_text_and_response_shape(backend):
    app, fake = backend
    client = app.test_client()
    ident = opening(client)
    path = f"{EVAL}/{ident}/messages"
    for text in ("?", "x" * 1500):
        response = client.post(path, json={"text": text})
        assert response.status_code == 200
        assert set(response.get_json()) == {"messages"}
        assert all(
            set(m) == {"text"} and isinstance(m["text"], str)
            for m in response.get_json()["messages"]
        )
    assert not fake.writes


def test_disabled_eval_flag_gates_open_and_existing_case(backend):
    app, fake = backend
    client = app.test_client()
    ident = opening(client)
    app.config["ENABLE_EVAL_HOOKS"] = False
    lookups = list(fake.lookups)
    for url, body in (
        (EVAL, {"awb": AWB, "tms_api_key": EVAL_TENANT}),
        (f"{EVAL}/{ident}/messages", {"text": "STOP"}),
    ):
        response = client.post(url, json=body)
        assert response.status_code == 404
        assert set(response.get_json()) == {"error"}
    assert fake.lookups == lookups and not fake.writes


def test_unknown_references_do_not_create_cases_or_writes(backend):
    app, fake = backend
    client = app.test_client()
    no_ndr = client.post(EVAL, json={"awb": "NO-FIXTURE-NDR", "tms_api_key": EVAL_TENANT})
    assert no_ndr.status_code == 404 and set(no_ndr.get_json()) == {"error"}
    client_calls = list(fake.lookups)
    for response in (
        client.post(f"{EVAL}/{UNKNOWN}/messages", json={"text": "STOP"}),
        client.get(f"/api/customer/{UNKNOWN}"),
        client.get(f"/api/ops/cases/{UNKNOWN}", headers=OPS_HEADERS),
    ):
        assert response.status_code == 404
        assert set(response.get_json()) == {"error"}
    assert fake.lookups == client_calls and not fake.writes


def test_ops_and_eval_cases_use_distinct_route_boundaries(backend):
    app, fake = backend
    client = app.test_client()
    eval_ident = opening(client)
    app.extensions["dellivery"]["sync"]()
    for headers in (
        {},
        {"Authorization": "Bearer fixture-eval-tenant"},
        {"Authorization": "Bearer échec"},
    ):
        assert client.get("/api/ops/cases", headers=headers).status_code == 401
        assert client.post("/api/ops/sync", headers=headers).status_code == 401
    listing = client.get("/api/ops/cases", headers=OPS_HEADERS).get_json()
    assert set(listing) == {"cases", "total", "has_more"}
    assert listing["total"] == 1
    ops_ident = listing["cases"][0]["id"]
    assert ops_ident != eval_ident
    assert client.get(f"/api/ops/cases/{eval_ident}", headers=OPS_HEADERS).status_code == 404
    assert client.post(f"{EVAL}/{ops_ident}/messages", json={"text": "STOP"}).status_code == 404
    detail = client.get(f"/api/ops/cases/{ops_ident}", headers=OPS_HEADERS).get_json()
    assert detail["id"] == ops_ident and "messages" in detail and "timeline" in detail
    customer_path = detail["customer_url"].replace("/chat/", "/api/customer/")
    customer = client.get(customer_path).get_json()
    assert set(customer) == {"brand", "status", "language", "messages"}
    assert client.get(f"/api/customer/{ops_ident}").status_code == 404
    assert not fake.writes


def test_plain_name_search_and_unusual_pagination_remain_defined(backend):
    app, _ = backend
    app.extensions["dellivery"]["sync"]()
    client = app.test_client()
    response = client.get(
        "/api/ops/cases",
        query_string={"q": "O'Brien", "limit": 0, "offset": -2},
        headers=OPS_HEADERS,
    )
    assert response.status_code == 200
    assert response.get_json()["total"] == 1
    assert len(response.get_json()["cases"]) == 1
    response = client.get(
        "/api/ops/cases", query_string={"limit": "no-limit", "offset": 50}, headers=OPS_HEADERS
    )
    assert response.status_code == 200
    assert response.get_json() == {"cases": [], "total": 1, "has_more": False}
    response = client.get("/api/ops/cases", query_string={"offset": 10**24}, headers=OPS_HEADERS)
    assert response.status_code == 200
    assert response.get_json() == {"cases": [], "total": 1, "has_more": False}


def test_private_and_error_responses_set_no_store_and_no_cross_origin_policy(backend):
    app, _ = backend
    app.extensions["dellivery"]["sync"]()
    client = app.test_client()
    listed = client.get("/api/ops/cases", headers=OPS_HEADERS).get_json()
    detail = client.get(
        f"/api/ops/cases/{listed['cases'][0]['id']}", headers=OPS_HEADERS
    ).get_json()
    chat_path = detail["customer_url"]
    foreign = {"Origin": "https://unrelated.example.invalid"}
    for result in (
        client.get(chat_path, headers=foreign),
        client.get(chat_path.replace("/chat/", "/api/customer/"), headers=foreign),
        client.get(f"/api/customer/{UNKNOWN}", headers=foreign),
        client.get("/api/ops/cases", headers=foreign),
        client.options(EVAL, headers={**foreign, "Access-Control-Request-Method": "POST"}),
    ):
        assert result.headers["Cache-Control"] == "no-store"
        assert result.headers["Referrer-Policy"] == "no-referrer"
        assert result.headers["X-Content-Type-Options"] == "nosniff"
        assert "frame-ancestors 'none'" in result.headers["Content-Security-Policy"]
        assert "Access-Control-Allow-Origin" not in result.headers
        assert "Access-Control-Allow-Credentials" not in result.headers


def test_transient_error_maps_to_safe_503_without_fixture_fields(backend, caplog):
    app, fake = backend
    private = "PRIVATE-FIXTURE-" + uuid4().hex
    fake.lookup_error = TmsError(502, transient=True, reason=private)
    with caplog.at_level(logging.DEBUG):
        response = app.test_client().post(EVAL, json={"awb": AWB, "tms_api_key": EVAL_TENANT})
    assert response.status_code == 503
    assert set(response.get_json()) == {"error"}
    visible = response.get_data(as_text=True) + caplog.text
    for value in (private, EVAL_TENANT, "9876543210", "Private synthetic address", AWB):
        assert value not in visible
    assert not fake.writes


def test_unexpected_exception_omits_private_path_header_and_exception(backend, caplog):
    app, _ = backend
    app.extensions["dellivery"]["sync"]()
    client = app.test_client()
    ident = client.get("/api/ops/cases", headers=OPS_HEADERS).get_json()["cases"][0]["id"]
    details = client.get(f"/api/ops/cases/{ident}", headers=OPS_HEADERS).get_json()
    path = details["customer_url"].replace("/chat/", "/api/customer/")
    customer_token = details["customer_url"].split("/")[-1]

    def synthetic_read_failure(token):
        raise RuntimeError(f"Synthetic downstream data includes {token}")

    # A local test double raises; no invalid token or external service is exercised.
    app.view_functions["get_customer"] = synthetic_read_failure
    with caplog.at_level(logging.ERROR):
        response = client.get(path, headers={"Authorization": "Bearer synthetic-debug-value"})
    assert response.status_code == 500
    assert set(response.get_json()) == {"error"}
    assert "RuntimeError" in caplog.text
    visible = response.get_data(as_text=True) + caplog.text
    assert customer_token not in visible and "synthetic-debug-value" not in visible
    assert "Synthetic downstream data" not in visible


def test_ops_takeover_requires_boolean_and_preserves_agent_before_valid_change(backend):
    app, fake = backend
    app.extensions["dellivery"]["sync"]()
    client = app.test_client()
    row = client.get("/api/ops/cases", headers=OPS_HEADERS).get_json()["cases"][0]
    prefix = f"/api/ops/cases/{row['id']}"
    for body in ({}, {"active": None}, {"active": "true"}, {"active": 1}):
        response = client.post(prefix + "/takeover", json=body, headers=OPS_HEADERS)
        assert response.status_code == 400
    response = client.post(
        prefix + "/messages", json={"text": "We can assist."}, headers=OPS_HEADERS
    )
    assert response.status_code == 409
    assert client.get(prefix, headers=OPS_HEADERS).get_json()["owner"] == "agent"
    result = client.post(prefix + "/takeover", json={"active": True}, headers=OPS_HEADERS)
    assert result.status_code == 200
    assert client.get(prefix, headers=OPS_HEADERS).get_json()["owner"] == "human"
    assert not fake.writes
