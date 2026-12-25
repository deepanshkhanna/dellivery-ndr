"""Bounded anonymous synthetic reviewer sessions; never route into the live case DB."""

from __future__ import annotations

import re
import secrets
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from werkzeug.exceptions import SecurityError
from werkzeug.wrappers import Request, Response
from werkzeug.wsgi import get_host

from app import create_app
from scripts.local_demo import create_demo

TTL = 30 * 60
MAX_SESSIONS = 12
MAX_WRITES = 100
COOKIE = "ndr_reviewer"
OPS = re.compile(
    r"/api/ops/(?:cases(?:/[A-Za-z0-9_-]+(?:/(?:tms-review|takeover|messages))?)?|metrics|sync)\Z"
)
CHAT = re.compile(r"/(?:chat/[A-Za-z0-9_-]+|api/customer/[A-Za-z0-9_-]+(?:/messages)?)\Z")


@dataclass
class Demo:
    folder: tempfile.TemporaryDirectory
    app: object
    token: str
    expires: float
    writes: int = 0


class Reviewer:
    def __init__(self, private, trusted_hosts=None):
        self.private = private
        self.trusted_hosts = trusted_hosts
        self.sessions = {}
        self.lock = threading.RLock()

    @staticmethod
    def response(message, status):
        return Response(
            message,
            status=status,
            content_type="text/plain; charset=utf-8",
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )

    def __call__(self, env, start):
        req = Request(env)
        try:
            get_host(env, trusted_hosts=self.trusted_hosts)
        except SecurityError:
            return self.response("Host not permitted.", 400)(env, start)
        path = req.path
        if path == "/" and req.method in ("GET", "HEAD"):
            return Response(
                "",
                status=302,
                headers={
                    "Location": "/demo/",
                    "Cache-Control": "no-store",
                },
            )(env, start)
        if path == "/ops/" and req.method in ("GET", "HEAD"):
            return self.private(dict(env, PATH_INFO="/"), start)
        if path == "/demo":
            return Response("", status=302, headers={"Location": "/demo/"})(env, start)
        if not path.startswith("/demo/"):
            return self.private(env, start)
        subpath = path[len("/demo") :]
        if req.method not in ("GET", "HEAD", "POST") or (
            subpath != "/" and not OPS.fullmatch(subpath) and not CHAT.fullmatch(subpath)
        ):
            return self.response("Not found.", 404)(env, start)
        # Cookies deliberately scoped to demo paths; writes are same-origin only.
        origin = req.headers.get("Origin")
        if (
            req.method == "POST"
            and origin
            and origin.rstrip("/")
            not in {
                req.host_url.rstrip("/"),
                "https://" + req.host,
            }
        ):
            return self.response("Origin not permitted.", 403)(env, start)
        # Serializing these bounded, local-only requests also makes expiry cleanup safe.
        with self.lock:
            now = time.monotonic()
            for ident in list(self.sessions):
                if self.sessions[ident].expires <= now:
                    self.sessions.pop(ident).folder.cleanup()
            ident = req.cookies.get(COOKIE)
            demo = self.sessions.get(ident)
            fresh = False
            if demo is None:
                if subpath != "/" or req.method not in ("GET", "HEAD"):
                    return self.response("Demo session expired. Reload the demo desk.", 403)(
                        env, start
                    )
                if len(self.sessions) >= MAX_SESSIONS:
                    return self.response("Demo capacity reached. Please retry shortly.", 503)(
                        env, start
                    )
                ident = secrets.token_urlsafe(32)
                folder = tempfile.TemporaryDirectory(prefix="ndr-reviewer-")
                try:
                    app, _, token = create_demo(Path(folder.name) / "demo.sqlite3", testing=True)
                    app.config["TRUSTED_HOSTS"] = self.trusted_hosts
                    app.config["PROPAGATE_EXCEPTIONS"] = False
                except Exception:
                    folder.cleanup()
                    raise
                demo = Demo(folder, app, token, now + TTL)
                self.sessions[ident] = demo
                fresh = True
            if req.method == "POST":
                if demo.writes >= MAX_WRITES:
                    return self.response("Demo write limit reached.", 429)(env, start)
                demo.writes += 1
            scoped = dict(env, PATH_INFO=subpath, SCRIPT_NAME="/demo")
            scoped.pop("HTTP_AUTHORIZATION", None)
            if OPS.fullmatch(subpath):
                scoped["HTTP_AUTHORIZATION"] = "Bearer " + demo.token
            if subpath == "/api/ops/sync" and req.method == "POST":
                # Avoid per-session background workers. Fixtures are already seeded.
                result = Response('{"status":"scheduled"}', status=202, mimetype="application/json")
                result.headers["Cache-Control"] = "no-store"
                return result(scoped, start)

            def scoped_start(status, headers, exc_info=None):
                headers = [(k, v) for k, v in headers if k.lower() != "cache-control"]
                headers.append(("Cache-Control", "no-store"))
                if fresh:
                    secure = (
                        "; Secure"
                        if req.is_secure or req.headers.get("X-Forwarded-Proto") == "https"
                        else ""
                    )
                    headers.append(
                        (
                            "Set-Cookie",
                            f"{COOKIE}={ident}; Path=/demo/; HttpOnly; SameSite=Strict; Max-Age={TTL}{secure}",
                        )
                    )
                return start(status, headers, exc_info)

            iterable = demo.app(scoped, scoped_start)
            try:
                return list(iterable)
            finally:
                if hasattr(iterable, "close"):
                    iterable.close()


def create_review_app(config=None):
    app = create_app(config)
    app.wsgi_app = Reviewer(app.wsgi_app, app.config.get("TRUSTED_HOSTS"))
    return app
