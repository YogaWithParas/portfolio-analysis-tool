# `sample-bad-input` — the secondary interview-demonstration failure path

BUILD_BACKLOG.md ticket 5.3. Phase 5's own framing (quoted in
`fixtures/sample-broken-data/README.md`): all three fixtures are
"permanent product features reachable in one click, not test artefacts."
`sample-bad-input` is the third: a malformed *portfolio* CSV that TECH_SPEC.md
§4 STAGE 1 INGEST itself rejects, before any price data is ever
consulted.

## What's here

- `portfolio.csv` — a **syntactically well-formed** CSV (readable, a
  single unambiguous `ticker`/`weight` column pair, non-empty, every
  weight numeric) that nonetheless fails STAGE 1 INGEST for two of
  TECH_SPEC.md §4 STAGE 1's own named FAIL bullets at once:
  - **duplicate tickers** — `AAA` appears in two of the three data rows.
  - **raw weight sum outside `[0.5, 1.5]`** — the three raw weights
    (`1.0 + 1.0 + 1.0 = 3.0`) sum to `3.0`, outside the plausible band
    both as a direct decimal reading and as a percentage reading
    (`3.0 / 100 = 0.03`, also outside `[0.5, 1.5]`) — so this is not a
    borderline `[0.99, 1.01]` WARN-only case (which ticket 5.3 explicitly
    excludes); it is implausible under either unit interpretation.
- No `prices.csv` — deliberately absent. INGEST fails before
  `PriceProvider.get_price_history` is ever called (`pipeline/stages.py`'s
  `run_full_pipeline`: ingestion happens entirely outside `run_pipeline`,
  and only a `ValueError` from `ingest_portfolio_from_csv_text` is caught
  before any `RunContext`, hence any provider call, exists — see that
  function's own docstring, "DESIGN DECISION 2"). TECH_SPEC.md's own
  fixture note confirms `sample-bad-input` fails at INGEST: "`sample-bad-input`
  fails here (duplicate tickers, implausible weight total)." Since INGEST
  fails before any provider call exists, this fixture needs no
  `prices.csv` at all — an inference from the mechanics described above,
  not a claim made by TECH_SPEC.md itself.
- `tests/test_sample_bad_input_fixture.py` — the dedicated proof, run
  against this exact committed file via `run_full_pipeline`, mirroring
  `tests/test_sample_broken_data_fixture.py`'s own structure for ticket 5.2.

## A verified mechanical detail: only one FAIL reason is ever raised, not two

`domain/ingest.py`'s `build_portfolio_input` checks duplicate tickers
(`find_duplicate_tickers`, over the raw `(ticker, weight)` pairs) and
raises `DuplicateTickerInPortfolioError` **before** ever calling
`interpret_units_and_build_weights` (the function that computes the raw
sum and would raise `WeightSumOutOfRangeError`). Concretely: when a CSV
has both defects, as this one deliberately does, the actual exception
raised — and hence the actual `StageResult.fail(StageName.INGEST, ...)`
message `run_full_pipeline` reports (`f"ingestion failed: {exc}"`) —
names only the duplicate-ticker condition; the weight-sum check is never
reached for this input, because the function that would perform it is
never called. This was verified by reading `domain/ingest.py`'s
`build_portfolio_input` directly (ticket 4.3), not assumed from
TECH_SPEC.md's prose.

This fixture is nonetheless built to genuinely embody **both** named
defect classes in its own data — `tests/test_sample_bad_input_fixture.py`
proves this independently, by re-reading the raw committed CSV text
directly with the stdlib `csv` module (not this project's own ingest
code) and asserting the raw weight sum (`3.0`) is independently outside
`[0.5, 1.5]`, in addition to asserting the actual pipeline-reported
`FAIL` message names the duplicate-ticker condition. The single reported `FAIL` reason is genuine
(not fabricated) for the condition it names; the second condition is
proved to genuinely exist in the fixture's own data, independent of
which one the pipeline's own check-ordering happens to surface first.

## What this fixture proves (ticket 5.3's acceptance criterion, verbatim)

"`INGEST` `FAIL` → seven stages `NOT_RUN`."

Running `run_full_pipeline` against this committed file produces:

- `INGEST` → `FAIL` (`DuplicateTickerInPortfolioError`, wrapped as
  `f"ingestion failed: {exc}"`).
- `result.outcome.halted is True`, `result.outcome.halted_at is StageName.INGEST`
  (`pipeline/runner.py`'s short-circuit: only `FAIL` halts the pipeline,
  and INGEST is the first of eight stages).
- All seven remaining stages (`VALIDATE`, `TRANSFORM`, `ANALYZE`,
  `CHECK_MANDATE`, `OPTIMIZE`, `COMPARE`, `EXPLAIN`) → `NOT_RUN`.
- No analytics artefact of any kind is produced — `result.context is None`
  entirely (no `RunContext` is ever built when ingestion itself fails;
  see `run_full_pipeline`'s own docstring, "DESIGN DECISION 2").

## Deliberately not built here

`sample-balanced` (ticket 5.1) and `sample-broken-data` (ticket 5.2) are
separate, already-built fixtures. The cross-fixture end-to-end test
suite (ticket 5.4) is a separate, later ticket that exercises all three
fixtures together; it is not built or modified by this ticket.
