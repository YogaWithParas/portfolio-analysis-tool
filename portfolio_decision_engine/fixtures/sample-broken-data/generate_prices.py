"""Generates `prices.csv` -- the frozen, committed price panel for `sample-broken-data`.

BUILD_BACKLOG.md ticket 5.2 -- "`sample-broken-data` (primary failure path)
... Trips market/data checks only: one unresolvable ticker, one with
insufficient usable history under the coverage/observation thresholds, one
with a gap condition beyond the FAIL threshold". See this directory's own
`README.md` for the full acceptance-criterion mapping and the documented
scope decision on the "one unresolvable ticker" archetype (summarised
again, briefly, below).

Like `fixtures/sample-balanced/generate_prices.py` (ticket 2.2), this
script is NOT imported or executed by `FixtureProvider`
(`adapters/fixtures.py`) or by any test at run time -- a one-time,
documented generation script, committed purely so `prices.csv`'s
provenance is auditable and reproducible.

--- What this data is, stated plainly -------------------------------------

`prices.csv` is entirely SYNTHETIC data, exactly like `sample-balanced`'s
own panel -- NOT real historical market data for any real security. The
four ticker symbols used here (`BRKNA`-`BRKND`, a deliberate "BRKN"
["broken"] prefix, chosen specifically to avoid any visual collision with
Berkshire Hathaway's real `BRK.A`/`BRK.B` tickers) do not correspond to
any real, tradable instrument.

--- Generation method (deterministic, no randomness needed) ----------------

Unlike `sample-balanced`'s one-factor random-walk model (built for
`covariance_matrix()` to have a realistic, non-trivial correlation
structure to shrink), this fixture is never intended to reach STAGE 3
TRANSFORM or any analytics stage at all -- its entire purpose is to trip
STAGE 2 VALIDATE's data-quality checks with exactly-known, hand-computed
measured values, and the pipeline is expected to halt at VALIDATE before
any covariance/optimisation logic ever sees this data. A smooth,
deterministic drift-plus-sinusoid formula is therefore used instead of a
random draw -- precise, reproducible without a fixed seed at all (there is
no randomness to seed), and trivially verified to never produce a
non-positive price or an accidental multi-day stale-price run:

    price[t, i] = round(
        START_PRICE[i] + DAILY_DRIFT[i] * t
        + AMPLITUDE[i] * sin(FREQUENCY[i] * t + PHASE[i]),
        4,
    )

for trading-day index `t = 0, ..., N_DAYS - 1`. `AMPLITUDE[i]` is chosen
strictly smaller than `START_PRICE[i]` for every ticker, and `DAILY_DRIFT`
is never negative, so `price[t, i] >= START_PRICE[i] - AMPLITUDE[i] > 0`
for every `t` -- every generated price is strictly positive by
construction, independent of `t`'s range. Consecutive prices are
never bit-identical (the sinusoid term keeps changing continuously), so no
ticker accidentally trips `check_no_excessive_stale_price_run` by
coincidence.

--- The date grid: plain business days, deliberately NOT holiday-aware ----

`N_DAYS = 160` consecutive `pandas` business days (`freq="B"`, Monday-
Friday only) starting `START_DATE = "2022-01-03"`, running through
`2022-08-12` inclusive. This is a **plain** weekday grid -- it does not
skip US federal holidays that fall on a weekday within this span (there
are five: MLK Day 2022-01-17, Washington's Birthday 2022-02-21, Memorial
Day 2022-05-30, Juneteenth (observed) 2022-06-20, Independence Day
2022-07-04). This is deliberate and load-bearing for this fixture's own
hand-computed test assertions: `FixtureProvider`/`domain/quality.py` never
skip a row just because it happens to fall on a real-world market holiday
-- a row is present or absent purely by what this CSV contains. Every
`BRKNA`/`BRKNB`/`BRKND` price row below IS populated on all 160 of these
plain business days, including the five holiday weekdays; only
`domain.quality.build_history_coverage_report`'s own *expected*-observation
denominator is holiday-aware (`_HOLIDAY_AWARE_TRADING_DAY`, ticket 2.7) --
it computes 155 expected business days over this exact 160-plain-day span
(160 minus the five holiday weekdays above), independently reproducible
via `pandas.tseries.offsets.CustomBusinessDay` +
`pandas.tseries.holiday.USFederalHolidayCalendar` with `Columbus Day`/
`Veterans Day` filtered out (mirroring, not importing, `domain/quality.py`'s
own `_NYSEApproximateHolidayCalendar` -- see
`tests/test_sample_broken_data_fixture.py`'s own module docstring for this
independently-recomputed value, used as this fixture's test's
ground truth, not derived from the check function under test). This is
exactly why the two "clean" control tickers below (`BRKNA`/`BRKNB`, and
`BRKND` outside its own deliberate gap) show `coverage_ratio` clamped to
`1.0` (`observation_count=160 > expected=155` -- see
`domain/quality.py`'s own documented `min(1.0, raw_ratio)` clamp) rather
than something below `1.0`: this fixture does not attempt to line prices
up with a genuine NYSE trading calendar, on purpose, exactly like
`sample-balanced` never claims to.

--- The four tickers, and exactly what each is built to trip ---------------

  `BRKNA`, `BRKNB` -- CONTROL tickers. Every one of the 160 plain business
  days has a real price. Included specifically so this fixture's test can
  show the data-quality failures below are individually attributable to
  specific tickers, not an artefact of the whole universe being broken --
  matching this project's standing "never silently drop, substitute or
  reweight an asset" invariant's own attribution requirement.

  `BRKNC` -- "one with insufficient usable history under the
  coverage/observation thresholds" (BUILD_BACKLOG.md ticket 5.2's own
  phrase). Built from 24 repeating 6-row cycles (a real price, then
  exactly 5 missing rows -- `MISSING_RUN_LENGTH = 5`, never exceeding
  `QualityThresholds().max_gap_days == 5`, i.e. this ticker is
  deliberately built to NOT also trip the gap-run check below, keeping
  this ticket's two archetypes cleanly separated) covering trading-day
  indices `0..143`, followed by 16 consecutive real-price rows
  (`144..159`) so this ticker's own `first_observation`/`last_observation`
  match every other ticker's (index `0`/`159`) and this fixture's shared
  common window is therefore unaffected by `BRKNC`'s sparseness (see this
  module's own "why not a zero-observation 'unresolvable' ticker" note,
  below). Real-price row count: `24 + 16 = 40`. Missing row count:
  `24 * 5 = 120`. `40 + 120 == 160 == N_DAYS`, exactly.
  `observation_count = 40`, strictly below
  `QualityThresholds().min_observations_per_asset == 60`
  (`check_minimum_observations_per_asset` FAILs). `coverage_ratio =
  40 / 155 ≈ 0.258`, strictly below
  `QualityThresholds().fail_coverage_ratio == 0.90`
  (`check_coverage_ratio_meets_threshold` FAILs). Both figures are
  reproduced independently, from these same construction parameters, in
  `tests/test_sample_broken_data_fixture.py` -- not read back out of this
  fixture's own generated CSV.

  `BRKND` -- "one with a gap condition beyond the FAIL threshold"
  (BUILD_BACKLOG.md ticket 5.2's own phrase). Real prices on every one of
  the 160 plain business days EXCEPT trading-day indices `80..87`
  inclusive (`GAP_RUN_LENGTH = 8` consecutive missing rows), strictly
  longer than `QualityThresholds().max_gap_days == 5`
  (`check_no_excessive_consecutive_gap_run` FAILs, `measured_value=8.0`,
  `threshold=5.0`). `observation_count = 160 - 8 = 152`, comfortably above
  `min_observations_per_asset == 60` (that check PASSes for `BRKND`).
  `coverage_ratio = 152 / 155 ≈ 0.981`, comfortably above
  `warn_coverage_ratio == 0.95` (that check PASSes, not merely WARNs, for
  `BRKND`) -- this ticker is built to trip exactly ONE check, cleanly
  isolating the "gap condition" archetype from the "insufficient history"
  one `BRKNC` demonstrates.

--- Why there is no fifth, "unresolvable ticker" column here ---------------

BUILD_BACKLOG.md ticket 5.2's own brief names three archetypes, including
"one unresolvable ticker". This fixture deliberately does NOT include one,
for a reason specific to this codebase's current mechanics (documented at
length in `tests/test_sample_broken_data_fixture.py`'s own module
docstring, summarised here): `adapters/fixtures.py`'s `FixtureProvider`
raises `UnknownFixtureTickerError` -- a `ValueError` -- the moment ANY
requested ticker is entirely absent as a column, and
`pipeline/stages.py`'s `_stage_validate` catches that at the very top of
the function and returns `StageResult.fail(...)` immediately, before
`run_registered_checks`/`run_coverage_threshold_checks`/
`run_common_window_checks` ever execute -- so a genuinely-absent-column
ticker cannot co-occur, in one reported `DataQualityReport`, with the two
`CheckResult`-shaped archetypes above. The other candidate reading --
a ticker present as a column but with zero real observations anywhere in
the requested window -- does reach the registry (it does not raise), but
`domain.quality.compute_common_window` returns `(None, None)` the moment
ANY requested ticker has zero observations, which collapses the *shared*
aligned common window to empty for the ENTIRE portfolio (not merely for
that one ticker) -- an honest but disproportionately large blast radius
for a single ticker's data problem, and it would mask, under a single
whole-request `check_common_window_meets_minimum_observations` FAIL
naming every ticker as affected, the two cleanly individually-attributable
failures this fixture is built to demonstrate. This fixture instead
demonstrates the other two archetypes verbatim, cleanly isolated from one
another, for a combined THREE distinct FAIL check classes
(`coverage_ratio_meets_threshold`, `min_observations_per_asset`,
`no_excessive_consecutive_gap_run`).

No separate document or instruction explicitly "sanctions" omitting the
unresolvable-ticker archetype. BUILD_BACKLOG.md's ticket 5.2 row and the
Application-Ready gate criterion (`BUILD_BACKLOG.md` line ~156, "names
each failed check with measured value and threshold") both express the
testable bar as "≥ 2 distinct check classes reported with measured values
and thresholds" -- neither names the unresolvable-ticker archetype in its
acceptance-criterion clause (that phrase appears only in the row's
descriptive "Item" column). This fixture's three FAIL check classes
comfortably exceed that literal numeric bar of two, with genuinely
attributable, independently-verified measured values and thresholds.
"""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd

TICKERS: tuple[str, ...] = ("BRKNA", "BRKNB", "BRKNC", "BRKND")

START_DATE = "2022-01-03"
N_DAYS = 160

START_PRICE: dict[str, float] = {
    "BRKNA": 100.0,
    "BRKNB": 250.0,
    "BRKNC": 60.0,
    "BRKND": 150.0,
}
DAILY_DRIFT: dict[str, float] = {
    "BRKNA": 0.05,
    "BRKNB": 0.08,
    "BRKNC": 0.03,
    "BRKND": 0.04,
}
AMPLITUDE: dict[str, float] = {
    "BRKNA": 2.0,
    "BRKNB": 3.0,
    "BRKNC": 1.5,
    "BRKND": 2.5,
}
FREQUENCY: dict[str, float] = {
    "BRKNA": 0.30,
    "BRKNB": 0.25,
    "BRKNC": 0.35,
    "BRKND": 0.28,
}
PHASE: dict[str, float] = {
    "BRKNA": 0.0,
    "BRKNB": 1.0,
    "BRKNC": 2.0,
    "BRKND": 3.0,
}

# `BRKNC`'s repeating cycle -- see this module's docstring.
MISSING_RUN_LENGTH = 5
CYCLE_LENGTH = MISSING_RUN_LENGTH + 1  # one real-price row, then the gap
N_CYCLES = 24
BRKNC_CYCLE_ROWS = CYCLE_LENGTH * N_CYCLES  # 144
# Trading-day indices 0..143 covered by cycles; 144..(N_DAYS - 1) trail off
# real-priced, so BRKNC's own last_observation matches every other
# ticker's (index N_DAYS - 1).
assert BRKNC_CYCLE_ROWS < N_DAYS

# `BRKND`'s single contiguous gap -- see this module's docstring.
GAP_RUN_LENGTH = 8
GAP_START_INDEX = 80
GAP_END_INDEX = GAP_START_INDEX + GAP_RUN_LENGTH  # exclusive, 88

DEFAULT_OUTPUT_PATH = Path(__file__).resolve().parent / "prices.csv"


def _price(ticker: str, t: int) -> float:
    """`price[t, i]` per this module's docstring formula. Always strictly positive."""
    return round(
        START_PRICE[ticker]
        + DAILY_DRIFT[ticker] * t
        + AMPLITUDE[ticker] * math.sin(FREQUENCY[ticker] * t + PHASE[ticker]),
        4,
    )


def _is_missing_for_brknc(t: int) -> bool:
    """`True` for exactly the 120 trading-day indices `BRKNC` has no observation on."""
    if t >= BRKNC_CYCLE_ROWS:
        return False
    position_in_cycle = t % CYCLE_LENGTH
    return position_in_cycle != 0  # position 0 of each cycle is the real-price row


def _is_missing_for_brknd(t: int) -> bool:
    """`True` for exactly the 8 contiguous trading-day indices `BRKND` has no observation on."""
    return GAP_START_INDEX <= t < GAP_END_INDEX


def generate_panel() -> pd.DataFrame:
    """Generate the synthetic, ticker-labelled, adjusted-close price panel with its deliberate gaps.

    Returns a `pandas.DataFrame` indexed by a PLAIN (non-holiday-aware)
    business-day `DatetimeIndex` of length `N_DAYS`, one column per ticker
    in `TICKERS`, `NaN` at exactly the indices documented in this module's
    docstring for `BRKNC`/`BRKND`. See this module's docstring for why the
    date grid is deliberately plain, not holiday-aware.
    """
    date_index = pd.bdate_range(start=START_DATE, periods=N_DAYS, freq="B")
    assert len(date_index) == N_DAYS

    columns: dict[str, list[float]] = {ticker: [] for ticker in TICKERS}
    for t in range(N_DAYS):
        for ticker in TICKERS:
            if ticker == "BRKNC" and _is_missing_for_brknc(t):
                columns[ticker].append(float("nan"))
            elif ticker == "BRKND" and _is_missing_for_brknd(t):
                columns[ticker].append(float("nan"))
            else:
                columns[ticker].append(_price(ticker, t))

    frame = pd.DataFrame(columns, index=date_index)
    frame.index.name = "date"
    return frame


def main(output_path: Path = DEFAULT_OUTPUT_PATH) -> Path:
    """Generate the panel and write it to `output_path` as CSV. Returns the path written."""
    panel = generate_panel()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    panel.to_csv(output_path, index=True)
    return output_path


if __name__ == "__main__":
    written = main()
    print(f"wrote synthetic broken-data fixture panel: {written}")
