"""Dellivery recovery pilot. Single app process with multiple HTTP threads."""

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import sqlite3
import statistics
import threading
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet
from flask import Flask, abort, g, has_request_context, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

import conversation as policy
import intent_model
from tms import TMSClient, TmsError

TERMINAL = {"resolved", "rto", "opted_out", "cancelled", "closed"}
DONE = {"resolved", "rto", "opted_out", "closed"}
STOP = re.compile(r"^\s*(?:stop|unsubscribe|opt\s*out|बंद करो|நிறுத்து)[\s.!]*$", re.I)
CONTACT = re.compile(r"\b[\w.+-]+@[\w.-]+\.\w+\b|(?<!\w)(?:\+?91[ .-]?)?[6-9](?:[ .-]?\d){9}(?!\w)")
ADDRESS = re.compile(
    r"\b(?:house|flat|door|apartment|plot|block)\s*(?:no\.?\s*)?[#:-]?\s*[A-Z]?\d+[\w/ -]*", re.I
)
AWB = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z")
ENCRYPTED_TRANSCRIPT = "[Encrypted transcript]"
INTENT_HINTS = {"reattempt": "slot", "address": "addr_open", "payment_mode": "cod"}


class ActionHeld(TmsError):
    def __init__(self, hold_reason):
        super().__init__(reason="action no longer authorized")
        self.hold_reason = hold_reason


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def clean_text(text):
    return ADDRESS.sub("[address redacted]", CONTACT.sub("[contact redacted]", text))


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def flag(name):
    return os.getenv(name, "").lower() in {"1", "true", "yes", "on"}


def create_app(config=None):
    app = Flask(__name__, static_folder="static")
    app.config.update(
        DATABASE_PATH=os.getenv("DATABASE_PATH", "data/pilot.sqlite3"),
        DATA_ENCRYPTION_KEY=os.getenv("DATA_ENCRYPTION_KEY"),
        OPS_TOKEN=os.getenv("OPS_TOKEN"),
        ENABLE_EVAL_HOOKS=flag("ENABLE_EVAL_HOOKS"),
        ENABLE_POLLING=flag("ENABLE_POLLING"),
        LOCAL_DEV=flag("LOCAL_DEV"),
        TMS_API_KEY=os.getenv("TMS_API_KEY"),
        TMS_BASE_URL=os.getenv("TMS_BASE_URL"),
        MAX_CONTENT_LENGTH=12288,
        INTERACTIVE_TMS_BUDGET_SECONDS=float(os.getenv("INTERACTIVE_TMS_BUDGET_SECONDS", "20")),
        REMINDER_SECONDS=int(os.getenv("REMINDER_SECONDS", "1800")),
        ESCALATION_SECONDS=int(os.getenv("ESCALATION_SECONDS", "3600")),
        POLL_SECONDS=int(os.getenv("POLL_SECONDS", "90")),
        TMS_FACTORY=TMSClient,
        INTENT_MODEL_MODE=os.getenv("INTENT_MODEL_MODE", "shadow"),
        TODAY_IST=lambda: datetime.now(ZoneInfo("Asia/Kolkata")).date(),
    )
    app.config.update(config or {})
    foreground_budget = float(app.config["INTERACTIVE_TMS_BUDGET_SECONDS"])
    if not 1 <= foreground_budget <= 60:
        raise RuntimeError("INTERACTIVE_TMS_BUDGET_SECONDS must be between 1 and 60")
    intent_mode = str(app.config["INTENT_MODEL_MODE"]).strip().lower()
    if intent_mode not in {"off", "shadow", "clarify"}:
        raise RuntimeError("INTENT_MODEL_MODE must be off, shadow, or clarify")
    logging.getLogger("werkzeug").setLevel(
        logging.ERROR
    )  # Do not log bearer-like customer chat URLs.
    if not (app.config["LOCAL_DEV"] or app.testing):
        if not app.config["DATA_ENCRYPTION_KEY"] or not app.config["OPS_TOKEN"]:
            raise RuntimeError(
                "DATA_ENCRYPTION_KEY and OPS_TOKEN are required outside local development"
            )
    cipher = Fernet(app.config["DATA_ENCRYPTION_KEY"] or Fernet.generate_key())
    dbpath = Path(app.config["DATABASE_PATH"])
    dbpath.parent.mkdir(parents=True, exist_ok=True)
    # Fixed stripes bound memory and serialize each conversation in this process.
    locks = [threading.RLock() for _ in range(128)]

    @app.before_request
    def request_budget():
        if request.path.startswith("/api/"):
            g.tms_deadline = time.monotonic() + foreground_budget

    @contextmanager
    def lock(identifier):
        mutex = locks[int(digest(identifier)[:8], 16) % len(locks)]
        deadline = getattr(g, "tms_deadline", None) if has_request_context() else None
        if deadline is None:
            mutex.acquire()
        elif not mutex.acquire(timeout=max(0, deadline - time.monotonic())):
            raise TmsError(transient=True, reason="case busy")
        try:
            yield
        finally:
            mutex.release()

    @contextmanager
    def db():
        con = sqlite3.connect(dbpath, timeout=15)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        try:
            with con:
                yield con
        finally:
            con.close()

    with db() as con:
        con.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS cases(
            id TEXT PRIMARY KEY, token TEXT UNIQUE NOT NULL, scope TEXT NOT NULL,
            ndr_id TEXT NOT NULL, awb TEXT NOT NULL, brand TEXT NOT NULL,
            reason TEXT NOT NULL, language TEXT NOT NULL, city TEXT NOT NULL,
            mode TEXT NOT NULL, status TEXT NOT NULL, owner TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL, resolved_at TEXT,
            reminder_due REAL, escalates_at REAL, reminder_sent INTEGER NOT NULL DEFAULT 0,
            customer_replies INTEGER NOT NULL DEFAULT 0, recovered INTEGER NOT NULL DEFAULT 0,
            secret BLOB NOT NULL, state BLOB NOT NULL, UNIQUE(scope,ndr_id)
        );
        CREATE TABLE IF NOT EXISTS events(
            seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT REFERENCES cases(id),
            type TEXT NOT NULL, at TEXT NOT NULL, detail TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS messages(
            seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT REFERENCES cases(id),
            role TEXT NOT NULL, at TEXT NOT NULL, body BLOB NOT NULL, visible TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS writes(
            id TEXT NOT NULL REFERENCES cases(id), turn TEXT NOT NULL, pos INTEGER NOT NULL,
            kind TEXT NOT NULL, idem TEXT UNIQUE NOT NULL, status TEXT NOT NULL,
            PRIMARY KEY(id,turn,pos)
        );
        CREATE TABLE IF NOT EXISTS pending(
            id TEXT PRIMARY KEY REFERENCES cases(id), turn TEXT NOT NULL, body BLOB NOT NULL
        );
        CREATE TABLE IF NOT EXISTS contact_links(
            id TEXT PRIMARY KEY REFERENCES cases(id), contact TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS suppressions(
            contact TEXT PRIMARY KEY, at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS consent_requests(
            contact TEXT PRIMARY KEY, id TEXT NOT NULL REFERENCES cases(id), at TEXT NOT NULL,
            acknowledged INTEGER NOT NULL DEFAULT 0, staged_turn TEXT
        );
        CREATE INDEX IF NOT EXISTS contact_lookup ON contact_links(contact);
        CREATE TABLE IF NOT EXISTS retry_queue(
            id TEXT PRIMARY KEY REFERENCES cases(id), due REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS retry_attempts(
            id TEXT PRIMARY KEY REFERENCES cases(id), attempts INTEGER NOT NULL DEFAULT 0, since REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS action_holds(
            id TEXT PRIMARY KEY REFERENCES cases(id), reason TEXT NOT NULL, at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS case_due ON cases(reminder_due,escalates_at);
        CREATE INDEX IF NOT EXISTS event_case ON events(id,seq);
        CREATE INDEX IF NOT EXISTS message_case ON messages(id,seq);
        """)
        consent_columns = {r["name"] for r in con.execute("PRAGMA table_info(consent_requests)")}
        if "acknowledged" not in consent_columns:
            con.execute(
                "ALTER TABLE consent_requests ADD COLUMN acknowledged INTEGER NOT NULL DEFAULT 0"
            )
        if "staged_turn" not in consent_columns:
            con.execute("ALTER TABLE consent_requests ADD COLUMN staged_turn TEXT")
        con.execute(
            "CREATE INDEX IF NOT EXISTS consent_unstaged "
            "ON consent_requests(acknowledged,staged_turn,at)"
        )
        # Legacy versions stored a second plain-text projection. Make the
        # encrypted transcript the sole content copy on any upgraded database.
        con.execute("PRAGMA secure_delete=ON")
        purged = con.execute(
            "UPDATE messages SET visible=? WHERE visible!=?",
            (ENCRYPTED_TRANSCRIPT, ENCRYPTED_TRANSCRIPT),
        ).rowcount
        if purged:
            con.commit()
            con.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()

    def seal(value):
        return cipher.encrypt(compact(value).encode())

    def unseal(value):
        return json.loads(cipher.decrypt(value))

    def log_event(con, ident, event, **detail):
        con.execute(
            "INSERT INTO events(id,type,at,detail) VALUES(?,?,?,?)",
            (ident, event, utc(), compact(detail)),
        )

    def save_message(con, ident, role, text, address=False):
        visible = ENCRYPTED_TRANSCRIPT
        con.execute(
            "INSERT INTO messages(id,role,at,body,visible) VALUES(?,?,?,?,?)",
            (ident, role, utc(), seal(text), visible),
        )
        log_event(con, ident, f"message.{role}")

    def factory(key, *, background=False):
        client = app.config["TMS_FACTORY"](key, base_url=app.config["TMS_BASE_URL"])
        if isinstance(client, TMSClient):
            client.background = background
            if has_request_context() and not background:
                deadline = getattr(g, "tms_deadline", None)
                if deadline is not None:
                    client.limit_operation_until(deadline - 0.5)
        return client

    def read_case(identifier, by="id"):
        assert by in {"id", "token"}
        with db() as con:
            row = con.execute(f"SELECT * FROM cases WHERE {by}=?", (identifier,)).fetchone()
        if row is None:
            abort(404)
        return row

    def require_ops():
        key = app.config["OPS_TOKEN"]
        if key and not hmac.compare_digest(
            request.headers.get("Authorization", "").encode("utf-8"),
            f"Bearer {key}".encode("utf-8"),
        ):
            abort(401)

    def require_eval():
        if not app.config["ENABLE_EVAL_HOOKS"]:
            abort(404)

    def payload():
        if not request.is_json:
            abort(415, "A JSON request body is required.")

        def unique(pairs):
            obj = {}
            for key, value in pairs:
                if key in obj:
                    raise ValueError("duplicate field")
                obj[key] = value
            return obj

        def nonfinite(value):
            raise ValueError("non-finite number")

        try:
            result = json.loads(
                request.get_data(cache=False), object_pairs_hook=unique, parse_constant=nonfinite
            )
        except (ValueError, RecursionError):
            abort(400, "Invalid JSON body.")
        if not isinstance(result, dict):
            abort(400)
        return result

    def customer_text():
        val = payload().get("text")
        if not isinstance(val, str) or not val.strip() or len(val) > 1500:
            abort(400, "Text must be 1–1500 characters.")
        return val.strip()

    def contact_for(key, event):
        raw = re.sub(r"\D", "", str((event.get("customer") or {}).get("phone") or ""))
        subject = "phone:" + raw[-10:] if len(raw) >= 10 else "awb:" + event["awb"]
        return hmac.new(key.encode(), subject.encode(), "sha256").hexdigest()

    def suppressed(con, ident):
        return (
            con.execute(
                "SELECT 1 FROM contact_links JOIN suppressions USING(contact) WHERE id=?", (ident,)
            ).fetchone()
            is not None
        )

    def record_stop(ident):
        # Commit STOP before waiting on the per-case lock. An older turn may
        # be in TMS while its next HTTP retry has not yet been dispatched.
        with db() as con:
            con.execute("BEGIN IMMEDIATE")
            link = con.execute("SELECT contact FROM contact_links WHERE id=?", (ident,)).fetchone()
            if link:
                contact = link["contact"]
            else:
                row = con.execute("SELECT awb,secret FROM cases WHERE id=?", (ident,)).fetchone()
                if not row:
                    abort(404)
                contact = contact_for(unseal(row["secret"]), {"awb": row["awb"]})
                con.execute("INSERT INTO contact_links VALUES(?,?)", (ident, contact))
            accepted = con.execute(
                "SELECT id,acknowledged FROM consent_requests WHERE contact=?", (contact,)
            ).fetchone()
            if accepted:
                return accepted["id"] == ident and not accepted["acknowledged"]
            if con.execute("SELECT 1 FROM suppressions WHERE contact=?", (contact,)).fetchone():
                return False
            now = utc()
            con.execute(
                "INSERT INTO consent_requests(contact,id,at) VALUES(?,?,?)", (contact, ident, now)
            )
            con.execute("INSERT INTO suppressions VALUES(?,?)", (contact, now))
            log_event(con, ident, "consent.revoked")
            return True

    def new_case(client, key, event, scope, opted_out=None):
        awb = event["awb"]
        ndr_id = str(event.get("ndr_id") or awb)
        fingerprint = scope + "|" + ndr_id
        contact = contact_for(key, event)
        with lock(fingerprint):
            with db() as con:
                existing = con.execute(
                    "SELECT id FROM cases WHERE scope=? AND ndr_id=?", (scope, ndr_id)
                ).fetchone()
                if existing:
                    return existing["id"]
            if opted_out is None:
                opted_out = bool(client.get_shipment(awb).get("opted_out"))
            lang = str((event.get("customer") or {}).get("preferred_language") or "en")
            lang = {"english": "en", "tamil": "ta", "hindi": "hi"}.get(lang.lower(), lang.lower())
            if lang not in {"en", "hinglish", "hi", "ta"}:
                lang = "en"
            reason = str(event.get("reason_code") or "CUSTOMER_NOT_REACHABLE")
            city = str((event.get("address") or {}).get("city") or "")
            ident, token = secrets.token_urlsafe(18), secrets.token_urlsafe(28)
            now = utc()
            with db() as con:
                con.execute("BEGIN IMMEDIATE")
                if opted_out:
                    con.execute("INSERT OR IGNORE INTO suppressions VALUES(?,?)", (contact, now))
                opted_out = bool(
                    opted_out
                    or con.execute(
                        "SELECT 1 FROM suppressions WHERE contact=?", (contact,)
                    ).fetchone()
                )
                state = {
                    "reason": reason,
                    "language": lang,
                    "city": city,
                    "status": "opted_out" if opted_out else "open",
                }
                con.execute(
                    """INSERT INTO cases(id,token,scope,ndr_id,awb,brand,reason,language,city,mode,status,owner,created_at,
                    updated_at,resolved_at,reminder_due,secret,state) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        ident,
                        token,
                        scope,
                        ndr_id,
                        awb,
                        str(event.get("brand") or "Pilot"),
                        reason,
                        lang,
                        city,
                        str(event.get("payment_mode") or "cod"),
                        state["status"],
                        "agent",
                        now,
                        now,
                        now if opted_out else None,
                        None if opted_out else time.time() + app.config["REMINDER_SECONDS"],
                        seal(key),
                        seal(state),
                    ),
                )
                con.execute("INSERT INTO contact_links VALUES(?,?)", (ident, contact))
                log_event(
                    con, ident, "ndr.received", reason=reason, attempt=event.get("attempt_no")
                )
                if opted_out:
                    log_event(con, ident, "outreach.suppressed", reason="existing_opt_out")
                else:
                    save_message(con, ident, "agent", policy.start(reason, lang))
            return ident

    def hold(con, ident, reason):
        con.execute("DELETE FROM retry_queue WHERE id=?", (ident,))
        con.execute("INSERT OR REPLACE INTO action_holds VALUES(?,?,?)", (ident, reason, utc()))
        con.execute("UPDATE cases SET owner='human',updated_at=? WHERE id=?", (utc(), ident))
        log_event(con, ident, "case.review_required", reason=reason)

    def intent_hint(previous, result, text):
        state = result["state"]
        if (
            intent_mode == "off"
            or state.get("outcome") != "redirect"
            or result.get("actions")
            or result.get("check_pincode")
            or any(
                s.get(k)
                for s in (previous, state)
                for k in ("pending", "collecting", "draft", "need")
            )
            or policy.affirms(policy._norm(text))
            or policy.denies(policy._norm(text))
            or CONTACT.search(text)
            or ADDRESS.search(text)
            or any(c.isdigit() for c in text)
        ):
            return None
        try:
            prediction = intent_model.classify(text)
        except Exception as exc:
            logging.warning("Local intent classifier unavailable (%s).", type(exc).__name__)
            return None
        label = prediction.label if prediction else None
        if isinstance(label, str) and label in INTENT_HINTS:
            return label
        return None

    def action_hold_reason(con, ident, kind, args):
        if kind == "opt_out":
            return None
        if (
            suppressed(con, ident)
            or con.execute("SELECT 1 FROM action_holds WHERE id=?", (ident,)).fetchone()
        ):
            return "consent_suppressed_or_superseded"
        if kind == "reattempt":
            day = date.fromisoformat(args["date"])
            today = app.config["TODAY_IST"]()
            if not today <= day <= today + timedelta(days=3) or day.weekday() == 6:
                return "previous_slot_expired"
        return None

    def drive_pending(row, pending, client):
        ident = row["id"]
        result = unseal(pending["body"])
        turn = pending["turn"]
        for pos, action in enumerate(result.get("actions") or []):
            kind, args = action["kind"], action.get("payload", {})
            idem = "ndr-" + digest(f"{row['scope']}:{row['ndr_id']}:{turn}:{pos}:{kind}")
            with db() as con:
                blocked = action_hold_reason(con, ident, kind, args)
                if blocked:
                    hold(con, ident, blocked)
                    return []
                x = con.execute(
                    "SELECT status FROM writes WHERE id=? AND turn=? AND pos=?", (ident, turn, pos)
                ).fetchone()
                if x and x["status"] == "applied":
                    continue
                if not x:
                    con.execute(
                        "INSERT INTO writes VALUES(?,?,?,?,?,?)",
                        (ident, turn, pos, kind, idem, "started"),
                    )
                    log_event(con, ident, "tms.intent", action=kind)
            guard_enabled = isinstance(client, TMSClient) and kind != "opt_out"
            if guard_enabled:
                old_guard = client.before_attempt

                def consent_before_attempt():
                    if old_guard:
                        old_guard()
                    with db() as con:
                        late_blocked = action_hold_reason(con, ident, kind, args)
                    if late_blocked:
                        raise ActionHeld(late_blocked)

                client.before_attempt = consent_before_attempt
            try:
                getattr(client, kind)(row["awb"], **args, key=idem)
            except ActionHeld as exc:
                with db() as con:
                    hold(con, ident, exc.hold_reason)
                return []
            except TmsError as exc:
                with db() as con:
                    log_event(con, ident, "tms.unconfirmed", action=kind, retryable=exc.transient)
                    if not exc.transient and kind != "opt_out" and x:
                        hold(con, ident, "tms_replay_rejected_after_uncertain_attempt")
                    elif not exc.transient and kind != "opt_out":
                        current = unseal(row["state"])
                        current.update(status="escalated", outcome="tms_rejected")
                        con.execute(
                            "UPDATE cases SET status='escalated',owner='human',state=?,updated_at=? WHERE id=?",
                            (seal(current), utc(), ident),
                        )
                        con.execute("UPDATE writes SET status='rejected' WHERE idem=?", (idem,))
                        con.execute("DELETE FROM pending WHERE id=?", (ident,))
                        con.execute("DELETE FROM retry_queue WHERE id=?", (ident,))
                        con.execute("DELETE FROM retry_attempts WHERE id=?", (ident,))
                        log_event(con, ident, "case.escalated", reason="tms_rejection")
                raise
            finally:
                if guard_enabled:
                    client.before_attempt = old_guard
            with db() as con:
                con.execute("UPDATE writes SET status='applied' WHERE idem=?", (idem,))
                log_event(con, ident, "tms.applied", action=kind)
        reply = result.get("reply") or ""
        updated = result["state"]
        status = updated.get("status", "open")
        mode = (
            "prepaid"
            if any(a["kind"] == "payment_mode" for a in result.get("actions", []))
            else row["mode"]
        )
        recovered = row["recovered"] or any(
            a["kind"] in {"reattempt", "address", "payment_mode"} for a in result.get("actions", [])
        )
        confirmed_stop = any(a["kind"] == "opt_out" for a in result.get("actions", []))
        with db() as con:
            con.execute(
                """UPDATE cases SET state=?,status=?,language=?,updated_at=?,mode=?,recovered=?,
                resolved_at=CASE WHEN ? THEN COALESCE(resolved_at,?) ELSE resolved_at END
                WHERE id=?""",
                (
                    seal(updated),
                    status,
                    updated.get("language", row["language"]),
                    utc(),
                    mode,
                    int(recovered),
                    int(status in DONE or status == "awaiting_payment"),
                    utc(),
                    ident,
                ),
            )
            if confirmed_stop:
                con.execute("UPDATE consent_requests SET acknowledged=1 WHERE id=?", (ident,))
            if suppressed(con, ident) and status != "opted_out":
                reply = ""
                con.execute(
                    "UPDATE cases SET status='opted_out',reminder_due=NULL,escalates_at=NULL WHERE id=?",
                    (ident,),
                )
            if reply:
                save_message(
                    con,
                    ident,
                    "agent",
                    reply,
                    address=row["reason"] == "ADDRESS_ISSUE"
                    and bool(re.search(r"\b\d{6}\b", reply)),
                )
            if status == "escalated":
                con.execute("UPDATE cases SET owner='human' WHERE id=?", (ident,))
                log_event(con, ident, "case.escalated", reason="policy")
            con.execute("DELETE FROM pending WHERE id=?", (ident,))
            con.execute("DELETE FROM retry_queue WHERE id=?", (ident,))
            con.execute("DELETE FROM retry_attempts WHERE id=?", (ident,))
        return [{"text": reply}] if reply else []

    def mutate(ident, text):
        is_stop = bool(STOP.fullmatch(text) or re.search(policy.STOP, policy._norm(text), re.I))
        if is_stop and not record_stop(ident):
            return []
        with lock(ident):
            row = read_case(ident)
            with db() as con:
                pending = con.execute("SELECT * FROM pending WHERE id=?", (ident,)).fetchone()
                contact_suppressed = suppressed(con, ident)
                blocked_intent = (
                    con.execute("SELECT 1 FROM action_holds WHERE id=?", (ident,)).fetchone()
                    is not None
                )
            client = factory(unseal(row["secret"]))
            if pending:
                recorded = unseal(pending["body"])
                already_stop = any(a["kind"] == "opt_out" for a in recorded.get("actions", []))
                if already_stop or (
                    not is_stop and recorded.get("input") == text and not blocked_intent
                ):
                    return drive_pending(row, pending, client)
                if not is_stop:
                    with db() as con:
                        save_message(con, ident, "customer", text)
                        hold(con, ident, "new_reply_during_uncertain_write")
                        notice = policy.msg("handoff", row["language"])
                        if not contact_suppressed:
                            save_message(con, ident, "agent", notice)
                    return [{"text": notice}] if not contact_suppressed else []
                # A STOP supersedes unsent writes; already applied effects remain visible.
                with db() as con:
                    con.execute("DELETE FROM pending WHERE id=?", (ident,))
                    con.execute("DELETE FROM action_holds WHERE id=?", (ident,))
                    con.execute("DELETE FROM retry_attempts WHERE id=?", (ident,))
                    log_event(con, ident, "tms.pending_superseded", reason="opt_out")
            if not is_stop and (contact_suppressed or row["status"] in TERMINAL):
                return []
            if is_stop:
                # The same source can submit again while first STOP waits on
                # the earlier turn; recheck after acquiring its case lock.
                with db() as con:
                    ack = con.execute(
                        "SELECT acknowledged FROM consent_requests WHERE id=? LIMIT 1", (ident,)
                    ).fetchone()
                if ack and ack["acknowledged"]:
                    return []
            previous = unseal(row["state"])
            if is_stop and previous.get("status") == "opted_out":
                # A local terminal state is not proof of upstream opt-out.
                previous["status"] = "open"
            previous["today"] = app.config["TODAY_IST"]().isoformat()
            secret_address = row["reason"] == "ADDRESS_ISSUE" or bool(re.search(r"\b\d{6}\b", text))
            if row["owner"] == "human" and not is_stop:
                with db() as con:
                    save_message(con, ident, "customer", text, address=secret_address)
                    con.execute(
                        "UPDATE cases SET customer_replies=customer_replies+1,reminder_due=NULL,escalates_at=NULL,updated_at=? WHERE id=?",
                        (utc(), ident),
                    )
                return []
            result = policy.handle(
                previous,
                "STOP"
                if is_stop and not re.search(policy.STOP, policy._norm(text), re.I)
                else text,
            )
            hint = None if is_stop else intent_hint(previous, result, text)
            if hint and intent_mode == "clarify":
                # Keep the deterministic state and actions byte-for-byte:
                # model output never becomes a field, permission or write.
                result = {
                    **result,
                    "reply": policy.msg(INTENT_HINTS[hint], result["state"]["language"]),
                }
            if result.get("check_pincode"):
                p = client.pincode(result["check_pincode"])
                if not (p.get("valid") and p.get("serviceable")):
                    result = policy.serviceability_rejected(result["state"])
            turn = secrets.token_hex(12)
            result["input"] = text
            with db() as con:
                save_message(con, ident, "customer", text, address=secret_address)
                if hint:
                    log_event(con, ident, "intent.hint", label=hint, mode=intent_mode)
                con.execute(
                    "UPDATE cases SET customer_replies=customer_replies+1,reminder_due=NULL,escalates_at=NULL,updated_at=? WHERE id=?",
                    (utc(), ident),
                )
                con.execute("INSERT INTO pending VALUES(?,?,?)", (ident, turn, seal(result)))
                if result.get("actions"):
                    now = time.time()
                    con.execute("INSERT OR REPLACE INTO retry_queue VALUES(?,?)", (ident, now + 30))
                    con.execute(
                        "INSERT OR REPLACE INTO retry_attempts VALUES(?,?,?)", (ident, 0, now)
                    )
                if is_stop:
                    con.execute(
                        "UPDATE cases SET status='opted_out',reminder_due=NULL,escalates_at=NULL WHERE id=?",
                        (ident,),
                    )
                    con.execute(
                        "UPDATE consent_requests SET staged_turn=? WHERE id=?", (turn, ident)
                    )
            return drive_pending(row, {"turn": turn, "body": seal(result)}, client)

    def serialize_case(row):
        return {
            **{
                name: row[name]
                for name in (
                    "id",
                    "awb",
                    "brand",
                    "reason",
                    "language",
                    "status",
                    "created_at",
                    "updated_at",
                    "resolved_at",
                )
            },
            "mode": row["owner"],
            "owner": row["owner"],
            "payment_mode": row["mode"],
            "rescued": bool(row["recovered"]),
        }

    def messages(ident, *, raw):
        with db() as con:
            rows = list(con.execute("SELECT * FROM messages WHERE id=? ORDER BY seq", (ident,)))
        return [
            {"role": r["role"], "at": r["at"], "text": unseal(r["body"]) if raw else r["visible"]}
            for r in rows
        ]

    # Lock prevents overlapping poll runs and ensures a failed page cannot duplicate existing NDRs.
    sync_lock = threading.Lock()

    def sync():
        key = app.config["TMS_API_KEY"]
        if not key:
            raise RuntimeError("TMS_API_KEY is not configured")
        if not sync_lock.acquire(blocking=False):
            return {"created": 0, "busy": True}
        made = 0
        try:
            client, scope = factory(key, background=True), "ops-" + digest(key)
            for event in client.list_ndr():
                with db() as con:
                    existing = con.execute(
                        "SELECT 1 FROM cases WHERE scope=? AND ndr_id=?",
                        (scope, str(event.get("ndr_id") or event["awb"])),
                    ).fetchone()
                if existing:
                    continue
                # Only opt-outs require a shipment read: for the rest the NDR payload
                # may explicitly give a known false; absence fails safe and is checked.
                new_case(client, key, event, scope, event.get("opted_out"))
                made += 1
            return {"created": made}
        finally:
            sync_lock.release()

    def timers(now=None):
        now = time.time() if now is None else now
        with db() as con:
            ids = [
                r["id"]
                for r in con.execute(
                    "SELECT id FROM cases WHERE customer_replies=0 AND owner='agent' AND (reminder_due<=? OR escalates_at<=?)",
                    (now, now),
                )
            ]
        for ident in ids:
            with lock(ident), db() as con:
                row = con.execute("SELECT * FROM cases WHERE id=?", (ident,)).fetchone()
                if (
                    row["customer_replies"]
                    or row["status"] in TERMINAL
                    or row["owner"] != "agent"
                    or suppressed(con, ident)
                ):
                    continue
                if (
                    row["reminder_due"] is not None
                    and row["reminder_due"] <= now
                    and not row["reminder_sent"]
                ):
                    save_message(con, ident, "agent", policy.reminder(row["language"]))
                    log_event(con, ident, "outreach.reminder")
                    con.execute(
                        "UPDATE cases SET reminder_sent=1,reminder_due=NULL,escalates_at=?,updated_at=? WHERE id=?",
                        (now + app.config["ESCALATION_SECONDS"], utc(), ident),
                    )
                elif row["escalates_at"] is not None and row["escalates_at"] <= now:
                    con.execute(
                        "UPDATE cases SET status='escalated',owner='human',escalates_at=NULL,updated_at=? WHERE id=?",
                        (utc(), ident),
                    )
                    log_event(con, ident, "case.escalated", reason="no_reply")

    def recover_unstaged_consent(now):
        # The live handler normally stages immediately after acquiring the case
        # lock. After a grace period, recover any STOP receipt that survived a
        # restart before that transaction. Only the original AWB is eligible.
        cutoff = (
            datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=now - 15)
        ).isoformat(timespec="milliseconds")
        with db() as con:
            ids = [
                r["id"]
                for r in con.execute(
                    "SELECT id FROM consent_requests WHERE acknowledged=0 AND staged_turn IS NULL "
                    "AND at<=? ORDER BY at LIMIT 4",
                    (cutoff,),
                )
            ]
        for ident in ids:
            with lock(ident), db() as con:
                con.execute("BEGIN IMMEDIATE")
                if not con.execute(
                    "SELECT 1 FROM consent_requests WHERE id=? "
                    "AND acknowledged=0 AND staged_turn IS NULL",
                    (ident,),
                ).fetchone():
                    continue
                row = con.execute("SELECT state FROM cases WHERE id=?", (ident,)).fetchone()
                pending = con.execute(
                    "SELECT turn,body FROM pending WHERE id=?", (ident,)
                ).fetchone()
                if pending:
                    recorded = unseal(pending["body"])
                    if any(a["kind"] == "opt_out" for a in recorded.get("actions", [])):
                        # An earlier build could have staged without this marker.
                        # Adopt its stable key, queue and retry budget unchanged.
                        con.execute(
                            "UPDATE consent_requests SET staged_turn=? WHERE id=?",
                            (pending["turn"], ident),
                        )
                        continue
                    con.execute("DELETE FROM pending WHERE id=?", (ident,))
                    log_event(con, ident, "tms.pending_superseded", reason="opt_out")
                prior = unseal(row["state"])
                if prior.get("status") == "opted_out":
                    prior["status"] = "open"
                result = policy.handle(prior, "STOP")
                # No synthetic customer message, acknowledgement, reminder or
                # other outreach is delivered by crash recovery.
                result.update(reply="", input="STOP")
                turn = secrets.token_hex(12)
                con.execute("DELETE FROM action_holds WHERE id=?", (ident,))
                con.execute("INSERT INTO pending VALUES(?,?,?)", (ident, turn, seal(result)))
                con.execute("INSERT OR REPLACE INTO retry_queue VALUES(?,?)", (ident, now))
                con.execute("INSERT OR REPLACE INTO retry_attempts VALUES(?,?,?)", (ident, 0, now))
                con.execute(
                    "UPDATE cases SET status='opted_out',reminder_due=NULL,escalates_at=NULL "
                    "WHERE id=?",
                    (ident,),
                )
                con.execute("UPDATE consent_requests SET staged_turn=? WHERE id=?", (turn, ident))
                log_event(con, ident, "consent.recovered")

    def replay_due(now=None):
        now = time.time() if now is None else now
        recover_unstaged_consent(now)
        with db() as con:
            ids = [
                r["id"]
                for r in con.execute(
                    "SELECT id FROM retry_queue WHERE due<=? ORDER BY due LIMIT 4", (now,)
                )
            ]
        for ident in ids:
            with lock(ident):
                row = read_case(ident)
                with db() as con:
                    pending = con.execute("SELECT * FROM pending WHERE id=?", (ident,)).fetchone()
                    if not pending:
                        con.execute("DELETE FROM retry_queue WHERE id=?", (ident,))
                        continue
                    budget = con.execute(
                        "SELECT attempts,since FROM retry_attempts WHERE id=?", (ident,)
                    ).fetchone()
                    if budget and (budget["attempts"] >= 3 or now - budget["since"] > 600):
                        hold(con, ident, "tms_uncertain_retry_budget_exhausted")
                        continue
                    con.execute(
                        "UPDATE retry_attempts SET attempts=attempts+1 WHERE id=?", (ident,)
                    )
                    con.execute("UPDATE retry_queue SET due=? WHERE id=?", (now + 60, ident))
                try:
                    drive_pending(row, pending, factory(unseal(row["secret"])))
                except TmsError:
                    continue

    app.extensions["dellivery"] = {"timers": timers, "sync": sync, "replay_due": replay_due}

    @app.errorhandler(TmsError)
    def upstream(_error):
        return (
            jsonify(error="TMS couldn't confirm the operation; please retry."),
            503,
            {"Retry-After": "2"},
        )

    @app.errorhandler(HTTPException)
    def http_error(error):
        if request.path.startswith("/api/"):
            return jsonify(error=error.description), error.code
        return error

    @app.errorhandler(Exception)
    def unexpected_error(exc):
        # No traceback, request path, body, headers, or exception message.
        logging.error("Unexpected application error (%s).", type(exc).__name__)
        return jsonify(error="Unexpected server error."), 500

    @app.after_request
    def protect(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        if request.path.startswith(("/api/", "/chat/")):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/")
    def page():
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/chat/<token>")
    def chat(token):
        read_case(token, "token")
        return send_from_directory(app.static_folder, "customer.html")

    @app.get("/health")
    def health():
        with db() as con:
            con.execute("SELECT 1").fetchone()
        return jsonify(status="ok")

    @app.post("/api/eval/conversations")
    def eval_new():
        require_eval()
        data = payload()
        awb, key = data.get("awb"), data.get("tms_api_key")
        if (
            not isinstance(awb, str)
            or not AWB.fullmatch(awb)
            or not isinstance(key, str)
            or not (1 <= len(key) <= 256)
            or re.search(r"[\r\n]", key)
        ):
            abort(400, "Valid awb and tms_api_key are required.")
        client = factory(key)
        event = client.get_ndr(awb)
        if not event:
            abort(404, "No open NDR for this AWB.")
        ident = new_case(client, key, event, "eval-" + digest(key))
        with db() as con:
            blocked = suppressed(con, ident)
        opening = [] if blocked else [{"text": m["text"]} for m in messages(ident, raw=True)[:1]]
        return jsonify(conversation_id=ident, messages=opening)

    @app.post("/api/eval/conversations/<ident>/messages")
    def eval_message(ident):
        require_eval()
        if not read_case(ident)["scope"].startswith("eval-"):
            abort(404)
        return jsonify(messages=mutate(ident, customer_text()))

    @app.get("/api/customer/<token>")
    def get_customer(token):
        row = read_case(token, "token")
        return jsonify(
            brand=row["brand"],
            status=row["status"],
            language=row["language"],
            messages=messages(row["id"], raw=True),
        )

    @app.post("/api/customer/<token>/messages")
    def send_customer(token):
        return jsonify(messages=mutate(read_case(token, "token")["id"], customer_text()))

    @app.get("/api/ops/cases")
    def get_cases():
        require_ops()
        query, vals = "SELECT * FROM cases WHERE scope LIKE 'ops-%'", []
        for param, col in (
            ("status", "status"),
            ("reason", "reason"),
            ("owner", "owner"),
            ("mode", "owner"),
            ("language", "language"),
        ):
            val = request.args.get(param, "")[:100]
            if val and val != "all":
                query += f" AND {col}=?"
                vals.append(val)
        q = request.args.get("q", "").strip()[:80]
        if q:
            query += " AND (lower(awb) LIKE ? OR lower(brand) LIKE ?)"
            vals.extend(["%" + q.lower() + "%"] * 2)
        with db() as con:
            limit = min(500, max(1, request.args.get("limit", 100, type=int)))
            offset = min(1_000_000, max(0, request.args.get("offset", 0, type=int)))
            total = con.execute("SELECT COUNT(*) FROM (" + query + ")", vals).fetchone()[0]
            rows = list(
                con.execute(
                    query + " ORDER BY updated_at DESC,id DESC LIMIT ? OFFSET ?",
                    [*vals, limit, offset],
                )
            )
        return jsonify(
            cases=[serialize_case(r) for r in rows],
            total=total,
            has_more=offset + len(rows) < total,
        )

    def ops_case(ident):
        row = read_case(ident)
        if not row["scope"].startswith("ops-"):
            abort(404)
        return row

    @app.get("/api/ops/cases/<ident>")
    def get_ops_case(ident):
        require_ops()
        row = ops_case(ident)
        with db() as con:
            timeline = [
                {"type": r["type"], "at": r["at"], "detail": json.loads(r["detail"])}
                for r in con.execute("SELECT * FROM events WHERE id=? ORDER BY seq", (ident,))
            ]
        return jsonify(
            **serialize_case(row),
            messages=messages(ident, raw=True),
            timeline=timeline,
            customer_url=f"/chat/{row['token']}",
        )

    @app.get("/api/ops/cases/<ident>/tms-review")
    def tms_review(ident):
        """Fetch current operational state, never replay or mark an uncertain write as applied."""
        require_ops()
        row = ops_case(ident)
        result = factory(unseal(row["secret"])).get_shipment(row["awb"])
        with db() as con:
            journal = [
                dict(r)
                for r in con.execute(
                    "SELECT kind,status FROM writes WHERE id=? ORDER BY rowid", (ident,)
                )
            ]
            held = con.execute("SELECT reason,at FROM action_holds WHERE id=?", (ident,)).fetchone()
            log_event(con, ident, "ops.tms_review_checked")
        nxt = result.get("next_attempt") or {}
        return jsonify(
            status=result.get("status"),
            opted_out=bool(result.get("opted_out")),
            payment_mode=result.get("payment_mode"),
            next_attempt={k: nxt[k] for k in ("date", "slot") if k in nxt},
            timeline=[
                {k: e[k] for k in ("at", "event") if k in e} for e in result.get("timeline", [])
            ],
            write_journal=journal,
            review=dict(held) if held else None,
        )

    @app.post("/api/ops/cases/<ident>/takeover")
    def takeover(ident):
        require_ops()
        active = payload().get("active")
        if not isinstance(active, bool):
            abort(400)
        with lock(ident):
            row = ops_case(ident)
            if row["status"] in TERMINAL:
                abort(409, "Case has closed.")
            with db() as con:
                if (
                    not active
                    and con.execute("SELECT 1 FROM action_holds WHERE id=?", (ident,)).fetchone()
                ):
                    abort(
                        409, "Resolve the uncertain TMS action manually before returning the case."
                    )
                con.execute(
                    "UPDATE cases SET owner=?,updated_at=? WHERE id=?",
                    ("human" if active else "agent", utc(), ident),
                )
                log_event(con, ident, "ops.takeover" if active else "ops.released")
        return jsonify(**serialize_case(ops_case(ident)))

    @app.post("/api/ops/cases/<ident>/messages")
    def send_ops(ident):
        require_ops()
        text = customer_text()
        if re.search(
            r"\b(refund|discount|free\s+(?:delivery|shipping))\b|रिफंड|छूट|தள்ளுபடி", text, re.I
        ):
            abort(400, "Refund and discount messages are not permitted in this pilot.")
        with lock(ident):
            row = ops_case(ident)
            if row["status"] in TERMINAL or row["owner"] != "human":
                abort(409, "Take over an open case first.")
            with db() as con:
                con.execute("BEGIN IMMEDIATE")
                if suppressed(con, ident):
                    abort(409, "Customer opted out.")
                save_message(con, ident, "human", text)
                con.execute("UPDATE cases SET updated_at=? WHERE id=?", (utc(), ident))
        return jsonify(messages=[{"text": text}])

    @app.get("/api/ops/metrics")
    def metrics():
        require_ops()
        with db() as con:
            rows = list(
                con.execute(
                    "SELECT c.*, EXISTS(SELECT 1 FROM messages m WHERE m.id=c.id AND m.role='agent') AS contacted FROM cases c WHERE scope LIKE 'ops-%'"
                )
            )
        contacted = sum(r["contacted"] for r in rows)
        resolved = [r for r in rows if r["resolved_at"]]
        rescued = sum(r["recovered"] for r in rows)
        durations = [
            (
                datetime.fromisoformat(r["resolved_at"]) - datetime.fromisoformat(r["created_at"])
            ).total_seconds()
            / 60
            for r in resolved
        ]
        return jsonify(
            contacted=contacted,
            resolved=len(resolved),
            rescued=rescued,
            rescued_pct=round(100 * rescued / contacted, 1) if contacted else 0,
            median_minutes=round(statistics.median(durations), 1) if durations else None,
        )

    @app.post("/api/ops/sync")
    def sync_api():
        require_ops()
        if not app.config["TMS_API_KEY"]:
            abort(409, "Configure TMS_API_KEY before syncing.")
        if not app.extensions["dellivery"].get("sync_thread", False):
            app.extensions["dellivery"]["sync_thread"] = True

            def one_sync():
                try:
                    sync()
                except (TmsError, RuntimeError):
                    logging.warning("Sandbox NDR sync did not complete.")
                finally:
                    app.extensions["dellivery"]["sync_thread"] = False

            threading.Thread(target=one_sync, daemon=True, name="ops-sync").start()
        return jsonify(status="scheduled"), 202

    if not app.testing:
        # Gunicorn runs one process; HTTP requests continue while these I/O workers wait.
        def timer_loop():
            while True:
                try:
                    timers()
                except Exception:
                    logging.warning("Reminder sweep did not complete.")
                time.sleep(10)

        threading.Thread(target=timer_loop, daemon=True, name="reminders").start()

        def replay_loop():
            while True:
                try:
                    replay_due()
                except Exception:
                    logging.warning("Pending TMS reconciliation did not complete.")
                time.sleep(15)

        threading.Thread(target=replay_loop, daemon=True, name="tms-reconcile").start()
        if app.config["ENABLE_POLLING"] and app.config["TMS_API_KEY"]:

            def poll_loop():
                while True:
                    try:
                        sync()
                    except (TmsError, RuntimeError):
                        logging.warning("Sandbox NDR poll did not complete.")
                    time.sleep(max(15, app.config["POLL_SECONDS"]))

            threading.Thread(target=poll_loop, daemon=True, name="tms-poll").start()
    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=int(os.getenv("PORT", "8000")), threaded=True)
