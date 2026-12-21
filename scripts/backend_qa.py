"""Run Dellivery's backend checks without credentials or live network calls."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(*args, capture=False):
    return subprocess.run(
        [sys.executable, "-m", *args],
        cwd=ROOT,
        check=True,
        text=True,
        capture_output=capture,
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, help="path to the private supplied JSONL")
    parser.add_argument("--benchmark", action="store_true", help="run the synthetic timing check")
    args = parser.parse_args()
    try:
        print("Backend source checks", flush=True)
        run("ruff", "check", ".")
        run("ruff", "format", "--check", ".")
        print("Backend regression tests", flush=True)
        run("pytest", "-q")
        if args.corpus:
            report = run("scripts.eval_pack", str(args.corpus.resolve()), "--json", capture=True)
            overall = json.loads(report.stdout)["overall"]
            count = overall["total"]
            print(
                f"Supplied corpus: {overall['exact_correct']}/{count} exact outcomes.", flush=True
            )
            if not count or overall["action_correct"] != count or overall["exact_correct"] != count:
                return 1
        if args.benchmark:
            run("scripts.bench_backend", "--samples", "100", "--concurrency", "4")
    except subprocess.CalledProcessError as exc:
        if exc.stderr:
            print(
                "A local QA command failed. Check the corresponding test or fixture.",
                file=sys.stderr,
            )
        return exc.returncode or 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
