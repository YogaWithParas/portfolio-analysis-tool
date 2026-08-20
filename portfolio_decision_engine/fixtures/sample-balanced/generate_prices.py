"""Generates `prices.csv` — the frozen, committed price panel for `sample-balanced`.

BUILD_BACKLOG.md ticket 2.2 — "`FixtureProvider` + frozen price panels
committed to the repo". This script is NOT imported or executed by
`FixtureProvider` (`adapters/fixtures.py`) or by any test at run time —
it is a one-time, documented generation script, kept in the repository
purely so the provenance of `prices.csv` is auditable and reproducible,
not a runtime dependency of anything downstream.

--- What this data is, stated plainly -------------------------------------

`prices.csv` is entirely SYNTHETIC data. It is NOT real historical
market data for any real security, and the nine ticker symbols used
(`SYNA` through `SYNI`, a deliberately un-real "SYN" prefix) do not
correspond to any real, tradable instrument. This is stated here, in
`FixtureProvider`'s own docstring, and in this directory's `README.md`
so the synthetic nature of this data cannot be mistaken for real
market history at any point downstream.

CLAUDE.md / research/V1_AUDIT.md record V1's top-severity defect as
fabricating fake OHLCV data (`Open = Close`, `High = Close * 1.01`, ...)
while presenting it as if it were real Yahoo Finance data. What this
script does is categorically different: it generates clearly-labelled
synthetic *test/demo fixture data*, exactly what TECH_SPEC.md §3.2 asks
for ("frozen price panels committed to the repository" so the test
suite and demo paths need no network access) — the difference is
honesty about what the data is, not whether synthetic data may exist.

--- Generation method (deterministic, fixed-seed) --------------------------

A one-factor return-generating model, chosen because it guarantees a
valid (positive semi-definite) covariance structure by construction —
no manually-crafted correlation matrix needs to be separately checked
for validity — while still producing a realistic, non-trivial
cross-ticker covariance structure for `covariance_matrix()`
(`domain/analytics.py`, ticket 1.5, Ledoit-Wolf shrinkage) to work with:

    log_return[t, i] = daily_mu[i]
                       + sqrt(FACTOR_LOADING[i]) * daily_vol[i] * factor[t]
                       + sqrt(1 - FACTOR_LOADING[i]) * daily_vol[i] * idio[t, i]

`factor[t]` is a single common standard-normal draw per day, shared by
every ticker (representing a shared market-wide driver); `idio[t, i]`
is an independent standard-normal draw per ticker per day. Tickers with
a higher `FACTOR_LOADING` are more correlated with each other; tickers
with a low `FACTOR_LOADING` (e.g. `SYND`, `SYNE`, deliberately given
bond-like low annual volatility) are close to independent of the rest.
This is a standard, well-understood single-factor generative model, not
a novel or unexplainable one.

Prices are then built as a geometric random walk from each ticker's own
`START_PRICE`: `price[0, i] = START_PRICE[i]`; for `t >= 1`,
`price[t, i] = price[t - 1, i] * exp(log_return[t, i])`. Because prices
are built via `exp(...)`, every generated price is strictly positive by
construction, for any drawn return — there is no risk of a synthetic
negative or zero price regardless of how extreme a particular random
draw is.

`SEED` (`np.random.default_rng(SEED)`) fixes every random draw:
re-running this script produces byte-for-byte identical output. This is
itself part of the honesty story — the data is reproducible from this
script and its stated parameters, not a one-off hand-edited file.

Only a single adjusted-close price per ticker per date is generated —
per `PRICE_ADJ` (`domain/conventions.py`: "Split- and dividend-adjusted
close") — no OHLCV columns are fabricated (unlike V1's defect).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from portfolio_decision_engine.domain.conventions import TRADING_DAYS

# Deliberately "SYN"-prefixed and alphabetically suffixed (A-I) so no
# reader could mistake these for real, tradable ticker symbols.
TICKERS: tuple[str, ...] = (
    "SYNA",
    "SYNB",
    "SYNC",
    "SYND",
    "SYNE",
    "SYNF",
    "SYNG",
    "SYNH",
    "SYNI",
)

# Annualised log-return drift per ticker -- varied so the nine tickers are
# not interchangeable, giving later tickets (optimizer, mandate feasibility)
# a genuinely differentiated universe to work with.
ANNUAL_MU: dict[str, float] = {
    "SYNA": 0.06,
    "SYNB": 0.08,
    "SYNC": 0.05,
    "SYND": 0.02,
    "SYNE": 0.03,
    "SYNF": 0.10,
    "SYNG": 0.07,
    "SYNH": 0.04,
    "SYNI": 0.09,
}

# Annualised volatility per ticker -- SYND/SYNE deliberately low-vol
# ("bond-like"), SYNF/SYNI deliberately high-vol ("equity-like"), the rest
# in between, so covariance_matrix() (ticket 1.5) has a genuinely
# heterogeneous risk profile to shrink.
ANNUAL_VOL: dict[str, float] = {
    "SYNA": 0.16,
    "SYNB": 0.20,
    "SYNC": 0.13,
    "SYND": 0.05,
    "SYNE": 0.06,
    "SYNF": 0.28,
    "SYNG": 0.18,
    "SYNH": 0.09,
    "SYNI": 0.22,
}

# Fraction of each ticker's return variance attributable to the single
# common factor (see this module's docstring) -- higher means more
# correlated with the rest of the universe. SYND/SYNE deliberately low
# (near-independent, "bond-like"), the rest moderate-to-high.
FACTOR_LOADING: dict[str, float] = {
    "SYNA": 0.55,
    "SYNB": 0.65,
    "SYNC": 0.45,
    "SYND": 0.08,
    "SYNE": 0.12,
    "SYNF": 0.60,
    "SYNG": 0.50,
    "SYNH": 0.15,
    "SYNI": 0.58,
}

# Arbitrary, varied starting prices -- purely so the nine series are
# visually distinguishable; carries no other meaning.
START_PRICE: dict[str, float] = {
    "SYNA": 100.0,
    "SYNB": 250.0,
    "SYNC": 60.0,
    "SYND": 105.0,
    "SYNE": 98.0,
    "SYNF": 40.0,
    "SYNG": 175.0,
    "SYNH": 30.0,
    "SYNI": 220.0,
}

# Roughly three years of business-day observations -- "order of one to a
# few years of daily-ish observations" per the ticket brief, enough for
# Ledoit-Wolf shrinkage (ticket 1.5) to be meaningful and for a realistic
# lookback window (later Phase 2/3 tickets) to have real history to draw on.
START_DATE = "2020-01-02"
END_DATE = "2022-12-30"

# Annualisation factor: referenced by identity from `conventions.py`
# (`TRADING_DAYS.value`), never a restated bare literal -- see
# `test_conventions.py`'s standing AST-based scan for a bare `252`
# literal, which this script must not (and now does not) trip.

# Fixed seed: re-running this script reproduces `prices.csv` byte-for-byte.
SEED = 20200102

DEFAULT_OUTPUT_PATH = Path(__file__).resolve().parent / "prices.csv"


def generate_panel() -> pd.DataFrame:
    """Generate the synthetic, ticker-labelled, adjusted-close price panel.

    Returns a `pandas.DataFrame` indexed by a business-day `DatetimeIndex`
    (`START_DATE` through `END_DATE` inclusive), one column per ticker in
    `TICKERS`, values rounded to 4 decimal places -- see this module's
    docstring for the generative model and why it is guaranteed to be
    reproducible, positive-valued and internally consistent (a genuine,
    non-trivial covariance structure by construction, not merely random
    independent noise per ticker).
    """
    date_index = pd.bdate_range(start=START_DATE, end=END_DATE)
    n_days = len(date_index)
    n_tickers = len(TICKERS)

    rng = np.random.default_rng(SEED)
    factor = rng.standard_normal(n_days - 1)
    idiosyncratic = rng.standard_normal((n_days - 1, n_tickers))

    # `TRADING_DAYS.value`'s declared type (`Convention.value`) is
    # `int | float | None` since some conventions in the register carry no
    # numeric payload; `TRADING_DAYS` itself always does (== 252). Narrowed
    # once here via an explicit `assert` so mypy can verify the arithmetic
    # below without a `# type: ignore`.
    assert TRADING_DAYS.value is not None
    trading_days_per_year: float = TRADING_DAYS.value

    daily_mu = np.array([ANNUAL_MU[t] / trading_days_per_year for t in TICKERS])
    daily_vol = np.array(
        [ANNUAL_VOL[t] / np.sqrt(trading_days_per_year) for t in TICKERS]
    )
    loading = np.array([FACTOR_LOADING[t] for t in TICKERS])
    factor_component_vol = np.sqrt(loading) * daily_vol
    idio_component_vol = np.sqrt(1.0 - loading) * daily_vol

    log_returns = (
        daily_mu[np.newaxis, :]
        + factor_component_vol[np.newaxis, :] * factor[:, np.newaxis]
        + idio_component_vol[np.newaxis, :] * idiosyncratic
    )

    cumulative_log_returns = np.cumsum(log_returns, axis=0)
    start_prices = np.array([START_PRICE[t] for t in TICKERS])

    prices = np.empty((n_days, n_tickers), dtype=float)
    prices[0, :] = start_prices
    prices[1:, :] = start_prices[np.newaxis, :] * np.exp(cumulative_log_returns)

    frame = pd.DataFrame(prices, index=date_index, columns=list(TICKERS))
    frame.index.name = "date"
    return frame.round(4)


def main(output_path: Path = DEFAULT_OUTPUT_PATH) -> Path:
    """Generate the panel and write it to `output_path` as CSV. Returns the path written."""
    panel = generate_panel()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    panel.to_csv(output_path, index=True)
    return output_path


if __name__ == "__main__":
    written = main()
    print(f"wrote synthetic fixture panel: {written}")
