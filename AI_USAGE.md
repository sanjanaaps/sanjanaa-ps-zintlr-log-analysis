# AI assistance

OpenAI Codex was used to inspect the supplied data, implement the cleaning and
analysis functions, write tests, run the pipeline and draft the report and runbook.
The report's counts and incident evidence come from executing code on the supplied
JSONL file, not from invented examples.

One number that needed correction was the duplicate count. Initial profiling found
253 repeated IDs among parseable source rows. The cleaning pipeline removes invalid
pairs before deduplicating, and one repeated ID belongs to an invalid-pair row.
Reconciliation of the output counts showed that `duplicates_removed` must therefore
be 252. The report explicitly explains this difference, and tests cover validation
before deduplication.

The committed-source reproduction check also exposed a real bug: JSON error offsets
changed when Git converted the input to Windows CRLF line endings. The required CSV
and summary matched, but quality.json did not. Parsing now removes physical line
terminators before decoding JSON; a regression test covers LF/CRLF equivalence, and
.gitattributes preserves the supplied dataset bytes.

The submitter still needs to review and understand the implementation before the
follow-up interview. AI assistance is not a claim that this review has already happened.
