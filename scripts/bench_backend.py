"""Reproducible, network-free Flask latency + outcome benchmark.

Run from the repository root: python -m scripts.bench_backend
All timings are local fixture observations, not hosted or real TMS latencies.
"""

from __future__ import annotations

import argparse
import collections
import json
import math
import multiprocessing as mp
import os
import platform
import random
import sqlite3
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from cryptography.fernet import Fernet

from app import create_app
from tms import RateLimit, TMSClient

URL = "https://synthetic-tms.invalid"
EVAL = "/api/eval/conversations"
OPS = {"Authorization": "Bearer synthetic-ops"}
OPS_KEY = "bench-local-ops-fixture"
TODAY = date(2027, 1, 4)  # Monday in IST; no dependence on wall clock.
LANGS = {
    "en": ("Could you deliver today evening?", "Yes", "Is that correct?", "scheduled"),
    "hi": ("आज शाम को डिलीवरी कर दीजिए", "हाँ", "क्या यह ठीक है?", "दर्ज"),
    "hinglish": ("aaj shaam ko deliver karo", "haan", "Sahi hai?", "schedule"),
    "ta": ("இன்று மாலை டெலிவரி செய்யுங்கள்", "ஆம்", "சரியா?", "பதிவு"),
}
READS = ("health", "ops_cases", "ops_metrics")
NO_WRITE = "chat_propose_no_write"


def require(value, label):
    if not value:
        raise AssertionError(label)


def pct(values, percentile):
    """Nearest-rank sample percentile; 0 < percentile <= 1."""
    ordered = sorted(values)
    return ordered[math.ceil(percentile * len(ordered)) - 1]


def event(awb, lang):
    return {
        "awb": awb,
        "ndr_id": "ndr-" + awb,
        "brand": "Synthetic Bench",
        "reason_code": "CUSTOMER_NOT_REACHABLE",
        "customer": {"preferred_language": lang},
        "attempt_no": 1,
        "opted_out": False,
        "address": {"city": "Pune"},
    }


@dataclass(frozen=True)
class Job:
    scenario: str
    awb: str = ""
    lang: str = ""
    ident: str = ""


class FixtureTMS:
    """HTTP-shaped in-memory fixture; all URLs are handled locally."""

    def __init__(self, ops_cases):
        self.ops = [event(f"OPS-{i:05d}", "en") for i in range(ops_cases)]
        self.eval_rows = {}
        self.delay = {}
        self.calls = collections.Counter()
        self.applied = {}
        self.idems = set()
        self.lock = threading.Lock()
        self.limiter = RateLimit()

    def add_case(self, awb, lang, delay_ms):
        self.eval_rows["bench-" + awb] = event(awb, lang)
        self.delay[awb] = delay_ms

    def factory(self, key, base_url=None):
        # Override the only network boundary; preserve the actual adapter and guards.
        return TMSClient(
            key, URL, transport=self.transport, limiter=self.limiter, timeout=2, budget=3
        )

    @staticmethod
    def reply(payload):
        return 200, {}, json.dumps(payload).encode()

    def transport(self, method, url, headers, body, timeout):
        parsed = urlsplit(url)
        require(parsed.hostname == "synthetic-tms.invalid", "unexpected TMS origin")
        key = headers.get("Authorization", "").removeprefix("Bearer ")
        if method == "GET" and parsed.path == "/v1/ndr":
            params = parse_qs(parsed.query)
            if key == OPS_KEY:
                page = int(params.get("page", ["1"])[0])
                size = int(params.get("per_page", ["50"])[0])
                return self.reply(
                    {
                        "data": self.ops[(page - 1) * size : page * size],
                        "next_page": page + 1 if page * size < len(self.ops) else None,
                    }
                )
            row = self.eval_rows[key]
            require(params.get("awb") == [row["awb"]], "fixture lookup mismatch")
            return self.reply({"data": [row], "next_page": None})
        parts = parsed.path.strip("/").split("/")
        require(len(parts) >= 3 and parts[:2] == ["v1", "shipments"], "unexpected TMS route")
        awb = unquote(parts[2])
        require(
            key in self.eval_rows and self.eval_rows[key]["awb"] == awb, "unexpected fixture tenant"
        )
        if method == "GET" and len(parts) == 3:
            return self.reply({"opted_out": False})
        require(method == "POST" and parts[3:] == ["reattempt"], "unexpected synthetic mutation")
        idem = headers.get("Idempotency-Key")
        require(bool(idem), "write without idempotency key")
        delay = self.delay[awb] / 1_000
        with self.lock:
            self.calls[awb] += 1
        require(delay < timeout, "injected fixture delay exceeds its request budget")
        if delay:
            time.sleep(delay)
        action = json.loads(body)
        with self.lock:
            require(
                idem not in self.idems and awb not in self.applied, "duplicate synthetic mutation"
            )
            self.idems.add(idem)
            self.applied[awb] = (action.get("date"), action.get("slot"))
        return self.reply({"status": "REATTEMPT_SCHEDULED"})


def setup_jobs(app, tms, scenarios, count, seed, tag, delays):
    rng = random.Random(seed)
    jobs = []
    with app.test_client() as c:
        for scenario in scenarios:
            for index in range(count):
                if scenario in READS:
                    jobs.append(Job(scenario))
                    continue
                awb = f"{tag}-{scenario}-{index:04d}"
                lang = tuple(LANGS)[index % len(LANGS)]
                tms.add_case(awb, lang, delays.get(scenario, 0))
                opening = c.post(EVAL, json={"awb": awb, "tms_api_key": "bench-" + awb})
                data = opening.get_json() or {}
                require(
                    opening.status_code == 200
                    and data.get("messages")
                    and data.get("conversation_id"),
                    "fixture case initialization",
                )
                ident = data["conversation_id"]
                job = Job(scenario, awb, lang, ident)
                if scenario in delays:
                    proposal = c.post(f"{EVAL}/{ident}/messages", json={"text": LANGS[lang][0]})
                    check_response(job, proposal, "proposal", len(tms.ops))
                    require(tms.calls[awb] == 0, "proposal caused write before confirmation")
                jobs.append(job)
    rng.shuffle(jobs)
    return jobs


def check_response(job, response, kind, ops_size):
    require(response.status_code == 200, f"{job.scenario}: non-200 response")
    result = response.get_json() or {}
    if kind == "health":
        require(result == {"status": "ok"}, "unhealthy fixture response")
    elif kind == "ops_cases":
        require(
            result.get("total") == ops_size and len(result.get("cases", [])) == min(25, ops_size),
            "ops pagination mismatch",
        )
    elif kind == "ops_metrics":
        require(
            result.get("contacted") == ops_size
            and result.get("resolved") == 0
            and result.get("rescued") == 0,
            "ops fixture metric mismatch",
        )
    else:
        msgs = result.get("messages", [])
        required = LANGS[job.lang][2 if kind == "proposal" else 3]
        require(
            len(msgs) == 1
            and TODAY.isoformat() in msgs[0].get("text", "")
            and required in msgs[0].get("text", ""),
            f"{job.scenario}: unexpected {kind} reply",
        )


def run_jobs(app, tms, jobs, concurrency):
    def issue(job):
        with app.test_client() as c:
            started = time.perf_counter_ns()
            if job.scenario == "health":
                response = c.get("/health")
                kind = job.scenario
            elif job.scenario in ("ops_cases", "ops_metrics"):
                path = (
                    "/api/ops/cases?limit=25" if job.scenario == "ops_cases" else "/api/ops/metrics"
                )
                response = c.get(path, headers=OPS)
                kind = job.scenario
            else:
                proposed = job.scenario == NO_WRITE
                phrase = LANGS[job.lang][0 if proposed else 1]
                response = c.post(f"{EVAL}/{job.ident}/messages", json={"text": phrase})
                kind = "proposal" if proposed else "confirmation"
            elapsed = time.perf_counter_ns() - started
            check_response(job, response, kind, len(tms.ops))
        return job.scenario, elapsed / 1_000_000

    started = time.perf_counter()
    if concurrency == 1:
        observations = list(map(issue, jobs))
    else:
        # Each worker measures only requests it can start, excluding client-side queue wait.
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            observations = list(pool.map(issue, jobs))
    elapsed = time.perf_counter() - started
    return observations, elapsed


def validate_effects(path, tms, jobs, delays):
    expected = {j.awb for j in jobs if j.scenario in delays}
    proposals = {j.awb for j in jobs if j.scenario == NO_WRITE}
    require(set(tms.applied) == expected, "unexpected/missing TMS effects")
    require(dict(tms.calls) == {awb: 1 for awb in expected}, "TMS request count mismatch")
    require(set(tms.applied.values()) <= {(TODAY.isoformat(), "evening")}, "TMS payload mismatch")
    with sqlite3.connect(path) as con:
        rows = {
            a: s for a, s in con.execute("SELECT awb,status FROM cases WHERE scope LIKE 'eval-%'")
        }
        require(
            rows == {**dict.fromkeys(proposals, "awaiting"), **dict.fromkeys(expected, "resolved")},
            "persisted final state mismatch",
        )
        journal = con.execute(
            "SELECT kind,status,COUNT(*) FROM writes GROUP BY kind,status"
        ).fetchall()
        require(journal == [("reattempt", "applied", len(expected))], "write journal mismatch")


def run_mode(cfg, root, mode, concurrency):
    delays = {f"write_confirm_{ms}ms": ms for ms in cfg["delay_ms"]}
    scenarios = (*READS, NO_WRITE, *delays)
    path = root / (mode + ".sqlite3")
    tms = FixtureTMS(cfg["ops_cases"])
    app = create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": path,
            "ENABLE_EVAL_HOOKS": True,
            "OPS_TOKEN": "synthetic-ops",
            "DATA_ENCRYPTION_KEY": Fernet.generate_key(),
            "TMS_API_KEY": OPS_KEY,
            "TMS_BASE_URL": URL,
            "TMS_FACTORY": tms.factory,
            "TODAY_IST": lambda: TODAY,
            "INTENT_MODEL_MODE": cfg["intent_mode"],
        }
    )
    app.extensions["dellivery"]["sync"]()
    training = setup_jobs(app, tms, scenarios, cfg["warmup"], cfg["seed"] + 1, "warm", delays)
    run_jobs(app, tms, training, concurrency)
    jobs = setup_jobs(app, tms, scenarios, cfg["samples"], cfg["seed"], "timed", delays)
    obs, elapsed = run_jobs(app, tms, jobs, concurrency)
    validate_effects(path, tms, training + jobs, delays)
    result = []
    for scenario in scenarios:
        values = [v for label, v in obs if label == scenario]
        result.append(
            {
                "scenario": scenario,
                "count": len(values),
                "correct": len(values),
                "p50_ms": round(pct(values, 0.50), 3),
                "p95_ms": round(pct(values, 0.95), 3),
                "p99_ms": round(pct(values, 0.99), 3),
            }
        )
    return {
        "mode": mode,
        "workers": concurrency,
        "rows": result,
        "elapsed_s": round(elapsed, 3),
        "total_rps": round(len(obs) / elapsed, 1),
        "confirmed_writes": sum(r["count"] for r in result if r["scenario"] in delays),
    }


def worker(conn, cfg, root):
    try:
        modes = [
            run_mode(cfg, Path(root), "serial", 1),
            run_mode(cfg, Path(root), "mixed", cfg["concurrency"]),
        ]
        result = {
            "scope": "local in-process Flask/SQLite, synthetic TMS; not hosted",
            "python": platform.python_version(),
            "platform": platform.system(),
            "cpu_count": os.cpu_count(),
            "percentile_method": "nearest rank (thread queue excluded)",
            "outcome_checks": "passed (HTTP contract, confirmation, effects, DB status, and journals)",
            "config": cfg,
            "modes": modes,
        }
        conn.send((True, result))
    except Exception as exc:
        # All payloads are synthetic, but print app exceptions by type only.
        message = str(exc) if isinstance(exc, AssertionError) else type(exc).__name__
        conn.send((False, message))
    finally:
        conn.close()


def run_with_timeout(cfg):
    ctx = mp.get_context("spawn")
    with tempfile.TemporaryDirectory(prefix="dellivery-bench-") as root:
        parent, child = ctx.Pipe(duplex=False)
        process = ctx.Process(target=worker, args=(child, cfg, root))
        process.start()
        child.close()
        try:
            if not parent.poll(cfg["timeout"]):
                raise TimeoutError("benchmark exceeded its local wall-clock limit")
            return parent.recv()
        finally:
            parent.close()
            process.join(0.5)
            if process.is_alive():
                process.terminate()
                process.join(2)
                if process.is_alive():
                    process.kill()
                    process.join()


def report(data):
    print(data["scope"])
    print(f"Python {data['python']} / {data['platform']}, CPU count {data['cpu_count']}.")
    print("Wall request time; nearest-rank p99 is noisy below 100 samples.")
    cfg = data["config"]
    print(
        f"Seed {cfg['seed']}; per-mode warm-up {cfg['warmup']}/scenario; {cfg['ops_cases']} synthetic desk cases;"
        f" intent mode {cfg['intent_mode']}; delayed-write fixture {cfg['delay_ms']} ms."
    )
    for mode in data["modes"]:
        print(
            f"\n{mode['mode']} ({mode['workers']} workers, {mode['total_rps']} mixed fixture requests/s)"
        )
        print(f"{'Scenario':<27}{'Correct':>10}{'p50 ms':>12}{'p95 ms':>12}{'p99 ms':>12}")
        for row in mode["rows"]:
            print(
                f"{row['scenario']:<27}{row['correct']:>4}/{row['count']:<5}"
                f"{row['p50_ms']:>12.3f}{row['p95_ms']:>12.3f}{row['p99_ms']:>12.3f}"
            )
    print("\nOutcome checks:", data["outcome_checks"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=120, help="requests per scenario per mode")
    parser.add_argument(
        "--warmup", type=int, default=4, help="unmeasured requests per scenario per mode"
    )
    parser.add_argument(
        "--concurrency", type=int, default=4, help="worker count in mixed mode (max 8)"
    )
    parser.add_argument("--ops-cases", type=int, default=100, help="synthetic desk records")
    parser.add_argument(
        "--delay-ms",
        type=int,
        action="append",
        help="fixed delay per confirmed TMS write; repeatable",
    )
    parser.add_argument("--seed", type=int, default=20270104, help="job-order random seed")
    parser.add_argument(
        "--timeout", type=float, default=90, help="process wall-clock deadline in seconds"
    )
    parser.add_argument("--intent-mode", choices=["off", "shadow", "clarify"], default="shadow")
    parser.add_argument(
        "--json", action="store_true", help="write machine-readable aggregate to stdout"
    )
    cfg = vars(parser.parse_args(argv))
    cfg["delay_ms"] = sorted(set(cfg["delay_ms"] or [25, 75]))
    if not (
        1 <= cfg["samples"] <= 500
        and 0 <= cfg["warmup"] <= 20
        and 1 <= cfg["concurrency"] <= 8
        and 1 <= cfg["ops_cases"] <= 1000
        and len(cfg["delay_ms"]) <= 3
        and all(0 <= ms <= 250 for ms in cfg["delay_ms"])
        and 0 < cfg["timeout"] <= 300
    ):
        parser.error(
            "samples=1..500, warmup=0..20, concurrency=1..8, ops-cases=1..1000, "
            "1..3 delays of 0..250 ms, timeout=(0,300]"
        )
    try:
        ok, result = run_with_timeout(cfg)
    except (TimeoutError, EOFError) as exc:
        parser.exit(1, f"Benchmark did not finish: {type(exc).__name__}\n")
    if not ok:
        parser.exit(1, f"Benchmark outcome check failed: {result}\n")
    if cfg["json"]:
        print(json.dumps(result, indent=2))
    else:
        report(result)


if __name__ == "__main__":
    main()
