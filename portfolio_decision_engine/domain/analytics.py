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

import numpy as np
import pandas as pd
from sklearn.covariance import LedoitWolf

from portfolio_decision_engine.domain.conventions import (
    COV_LW_ANN,
    RET_ARITH_ANN,
    RET_CAGR_REALIZED,
    SHARPE,
    TRADING_DAYS,
    VOL_ANN,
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


# ============================================================================
# --- BUILD_BACKLOG.md ticket 1.5 -- COV_LW_ANN (Ledoit-Wolf covariance) ----
# ============================================================================
#
# TECH_SPEC.md §1 technology decisions: "Covariance | sklearn.covariance.
# LedoitWolf | Sample covariance is noisy at this sample size." TECH_SPEC.md
# §2: `COV_LW_ANN` = "Ledoit-Wolf shrunk sample covariance of daily simple
# returns x 252". Unlike `expected_returns()` above (which estimates each
# ticker's mu independently, one column at a time), Ledoit-Wolf needs the
# *joint* sample -- all tickers fit together in one call -- to estimate a
# meaningful shrinkage intensity and off-diagonal (cross-ticker) structure.
#
# Annualisation basis: `COV_LW_ANN` annualises by TRADING_DAYS.value (x252),
# the SAME mechanism as `RET_ARITH_ANN` -- NOT the calendar-span mechanism
# `RET_CAGR_REALIZED` (ticket 1.4) deliberately uses instead. Do not conflate
# the two. `VOL_ANN`'s own definition ("sqrt(w^T . Sigma . w), Sigma
# annualised x 252") confirms Sigma itself, not its square root, is what
# gets multiplied by TRADING_DAYS.value here.
#
# On "shrinkage intensity exposed and logged" (this ticket's acceptance
# criterion): there is no logging infrastructure anywhere in this
# repository yet -- no `structlog` import exists, and TECH_SPEC.md §9's
# "zero print() statements" / structlog mandate describes a standing rule
# for once logging is wired up, not something already built. This module
# treats "exposed" as satisfied by real, accessible, tested attributes on
# `CovarianceMatrix` (`.shrinkage_intensity`, `.condition_number`,
# `.smallest_eigenvalue`, `.is_symmetric`, `.is_psd`) computed at the point
# `covariance_matrix()` runs, and defers actual *log emission* to the future
# STAGE 3 pipeline-wiring ticket, which will have `execution_id` /
# `analysis_fingerprint` context (TECH_SPEC.md §9's LOGGED contract expects
# entries correlated to a specific run) to attach these values to -- logging
# them from here, with no run context to attach them to and no configured
# sink, would be a structlog call for its own sake, not a meaningful log
# entry.
#
# On PSD/symmetry: Ledoit-Wolf shrinkage is mathematically guaranteed to
# produce a symmetric, positive semi-definite matrix for well-formed input
# (its shrinkage target is a scalar multiple of the identity matrix -- itself
# symmetric PSD -- and the shrunk result is a convex combination of that
# target and the symmetric PSD sample covariance matrix; a convex
# combination of symmetric PSD matrices is symmetric PSD). The checks below
# should therefore never actually fail -- they are implemented anyway as a
# genuine defensive check, per TECH_SPEC.md §9's "A crash is preferable to a
# wrong number", raising `CovarianceIntegrityError` (not a bare `Exception`)
# if they somehow do.

# Tolerances for the defensive symmetry/PSD checks in `covariance_matrix()`.
# Both absorb ordinary floating-point noise around an exact boundary (zero
# asymmetry, zero eigenvalue) -- they do not paper over a real defect, since
# (per the reasoning above) a real defect here is not mathematically
# possible for well-formed input under Ledoit-Wolf shrinkage.
#
# _SYMMETRY_TOLERANCE: the maximum permitted per-entry
# |Sigma[i, j] - Sigma[j, i]| before the matrix is flagged as not symmetric.
_SYMMETRY_TOLERANCE = 1e-8
# _PSD_EIGENVALUE_TOLERANCE: how far below exact zero the smallest
# eigenvalue may sit before the matrix is flagged as not PSD -- a tiny
# negative eigenvalue (e.g. -1e-12) is ordinary floating-point rounding
# noise around zero, not a genuine negative-definite direction.
_PSD_EIGENVALUE_TOLERANCE = -1e-8


class CovarianceIntegrityError(ValueError):
    """Raised when a computed Sigma fails its own defensive symmetry/PSD check.

    Deliberately not one of TECH_SPEC.md §9's five named domain exceptions
    (`DataQualityFailure`, `InsufficientHistory`, `MandateInfeasible`,
    `ConventionMismatch`, `UniverseMismatch`) -- none of those describe this
    failure mode. This is not a convention-identity mismatch
    (`ConventionMismatch` is about two call sites disagreeing on what a
    convention means, not about a computed matrix's own internal
    consistency), not a statement about insufficient input history or an
    infeasible mandate, and not a ticker-label mismatch. It is a defensive,
    should-never-happen check on the *computed result itself* -- see this
    module's ticket 1.5 section docstring for why Ledoit-Wolf shrinkage
    mathematically guarantees a symmetric PSD result for well-formed input
    -- so a new, precisely-named exception is more honest than stretching an
    existing one to cover a failure mode it was never defined for.
    """


class CovarianceMatrix:
    """Ticker-labelled Sigma per `COV_LW_ANN` -- TECH_SPEC.md §4 STAGE 3 OUTPUT.

    Two-dimensional ticker-labelled data: one float per ticker *pair*, not
    one float per ticker. `TickerLabelled` (`domain/portfolio.py`) is for
    the one-dimensional case (`Weights`, `Holdings`, `ExpectedReturns`) and
    is not directly reusable here -- this is a new, analogous structure for
    the 2D case. Wraps a `pandas.DataFrame` whose index AND columns are
    both the same sorted ticker list, so every access requires two genuine
    ticker strings, never a numeric row/column position.

    `sigma['AAPL', 'MSFT']` (a `(str, str)` tuple) returns the covariance
    between AAPL and MSFT; `sigma.covariance('AAPL', 'MSFT')` is the
    equivalent two-argument form. `sigma[0]` raises `TypeError` (a bare
    `int` cannot be unpacked into the required `(ticker_i, ticker_j)`
    pair) -- there is no meaningful positional fallback the way there
    would be with a plain 2D array/DataFrame accessed via `.iloc[0, 0]`,
    mirroring the never-positional convention `Weights`/`Holdings`/
    `ExpectedReturns` already establish for the 1D case.

    `.convention` is always the actual `COV_LW_ANN` object, referenced by
    identity. `.shrinkage_intensity`, `.condition_number`,
    `.smallest_eigenvalue`, `.is_symmetric` and `.is_psd` are real,
    accessible, tested diagnostic attributes -- see this module's ticket
    1.5 section docstring for why they are exposed this way rather than
    emitted through a logging call.
    """

    __slots__ = (
        "_frame",
        "_shrinkage_intensity",
        "_condition_number",
        "_smallest_eigenvalue",
        "_is_symmetric",
        "_is_psd",
    )

    convention: ClassVar[Convention] = COV_LW_ANN

    def __init__(
        self,
        frame: pd.DataFrame,
        *,
        shrinkage_intensity: float,
        condition_number: float,
        smallest_eigenvalue: float,
        is_symmetric: bool,
        is_psd: bool,
    ) -> None:
        self._frame: pd.DataFrame = frame.copy()
        self._shrinkage_intensity = shrinkage_intensity
        self._condition_number = condition_number
        self._smallest_eigenvalue = smallest_eigenvalue
        self._is_symmetric = is_symmetric
        self._is_psd = is_psd

    @property
    def tickers(self) -> tuple[str, ...]:
        """Tickers held on both axes, in sorted (deterministic) order (TECH_SPEC.md §7)."""
        return tuple(sorted(str(c) for c in self._frame.columns))

    def __getitem__(self, ticker_pair: tuple[str, str]) -> float:
        """`sigma[ticker_i, ticker_j]` -- covariance between two tickers, by label only.

        `ticker_pair` must be a `(str, str)` tuple. A bare index (e.g.
        `sigma[0]`) fails to unpack into that shape and raises `TypeError`;
        an unknown ticker string raises `KeyError` -- exactly like a dict
        lookup, with no positional fallback.
        """
        ticker_i, ticker_j = ticker_pair
        return float(self._frame.loc[ticker_i, ticker_j])

    def covariance(self, ticker_i: str, ticker_j: str) -> float:
        """Explicit two-argument accessor, equivalent to `sigma[ticker_i, ticker_j]`."""
        return float(self._frame.loc[ticker_i, ticker_j])

    def as_dataframe(self) -> pd.DataFrame:
        """A defensive copy of the full ticker-labelled covariance matrix."""
        return self._frame.copy()

    @property
    def shrinkage_intensity(self) -> float:
        """Ledoit-Wolf shrinkage intensity (`LedoitWolf.shrinkage_`), always in [0, 1]."""
        return self._shrinkage_intensity

    @property
    def condition_number(self) -> float:
        """`numpy.linalg.cond` of the annualised covariance matrix."""
        return self._condition_number

    @property
    def smallest_eigenvalue(self) -> float:
        """The smallest eigenvalue of the annualised Sigma, via `numpy.linalg.eigvalsh`."""
        return self._smallest_eigenvalue

    @property
    def is_symmetric(self) -> bool:
        """Sigma[i, j] == Sigma[j, i] within `_SYMMETRY_TOLERANCE` -- verified, not assumed."""
        return self._is_symmetric

    @property
    def is_psd(self) -> bool:
        """Whether Sigma is PSD within `_PSD_EIGENVALUE_TOLERANCE` -- verified, not assumed."""
        return self._is_psd

    def __len__(self) -> int:
        return len(self._frame)

    def __repr__(self) -> str:
        return (
            f"CovarianceMatrix(tickers={self.tickers!r}, "
            f"shrinkage_intensity={self._shrinkage_intensity!r}, "
            f"condition_number={self._condition_number!r}, "
            f"is_symmetric={self._is_symmetric!r}, is_psd={self._is_psd!r})"
        )


def covariance_matrix(returns: ReturnSet) -> CovarianceMatrix:
    """Estimate Sigma per `COV_LW_ANN`: Ledoit-Wolf shrunk sample covariance x TRADING_DAYS.value.

    Fits a single `sklearn.covariance.LedoitWolf` on the full joint daily
    return panel (all tickers together, in `returns.tickers`'s sorted
    order) -- unlike `expected_returns()`, which estimates each ticker's mu
    independently one column at a time, Ledoit-Wolf needs the joint sample
    to estimate both its shrinkage intensity and the cross-ticker
    (off-diagonal) covariance structure. Annualises by `TRADING_DAYS.value`
    (== 252), referenced by identity from `conventions.py`, never a
    hardcoded literal -- see `test_conventions.py`'s standing AST-based
    scan for a bare `252` literal, which this module must not trip. This
    is the same trading-day annualisation mechanism `RET_ARITH_ANN` uses,
    not `RET_CAGR_REALIZED`'s calendar-span mechanism (see this module's
    ticket 1.5 section docstring).

    Raises `ValueError` if `returns` has no tickers or no observations, or
    if the joint return panel contains any `NaN` -- Ledoit-Wolf requires a
    complete joint sample; a `NaN` anywhere in the panel would otherwise
    either propagate silently into a fabricated `NaN`-containing Sigma or
    be silently handled by some `NaN`-tolerant code path, either of which
    is exactly the class of "silently drop, substitute or reweight"
    behaviour CLAUDE.md / TECH_SPEC.md §4 STAGE 2 forbids (mirroring
    `realized_cagr()`'s equivalent guard against a `NaN` growth factor
    above). Resolving a `NaN` in the input (e.g. via alignment) is STAGE
    2's concern, not this function's.

    Raises `CovarianceIntegrityError` if the computed Sigma fails its own
    defensive symmetry/PSD check -- see this module's ticket 1.5 section
    docstring for why this should be mathematically impossible for
    well-formed input, and is checked anyway.
    """
    tickers = list(returns.tickers)
    if len(tickers) == 0:
        raise ValueError("covariance_matrix requires at least one ticker")

    frame = returns.as_dataframe()[tickers]
    if len(frame) == 0:
        raise ValueError("covariance_matrix requires at least one return observation")
    if frame.isna().any().any():
        raise ValueError(
            "covariance_matrix: the return panel contains NaN values -- "
            "Ledoit-Wolf requires a complete joint sample; a NaN return must "
            "be resolved (e.g. by alignment, upstream of this function) "
            "before estimating Sigma, never silently dropped or filled here"
        )

    values = frame.to_numpy(dtype=float)
    estimator = LedoitWolf().fit(values)
    annualised_covariance = estimator.covariance_ * TRADING_DAYS.value

    eigenvalues = np.linalg.eigvalsh(annualised_covariance)
    smallest_eigenvalue = float(eigenvalues.min())
    condition_number = float(np.linalg.cond(annualised_covariance))
    is_symmetric = bool(
        np.allclose(
            annualised_covariance,
            annualised_covariance.T,
            atol=_SYMMETRY_TOLERANCE,
            rtol=0.0,
        )
    )
    is_psd = smallest_eigenvalue >= _PSD_EIGENVALUE_TOLERANCE

    if not is_symmetric or not is_psd:
        raise CovarianceIntegrityError(
            "covariance_matrix: computed Sigma failed a defensive integrity "
            f"check (is_symmetric={is_symmetric}, is_psd={is_psd}, "
            f"smallest_eigenvalue={smallest_eigenvalue!r}) -- this should be "
            "mathematically impossible for Ledoit-Wolf shrinkage on "
            "well-formed input; treat this as a genuine bug, not a data issue"
        )

    frame_out = pd.DataFrame(annualised_covariance, index=tickers, columns=tickers)
    return CovarianceMatrix(
        frame_out,
        shrinkage_intensity=float(estimator.shrinkage_),
        condition_number=condition_number,
        smallest_eigenvalue=smallest_eigenvalue,
        is_symmetric=is_symmetric,
        is_psd=is_psd,
    )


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


# ============================================================================
# --- BUILD_BACKLOG.md ticket 1.6 -- portfolio expected return, volatility, --
# --- Sharpe ratio (VOL_ANN, SHARPE) -----------------------------------------
# ============================================================================
#
# TECH_SPEC.md §2: `VOL_ANN` = "sqrt(w^T . Sigma . w), Sigma annualised x
# 252"; `SHARPE` = "(RET_ARITH_ANN - rf) / VOL_ANN", "numerator and
# denominator must share a basis". TECH_SPEC.md §4 STAGE 4 ANALYZE's
# PROCESS step: "Align weights to mu/Sigma by ticker label; compute
# expected return w^T . mu, volatility sqrt(w^T . Sigma . w), Sharpe". This
# section implements exactly that slice of STAGE 4's logic as plain domain
# functions -- combining `Weights` (ticket 1.2), `ExpectedReturns` (ticket
# 1.3) and `CovarianceMatrix` (ticket 1.5) at the portfolio level for the
# first time. `pipeline/` STAGE 4 itself remains an untouched placeholder
# until a later ticket wires it up.
#
# Alignment: every vector/matrix entry used below is looked up by ticker
# string (`weights[t]`, `mu[t]`, `sigma[t_i, t_j]`) against the canonical
# `weights.tickers` (sorted) ordering -- never a positional zip of two
# independently-ordered sequences, consistent with this repository's
# ticker-labelled convention throughout `domain/portfolio.py` and this
# module.
#
# Label validation: `portfolio_expected_return` and `portfolio_volatility`
# each validate their own inputs via `Weights.for_universe(other.tickers,
# weights.as_dict())` -- the identical validating-construction call
# `daily_rebalanced_portfolio_returns` (ticket 1.4) already uses to check
# `weights.tickers` against another ticker-labelled structure's tickers --
# raising `UniverseMismatch` on any mismatch, per STAGE 4's explicit
# FAILURE CONDITION "weight labels do not match mu/Sigma labels exactly".
#
# Shared basis, by construction: `sharpe_ratio` takes the already-computed
# `PortfolioExpectedReturn` and `PortfolioVolatility` values -- not
# `weights`/`mu`/`sigma` to recompute a numerator/denominator from -- plus
# a plain `risk_free_rate`. There is no argument through which a caller
# could hand `sharpe_ratio` a numerator derived from one mu and a
# denominator derived from a different, unrelated Sigma: the function has
# nothing to recompute from, only the two already-computed scalars to
# combine. That is what "numerator and denominator must share a basis"
# (TECH_SPEC.md §2) means structurally here, not merely by convention or
# documentation -- see `test_analytics.py`'s ticket 1.6 section for a test
# that inspects `sharpe_ratio`'s own signature to pin this down, plus a
# test demonstrating it never reaches back into a stored mu/Sigma.
#
# `PortfolioMetricError` (not one of TECH_SPEC.md §9's five named domain
# exceptions) is raised for STAGE 4's other FAILURE CONDITIONS: "portfolio
# volatility is zero or non-finite" and "any metric non-finite". None of
# the five named exceptions (`DataQualityFailure`, `InsufficientHistory`,
# `MandateInfeasible`, `ConventionMismatch`, `UniverseMismatch`) describe
# this failure mode -- it is not a ticker-label mismatch (that is
# `UniverseMismatch`, raised separately per the paragraph above), not
# insufficient input history, not an infeasible mandate, and not a
# convention-identity mismatch -- so a new, precisely-named exception is
# introduced, mirroring ticket 1.5's `CovarianceIntegrityError` precedent
# for the same reasoning.


class PortfolioMetricError(ValueError):
    """Raised when a portfolio-level metric is zero-volatility or non-finite.

    TECH_SPEC.md §4 STAGE 4 FAILURE CONDITION: "portfolio volatility is
    zero or non-finite ... any metric non-finite." Deliberately not one of
    TECH_SPEC.md §9's five named domain exceptions (`DataQualityFailure`,
    `InsufficientHistory`, `MandateInfeasible`, `ConventionMismatch`,
    `UniverseMismatch`) -- see this module's ticket 1.6 section docstring
    for why none of those fit this failure mode. This is a defensive check
    on a computed numeric result itself, mirroring ticket 1.5's
    `CovarianceIntegrityError` precedent.
    """


@dataclass(frozen=True)
class PortfolioExpectedReturn:
    """Portfolio-level w^T . mu, per `RET_ARITH_ANN`'s mu (TECH_SPEC.md §2).

    A single float, `.value`, plus `.convention` recording (by identity)
    that this value derives from `RET_ARITH_ANN`-basis mu -- the same
    convention `ExpectedReturns` (ticket 1.3) carries per-ticker.
    TECH_SPEC.md §2's "why arithmetic on the plane" note: "mu_p = w^T . mu
    holds exactly for arithmetic returns, so every plotted point is
    computed by the same operation."
    """

    value: float

    convention: ClassVar[Convention] = RET_ARITH_ANN

    def __repr__(self) -> str:
        return f"PortfolioExpectedReturn(value={self.value!r})"


@dataclass(frozen=True)
class PortfolioVolatility:
    """Portfolio-level sqrt(w^T . Sigma . w), per `VOL_ANN` (TECH_SPEC.md §2)."""

    value: float

    convention: ClassVar[Convention] = VOL_ANN

    def __repr__(self) -> str:
        return f"PortfolioVolatility(value={self.value!r})"


@dataclass(frozen=True)
class PortfolioSharpeRatio:
    """Portfolio-level Sharpe ratio, per `SHARPE` (TECH_SPEC.md §2).

    `.risk_free_rate` is carried alongside `.value` so it can be
    "displayed with the Sharpe ratio" per TECH_SPEC.md §2's risk-free-rate
    row, rather than being a number the caller must separately remember to
    attach.
    """

    value: float
    risk_free_rate: float

    convention: ClassVar[Convention] = SHARPE

    def __repr__(self) -> str:
        return (
            f"PortfolioSharpeRatio(value={self.value!r}, "
            f"risk_free_rate={self.risk_free_rate!r})"
        )


def portfolio_expected_return(weights: Weights, mu: ExpectedReturns) -> PortfolioExpectedReturn:
    """Portfolio expected return w^T . mu, aligned to `weights` by ticker label.

    `weights.tickers` must exactly match `mu.tickers`; a mismatch raises
    `UniverseMismatch` (via `Weights.for_universe`'s validating
    constructor -- the same call `daily_rebalanced_portfolio_returns`
    (ticket 1.4) already uses to check one ticker-labelled structure's
    tickers against another's), per TECH_SPEC.md §4 STAGE 4's FAILURE
    CONDITION "weight labels do not match mu/Sigma labels exactly".

    Every term is looked up by ticker string (`weights[ticker] *
    mu[ticker]`), summed over `weights.tickers`'s sorted order -- never a
    positional zip of two differently-ordered sequences.

    Raises `PortfolioMetricError` if the resulting value is non-finite.
    """
    # Validates weights.tickers == mu.tickers exactly; raises UniverseMismatch
    # on mismatch. The returned Weights object itself is not needed further.
    Weights.for_universe(mu.tickers, weights.as_dict())

    tickers = weights.tickers
    value = float(sum(weights[ticker] * mu[ticker] for ticker in tickers))

    if not np.isfinite(value):
        raise PortfolioMetricError(
            f"portfolio expected return is non-finite ({value!r}) -- check "
            "weights and mu for NaN/inf entries"
        )

    return PortfolioExpectedReturn(value=value)


def portfolio_volatility(weights: Weights, sigma: CovarianceMatrix) -> PortfolioVolatility:
    """Portfolio volatility sqrt(w^T . Sigma . w), aligned to `weights` by ticker label.

    `weights.tickers` must exactly match `sigma.tickers`; a mismatch
    raises `UniverseMismatch` (via `Weights.for_universe`), per
    TECH_SPEC.md §4 STAGE 4's FAILURE CONDITION "weight labels do not
    match mu/Sigma labels exactly" -- see `portfolio_expected_return`'s
    docstring for the same mechanism applied to mu.

    Both `w` and `Sigma` are built from `weights.tickers`'s sorted order,
    looking up every entry by ticker string (`weights[t]`, `sigma[t_i,
    t_j]`) -- never a positional array built from some other, unverified
    ordering.

    Raises `PortfolioMetricError` if the variance w^T . Sigma . w is
    negative or non-finite, or if the resulting volatility is zero or
    non-finite -- TECH_SPEC.md §4 STAGE 4's FAILURE CONDITION "portfolio
    volatility is zero or non-finite".
    """
    # Validates weights.tickers == sigma.tickers exactly; raises
    # UniverseMismatch on mismatch.
    Weights.for_universe(sigma.tickers, weights.as_dict())

    tickers = weights.tickers
    weight_vector = np.array([weights[ticker] for ticker in tickers], dtype=float)
    sigma_matrix = np.array(
        [[sigma[ticker_i, ticker_j] for ticker_j in tickers] for ticker_i in tickers],
        dtype=float,
    )
    variance = float(weight_vector @ sigma_matrix @ weight_vector)

    if not np.isfinite(variance) or variance < 0.0:
        raise PortfolioMetricError(
            f"portfolio variance (w^T . Sigma . w) is negative or non-finite "
            f"({variance!r}) -- this should not occur for a symmetric PSD "
            "Sigma; check weights and Sigma"
        )

    volatility = float(np.sqrt(variance))

    if not np.isfinite(volatility) or volatility <= 0.0:
        raise PortfolioMetricError(
            f"portfolio volatility is zero or non-finite ({volatility!r}) -- "
            "Sharpe ratio and risk contribution are undefined for a "
            "zero-volatility portfolio"
        )

    return PortfolioVolatility(value=volatility)


def sharpe_ratio(
    expected_return: PortfolioExpectedReturn,
    volatility: PortfolioVolatility,
    risk_free_rate: float,
) -> PortfolioSharpeRatio:
    """Sharpe ratio (RET_ARITH_ANN-basis expected return - rf) / VOL_ANN-basis volatility.

    Takes the *already-computed* `PortfolioExpectedReturn` and
    `PortfolioVolatility` values -- not `weights`/`mu`/`sigma` to
    recompute an expected return or volatility from -- so the numerator
    and denominator structurally share a basis (TECH_SPEC.md §2's SHARPE
    row: "numerator and denominator must share a basis"): there is no
    argument to this function from which a caller could supply a
    numerator derived from one mu and a denominator derived from a
    different, unrelated Sigma. Call `portfolio_expected_return()` and
    `portfolio_volatility()` with the *same* `weights`, `mu` and `sigma`
    objects, and pass their results here.

    `risk_free_rate` is a plain float (TECH_SPEC.md §2: "Risk-free rate |
    Configuration value, displayed with the Sharpe ratio") -- no config
    loader exists yet in this repository (ticket 1.6's scope note), so it
    is accepted directly rather than read from a `RunConfig`.

    Raises `PortfolioMetricError` if `risk_free_rate` is non-finite, if
    `volatility.value` is zero or non-finite (re-defends the same STAGE 4
    FAILURE CONDITION `portfolio_volatility()` already checks, in case a
    caller constructs a `PortfolioVolatility` directly rather than via
    `portfolio_volatility()`), or if the resulting Sharpe ratio itself is
    non-finite.
    """
    if not np.isfinite(risk_free_rate):
        raise PortfolioMetricError(f"risk_free_rate is non-finite ({risk_free_rate!r})")

    volatility_value = volatility.value
    if not np.isfinite(volatility_value) or volatility_value <= 0.0:
        raise PortfolioMetricError(
            f"portfolio volatility is zero or non-finite ({volatility_value!r}) "
            "-- Sharpe ratio is undefined for a zero-volatility portfolio"
        )

    value = (expected_return.value - risk_free_rate) / volatility_value

    if not np.isfinite(value):
        raise PortfolioMetricError(f"Sharpe ratio is non-finite ({value!r})")

    return PortfolioSharpeRatio(value=value, risk_free_rate=risk_free_rate)


# ============================================================================
# --- BUILD_BACKLOG.md ticket 1.7 -- Risk contribution: marginal & component
# ============================================================================
#
# TECH_SPEC.md §4 STAGE 4 ANALYZE PROCESS: "... marginal risk contribution
# (Sigma w)/sigma and component contribution w [dot] MCR ...". MVP_SPEC.md
# AC-5: "Risk contributions sum to total portfolio volatility within
# tolerance | Internal-consistency test." This section implements exactly
# that slice of STAGE 4's logic -- ranking holdings by risk contribution,
# HHI/effective N, and the weight-versus-risk divergence are explicitly out
# of this ticket's scope (ticket 1.7's own backlog text is "Risk
# contribution -- marginal and component", not the full STAGE 4 PROCESS
# list; HHI/effective N is ticket 1.8).
#
# The math (restated from the ticket brief, not merely taken on faith):
# marginal risk contribution is the vector MCR = (Sigma w) / sigma (Sigma
# the annualised covariance matrix, w the weight vector, sigma the scalar
# portfolio volatility -- one MCR value per ticker). Component contribution
# is the elementwise product component_i = w_i * MCR_i -- also one value
# per ticker. The reconciliation identity sum_i(component_i) == sigma holds
# *exactly* in real arithmetic: portfolio volatility sigma(w) =
# sqrt(w^T . Sigma . w) is positively homogeneous of degree 1 in w (scaling
# every weight by a constant k scales sigma by exactly k), so Euler's
# theorem gives w^T . MCR = w^T . (Sigma w)/sigma = (w^T . Sigma . w)/sigma
# = sigma^2/sigma = sigma. In floating point this holds to a very tight
# tolerance rather than exactly -- hence AC-5's "within tolerance"
# (1e-9 here), not exact equality.
#
# Already-computed sigma, not recomputed: `marginal_risk_contribution` and
# `component_risk_contribution` both take an already-computed
# `PortfolioVolatility` as a parameter (mirroring `sharpe_ratio`'s (ticket
# 1.6) "already-computed scalar, not recomputed" discipline) -- so the
# reconciliation check genuinely reconciles against the same sigma that
# was actually used to derive MCR, rather than silently recomputing a
# possibly-different volatility from `weights`/`sigma` a second time.
#
# Alignment: both functions validate their own ticker-label inputs via
# `Weights.for_universe(other.tickers, weights.as_dict())` -- the identical
# validating-construction call `portfolio_expected_return`/
# `portfolio_volatility` (ticket 1.6) already use -- raising
# `UniverseMismatch` on any mismatch, per STAGE 4's FAILURE CONDITION
# "weight labels do not match mu/Sigma labels exactly".
#
# `MarginalRiskContribution`/`ComponentRiskContribution` are ticker-labelled,
# one value per ticker, addressed only by ticker string -- the same shape
# `ExpectedReturns` (ticket 1.3) already establishes on `TickerLabelled`
# (`domain/portfolio.py`), reused here rather than inventing a parallel
# mechanism. Neither carries a `.convention` class attribute: risk
# contribution has no entry of its own in `conventions.py`'s TECH_SPEC.md
# §2 register (unlike `RET_ARITH_ANN`/`VOL_ANN`/`COV_LW_ANN`/`SHARPE`,
# which do) -- inventing one here would restate a definition the
# conventions register does not actually contain, which is exactly the
# duplication `conventions.py`'s own docstring warns against.
#
# `RiskContributionReconciliationError` (not `PortfolioMetricError`) is
# raised when the reconciliation check itself fails. `PortfolioMetricError`
# (ticket 1.6)'s own docstring scopes it to "a portfolio-level metric is
# zero-volatility or non-finite" -- a check on a single computed value in
# isolation. The reconciliation check here is a different failure mode: an
# internal cross-check between two independently-derived quantities
# (a summed vector vs. a separately-computed scalar) that Euler's theorem
# guarantees agree for well-formed input -- mirroring
# `CovarianceIntegrityError`'s precedent (ticket 1.5) for a defensive,
# should-never-happen check on a computed result's own internal
# consistency, per TECH_SPEC.md §9's "a crash is preferable to a wrong
# number". `PortfolioMetricError` is still used for this section's other,
# genuinely-in-scope non-finite/zero-volatility guards, since those are
# exactly the failure mode it already covers.

# Tolerance for the AC-5 reconciliation check: the maximum permitted
# |sum_i(component_i) - sigma| before component risk contributions are
# flagged as failing to reconcile with total portfolio volatility. Per
# MVP_SPEC.md AC-5's own wording ("within tolerance") and the ticket
# brief's explicit "(hence the acceptance criterion's 1e-9, not exact
# equality)".
_RISK_CONTRIBUTION_RECONCILIATION_TOLERANCE = 1e-9


class RiskContributionReconciliationError(ValueError):
    """Raised when component risk contributions fail to sum to total volatility.

    MVP_SPEC.md AC-5 / TECH_SPEC.md §4 STAGE 4 FAILURE CONDITION:
    "component risk contributions do not sum to total volatility within
    tolerance." Deliberately not `PortfolioMetricError` -- see this
    module's ticket 1.7 section docstring for why that existing type's own
    scope (a single computed value being zero-volatility or non-finite)
    does not fit this failure mode, which is instead an internal
    cross-check between two independently-derived quantities, mirroring
    `CovarianceIntegrityError`'s precedent (ticket 1.5).
    """


class MarginalRiskContribution(TickerLabelled):
    """Ticker-labelled marginal risk contribution MCR = (Sigma . w) / sigma.

    One value per ticker: the rate of change of total portfolio volatility
    per unit change in that ticker's weight, holding Sigma fixed
    (TECH_SPEC.md §4 STAGE 4 PROCESS: "marginal risk contribution
    (Sigma w)/sigma"). Addressed only by ticker string
    (`mcr['AAPL']`) -- shares its `TickerLabelled` base
    (`domain/portfolio.py`) with `Weights`/`Holdings`/`ExpectedReturns`,
    never a positional list.
    """


class ComponentRiskContribution(TickerLabelled):
    """Ticker-labelled component risk contribution component_i = w_i * MCR_i.

    One value per ticker; `sum(component_risk_contribution.values())`
    equals total portfolio volatility sigma to within
    `_RISK_CONTRIBUTION_RECONCILIATION_TOLERANCE` (1e-9) -- MVP_SPEC.md
    AC-5 -- a check genuinely enforced by `component_risk_contribution()`
    at construction time (raising `RiskContributionReconciliationError` if
    it somehow fails), not merely documented as "should hold
    mathematically". Addressed only by ticker string, never a positional
    list -- same `TickerLabelled` base as `MarginalRiskContribution` above.
    """


def marginal_risk_contribution(
    weights: Weights,
    sigma: CovarianceMatrix,
    volatility: PortfolioVolatility,
) -> MarginalRiskContribution:
    """MCR = (Sigma . w) / sigma, aligned to `weights` by ticker label.

    `weights.tickers` must exactly match `sigma.tickers`; a mismatch
    raises `UniverseMismatch` (via `Weights.for_universe`), per
    TECH_SPEC.md §4 STAGE 4's FAILURE CONDITION "weight labels do not
    match mu/Sigma labels exactly" -- the identical mechanism
    `portfolio_volatility` (ticket 1.6) already uses.

    `volatility` is the *already-computed* `PortfolioVolatility` for this
    same `weights`/`sigma` pair -- not recomputed here -- so the
    denominator genuinely matches the sigma the caller actually used,
    mirroring `sharpe_ratio`'s (ticket 1.6) "already-computed scalar, not
    recomputed" discipline.

    Raises `PortfolioMetricError` if `volatility.value` is zero or
    non-finite (re-defends the same STAGE 4 FAILURE CONDITION
    `portfolio_volatility()` already checks, in case a caller constructs a
    `PortfolioVolatility` directly), or if any resulting MCR entry is
    non-finite.
    """
    # Validates weights.tickers == sigma.tickers exactly; raises
    # UniverseMismatch on mismatch.
    Weights.for_universe(sigma.tickers, weights.as_dict())

    volatility_value = volatility.value
    if not np.isfinite(volatility_value) or volatility_value <= 0.0:
        raise PortfolioMetricError(
            f"portfolio volatility is zero or non-finite ({volatility_value!r}) "
            "-- marginal risk contribution is undefined for a zero-volatility "
            "portfolio"
        )

    tickers = weights.tickers
    weight_vector = np.array([weights[ticker] for ticker in tickers], dtype=float)
    sigma_matrix = np.array(
        [[sigma[ticker_i, ticker_j] for ticker_j in tickers] for ticker_i in tickers],
        dtype=float,
    )
    sigma_w = sigma_matrix @ weight_vector
    mcr_vector = sigma_w / volatility_value

    if not np.all(np.isfinite(mcr_vector)):
        raise PortfolioMetricError(
            f"marginal risk contribution contains a non-finite entry "
            f"({mcr_vector!r}) -- check weights and Sigma for NaN/inf entries"
        )

    return MarginalRiskContribution(
        {ticker: float(value) for ticker, value in zip(tickers, mcr_vector, strict=True)}
    )


def component_risk_contribution(
    weights: Weights,
    marginal: MarginalRiskContribution,
    volatility: PortfolioVolatility,
) -> ComponentRiskContribution:
    """component_i = w_i * MCR_i, aligned to `weights` by ticker label.

    `weights.tickers` must exactly match `marginal.tickers`; a mismatch
    raises `UniverseMismatch` (via `Weights.for_universe`) -- the same
    label-alignment discipline every other portfolio-level function in
    this module (`portfolio_expected_return`, `portfolio_volatility`,
    `marginal_risk_contribution`) already applies.

    `volatility` is the *already-computed* `PortfolioVolatility` this
    `marginal` was itself derived against (not recomputed) -- passed here
    so this function can perform the AC-5-mandated reconciliation check:
    `sum_i(component_i)` must equal `volatility.value` to within
    `_RISK_CONTRIBUTION_RECONCILIATION_TOLERANCE` (1e-9). This holds
    *exactly* in real arithmetic by Euler's theorem for a
    positively-homogeneous-degree-1 function (see this module's ticket 1.7
    section docstring) -- a genuine, exercised check performed every time
    this function runs, not merely documented as something that should be
    true. Raises `RiskContributionReconciliationError` if it fails.

    Raises `PortfolioMetricError` if any resulting component entry is
    non-finite.
    """
    # Validates weights.tickers == marginal.tickers exactly; raises
    # UniverseMismatch on mismatch.
    Weights.for_universe(marginal.tickers, weights.as_dict())

    tickers = weights.tickers
    component_values = {ticker: weights[ticker] * marginal[ticker] for ticker in tickers}

    if not all(np.isfinite(value) for value in component_values.values()):
        raise PortfolioMetricError(
            f"component risk contribution contains a non-finite entry "
            f"({component_values!r}) -- check weights and marginal risk "
            "contribution for NaN/inf entries"
        )

    total_component = float(sum(component_values.values()))
    volatility_value = volatility.value
    reconciliation_error = abs(total_component - volatility_value)

    if reconciliation_error > _RISK_CONTRIBUTION_RECONCILIATION_TOLERANCE:
        raise RiskContributionReconciliationError(
            "component risk contributions do not sum to total portfolio "
            f"volatility within {_RISK_CONTRIBUTION_RECONCILIATION_TOLERANCE!r} "
            f"(sum={total_component!r}, volatility={volatility_value!r}, "
            f"difference={reconciliation_error!r})"
        )

    return ComponentRiskContribution(component_values)


# ============================================================================
# --- BUILD_BACKLOG.md ticket 1.8 -- Concentration: HHI and effective N -----
# ============================================================================
#
# TECH_SPEC.md §4 STAGE 4 ANALYZE PROCESS: "... HHI and effective N; ...".
# This section implements exactly that slice of STAGE 4's logic. STAGE 4's
# OUTPUT is `PortfolioAnalytics` (metrics, per-holding risk contribution,
# concentration) -- this module has already built the metrics (ticket 1.6)
# and per-holding risk contribution (ticket 1.7) pieces; this ticket adds
# the concentration piece.
#
# The math (standard portfolio concentration measures, restated from the
# ticket brief, not taken on faith): Herfindahl-Hirschman Index
# `HHI = Sum_i w_i^2` (sum of squared weights). Effective N -- the number
# of equally-weighted assets that would produce the same concentration --
# is `1 / HHI`. For N assets each weighted exactly `1/N`:
# `HHI = N * (1/N)^2 = 1/N`, so `effective_N = 1/HHI = N` -- exactly the
# acceptance criterion's second clause ("equal-weight N assets ->
# effective N = N"), holding *exactly* (not merely approximately) for a
# clean equal-weight input, since `1/N` divided by itself involves no
# irrational operation.
#
# `ConcentrationMetrics` bundles `hhi` and `effective_n` in one
# `@dataclass(frozen=True)` result type, mirroring `PortfolioExpectedReturn`
# / `PortfolioVolatility` (ticket 1.6): both values are portfolio-level
# scalars computed together, from the same single input (`weights`) via one
# pass over the same weight vector, by one function -- unlike
# `MarginalRiskContribution`/`ComponentRiskContribution` (ticket 1.7), which
# are genuinely separate, ticker-labelled, per-holding vectors computed by
# two different functions. Neither `hhi` nor `effective_n` carries a
# `.convention` class attribute: like `MarginalRiskContribution`/
# `ComponentRiskContribution` before them, concentration has no entry of
# its own in `conventions.py`'s TECH_SPEC.md §2 register -- inventing one
# here would restate a definition the register does not actually contain.
#
# Input scope, decided here: unlike `portfolio_expected_return`/
# `portfolio_volatility`/`marginal_risk_contribution` (tickets 1.6-1.7),
# `concentration_metrics` takes only `weights` -- there is no second
# ticker-labelled structure (`mu`, `sigma`, an already-computed metric) to
# align against, so there is no `Weights.for_universe(...)` label-alignment
# call to make here; the function has nothing to validate a label match
# against other than `weights` itself. `Weights` does not enforce that its
# values sum to 1 (`domain/portfolio.py`), and this function deliberately
# does not add such a check: `portfolio_expected_return`/
# `portfolio_volatility` (ticket 1.6) already compute their own
# portfolio-level scalars from an arbitrary `Weights` without asserting it
# sums to 1, and HHI = Sum_i w_i^2 is a well-defined real number for *any*
# finite set of weights, summing to 1 or not (it merely stops corresponding
# to the "effective number of equally-weighted assets" interpretation when
# weights are not a partition of 1) -- consistent with this module's
# established precedent rather than a new, ticket-local rule.
#
# `PortfolioMetricError` (ticket 1.6) is reused for STAGE 4's "any metric
# non-finite" failure condition, applied here to a genuinely-possible
# failure mode: a `weights` with zero tickers has `HHI = 0`, for which
# `effective_n = 1/HHI` is undefined (division by zero) -- this is not
# "should never happen for well-formed input" (unlike
# `CovarianceIntegrityError`'s Ledoit-Wolf guarantee, ticket 1.5) but a
# real, reachable edge case for an empty `Weights`, so it is guarded
# explicitly rather than left to raise `ZeroDivisionError`/produce `inf`
# uncontrolled.


@dataclass(frozen=True)
class ConcentrationMetrics:
    """Portfolio concentration: HHI (`Sum_i w_i^2`) and effective N (`1/HHI`).

    `.hhi` is the Herfindahl-Hirschman Index of the portfolio's weights;
    `.effective_n` is the number of equally-weighted assets that would
    produce the same HHI. Both are plain portfolio-level scalars, bundled
    together (mirroring `PortfolioExpectedReturn`/`PortfolioVolatility`,
    ticket 1.6) since both are computed from the same weight vector by
    the same function -- see this module's ticket 1.8 section docstring
    for why this differs from `MarginalRiskContribution`/
    `ComponentRiskContribution`'s (ticket 1.7) separate-type treatment.
    Carries no `.convention` attribute -- concentration has no entry in
    `conventions.py`'s TECH_SPEC.md §2 register (see this module's ticket
    1.8 section docstring).
    """

    hhi: float
    effective_n: float

    def __repr__(self) -> str:
        return f"ConcentrationMetrics(hhi={self.hhi!r}, effective_n={self.effective_n!r})"


def concentration_metrics(weights: Weights) -> ConcentrationMetrics:
    """HHI = Sum_i w_i^2 and effective N = 1/HHI, from `weights` alone.

    No ticker-label alignment against a second structure is performed --
    see this module's ticket 1.8 section docstring for why `weights` is
    the only input this function needs, and why it does not assert
    `weights` sums to 1.

    Raises `PortfolioMetricError` if `weights` has no tickers (HHI would
    be exactly 0, making effective N -- `1/HHI` -- undefined), or if the
    computed HHI is non-finite (e.g. a NaN weight entry), or if the
    computed HHI is otherwise zero/non-finite such that `1/HHI` cannot be
    formed -- TECH_SPEC.md §4 STAGE 4's "any metric non-finite" failure
    condition.
    """
    if len(weights) == 0:
        raise PortfolioMetricError(
            "concentration_metrics requires at least one ticker -- HHI is "
            "undefined (empty sum) for a Weights with no tickers"
        )

    hhi = float(sum(value * value for value in weights.values()))

    if not np.isfinite(hhi):
        raise PortfolioMetricError(
            f"HHI is non-finite ({hhi!r}) -- check weights for NaN/inf entries"
        )

    if hhi <= 0.0:
        raise PortfolioMetricError(
            f"HHI is zero or negative ({hhi!r}) -- effective N (1/HHI) is "
            "undefined for a non-positive HHI"
        )

    effective_n = 1.0 / hhi

    if not np.isfinite(effective_n):
        raise PortfolioMetricError(
            f"effective N is non-finite ({effective_n!r}) -- check the "
            f"computed HHI ({hhi!r})"
        )

    return ConcentrationMetrics(hhi=hhi, effective_n=effective_n)
