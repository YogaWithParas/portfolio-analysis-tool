# `sample-broken-data` — the primary interview-demonstration failure path

BUILD_BACKLOG.md ticket 5.2. Phase 5's own framing, quoted verbatim: "The
primary interview demonstration is `sample-broken-data`: *valid request +
untrustworthy data → system refuses to calculate.* That is the harder and
more interesting judgment ... All three fixtures are permanent product
features reachable in one click, not test artefacts."

## What's here

- `portfolio.csv` — a **syntactically valid** STAGE 1 INGEST input: four
  `BRKN*` tickers, each weighted `0.25`, summing exactly `1.0`. No
  duplicate tickers, no malformed weights, a plausible weight total —
  this file passes INGEST cleanly. There is nothing wrong with the
  *portfolio* here; only the *market data* is untrustworthy.
- `prices.csv` — a frozen, committed, entirely **synthetic** price panel
  (four `BRKN*` tickers — a deliberate "BRKN" ["broken"] prefix, chosen
  specifically so it cannot be visually mistaken for Berkshire Hathaway's
  real `BRK.A`/`BRK.B` tickers — over 160 plain business days,
  2022-01-03 through 2022-08-12) engineered to trip exactly two of
  TECH_SPEC.md §4 STAGE 2 VALIDATE's data-quality checks, deliberately
  isolated from one another, for a combined **three** distinct FAIL
  `CheckResult`s. See `generate_prices.py`'s own module docstring for the
  full generative method, exact missing-row schedule, and independently
  hand-computed expected measured values for every check.
- `generate_prices.py` — the deterministic (no random seed needed — see
  its own docstring for why) generation script, committed for
  auditability, mirroring `fixtures/sample-balanced/generate_prices.py`'s
  own precedent. Not imported or executed by `FixtureProvider` or any
  test at run time.
- `tests/test_sample_broken_data_fixture.py` — the dedicated proof, run
  against these exact committed files via `run_full_pipeline`, exactly
  mirroring `tests/test_sample_balanced_fixture.py`'s own structure for
  ticket 5.1.

## What this fixture proves (ticket 5.2's acceptance criterion, verbatim)

"`INGEST` `PASS` → `VALIDATE` `FAIL` → six stages `NOT_RUN`; no analytics
produced; ≥ 2 distinct check classes reported with measured values and
thresholds."

Running `run_full_pipeline` against these two committed files (as of
`date(2022, 8, 12)`, a `lookback` of `timedelta(days=221)` — chosen so the
requested lookback's own start date lands exactly on `prices.csv`'s first
row, keeping every common-window check a clean `PASS` and leaving only the
two archetypes below as this run's non-`PASS` findings) produces:

- `INGEST` → `PASS` (the portfolio file above is valid by construction).
- `VALIDATE` → `FAIL`, with **three** distinct FAIL `CheckResult`s, each
  carrying a real measured value and threshold:
  - `no_excessive_consecutive_gap_run` — `BRKND` has an 8-row contiguous
    gap (`measured_value["BRKND"] == 8.0`), strictly longer than
    `QualityThresholds().max_gap_days == 5.0`.
  - `coverage_ratio_meets_threshold` — `BRKNC` has only 40 real
    observations against 155 holiday-aware expected ones over the shared
    request window (`measured_value["BRKNC"] == 40 / 155 ≈ 0.258`),
    strictly below `QualityThresholds().fail_coverage_ratio == 0.90`.
  - `min_observations_per_asset` — `BRKNC`'s raw observation count
    (`measured_value["BRKNC"] == 40.0`) is strictly below
    `QualityThresholds().min_observations_per_asset == 60.0`,
    independently of the ratio check above.
- `TRANSFORM`, `ANALYZE`, `CHECK_MANDATE`, `OPTIMIZE`, `COMPARE`, `EXPLAIN`
  → all `NOT_RUN` (`pipeline/runner.py`'s short-circuit: only `FAIL`
  halts the pipeline, and `VALIDATE` is the second of eight stages).
  No `mu`/`sigma`/`optimization_result`/`comparison_result`/`explanation`
  is ever produced for this run.

## A deliberate scope decision: no "unresolvable ticker" column here

BUILD_BACKLOG.md ticket 5.2's own brief names three broken-data
archetypes: "one unresolvable ticker · one with insufficient usable
history under the coverage/observation thresholds · one with a gap
condition beyond the FAIL threshold." This fixture deliberately builds
only the latter two, each cleanly isolated onto its own ticker
(`BRKNC`/`BRKND` respectively), for a combined three distinct FAIL check
classes — comfortably exceeding the ticket's own "≥ 2 distinct check
classes" acceptance criterion.

The "one unresolvable ticker" archetype is not represented, for a reason
specific to this codebase's current mechanics, not a shortcut taken for
convenience — documented at full length in `generate_prices.py`'s own
module docstring and in `tests/test_sample_broken_data_fixture.py`'s own
module docstring. In short: `pipeline/stages.py`'s `_stage_validate`
catches `adapters/fixtures.py`'s `UnknownFixtureTickerError` (raised the
moment any requested ticker is entirely absent as a panel column) and
returns `StageResult.fail(...)` **immediately**, before any
`CheckResult`-producing registry function ever runs — so a genuinely
absent-column ticker cannot co-occur, in one reported
`DataQualityReport`, with the two `CheckResult`-shaped archetypes above.
The alternative reading (a ticker present as a column but with zero real
observations anywhere in the requested window) does reach the registry,
but `domain.quality.compute_common_window` collapses the *entire
portfolio's* shared aligned common window to empty the moment **any**
requested ticker has zero observations — a disproportionately large,
whole-request blast radius for what the ticket's own brief frames as one
ticker's problem, and one that would overshadow, under a single
whole-request `check_common_window_meets_minimum_observations` FAIL
naming every ticker as affected, the two cleanly individually-attributable
failures this fixture is built to demonstrate instead. This is a
documented, deliberate scope decision, not a silently narrowed
implementation — but no separate document or instruction explicitly
"sanctions" omitting this archetype. BUILD_BACKLOG.md's ticket 5.2 row and
the Application-Ready gate criterion (`BUILD_BACKLOG.md` line ~156, "names
each failed check with measured value and threshold") both express the
testable bar as "≥ 2 distinct check classes reported with measured values
and thresholds" — neither one names the unresolvable-ticker archetype
specifically in its acceptance-criterion clause (that phrase appears only
in the row's descriptive "Item" column, not its "Acceptance criterion"
column). The omission is justified solely by the verified architectural
constraint documented immediately above: a genuinely-unresolvable ticker
cannot co-occur, in one reported `DataQualityReport`, with
`CheckResult`-shaped findings from other tickers, because `_stage_validate`
halts on the provider's `ValueError` before any registered check runs. The
fixture as built satisfies the AC's actual literal numeric bar (three
distinct FAIL check classes, exceeding the required two) with genuinely
attributable, independently-verified measured values and thresholds
instead.

## Deliberately not built here

`sample-bad-input` (BUILD_BACKLOG.md ticket 5.3 — a malformed *portfolio*
CSV, a STAGE 1 INGEST concern with no price data involved) and the
cross-fixture end-to-end test suite (ticket 5.4) are separate, later
tickets. Neither is built or modified by this ticket.
