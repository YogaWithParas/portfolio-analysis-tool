"""STAGE 7 COMPARE — weight diff, trade list, turnover, cost.

BUILD_BACKLOG.md ticket 4.3 — TECH_SPEC.md §4 STAGE 7 COMPARE, §2
`TURNOVER_ONE_WAY`. This ticket builds the real, correct, first version
of this domain module (previously an untouched placeholder), per the
ticket brief's own "port-contract extension" instruction: build the
genuine thing this ticket owns, leaving a documented seam for
BUILD_BACKLOG.md ticket 4.9 ("Comparison" — turnover matches a worked
example, convention-identity assertion) to extend later, e.g. with MVP B
transaction-cost estimation (not built here — out of MVP A scope) and a
deeper worked-example proof.

--- Design: AC-7 ("same μ and Σ objects") enforced structurally --------

`compare_portfolios` takes exactly ONE `mu: ExpectedReturns` and ONE
`sigma: CovarianceMatrix` parameter, used to compute BOTH the current and
proposed sides — mirroring `domain/analytics.py`'s `sharpe_ratio`
(ticket 1.6) precedent: "there is no argument to this function from
which a caller could supply a numerator derived from one mu and a
denominator derived from a different, unrelated Sigma." There is no
`current_mu`/`proposed_mu` pair of parameters this function could ever
be called with — the identity TECH_SPEC.md §2's "An identity assertion
in COMPARE ... verifies that both sides of every comparison derive from
the same μ and Σ objects" (AC-7) describes is unrepresentable as a
violation through this signature. `tests/test_comparison.py` proves this
the same way `test_analytics.py` already proved it for `sharpe_ratio`:
by inspecting the signature directly.

The complementary, orchestration-level half of AC-7 — verifying that the
mu/sigma objects `pipeline/stages.py`'s ANALYZE and OPTIMIZE stages
*actually used* are the identical objects TRANSFORM produced, not merely
that COMPARE's own signature cannot be misused — is `pipeline/stages.py`'s
own job (`_stage_compare`'s explicit `is` identity check against
recorded per-stage object references). See that module's docstring.

--- Design: `ConventionMismatch` -----------------------------------------

TECH_SPEC.md §9 names `ConventionMismatch` as one of five typed domain
exceptions this codebase should raise, but no earlier ticket has needed
one — STAGE 2-6's own failure modes are each already covered by an
existing, more specific type. STAGE 7's "the two sides do not derive
from the same μ/Σ object identity" FAILURE CONDITION is the first
genuine fit: it is not a ticker-label mismatch (`UniverseMismatch`), not
a data-quality gate, not a mandate-infeasibility outcome, and not a
computed-value sanity check — it is specifically two independently
consumed values disagreeing about which convention basis they were
derived under, which is exactly `ConventionMismatch`'s own name.
Defined here; raised by `pipeline/stages.py`'s `_stage_compare` (the
orchestration layer, which is where the two independently-recorded
object references actually live — see that module's docstring).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from portfolio_decision_engine.domain.analytics import (
    ConcentrationMetrics,
    CovarianceMatrix,
    ExpectedReturns,
    PortfolioExpectedReturn,
    PortfolioSharpeRatio,
    PortfolioVolatility,
    concentration_metrics,
    portfolio_expected_return,
    portfolio_volatility,
    sharpe_ratio,
)
from portfolio_decision_engine.domain.conventions import TURNOVER_ONE_WAY, Convention
from portfolio_decision_engine.domain.portfolio import Weights


class ConventionMismatch(ValueError):
    """The current and proposed sides of a comparison do not share the same μ/Σ objects.

    See this module's docstring for why this is defined here and raised
    by `pipeline/stages.py`'s orchestration layer, not by
    `compare_portfolios` itself (whose signature structurally prevents
    the violation this exception names, per AC-7).
    """


class TurnoverRangeError(ValueError):
    """Computed turnover fell outside [0, 1].

    TECH_SPEC.md §4 STAGE 7 FAILURE CONDITION: "turnover outside [0, 1]."
    Mathematically this should be impossible for two long-only,
    fully-invested `Weights` (each weight in `[0, 1]`, each side summing
    to 1 -> `turnover = 0.5 * sum(|delta|) <= 0.5 * sum(w_new + w_old) =
    0.5 * 2 = 1`, and `>= 0` trivially) — checked anyway, mirroring
    `domain/analytics.py`'s `CovarianceIntegrityError` precedent for a
    "should never happen, checked anyway" defensive guard (TECH_SPEC.md
    §9: "a crash is preferable to a wrong number").
    """


@dataclass(frozen=True)
class Trade:
    """One ticker's own weight change between current and proposed — one row of the trade list.

    `direction` is `"BUY"` (`delta_weight > 0`), `"SELL"`
    (`delta_weight < 0`), or `"HOLD"` (`delta_weight == 0`) — never
    omitted, even for a ticker whose weight does not change, per this
    codebase's "never silently drop a ticker" discipline.
    """

    ticker: str
    current_weight: float
    proposed_weight: float
    delta_weight: float
    direction: str


@dataclass(frozen=True)
class TradeList:
    """Every `Trade`, ordered by `|delta_weight|` descending, plus one-way turnover.

    `trades`: one `Trade` per ticker in the shared universe, always —
    including `HOLD` entries. Ordered by absolute weight-change magnitude
    descending (TECH_SPEC.md §4 STAGE 7 PROCESS: "build the trade list
    (direction, magnitude, ordered by absolute size)"); ties are broken by
    ticker alphabetical order (Python's stable sort over an
    already-ticker-sorted input).
    `turnover`: one-way turnover per `TURNOVER_ONE_WAY` — `0.5 *
    sum(|delta_weight|)`.
    """

    trades: tuple[Trade, ...]
    turnover: float

    convention: ClassVar[Convention] = TURNOVER_ONE_WAY

    def __post_init__(self) -> None:
        if not 0.0 <= self.turnover <= 1.0:
            raise TurnoverRangeError(
                f"TradeList.turnover must be in [0, 1] (TECH_SPEC.md §4 STAGE 7 FAILURE "
                f"CONDITION), got {self.turnover!r}"
            )


def build_trade_list(current: Weights, proposed: Weights) -> TradeList:
    """Build the ordered `TradeList` (and its turnover) between `current` and `proposed`.

    `current.tickers` must exactly match `proposed.tickers`; a mismatch
    raises `UniverseMismatch` (via `Weights.for_universe`) —
    TECH_SPEC.md §4 STAGE 7 FAILURE CONDITION: "universes differ between
    current and proposed."
    """
    Weights.for_universe(current.tickers, proposed.as_dict())

    trades: list[Trade] = []
    absolute_delta_sum = 0.0
    for ticker in current.tickers:
        current_weight = current[ticker]
        proposed_weight = proposed[ticker]
        delta = proposed_weight - current_weight
        absolute_delta_sum += abs(delta)
        direction = "BUY" if delta > 0.0 else "SELL" if delta < 0.0 else "HOLD"
        trades.append(
            Trade(
                ticker=ticker,
                current_weight=current_weight,
                proposed_weight=proposed_weight,
                delta_weight=delta,
                direction=direction,
            )
        )

    trades.sort(key=lambda trade: abs(trade.delta_weight), reverse=True)
    turnover = 0.5 * absolute_delta_sum
    return TradeList(trades=tuple(trades), turnover=turnover)


@dataclass(frozen=True)
class ComparisonResult:
    """Current vs. proposed analytics and deltas — TECH_SPEC.md §4 STAGE 7 OUTPUT.

    Every `*_expected_return`/`*_volatility`/`*_sharpe`/`*_concentration`
    field is computed from the SAME `mu`/`sigma` objects — see this
    module's docstring, "Design: AC-7 ... enforced structurally".
    """

    current_expected_return: PortfolioExpectedReturn
    proposed_expected_return: PortfolioExpectedReturn
    current_volatility: PortfolioVolatility
    proposed_volatility: PortfolioVolatility
    current_sharpe: PortfolioSharpeRatio
    proposed_sharpe: PortfolioSharpeRatio
    current_concentration: ConcentrationMetrics
    proposed_concentration: ConcentrationMetrics
    trade_list: TradeList
    delta_expected_return: float
    delta_volatility: float
    delta_sharpe: float
    delta_effective_n: float


def compare_portfolios(
    current: Weights,
    proposed: Weights,
    mu: ExpectedReturns,
    sigma: CovarianceMatrix,
    risk_free_rate: float,
) -> ComparisonResult:
    """Compute both portfolios' analytics from the same `mu`/`sigma`, plus the trade list.

    Reuses `domain/analytics.py`'s already-reviewed
    `portfolio_expected_return`/`portfolio_volatility`/`sharpe_ratio`/
    `concentration_metrics` — called once per side, with the identical
    `mu`/`sigma` objects both times (see this module's docstring). Raises
    `UniverseMismatch` if either side's ticker labels do not match
    `mu`/`sigma`'s (via those functions' own existing validation) or if
    `current`/`proposed` do not share a universe (via `build_trade_list`).
    Raises `PortfolioMetricError`/`RiskContributionReconciliationError`
    per those functions' own existing contracts for a degenerate input.
    """
    current_expected_return = portfolio_expected_return(current, mu)
    proposed_expected_return = portfolio_expected_return(proposed, mu)
    current_volatility = portfolio_volatility(current, sigma)
    proposed_volatility = portfolio_volatility(proposed, sigma)
    current_sharpe = sharpe_ratio(current_expected_return, current_volatility, risk_free_rate)
    proposed_sharpe = sharpe_ratio(proposed_expected_return, proposed_volatility, risk_free_rate)
    current_concentration = concentration_metrics(current)
    proposed_concentration = concentration_metrics(proposed)
    trade_list = build_trade_list(current, proposed)

    return ComparisonResult(
        current_expected_return=current_expected_return,
        proposed_expected_return=proposed_expected_return,
        current_volatility=current_volatility,
        proposed_volatility=proposed_volatility,
        current_sharpe=current_sharpe,
        proposed_sharpe=proposed_sharpe,
        current_concentration=current_concentration,
        proposed_concentration=proposed_concentration,
        trade_list=trade_list,
        delta_expected_return=proposed_expected_return.value - current_expected_return.value,
        delta_volatility=proposed_volatility.value - current_volatility.value,
        delta_sharpe=proposed_sharpe.value - current_sharpe.value,
        delta_effective_n=proposed_concentration.effective_n - current_concentration.effective_n,
    )
