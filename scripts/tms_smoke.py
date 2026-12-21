"""Opt-in live test: creates an isolated mock tenant, never contacts a customer.

Run from repository root: python -m scripts.tms_smoke --live
"""

import argparse
import json
from datetime import datetime, timedelta, timezone
from urllib import error, request
from uuid import uuid4

from tms import SANDBOX, TMSClient, TmsError


def verify():
    req = request.Request(
        SANDBOX + "/v1/sandbox/tenants",
        method="POST",
        headers={"Content-Type": "application/json"},
        data=json.dumps({"name": "ndr-smoke-" + uuid4().hex[:10]}).encode(),
    )
    with request.urlopen(req, timeout=20) as resp:
        tenant = json.load(resp)
    # The test targets this generated sandbox tenant only, never a provided account.
    c = TMSClient(tenant["api_key"], base_url=SANDBOX)
    event = next(c.list_ndr())
    awb = event["awb"]
    assert c.get_ndr(awb)["ndr_id"] == event["ndr_id"], "targeted NDR mismatch"
    assert type(c.pincode("110001")["serviceable"]) is bool, "pincode response mismatch"
    before = c.get_shipment(awb)
    day = datetime.now(timezone(timedelta(hours=5, minutes=30))).date() + timedelta(days=1)
    if day.weekday() == 6:
        day += timedelta(days=1)
    action = (awb, day.isoformat(), "afternoon", "Synthetic smoke test", uuid4().hex)
    c.reattempt(*action)
    first = c.get_shipment(awb)
    c.reattempt(*action)
    replay = c.get_shipment(awb)
    assert first["status"] == "REATTEMPT_SCHEDULED", "unexpected status"
    assert first["next_attempt"] == {"date": day.isoformat(), "slot": "afternoon"}
    assert len(first["timeline"]) == len(before["timeline"]) + 1
    assert first["timeline"][-1]["event"] == "REATTEMPT_SCHEDULED"
    assert first["timeline"] == replay["timeline"], "same-key replay changed timeline"
    assert first["next_attempt"] == replay["next_attempt"], "replayed attempt changed"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="create an isolated sandbox tenant")
    if not parser.parse_args().live:
        parser.error("--live is required; no network call has been made.")
    try:
        verify()
    except (
        TmsError,
        error.URLError,
        KeyError,
        StopIteration,
        AssertionError,
        TimeoutError,
        ValueError,
    ) as exc:
        raise SystemExit("Sandbox verification failed: " + type(exc).__name__) from None
    print("PASS: target lookup, pincode, reattempt, and duplicate-key replay (one effect).")
