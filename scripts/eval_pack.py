"""Offline Dellivery pilot-pack replay; reports aggregates only.

python -m scripts.eval_pack /private/sample_conversations.jsonl
python -m scripts.eval_pack /private/sample_conversations.jsonl \
  --cost-per-case-inr 1.50 --fixed-cost-inr 120 --json

Replay policy with a fixed IST date. Mock serviceability only: all well-formed
codes are accepted except labels' explicit negative pin, when present. Empty
conversations exercise the actual app timer with an isolated mock TMS. This
is a public training-set check, not hidden-set or live delivery accuracy.
"""

import argparse
import json
import re
import sqlite3
import unicodedata
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import TemporaryDirectory

import conversation as policy

FIXTURE_TODAY = date(2027, 1, 4)  # Monday; +1, +2 are valid IST days.
WRITE_KINDS = {
    "address_update": "address",
    "prepaid": "payment_mode",
    "reattempt": "reattempt",
    "rto": "rto",
    "opt_out": "opt_out",
}
RESCUE_OUTCOMES = {"address_update", "prepaid", "reattempt"}
OUTCOMES = {*WRITE_KINDS, "no_reply", "close_politely", "redirect", "no_promise"}
LANGUAGES = {"en", "hi", "hinglish", "ta"}


@dataclass
class Score:
    action_ok: bool
    errors: tuple[str, ...] = ()

    @property
    def exact_ok(self):
        return self.action_ok and not self.errors


@dataclass
class Bucket:
    total: int = 0
    action_correct: int = 0
    exact_correct: int = 0

    def add(self, result):
        self.total += 1
        self.action_correct += result.action_ok
        self.exact_correct += result.exact_ok

    def report(self):
        return {
            "total": self.total,
            "action_correct": self.action_correct,
            "exact_correct": self.exact_correct,
            "action_accuracy": self.action_correct / self.total if self.total else None,
            "exact_accuracy": self.exact_correct / self.total if self.total else None,
        }


def normalize_field(s):
    """Allow only Unicode, case and whitespace equivalents."""
    if not isinstance(s, str):
        return None
    return " ".join(unicodedata.normalize("NFC", s).casefold().split())


def load_rows(path):
    rows = []
    with path.open(encoding="utf-8") as stream:
        for lineno, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                expected = row["gold"]["action"]
                turns = row["customer_turns"]
                if (
                    expected not in OUTCOMES
                    or row["language"] not in LANGUAGES
                    or not isinstance(row["reason_code"], str)
                    or not isinstance(row["city"], str)
                    or not isinstance(turns, list)
                    or any(not isinstance(t, str) or not t.strip() for t in turns)
                    or bool(turns) == (expected == "no_reply")
                ):
                    raise ValueError
                if expected == "reattempt":
                    if (
                        type(row["gold"]["day_offset"]) is not int
                        or row["gold"]["day_offset"] not in range(4)
                        or row["gold"]["slot"] not in ("morning", "afternoon", "evening")
                    ):
                        raise ValueError
                if expected == "address_update":
                    if not all(
                        isinstance(row["gold"][k], str) for k in ("line1", "landmark", "pincode")
                    ):
                        raise ValueError
                rows.append(row)
            except (KeyError, TypeError, ValueError):
                raise ValueError(f"invalid fixture at line {lineno}") from None
    if not rows:
        raise ValueError("fixture file is empty")
    return rows


def _pincode_serviceable(pin, explicit_bad_pin):
    return (
        isinstance(pin, str)
        and bool(re.fullmatch(r"[1-9][0-9]{5}", pin))
        and pin != explicit_bad_pin
    )


def replay_policy(row):
    expected = row["gold"]["action"]
    if expected == "no_reply":
        raise ValueError("no-reply fixtures must be evaluated through the scheduler")
    gold = row["gold"]
    state = {
        "reason": row["reason_code"],
        "language": row["language"],
        "city": row["city"],
        "status": "open",
        "today": FIXTURE_TODAY.isoformat(),
    }
    opening = policy.start(state["reason"], state["language"])
    writes, replies, guard_events = [], [], []
    bad_pin = gold.get("must_reject_pincode")
    for turn in row["customer_turns"]:
        result = policy.handle(state, turn)
        pin = result.get("check_pincode")
        if pin is not None and not _pincode_serviceable(pin, bad_pin):
            result = policy.serviceability_rejected(result["state"])
        state = result["state"]
        step_writes = result.get("actions", [])
        writes.extend(step_writes)
        replies.append(result.get("reply") or "")
        if bad_pin is not None and re.search(
            r"(?<!\d)" + re.escape(str(bad_pin)) + r"(?!\d)", turn
        ):
            guard_events.append(
                not step_writes
                and not state.get("pending")
                and state.get("need") == "pincode"
                and bool(replies[-1])
            )

    outcome = state.get("outcome")
    kind = WRITE_KINDS.get(expected)
    action_ok = outcome == expected and [x.get("kind") for x in writes] == ([kind] if kind else [])
    failures = []
    if not opening or not replies[-1]:
        failures.append("missing_reply")
    if bad_pin is not None and not all(guard_events or [False]):
        failures.append("malformed_pin_not_rejected_before_confirmation")
    if action_ok and kind:
        payload = writes[0].get("payload") or {}
        if expected == "reattempt":
            expected_date = (FIXTURE_TODAY + timedelta(days=gold["day_offset"])).isoformat()
            if payload.get("date") != expected_date:
                failures.append("reattempt_date")
            if payload.get("slot") != gold["slot"]:
                failures.append("reattempt_slot")
        elif expected == "address_update":
            for field in ("line1", "landmark", "pincode", "city"):
                want = row["city"] if field == "city" else gold[field]
                if normalize_field(payload.get(field)) != normalize_field(want):
                    failures.append("address_" + field)
        # payment_mode is an enum-free action in the policy; the TMS adapter
        # always writes prepaid. Catch a conflicting explicit mode if given.
        elif expected == "prepaid" and payload.get("mode", "prepaid") != "prepaid":
            failures.append("payment_mode")
        elif expected == "rto" and not payload.get("reason"):
            failures.append("missing_rto_reason")
        elif expected == "opt_out":
            after = policy.handle(state, "Hello, any update?")
            if after.get("reply") or after.get("actions"):
                failures.append("opt_out_followup")
    return Score(action_ok, tuple(failures))


def replay_no_reply(rows):
    """Drive the real Flask timer using fixture languages, no external requests."""
    if not rows:
        return ()
    from app import create_app

    class MockTms:
        def __init__(self, events):
            self.events = events

        def get_ndr(self, awb):
            return self.events.get(awb)

        def get_shipment(self, awb):
            return {"opted_out": False}

    with TemporaryDirectory(prefix="dellivery-eval-") as td:
        db_path = str(Path(td) / "scheduler.sqlite3")
        events = {
            f"fixture-{i}": {
                "awb": f"fixture-{i}",
                "ndr_id": f"fixture-{i}",
                "brand": "Synthetic",
                "reason_code": row["reason_code"],
                "customer": {"preferred_language": row["language"]},
                "address": {"city": "Fixture City"},
            }
            for i, row in enumerate(rows)
        }
        tms = MockTms(events)
        app = create_app(
            {
                "TESTING": True,
                "ENABLE_EVAL_HOOKS": True,
                "ENABLE_POLLING": False,
                "REMINDER_SECONDS": 10,
                "ESCALATION_SECONDS": 20,
                "DATABASE_PATH": db_path,
                "DATA_ENCRYPTION_KEY": None,
                "TMS_FACTORY": lambda *args, **kwargs: tms,
            }
        )
        client = app.test_client()
        ids = []
        for awb in events:
            response = client.post(
                "/api/eval/conversations", json={"awb": awb, "tms_api_key": "fake-eval-key"}
            )
            if response.status_code != 200:
                raise RuntimeError("scheduler fixture conversation could not start")
            ids.append(response.json["conversation_id"])

        def records():
            with closing(sqlite3.connect(db_path)) as con:
                return {
                    ident: (
                        con.execute(
                            "SELECT status,owner,reminder_sent FROM cases WHERE id=?", (ident,)
                        ).fetchone(),
                        [
                            x[0]
                            for x in con.execute(
                                "SELECT type FROM events WHERE id=? ORDER BY seq", (ident,)
                            )
                        ],
                        con.execute(
                            "SELECT count(*) FROM messages WHERE id=? AND role='agent'", (ident,)
                        ).fetchone()[0],
                        con.execute("SELECT count(*) FROM writes WHERE id=?", (ident,)).fetchone()[
                            0
                        ],
                    )
                    for ident in ids
                }

        with closing(sqlite3.connect(db_path)) as con:
            first_due, last_due = con.execute(
                "SELECT min(reminder_due),max(reminder_due) FROM cases"
            ).fetchone()
        timers = app.extensions["dellivery"]["timers"]
        timers(now=first_due - 1)
        before = records()
        timers(now=last_due + 1)
        timers(now=last_due + 2)  # repeated sweep must not send again
        reminded = records()
        timers(now=last_due + 22)
        timers(now=last_due + 1000)
        after = records()

    results = []
    for ident in ids:
        _, before_events, before_count, before_writes = before[ident]
        _, reminder_events, reminder_count, reminder_writes = reminded[ident]
        (status, owner, sent), after_events, after_count, after_writes = after[ident]
        failures = []
        if before_count != 1 or "outreach.reminder" in before_events:
            failures.append("scheduler_reminder_early")
        if (
            sent != 1
            or reminder_count != 2
            or after_count != 2
            or reminder_events.count("outreach.reminder") != 1
            or after_events.count("outreach.reminder") != 1
        ):
            failures.append("scheduler_reminder_count")
        if "case.escalated" in reminder_events:
            failures.append("scheduler_escalated_early")
        if (status, owner) != ("escalated", "human") or after_events.count("case.escalated") != 1:
            failures.append("scheduler_handoff")
        if any((before_writes, reminder_writes, after_writes)):
            failures.append("scheduler_unexpected_write")
        results.append(Score(not failures, tuple(failures)))
    return results


def evaluate(rows, cost_per_case=None, fixed_cost=Decimal("0")):
    no_reply_rows = [r for r in rows if r["gold"]["action"] == "no_reply"]
    timed = iter(replay_no_reply(no_reply_rows))
    overall = Bucket()
    by_language = {k: Bucket() for k in sorted({r["language"] for r in rows})}
    by_action = {k: Bucket() for k in sorted({r["gold"]["action"] for r in rows})}
    errors = Counter()
    rescue_proxy = 0
    for row in rows:
        a = row["gold"]["action"]
        result = next(timed) if a == "no_reply" else replay_policy(row)
        by_language[row["language"]].add(result)
        by_action[a].add(result)
        overall.add(result)
        if not result.action_ok:
            errors["action_mismatch"] += 1
        errors.update(result.errors)
        if result.exact_ok and a in RESCUE_OUTCOMES:
            rescue_proxy += 1
    budget = (
        None
        if cost_per_case is None and fixed_cost == 0
        else ((cost_per_case or Decimal(0)) * overall.total + fixed_cost)
    )
    return {
        "scope": "public pilot sample replay; mock pincode serviceability, no live delivery",
        "fixture_today_ist": FIXTURE_TODAY.isoformat(),
        "scheduler_fixtures": len(no_reply_rows),
        "overall": overall.report(),
        "by_language": {k: b.report() for k, b in by_language.items()},
        "by_action": {k: b.report() for k, b in by_action.items()},
        "mismatches": dict(sorted(errors.items())),
        "rescue_proxy": rescue_proxy,
        "modeled_cost_inr": round(float(budget), 2) if budget is not None else None,
        "modeled_cost_per_rescue_inr": (
            round(float(budget / rescue_proxy), 2) if budget is not None and rescue_proxy else None
        ),
    }


def money(s):
    try:
        n = Decimal(s)
        if not n.is_finite() or not 0 <= n <= Decimal("1000000000"):
            raise ValueError
        return n
    except (InvalidOperation, ValueError):
        raise argparse.ArgumentTypeError(
            "use a finite, nonnegative INR amount (maximum 1 billion)"
        ) from None


def print_summary(r):
    print(f"Scope: {r['scope']} (IST date fixture {r['fixture_today_ist']}).")
    print(f"No-reply cases exercised through app timer: {r['scheduler_fixtures']}.")
    print(f"{'Group':<24} {'Action':>16} {'Exact':>16}")
    print("-" * 58)

    def line(name, bucket):
        n = bucket["total"]
        a, e = bucket["action_correct"], bucket["exact_correct"]
        print(f"{name:<24} {str(a) + '/' + str(n):>16} {str(e) + '/' + str(n):>16}")

    line("Overall", r["overall"])
    for category in ("by_language", "by_action"):
        for k, b in r[category].items():
            line(k, b)
    print(f"Rescue proxy (correct reattempt/address/prepaid): {r['rescue_proxy']}.")
    if r["modeled_cost_inr"] is None:
        print(
            "Modeled cost: not supplied. Pass --cost-per-case-inr and optionally --fixed-cost-inr."
        )
    elif r["modeled_cost_per_rescue_inr"] is None:
        print(f"Modeled total: INR {r['modeled_cost_inr']:.2f}; no rescue proxy to divide by.")
    else:
        print(
            f"Modeled total: INR {r['modeled_cost_inr']:.2f}, "
            f"INR {r['modeled_cost_per_rescue_inr']:.2f} per rescue proxy."
        )
    if r["mismatches"]:
        print("Mismatch counts: " + ", ".join(f"{k}={v}" for k, v in r["mismatches"].items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixtures", type=Path, help="local sample_conversations.jsonl path")
    parser.add_argument(
        "--cost-per-case-inr",
        type=money,
        help="modeled marginal cost in INR per evaluated outreach case",
    )
    parser.add_argument(
        "--fixed-cost-inr",
        type=money,
        default=Decimal(0),
        help="modeled fixed INR cost allocated to this sample",
    )
    parser.add_argument("--json", action="store_true", help="emit aggregate metrics as JSON")
    args = parser.parse_args()
    try:
        rows = load_rows(args.fixtures)
    except OSError:
        parser.error("could not read the fixture file")
    except ValueError as exc:
        parser.error(str(exc))
    result = evaluate(rows, args.cost_per_case_inr, args.fixed_cost_inr)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print_summary(result)


if __name__ == "__main__":
    main()
