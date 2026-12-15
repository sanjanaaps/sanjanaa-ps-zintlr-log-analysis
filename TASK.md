# Log Analysis

## Background
We run a **currency-rate cache service**. Apps ask it for exchange rates (e.g. USD → INR).
If the rate is in the cache, it answers fast (**hit**). If not, it calls an external rate provider
(**miss**), which is slow, costs money and sometimes fails or rate-limits us.

You're given **two weeks of request logs** (1–14 Nov 2026): [`data/requests.jsonl`](data/requests.jsonl).
The team wants to know how the service is doing. The logs are messy, because several services
and versions wrote them over time.

## The data
One JSON object per line:

| field | meaning |
|---|---|
| `request_id` | unique id of a request |
| `ts` | when the request happened (see notes below) |
| `client` | which app sent it |
| `pair` | currency pair asked for, e.g. `USD/INR` |
| `cache` | `hit` or `miss` |
| `upstream_status` | HTTP status from the external provider; `null` if it was not called |
| `latency_ms` | total time we took to answer |
| `response_status` | HTTP status we returned to the app |

**Known facts from the team** (everything else, you'll have to work out yourself):
- Timestamps without any timezone information are in **UTC**.
- A valid pair is two 3-letter currency codes (e.g. `USD/INR`). The same pair can be written in different ways.
- The external provider is only called on a cache **miss**.
- `latency_ms = -1` means "not measured".
- Use **UTC** for all days and hours in your report.

---

## What to build

### 1. A cleaning pipeline (Python; pandas is fine)
A script you can run like:
```bash
python pipeline.py data/requests.jsonl --out output/
```
It should:
- read the raw file **without crashing** on bad lines
- clean and normalise every field into a consistent format
- remove duplicates
- write a **clean dataset** and a **summary** of the numbers (format below)
- print a short **data-quality summary**: how many rows were dropped or fixed, and why

Put the parsing / cleaning logic in functions and **write unit tests** for the tricky ones.

#### Required output format (must match exactly)
We check every submission **automatically**. Your script must be called `pipeline.py`, sit at the root
of your repo, and when run as `python pipeline.py <input.jsonl> --out <folder>` it must write:

**`<folder>/clean.csv`**: one row per **valid, unique** request, with these columns:

| column | format |
|---|---|
| `request_id` | as in the input |
| `ts_utc` | ISO-8601 in **UTC**, e.g. `2026-11-03T14:05:22.123+00:00` |
| `client` | as in the input |
| `pair` | `AAA/BBB`, uppercase |
| `cache` | `hit` or `miss` (never empty) |
| `upstream_status` | integer, or empty if the provider wasn't called |
| `latency_ms` | number, or **empty** if not measured / invalid |
| `response_status` | integer |

**`<folder>/summary.json`**: your numbers, with **exactly** this structure (percentages as 0–100, 2 decimals):
```json
{
  "total_lines": 0,
  "malformed_lines": 0,
  "duplicates_removed": 0,
  "invalid_pairs": 0,
  "valid_requests": 0,
  "hit_rate_overall": 0.0,
  "hit_rate_by_day": {"2026-11-01": 0.0, "...": 0.0},
  "latency_ms": {"hit": {"p50": 0, "p95": 0}, "miss": {"p50": 0, "p95": 0}},
  "upstream_error_rate_by_day": {"2026-11-01": 0.0, "...": 0.0},
  "top_pairs": [{"pair": "AAA/BBB", "requests": 0}]
}
```
- `total_lines` = non-empty lines in the file
- `upstream_error_rate_by_day` = share of **provider calls** that day that did not return `200`
- `top_pairs` = the top 5, most requests first

### 2. A report: `REPORT.md` (at the root of your repo)
Answer these, with the numbers your pipeline produced:

1. **Data quality:** how many lines were in the file, and what was wrong with them? How many unique, valid requests are left?
2. **Cache hit rate:** overall and **per day**.
3. **Latency:** p50 and p95 for hits vs misses.
4. **Provider errors:** what share of provider calls failed, per day? At which hours do we get rate-limited (`429`) the most?
5. **Top 5 currency pairs** by number of requests.
6. **Anything unusual?** Look for incidents or odd patterns. For each one: *what* happened, *when* (UTC),
   the evidence, and your best guess at the cause. Keep it short and plain, like you're writing to a teammate.

Charts are welcome but optional. Clear tables are enough.

### 3. One recommendation
At the end of the report, in 5 lines or fewer: if you could change **one thing** about how this service
writes its logs, what would it be and why?

---

## How to submit

### 1. Follow the required interface exactly
Every submission is first checked **automatically**, then reviewed by a person.
Follow the **"Required interface"** section above exactly. If a file name, command, port or
output format is different, the automatic check fails even if your logic is correct.
`pipeline.py` and `REPORT.md` must be at the **root** of your repo.

Test your own work properly before submitting. Writing your own tests is part of the job.

### 2. Git and GitHub (mandatory)
- Create a **public** GitHub repo for this task, named **`<your-full-name>-zintlr-log-analysis`**
  (lowercase, words joined with `-`), e.g. `riya-sharma-zintlr-log-analysis`.
- Commit as you go. We **read your commit history**: small commits with clear messages are better than one big "final" commit.
- Do the work on a **feature branch** and open a **Pull Request** into `main`. Write a proper PR description:
  what you did, how to run it and what you would improve with more time. **Do not merge it yourself.**
- **To submit:** email your recruiter the **link to your GitHub repo** and the **link to your Pull Request**.
  Don't send a zip; we'll review the code directly on GitHub.
- **Don't push anything after the deadline.** We review the last commit made before the deadline.

### 3. AI coding tools are allowed (and encouraged)
Use Claude, Cursor, Copilot, ChatGPT or anything else you like.
But **you must understand every line you submit.** In the follow-up call we'll ask you to explain and change your code live.

Add a short `AI_USAGE.md` to your repo:
- Which tools you used and for what
- One thing the AI got **wrong** or you had to correct, and how you noticed

### 4. README
Your repo needs a `README.md` with:
- How to install and run it (exact commands)
- How to run your tests
- Any assumptions or decisions you made, and why

### 5. Ask questions
If something is unclear, email your recruiter. Asking a good question is a plus, not a minus.
If you can't get an answer in time, **write down your assumption** in your README and move on.

### 6. Follow-up call (~20 min)
If shortlisted, you'll walk us through your solution, and we'll ask you to make a small change live.

## What we look for (in order)
1. **It works** and handles the bad cases, not just the happy path
2. **You understand it**: you can explain why, not just what
3. **Clean, readable code** with sensible structure and names
4. **Tests** for the important parts
5. **Clear communication**: README, PR description, commit messages

You do **not** need to finish everything to be shortlisted. A smaller, solid and well-explained
solution beats a big, half-working one. If you run out of time, list what's left in the PR description.

## Extra rules for this task
- **Don't commit the output files**, only the code and `REPORT.md`. We'll run your pipeline ourselves.
- Mention **every assumption** you made about the data in the README.

**Suggested time:** 1 day.
