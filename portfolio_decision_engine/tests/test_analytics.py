"""Tests for BUILD_BACKLOG.md tickets 1.3 and 1.4 — analytics.py.

Ticket 1.3 acceptance criterion: "Matches a hand-computed 5-row example
to 1e-10."

TECH_SPEC.md §2: `RET_ARITH_ANN` = "mean(daily simple returns) x 252".
TECH_SPEC.md §4 STAGE 3 PROCESS: "Compute daily simple returns; drop
the first row only; estimate mu per RET_ARITH_ANN". This module tests:

1. The literal acceptance criterion: a hand-computed 5-row single-ticker
   example, derived independently via `fractions.Fraction` (exact
   rational arithmetic) — a calculation path with no dependency on this
   repository's implementation — matched to 1e-10.
2. Per-ticker independence: a second ticker's prices do not leak into
   the first ticker's mu.
3. "Drop the first row only": a 5-row price panel yields exactly 4
   return rows, and a NaN elsewhere in the panel does not cause an
   unrelated ticker's return row to be dropped.
4. `ExpectedReturns` is genuinely ticker-labelled, never positional.
5. `RET_ARITH_ANN` and `TRADING_DAYS` are referenced by identity from
   `conventions.py`, not restated.

Ticket 1.4 acceptance criterion: "Matches a hand-computed example; a
test asserts it is *not* equal to `Sum_i w_i . CAGR_i` — V1's error,
pinned as a regression." Sections 6-9 below test `realized_cagr()` and
`daily_rebalanced_portfolio_returns()`:

6. The hand-computed example: a two-asset, daily-rebalanced portfolio
   whose exact growth factor is derived via `fractions.Fraction`
   (exact rational compounding), then annualised via a raw `**`
   computation written independently in the test (not by calling
   `realized_cagr`), matched to 1e-9.
7. The mandatory regression test pinning V1's exact historical bug:
   the correct, compounded, daily-rebalanced portfolio
   `RET_CAGR_REALIZED` is asserted to differ *substantially* from the
   naive `Sum_i w_i . CAGR_i` (each `CAGR_i` independently compounded
   on that asset's own return series) — V1's actual formula.
8. `daily_rebalanced_portfolio_returns` correctness/invariants: matches
   `Sum_i w_i . r_i,t` per day; raises `UniverseMismatch` on a
   ticker-label mismatch; propagates (never silently drops) a NaN.
9. `RealizedCAGR`/`realized_cagr` edge cases and identity: zero/negative
   growth and non-positive calendar span both raise `ValueError`;
   `RealizedCAGR.convention is RET_CAGR_REALIZED`.
"""

from __future__ import annotations

import inspect
import math
from fractions import Fraction

import numpy as np
import pandas as pd
import pytest
from sklearn.covariance import LedoitWolf

from portfolio_decision_engine.domain import conventions
from portfolio_decision_engine.domain.analytics import (
    COV_LW_ANN,
    RET_ARITH_ANN,
    RET_CAGR_REALIZED,
    SHARPE,
    TRADING_DAYS,
    VOL_ANN,
    ComponentRiskContribution,
    ConcentrationMetrics,
    CovarianceIntegrityError,
    CovarianceMatrix,
    ExpectedReturns,
    MarginalRiskContribution,
    PortfolioExpectedReturn,
    PortfolioMetricError,
    PortfolioSharpeRatio,
    PortfolioVolatility,
    RealizedCAGR,
    ReturnSet,
    RiskContributionReconciliationError,
    component_risk_contribution,
    concentration_metrics,
    covariance_matrix,
    daily_rebalanced_portfolio_returns,
    daily_simple_returns,
    expected_returns,
    marginal_risk_contribution,
    portfolio_expected_return,
    portfolio_volatility,
    realized_cagr,
    sharpe_ratio,
)
from portfolio_decision_engine.domain.portfolio import UniverseMismatch, Weights


def _dates(n: int) -> pd.DatetimeIndex:
    return pd.date_range("2024-01-01", periods=n, freq="D")


# TRADING_DAYS.value is typed `int | float | None` in conventions.py (None
# is valid for conventions that are formulas rather than a single number);
# for TRADING_DAYS specifically it is always the real usable int 252
# (test_conventions.py asserts this identity as ticket 1.1's acceptance
# criterion). This local, type-narrowed constant lets the hand-computed
# reference derivations below multiply a `Fraction` by it directly, while
# still deriving from `TRADING_DAYS.value` itself (identity reference, not
# a restated literal).
assert TRADING_DAYS.value is not None
TRADING_DAYS_VALUE: int = int(TRADING_DAYS.value)


# --- 1. The literal acceptance criterion: hand-computed 5-row example -----


def test_expected_return_matches_hand_computed_five_row_example_to_1e_10() -> None:
    """AC (ticket 1.3): "Matches a hand-computed 5-row example to 1e-10."

    Five AAPL closing prices (date0..date4): 100, 105, 100, 110, 99.
    Daily simple returns (r_t = (p_t - p_{t-1}) / p_{t-1}), as exact
    fractions:

        r1 = (105 - 100) / 100 =   5/100  =  1/20
        r2 = (100 - 105) / 105 =  -5/105  = -1/21
        r3 = (110 - 100) / 100 =  10/100  =  1/10
        r4 = ( 99 - 110) / 110 = -11/110  = -1/10

    Sum   = 1/20 - 1/21 + 1/10 - 1/10
          = 1/20 - 1/21                       (+1/10 and -1/10 cancel)
          = (21 - 20) / 420 = 1/420
    Mean  = (1/420) / 4 = 1/1680
    mu (RET_ARITH_ANN) = mean x TRADING_DAYS.value = (1/1680) x 252
                       = 252/1680 = 3/20 = 0.15

    This derivation uses `Fraction` (exact rational arithmetic) — a
    calculation path entirely independent of the DataFrame-based
    implementation under test — so the two can only agree if the
    implementation's arithmetic is genuinely correct, not merely
    self-consistent.
    """
    prices = pd.DataFrame({"AAPL": [100.0, 105.0, 100.0, 110.0, 99.0]}, index=_dates(5))

    r1 = Fraction(105 - 100, 100)
    r2 = Fraction(100 - 105, 105)
    r3 = Fraction(110 - 100, 100)
    r4 = Fraction(99 - 110, 110)
    exact_mean = (r1 + r2 + r3 + r4) / 4
    exact_mu = exact_mean * TRADING_DAYS_VALUE

    assert exact_mu == Fraction(3, 20)  # sanity-check the hand derivation itself
    reference_mu = float(exact_mu)
    assert reference_mu == pytest.approx(0.15, abs=1e-10)

    returns = daily_simple_returns(prices)
    mu = expected_returns(returns)

    assert mu["AAPL"] == pytest.approx(reference_mu, abs=1e-10)


# --- 2. Per-ticker independence --------------------------------------------


def test_expected_return_is_computed_independently_per_ticker() -> None:
    """A second ticker's prices do not influence the first ticker's mu.

    TICKER_A carries the same five prices as the hand-computed example
    above (mu = 0.15, exactly). TICKER_B carries unrelated prices:
    200, 220, 198, 220, 242, independently hand-computed as:

        r1 = (220 - 200) / 200 =  20/200 =  1/10
        r2 = (198 - 220) / 220 = -22/220 = -1/10
        r3 = (220 - 198) / 198 =  22/198 =  1/9
        r4 = (242 - 220) / 220 =  22/220 =  1/10

    Sum  = 1/10 - 1/10 + 1/9 + 1/10 = 1/9 + 1/10 = (10 + 9)/90 = 19/90
    Mean = (19/90) / 4 = 19/360
    mu   = (19/360) x 252 = 4788/360 = 133/10 = 13.3

    If TICKER_A's mu here differed from the single-ticker case, or if
    TICKER_B's mu were contaminated by TICKER_A's data, this would be a
    cross-ticker leakage bug.
    """
    prices = pd.DataFrame(
        {
            "TICKER_A": [100.0, 105.0, 100.0, 110.0, 99.0],
            "TICKER_B": [200.0, 220.0, 198.0, 220.0, 242.0],
        },
        index=_dates(5),
    )

    r1_b = Fraction(220 - 200, 200)
    r2_b = Fraction(198 - 220, 220)
    r3_b = Fraction(220 - 198, 198)
    r4_b = Fraction(242 - 220, 220)
    exact_mean_b = (r1_b + r2_b + r3_b + r4_b) / 4
    exact_mu_b = exact_mean_b * TRADING_DAYS_VALUE

    assert exact_mu_b == Fraction(133, 10)
    reference_mu_b = float(exact_mu_b)

    returns = daily_simple_returns(prices)
    mu = expected_returns(returns)

    assert mu["TICKER_A"] == pytest.approx(0.15, abs=1e-10)
    assert mu["TICKER_B"] == pytest.approx(reference_mu_b, abs=1e-10)


# --- 3. "Drop the first row only" -------------------------------------------


def test_daily_simple_returns_drops_only_the_first_row() -> None:
    """A 5-row price panel yields exactly 4 return rows, not fewer.

    Guards against an accidental `dropna()`-across-all-columns bug: only
    the first (necessarily undefined) row is dropped, regardless of
    whether some other row/ticker combination contains a NaN.
    """
    prices = pd.DataFrame(
        {
            "TICKER_A": [100.0, 105.0, 100.0, 110.0, 99.0],
            "TICKER_B": [200.0, 220.0, float("nan"), 220.0, 242.0],
        },
        index=_dates(5),
    )

    returns = daily_simple_returns(prices)

    assert len(returns) == 4


def test_a_nan_in_one_ticker_does_not_drop_another_tickers_return_row() -> None:
    """TICKER_B's mid-series NaN price must not remove TICKER_A's data for that date.

    CLAUDE.md / TECH_SPEC.md §4 STAGE 2: "Never silently drop, substitute
    or reweight an asset." A joint `dropna()` across the whole panel
    would silently discard TICKER_A's perfectly good return for the
    affected date merely because TICKER_B was missing a price that day —
    this test would fail against such an implementation.

    TICKER_B's own missing price (index 2) must surface as a genuine NaN
    return, not be silently forward-filled into a fabricated return —
    `pandas.DataFrame.pct_change`'s historical default does exactly that
    substitution, which is why the implementation must pass
    `fill_method=None` explicitly.
    """
    prices = pd.DataFrame(
        {
            "TICKER_A": [100.0, 105.0, 100.0, 110.0, 99.0],
            "TICKER_B": [200.0, 220.0, float("nan"), 220.0, 242.0],
        },
        index=_dates(5),
    )

    returns = daily_simple_returns(prices)
    ticker_a_returns = returns.for_ticker("TICKER_A")
    ticker_b_returns = returns.for_ticker("TICKER_B")

    assert len(ticker_a_returns) == 4
    assert ticker_a_returns.isna().sum() == 0
    # Third return row (original price index 3 vs 2): (110 - 100) / 100.
    assert ticker_a_returns.iloc[2] == pytest.approx((110.0 - 100.0) / 100.0, abs=1e-10)

    # TICKER_B's return rows that depend on the missing price (original
    # price index 2, i.e. return rows at .iloc[1] and .iloc[2] after the
    # first row is dropped) are genuinely NaN — not a fabricated
    # forward-filled value.
    assert pd.isna(ticker_b_returns.iloc[1])
    assert pd.isna(ticker_b_returns.iloc[2])


# --- 4. ExpectedReturns is genuinely ticker-labelled, never positional -----


def test_expected_returns_is_looked_up_by_ticker_string() -> None:
    """`ExpectedReturns['AAPL']` returns AAPL's mu, addressed only by ticker."""
    prices = pd.DataFrame({"AAPL": [100.0, 105.0, 100.0, 110.0, 99.0]}, index=_dates(5))

    mu = expected_returns(daily_simple_returns(prices))

    assert isinstance(mu, ExpectedReturns)
    assert mu.tickers == ("AAPL",)
    assert mu["AAPL"] == pytest.approx(0.15, abs=1e-10)


def test_expected_returns_has_no_defined_positional_index_behaviour() -> None:
    """`ExpectedReturns[0]` raises `KeyError`, mirroring `Weights`/`Holdings`."""
    prices = pd.DataFrame({"AAPL": [100.0, 105.0, 100.0, 110.0, 99.0]}, index=_dates(5))

    mu = expected_returns(daily_simple_returns(prices))

    with pytest.raises(KeyError):
        _ = mu[0]  # type: ignore[index]


def test_return_set_for_ticker_raises_key_error_for_an_unknown_ticker() -> None:
    """`ReturnSet.for_ticker` on an absent ticker raises `KeyError`, not a silent default."""
    prices = pd.DataFrame({"AAPL": [100.0, 105.0, 100.0, 110.0, 99.0]}, index=_dates(5))

    returns = daily_simple_returns(prices)

    with pytest.raises(KeyError):
        returns.for_ticker("MSFT")


def test_return_set_repr_names_the_type_tickers_and_row_count() -> None:
    """`repr(ReturnSet(...))` identifies the type, tickers and row count, aiding debugging."""
    prices = pd.DataFrame({"AAPL": [100.0, 105.0, 100.0, 110.0, 99.0]}, index=_dates(5))

    returns = daily_simple_returns(prices)

    assert repr(returns) == "ReturnSet(tickers=('AAPL',), rows=4)"


def test_return_set_tickers_property_is_sorted() -> None:
    """`ReturnSet.tickers` lists tickers in deterministic sorted order (TECH_SPEC.md §7)."""
    prices = pd.DataFrame(
        {
            "MSFT": [100.0, 101.0, 102.0, 103.0, 104.0],
            "AAPL": [100.0, 105.0, 100.0, 110.0, 99.0],
        },
        index=_dates(5),
    )

    returns = daily_simple_returns(prices)

    assert isinstance(returns, ReturnSet)
    assert returns.tickers == ("AAPL", "MSFT")


# --- 5. Conventions are referenced by identity, not restated ---------------


def test_ret_arith_ann_and_trading_days_are_the_same_objects_as_in_conventions_module() -> None:
    """analytics.py imports RET_ARITH_ANN/TRADING_DAYS by identity, not by restating them."""
    assert RET_ARITH_ANN is conventions.RET_ARITH_ANN
    assert TRADING_DAYS is conventions.TRADING_DAYS


def test_expected_returns_records_the_ret_arith_ann_convention_by_identity() -> None:
    """`ExpectedReturns.convention` is the actual `RET_ARITH_ANN` object, not a copy/restatement."""
    assert ExpectedReturns.convention is conventions.RET_ARITH_ANN


# ============================================================================
# Ticket 1.4 — RET_CAGR_REALIZED (realized_cagr, daily_rebalanced_portfolio_returns)
# ============================================================================


def _quarterly_dates() -> pd.DatetimeIndex:
    """Five quarterly dates spanning exactly one calendar year (2023-01-01..2024-01-01).

    Deliberately spaced apart (rather than daily) so a small, four-return
    hand-computed example spans a plausible ~1-year calendar window —
    keeping the calendar-span annualisation exponent (`365.25 /
    calendar_days_elapsed`) close to 1, which keeps floating-point
    rounding in the underlying (non-exact-binary) decimal prices from
    being amplified into a visible discrepancy once raised to a large
    power. 2023 is not a leap year, so this span is exactly 365 days
    from 2023-01-01 to 2024-01-01.
    """
    return pd.DatetimeIndex(
        ["2023-01-01", "2023-04-01", "2023-07-01", "2023-10-01", "2024-01-01"]
    )


# --- 6. The hand-computed example -------------------------------------------


def test_realized_cagr_of_daily_rebalanced_portfolio_matches_a_hand_computed_example() -> None:
    """AC (ticket 1.4): "Matches a hand-computed example."

    Two tickers, each growing (or shrinking) at an exact constant rate
    every period:

        TICKER_A: +10% every period  -> prices 100, 110, 121, 133.1, 146.41
        TICKER_B:  -5% every period  -> prices 100, 95, 90.25, 85.7375, 81.450625

    Weights: 0.5 / 0.5. Under daily (here: per-period) rebalancing to
    fixed target weights, the portfolio's return each period is exactly
    the simple weighted sum of the two constituent returns (no drift
    term — see `daily_rebalanced_portfolio_returns`'s docstring):

        r_portfolio = 0.5 x (1/10) + 0.5 x (-1/20) = 1/20 - 1/40 = 1/40 = 0.025

    This is the same every period (both constituent returns are
    constant), so the cumulative growth factor over the 4 periods is,
    as an exact `Fraction` (rational arithmetic, no floating-point
    rounding):

        growth = (1 + 1/40)^4 = (41/40)^4 = 41^4 / 40^4 = 2825761 / 2560000
               = 1.103812890625  (exact decimal — 2560000 = 2^13 x 5^7 x ...
                 handles this particular fraction exactly in decimal)

    The four return dates span 2023-04-01 (first quarterly return) to
    2024-01-01 (last), which is 275 calendar days (verified directly by
    `pandas.Timestamp` subtraction — ordinary calendar arithmetic, not
    part of the compounding logic under test). Annualising by calendar
    span (TECH_SPEC.md §2, NOT `TRADING_DAYS.value` — see
    `analytics.py`'s module docstring):

        years_elapsed = 275 / 365.25
        CAGR = growth ** (1 / years_elapsed) - 1
             = growth ** (365.25 / 275) - 1

    The `growth ** (...)` exponentiation itself is irrational in
    general and cannot be done with exact `Fraction` arithmetic, so
    that final step is computed here with plain Python `**` — a
    calculation path written independently in this test, not by
    calling `realized_cagr()` and trusting it.
    """
    dates = _quarterly_dates()
    prices = pd.DataFrame(
        {
            "TICKER_A": [100.0, 110.0, 121.0, 133.1, 146.41],
            "TICKER_B": [100.0, 95.0, 90.25, 85.7375, 81.450625],
        },
        index=dates,
    )
    weights = Weights.for_universe(
        ["TICKER_A", "TICKER_B"], {"TICKER_A": 0.5, "TICKER_B": 0.5}
    )

    # --- independent hand-derived reference ---
    exact_period_return = Fraction(1, 2) * Fraction(1, 10) + Fraction(1, 2) * Fraction(-1, 20)
    assert exact_period_return == Fraction(1, 40)

    exact_growth = (1 + exact_period_return) ** 4
    assert exact_growth == Fraction(2825761, 2560000)
    growth_float = float(exact_growth)
    assert growth_float == pytest.approx(1.103812890625, abs=1e-12)

    return_dates = dates[1:]  # first price row is dropped by daily_simple_returns
    calendar_days_elapsed = (return_dates[-1] - return_dates[0]).days
    assert calendar_days_elapsed == 275

    years_elapsed = calendar_days_elapsed / 365.25
    reference_cagr = growth_float ** (1.0 / years_elapsed) - 1.0

    # --- implementation under test ---
    returns = daily_simple_returns(prices)
    portfolio_returns = daily_rebalanced_portfolio_returns(returns, weights)
    result = realized_cagr(portfolio_returns)

    assert isinstance(result, RealizedCAGR)
    assert result.value == pytest.approx(reference_cagr, abs=1e-9)


# --- 7. The mandatory regression test pinning V1's exact bug ----------------


def test_correct_portfolio_cagr_differs_from_v1s_naive_weighted_sum_of_per_asset_cagr() -> None:
    """AC (ticket 1.4): "a test asserts it is *not* equal to `Sum_i w_i . CAGR_i` — V1's error."

    `research/V1_AUDIT.md`: V1 computed portfolio return as
    `np.dot(normalized_weights, list(cagr.values()))` — i.e.
    `Sum_i w_i . CAGR_i`, the weighted average of each asset's own,
    independently-compounded geometric return. Geometric returns are
    not linear in weights (Jensen's inequality / volatility drag), so
    this is not the CAGR of any actual portfolio; V1_AUDIT.md's real
    example found the two bases 1.48-2.60 percentage points apart.

    Two tickers with alternating, substantially different daily returns
    (so each has real volatility, not a flat trend) over a 40-day
    (39-return) window:

        TICKER_X: alternates +8% / -3%
        TICKER_Y: alternates -6% / +9%

    Weights 0.5 / 0.5. This test computes:

    (a) the CORRECT `RET_CAGR_REALIZED`: `realized_cagr()` applied to
        the actual daily-rebalanced portfolio return series built by
        `daily_rebalanced_portfolio_returns()`;
    (b) V1's NAIVE formula: `Sum_i w_i . CAGR_i`, where each `CAGR_i`
        is `realized_cagr()` applied to that ticker's own return series
        independently (a different, legitimate call site from (a) — not
        the same computation reused).

    and asserts they differ by a substantial, non-rounding-noise
    margin, permanently pinning V1's historical bug as a regression.

    Note: because the window is only 38 calendar days, calendar-span
    annualisation (dividing by `38/365.25`) extrapolates these large
    daily swings into large annualised percentages on both sides of the
    comparison. That is an expected, correct consequence of the
    calendar-span annualisation convention applied to a short, volatile
    window -- not a realism claim about actual portfolio returns -- and
    it does not affect the validity of the inequality being tested.
    """
    n_periods = 39
    x_period_returns = [0.08 if i % 2 == 0 else -0.03 for i in range(n_periods)]
    y_period_returns = [-0.06 if i % 2 == 0 else 0.09 for i in range(n_periods)]

    x_prices = [100.0]
    for r in x_period_returns:
        x_prices.append(x_prices[-1] * (1.0 + r))
    y_prices = [100.0]
    for r in y_period_returns:
        y_prices.append(y_prices[-1] * (1.0 + r))

    dates = pd.date_range("2023-01-01", periods=n_periods + 1, freq="D")
    prices = pd.DataFrame({"TICKER_X": x_prices, "TICKER_Y": y_prices}, index=dates)
    weights = Weights.for_universe(
        ["TICKER_X", "TICKER_Y"], {"TICKER_X": 0.5, "TICKER_Y": 0.5}
    )

    returns = daily_simple_returns(prices)

    # (a) correct: compounded, daily-rebalanced portfolio CAGR
    portfolio_returns = daily_rebalanced_portfolio_returns(returns, weights)
    correct_portfolio_cagr = realized_cagr(portfolio_returns).value

    # (b) V1's naive formula: Sum_i w_i . CAGR_i (each compounded on its OWN series)
    cagr_x = realized_cagr(returns.for_ticker("TICKER_X")).value
    cagr_y = realized_cagr(returns.for_ticker("TICKER_Y")).value
    v1_naive_weighted_sum = weights["TICKER_X"] * cagr_x + weights["TICKER_Y"] * cagr_y

    difference = abs(correct_portfolio_cagr - v1_naive_weighted_sum)

    # V1_AUDIT.md's real-world example differed by 1.48-2.60 percentage
    # points (0.0148-0.0260 in decimal terms). 0.01 (one percentage
    # point) is comfortably below that and far above any plausible
    # floating-point rounding noise (which would be ~1e-9 or smaller).
    assert difference > 0.01
    assert correct_portfolio_cagr != pytest.approx(v1_naive_weighted_sum, rel=1e-6, abs=1e-9)


# --- 8. daily_rebalanced_portfolio_returns correctness/invariants ----------


def test_daily_rebalanced_portfolio_returns_matches_the_simple_weighted_sum_per_day() -> None:
    """Each day's portfolio return is exactly `Sum_i w_i . r_i,t` — verified per row."""
    dates = _dates(4)
    prices = pd.DataFrame(
        {
            "TICKER_A": [100.0, 108.0, 101.0, 115.0],
            "TICKER_B": [50.0, 49.0, 52.5, 50.0],
        },
        index=dates,
    )
    weights = Weights.for_universe(
        ["TICKER_A", "TICKER_B"], {"TICKER_A": 0.3, "TICKER_B": 0.7}
    )

    returns = daily_simple_returns(prices)
    portfolio_returns = daily_rebalanced_portfolio_returns(returns, weights)

    ret_a = returns.for_ticker("TICKER_A")
    ret_b = returns.for_ticker("TICKER_B")
    for i in range(len(portfolio_returns)):
        expected_row = 0.3 * ret_a.iloc[i] + 0.7 * ret_b.iloc[i]
        assert portfolio_returns.iloc[i] == pytest.approx(expected_row, abs=1e-12)


def test_daily_rebalanced_portfolio_returns_raises_on_ticker_mismatch() -> None:
    """A `Weights` universe that does not exactly match the return set's tickers raises."""
    prices = pd.DataFrame(
        {
            "TICKER_A": [100.0, 105.0, 100.0, 110.0, 99.0],
            "TICKER_B": [200.0, 220.0, 198.0, 220.0, 242.0],
        },
        index=_dates(5),
    )
    returns = daily_simple_returns(prices)
    mismatched_weights = Weights({"TICKER_A": 0.5, "TICKER_C": 0.5})

    with pytest.raises(UniverseMismatch):
        daily_rebalanced_portfolio_returns(returns, mismatched_weights)


def test_daily_rebalanced_portfolio_returns_propagates_a_nan_rather_than_dropping_it() -> None:
    """CLAUDE.md: never silently drop/reweight an asset — a missing return yields NaN, not 0.

    If the implementation used `.sum(skipna=True)` (pandas' default),
    a NaN in one ticker's return on a given day would be silently
    treated as a zero contribution, effectively and invisibly
    reweighting the portfolio onto the remaining asset(s) for that day.
    """
    prices = pd.DataFrame(
        {
            "TICKER_A": [100.0, 105.0, 100.0, 110.0, 99.0],
            "TICKER_B": [200.0, 220.0, float("nan"), 220.0, 242.0],
        },
        index=_dates(5),
    )
    weights = Weights.for_universe(
        ["TICKER_A", "TICKER_B"], {"TICKER_A": 0.5, "TICKER_B": 0.5}
    )

    returns = daily_simple_returns(prices)
    portfolio_returns = daily_rebalanced_portfolio_returns(returns, weights)

    # TICKER_B's price is NaN at original index 2, which makes its
    # return rows at .iloc[1] and .iloc[2] (after the first row drop) NaN.
    assert pd.isna(portfolio_returns.iloc[1])
    assert pd.isna(portfolio_returns.iloc[2])
    assert not pd.isna(portfolio_returns.iloc[0])
    assert not pd.isna(portfolio_returns.iloc[3])


# --- 9. RealizedCAGR / realized_cagr edge cases and identity ---------------


def test_realized_cagr_raises_value_error_for_a_non_positive_calendar_span() -> None:
    """A return series whose first and last dates coincide has no well-defined CAGR."""
    single_date = pd.DatetimeIndex(["2024-01-02"])
    returns = pd.Series([0.05], index=single_date)

    with pytest.raises(ValueError):
        realized_cagr(returns)


def test_realized_cagr_raises_value_error_for_a_non_positive_growth_factor() -> None:
    """A -100%-or-worse cumulative return (value wiped out) has no well-defined CAGR."""
    dates = _dates(3)
    # A single -100% return anywhere collapses the cumulative growth factor to <= 0.
    returns = pd.Series([-1.0, 0.05], index=dates[1:])

    with pytest.raises(ValueError):
        realized_cagr(returns)


def test_realized_cagr_raises_value_error_for_a_nan_return_rather_than_propagating_nan() -> None:
    """A NaN anywhere in the return series must raise, not silently yield a NaN CAGR."""
    dates = _dates(3)
    returns = pd.Series([0.05, float("nan")], index=dates[1:])

    with pytest.raises(ValueError):
        realized_cagr(returns)


def test_realized_cagr_records_the_ret_cagr_realized_convention_by_identity() -> None:
    """`RealizedCAGR.convention` is the actual `RET_CAGR_REALIZED` object, not a restatement."""
    assert RealizedCAGR.convention is conventions.RET_CAGR_REALIZED
    assert RET_CAGR_REALIZED is conventions.RET_CAGR_REALIZED


def test_realized_cagr_result_repr_names_the_value_and_marks_it_backward_looking() -> None:
    """`repr(RealizedCAGR(...))` makes the backward-looking label visible, not just documented."""
    result = RealizedCAGR(value=0.15)

    assert "backward_looking=True" in repr(result)
    assert "0.15" in repr(result)


# ============================================================================
# Ticket 1.5 -- COV_LW_ANN (Ledoit-Wolf covariance): covariance_matrix()
# ============================================================================
#
# AC: "Symmetric, PSD; shrinkage intensity exposed and logged."
#
# 10. A realistic multi-asset (3-ticker) synthetic price panel, generated
#     from a known, genuinely correlated (non-diagonal) true daily
#     covariance matrix with enough observations (250) for Ledoit-Wolf to
#     produce a meaningful, non-degenerate shrinkage estimate.
# 11. Genuine symmetry (`Sigma[i, j] == Sigma[j, i]` for real ticker pairs,
#     not merely `.is_symmetric` trusted at face value) and genuine PSD-ness
#     (eigenvalues verified directly via `numpy.linalg.eigvalsh` on the
#     result's own data, not merely `.is_psd` trusted).
# 12. `.shrinkage_intensity` is a real, accessible float in [0, 1].
# 13. Ticker-labelled access works by ticker pair; no positional fallback.
# 14. `TRADING_DAYS`/`COV_LW_ANN` referenced by identity.
# 15. Independent verification of the annualisation factor: a `LedoitWolf`
#     instance fit directly in this test (a separate estimator, not the one
#     `covariance_matrix()` constructs internally) on the identical input
#     array, with its raw `.covariance_` multiplied by `TRADING_DAYS.value`
#     in the test's own arithmetic, is compared entrywise against
#     `covariance_matrix()`'s result. Ledoit-Wolf shrinkage is not an
#     exactly-reproducible-by-hand quantity the way ticket 1.3/1.4's plain
#     arithmetic mean/compounding was (per this ticket's own scope note),
#     so this is the genuinely independent verification angle used here in
#     place of a hand-derived `Fraction` reference: it exercises this
#     module's own responsibility (correct column ordering into the fit,
#     and correct annualisation by `TRADING_DAYS.value`) via a completely
#     separate call path that does not reuse any object `covariance_matrix()`
#     constructed.
# 16. NaN handling, empty-input handling, and the `CovarianceIntegrityError`
#     type itself.


_COVARIANCE_TICKERS = ("ALPHA", "BETA", "GAMMA")

# A Cholesky-style loading matrix L (lower-triangular, strictly positive
# diagonal) guarantees TRUE_DAILY_COV = L @ L.T is symmetric PSD -- required
# by `numpy.random.default_rng().multivariate_normal`, and deliberately
# constructed with nonzero off-diagonal terms so the three synthetic tickers
# are genuinely cross-correlated (not independent), giving Ledoit-Wolf real
# off-diagonal structure to shrink.
_LOADING_MATRIX = np.array(
    [
        [0.020, 0.000, 0.000],
        [0.010, 0.015, 0.000],
        [0.005, 0.005, 0.012],
    ]
)
_TRUE_DAILY_COV = _LOADING_MATRIX @ _LOADING_MATRIX.T
_TRUE_DAILY_MEAN = np.array([0.0003, 0.0002, 0.0001])


def _synthetic_correlated_price_panel(
    n_observations: int = 250, seed: int = 20240815
) -> pd.DataFrame:
    """A 3-ticker price panel whose daily returns are drawn from a known, correlated covariance.

    Deterministic (fixed seed): `n_observations` daily returns are drawn
    from `multivariate_normal(_TRUE_DAILY_MEAN, _TRUE_DAILY_COV)`, then
    compounded into a price path starting at 100 for each ticker -- giving
    `covariance_matrix()` a large enough (250-observation), genuinely
    cross-correlated joint sample to produce a meaningful, non-degenerate
    Ledoit-Wolf shrinkage estimate (not the near-0 or near-1 boundary a
    tiny or perfectly diagonal sample could trivially produce).
    """
    rng = np.random.default_rng(seed)
    daily_returns = rng.multivariate_normal(
        mean=_TRUE_DAILY_MEAN, cov=_TRUE_DAILY_COV, size=n_observations
    )
    dates = pd.date_range("2021-01-04", periods=n_observations + 1, freq="B")
    prices = np.empty((n_observations + 1, len(_COVARIANCE_TICKERS)))
    prices[0, :] = 100.0
    for t in range(1, n_observations + 1):
        prices[t, :] = prices[t - 1, :] * (1.0 + daily_returns[t - 1, :])
    return pd.DataFrame(prices, index=dates, columns=list(_COVARIANCE_TICKERS))


# --- 10/14. Ticker-labelled axes match the input universe; identity refs --


def test_covariance_matrix_is_ticker_labelled_on_both_axes_matching_the_input_universe() -> None:
    """AC (STAGE 3 FAILURE CONDITION): axis labels of Sigma must match the universe exactly."""
    prices = _synthetic_correlated_price_panel()
    returns = daily_simple_returns(prices)

    sigma = covariance_matrix(returns)

    assert isinstance(sigma, CovarianceMatrix)
    assert sigma.tickers == returns.tickers
    assert sigma.tickers == tuple(sorted(_COVARIANCE_TICKERS))


def test_covariance_matrix_tickers_property_is_sorted_regardless_of_input_column_order() -> None:
    """`.tickers` is deterministically sorted (TECH_SPEC.md §7) regardless of input column order."""
    prices = _synthetic_correlated_price_panel()[["GAMMA", "ALPHA", "BETA"]]
    returns = daily_simple_returns(prices)

    sigma = covariance_matrix(returns)

    assert sigma.tickers == ("ALPHA", "BETA", "GAMMA")


def test_trading_days_and_cov_lw_ann_are_the_same_objects_as_in_conventions_module() -> None:
    """analytics.py imports TRADING_DAYS/COV_LW_ANN by identity, not by restating them."""
    assert TRADING_DAYS is conventions.TRADING_DAYS
    assert COV_LW_ANN is conventions.COV_LW_ANN


def test_covariance_matrix_records_the_cov_lw_ann_convention_by_identity() -> None:
    """`CovarianceMatrix.convention` is the actual `COV_LW_ANN` object, not a copy/restatement."""
    assert CovarianceMatrix.convention is conventions.COV_LW_ANN


# --- 11. Genuine symmetry and genuine PSD-ness ------------------------------


def test_covariance_matrix_is_genuinely_symmetric_for_every_real_ticker_pair() -> None:
    """`Sigma[i, j] == Sigma[j, i]` is checked for real ticker pairs, not merely trusted."""
    prices = _synthetic_correlated_price_panel()
    returns = daily_simple_returns(prices)

    sigma = covariance_matrix(returns)

    assert sigma.is_symmetric is True
    for ticker_i in sigma.tickers:
        for ticker_j in sigma.tickers:
            assert sigma[ticker_i, ticker_j] == pytest.approx(
                sigma[ticker_j, ticker_i], abs=1e-9
            )


def test_covariance_matrix_is_genuinely_positive_semidefinite() -> None:
    """All eigenvalues of the result's own data are approximately >= 0, verified via eigvalsh."""
    prices = _synthetic_correlated_price_panel()
    returns = daily_simple_returns(prices)

    sigma = covariance_matrix(returns)

    eigenvalues = np.linalg.eigvalsh(sigma.as_dataframe().to_numpy())

    assert sigma.is_psd is True
    assert eigenvalues.min() >= -1e-6  # approximately zero, generous test-level float tolerance
    assert sigma.smallest_eigenvalue == pytest.approx(float(eigenvalues.min()), abs=1e-6)


def test_covariance_matrix_remains_psd_even_for_near_duplicate_highly_collinear_assets() -> None:
    """Ledoit-Wolf shrinkage keeps Sigma PSD even for a near-singular raw sample covariance.

    TWIN is ORIGINAL scaled by a near-1 factor plus a tiny amount of its
    own independent noise -- highly, but not perfectly, collinear with
    ORIGINAL. The *unshrunk* sample covariance of such a pair is close to
    singular (smallest eigenvalue near zero); Ledoit-Wolf's shrinkage
    toward a diagonal target is precisely what keeps the *shrunk* result
    safely PSD in this regime.
    """
    rng = np.random.default_rng(99)
    n_observations = 200
    base_returns = rng.normal(loc=0.0004, scale=0.015, size=n_observations)
    twin_returns = base_returns * 1.0003 + rng.normal(loc=0.0, scale=0.0005, size=n_observations)

    dates = pd.date_range("2022-01-03", periods=n_observations + 1, freq="B")
    original_prices = [100.0]
    twin_prices = [100.0]
    for r_orig, r_twin in zip(base_returns, twin_returns, strict=True):
        original_prices.append(original_prices[-1] * (1.0 + r_orig))
        twin_prices.append(twin_prices[-1] * (1.0 + r_twin))
    prices = pd.DataFrame(
        {"ORIGINAL": original_prices, "TWIN": twin_prices}, index=dates
    )

    returns = daily_simple_returns(prices)
    sigma = covariance_matrix(returns)

    eigenvalues = np.linalg.eigvalsh(sigma.as_dataframe().to_numpy())

    assert sigma.is_psd is True
    assert eigenvalues.min() >= -1e-6
    assert np.isfinite(sigma.condition_number)


# --- 12. shrinkage_intensity is a real, accessible float in [0, 1] ---------


def test_shrinkage_intensity_is_a_real_float_in_the_zero_one_range() -> None:
    """AC: "shrinkage intensity exposed" -- a real, accessible `float`, always in [0, 1]."""
    prices = _synthetic_correlated_price_panel()
    returns = daily_simple_returns(prices)

    sigma = covariance_matrix(returns)

    assert isinstance(sigma.shrinkage_intensity, float)
    assert 0.0 <= sigma.shrinkage_intensity <= 1.0


# --- 13. Ticker-labelled access by pair; no positional fallback ------------


def test_covariance_matrix_access_by_ticker_pair_works_via_getitem_and_explicit_method() -> None:
    """`sigma['ALPHA', 'BETA']` and `sigma.covariance('ALPHA', 'BETA')` agree, by ticker pair."""
    prices = _synthetic_correlated_price_panel()
    returns = daily_simple_returns(prices)

    sigma = covariance_matrix(returns)

    via_getitem = sigma["ALPHA", "BETA"]
    via_method = sigma.covariance("ALPHA", "BETA")

    assert isinstance(via_getitem, float)
    assert via_getitem == via_method
    # Sigma['ALPHA', 'ALPHA'] is ALPHA's own annualised variance -- strictly positive.
    assert sigma["ALPHA", "ALPHA"] > 0.0


def test_covariance_matrix_has_no_meaningful_positional_fallback() -> None:
    """`sigma[0]` raises `TypeError`; an unknown ticker raises `KeyError` -- no silent default."""
    prices = _synthetic_correlated_price_panel()
    returns = daily_simple_returns(prices)

    sigma = covariance_matrix(returns)

    with pytest.raises(TypeError):
        _ = sigma[0]  # type: ignore[index]

    with pytest.raises(KeyError):
        _ = sigma["ALPHA", "NOT_A_REAL_TICKER"]


# --- 15. Independent verification of TRADING_DAYS.value annualisation ------


def test_covariance_matrix_values_match_an_independently_fit_ledoit_wolf_times_trading_days() -> (
    None
):
    """A separately-fit `LedoitWolf`, annualised by `TRADING_DAYS.value` in this test, matches.

    This `LedoitWolf` instance is constructed and fit here, independently
    of anything `covariance_matrix()` builds internally -- it exercises the
    same underlying algorithm (per TECH_SPEC.md §1's technology decision,
    trusted as correct) but the multiplication by `TRADING_DAYS.value` is
    this test's own arithmetic, not a call into `covariance_matrix()`.
    Agreement here demonstrates `covariance_matrix()` feeds the joint
    sample in the correct (ticker-sorted) column order and annualises by
    exactly `TRADING_DAYS.value` -- not, e.g., `sqrt(TRADING_DAYS.value)`
    or an unrelated/hardcoded factor.
    """
    prices = _synthetic_correlated_price_panel()
    returns = daily_simple_returns(prices)

    sigma = covariance_matrix(returns)

    ordered_tickers = list(returns.tickers)
    values = returns.as_dataframe()[ordered_tickers].to_numpy(dtype=float)

    reference_estimator = LedoitWolf().fit(values)
    reference_annualised = reference_estimator.covariance_ * TRADING_DAYS_VALUE

    result_frame = sigma.as_dataframe().loc[ordered_tickers, ordered_tickers].to_numpy()

    assert result_frame == pytest.approx(reference_annualised, abs=1e-8, rel=1e-8)
    assert sigma.shrinkage_intensity == pytest.approx(
        float(reference_estimator.shrinkage_), abs=1e-12
    )


# --- 16. NaN handling, empty input, and CovarianceIntegrityError -----------


def test_covariance_matrix_raises_value_error_for_a_nan_in_the_return_panel() -> None:
    """A NaN anywhere in the joint return panel must raise, not silently propagate or get filled."""
    prices = pd.DataFrame(
        {
            "TICKER_A": [100.0, 105.0, 100.0, 110.0, 99.0, 101.0],
            "TICKER_B": [200.0, 220.0, float("nan"), 220.0, 242.0, 250.0],
        },
        index=_dates(6),
    )
    returns = daily_simple_returns(prices)

    with pytest.raises(ValueError):
        covariance_matrix(returns)


def test_covariance_matrix_raises_value_error_for_a_return_set_with_no_tickers() -> None:
    """A `ReturnSet` with no columns at all has no universe to estimate Sigma over."""
    no_ticker_frame = pd.DataFrame(index=_dates(5))
    returns = ReturnSet(no_ticker_frame)

    with pytest.raises(ValueError):
        covariance_matrix(returns)


def test_covariance_matrix_raises_value_error_for_an_empty_return_panel() -> None:
    """A `ReturnSet` with columns but zero rows has no observations to estimate Sigma from."""
    empty_frame = pd.DataFrame({"TICKER_A": [], "TICKER_B": []}, index=pd.DatetimeIndex([]))
    returns = ReturnSet(empty_frame)

    with pytest.raises(ValueError):
        covariance_matrix(returns)


def test_covariance_integrity_error_is_a_typed_value_error_not_a_bare_exception() -> None:
    """`CovarianceIntegrityError` is a typed, specific exception (TECH_SPEC.md §9) -- not bare."""
    assert issubclass(CovarianceIntegrityError, ValueError)
    assert CovarianceIntegrityError is not ValueError
    assert CovarianceIntegrityError is not Exception


# --- repr -------------------------------------------------------------------


def test_covariance_matrix_len_is_the_number_of_ticker_rows() -> None:
    """`len(sigma)` reports the number of rows in the ticker-labelled matrix (== ticker count)."""
    prices = _synthetic_correlated_price_panel()
    returns = daily_simple_returns(prices)

    sigma = covariance_matrix(returns)

    assert len(sigma) == len(_COVARIANCE_TICKERS)


def test_covariance_matrix_repr_names_the_type_tickers_and_diagnostics() -> None:
    """`repr(CovarianceMatrix(...))` surfaces tickers and the key diagnostic values."""
    prices = _synthetic_correlated_price_panel()
    returns = daily_simple_returns(prices)

    sigma = covariance_matrix(returns)
    text = repr(sigma)

    assert "CovarianceMatrix" in text
    assert "ALPHA" in text and "BETA" in text and "GAMMA" in text
    assert "shrinkage_intensity" in text
    assert "is_symmetric=True" in text
    assert "is_psd=True" in text


# ============================================================================
# Ticket 1.6 -- portfolio expected return, volatility, Sharpe (VOL_ANN, SHARPE)
# ============================================================================
#
# AC: "All three match hand-computed references; Sharpe numerator and
# denominator share a basis."
#
# `ExpectedReturns` and `CovarianceMatrix` are built directly from their
# constructors below (rather than via `expected_returns()`/
# `covariance_matrix()`) for a fully controlled, exactly hand-computable
# 3-ticker example -- Ledoit-Wolf shrinkage (ticket 1.5) is not an
# exactly-reproducible-by-hand quantity, so a directly-constructed Sigma is
# the clearer choice for an exact reference here.
#
# Weights: A=0.5, B=0.3, C=0.2. mu: A=0.10, B=0.20, C=0.05. Sigma (symmetric,
# genuinely PSD -- diag[0.04, 0.09, 0.0225], cross terms Sigma_AB=0.01,
# Sigma_BC=0.02, Sigma_AC=0.00):
#
#     Sigma = [[0.04, 0.01, 0.00],
#              [0.01, 0.09, 0.02],
#              [0.00, 0.02, 0.0225]]
#
# Hand-computed (exact `Fraction` arithmetic) references:
#
#     w^T . mu = 0.5*0.10 + 0.3*0.20 + 0.2*0.05 = 0.05 + 0.06 + 0.01 = 0.12
#
#     Sigma . w:
#       row A = 0.04*0.5 + 0.01*0.3 + 0.00*0.2 = 0.023
#       row B = 0.01*0.5 + 0.09*0.3 + 0.02*0.2 = 0.036
#       row C = 0.00*0.5 + 0.02*0.3 + 0.0225*0.2 = 0.0105
#     w^T . Sigma . w = 0.5*0.023 + 0.3*0.036 + 0.2*0.0105
#                     = 0.0115 + 0.0108 + 0.0021 = 0.0244
#     volatility = sqrt(0.0244)
#
#     Sharpe (rf=0.02) = (0.12 - 0.02) / sqrt(0.0244) = 0.10 / sqrt(0.0244)

_PORTFOLIO_METRIC_TICKERS = ("A", "B", "C")


def _reference_weights() -> Weights:
    return Weights.for_universe(
        _PORTFOLIO_METRIC_TICKERS, {"A": 0.5, "B": 0.3, "C": 0.2}
    )


def _reference_mu() -> ExpectedReturns:
    return ExpectedReturns({"A": 0.10, "B": 0.20, "C": 0.05})


def _reference_sigma() -> CovarianceMatrix:
    frame = pd.DataFrame(
        [
            [0.04, 0.01, 0.00],
            [0.01, 0.09, 0.02],
            [0.00, 0.02, 0.0225],
        ],
        index=list(_PORTFOLIO_METRIC_TICKERS),
        columns=list(_PORTFOLIO_METRIC_TICKERS),
    )
    return CovarianceMatrix(
        frame,
        shrinkage_intensity=0.0,
        condition_number=1.0,
        smallest_eigenvalue=0.01,
        is_symmetric=True,
        is_psd=True,
    )


def _exact_reference_wt_mu() -> Fraction:
    w = {"A": Fraction(1, 2), "B": Fraction(3, 10), "C": Fraction(1, 5)}
    mu = {"A": Fraction(1, 10), "B": Fraction(1, 5), "C": Fraction(1, 20)}
    return sum((w[t] * mu[t] for t in _PORTFOLIO_METRIC_TICKERS), start=Fraction(0))


def _exact_reference_wt_sigma_w() -> Fraction:
    w = {"A": Fraction(1, 2), "B": Fraction(3, 10), "C": Fraction(1, 5)}
    sigma = {
        ("A", "A"): Fraction(1, 25),
        ("A", "B"): Fraction(1, 100),
        ("A", "C"): Fraction(0),
        ("B", "A"): Fraction(1, 100),
        ("B", "B"): Fraction(9, 100),
        ("B", "C"): Fraction(1, 50),
        ("C", "A"): Fraction(0),
        ("C", "B"): Fraction(1, 50),
        ("C", "C"): Fraction(9, 400),
    }
    total = Fraction(0)
    for ti in _PORTFOLIO_METRIC_TICKERS:
        for tj in _PORTFOLIO_METRIC_TICKERS:
            total += w[ti] * sigma[ti, tj] * w[tj]
    return total


# --- 17. Hand-computed references (AC: "All three match hand-computed references") --


def test_portfolio_expected_return_matches_a_hand_computed_reference() -> None:
    """w^T . mu, derived independently via exact `Fraction` arithmetic, matches to 1e-12."""
    exact_wt_mu = _exact_reference_wt_mu()
    assert exact_wt_mu == Fraction(3, 25)  # == 0.12, sanity-check the hand derivation
    reference_value = float(exact_wt_mu)

    result = portfolio_expected_return(_reference_weights(), _reference_mu())

    assert isinstance(result, PortfolioExpectedReturn)
    assert result.value == pytest.approx(reference_value, abs=1e-12)
    assert result.value == pytest.approx(0.12, abs=1e-12)


def test_portfolio_volatility_matches_a_hand_computed_reference() -> None:
    """sqrt(w^T . Sigma . w), derived independently via exact `Fraction` arithmetic, matches."""
    exact_variance = _exact_reference_wt_sigma_w()
    assert exact_variance == Fraction(61, 2500)  # == 0.0244, sanity-check the derivation
    reference_volatility = math.sqrt(float(exact_variance))

    result = portfolio_volatility(_reference_weights(), _reference_sigma())

    assert isinstance(result, PortfolioVolatility)
    assert result.value == pytest.approx(reference_volatility, abs=1e-12)
    assert result.value == pytest.approx(math.sqrt(0.0244), abs=1e-12)


def test_sharpe_ratio_matches_a_hand_computed_reference() -> None:
    """(w^T.mu - rf) / sqrt(w^T.Sigma.w), independently combined in the test, matches."""
    risk_free_rate = 0.02
    reference_numerator = float(_exact_reference_wt_mu()) - risk_free_rate
    reference_denominator = math.sqrt(float(_exact_reference_wt_sigma_w()))
    reference_sharpe = reference_numerator / reference_denominator

    expected_return = portfolio_expected_return(_reference_weights(), _reference_mu())
    volatility = portfolio_volatility(_reference_weights(), _reference_sigma())
    result = sharpe_ratio(expected_return, volatility, risk_free_rate)

    assert isinstance(result, PortfolioSharpeRatio)
    assert result.value == pytest.approx(reference_sharpe, abs=1e-12)
    assert result.risk_free_rate == risk_free_rate


# --- 18. Ticker-label mismatch raises UniverseMismatch ----------------------


def test_portfolio_expected_return_raises_universe_mismatch_for_mismatched_weight_mu_tickers() -> (
    None
):
    """`weights.tickers` != `mu.tickers` raises `UniverseMismatch`, not a silent partial sum."""
    weights = Weights.for_universe(["A", "B"], {"A": 0.5, "B": 0.5})
    mismatched_mu = ExpectedReturns({"A": 0.10, "C": 0.05})

    with pytest.raises(UniverseMismatch):
        portfolio_expected_return(weights, mismatched_mu)


def test_portfolio_volatility_raises_universe_mismatch_when_weights_and_sigma_tickers_differ() -> (
    None
):
    """`weights.tickers` != `sigma.tickers` raises `UniverseMismatch`, not a silent partial sum."""
    weights = Weights.for_universe(["A", "B"], {"A": 0.5, "B": 0.5})
    frame = pd.DataFrame(
        [[0.04, 0.01], [0.01, 0.09]], index=["A", "C"], columns=["A", "C"]
    )
    mismatched_sigma = CovarianceMatrix(
        frame,
        shrinkage_intensity=0.0,
        condition_number=1.0,
        smallest_eigenvalue=0.03,
        is_symmetric=True,
        is_psd=True,
    )

    with pytest.raises(UniverseMismatch):
        portfolio_volatility(weights, mismatched_sigma)


# --- 19. Sharpe numerator/denominator genuinely share a basis ---------------


def test_sharpe_ratio_signature_takes_only_precomputed_scalars_never_weights_mu_or_sigma() -> (
    None
):
    """Structural guarantee: `sharpe_ratio` cannot recompute mu/Sigma from anything -- it has
    no `weights`/`mu`/`sigma` parameter at all, only the two already-computed scalar
    results and a risk-free rate, so a numerator and denominator built from mismatched
    bases can never be silently combined internally.
    """
    parameter_names = tuple(inspect.signature(sharpe_ratio).parameters.keys())

    assert parameter_names == ("expected_return", "volatility", "risk_free_rate")
    assert "weights" not in parameter_names
    assert "mu" not in parameter_names
    assert "sigma" not in parameter_names


def test_sharpe_ratio_combines_exactly_the_two_arguments_passed_never_a_stored_value() -> None:
    """A deliberately different `volatility` argument changes the result exactly as the plain
    formula predicts -- demonstrating `sharpe_ratio` has no independent access to Sigma/mu
    that could silently disagree with what was actually passed in, i.e. the "shared basis"
    guarantee is enforced by the values genuinely flowing through the function, not merely
    documented.
    """
    risk_free_rate = 0.02
    expected_return = portfolio_expected_return(_reference_weights(), _reference_mu())
    genuine_volatility = portfolio_volatility(_reference_weights(), _reference_sigma())

    genuine_sharpe = sharpe_ratio(expected_return, genuine_volatility, risk_free_rate)
    assert genuine_sharpe.value == pytest.approx(
        (expected_return.value - risk_free_rate) / genuine_volatility.value, abs=1e-12
    )

    # A volatility value unrelated to `_reference_sigma()`. If `sharpe_ratio` secretly
    # recomputed volatility from some stored/global Sigma rather than using this
    # argument, the result below would still equal `genuine_sharpe` -- it must not.
    unrelated_volatility = PortfolioVolatility(value=0.5)
    result_with_unrelated_volatility = sharpe_ratio(
        expected_return, unrelated_volatility, risk_free_rate
    )

    assert result_with_unrelated_volatility.value == pytest.approx(
        (expected_return.value - risk_free_rate) / 0.5, abs=1e-12
    )
    assert result_with_unrelated_volatility.value != pytest.approx(
        genuine_sharpe.value, rel=1e-6
    )


# --- 20. Non-finite / zero-volatility guards ---------------------------------


def test_portfolio_expected_return_raises_portfolio_metric_error_for_a_nan_mu_entry() -> None:
    """A NaN entry in mu must raise, not silently propagate into a NaN "expected return"."""
    weights = Weights.for_universe(["A", "B"], {"A": 0.5, "B": 0.5})
    mu = ExpectedReturns({"A": 0.10, "B": float("nan")})

    with pytest.raises(PortfolioMetricError):
        portfolio_expected_return(weights, mu)


def test_portfolio_volatility_raises_portfolio_metric_error_for_a_zero_variance_portfolio() -> (
    None
):
    """A genuinely zero-variance Sigma (all zero entries) yields zero volatility -- must raise.

    TECH_SPEC.md §4 STAGE 4 FAILURE CONDITION: "portfolio volatility is zero or
    non-finite."
    """
    weights = Weights.for_universe(["A", "B"], {"A": 0.5, "B": 0.5})
    zero_frame = pd.DataFrame(
        [[0.0, 0.0], [0.0, 0.0]], index=["A", "B"], columns=["A", "B"]
    )
    zero_sigma = CovarianceMatrix(
        zero_frame,
        shrinkage_intensity=0.0,
        condition_number=1.0,
        smallest_eigenvalue=0.0,
        is_symmetric=True,
        is_psd=True,
    )

    with pytest.raises(PortfolioMetricError):
        portfolio_volatility(weights, zero_sigma)


def test_portfolio_volatility_raises_portfolio_metric_error_for_a_nan_sigma_entry() -> None:
    """A NaN entry in Sigma must raise, not silently propagate into a NaN volatility."""
    weights = Weights.for_universe(["A", "B"], {"A": 0.5, "B": 0.5})
    nan_frame = pd.DataFrame(
        [[0.04, float("nan")], [float("nan"), 0.09]], index=["A", "B"], columns=["A", "B"]
    )
    nan_sigma = CovarianceMatrix(
        nan_frame,
        shrinkage_intensity=0.0,
        condition_number=1.0,
        smallest_eigenvalue=0.0,
        is_symmetric=True,
        is_psd=True,
    )

    with pytest.raises(PortfolioMetricError):
        portfolio_volatility(weights, nan_sigma)


def test_sharpe_ratio_raises_portfolio_metric_error_for_a_zero_volatility_argument() -> None:
    """A directly-constructed zero-volatility `PortfolioVolatility` must raise, not divide by zero.

    Defends the same STAGE 4 FAILURE CONDITION at the point `sharpe_ratio` itself
    computes, independent of whether `portfolio_volatility()` was the source of the
    (here, deliberately bypassed) guard.
    """
    expected_return = portfolio_expected_return(_reference_weights(), _reference_mu())
    zero_volatility = PortfolioVolatility(value=0.0)

    with pytest.raises(PortfolioMetricError):
        sharpe_ratio(expected_return, zero_volatility, 0.02)


def test_sharpe_ratio_raises_portfolio_metric_error_for_a_non_finite_risk_free_rate() -> None:
    """A non-finite `risk_free_rate` must raise -- "any metric non-finite" (STAGE 4)."""
    expected_return = portfolio_expected_return(_reference_weights(), _reference_mu())
    volatility = portfolio_volatility(_reference_weights(), _reference_sigma())

    with pytest.raises(PortfolioMetricError):
        sharpe_ratio(expected_return, volatility, float("nan"))


def test_portfolio_metric_error_is_a_typed_value_error_not_a_bare_exception() -> None:
    """`PortfolioMetricError` is a typed, specific exception (TECH_SPEC.md §9) -- not bare."""
    assert issubclass(PortfolioMetricError, ValueError)
    assert PortfolioMetricError is not ValueError
    assert PortfolioMetricError is not Exception
    assert PortfolioMetricError is not UniverseMismatch


# --- 21. VOL_ANN / SHARPE referenced by identity, not restated --------------


def test_vol_ann_and_sharpe_are_the_same_objects_as_in_conventions_module() -> None:
    """analytics.py imports VOL_ANN/SHARPE by identity, not by restating them."""
    assert VOL_ANN is conventions.VOL_ANN
    assert SHARPE is conventions.SHARPE


def test_portfolio_volatility_records_the_vol_ann_convention_by_identity() -> None:
    """`PortfolioVolatility.convention` is the actual `VOL_ANN` object, not a copy/restatement."""
    assert PortfolioVolatility.convention is conventions.VOL_ANN


def test_portfolio_sharpe_ratio_records_the_sharpe_convention_by_identity() -> None:
    """`PortfolioSharpeRatio.convention` is the actual `SHARPE` object, not a copy/restatement."""
    assert PortfolioSharpeRatio.convention is conventions.SHARPE


def test_portfolio_expected_return_records_the_ret_arith_ann_convention_by_identity() -> None:
    """`PortfolioExpectedReturn.convention` is the actual `RET_ARITH_ANN` object (TECH_SPEC.md §2:
    portfolio expected return is w^T.mu using RET_ARITH_ANN's mu)."""
    assert PortfolioExpectedReturn.convention is conventions.RET_ARITH_ANN


# ============================================================================
# Ticket 1.7 -- Risk contribution: marginal and component
# ============================================================================
#
# AC-5 (MVP_SPEC.md): "Risk contributions sum to total portfolio volatility
# within tolerance | Internal-consistency test."
#
# Reuses the exact same 3-ticker hand-computable example ticket 1.6's
# section above already establishes (weights A=0.5/B=0.3/C=0.2; mu; Sigma),
# via the same `_reference_weights()`/`_reference_mu()`/`_reference_sigma()`
# helpers -- Sigma . w was already hand-derived there (rows 0.023, 0.036,
# 0.0105) and w^T . Sigma . w = 0.0244 (Fraction(61, 2500)), so volatility
# = sqrt(0.0244).
#
# MCR = (Sigma . w) / sigma, so:
#     MCR_A = 0.023 / sigma,  MCR_B = 0.036 / sigma,  MCR_C = 0.0105 / sigma
# component_i = w_i . MCR_i, so:
#     component_A = 0.5 . 0.023 / sigma = 0.0115 / sigma
#     component_B = 0.3 . 0.036 / sigma = 0.0108 / sigma
#     component_C = 0.2 . 0.0105 / sigma = 0.0021 / sigma
# sum(component) = (0.0115 + 0.0108 + 0.0021) / sigma = 0.0244 / sigma
#                = sigma^2 / sigma = sigma  (Euler's theorem, see
#                analytics.py's ticket 1.7 section docstring)
#
# 22. Hand-computed MCR / component vectors (via exact `Fraction`
#     arithmetic for the Sigma.w numerators, matching ticket 1.6's own
#     exact `w^T.Sigma.w`) match to 1e-9, and their sum matches the
#     hand-computed sigma.
# 23. Ticker-label mismatch raises `UniverseMismatch` for both functions.
# 24. The reconciliation check genuinely fires: an artificially
#     inconsistent `MarginalRiskContribution` (constructed directly, the
#     way ticket 1.5/1.6 constructed `CovarianceMatrix`/`ExpectedReturns`
#     directly for control) whose weighted sum does not equal the paired
#     `PortfolioVolatility` raises `RiskContributionReconciliationError`.
# 25. Genuinely ticker-labelled, never positional.
# 26. Defensive non-finite/zero-volatility guards; exception-type checks.


def _exact_reference_sigma_w() -> dict[str, Fraction]:
    """Sigma . w for the ticket 1.6 reference example, as exact `Fraction`s per ticker.

    Independently re-derived here (not reused from any implementation
    call) from the same exact Sigma/w fractions `_exact_reference_wt_sigma_w`
    (ticket 1.6 section) already uses internally.
    """
    w = {"A": Fraction(1, 2), "B": Fraction(3, 10), "C": Fraction(1, 5)}
    sigma = {
        ("A", "A"): Fraction(1, 25),
        ("A", "B"): Fraction(1, 100),
        ("A", "C"): Fraction(0),
        ("B", "A"): Fraction(1, 100),
        ("B", "B"): Fraction(9, 100),
        ("B", "C"): Fraction(1, 50),
        ("C", "A"): Fraction(0),
        ("C", "B"): Fraction(1, 50),
        ("C", "C"): Fraction(9, 400),
    }
    return {
        ti: sum((sigma[ti, tj] * w[tj] for tj in _PORTFOLIO_METRIC_TICKERS), start=Fraction(0))
        for ti in _PORTFOLIO_METRIC_TICKERS
    }


# --- 22. Hand-computed MCR / component vectors, and their sum -------------


def test_marginal_and_component_risk_contribution_match_a_hand_computed_reference() -> None:
    """AC-5: hand-computed MCR/component vectors match; their sum matches hand-computed sigma."""
    exact_sigma_w = _exact_reference_sigma_w()
    assert exact_sigma_w["A"] == Fraction(23, 1000)  # == 0.023, sanity-check
    assert exact_sigma_w["B"] == Fraction(36, 1000)  # == 0.036, sanity-check
    assert exact_sigma_w["C"] == Fraction(21, 2000)  # == 0.0105, sanity-check

    exact_variance = _exact_reference_wt_sigma_w()
    reference_volatility = math.sqrt(float(exact_variance))
    reference_mcr = {
        ticker: float(value) / reference_volatility for ticker, value in exact_sigma_w.items()
    }
    reference_weights = {"A": 0.5, "B": 0.3, "C": 0.2}
    reference_component = {
        ticker: reference_weights[ticker] * reference_mcr[ticker]
        for ticker in _PORTFOLIO_METRIC_TICKERS
    }

    weights = _reference_weights()
    sigma = _reference_sigma()
    volatility = portfolio_volatility(weights, sigma)

    mcr = marginal_risk_contribution(weights, sigma, volatility)
    component = component_risk_contribution(weights, mcr, volatility)

    assert isinstance(mcr, MarginalRiskContribution)
    assert isinstance(component, ComponentRiskContribution)
    for ticker in _PORTFOLIO_METRIC_TICKERS:
        assert mcr[ticker] == pytest.approx(reference_mcr[ticker], abs=1e-9)
        assert component[ticker] == pytest.approx(reference_component[ticker], abs=1e-9)

    assert sum(component.values()) == pytest.approx(reference_volatility, abs=1e-9)
    assert sum(component.values()) == pytest.approx(volatility.value, abs=1e-9)


def test_component_risk_contribution_sums_to_total_volatility_within_1e_9() -> None:
    """AC-5's literal wording: "Component contributions sum to total volatility within 1e-9"."""
    weights = _reference_weights()
    sigma = _reference_sigma()
    volatility = portfolio_volatility(weights, sigma)

    mcr = marginal_risk_contribution(weights, sigma, volatility)
    component = component_risk_contribution(weights, mcr, volatility)

    assert abs(sum(component.values()) - volatility.value) <= 1e-9


# --- 23. Ticker-label mismatch raises UniverseMismatch ----------------------


def test_marginal_risk_contribution_raises_universe_mismatch_for_mismatched_weight_sigma() -> None:
    """`weights.tickers` != `sigma.tickers` raises `UniverseMismatch`, not a silent result."""
    weights = Weights.for_universe(["A", "B"], {"A": 0.5, "B": 0.5})
    frame = pd.DataFrame([[0.04, 0.01], [0.01, 0.09]], index=["A", "C"], columns=["A", "C"])
    mismatched_sigma = CovarianceMatrix(
        frame,
        shrinkage_intensity=0.0,
        condition_number=1.0,
        smallest_eigenvalue=0.03,
        is_symmetric=True,
        is_psd=True,
    )
    volatility = PortfolioVolatility(value=0.2)

    with pytest.raises(UniverseMismatch):
        marginal_risk_contribution(weights, mismatched_sigma, volatility)


def test_component_risk_contribution_raises_universe_mismatch_for_mismatched_weight_marginal() -> (
    None
):
    """`weights.tickers` != `marginal.tickers` raises `UniverseMismatch`, not a silent sum."""
    weights = Weights.for_universe(["A", "B"], {"A": 0.5, "B": 0.5})
    mismatched_marginal = MarginalRiskContribution({"A": 0.1, "C": 0.2})
    volatility = PortfolioVolatility(value=0.2)

    with pytest.raises(UniverseMismatch):
        component_risk_contribution(weights, mismatched_marginal, volatility)


# --- 24. The reconciliation check genuinely fires ---------------------------


def test_component_risk_contribution_raises_reconciliation_error_for_an_inconsistent_scenario() -> (
    None
):
    """A deliberately inconsistent MCR/volatility pair -- constructed directly, the way ticket
    1.5/1.6 constructed `CovarianceMatrix`/`ExpectedReturns` directly for control -- makes the
    reconciliation check genuinely fire, proving it is a real, exercised guard and not merely
    true-by-construction-and-never-tested.

    Weights A=0.5, B=0.5; a directly-constructed `MarginalRiskContribution` of
    A=1.0, B=1.0 gives sum(w_i . MCR_i) = 0.5*1.0 + 0.5*1.0 = 1.0. Pairing
    this with a `PortfolioVolatility` of 5.0 (unrelated to how this MCR
    would actually have been derived) makes the reconciliation identity
    fail by 4.0 -- far outside the 1e-9 tolerance.
    """
    weights = Weights.for_universe(["A", "B"], {"A": 0.5, "B": 0.5})
    inconsistent_marginal = MarginalRiskContribution({"A": 1.0, "B": 1.0})
    inconsistent_volatility = PortfolioVolatility(value=5.0)

    with pytest.raises(RiskContributionReconciliationError):
        component_risk_contribution(weights, inconsistent_marginal, inconsistent_volatility)


def test_component_risk_contribution_does_not_raise_when_consistent_within_tolerance() -> None:
    """A genuinely consistent MCR/volatility pair (derived via the real functions) does not raise.

    Directly complements the prior test: the reconciliation guard fires
    for a genuinely inconsistent pair and does *not* fire for a genuine
    (self-consistent) one -- ruling out a guard that is either a no-op or
    one that raises unconditionally.
    """
    weights = _reference_weights()
    sigma = _reference_sigma()
    volatility = portfolio_volatility(weights, sigma)
    mcr = marginal_risk_contribution(weights, sigma, volatility)

    result = component_risk_contribution(weights, mcr, volatility)

    assert isinstance(result, ComponentRiskContribution)


def test_risk_contribution_reconciliation_error_is_a_typed_value_error_not_a_bare_exception() -> (
    None
):
    """`RiskContributionReconciliationError` is a typed, specific exception (TECH_SPEC.md §9)."""
    assert issubclass(RiskContributionReconciliationError, ValueError)
    assert RiskContributionReconciliationError is not ValueError
    assert RiskContributionReconciliationError is not Exception
    assert RiskContributionReconciliationError is not PortfolioMetricError
    assert RiskContributionReconciliationError is not UniverseMismatch


# --- 25. Genuinely ticker-labelled, never positional -------------------------


def test_marginal_and_component_risk_contribution_are_looked_up_by_ticker_string() -> None:
    """`mcr['A']`/`component['A']` return A's own values, addressed only by ticker."""
    weights = _reference_weights()
    sigma = _reference_sigma()
    volatility = portfolio_volatility(weights, sigma)
    mcr = marginal_risk_contribution(weights, sigma, volatility)
    component = component_risk_contribution(weights, mcr, volatility)

    assert mcr.tickers == ("A", "B", "C")
    assert component.tickers == ("A", "B", "C")
    assert component["A"] == pytest.approx(weights["A"] * mcr["A"], abs=1e-12)


def test_marginal_and_component_risk_contribution_have_no_positional_index_behaviour() -> None:
    """`mcr[0]`/`component[0]` raise `KeyError`, mirroring `Weights`/`Holdings`/`ExpectedReturns`
    (`domain/portfolio.py`)."""
    weights = _reference_weights()
    sigma = _reference_sigma()
    volatility = portfolio_volatility(weights, sigma)
    mcr = marginal_risk_contribution(weights, sigma, volatility)
    component = component_risk_contribution(weights, mcr, volatility)

    with pytest.raises(KeyError):
        _ = mcr[0]  # type: ignore[index]
    with pytest.raises(KeyError):
        _ = component[0]  # type: ignore[index]


# --- 26. Defensive non-finite / zero-volatility guards ----------------------


def test_marginal_risk_contribution_raises_portfolio_metric_error_for_zero_volatility() -> None:
    """A directly-constructed zero-volatility `PortfolioVolatility` must raise, not divide by
    zero."""
    weights = _reference_weights()
    sigma = _reference_sigma()
    zero_volatility = PortfolioVolatility(value=0.0)

    with pytest.raises(PortfolioMetricError):
        marginal_risk_contribution(weights, sigma, zero_volatility)


def test_marginal_risk_contribution_raises_portfolio_metric_error_for_a_nan_sigma_entry() -> None:
    """A NaN entry in Sigma must raise, not silently propagate into a NaN MCR."""
    weights = Weights.for_universe(["A", "B"], {"A": 0.5, "B": 0.5})
    nan_frame = pd.DataFrame(
        [[0.04, float("nan")], [float("nan"), 0.09]], index=["A", "B"], columns=["A", "B"]
    )
    nan_sigma = CovarianceMatrix(
        nan_frame,
        shrinkage_intensity=0.0,
        condition_number=1.0,
        smallest_eigenvalue=0.0,
        is_symmetric=True,
        is_psd=True,
    )
    volatility = PortfolioVolatility(value=0.2)

    with pytest.raises(PortfolioMetricError):
        marginal_risk_contribution(weights, nan_sigma, volatility)


# ============================================================================
# Ticket 1.8 -- Concentration: HHI and effective N
# ============================================================================
#
# AC: "Matches a hand-computed example; equal-weight N assets -> effective
# N = N."
#
# 27. Hand-computed example (unequal weights): HHI/effective_N derived
#     independently via exact `Fraction` arithmetic, matched to 1e-12 --
#     this is the literal acceptance criterion's first clause, and reuses
#     `_reference_weights()` (A=0.5, B=0.3, C=0.2) already established in
#     ticket 1.6/1.7's section, giving an exact `Fraction` reference for
#     free rather than inventing a new example.
# 28. Equal-weight N assets -> effective N = N, exactly (not merely
#     approximately) -- the literal acceptance criterion's second clause --
#     demonstrated for two distinct N values (4 and 16), each a power of
#     two so that `1/N` is exactly representable in binary floating point
#     and the arithmetic genuinely produces an exact result, not one that
#     merely happens to round to the right answer.
# 29. `ConcentrationMetrics` result type: correct field values, repr,
#     ticker-label independence (no `.convention` attribute -- concentration
#     has no TECH_SPEC.md §2 register entry).
# 30. Failure conditions: empty `Weights`, a NaN weight entry, and a
#     directly-constructed zero-HHI scenario (via a single zero weight)
#     each raise `PortfolioMetricError`.


def test_concentration_metrics_matches_a_hand_computed_example_of_unequal_weights() -> None:
    """AC clause 1: "Matches a hand-computed example" -- unequal weights A=0.5/B=0.3/C=0.2.

    HHI = Sum_i w_i^2, derived independently via exact `Fraction`
    arithmetic (no dependency on the implementation under test):

        HHI = (1/2)^2 + (3/10)^2 + (1/5)^2 = 1/4 + 9/100 + 1/25
            = 25/100 + 9/100 + 4/100 = 38/100 = 19/50 = 0.38

        effective_N = 1/HHI = 50/19
    """
    w_a = Fraction(1, 2)
    w_b = Fraction(3, 10)
    w_c = Fraction(1, 5)
    exact_hhi = w_a * w_a + w_b * w_b + w_c * w_c

    assert exact_hhi == Fraction(19, 50)  # == 0.38, sanity-check the hand derivation
    reference_hhi = float(exact_hhi)
    exact_effective_n = 1 / exact_hhi
    assert exact_effective_n == Fraction(50, 19)
    reference_effective_n = float(exact_effective_n)

    result = concentration_metrics(_reference_weights())

    assert isinstance(result, ConcentrationMetrics)
    assert result.hhi == pytest.approx(reference_hhi, abs=1e-12)
    assert result.hhi == pytest.approx(0.38, abs=1e-12)
    assert result.effective_n == pytest.approx(reference_effective_n, abs=1e-12)


def test_concentration_metrics_equal_weight_n_assets_gives_effective_n_equal_to_n() -> None:
    """AC clause 2: "equal-weight N assets -> effective N = N", checked exactly for N=4.

    N=4 equal weights of 0.25 each: HHI = 4 * (1/4)^2 = 4/16 = 1/4 = 0.25;
    effective_N = 1/0.25 = 4.0. 0.25 is a power of two (2^-2), exactly
    representable in binary floating point, so this holds by exact
    equality, not merely `pytest.approx`.
    """
    n = 4
    tickers = [f"T{i}" for i in range(n)]
    weights = Weights.for_universe(tickers, {ticker: 1.0 / n for ticker in tickers})

    result = concentration_metrics(weights)

    assert result.hhi == 0.25
    assert result.effective_n == 4.0
    assert result.effective_n == float(n)


def test_concentration_metrics_equal_weight_n_assets_gives_effective_n_equal_n_second_n() -> (
    None
):
    """The exact equal-weight identity holds for a second N (16), not merely N=4's coincidence.

    N=16 equal weights of 0.0625 each: HHI = 16 * (1/16)^2 = 16/256 =
    1/16 = 0.0625; effective_N = 1/0.0625 = 16.0. 0.0625 is a power of
    two (2^-4), again exactly representable, so equality is exact.
    """
    n = 16
    tickers = [f"T{i}" for i in range(n)]
    weights = Weights.for_universe(tickers, {ticker: 1.0 / n for ticker in tickers})

    result = concentration_metrics(weights)

    assert result.hhi == 0.0625
    assert result.effective_n == 16.0
    assert result.effective_n == float(n)


def test_concentration_metrics_single_asset_portfolio_has_hhi_one_and_effective_n_one() -> None:
    """A single-holding portfolio is the maximally concentrated N=1 case: HHI=1, effective_N=1.

    A degenerate but valid instance of the same equal-weight identity
    (N=1): HHI = 1^2 = 1 (exact), effective_N = 1/1 = 1 (exact).
    """
    weights = Weights.for_universe(["SOLO"], {"SOLO": 1.0})

    result = concentration_metrics(weights)

    assert result.hhi == 1.0
    assert result.effective_n == 1.0


# --- 29. Result type: field values, repr, no positional/convention leakage --


def test_concentration_metrics_repr_names_the_hhi_and_effective_n_values() -> None:
    """`repr(ConcentrationMetrics(...))` surfaces both computed values, aiding debugging."""
    result = ConcentrationMetrics(hhi=0.38, effective_n=50 / 19)

    text = repr(result)

    assert "ConcentrationMetrics" in text
    assert "hhi=0.38" in text
    assert "effective_n=" in text


def test_concentration_metrics_has_no_convention_attribute() -> None:
    """`ConcentrationMetrics` carries no `.convention` -- no TECH_SPEC.md §2 register entry exists.

    Mirrors `MarginalRiskContribution`/`ComponentRiskContribution` (ticket
    1.7), which likewise have no `.convention` for the same documented
    reason -- see this module's ticket 1.8 section docstring.
    """
    result = concentration_metrics(_reference_weights())

    assert not hasattr(result, "convention")


# --- 30. Failure conditions --------------------------------------------------


def test_concentration_metrics_raises_portfolio_metric_error_for_an_empty_weights() -> None:
    """A `Weights` with no tickers has an undefined HHI/effective N (empty sum, then 1/0)."""
    empty_weights = Weights({})

    with pytest.raises(PortfolioMetricError):
        concentration_metrics(empty_weights)


def test_concentration_metrics_raises_portfolio_metric_error_for_a_nan_weight_entry() -> None:
    """A NaN weight entry must raise, not silently propagate into a NaN HHI/effective N."""
    nan_weights = Weights({"A": 0.5, "B": float("nan")})

    with pytest.raises(PortfolioMetricError):
        concentration_metrics(nan_weights)


def test_concentration_metrics_raises_portfolio_metric_error_for_all_zero_weights() -> None:
    """All-zero weights give HHI=0, for which effective N (1/HHI) is undefined."""
    zero_weights = Weights({"A": 0.0, "B": 0.0})

    with pytest.raises(PortfolioMetricError):
        concentration_metrics(zero_weights)
