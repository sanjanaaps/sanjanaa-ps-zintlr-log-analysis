# Clean request logs and report cache behavior for November 1–14

Adds a Python standard-library pipeline that reads malformed JSONL safely,
normalizes timestamps and currency pairs, deduplicates by request ID, and writes the
specified `clean.csv` and `summary.json`. Additional diagnostics preserve rejection
reasons and duplicate conflicts. `analyze.py` reproduces the report's daily/hourly
and incident-window evidence from the cleaned CSV.

The supplied data produces 9,510 valid unique requests, an 85.06% cache hit rate,
and 241 failures from 1,421 provider calls. REPORT.md identifies a November 6 latency
degradation, a November 9 cache-miss/rate-limit incident, and a November 12 batch spike.
It distinguishes measured evidence from possible causes and documents cache inference.

## Run

```console
python pipeline.py data/requests.jsonl --out output/
python analyze.py --out output/
python -m unittest discover -s tests -v
```

No third-party packages are required. Generated outputs are gitignored.

## Validation and future work

Tests cover malformed lines, UTC boundaries, epoch timestamps, pair formats, missing
latency, ambiguous cache outcomes, duplicate precedence, error-rate denominators and
the output contract. Full-data results and reconciliation are in REPORT.md.

With more time, confirm the missing-cache inference with the service owner and add
deployment/cache-server events to test the incident hypotheses. For much larger
logs, replace in-memory deduplication and exact percentiles with an on-disk store
and a documented streaming quantile method.

Do not merge this PR automatically. Confirm the submission deadline before pushing.
