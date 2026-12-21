"""Run the existing Dellivery desk locally, entirely on synthetic data.

From a Python environment with requirements.txt installed:
    python -m scripts.local_demo
"""

from __future__ import annotations

import argparse
import copy
import re
import secrets
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from werkzeug.serving import make_server

from app import create_app
from tms import TmsError

LOOPBACK = "127.0.0.1"
DEFAULT_PORT = 8765
DEMO_KEY = "local-demo-not-a-sandbox-key"
LOST_AWB = "DEMO-RETRY"
QUIET_AWB = "DEMO-NO-REPLY"
VALID_PIN = "110020"
BAD_PIN = "999999"
IST = timezone(timedelta(hours=5, minutes=30))


@dataclass(frozen=True, slots=True)
class Scenario:
    awb: str
    label: str
    language: str
    reason: str


SCENARIOS = (
    Scenario("DEMO-SLOT", "Re-attempt", "en", "CUSTOMER_NOT_REACHABLE"),
    Scenario("DEMO-ADDRESS", "Corrected address", "hinglish", "ADDRESS_ISSUE"),
    Scenario("DEMO-RETURN", "Refusal / RTO", "hi", "CUSTOMER_REFUSED"),
    Scenario("DEMO-PREPAID", "Switch to prepaid", "ta", "COD_NOT_READY"),
    Scenario("DEMO-STOP", "STOP opt-out", "en", "CUSTOMER_NOT_REACHABLE"),
    Scenario(LOST_AWB, "One lost write response", "en", "FUTURE_DELIVERY_REQUESTED"),
    Scenario(QUIET_AWB, "One reminder, then human review", "en", "CUSTOMER_NOT_REACHABLE"),
)


def ist_date() -> date:
    return datetime.now(IST).date()


def slot_message(today: date) -> str:
    # The real app rejects Sunday. This quickstart is runnable any day.
    return "Deliver tomorrow evening" if today.weekday() == 6 else "Deliver today evening"


class DemoTMS:
    """Private in-process fixture. No sockets, credentials, or remote client."""

    def __init__(self, clock: Callable[[], date]):
        self.clock = clock
        self._lock = threading.RLock()
        self._shown = {QUIET_AWB}
        self._events = {
            s.awb: {
                "awb": s.awb,
                "ndr_id": "NDR-" + s.awb,
                "brand": "Fictional pilot brand",
                "reason_code": s.reason,
                "attempt_no": 1,
                "payment_mode": "cod",
                "customer": {"preferred_language": s.language},
                "address": {"city": "Demo City"},
                "opted_out": False,
            }
            for s in SCENARIOS
        }
        self._shipments = {
            awb: {
                "awb": awb,
                "status": "open",
                "opted_out": False,
                "payment_mode": "cod",
                "timeline": [],
            }
            for awb in self._events
        }
        self._cached = {}
        self._lost_response = False
        self.attempted = []
        self.applied = []

    def __call__(self, key, *, base_url=None):
        if key != DEMO_KEY or base_url is not None:
            raise TmsError(401, reason="only the local demo fixture is allowed")
        return self

    def reveal_all(self):
        with self._lock:
            self._shown = set(self._events)

    def list_ndr(self, status="open"):
        with self._lock:
            visible = [
                {
                    **copy.deepcopy(self._events[s.awb]),
                    "opted_out": self._shipments[s.awb]["opted_out"],
                }
                for s in SCENARIOS
                if s.awb in self._shown
                and (self._shipments[s.awb]["status"] == "open") == (status == "open")
            ]
        return iter(visible)

    def get_ndr(self, awb):
        return next((event for event in self.list_ndr() if event["awb"] == awb), None)

    def get_shipment(self, awb):
        with self._lock:
            if awb not in self._shipments:
                raise TmsError(404, reason="unknown synthetic shipment")
            return copy.deepcopy(self._shipments[awb])

    def pincode(self, pincode):
        valid = isinstance(pincode, str) and bool(re.fullmatch(r"[1-9][0-9]{5}", pincode))
        return {"valid": valid, "serviceable": valid and pincode == VALID_PIN}

    def _write(self, awb, action, key, data, changes):
        with self._lock:
            if awb not in self._shipments:
                raise TmsError(404, reason="unknown synthetic shipment")
            if not key:
                raise TmsError(422, reason="missing idempotency key")
            self.attempted.append((awb, action, key))
            fingerprint = (awb, action, data)
            if key in self._cached:
                original, response = self._cached[key]
                if fingerprint != original:
                    raise TmsError(409, reason="idempotency key reused with a different write")
                return copy.deepcopy(response)
            shipment = self._shipments[awb]
            shipment.update(changes)
            shipment["timeline"].append({"type": action})
            result = copy.deepcopy(shipment)
            self._cached[key] = (fingerprint, result)
            self.applied.append((awb, action, key))
            if awb == LOST_AWB and action == "reattempt" and not self._lost_response:
                self._lost_response = True
                # The write is already applied. Retry must replay the same key.
                raise TmsError(transient=True, reason="simulated lost success response")
            return result

    def reattempt(self, awb, date, slot, note, key):
        try:
            target = datetime.strptime(date, "%Y-%m-%d").date()
        except (ValueError, TypeError) as exc:
            raise TmsError(422, reason="invalid demo slot date") from exc
        day = self.clock()
        if slot not in {"morning", "afternoon", "evening"} or not (
            day <= target <= day + timedelta(days=3) and target.weekday() != 6
        ):
            raise TmsError(422, reason="invalid demo slot")
        values = {"date": date, "slot": slot, "note": note}
        return self._write(
            awb,
            "reattempt",
            key,
            values,
            {
                "status": "reattempt_scheduled",
                "reattempt": values,
            },
        )

    def address(self, awb, line1, landmark, city, pincode, key):
        if not all((line1, landmark, city)) or not self.pincode(pincode)["serviceable"]:
            raise TmsError(422, reason="invalid demo address")
        values = {"line1": line1, "landmark": landmark, "city": city, "pincode": pincode}
        return self._write(
            awb,
            "address",
            key,
            values,
            {
                "status": "address_updated",
                "address": values,
            },
        )

    def payment_mode(self, awb, key):
        # Intentionally no payment URL, webhook, money movement, or network.
        return self._write(
            awb,
            "payment_mode",
            key,
            {"mode": "prepaid"},
            {
                "status": "payment_mode_updated",
                "payment_mode": "prepaid",
            },
        )

    def rto(self, awb, reason, key):
        return self._write(awb, "rto", key, {"reason": reason}, {"status": "rto"})

    def opt_out(self, awb, key):
        return self._write(awb, "opt_out", key, {}, {"opted_out": True})


def create_demo(database_path: Path, *, testing=False, ops_token=None, clock=ist_date):
    """Seed the same app and real conversation routes used outside this demo."""
    ops_token = ops_token or secrets.token_urlsafe(24)
    tms = DemoTMS(clock)
    app = create_app(
        {
            "TESTING": testing,
            "LOCAL_DEV": True,
            "DATABASE_PATH": database_path,
            "DATA_ENCRYPTION_KEY": None,  # generate an ephemeral database key
            "OPS_TOKEN": ops_token,
            "TMS_API_KEY": DEMO_KEY,
            "TMS_BASE_URL": None,
            "TMS_FACTORY": tms,
            "ENABLE_EVAL_HOOKS": False,
            "ENABLE_POLLING": False,
            "INTENT_MODEL_MODE": "shadow",
            "TRUSTED_HOSTS": [LOOPBACK],
            "TODAY_IST": clock,
            "INTERACTIVE_TMS_BUDGET_SECONDS": 20,
            "REMINDER_SECONDS": 1800,
            "ESCALATION_SECONDS": 3600,
        }
    )
    services = app.extensions["dellivery"]
    # Pre-age just the silent fixture using the real timer transition.
    services["sync"]()
    future = time.time() + app.config["REMINDER_SECONDS"] + 1
    services["timers"](future)
    services["timers"](future + app.config["ESCALATION_SECONDS"] + 1)
    tms.reveal_all()
    services["sync"]()
    return app, tms, ops_token


def instructions(port: int, token: str, today: date) -> str:
    return f"""
Dellivery offline demo · http://{LOOPBACK}:{port}/
Ops token: {token}
Synthetic data only; no network TMS, customer messages or payment. Ctrl+C resets it.
Select an AWB in the existing desk and click Open customer chat.

Accuracy · DEMO-SLOT: send "{slot_message(today)}", then "Yes".
  DEMO-ADDRESS: send "Mera pata Flat 12 Demo Lane, landmark Demo Library, pincode {BAD_PIN}",
  then "{VALID_PIN}" when asked, then "haan".
  DEMO-RETURN: send "मैंने यह ऑर्डर नहीं किया", then "हाँ".
  DEMO-PREPAID: send "ஆன்லைனில் பணம் செலுத்த விரும்புகிறேன்", then "ஆம்".
  Read the confirmation before agreeing; the desk records the confirmed write.
Fallbacks · DEMO-RETRY: repeat the slot flow; on the deliberate first write error,
  send the same "Yes" again. Look for "TMS unconfirmed", then one "TMS applied".
  DEMO-NO-REPLY already shows one reminder and human takeover in its timeline.
Security · DEMO-STOP: send "STOP" even after ops takes over. Desk and chat stop outreach.
  The ops API requires the token; use Lock desk to clear it. Do not enter real PII.
Speed · Use docs/quality-gates.md and scripts/bench_backend.py for measured chat
  versus write p95. This local experience is not a sandbox latency benchmark.
""".strip()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--port", type=int, default=DEFAULT_PORT, help="Loopback port (0 picks a free port)"
    )
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    with tempfile.TemporaryDirectory(prefix="dellivery-local-demo-") as folder:
        app, _, token = create_demo(Path(folder) / "demo.sqlite3")
        with make_server(LOOPBACK, args.port, app, threaded=True) as server:
            print(instructions(server.server_port, token, ist_date()), flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
