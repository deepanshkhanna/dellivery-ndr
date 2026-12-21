"""Local protocol bridge: serve the actual Flask app to the DOM integration test."""

from pathlib import Path
import json
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app import create_app  # noqa: E402


class FixtureTMS:
    """Only synthetic shipments. No live TMS or third-party network requests."""

    def __init__(self, *_args, **_kwargs):
        pass

    def list_ndr(self):
        for i, lang, reason in ((1, "en", "ADDRESS_ISSUE"), (2, "ta", "COD_NOT_READY")):
            yield {
                "ndr_id": f"fixture-{i}", "awb": f"DEMO-100{i}", "brand": "Test brand",
                "reason_code": reason, "opted_out": False, "customer": {"preferred_language": lang},
            }

    def opt_out(self, *_args, **_kwargs):
        return {"status": "opted_out"}

    def get_shipment(self, awb):
        return {"awb": awb, "opted_out": False}


def main():
    with tempfile.TemporaryDirectory() as data_dir:
        app = create_app({
            "TESTING": True, "DATABASE_PATH": str(Path(data_dir) / "desk.db"),
            "OPS_TOKEN": "fixture-demo", "TMS_API_KEY": "fake-demo-key", "TMS_FACTORY": FixtureTMS,
        })
        app.extensions["dellivery"]["sync"]()
        client = app.test_client()
        for line in sys.stdin:
            query = json.loads(line)
            options = {k: query[k] for k in ("method", "headers") if k in query}
            if query.get("body"):
                options["json"] = json.loads(query["body"])
            response = client.open(query["path"], **options)
            print(json.dumps({
                "id": query["id"], "status": response.status_code,
                "content": response.get_data(as_text=True),
            }), flush=True)


if __name__ == "__main__":
    main()
