"""Clean currency-cache JSONL logs and produce the required CSV/JSON summaries.

Run: python pipeline.py data/requests.jsonl --out output/
Uses only the Python standard library.
"""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import json
import math
from pathlib import Path
import re
from urllib.parse import unquote

COLUMNS = ("request_id", "ts_utc", "client", "pair", "cache", "upstream_status",
           "latency_ms", "response_status")
UTC = timezone.utc


class InvalidRow(ValueError):
    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


def timestamp_utc(value):
    """Parse ISO datetime, Unix seconds or modern Unix milliseconds into UTC."""
    if isinstance(value, bool) or value is None:
        raise ValueError("Invalid timestamp type")
    if isinstance(value, (int, float)) or (isinstance(value, str) and
            re.fullmatch(r"[+-]?\d+(?:\.\d+)?", value.strip())):
        try:
            number = Decimal(str(value).strip())
            if not number.is_finite():
                raise ValueError("Non-finite timestamp")
            # All numeric timestamps in the supplied modern logs are milliseconds.
            # Also accept modern epoch seconds for compatibility with other writers.
            seconds = number / 1000 if abs(number) >= 100_000_000_000 else number
            result = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(microseconds=int(seconds * 1_000_000))
        except (InvalidOperation, OverflowError) as exc:
            raise ValueError("Timestamp outside supported range") from exc
    elif isinstance(value, str):
        value = value.strip()
        if not re.search(r"[T ]\d{2}:\d{2}", value):
            raise ValueError("Timestamp needs a date and time")
        result = datetime.fromisoformat(value.replace("Z", "+00:00").replace("z", "+00:00"))
        if result.tzinfo is None:
            result = result.replace(tzinfo=UTC)
        result = result.astimezone(UTC)
    else:
        raise ValueError("Invalid timestamp type")
    precision = "microseconds" if result.microsecond % 1000 else "milliseconds"
    return result.isoformat(timespec=precision)


def normalize_pair(value):
    if not isinstance(value, str):
        raise ValueError("Pair must be text")
    value = unquote(value).strip().upper()
    match = re.fullmatch(r"([A-Z]{3})(?:\s*[/\-]\s*|\s+)?([A-Z]{3})", value)
    if not match:
        raise ValueError("Pair must contain exactly two three-letter codes")
    return "/".join(match.groups())


def http_status(value, nullable=False):
    if value is None and nullable:
        return None
    if isinstance(value, bool):
        raise ValueError("Boolean is not an HTTP status")
    if isinstance(value, str) and re.fullmatch(r"\d{3}", value.strip()):
        value = int(value)
    if not isinstance(value, int) or not 100 <= value <= 599:
        raise ValueError("HTTP status must be an integer from 100 to 599")
    return value


def latency(value):
    """Return (numeric latency or None, reason for a repair or missing value)."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None, "latency_invalid"
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return None, "latency_invalid"
    if number == -1:
        return None, "latency_unmeasured"
    if not math.isfinite(number) or number < 0:
        return None, "latency_invalid"
    return (int(number) if number.is_integer() else number,
            "latency_numeric_string" if isinstance(value, str) else None)


def clean_row(row):
    """Validate and normalize one record; do not mutate the original object."""
    fixes = []
    for field in ("request_id", "client"):
        if not isinstance(row.get(field), str) or not row[field].strip():
            raise InvalidRow("invalid_" + field)
    try:
        pair = normalize_pair(row.get("pair"))
    except ValueError as exc:
        raise InvalidRow("invalid_pair") from exc
    try:
        ts = timestamp_utc(row.get("ts"))
    except (ValueError, OverflowError, TypeError) as exc:
        raise InvalidRow("invalid_timestamp") from exc
    try:
        upstream = http_status(row.get("upstream_status"), nullable=True)
        response = http_status(row.get("response_status"))
    except ValueError as exc:
        raise InvalidRow("invalid_http_status") from exc

    value = row.get("cache")
    cache = value.strip().lower() if isinstance(value, str) else value
    if cache is None or cache == "":
        if upstream is not None:
            cache = "miss"
            fixes.append("cache_inferred_miss")
        elif response == 200:
            # Explicit documented assumption: a successful request without a
            # provider call was served from cache. No guessing for failed requests.
            cache = "hit"
            fixes.append("cache_inferred_hit")
        else:
            raise InvalidRow("unresolvable_cache")
    elif cache not in ("hit", "miss"):
        raise InvalidRow("invalid_cache")
    elif cache != value:
        fixes.append("cache_case_normalized")
    if cache == "hit" and upstream is not None:
        raise InvalidRow("hit_with_provider_call")

    measured, reason = latency(row.get("latency_ms"))
    if reason:
        fixes.append(reason)
    if pair != row.get("pair"):
        fixes.append("pair_normalized")
    if ts != row.get("ts"):
        fixes.append("timestamp_normalized")
    if isinstance(row.get("ts"), str):
        try:
            original_ts = datetime.fromisoformat(row["ts"].strip().replace("Z", "+00:00"))
            if original_ts.tzinfo is None:
                fixes.append("timestamp_naive_assumed_utc")
        except ValueError:
            pass
    else:
        fixes.append("timestamp_epoch_converted")
    if isinstance(row.get("response_status"), str) or isinstance(row.get("upstream_status"), str):
        fixes.append("status_numeric_string")
    record = dict(zip(COLUMNS, (row["request_id"], ts, row["client"], pair, cache,
                               upstream, measured, response)))
    return record, fixes


def percentile(values, percent):
    """Linear interpolation at (n-1)*p, matching common pandas/NumPy defaults."""
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * percent / 100
    lower, upper = math.floor(position), math.ceil(position)
    return round(ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower), 2)


def percentage(numerator, denominator):
    return round(100 * numerator / denominator, 2) if denominator else 0.0


def summarize(records, quality):
    daily = defaultdict(list)
    for row in records:
        daily[row["ts_utc"][:10]].append(row)
    daily = dict(sorted(daily.items()))
    latency_stats = {}
    for cache in ("hit", "miss"):
        values = [r["latency_ms"] for r in records if r["cache"] == cache and r["latency_ms"] is not None]
        latency_stats[cache] = {"p50": percentile(values, 50), "p95": percentile(values, 95)}
    provider_rates = {}
    for day, rows in daily.items():
        calls = [r for r in rows if r["upstream_status"] is not None]
        provider_rates[day] = percentage(sum(r["upstream_status"] != 200 for r in calls), len(calls))
    pairs = Counter(r["pair"] for r in records)
    return {
        "total_lines": quality["total_lines"],
        "malformed_lines": quality["malformed_lines"],
        "duplicates_removed": quality["duplicates_removed"],
        "invalid_pairs": quality["drop_reasons"].get("invalid_pair", 0),
        "valid_requests": len(records),
        "hit_rate_overall": percentage(sum(r["cache"] == "hit" for r in records), len(records)),
        "hit_rate_by_day": {day: percentage(sum(r["cache"] == "hit" for r in rows), len(rows)) for day, rows in daily.items()},
        "latency_ms": latency_stats,
        "upstream_error_rate_by_day": provider_rates,
        "top_pairs": [{"pair": pair, "requests": count} for pair, count in sorted(pairs.items(), key=lambda item: (-item[1], item[0]))[:5]],
    }


def read_clean(path):
    """Keep the first valid row for each exact request_id, in source-file order."""
    records, seen = [], {}
    quality = {"total_lines": 0, "blank_lines": 0, "malformed_lines": 0,
               "duplicates_removed": 0, "duplicate_value_conflicts": 0,
               "drop_reasons": Counter(), "fix_counts": Counter(), "rows_normalized_or_repaired": 0,
               "row_errors": [], "duplicate_examples": []}
    with Path(path).open("rb") as source:
        for line_number, line in enumerate(source, 1):
            if not line.strip():
                quality["blank_lines"] += 1
                continue
            quality["total_lines"] += 1
            try:
                # Physical newline conventions must not change JSON error offsets.
                decoded = line.decode("utf-8-sig").rstrip("\r\n")
                def reject_constant(value):
                    raise ValueError(f"Nonstandard JSON constant {value}")
                row = json.loads(decoded, parse_constant=reject_constant)
                if not isinstance(row, dict):
                    raise ValueError("JSON value is not an object")
            except (ValueError, UnicodeDecodeError, RecursionError) as exc:
                quality["malformed_lines"] += 1
                quality["row_errors"].append({"line": line_number, "reason": "malformed_json", "detail": str(exc)})
                continue
            try:
                record, fixes = clean_row(row)
            except InvalidRow as exc:
                quality["drop_reasons"][exc.reason] += 1
                quality["row_errors"].append({"line": line_number, "reason": exc.reason})
                continue
            rid = record["request_id"]
            if rid in seen:
                quality["duplicates_removed"] += 1
                original, original_line = seen[rid]
                differences = [k for k in COLUMNS if original[k] != record[k]]
                if differences:
                    quality["duplicate_value_conflicts"] += 1
                    quality["duplicate_examples"].append({"request_id": rid, "kept_line": original_line,
                                                         "dropped_line": line_number, "different_fields": differences})
                continue
            seen[rid] = (record, line_number)
            records.append(record)
            quality["fix_counts"].update(fixes)
            quality["rows_normalized_or_repaired"] += bool(fixes)
    quality["valid_requests"] = len(records)
    quality["total_dropped"] = quality["total_lines"] - len(records)
    return records, quality


def write_outputs(output, records, summary, quality):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    # Write temporary files before replacing previous artifacts.
    temp_csv = output / "clean.csv.tmp"
    with temp_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(records)
    temp_csv.replace(output / "clean.csv")
    for filename, value in (("summary.json", summary), ("quality.json", quality)):
        temp = output / (filename + ".tmp")
        temp.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        temp.replace(output / filename)


def run(input_path, output):
    records, quality = read_clean(input_path)
    summary = summarize(records, quality)
    write_outputs(output, records, summary, quality)
    print(f"Read {quality['total_lines']} non-empty lines; kept {len(records)} unique valid requests.")
    print(f"Dropped {quality['total_dropped']}: {quality['malformed_lines']} malformed, "
          f"{quality['duplicates_removed']} duplicates, {dict(quality['drop_reasons'])} invalid rows.")
    print(f"Normalized/repaired {quality['rows_normalized_or_repaired']} kept rows; "
          f"fix counts overlap: {dict(quality['fix_counts'])}.")
    print(f"Duplicate normalized-value conflicts: {quality['duplicate_value_conflicts']} (first valid row retained).")
    return summary, quality


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.input.resolve() in { (args.out / name).resolve() for name in ("clean.csv", "summary.json", "quality.json") }:
        parser.error("Input cannot be one of the output paths")
    try:
        run(args.input, args.out)
    except OSError as exc:
        parser.exit(1, f"Cannot read/write pipeline files: {exc}\n")


if __name__ == "__main__":
    main()
