"""Reproduce the report's daily/hourly evidence from the cleaned CSV.

Run after pipeline.py: python analyze.py --out output/
The named incident comparisons are specific to the supplied November 2026 dataset.
"""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
from pipeline import percentile, percentage


def read_csv(path):
    with Path(path).open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        for key in ("upstream_status", "response_status"):
            row[key] = int(row[key]) if row[key] else None
        row["latency_ms"] = float(row["latency_ms"]) if row["latency_ms"] else None
    return rows


def metrics(rows):
    calls = [row for row in rows if row["upstream_status"] is not None]
    errors = sum(row["upstream_status"] != 200 for row in calls)
    hits = sum(row["cache"] == "hit" for row in rows)
    latency_stats = {}
    for cache in ("hit", "miss"):
        values = [r["latency_ms"] for r in rows if r["cache"] == cache and r["latency_ms"] is not None]
        latency_stats[cache] = {"measured": len(values), "p50": percentile(values, 50), "p95": percentile(values, 95)}
    return {"requests": len(rows), "hits": hits, "hit_rate": percentage(hits, len(rows)),
            "provider_calls": len(calls), "provider_errors": errors,
            "provider_error_rate": percentage(errors, len(calls)),
            "rate_limited": sum(r["upstream_status"] == 429 for r in calls),
            "latency_ms": latency_stats,
            "clients": dict(sorted(Counter(r["client"] for r in rows).items())),
            "pairs": dict(sorted(Counter(r["pair"] for r in rows).items(), key=lambda item: (-item[1], item[0])))}


def analyze(rows):
    daily, hourly, by_hour = defaultdict(list), defaultdict(list), defaultdict(list)
    for row in rows:
        daily[row["ts_utc"][:10]].append(row)
        hourly[row["ts_utc"][:13]].append(row)
        by_hour[row["ts_utc"][11:13]].append(row)
    windows = {
        "nov06": lambda r: r["ts_utc"].startswith("2026-11-06"),
        "except_nov06": lambda r: not r["ts_utc"].startswith("2026-11-06"),
        "nov09_08_to_12": lambda r: r["ts_utc"].startswith("2026-11-09") and "08" <= r["ts_utc"][11:13] < "12",
        "nov09_outside_window": lambda r: r["ts_utc"].startswith("2026-11-09") and not "08" <= r["ts_utc"][11:13] < "12",
        "nov12_13_to_15": lambda r: r["ts_utc"].startswith("2026-11-12") and "13" <= r["ts_utc"][11:13] < "15",
        "same_hours_other_days": lambda r: not r["ts_utc"].startswith("2026-11-12") and "13" <= r["ts_utc"][11:13] < "15",
    }
    return {"overall": metrics(rows),
            "daily": {day: metrics(batch) for day, batch in sorted(daily.items())},
            "hourly": {hour: metrics(batch) for hour, batch in sorted(hourly.items())},
            "hour_of_day": {hour: metrics(batch) for hour, batch in sorted(by_hour.items())},
            "incident_comparisons": {name: metrics([r for r in rows if predicate(r)]) for name, predicate in windows.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("output"))
    args = parser.parse_args()
    result = analyze(read_csv(args.out / "clean.csv"))
    (args.out / "analysis.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print("Overall:", json.dumps(result["overall"]))
    print("Peak UTC date-hours for 429 responses:")
    for hour, stats in sorted(result["hourly"].items(), key=lambda item: (-item[1]["rate_limited"], item[0]))[:5]:
        print(hour, "429:", stats["rate_limited"], "provider calls:", stats["provider_calls"])
    print("Full daily/hourly evidence saved to", args.out / "analysis.json")


if __name__ == "__main__":
    main()
