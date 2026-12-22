"""Summarize video runs without assuming a wrong frame equals a human edit."""
import json
import statistics
import sys
from pathlib import Path


def summary(path):
    records = [json.loads(line) for line in Path(path).read_text().splitlines()]
    if len(records) not in (108, 42) or len({r["id"] for r in records}) != len(records):
        raise ValueError("Use one complete run per file.")
    times = [r["sample_ms"] + r["model_and_run_ms"] for r in records]
    return {
        "clips": len(records),
        "screens": 3*len(records),
        "exact_screens": sum(3-len(r["errors"]) for r in records),
        "ordered_matches": sum(r["matched"] for r in records),
        "wrong_drafts": sum(r["proposed"] and not r["matched"] for r in records),
        "no_draft": sum(not r["proposed"] for r in records),
        "median_ms": statistics.median(times),
        "p95_ms": round(statistics.quantiles(times, n=100, method="inclusive")[94]),
        "failed_ids": [r["id"] for r in records if not r["matched"]],
    }


if __name__ == "__main__":
    for file in sys.argv[1:]:
        print(file, json.dumps(summary(file)))
