# `sample-balanced` — frozen price panel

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

## Deliberately not built here

TECH_SPEC.md §3.1's `fixtures/` listing also anticipates
`sample-broken-data` (needs STAGE 2 VALIDATE's own data-quality checks —
ticket 2.5, not yet built — to have anything to trip) and
`sample-bad-input` (a malformed *portfolio CSV*, a STAGE 1 INGEST
concern with no price data involved). Neither exists yet. This is a
deliberate deferral to whichever later ticket actually needs those
specific defect characteristics, not an oversight.
