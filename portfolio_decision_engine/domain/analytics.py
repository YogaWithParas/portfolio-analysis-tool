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
"""

from __future__ import annotations

import pandas as pd

from portfolio_decision_engine.domain.conventions import RET_ARITH_ANN, TRADING_DAYS
from portfolio_decision_engine.domain.portfolio import TickerLabelled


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
