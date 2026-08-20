"""Daily simple returns and expected return mu per RET_ARITH_ANN.

BUILD_BACKLOG.md ticket 1.3 — TECH_SPEC.md §3.1: "analytics.py
Expected return, vol, Sharpe, risk contribution, HHI" (this ticket
implements only the return/mu portion; vol, Sharpe, risk contribution
and HHI are later tickets — 1.5 through 1.8).

TECH_SPEC.md §2 conventions register: "RET_ARITH_ANN | Expected return
| mean(daily simple returns) x 252 | The only convention permitted on
the risk/return plane, and the optimizer's objective." TECH_SPEC.md §4
STAGE 3 TRANSFORM's PROCESS step: "Compute daily simple returns; drop
the first row only; estimate mu per RET_ARITH_ANN; ..." — this module
implements exactly that slice of STAGE 3's logic as plain domain
functions, not the pipeline stage itself (`pipeline/` remains
untouched placeholder stubs until a later ticket wires STAGE 3 up).

`research/V1_AUDIT.md` records why this arithmetic is scrutinised this
closely: V1 plotted an arithmetic-basis efficient frontier against a
CAGR-basis portfolio marker on the same axis, displacing the portfolio
marker by "2.60 percentage points of annual return — 78% of the entire
plotted y-range" (V1_AUDIT.md §2, line 22). `RET_ARITH_ANN` is "the
only convention permitted on the risk/return plane" precisely to make
that class of defect structurally impossible: every value that reaches
the plane is computed by this one function, referencing the
annualisation factor by identity from `conventions.py`, never a
restated or hardcoded literal.

Operates on a plain ticker-labelled price panel: a `pandas.DataFrame`
indexed by date, one column per ticker, values being split- and
dividend-adjusted close prices (per `PRICE_ADJ`). This is the shape
`PriceSet` will eventually wrap once the `adapters/`/`PriceProvider`
port exists (ticket 2.1+); this ticket is not blocked on that.

--- BUILD_BACKLOG.md ticket 1.4 -- `RET_CAGR_REALIZED` -----------------

Ticket 1.4 adds `realized_cagr()` and `daily_rebalanced_portfolio_returns()`
below, plus the `RealizedCAGR` result type. This directly repairs the
highest-severity defect in `research/V1_AUDIT.md`: V1 computed
"portfolio return" as `np.dot(normalized_weights, list(cagr.values()))`
-- i.e. `Sum_i w_i . CAGR_i`, the weighted average of each asset's own
*geometric* return. Geometric returns are not linear in weights, so
that quantity is not the CAGR of any actual portfolio, and V1 also
plotted it against an arithmetic-basis efficient frontier on the same
axis, displacing the portfolio marker by 78% of the plotted y-range.

TECH_SPEC.md §2 defines `RET_CAGR_REALIZED` at the *portfolio* level
("Compounded daily-rebalanced portfolio return series, annualised by
calendar span"), and this ticket's acceptance criterion requires
proving that quantity differs from V1's `Sum_i w_i . CAGR_i` -- which
is inherently a portfolio-level, multi-asset, weights-aware comparison.
But TECH_SPEC.md §4 STAGE 3's INPUT row is `PriceSet, RunConfig` only
-- it does not receive `Weights` -- and STAGE 3's PROCESS step
describes computing `RET_CAGR_REALIZED` "per asset". This module
resolves that tension by implementing one general, reusable mechanism
rather than picking a single reading:

  - `realized_cagr(returns)` compounds *any* dated daily return series
    (with its own `DatetimeIndex`) into a calendar-span-annualised
    CAGR. Applied to a single asset's own `ReturnSet.for_ticker(...)`
    series, it satisfies STAGE 3's literal "per asset" scope -- no
    weights involved, matching STAGE 3's actual input contract.
  - `daily_rebalanced_portfolio_returns(returns, weights)` combines
    per-asset daily returns into a single daily-rebalanced portfolio
    return series, using `Weights` (ticket 1.2, `domain/portfolio.py`).
    Passing that series to `realized_cagr()` gives the portfolio-level
    reading TECH_SPEC.md §2's definition and this ticket's acceptance
    criterion require. Building this weights-aware helper here is not
    scope creep: the acceptance criterion ("a test asserts it is *not*
    equal to `Sum_i w_i . CAGR_i`") cannot be satisfied without
    constructing an actual daily-rebalanced portfolio return series to
    compound, and `Weights` already exists for exactly this purpose.

`RET_CAGR_REALIZED` is explicitly a *backward-looking* statistic
(TECH_SPEC.md §2: "Backward-looking analytics table only. Never
plotted on the plane.") -- `RET_ARITH_ANN`/`ExpectedReturns` remains
the only convention permitted on the risk/return plane. `RealizedCAGR`
is a distinct type from `ExpectedReturns` specifically so a caller
cannot mix the two up merely because both ultimately hold a float.

Annualisation basis: `RET_CAGR_REALIZED` is annualised by **calendar
span**, not by `TRADING_DAYS.value`/trading-day count -- a materially
different mechanism from `RET_ARITH_ANN`'s trading-day annualisation,
per TECH_SPEC.md §2's "annualised by calendar span" wording. Concretely,
`realized_cagr()` uses the elapsed calendar days between the *return
series's own* first and last dates (`returns.index[0]` and
`returns.index[-1]`), divided by 365.25 to get elapsed years. This is a
deliberate, documented choice among the calendar-time-basis
alternatives `research/V1_AUDIT.md` flags as worth being explicit about
(calendar-time vs. observation-count, and the exact date endpoints
used): it does not additionally count the one price observation prior
to the first return date (needed only to compute that first return
itself, per `daily_simple_returns`'s "drop the first row only") as
elapsed time. For any realistic multi-year lookback window this is
immaterial (one day out of hundreds/thousands); for very short windows
it is a small, one-interval understatement of elapsed time -- never an
overstatement, and never a silent trading-day/calendar-day conflation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import pandas as pd

from portfolio_decision_engine.domain.conventions import (
    RET_ARITH_ANN,
    RET_CAGR_REALIZED,
    TRADING_DAYS,
    Convention,
)
from portfolio_decision_engine.domain.portfolio import TickerLabelled, Weights


class ReturnSet:
    """Ticker-labelled daily simple returns — TECH_SPEC.md §4 STAGE 3 OUTPUT.

    Wraps a `pandas.DataFrame` indexed by date, one column per ticker,
    already restricted to daily simple returns with only the first
    (necessarily undefined, since there is no prior price to compare
    against) row dropped. Access to a single ticker's return series is
    by ticker string via `.for_ticker(ticker)` — never by positional
    column index — consistent with this repository's ticker-labelled,
    never-positional convention (TECH_SPEC.md §3.1; `domain/portfolio.py`).
    """

    __slots__ = ("_frame",)

    def __init__(self, frame: pd.DataFrame) -> None:
        self._frame: pd.DataFrame = frame.copy()

    @property
    def tickers(self) -> tuple[str, ...]:
        """Tickers held, in sorted (deterministic) order (TECH_SPEC.md §7)."""
        return tuple(sorted(str(c) for c in self._frame.columns))

    def for_ticker(self, ticker: str) -> pd.Series:
        """The daily simple return series for a single ticker, by ticker string.

        Raises `KeyError` for a ticker not present in this `ReturnSet`,
        exactly like a dict lookup — there is no positional fallback.
        """
        return self._frame[ticker]

    def as_dataframe(self) -> pd.DataFrame:
        """A defensive copy of the full ticker-labelled return panel."""
        return self._frame.copy()

    def __len__(self) -> int:
        return len(self._frame)

    def __repr__(self) -> str:
        return f"ReturnSet(tickers={self.tickers!r}, rows={len(self)})"


class ExpectedReturns(TickerLabelled):
    """Ticker-labelled expected return mu, per `RET_ARITH_ANN` (TECH_SPEC.md §2).

    One annualised expected-return value per ticker, addressed only by
    ticker string (`mu['AAPL']`) — never by list position, mirroring
    `Weights`/`Holdings` (`domain/portfolio.py`). `.convention` records
    the identity of the convention this value was computed under, per
    TECH_SPEC.md §2's "referenced by identity everywhere".
    """

    convention = RET_ARITH_ANN


def daily_simple_returns(prices: pd.DataFrame) -> ReturnSet:
    """Compute daily simple returns per ticker, dropping only the first row.

    TECH_SPEC.md §4 STAGE 3 PROCESS: "Compute daily simple returns;
    drop the first row only." The first row is necessarily NaN/undefined
    for a simple-return calculation (there is no prior price to compare
    it against), so it alone is dropped — via `.iloc[1:]`, never a
    `dropna()` across the whole panel. In particular, a NaN elsewhere in
    the panel (e.g. a mid-series gap in one ticker's price history) must
    not cause any other ticker's return for that date to be discarded —
    the standing rule against silently dropping, substituting or
    reweighting an asset (CLAUDE.md; TECH_SPEC.md §4 STAGE 2) applies to
    this computation too, even though STAGE 2 itself (alignment) is a
    separate concern — implemented by a later ticket — that this
    function does not repeat.

    `prices`: a ticker-labelled price panel — a `pandas.DataFrame`
    indexed by date, one column per ticker.

    `fill_method=None` is passed explicitly: `pandas.DataFrame.pct_change`'s
    historical default forward-fills a missing price before computing the
    return from it, which is itself a silent substitution of data that was
    never actually observed — precisely the class of behaviour this
    project's standing rule against silently dropping, substituting or
    reweighting an asset (CLAUDE.md; TECH_SPEC.md §4 STAGE 2) forbids. With
    `fill_method=None`, a missing price yields a genuine `NaN` return
    rather than a fabricated one.
    """
    returns = prices.pct_change(fill_method=None).iloc[1:]
    return ReturnSet(returns)


def expected_returns(returns: ReturnSet) -> ExpectedReturns:
    """Estimate mu per `RET_ARITH_ANN`: mean(daily simple returns) x TRADING_DAYS.value.

    One value per ticker, computed independently per column — a
    ticker's mu depends only on that ticker's own return series, never
    on another ticker's data. `TRADING_DAYS.value` (== 252) is the sole
    annualisation factor, referenced by identity from `conventions.py`
    rather than hardcoded — see `test_conventions.py`'s standing
    AST-based scan for a bare `252` literal, which this module must not
    trip.
    """
    mean_daily_return = returns.as_dataframe().mean(axis=0, skipna=True)
    annualised_mu = mean_daily_return * TRADING_DAYS.value
    return ExpectedReturns(
        {str(ticker): float(value) for ticker, value in annualised_mu.items()}
    )


@dataclass(frozen=True)
class RealizedCAGR:
    """A single `RET_CAGR_REALIZED` value -- explicitly backward-looking.

    TECH_SPEC.md §2: "Backward-looking analytics table only. Never
    plotted on the plane." This is a distinct type from `ExpectedReturns`
    (which carries `RET_ARITH_ANN`, "the only convention permitted on
    the risk/return plane") precisely so a `RealizedCAGR` value cannot
    be mistaken for a plane-eligible expected return merely because
    both ultimately wrap a float -- the type itself carries the label,
    not only a docstring a caller could ignore.

    `.value` is the compounded, calendar-span-annualised CAGR (a plain
    float; e.g. `0.15` for 15%). `.convention` is always the actual
    `RET_CAGR_REALIZED` object from `conventions.py`, referenced by
    identity, exposed as a class attribute (same pattern as
    `ExpectedReturns.convention`) since every instance carries the same
    convention identity.
    """

    value: float

    convention: ClassVar[Convention] = RET_CAGR_REALIZED

    def __repr__(self) -> str:
        return f"RealizedCAGR(value={self.value!r}, backward_looking=True)"


def realized_cagr(returns: pd.Series) -> RealizedCAGR:
    """Compute `RET_CAGR_REALIZED` from a single dated daily return series.

    `returns`: a `pandas.Series` of daily simple (or daily-rebalanced
    portfolio) returns, indexed by date (a `DatetimeIndex` or anything
    date-comparable) -- the "return series and its associated dates"
    this function operates on. Works identically whether `returns` is
    one asset's own series (`ReturnSet.for_ticker(ticker)`, satisfying
    STAGE 3's "per asset" scope) or a daily-rebalanced portfolio return
    series built by `daily_rebalanced_portfolio_returns()` below -- the
    compounding and annualisation mathematics are the same either way;
    only the input series differs.

    Compounding: the cumulative growth factor is the product of
    `(1 + r)` over every row of `returns` -- i.e. `prod(1 + r_t)`,
    which telescopes to `final_value / initial_value` for the
    corresponding price/value path. This is *compounded*, not summed,
    unlike `RET_ARITH_ANN`'s arithmetic mean.

    Annualisation: by **calendar span**, not `TRADING_DAYS.value`. Uses
    the elapsed calendar days between `returns.index[0]` and
    `returns.index[-1]`, divided by 365.25 -- see this module's
    docstring for the documented rationale for using the return
    series's own date endpoints. Raises `ValueError` if that span is
    not strictly positive (a single-observation series, or a series
    whose first and last dates coincide, has no well-defined
    annualised CAGR).

    Raises `ValueError` if the cumulative growth factor is not
    strictly positive (including if it is `NaN`, e.g. from a missing
    return) -- CAGR involves taking a real-valued root of the growth
    factor, which is undefined for a zero or negative cumulative value,
    and a `NaN` input must never silently propagate into a fabricated
    numeric result.
    """
    if len(returns) == 0:
        raise ValueError("realized_cagr requires at least one return observation")

    growth_factor = float((1.0 + returns).prod(skipna=False))
    if not growth_factor > 0.0:
        raise ValueError(
            "realized_cagr: cumulative growth factor is not strictly positive "
            f"({growth_factor!r}) -- CAGR is undefined for a portfolio/asset "
            "value that is NaN, zero or negative; check the input return series"
        )

    start_date = returns.index[0]
    end_date = returns.index[-1]
    calendar_days_elapsed = (end_date - start_date).days
    if calendar_days_elapsed <= 0:
        raise ValueError(
            "realized_cagr requires at least two distinct dates spanning a "
            f"positive calendar interval; got start={start_date!r}, "
            f"end={end_date!r}"
        )

    years_elapsed = calendar_days_elapsed / 365.25
    cagr_value = growth_factor ** (1.0 / years_elapsed) - 1.0
    return RealizedCAGR(value=float(cagr_value))


def daily_rebalanced_portfolio_returns(returns: ReturnSet, weights: Weights) -> pd.Series:
    """Combine per-asset daily returns into a daily-rebalanced portfolio return series.

    Under **daily rebalancing to fixed target weights** `w`, the
    portfolio holds exactly `w_i` of its value in asset `i` at the
    start of every day, with no drift carried over from the prior
    day's price moves (drift is reset by construction every day). The
    portfolio's return on day `t` is therefore exactly the simple
    weighted sum `Sum_i w_i . r_i,t` -- there is no separate
    buy-and-hold drift term to account for, unlike a portfolio that is
    *not* rebalanced daily.

    `returns.tickers` must exactly match `weights.tickers`; a mismatch
    raises `UniverseMismatch` (via `Weights.for_universe`'s validating
    constructor -- `domain/portfolio.py`), never a silent partial sum
    over whichever tickers happen to be present in both.

    The weighted sum is computed with `skipna=False`: if any asset's
    return is `NaN` on a given date, that date's portfolio return is
    `NaN`, not silently treated as if the missing asset contributed
    zero that day. Per CLAUDE.md / TECH_SPEC.md §4 STAGE 2's standing
    rule against silently dropping, substituting or reweighting an
    asset, a missing observation must surface as missing, not vanish
    into an implicitly reweighted sum over the remaining assets.
    """
    # Validates the universe match; raises UniverseMismatch on mismatch.
    # The returned Weights object itself is not needed further -- the
    # validation is the point of this call.
    Weights.for_universe(returns.tickers, weights.as_dict())

    tickers = list(returns.tickers)
    frame = returns.as_dataframe()[tickers]
    weight_vector = pd.Series({ticker: weights[ticker] for ticker in tickers})
    weighted = frame.mul(weight_vector, axis=1)
    portfolio_returns = weighted.sum(axis=1, skipna=False)
    portfolio_returns.name = "portfolio_daily_rebalanced"
    return portfolio_returns
