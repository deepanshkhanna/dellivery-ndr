"""Live sandbox check, with isolated test tenant and no customer outreach."""

import argparse
import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from urllib.request import Request, urlopen
from uuid import uuid4
from zoneinfo import ZoneInfo

from app import create_app
from tms import SANDBOX, TMSClient

EXAMPLES = {
    "en": ("Could you deliver {day} evening?", "Yes"),
    "hi": ("{day} शाम को डिलीवरी कर दीजिए", "हाँ"),
    "hinglish": ("{day} shaam ko deliver karo", "haan"),
    "ta": ("{day} மாலை டெலிவரி செய்யுங்கள்", "ஆம்"),
}


def verify():
    req = Request(
        SANDBOX + "/v1/sandbox/tenants",
        method="POST",
        headers={"Content-Type": "application/json"},
        data=json.dumps({"name": "eval-smoke-" + uuid4().hex[:10]}).encode(),
    )
    with urlopen(req, timeout=20) as result:
        key = json.load(result)["api_key"]
    tms = TMSClient(key, base_url=SANDBOX)
    chosen = {}
    for lang in EXAMPLES:
        req = Request(
            SANDBOX + "/v1/sandbox/ndr",
            method="POST",
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
            data=json.dumps(
                {
                    "reason_code": "CUSTOMER_NOT_REACHABLE",
                    "language": lang,
                    "customer_name": "Synthetic Fixture",
                }
            ).encode(),
        )
        for retry in range(3):
            try:
                with urlopen(req, timeout=20) as result:
                    chosen[lang] = json.load(result)["awb"]
                break
            except OSError as exc:
                if getattr(exc, "code", 0) < 500 or retry == 2:
                    raise
    assert len(chosen) == 4
    now = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    offset = int(now.weekday() == 6)
    expected = (now + timedelta(days=offset)).isoformat()
    day_words = {
        0: {"en": "today", "hi": "आज", "hinglish": "aaj", "ta": "இன்று"},
        1: {"en": "tomorrow", "hi": "कल", "hinglish": "kal", "ta": "நாளை"},
    }
    with tempfile.TemporaryDirectory() as tmp:
        app = create_app(
            dict(
                TESTING=True,
                ENABLE_EVAL_HOOKS=True,
                DATABASE_PATH=Path(tmp) / "live.sqlite3",
                TMS_BASE_URL=SANDBOX,
            )
        )
        c = app.test_client()
        for lang, awb in chosen.items():
            base = "/api/eval/conversations"
            started = c.post(base, json={"awb": awb, "tms_api_key": key})
            assert started.status_code == 200 and started.json["messages"], (
                lang,
                "start",
                started.status_code,
            )
            target = f"{base}/{started.json['conversation_id']}/messages"
            before = tms.get_shipment(awb)
            proposal, confirmation = EXAMPLES[lang]
            turn = c.post(target, json={"text": proposal.format(day=day_words[offset][lang])})
            assert turn.status_code == 200 and turn.json["messages"], (lang, "proposal")
            confirmed = c.post(target, json={"text": confirmation})
            assert confirmed.status_code == 200 and confirmed.json["messages"], (
                lang,
                "confirmation",
            )
            after = tms.get_shipment(awb)
            assert after["next_attempt"] == {"date": expected, "slot": "evening"}, (
                lang,
                "wrong/missing action",
            )
            assert len(after["timeline"]) == len(before["timeline"]) + 1, (
                lang,
                "wrong timeline count",
            )
            assert c.post(target, json={"text": confirmation}).json["messages"] == []
            assert tms.get_shipment(awb)["timeline"] == after["timeline"], (lang, "duplicate")
            print(f"PASS: {lang} eval contract and one confirmed TMS write")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live", action="store_true")
    if not p.parse_args().live:
        p.error("--live required")
    verify()
