"""Disposable loopback-only UI test host. Never import this from the app."""

import pathlib
import sys
import tempfile
import threading
from datetime import date

from werkzeug.serving import WSGIRequestHandler, make_server

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from scripts.local_demo import create_demo  # noqa: E402


class QuietHandler(WSGIRequestHandler):
    def log_request(self, code="-", size="-"):
        pass  # Customer capability URLs must not appear in test logs.


with tempfile.TemporaryDirectory(prefix="dellivery-ui-test-") as tmp:
    app, tms, _ = create_demo(
        pathlib.Path(tmp) / "test.sqlite",
        testing=True,
        ops_token="fixture-ops",
        clock=lambda: date(2027, 1, 4),
    )

    @app.get("/_fixture/counters")
    def counters():
        return {
            "attempts": sum(awb == "DEMO-RETRY" for awb, _, _ in tms.attempted),
            "effects": sum(awb == "DEMO-RETRY" for awb, _, _ in tms.applied),
        }

    with make_server("127.0.0.1", 0, app, threaded=True, request_handler=QuietHandler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        print(server.server_port, flush=True)
        try:
            sys.stdin.readline()
        finally:
            server.shutdown()
            thread.join(timeout=5)
