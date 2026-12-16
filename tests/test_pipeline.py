"""Focused tests using small synthetic logs, independent of the supplied dataset."""
import csv
from datetime import datetime
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from contextlib import redirect_stdout

from pipeline import (COLUMNS, InvalidRow, clean_row, http_status, latency,
                      normalize_pair, percentile, read_clean, run, timestamp_utc)


def record(**changes):
    return {"request_id": "one", "ts": "2026-11-01T00:00:00.123Z", "client": "web",
            "pair": "USD/INR", "cache": "hit", "upstream_status": None,
            "latency_ms": 10, "response_status": 200, **changes}


class TimestampTests(unittest.TestCase):
    def test_equivalent_formats(self):
        expected = "2026-11-01T00:00:00.123+00:00"
        for value in ("2026-11-01T00:00:00.123Z", "2026-11-01T05:30:00.123+05:30",
                      "2026-11-01 00:00:00.123", 1793491200123, 1793491200.123,
                      "1793491200123"):
            with self.subTest(value=value):
                self.assertEqual(timestamp_utc(value), expected)

    def test_utc_day_boundary_and_precision(self):
        self.assertEqual(timestamp_utc("2026-11-02T00:15:00+05:30"), "2026-11-01T18:45:00.000+00:00")
        self.assertEqual(timestamp_utc("2026-11-01T00:00:00.123456Z"), "2026-11-01T00:00:00.123456+00:00")

    def test_invalid_values(self):
        for value in (None, True, "2026-11-01", "not-a-date", "2026-02-30T00:00:00Z", {}, 10**100, float("inf")):
            with self.subTest(value=value), self.assertRaises((ValueError, OverflowError)):
                timestamp_utc(value)


class PairTests(unittest.TestCase):
    def test_variants(self):
        for value in ("usd/inr", " USD/INR ", "USDINR", "USD-INR", "USD%2FINR", "USD / INR", "USD INR"):
            with self.subTest(value=value):
                self.assertEqual(normalize_pair(value), "USD/INR")

    def test_bad_pairs_are_not_salvaged(self):
        for value in ("USD//INR", "USD/IN", "US/INR", "XXX", "", None, [], "USD/INR/GBP", "USD1INR"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_pair(value)


class RowTests(unittest.TestCase):
    def test_missing_cache_and_normalization(self):
        cleaned, fixes = clean_row(record(cache=None))
        self.assertEqual(cleaned["cache"], "hit")
        self.assertIn("cache_inferred_hit", fixes)
        cleaned, fixes = clean_row(record(cache=None, upstream_status=429, response_status=503))
        self.assertEqual(cleaned["cache"], "miss")
        self.assertIn("cache_inferred_miss", fixes)
        cleaned, fixes = clean_row(record(cache=" HIT "))
        self.assertEqual(cleaned["cache"], "hit")

    def test_failed_request_without_cache_evidence_is_not_inferred(self):
        with self.assertRaisesRegex(InvalidRow, "unresolvable_cache"):
            clean_row(record(cache=None, response_status=503))

    def test_hit_with_provider_call_is_rejected(self):
        with self.assertRaisesRegex(InvalidRow, "hit_with_provider_call"):
            clean_row(record(upstream_status=200))

    def test_miss_without_provider_call_keeps_null(self):
        row, _ = clean_row(record(cache="miss", upstream_status=None))
        self.assertEqual(row["cache"], "miss")
        self.assertIsNone(row["upstream_status"])

    def test_identifiers_preserved_and_source_not_mutated(self):
        source = record(request_id=" ID ", client=" Web ", pair="usdinr", latency_ms="12")
        before = dict(source)
        result, _ = clean_row(source)
        self.assertEqual(source, before)
        self.assertEqual(result["request_id"], " ID ")
        self.assertEqual(result["client"], " Web ")

    def test_bad_field_types(self):
        for changes in ({"request_id": None}, {"client": ""}, {"cache": []}, {"cache": "unknown"},
                        {"response_status": True}, {"upstream_status": {}}, {"ts": []}):
            with self.subTest(changes=changes), self.assertRaises(InvalidRow):
                clean_row(record(**changes))

    def test_http_status(self):
        self.assertEqual(http_status("200"), 200)
        self.assertIsNone(http_status(None, nullable=True))
        for value in (True, 200.5, 600, 99, "bad"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                http_status(value)

    def test_latency(self):
        self.assertEqual(latency("12.5"), (12.5, "latency_numeric_string"))
        self.assertEqual(latency(0), (0, None))
        self.assertEqual(latency(-1), (None, "latency_unmeasured"))
        for value in (-2, None, "bad", "NaN", "Infinity", "1e999", [], True):
            with self.subTest(value=value):
                self.assertEqual(latency(value), (None, "latency_invalid"))

    def test_percentile_interpolation_and_missing_sample(self):
        self.assertEqual(percentile([0, 10], 95), 9.5)
        self.assertEqual(percentile([7], 50), 7)
        self.assertIsNone(percentile([], 50))


class FileTests(unittest.TestCase):
    def write(self, folder, lines):
        source = Path(folder) / "requests.jsonl"
        source.write_bytes(b"\n".join(lines))
        return source

    def test_malformed_lines_and_invalid_fields_do_not_crash(self):
        with TemporaryDirectory() as folder:
            source = self.write(folder, [b"", b"   ", b"not json", b"[]", b"\xff", b'{"latency_ms": NaN}',
                                        json.dumps(record(pair="USD//INR")).encode(),
                                        json.dumps(record(ts="bad")).encode(), json.dumps(record()).encode()])
            rows, quality = read_clean(source)
            self.assertEqual(quality["total_lines"], 7)
            self.assertEqual(quality["blank_lines"], 2)
            self.assertEqual(quality["malformed_lines"], 4)
            self.assertEqual(quality["drop_reasons"], {"invalid_pair": 1, "invalid_timestamp": 1})
            self.assertEqual(len(rows), 1)

    def test_deduplicate_after_validation_first_valid_wins(self):
        entries = [record(pair="bad"), record(latency_ms=15), record(latency_ms=20),
                   record(request_id="two", cache="miss", upstream_status=200, latency_ms=100)]
        with TemporaryDirectory() as folder:
            source = self.write(folder, [json.dumps(r).encode() for r in entries])
            rows, quality = read_clean(source)
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["latency_ms"], 15)
            self.assertEqual(quality["duplicates_removed"], 1)
            self.assertEqual(quality["duplicate_value_conflicts"], 1)
            self.assertEqual(quality["drop_reasons"]["invalid_pair"], 1)

    def test_output_contract_provider_denominator_and_repeatability(self):
        entries = [record(), record(request_id="two", cache="miss", upstream_status=200, latency_ms=100),
                   record(request_id="three", cache="miss", upstream_status=429, response_status=503, latency_ms=-1),
                   record(request_id="four", cache="miss", upstream_status=None, latency_ms=200)]
        with TemporaryDirectory() as folder:
            source = self.write(folder, [json.dumps(r).encode() for r in entries])
            out = Path(folder) / "out"
            with redirect_stdout(io.StringIO()):
                summary, _ = run(source, out)
            self.assertEqual(set(summary), {"total_lines", "malformed_lines", "duplicates_removed", "invalid_pairs",
                                           "valid_requests", "hit_rate_overall", "hit_rate_by_day", "latency_ms",
                                           "upstream_error_rate_by_day", "top_pairs"})
            self.assertEqual(summary["hit_rate_overall"], 25.0)
            # Two actual calls, one failed; not 1/4 requests or 1/3 misses.
            self.assertEqual(summary["upstream_error_rate_by_day"]["2026-11-01"], 50.0)
            self.assertEqual(summary["latency_ms"]["miss"]["p50"], 150.0)
            with (out / "clean.csv").open(newline="", encoding="utf-8") as file:
                reader = csv.DictReader(file)
                self.assertEqual(reader.fieldnames, list(COLUMNS))
                rows = list(reader)
            self.assertEqual(rows[0]["upstream_status"], "")
            self.assertEqual(rows[2]["latency_ms"], "")
            before = {p.name: p.read_bytes() for p in out.iterdir()}
            with redirect_stdout(io.StringIO()):
                run(source, out)
            self.assertEqual(before, {p.name: p.read_bytes() for p in out.iterdir()})

    def test_empty_input_writes_headers_and_json(self):
        with TemporaryDirectory() as folder:
            source = self.write(folder, [])
            with redirect_stdout(io.StringIO()):
                summary, _ = run(source, Path(folder) / "out")
            self.assertEqual(summary["valid_requests"], 0)
            self.assertEqual(summary["hit_rate_overall"], 0.0)
            self.assertIsNone(summary["latency_ms"]["hit"]["p50"])

    def test_line_endings_do_not_change_diagnostics(self):
        lines = [json.dumps(record()).encode(), b'{"request_id":', b'not json']
        with TemporaryDirectory() as folder:
            lf = Path(folder) / "lf.jsonl"
            crlf = Path(folder) / "crlf.jsonl"
            lf.write_bytes(b"\n".join(lines) + b"\n")
            crlf.write_bytes(b"\r\n".join(lines) + b"\r\n")
            self.assertEqual(read_clean(lf), read_clean(crlf))


if __name__ == "__main__":
    unittest.main()
