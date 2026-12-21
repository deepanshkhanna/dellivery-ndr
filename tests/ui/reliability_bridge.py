"""Offline protocol bridge for the real Flask UI and deterministic TMS failure states."""

import json
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app import create_app  # noqa: E402
from tms import TmsError  # noqa: E402


class DeliveryFixture:
    def __init__(self):
        self.reattempt_calls = 0
        self.reattempt_effects = {}
        self.optouts = set()

    def factory(self, key, base_url=None):
        assert key == "fake-ui-reliability"
        return self

    def list_ndr(self, status="open"):
        assert status == "open"
        for i, awb, language in (
            (1, "FIXTURE-REATTEMPT", "hinglish"),
            (2, "FIXTURE-HANDOFF", "ta"),
        ):
            yield {
                "ndr_id": f"ui-reliability-{i}",
                "awb": awb,
                "brand": "Synthetic delivery",
                "reason_code": "CUSTOMER_NOT_REACHABLE",
                "customer": {"preferred_language": language, "phone": f"987654321{i}"},
                "opted_out": False,
                "attempt_no": 1,
            }

    def reattempt(self, awb, date, slot, note, key):
        assert awb == "FIXTURE-REATTEMPT"
        self.reattempt_calls += 1
        previous = self.reattempt_effects.get(key)
        action = {"date": date, "slot": slot}
        if previous:
            assert previous == action, "request changed on replay"
            return self.get_shipment(awb)
        assert self.reattempt_calls == 1, "new key was used after the response was lost"
        self.reattempt_effects[key] = action
        raise TmsError(502, transient=True, reason="fixture response lost after commit")

    def get_shipment(self, awb):
        action = next(iter(self.reattempt_effects.values()), None)
        scheduled = awb == "FIXTURE-REATTEMPT" and action is not None
        return {
            "awb": awb,
            "status": "REATTEMPT_SCHEDULED" if scheduled else "NDR",
            "next_attempt": action if scheduled else None,
            "opted_out": awb in self.optouts,
            "payment_mode": "cod",
            "timeline": [{"event": "REATTEMPT_SCHEDULED", "at": "2027-01-04T08:00:00Z"}]
            if scheduled
            else [],
        }

    def opt_out(self, awb, key):
        self.optouts.add(awb)
        return self.get_shipment(awb)


def main():
    fake = DeliveryFixture()
    with tempfile.TemporaryDirectory() as data_dir:
        app = create_app(
            {
                "TESTING": True,
                "DATABASE_PATH": str(Path(data_dir) / "ui.sqlite3"),
                "OPS_TOKEN": "fixture-reliability-desk",
                "TMS_API_KEY": "fake-ui-reliability",
                "TMS_FACTORY": fake.factory,
                "TODAY_IST": lambda: date(2027, 1, 4),
                "ENABLE_EVAL_HOOKS": False,
            }
        )
        app.extensions["dellivery"]["sync"]()
        client = app.test_client()
        for line in sys.stdin:
            query = json.loads(line)
            if query["path"] == "@fixture-stats":
                response = {
                    "status": 200,
                    "content": json.dumps(
                        {
                            "reattempt_calls": fake.reattempt_calls,
                            "reattempt_effects": len(fake.reattempt_effects),
                            "optouts": len(fake.optouts),
                        }
                    ),
                }
            else:
                options = {k: query[k] for k in ("method", "headers") if k in query}
                if query.get("body"):
                    options["json"] = json.loads(query["body"])
                r = client.open(query["path"], **options)
                response = {"status": r.status_code, "content": r.get_data(as_text=True)}
            print(json.dumps({"id": query["id"], **response}), flush=True)


if __name__ == "__main__":
    main()
