"""BUILD_BACKLOG.md ticket 1.9 -- the curated financial-correctness suite.

**This is the Phase 1 gate.** BUILD_BACKLOG.md, immediately after the
Phase 1 ticket table: "Do not proceed past Phase 1 until 1.9 is green.
Everything downstream inherits these numbers. V1's defining defect was
an elaborate interface built on top of arithmetic that was never
checked."

TECH_SPEC.md §7 Testing strategy: "The suite is a deliverable, not
scaffolding. Test names are read by reviewers; they are written as
sentences." This module is that deliverable for Phase 1's financial
core: one legible, reviewer-facing home for the hand-computed-reference
assertions that make `domain/analytics.py` defensible, each as its own
sentence-named test, each with its own worked reference value shown in
its docstring.

This file is deliberately **not** a re-export or thin wrapper around
`test_analytics.py` -- every test below is a fresh, self-contained
worked example against the real domain functions, independent of the
fixtures `test_analytics.py` already uses. It is the curated summary,
not a replacement for the exhaustive coverage, which stays exactly as
it is:

  - the implementation under test lives in
    `portfolio_decision_engine/domain/analytics.py` (tickets 1.3-1.8);
  - the exhaustive, ticket-by-ticket test coverage (edge cases, error
    paths, type/identity checks, ~1750 lines) lives in
    `portfolio_decision_engine/tests/test_analytics.py`.

MVP_SPEC.md AC-4: "Portfolio expected return, volatility and Sharpe
match hand-computed references | Unit tests." The six categories below
cover AC-4 directly (see the test explicitly named for it) plus every
other piece of Phase 1's financial core that AC-4's underlying tickets
(1.3-1.8) built along the way:

  1. Expected return mu per `RET_ARITH_ANN` (ticket 1.3).
  2. `RET_CAGR_REALIZED` -- correctness against a hand-computed example,
     AND (the single most important assertion in this suite) the
     regression pin proving it differs from V1's naive
     `Sum_i w_i . CAGR_i` (ticket 1.4).
  3. Sigma per `COV_LW_ANN`: symmetric and PSD (ticket 1.5).
  4. Portfolio expected return, volatility and Sharpe against a
     hand-computed reference -- the literal text of AC-4 (ticket 1.6).
  5. Risk contributions sum to total volatility within 1e-9 -- AC-5
     (ticket 1.7).
  6. Concentration: HHI and effective N (ticket 1.8).

Turnover (`TURNOVER_ONE_WAY`, TECH_SPEC.md §7's "turnover matches a
worked example") is ticket 4.9's scope, not this ticket's -- Phase 1
never built a turnover function to test.
"""

from __future__ import annotations

import math
from fractions import Fraction

import numpy as np
import pandas as pd
import pytest

from portfolio_decision_engine.domain.analytics import (
    TRADING_DAYS,
    ComponentRiskContribution,
    ConcentrationMetrics,
    CovarianceMatrix,
    ExpectedReturns,
    MarginalRiskContribution,
    PortfolioExpectedReturn,
    PortfolioSharpeRatio,
    PortfolioVolatility,
    RealizedCAGR,
    ReturnSet,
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
from portfolio_decision_engine.domain.portfolio import Weights

# TRADING_DAYS.value is typed `int | float | None` in conventions.py (`None`
# is valid for conventions that are formulas rather than a single number);
# for TRADING_DAYS specifically it is always the real usable int 252. This
# local, type-narrowed constant lets the hand-computed reference derivations
# below multiply a `Fraction` by it directly, while still deriving from
# `TRADING_DAYS.value` itself (identity reference, not a restated literal).
assert TRADING_DAYS.value is not None
TRADING_DAYS_VALUE: int = int(TRADING_DAYS.value)


def _dates(n: int) -> pd.DatetimeIndex:
    return pd.date_range("2024-02-01", periods=n, freq="D")


def _quarterly_dates() -> pd.DatetimeIndex:
    return pd.to_datetime(["2023-01-01", "2023-04-01", "2023-07-01", "2023-10-01", "2024-01-01"])


# ============================================================================
# 1. Expected return mu per RET_ARITH_ANN (ticket 1.3)
# ============================================================================


def test_expected_return_matches_a_hand_computed_reference_per_ret_arith_ann() -> None:
    """mu = mean(daily simple returns) x TRADING_DAYS.value, matched to 1e-10.

    Five OMEGA closing prices (date0..date4): 200, 220, 209, 220, 198.
    Daily simple returns r_t = (p_t - p_{t-1}) / p_{t-1}, as exact
    fractions:

        r1 = (220-200)/200 =  20/200 =  1/10
        r2 = (209-220)/220 = -11/220 = -1/20
        r3 = (220-209)/209 =  11/209 =  1/19
        r4 = (198-220)/220 = -22/220 = -1/10

    Sum  = 1/10 - 1/20 + 1/19 - 1/10 = -1/20 + 1/19 = (-19+20)/380 = 1/380
    Mean = (1/380) / 4 = 1/1520
    mu   = mean x TRADING_DAYS.value = 252/1520 = 63/380 (~0.16578947368421)

    This derivation uses `Fraction` (exact rational arithmetic) -- a
    calculation path with no dependency on the DataFrame-based
    implementation under test -- so implementation and reference agree
    only if the implementation's arithmetic is genuinely correct, not
    merely self-consistent.
    """
    prices = pd.DataFrame({"OMEGA": [200.0, 220.0, 209.0, 220.0, 198.0]}, index=_dates(5))

    r1 = Fraction(220 - 200, 200)
    r2 = Fraction(209 - 220, 220)
    r3 = Fraction(220 - 209, 209)
    r4 = Fraction(198 - 220, 220)
    exact_mean = (r1 + r2 + r3 + r4) / 4
    exact_mu = exact_mean * TRADING_DAYS_VALUE

    assert exact_mu == Fraction(63, 380)  # sanity-check the hand derivation itself
    reference_mu = float(exact_mu)

    returns = daily_simple_returns(prices)
    result = expected_returns(returns)

    assert isinstance(result, ExpectedReturns)
    assert result["OMEGA"] == pytest.approx(reference_mu, abs=1e-10)


# ============================================================================
# 2. RET_CAGR_REALIZED: correctness, and the V1-regression pin (ticket 1.4)
# ============================================================================


def test_realized_cagr_of_a_daily_rebalanced_portfolio_matches_a_hand_computed_reference() -> None:
    """RET_CAGR_REALIZED: compounded daily-rebalanced portfolio return, annualised by calendar span.

    Two tickers, each moving at an exact constant rate every period:

        FUND_P: +6% every period -> prices 100, 106, 112.36, 119.1016, 126.247696
        FUND_Q: -4% every period -> prices 100, 96, 92.16, 88.4736, 84.934656

    Weights 0.5/0.5. Under daily rebalancing to fixed target weights,
    each period's portfolio return is exactly the simple weighted sum
    of the constituent returns (no drift term):

        r_portfolio = 0.5 x 0.06 + 0.5 x (-0.04) = 0.03 - 0.02 = 1/100

    Constant every period, so the cumulative growth factor over 4
    periods, as an exact `Fraction`:

        growth = (1 + 1/100)^4 = (101/100)^4 = 104060401/100000000
               = 1.04060401 (exact decimal)

    The four return dates span 2023-04-01 to 2024-01-01 = 275 calendar
    days (verified directly via `pandas.Timestamp` subtraction).
    Annualising by calendar span (NOT `TRADING_DAYS.value`):

        years_elapsed = 275 / 365.25
        CAGR = growth ** (365.25 / 275) - 1

    The exponentiation itself is irrational and cannot be done with
    exact `Fraction` arithmetic, so this final step uses plain Python
    `**`, written independently in this test -- not by calling
    `realized_cagr()` and trusting it.
    """
    dates = _quarterly_dates()
    prices = pd.DataFrame(
        {
            "FUND_P": [100.0, 106.0, 112.36, 119.1016, 126.247696],
            "FUND_Q": [100.0, 96.0, 92.16, 88.4736, 84.934656],
        },
        index=dates,
    )
    weights = Weights.for_universe(["FUND_P", "FUND_Q"], {"FUND_P": 0.5, "FUND_Q": 0.5})

    exact_period_return = Fraction(1, 2) * Fraction(6, 100) + Fraction(1, 2) * Fraction(-4, 100)
    assert exact_period_return == Fraction(1, 100)

    exact_growth = (1 + exact_period_return) ** 4
    assert exact_growth == Fraction(104060401, 100000000)
    growth_float = float(exact_growth)
    assert growth_float == pytest.approx(1.04060401, abs=1e-12)

    return_dates = dates[1:]  # first price row is dropped by daily_simple_returns
    calendar_days_elapsed = (return_dates[-1] - return_dates[0]).days
    assert calendar_days_elapsed == 275

    years_elapsed = calendar_days_elapsed / 365.25
    reference_cagr = growth_float ** (1.0 / years_elapsed) - 1.0

    returns = daily_simple_returns(prices)
    portfolio_returns = daily_rebalanced_portfolio_returns(returns, weights)
    result = realized_cagr(portfolio_returns)

    assert isinstance(result, RealizedCAGR)
    assert result.value == pytest.approx(reference_cagr, abs=1e-9)


def test_ret_cagr_realized_differs_substantially_from_v1s_naive_weighted_average_of_cagr() -> None:
    """THE SINGLE MOST IMPORTANT ASSERTION IN THIS SUITE -- the ticket 1.4 V1-bug regression pin.

    `research/V1_AUDIT.md` records V1's highest-severity defect: it
    computed "portfolio return" as
    `np.dot(normalized_weights, list(cagr.values()))` -- i.e.
    `Sum_i w_i . CAGR_i`, the weighted average of each asset's own,
    independently-compounded geometric return. Geometric returns are
    not linear in weights (Jensen's inequality / volatility drag), so
    that quantity is not the CAGR of any actual portfolio. V1_AUDIT.md's
    real-world example found the two bases 1.48-2.60 percentage points
    apart, displacing the plotted portfolio marker by 78% of the entire
    plotted y-range.

    Two tickers with alternating, substantially different daily returns
    (so each has real volatility, not a flat trend) over a 40-day
    (39-return) window:

        FUND_M: alternates +10% / -5%
        FUND_N: alternates -7% / +11%

    Weights 0.4/0.6. This test computes:

    (a) the CORRECT `RET_CAGR_REALIZED`: `realized_cagr()` applied to
        the actual daily-rebalanced portfolio return series built by
        `daily_rebalanced_portfolio_returns()`;
    (b) V1's NAIVE formula: `Sum_i w_i . CAGR_i`, where each `CAGR_i` is
        `realized_cagr()` applied to that ticker's own return series
        independently (a different call site from (a), not the same
        computation reused).

    and asserts they differ by a substantial, non-rounding-noise
    margin -- permanently pinning V1's historical bug as a regression.
    """
    n_periods = 39
    m_period_returns = [0.10 if i % 2 == 0 else -0.05 for i in range(n_periods)]
    n_period_returns = [-0.07 if i % 2 == 0 else 0.11 for i in range(n_periods)]

    m_prices = [100.0]
    for r in m_period_returns:
        m_prices.append(m_prices[-1] * (1.0 + r))
    n_prices = [100.0]
    for r in n_period_returns:
        n_prices.append(n_prices[-1] * (1.0 + r))

    dates = pd.date_range("2022-06-01", periods=n_periods + 1, freq="D")
    prices = pd.DataFrame({"FUND_M": m_prices, "FUND_N": n_prices}, index=dates)
    weights = Weights.for_universe(["FUND_M", "FUND_N"], {"FUND_M": 0.4, "FUND_N": 0.6})

    returns = daily_simple_returns(prices)

    # (a) correct: compounded, daily-rebalanced portfolio CAGR
    portfolio_returns = daily_rebalanced_portfolio_returns(returns, weights)
    correct_portfolio_cagr = realized_cagr(portfolio_returns).value

    # (b) V1's naive formula: Sum_i w_i . CAGR_i (each compounded on its OWN series)
    cagr_m = realized_cagr(returns.for_ticker("FUND_M")).value
    cagr_n = realized_cagr(returns.for_ticker("FUND_N")).value
    v1_naive_weighted_sum = weights["FUND_M"] * cagr_m + weights["FUND_N"] * cagr_n

    difference = abs(correct_portfolio_cagr - v1_naive_weighted_sum)

    # V1_AUDIT.md's real-world example differed by 1.48-2.60 percentage
    # points (0.0148-0.0260 in decimal). 0.01 (one percentage point) is
    # comfortably below that and far above any plausible floating-point
    # rounding noise (~1e-9 or smaller).
    assert difference > 0.01
    assert correct_portfolio_cagr != pytest.approx(v1_naive_weighted_sum, rel=1e-6, abs=1e-9)


# ============================================================================
# 3. Sigma per COV_LW_ANN: symmetric and PSD (ticket 1.5)
# ============================================================================


def test_covariance_matrix_per_cov_lw_ann_is_symmetric_and_positive_semidefinite() -> None:
    """Sigma (Ledoit-Wolf shrunk covariance x TRADING_DAYS.value) is symmetric and PSD.

    A 3-ticker, 30-observation deterministic return panel (fixed seed).
    Ledoit-Wolf shrinkage is not a closed-form quantity a human can
    hand-check entry by entry, so ticket 1.5's documented structural
    guarantee is what is checked here instead: shrinkage toward a
    scalar multiple of the identity produces a convex combination of
    symmetric PSD matrices, which is itself symmetric PSD. Both the
    implementation's own `.is_symmetric`/`.is_psd` flags AND an
    independent recomputation performed directly in this test (via
    `numpy.linalg.eigvalsh` and a transpose comparison on the returned
    matrix's own data, not merely trusting the object under test) are
    checked.
    """
    rng = np.random.default_rng(20240115)
    n_obs = 30
    dates = pd.date_range("2022-01-03", periods=n_obs, freq="B")
    returns_frame = pd.DataFrame(
        {
            "ALPHA": rng.normal(0.0005, 0.020, n_obs),
            "BETA": rng.normal(0.0003, 0.018, n_obs),
            "GAMMA": rng.normal(0.0004, 0.025, n_obs),
        },
        index=dates,
    )
    returns = ReturnSet(returns_frame)

    sigma = covariance_matrix(returns)

    assert isinstance(sigma, CovarianceMatrix)
    assert sigma.is_symmetric is True
    assert sigma.is_psd is True

    matrix = sigma.as_dataframe().to_numpy(dtype=float)
    assert np.allclose(matrix, matrix.T, atol=1e-8)
    independent_eigenvalues = np.linalg.eigvalsh(matrix)
    assert float(independent_eigenvalues.min()) >= -1e-8


# ============================================================================
# 4. Portfolio expected return, volatility and Sharpe -- AC-4's literal text
#    (ticket 1.6)
# ============================================================================
#
# A single shared weights/mu/Sigma scenario, reused by this section and by
# section 5 below (risk contribution reconciles against the same portfolio
# volatility this section hand-derives).

_TICKERS = ("A", "B", "C")


def _reference_weights() -> Weights:
    return Weights.for_universe(_TICKERS, {"A": 0.4, "B": 0.4, "C": 0.2})


def _reference_mu() -> ExpectedReturns:
    return ExpectedReturns({"A": 0.10, "B": 0.14, "C": 0.06})


def _reference_sigma() -> CovarianceMatrix:
    frame = pd.DataFrame(
        [
            [0.04, 0.01, 0.00],
            [0.01, 0.09, 0.02],
            [0.00, 0.02, 0.01],
        ],
        index=list(_TICKERS),
        columns=list(_TICKERS),
    )
    return CovarianceMatrix(
        frame,
        shrinkage_intensity=0.0,
        condition_number=1.0,
        smallest_eigenvalue=0.0,
        is_symmetric=True,
        is_psd=True,
    )


def test_portfolio_expected_return_volatility_and_sharpe_match_hand_computed_references() -> None:
    """MVP_SPEC.md AC-4, verbatim: portfolio expected return, volatility and Sharpe match
    hand-computed references.

    Three tickers, weights A=0.4/B=0.4/C=0.2:

        mu:    A=0.10, B=0.14, C=0.06
        Sigma: [[0.04, 0.01, 0.00],
                [0.01, 0.09, 0.02],
                [0.00, 0.02, 0.01]]

    w^T . mu, as exact `Fraction` (w = 2/5, 2/5, 1/5; mu = 1/10, 7/50, 3/50):

        w^T.mu = 2/5*1/10 + 2/5*7/50 + 1/5*3/50
               = 10/250 + 14/250 + 3/250 = 27/250 = 0.108

    Sigma . w, as exact `Fraction`:

        (Sigma.w)_A = 1/25*2/5 + 1/100*2/5 + 0*1/5   = 1/50   = 0.02
        (Sigma.w)_B = 1/100*2/5 + 9/100*2/5 + 1/50*1/5 = 11/250 = 0.044
        (Sigma.w)_C = 0*2/5 + 1/50*2/5 + 1/100*1/5    = 1/100  = 0.01

    w^T.Sigma.w = 2/5*1/50 + 2/5*11/250 + 1/5*1/100
                = 20/2500 + 44/2500 + 5/2500 = 69/2500 = 0.0276

    volatility = sqrt(0.0276) -- irrational; computed independently via
    `math.sqrt` in this test, never by calling the implementation.

    Sharpe (risk_free_rate = 0.015) = (0.108 - 0.015) / sqrt(0.0276).
    """
    weights = _reference_weights()
    mu = _reference_mu()
    sigma = _reference_sigma()

    exact_wt_mu = (
        Fraction(2, 5) * Fraction(1, 10)
        + Fraction(2, 5) * Fraction(7, 50)
        + Fraction(1, 5) * Fraction(3, 50)
    )
    assert exact_wt_mu == Fraction(27, 250)  # == 0.108, sanity-check the hand derivation
    reference_expected_return = float(exact_wt_mu)

    exact_sigma_w_a = Fraction(1, 25) * Fraction(2, 5) + Fraction(1, 100) * Fraction(2, 5)
    exact_sigma_w_b = (
        Fraction(1, 100) * Fraction(2, 5)
        + Fraction(9, 100) * Fraction(2, 5)
        + Fraction(1, 50) * Fraction(1, 5)
    )
    exact_sigma_w_c = Fraction(1, 50) * Fraction(2, 5) + Fraction(1, 100) * Fraction(1, 5)
    assert exact_sigma_w_a == Fraction(1, 50)
    assert exact_sigma_w_b == Fraction(11, 250)
    assert exact_sigma_w_c == Fraction(1, 100)

    exact_variance = (
        Fraction(2, 5) * exact_sigma_w_a
        + Fraction(2, 5) * exact_sigma_w_b
        + Fraction(1, 5) * exact_sigma_w_c
    )
    assert exact_variance == Fraction(69, 2500)  # == 0.0276, sanity-check
    reference_volatility = math.sqrt(float(exact_variance))

    risk_free_rate = 0.015
    reference_sharpe = (reference_expected_return - risk_free_rate) / reference_volatility

    expected_return_result = portfolio_expected_return(weights, mu)
    volatility_result = portfolio_volatility(weights, sigma)
    sharpe_result = sharpe_ratio(expected_return_result, volatility_result, risk_free_rate)

    assert isinstance(expected_return_result, PortfolioExpectedReturn)
    assert isinstance(volatility_result, PortfolioVolatility)
    assert isinstance(sharpe_result, PortfolioSharpeRatio)

    assert expected_return_result.value == pytest.approx(reference_expected_return, abs=1e-12)
    assert volatility_result.value == pytest.approx(reference_volatility, abs=1e-12)
    assert sharpe_result.value == pytest.approx(reference_sharpe, abs=1e-12)


# ============================================================================
# 5. Risk contributions sum to total volatility within 1e-9 -- AC-5
#    (ticket 1.7)
# ============================================================================


def test_component_risk_contributions_sum_to_total_portfolio_volatility_within_1e_9() -> None:
    """MVP_SPEC.md AC-5, verbatim: risk contributions sum to total portfolio volatility within
    tolerance.

    Reuses the weights/mu/Sigma scenario from the AC-4 test above.
    Marginal risk contribution `MCR = (Sigma . w) / sigma`; component
    contribution `component_i = w_i * MCR_i`. `(Sigma . w)` was hand-derived
    above as exactly (1/50, 11/250, 1/100) = (0.02, 0.044, 0.01) for A/B/C,
    and sigma = sqrt(69/2500) = sqrt(0.0276). Euler's theorem for a
    positively-homogeneous-degree-1 function (portfolio volatility is
    homogeneous of degree 1 in the weights) guarantees
    `sum_i(component_i) == sigma` exactly in real arithmetic -- hence the
    1e-9 tolerance, not exact floating-point equality.
    """
    weights = _reference_weights()
    sigma = _reference_sigma()
    volatility = portfolio_volatility(weights, sigma)

    reference_volatility = math.sqrt(69.0 / 2500.0)
    assert volatility.value == pytest.approx(reference_volatility, abs=1e-12)

    reference_sigma_w = {"A": 0.02, "B": 0.044, "C": 0.01}
    reference_mcr = {
        ticker: value / reference_volatility for ticker, value in reference_sigma_w.items()
    }
    reference_weight_values = {"A": 0.4, "B": 0.4, "C": 0.2}
    reference_component = {
        ticker: reference_weight_values[ticker] * reference_mcr[ticker] for ticker in _TICKERS
    }

    mcr = marginal_risk_contribution(weights, sigma, volatility)
    component = component_risk_contribution(weights, mcr, volatility)

    assert isinstance(mcr, MarginalRiskContribution)
    assert isinstance(component, ComponentRiskContribution)
    for ticker in _TICKERS:
        assert mcr[ticker] == pytest.approx(reference_mcr[ticker], abs=1e-9)
        assert component[ticker] == pytest.approx(reference_component[ticker], abs=1e-9)

    total_component = sum(component.values())
    assert total_component == pytest.approx(reference_volatility, abs=1e-9)
    assert total_component == pytest.approx(volatility.value, abs=1e-9)
    assert abs(total_component - volatility.value) <= 1e-9


# ============================================================================
# 6. Concentration: HHI and effective N (ticket 1.8)
# ============================================================================


def test_concentration_hhi_and_effective_n_match_hand_computed_references() -> None:
    """HHI = Sum_i w_i^2; effective N = 1/HHI.

    Unequal weights D=0.40/E=0.35/F=0.25, as exact `Fraction`:

        HHI = (2/5)^2 + (7/20)^2 + (1/4)^2
            = 4/25 + 49/400 + 1/16
            = 64/400 + 49/400 + 25/400 = 138/400 = 69/200 = 0.345
        effective_N = 1/HHI = 200/69

    Plus an exact equal-weight check: N=8 assets each weighted 1/8 --
    0.125 is exactly representable in binary floating point (2^-3), so
    this holds by exact equality, not merely `pytest.approx`:

        HHI = 8 * (1/8)^2 = 1/8 = 0.125; effective_N = 1/0.125 = 8.0
    """
    unequal_weights = Weights.for_universe(["D", "E", "F"], {"D": 0.40, "E": 0.35, "F": 0.25})

    w_d = Fraction(2, 5)
    w_e = Fraction(7, 20)
    w_f = Fraction(1, 4)
    exact_hhi = w_d * w_d + w_e * w_e + w_f * w_f
    assert exact_hhi == Fraction(69, 200)  # == 0.345, sanity-check the hand derivation
    reference_hhi = float(exact_hhi)
    exact_effective_n = 1 / exact_hhi
    assert exact_effective_n == Fraction(200, 69)
    reference_effective_n = float(exact_effective_n)

    result = concentration_metrics(unequal_weights)

    assert isinstance(result, ConcentrationMetrics)
    assert result.hhi == pytest.approx(reference_hhi, abs=1e-12)
    assert result.effective_n == pytest.approx(reference_effective_n, abs=1e-12)

    n = 8
    equal_tickers = [f"G{i}" for i in range(n)]
    equal_weights = Weights.for_universe(
        equal_tickers, {ticker: 1.0 / n for ticker in equal_tickers}
    )
    equal_result = concentration_metrics(equal_weights)

    assert equal_result.hhi == 0.125
    assert equal_result.effective_n == 8.0
    assert equal_result.effective_n == float(n)
