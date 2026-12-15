# Currency-rate cache analysis

Period: **1?14 November 2026, UTC**. All numbers below use cleaned, deduplicated
requests unless explicitly described as source-line counts.

The service handled **9,510 valid unique requests**, with an overall cache hit rate
of **85.06%**. Cache hits were fast (p95 **26 ms**), while misses reached p95
**2,618.50 ms**. The largest failure incident was on November 9, 08:00?12:00 UTC:
all 142 requests missed cache, and 88 provider calls returned HTTP 429.

## 1. Data quality and cleaning decisions

| Outcome | Rows |
| --- | ---: |
| Non-empty source lines | 9,828 |
| Malformed JSON | 25 |
| Invalid currency-pair rows | 41 |
| Valid duplicate rows removed by request ID | 252 |
| Unique, valid requests retained | 9,510 |
| Total removed | 318 |

The accounting reconciles: **9,828 = 25 + 41 + 252 + 9,510**. There were no blank
lines or other rejected field types in this file. Invalid pairs included `USD/IN`,
`US/INR`, `USD//INR`, `XXX` and empty strings; they were rejected rather than guessed.
All 41 invalid-pair rows had response status 400 and no provider call.

Validation happens before deduplication. There are 253 repeated IDs among parseable
source rows, but one repeats an invalid-pair row already rejected. Thus the required
`duplicates_removed` counter is 252, not 253. Among the valid duplicates, 19 differed
after normalization only in timestamp precision. We retain the first valid row for
each request ID, including its original timestamp precision; other fields agree.

| Normalization or repair on retained rows | Count |
| --- | ---: |
| Timestamp formatted as UTC ISO-8601 | 9,510 |
| Unix millisecond timestamps converted | 1,881 |
| Naive timestamp strings assumed UTC | 973 |
| Pair spelling, delimiter, case or URL encoding normalized | 5,308 |
| Cache label case normalized | 948 |
| Missing cache label inferred as hit | 249 |
| Missing cache label inferred as miss | 44 |
| Numeric latency strings converted | 293 |
| Latency `-1` replaced with missing | 48 |

These counts overlap. All rows required timestamp serialization; that does **not**
mean every row contained a bad timestamp. The 48 unmeasured latencies comprise
43 hits and 5 misses. They remain in request counts but are excluded from percentiles.

**Cache-label assumption:** an existing provider status implies a miss. A successful
response (200) with no provider call is treated as a hit when the cache label is absent.
This recovers 293 retained rows. It assumes null provider status really means no call,
as documented in the brief; the logs alone cannot independently verify that assumption.
No cache status is inferred for an unsuccessful request without provider evidence.

## 2. Cache hit rate and provider errors by day

Overall: **8,089 hits / 9,510 requests = 85.06%**. There were **1,421 misses**.
In this dataset every retained miss has a recorded provider call. The calculation
uses actual non-null provider statuses, rather than assuming that equality in general.

Provider errors: **241 / 1,421 calls = 16.96%**. The breakdown is **132 HTTP 429**,
**74 HTTP 500**, and **35 HTTP 504**. These correspond to 241 service responses of 503,
or **2.53% of valid requests**. Malformed and invalid-pair rows are outside that rate.

| UTC day | Requests | Hits | Hit rate | Provider calls | Non-200 calls | Provider error rate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2026-11-01 | 618 | 515 | 83.33% | 103 | 13 | 12.62% |
| 2026-11-02 | 597 | 521 | 87.27% | 76 | 9 | 11.84% |
| 2026-11-03 | 609 | 517 | 84.89% | 92 | 12 | 13.04% |
| 2026-11-04 | 605 | 512 | 84.63% | 93 | 8 | 8.60% |
| 2026-11-05 | 601 | 521 | 86.69% | 80 | 10 | 12.50% |
| 2026-11-06 | 611 | 535 | 87.56% | 76 | 4 | 5.26% |
| 2026-11-07 | 612 | 519 | 84.80% | 93 | 7 | 7.53% |
| 2026-11-08 | 605 | 534 | 88.26% | 71 | 7 | 9.86% |
| 2026-11-09 | 592 | 389 | 65.71% | 203 | 107 | 52.71% |
| 2026-11-10 | 596 | 513 | 86.07% | 83 | 9 | 10.84% |
| 2026-11-11 | 609 | 517 | 84.89% | 92 | 12 | 13.04% |
| 2026-11-12 | 1,606 | 1,407 | 87.61% | 199 | 26 | 13.07% |
| 2026-11-13 | 627 | 561 | 89.47% | 66 | 9 | 13.64% |
| 2026-11-14 | 622 | 528 | 84.89% | 94 | 8 | 8.51% |

Provider error rate is non-200 provider responses divided by **provider calls**,
not all client requests. Daily percentages are computed independently, not averaged
to obtain the overall rate.

## 3. Latency

| Cache result | Measured requests | Missing latency | p50 (ms) | p95 (ms) |
| --- | ---: | ---: | ---: | ---: |
| Hit | 8,046 | 43 | 13.00 | 26.00 |
| Miss | 1,416 | 5 | 895.00 | 2,618.50 |

Percentiles use linear interpolation at `(n - 1) ? p`. Miss latency includes both
successful and failed provider calls. Fast failures can lower latency statistics even
when user-visible outcomes worsen, so latency should be read alongside error rates.

## 4. When rate limiting occurs

There were **132 HTTP 429 responses**. Aggregating the same UTC hour across all 14 days:

| UTC hour of day | 429 responses | Provider calls | Rate-limited share of calls |
| --- | ---: | ---: | ---: |
| 09:00?10:00 | 26 | 109 | 23.85% |
| 08:00?09:00 | 25 | 101 | 24.75% |
| 10:00?11:00 | 21 | 115 | 18.26% |
| 11:00?12:00 | 21 | 89 | 23.60% |
| 13:00?14:00 | 6 | 132 | 4.55% |

The top four hours of day are dominated by one incident, not evidence of a recurring
daily pattern. These are the busiest individual UTC date-hours for HTTP 429:

| UTC hour starting | Requests | Provider calls | 429 responses | Rate-limited share of calls |
| --- | ---: | ---: | ---: | ---: |
| 2026-11-09 09:00 | 40 | 40 | 26 | 65.00% |
| 2026-11-09 08:00 | 35 | 35 | 22 | 62.86% |
| 2026-11-09 11:00 | 33 | 33 | 21 | 63.64% |
| 2026-11-09 10:00 | 34 | 34 | 19 | 55.88% |
| 2026-11-12 13:00 | 532 | 70 | 4 | 5.71% |

The November 9 incident window alone accounts for **88/132 = 66.67%** of all rate limits.

## 5. Top currency pairs

| Pair | Requests | Share of valid requests |
| --- | ---: | ---: |
| USD/INR | 2,576 | 27.09% |
| USD/JPY | 1,673 | 17.59% |
| EUR/INR | 1,189 | 12.50% |
| USD/EUR | 1,021 | 10.74% |
| GBP/INR | 848 | 8.92% |

Pair counts combine equivalent spellings such as `usd/inr`, `USD-INR`, `USDINR`
and `USD%2FINR`. USD/JPY's high rank is strongly influenced by the November 12 batch spike.

## 6. Incidents and unusual patterns

### November 6: provider-side latency degradation without many errors

Across November 6, miss p50 was **2,537.50 ms** and miss p95 was **5,308.50 ms**.
Across the other days combined, miss p50 was **872 ms** and miss p95 **1,842.05 ms**.
The day's hit rate stayed at **87.56%**, and only **4 of 76 provider calls failed (5.26%)**.
The highest overall hourly p95 was **4,343.60 ms at 19:00?20:00 UTC**, with just 17
requests in that hour, so the all-day miss distribution is stronger evidence.
**Likely explanation:** a slow provider or network path, rather than widespread cache
failure. These logs cannot distinguish provider processing time from network delay.

### November 9, 08:00?12:00 UTC: cache misses followed by rate limiting

All **142 requests missed cache**, compared with an **86.44% hit rate** in the rest
of November 9. The window produced **100 non-200 responses out of 142 provider calls
(70.42%)**, including **88 rate limits**. All four client types were affected.
Outside this window that day, there were **7 errors in 61 calls (11.48%)**.
**Likely explanation:** cache unavailability, invalidation, or a cache-key/configuration
change forced requests upstream and triggered throttling. The logs establish the
coincidence, not the specific cause; deployment and cache-server logs would distinguish them.

Miss p50 during the incident was only **99 ms**, versus **856 ms** outside the window
that day. This apparent latency improvement reflects quick failures and is not recovery.

### November 12, 13:00?15:00 UTC: concentrated batch traffic

There were **1,059 requests** in this two-hour window, including **1,001 from batch-job**
and **1,003 for USD/JPY**. The same two hours across the other 13 days had **745 requests
combined**, an average of **57.31 per day**. That makes this window approximately
**18.48 times** the comparable daily volume.

Caching remained useful: **916/1,059 = 86.50%** hits. There were **143 provider calls**,
**23 errors (16.08%)**, and **7 rate limits**. The whole day's volume was 1,606 requests,
versus 592?627 on each other day.
**Likely explanation:** a scheduled batch or backfill concentrated on USD/JPY. Client
and pair counts support this hypothesis, but the logs do not identify the job or prove intent.

## Reproduction and limitations

```console
python pipeline.py data/requests.jsonl --out output/
python analyze.py --out output/
python -m unittest discover -s tests -v
```

The required outputs are `output/clean.csv` and `output/summary.json`.
`output/quality.json` supplies line-level rejection and duplicate diagnostics;
`output/analysis.json` supplies the daily/hourly and incident-window aggregates.
Generated outputs are deliberately not committed. Source SHA-256:
`fa33ec89069d22f82441280057a4ce7eb489659ccd5a3e7d7b617191e2533fab`.

This is descriptive analysis of a two-week sample. It cannot prove root causes or show
requests lost before logging. Missing cache labels introduce a documented inference,
and missing latency values may affect tail estimates. Repeated IDs retain the first
valid record, so conflicting timestamp precision is not synthesized or averaged.

## One logging recommendation

Adopt one versioned request-event schema across all writers, with a required explicit
cache outcome, a UTC timestamp at fixed precision, numeric latency (null when unmeasured),
and a provider-called flag. Validate that schema before emitting each event so analytics
no longer has to infer cache outcomes or reconcile incompatible field formats.
