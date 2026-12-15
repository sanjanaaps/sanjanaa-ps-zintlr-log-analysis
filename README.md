# Currency-rate cache log analysis

Cleans the supplied two-week request logs and reports cache hits, latency, provider
errors and unusual traffic. The original task is preserved in [TASK.md](TASK.md).
Read [REPORT.md](REPORT.md) for the findings and [AI_USAGE.md](AI_USAGE.md) for AI assistance.

## Setup

Use Python 3.10 or later. The pipeline, analysis script and tests use only the Python
standard library; no pip install or external services are required.

From this repository root (`task3_log_analysis`):

```console
python pipeline.py data/requests.jsonl --out output/
python analyze.py --out output/
python -m unittest discover -s tests -v
```

The first command is the exact required interface. It prints a short quality summary
and writes:

- `output/clean.csv`: the required eight columns, in the required order.
- `output/summary.json`: exactly the required summary keys, without extra diagnostics.
- `output/quality.json`: additional repair/rejection counts, line numbers and duplicate conflicts.

The second command reads the cleaned CSV and writes `output/analysis.json` containing
reproducible daily/hourly aggregates and the report's incident comparisons. The named
incident windows in `analyze.py` are specific to this supplied November 2026 dataset;
they are comparisons chosen during analysis, not a general-purpose anomaly detector.

All generated output files are gitignored. Run the commands to recreate them.
Only the original input dataset, source code, tests and written documentation are committed.

## Results and validation

The supplied file produces **9,510 valid unique requests** from **9,828 non-empty lines**:
25 malformed, 41 invalid-pair rows, and 252 valid duplicate rows are removed. The overall
hit rate is **85.06%**. The report includes all 14 daily rates and the top five pairs.

All 18 tests passed. The full-input output was independently checked for row accounting,
unique IDs, UTC timestamps, daily rates and percentiles using Python statistics. A separate
export of the committed source also passed all 18 tests and reproduced all four output
files byte-for-byte. This is a committed-source export check, not a GitHub clone test.
Tests do not require access to another task or package.

## Data decisions and assumptions

### Reading and rejection order

- Non-empty means the physical input line contains something other than whitespace.
  Blank lines are counted only in the additional quality report.
- Invalid UTF-8, invalid JSON, non-object JSON values and nonstandard JSON constants
  such as NaN/Infinity count as malformed lines. The reader continues on the next line.
- A valid row requires non-empty string request ID and client, a valid pair, a parseable
  timestamp, a valid response status and a resolvable cache outcome.
- Validation order is identifiers/client, pair, timestamp, HTTP statuses, cache, latency.
  A rejected row contributes to its first applicable rejection reason, not every possible
  defect. In this dataset, the only field-validation rejections are invalid pairs.
- `invalid_pairs` counts rejected rows, including an invalid repeated request. It is not
  a count of distinct bad pair strings or unique request IDs.

### Timestamp handling

- Timezone-aware ISO timestamps convert to UTC. Naive strings are UTC, as specified.
- Numeric values with absolute magnitude at least 100 billion are Unix milliseconds;
  smaller values are Unix seconds. Numeric strings use the same rule. This heuristic is
  for modern application logs, not arbitrary historical dates. All numeric timestamps
  in the supplied dataset are milliseconds.
- Epoch conversion uses decimal arithmetic to avoid floating-point millisecond drift.
  Sub-microsecond numeric precision is truncated to Python datetime's microsecond precision.
- Every output timestamp includes `+00:00`. Serialization uses milliseconds, or
  microseconds when needed to preserve finer source precision. Date-only strings are rejected.
- No rows are discarded solely for lying outside the expected two-week period. Dates and
  hour buckets always derive from the normalized UTC timestamp.

### Currency pairs and status codes

- Accept exactly two ASCII three-letter currency codes, case-insensitively. A slash,
  hyphen, whitespace or no separator is allowed; URL encoding is decoded once.
- Extra surrounding/separator whitespace is ignored. Multiple slashes, missing letters,
  extra currencies and digits are rejected instead of repaired by guessing.
- The task defines validity structurally, so there is no external currency-code whitelist.
- HTTP statuses must be integers 100?599. Three-digit numeric strings also normalize to
  integers. Booleans, other strings and float status values are invalid.
- A null/absent upstream status means no provider call. Unknown/malformed non-null status
  is rejected, not converted to a fabricated success or silently discarded call.

### Missing cache labels

- Normalize explicit `hit`/`miss` labels by trimming and lowercasing.
- If the label is missing/empty and upstream status is present, infer `miss`.
- If the label is missing/empty, upstream status is null and response status is 200,
  infer `hit`. This assumes a successful response without a provider call came from
  cache; the source brief supports the normal hit/miss flow but does not prove it for
  every incomplete row. The report calls out the assumption and the affected counts.
- An unsuccessful response without upstream evidence cannot establish a missing cache
  outcome and is rejected. Unrecognized non-empty cache labels are rejected too.
- An explicit hit with a recorded provider call is contradictory and rejected. An
  explicit miss without a provider call remains a miss but is not counted as a call.
  The latter case does not occur among retained rows in the supplied dataset.

### Latency, duplicates and preservation

- Numeric latency strings become numbers. Zero is valid. `-1` means unmeasured.
  Missing, negative, non-finite, boolean and non-numeric values become empty CSV cells.
  These rows still contribute to request/error counts but not latency percentiles.
- Preserve request ID and client strings exactly, as the required interface specifies.
- Validate first, then retain the **first valid row in file order** for each exact ID.
  An invalid first copy cannot hide a later valid one. Do not combine fields from
  different copies or replace the first valid record with a later conflicting one.
- Duplicate diagnostics compare normalized values. In this file, 19 valid duplicate
  rows differ only in timestamp precision; they are counted and documented.
- CSV keeps retained input order. Upstream status and latency use empty cells for missing
  values, rather than the strings `None`, `null` or `NaN`.

### Metrics

- Hit rate = retained hits / retained requests. Percentages are 0?100, rounded to two decimals.
- Provider error rate = non-200 upstream statuses / non-null upstream statuses. All
  non-200 codes count as errors, exactly as required, including any future 3xx statuses.
- Days are keys for dates represented by valid rows. If a represented day has zero
  provider calls, its error rate is 0.0 by convention; this does not imply observed success.
- Percentiles use sorted measured values and linear interpolation at `(n-1)*p`.
  Percentile values are rounded to two decimals. An empty latency group produces JSON
  null because there is no measurement; an empty dataset has a hit rate of 0.0.
- Top pairs sort by descending count, then alphabetical pair for ties. At most five
  entries are returned. Daily output keys sort chronologically.
- Each request row describes at most one recorded provider call. Internal provider
  retries cannot be reconstructed from these fields and are not invented.
- Causes in REPORT.md are hypotheses. These logs do not include deployment events,
  cache internals or separate provider/network timing.

## Implementation map

- `pipeline.py`: parsing, normalization, deduplication, summary generation and CLI.
- `analyze.py`: daily/hourly distributions and incident-window comparisons.
- `tests/test_pipeline.py`: dependency-free unit and file-level tests.
- `REPORT.md`: actual findings, limitations and one logging recommendation.
- `TASK.md`: original instructions.

The implementation keeps normalized records and duplicate IDs in memory, which is
appropriate for this approximately 1.8 MB dataset. Much larger files would need a
bounded-memory/on-disk approach. Output files are individually replaced using temporary
files; the set of three files is not a multi-file atomic transaction.

## Git and submission

The local repository has a `main` branch preserving the assignment/input and a
`feature/log-analysis` branch with implementation commits. A public GitHub repo named
`<your-full-name>-zintlr-log-analysis` and an unmerged PR still require the confirmed
full-name slug, destination account and deadline. No GitHub publication or recruiter
email has been performed. [PR_DESCRIPTION.md](PR_DESCRIPTION.md) contains the proposed PR text.
