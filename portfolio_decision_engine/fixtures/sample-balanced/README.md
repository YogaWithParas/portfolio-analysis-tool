# `sample-balanced` — frozen price panel + breaching current portfolio

BUILD_BACKLOG.md ticket 2.2. `prices.csv` in this directory is
**entirely synthetic, generated data** — it is **not** real historical
market data for any real security. The nine ticker symbols (`SYNA`
through `SYNI`) do not correspond to any real, tradable instrument;
they exist solely as this project's frozen demo/test universe.

- Generated deterministically (fixed seed) by `generate_prices.py` in
  this directory. Re-running that script reproduces `prices.csv`
  byte-for-byte. See that script's own module docstring for the exact
  generative model (a one-factor return model) and parameters.
- 9 tickers, business-day dates `2020-01-02` through `2022-12-30`
  (782 rows) — roughly three years of daily-ish observations.
- One column per ticker: a single adjusted-close value per `PRICE_ADJ`
  (`domain/conventions.py`). No OHLCV columns are fabricated.
- Read by `FixtureProvider` (`portfolio_decision_engine/adapters/fixtures.py`),
  the `PriceProvider` (`domain/market_data.py`) adapter used by the test
  suite and demo paths so nothing needs network access
  (TECH_SPEC.md §3.2).

## `portfolio.csv` — the current portfolio (BUILD_BACKLOG.md ticket 5.1)

MVP_SPEC.md §6.1 / BUILD_BACKLOG.md ticket 5.1: the `sample-balanced`
demonstration route is "a valid nine-asset portfolio that **breaches
its mandate**, so there is a genuine reason to rebalance." `portfolio.csv`
is that current portfolio, committed as a real STAGE 1 INGEST input file
(a `ticker,weight` table — the format `domain/ingest.py`/`adapters/ingest.py`
parse), not merely an inline string constructed inside test code.

- All 9 `SYN*` tickers present, each with a positive weight, sum
  exactly `1.0` — valid by construction, so this portfolio passes
  `INGEST` and `VALIDATE` cleanly.
- `SYNA` is weighted `0.30`; the remaining 8 tickers are weighted
  `0.0875` each (`0.30 + 8 × 0.0875 = 1.0`). Evaluated against
  `balanced-mandate-v1` (`config/mandates.yaml`: `MAX_POSITION`, a 25%
  per-position ceiling applying to every ticker), `SYNA` at 30%
  genuinely breaches `MAX_POSITION` — this is the "genuine reason to
  rebalance" the happy path narrates, not a fabricated failure.
- Same weight vector already used as the flagship `run_full_pipeline`
  fixture scenario since BUILD_BACKLOG.md ticket 4.3
  (`tests/test_stages.py`'s
  `test_run_full_pipeline_end_to_end_happy_path_against_the_real_fixture_panel`);
  committing it here as a real file gives that same scenario a
  permanent, named, on-disk fixture identity independent of any one
  test's own inline CSV string, per this ticket's "permanent product
  feature, not test artefact" framing. See
  `tests/test_sample_balanced_fixture.py` for the dedicated proof that
  loading this exact committed file through `run_full_pipeline` runs
  all eight stages to completion with `CHECK MANDATE` returning `WARN`.

## Deliberately not built here

TECH_SPEC.md §3.1's `fixtures/` listing also anticipates
`sample-broken-data` (needs STAGE 2 VALIDATE's own data-quality checks —
ticket 2.5, not yet built — to have anything to trip) and
`sample-bad-input` (a malformed *portfolio CSV*, a STAGE 1 INGEST
concern with no price data involved). Neither exists yet. This is a
deliberate deferral to whichever later ticket actually needs those
specific defect characteristics, not an oversight.
