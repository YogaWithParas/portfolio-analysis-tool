"""Tests for BUILD_BACKLOG.md ticket 3.4 — domain/optimizer.py.

Acceptance criterion: "Small analytic case agrees with a closed-form
minimum-variance solution."

This module tests:

1. The literal acceptance criterion: a hand-derived (via exact
   `fractions.Fraction` arithmetic) closed-form global-minimum-variance
   portfolio for a small 2-asset covariance matrix whose unconstrained
   solution is already long-only, matched to a tight numerical tolerance.
2. `MAX_SHARPE`: a hand-reasoned two-asset case (one asset's excess return
   is exactly zero) where the tangency portfolio formula predicts full
   concentration into the other asset.
3. Both objectives: returned weights sum to 1.0 within tolerance and are
   all >= 0.0 (long-only respected).
4. Non-convergence handling: `OptimizerNonConvergenceError` is genuinely
   reachable by forcing `scipy.optimize.minimize` to report failure.
5. The optimizer's objective functions genuinely call
   `domain/analytics.py`'s `portfolio_volatility`/`sharpe_ratio` rather
   than an independent reimplementation — proven by comparing the
   objective functions' own return values against those same functions
   called independently in the test, for an arbitrary (non-optimal)
   candidate weight vector.
6. Deterministic starting point: two calls with identical inputs produce
   identical results.
7. The degenerate mid-solve penalty path (`PortfolioMetricError` caught
   inside the objective functions) is genuinely reachable, not merely
   asserted to exist.
"""

from __future__ import annotations

from fractions import Fraction
from typing import Any
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest

from portfolio_decision_engine.domain import optimizer
from portfolio_decision_engine.domain.analytics import (
    CovarianceMatrix,
    ExpectedReturns,
    PortfolioMetricError,
    portfolio_expected_return,
    portfolio_volatility,
    sharpe_ratio,
)
from portfolio_decision_engine.domain.mandate import (
    ComplianceReport,
    MandateRule,
    MandateSpec,
    RuleEvaluation,
    RuleStatus,
    RuleType,
    scan_for_contradictions,
)
from portfolio_decision_engine.domain.optimizer import (
    MandateInfeasible,
    Objective,
    OptimizerNonConvergenceError,
    PostSolveConstraintViolationError,
    optimize_portfolio,
    verify_solution,
)
from portfolio_decision_engine.domain.portfolio import UniverseMismatch, Weights


def _covariance_matrix_from_frame(frame: pd.DataFrame) -> CovarianceMatrix:
    """Directly construct a `CovarianceMatrix` from an already-built symmetric frame.

    Bypasses `covariance_matrix()`'s Ledoit-Wolf estimation entirely —
    this test module needs an exact, hand-controlled Sigma, not an
    estimate from a synthetic return sample. `CovarianceMatrix.__init__`
    accepts its diagnostic fields directly (ticket 1.5, unmodified); they
    are computed here via `numpy.linalg` for genuineness, though this
    test module's assertions never inspect them.
    """
    values = frame.to_numpy(dtype=float)
    eigenvalues = np.linalg.eigvalsh(values)
    return CovarianceMatrix(
        frame,
        shrinkage_intensity=0.0,
        condition_number=float(np.linalg.cond(values)),
        smallest_eigenvalue=float(eigenvalues.min()),
        is_symmetric=True,
        is_psd=bool(eigenvalues.min() >= 0.0),
    )


# --- 1. The literal acceptance criterion: closed-form minimum-variance ----


def test_min_volatility_matches_closed_form_minimum_variance_portfolio() -> None:
    """AC (ticket 3.4): "Small analytic case agrees with a closed-form minimum-variance solution."

    Sigma = [[0.04, 0.01],
             [0.01, 0.02]]   (tickers A, B)

    This is a genuine (positive-definite) covariance matrix: det =
    0.04*0.02 - 0.01^2 = 0.0007 > 0, both diagonal entries positive.

    The closed-form **unconstrained** global-minimum-variance portfolio
    (TECH_SPEC's own standard formula, ignoring long-only since it is not
    binding here — see below):

        w* = (Sigma^-1 . 1) / (1^T . Sigma^-1 . 1)

    Hand-derived below via exact `Fraction` arithmetic (a calculation path
    entirely independent of the SLSQP implementation under test), using
    the standard 2x2 inverse formula for `[[a, b], [b, d]]`:

        [[a, b], [b, d]]^-1 = (1/det) * [[d, -b], [-b, a]],  det = a*d - b^2

        a = 1/25, b = 1/100, d = 1/50   (== 0.04, 0.01, 0.02)
        det = a*d - b^2 = 1/1250 - 1/10000 = 8/10000 - 1/10000 = 7/10000

        Sigma^-1 . [1, 1]^T = [(d - b)/det, (a - b)/det]
                            = [(1/100)/(7/10000), (3/100)/(7/10000)]
                            = [100/7, 300/7]

        sum = 400/7

        w* = [ (100/7)/(400/7), (300/7)/(400/7) ] = [100/400, 300/400]
           = [1/4, 3/4] = [0.25, 0.75]

    Both components of w* are already >= 0 -- the long-only constraint is
    not binding at this unconstrained optimum -- so the SLSQP-constrained
    `MIN_VOLATILITY` solution must converge to this same point.
    """
    a, b, d = Fraction(1, 25), Fraction(1, 100), Fraction(1, 50)
    det = a * d - b * b
    assert det == Fraction(7, 10000)  # sanity-check the hand derivation itself

    sigma_inv_ones = [(d - b) / det, (a - b) / det]
    total = sigma_inv_ones[0] + sigma_inv_ones[1]
    w_star = [sigma_inv_ones[0] / total, sigma_inv_ones[1] / total]

    assert w_star == [Fraction(1, 4), Fraction(3, 4)]  # == [0.25, 0.75]

    tickers = ("A", "B")
    frame = pd.DataFrame(
        {"A": [float(a), float(b)], "B": [float(b), float(d)]},
        index=list(tickers),
    )
    sigma = _covariance_matrix_from_frame(frame)
    # MIN_VOLATILITY does not depend on mu -- any finite, non-degenerate
    # mu is fine here.
    mu = ExpectedReturns({"A": 0.08, "B": 0.05})

    result = optimize_portfolio(
        mu=mu,
        sigma=sigma,
        objective=Objective.MIN_VOLATILITY,
        risk_free_rate=0.0,
        universe=tickers,
    )

    assert result.diagnostics.converged is True
    assert result.weights["A"] == pytest.approx(float(w_star[0]), abs=1e-4)
    assert result.weights["B"] == pytest.approx(float(w_star[1]), abs=1e-4)


# --- 2. MAX_SHARPE: a hand-reasoned two-asset concentration case ----------


def test_max_sharpe_concentrates_fully_into_the_only_positive_excess_return_asset() -> None:
    """A two-asset, zero-correlation, equal-variance case with a known tangency solution.

    Asset A: mu=0.10, Asset B: mu=0.02 == risk_free_rate -- asset B's
    excess return (mu_B - rf) is exactly zero. Both assets have equal
    variance (0.15^2 = 0.0225) and zero covariance (a diagonal Sigma).

    For a diagonal Sigma, the (unconstrained) tangency-portfolio formula
    is `w ~ Sigma^-1 . (mu - rf.1)`, i.e. componentwise
    `w_i ~ (mu_i - rf) / sigma_i^2`. With `(mu_B - rf) == 0`, this gives
    `w ~ [(mu_A - rf)/sigma_A^2, 0]`, which normalizes (dividing by its
    own sum) to exactly `[1.0, 0.0]` regardless of the (positive)
    numerator for A -- full concentration into A, none into B. This
    normalized tangency point is already long-only (0.0 is the boundary
    of the long-only region, not a violation), so the long-only
    constraint is not binding and the SLSQP-constrained MAX_SHARPE
    solution should converge to the same point.
    """
    tickers = ("A", "B")
    variance = 0.15 * 0.15
    frame = pd.DataFrame(
        {"A": [variance, 0.0], "B": [0.0, variance]},
        index=list(tickers),
    )
    sigma = _covariance_matrix_from_frame(frame)
    risk_free_rate = 0.02
    mu = ExpectedReturns({"A": 0.10, "B": risk_free_rate})  # B's excess return == 0

    result = optimize_portfolio(
        mu=mu,
        sigma=sigma,
        objective=Objective.MAX_SHARPE,
        risk_free_rate=risk_free_rate,
        universe=tickers,
    )

    assert result.diagnostics.converged is True
    assert result.weights["A"] == pytest.approx(1.0, abs=1e-3)
    assert result.weights["B"] == pytest.approx(0.0, abs=1e-3)


# --- 3. Both objectives: sum to 1, long-only -------------------------------


@pytest.mark.parametrize("objective", [Objective.MIN_VOLATILITY, Objective.MAX_SHARPE])
def test_solution_weights_sum_to_one_and_are_all_non_negative(objective: Objective) -> None:
    """Both objectives: `sum(weights) == 1.0` within tolerance and every weight `>= 0.0`."""
    tickers = ("A", "B", "C")
    frame = pd.DataFrame(
        {
            "A": [0.05, 0.01, 0.00],
            "B": [0.01, 0.03, 0.005],
            "C": [0.00, 0.005, 0.02],
        },
        index=list(tickers),
    )
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"A": 0.12, "B": 0.07, "C": 0.04})

    result = optimize_portfolio(
        mu=mu,
        sigma=sigma,
        objective=objective,
        risk_free_rate=0.01,
        universe=tickers,
    )

    total_weight = sum(result.weights.values())
    assert total_weight == pytest.approx(1.0, abs=1e-6)
    for ticker in tickers:
        assert result.weights[ticker] >= 0.0


# --- 4. Non-convergence handling is genuinely reachable --------------------


class _FakeFailedResult:
    """A minimal stand-in for `scipy.optimize.OptimizeResult` with `success=False`."""

    def __init__(self) -> None:
        self.success = False
        self.message = "fabricated non-convergence for test purposes"
        self.status = 9
        self.nit = 3
        self.x = np.array([0.5, 0.5])
        self.fun = 123.456


def test_optimizer_raises_non_convergence_error_when_solver_reports_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`OptimizerNonConvergenceError` is raised when `scipy.optimize.minimize` reports failure.

    Monkeypatches `optimizer.minimize` itself (not the optimizer's own
    logic) so the non-convergence branch is exercised via a real call to
    `optimize_portfolio`, proving the path is reachable and wired up
    correctly -- not merely asserted to exist by inspecting source.
    """

    def _fake_minimize(*args: Any, **kwargs: Any) -> _FakeFailedResult:
        return _FakeFailedResult()

    monkeypatch.setattr(optimizer, "minimize", _fake_minimize)

    tickers = ("A", "B")
    frame = pd.DataFrame({"A": [0.04, 0.0], "B": [0.0, 0.02]}, index=list(tickers))
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"A": 0.08, "B": 0.05})

    with pytest.raises(OptimizerNonConvergenceError, match="fabricated non-convergence"):
        optimize_portfolio(
            mu=mu,
            sigma=sigma,
            objective=Objective.MIN_VOLATILITY,
            risk_free_rate=0.0,
            universe=tickers,
        )


class _FakeSuccessNonFiniteWeightResult:
    """`success=True` but `.x` contains a non-finite entry."""

    def __init__(self) -> None:
        self.success = True
        self.message = "converged (fabricated)"
        self.status = 0
        self.nit = 5
        self.x = np.array([float("nan"), 0.5])
        self.fun = 0.1


def test_optimizer_raises_non_convergence_error_when_success_but_weight_is_non_finite(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A `.success=True` result carrying a non-finite weight is still a solver failure."""

    def _fake_minimize(*args: Any, **kwargs: Any) -> _FakeSuccessNonFiniteWeightResult:
        return _FakeSuccessNonFiniteWeightResult()

    monkeypatch.setattr(optimizer, "minimize", _fake_minimize)

    tickers = ("A", "B")
    frame = pd.DataFrame({"A": [0.04, 0.0], "B": [0.0, 0.02]}, index=list(tickers))
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"A": 0.08, "B": 0.05})

    with pytest.raises(OptimizerNonConvergenceError, match="non-finite"):
        optimize_portfolio(
            mu=mu,
            sigma=sigma,
            objective=Objective.MIN_VOLATILITY,
            risk_free_rate=0.0,
            universe=tickers,
        )


class _FakeSuccessBadSumResult:
    """`success=True` but `.x` sums far from 1.0 (beyond the tolerated correction)."""

    def __init__(self) -> None:
        self.success = True
        self.message = "converged (fabricated)"
        self.status = 0
        self.nit = 5
        self.x = np.array([0.5, 0.2])  # sums to 0.7 -- not within 1e-6 of 1.0
        self.fun = 0.1


def test_optimizer_raises_non_convergence_error_when_success_but_sum_deviates_too_far(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A `.success=True` result whose weights sum far from 1.0 is a genuine solver problem."""

    def _fake_minimize(*args: Any, **kwargs: Any) -> _FakeSuccessBadSumResult:
        return _FakeSuccessBadSumResult()

    monkeypatch.setattr(optimizer, "minimize", _fake_minimize)

    tickers = ("A", "B")
    frame = pd.DataFrame({"A": [0.04, 0.0], "B": [0.0, 0.02]}, index=list(tickers))
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"A": 0.08, "B": 0.05})

    with pytest.raises(OptimizerNonConvergenceError, match="equality constraint"):
        optimize_portfolio(
            mu=mu,
            sigma=sigma,
            objective=Objective.MIN_VOLATILITY,
            risk_free_rate=0.0,
            universe=tickers,
        )


# --- 5. The objective functions genuinely call domain/analytics.py --------


def test_min_volatility_objective_matches_portfolio_volatility_called_independently() -> None:
    """`_min_volatility_objective` returns exactly `portfolio_volatility(...).value`.

    Computed for an arbitrary (non-optimal) candidate weight vector via
    two independent paths: (a) the optimizer's own private objective
    function, and (b) `portfolio_volatility` called directly in this test
    with a `Weights` built the same way `optimize_portfolio` builds one
    internally. If the optimizer's objective ever diverged into an
    independent reimplementation of `w^T . Sigma . w`, this test would
    fail the moment that reimplementation produced a different number
    than `portfolio_volatility` itself.
    """
    tickers = ("A", "B", "C")
    frame = pd.DataFrame(
        {
            "A": [0.05, 0.01, 0.00],
            "B": [0.01, 0.03, 0.005],
            "C": [0.00, 0.005, 0.02],
        },
        index=list(tickers),
    )
    sigma = _covariance_matrix_from_frame(frame)

    raw_weights = np.array([0.5, 0.3, 0.2])
    expected = portfolio_volatility(
        Weights.for_universe(tickers, dict(zip(tickers, raw_weights, strict=True))), sigma
    ).value

    actual = optimizer._min_volatility_objective(raw_weights, tickers, sigma)

    assert actual == expected


def test_negative_sharpe_objective_matches_sharpe_ratio_called_independently() -> None:
    """`_negative_sharpe_objective` returns exactly `-sharpe_ratio(...).value`.

    Same independent-comparison discipline as the volatility test above,
    covering both `portfolio_expected_return` and `sharpe_ratio`.
    """
    tickers = ("A", "B", "C")
    frame = pd.DataFrame(
        {
            "A": [0.05, 0.01, 0.00],
            "B": [0.01, 0.03, 0.005],
            "C": [0.00, 0.005, 0.02],
        },
        index=list(tickers),
    )
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"A": 0.12, "B": 0.07, "C": 0.04})
    risk_free_rate = 0.015

    raw_weights = np.array([0.5, 0.3, 0.2])
    weights = Weights.for_universe(tickers, dict(zip(tickers, raw_weights, strict=True)))
    expected_return = portfolio_expected_return(weights, mu)
    volatility = portfolio_volatility(weights, sigma)
    expected = -sharpe_ratio(expected_return, volatility, risk_free_rate).value

    actual = optimizer._negative_sharpe_objective(raw_weights, tickers, mu, sigma, risk_free_rate)

    assert actual == expected


# --- 6. Deterministic starting point: no hidden randomness -----------------


def test_two_calls_with_identical_inputs_produce_identical_results() -> None:
    """Two `optimize_portfolio` calls with identical inputs return identical weights/diagnostics.

    Proves the starting point (equal weighting, derived from `n`) carries
    no hidden randomness or wall-clock seeding -- TECH_SPEC.md §6.4.
    """
    tickers = ("A", "B", "C")
    frame = pd.DataFrame(
        {
            "A": [0.05, 0.01, 0.00],
            "B": [0.01, 0.03, 0.005],
            "C": [0.00, 0.005, 0.02],
        },
        index=list(tickers),
    )
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"A": 0.12, "B": 0.07, "C": 0.04})

    result_1 = optimize_portfolio(
        mu=mu, sigma=sigma, objective=Objective.MAX_SHARPE, risk_free_rate=0.01, universe=tickers
    )
    result_2 = optimize_portfolio(
        mu=mu, sigma=sigma, objective=Objective.MAX_SHARPE, risk_free_rate=0.01, universe=tickers
    )

    for ticker in tickers:
        assert result_1.weights[ticker] == result_2.weights[ticker]
    assert result_1.diagnostics == result_2.diagnostics


# --- 7. The degenerate mid-solve penalty path is genuinely reachable ------


def test_min_volatility_objective_returns_penalty_for_an_all_zero_candidate() -> None:
    """An all-zero weight vector makes `portfolio_volatility` raise `PortfolioMetricError`.

    Directly proves the degenerate-candidate guard inside
    `_min_volatility_objective` is genuinely reachable and correctly
    returns `_DEGENERATE_OBJECTIVE_PENALTY` rather than letting the
    exception propagate and crash the solve -- not merely asserted to
    exist by inspecting source.
    """
    tickers = ("A", "B")
    frame = pd.DataFrame({"A": [0.04, 0.0], "B": [0.0, 0.02]}, index=list(tickers))
    sigma = _covariance_matrix_from_frame(frame)

    all_zero = np.array([0.0, 0.0])

    # Sanity-check the premise: portfolio_volatility itself raises
    # PortfolioMetricError for an all-zero weight vector (zero variance).
    with pytest.raises(PortfolioMetricError):
        portfolio_volatility(
            Weights.for_universe(tickers, dict(zip(tickers, all_zero, strict=True))), sigma
        )

    result = optimizer._min_volatility_objective(all_zero, tickers, sigma)

    assert result == optimizer._DEGENERATE_OBJECTIVE_PENALTY


def test_negative_sharpe_objective_returns_penalty_for_an_all_zero_candidate() -> None:
    """The same degenerate-candidate guard inside `_negative_sharpe_objective` is reachable."""
    tickers = ("A", "B")
    frame = pd.DataFrame({"A": [0.04, 0.0], "B": [0.0, 0.02]}, index=list(tickers))
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"A": 0.08, "B": 0.05})

    all_zero = np.array([0.0, 0.0])
    result = optimizer._negative_sharpe_objective(all_zero, tickers, mu, sigma, 0.0)

    assert result == optimizer._DEGENERATE_OBJECTIVE_PENALTY


# --- 8. Universe/label validation ------------------------------------------


def test_optimize_portfolio_raises_universe_mismatch_when_universe_disagrees_with_mu() -> None:
    """A `universe` not matching `mu.tickers` exactly raises `UniverseMismatch`."""
    tickers = ("A", "B")
    frame = pd.DataFrame({"A": [0.04, 0.0], "B": [0.0, 0.02]}, index=list(tickers))
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"A": 0.08, "B": 0.05})

    with pytest.raises(UniverseMismatch):
        optimize_portfolio(
            mu=mu,
            sigma=sigma,
            objective=Objective.MIN_VOLATILITY,
            risk_free_rate=0.0,
            universe=("A", "C"),
        )


def test_optimize_portfolio_raises_universe_mismatch_when_universe_disagrees_with_sigma() -> None:
    """A `universe`/`mu` pair not matching `sigma.tickers` exactly raises `UniverseMismatch`.

    `mu` and `universe` agree with each other (both `("A", "C")`), but
    `sigma` was built over `("A", "B")` -- exercising the second,
    independent `sigma.tickers` check inside `optimize_portfolio`.
    """
    frame = pd.DataFrame({"A": [0.04, 0.0], "B": [0.0, 0.02]}, index=["A", "B"])
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"A": 0.08, "C": 0.05})

    with pytest.raises(UniverseMismatch):
        optimize_portfolio(
            mu=mu,
            sigma=sigma,
            objective=Objective.MIN_VOLATILITY,
            risk_free_rate=0.0,
            universe=("A", "C"),
        )


# =============================================================================
# BUILD_BACKLOG.md ticket 3.5 -- an optional `mandate` parameter
# =============================================================================
#
# Acceptance criterion (verbatim): "Bounds derive from MandateSpec; no
# separate constraint definition exists."


def test_optimize_portfolio_with_mandate_none_matches_ticket_3_4s_original_behavior_exactly() -> (
    None
):
    """Backward-compatibility proof: `mandate=None` reproduces ticket 3.4's own already-tested
    closed-form minimum-variance scenario byte-for-byte, both when `mandate` is omitted
    entirely and when it is passed explicitly as `None`.
    """
    tickers = ("A", "B")
    frame = pd.DataFrame({"A": [0.04, 0.01], "B": [0.01, 0.02]}, index=list(tickers))
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"A": 0.08, "B": 0.05})

    result_omitted = optimize_portfolio(
        mu=mu,
        sigma=sigma,
        objective=Objective.MIN_VOLATILITY,
        risk_free_rate=0.0,
        universe=tickers,
    )
    result_explicit_none = optimize_portfolio(
        mu=mu,
        sigma=sigma,
        objective=Objective.MIN_VOLATILITY,
        risk_free_rate=0.0,
        universe=tickers,
        mandate=None,
    )

    for ticker in tickers:
        assert result_omitted.weights[ticker] == result_explicit_none.weights[ticker]
    assert result_omitted.diagnostics == result_explicit_none.diagnostics
    # And matches ticket 3.4's own hand-derived closed-form answer [0.25, 0.75]
    # (test_min_volatility_matches_closed_form_minimum_variance_portfolio above).
    assert result_omitted.weights["A"] == pytest.approx(0.25, abs=1e-4)
    assert result_omitted.weights["B"] == pytest.approx(0.75, abs=1e-4)


def test_optimize_portfolio_with_a_real_mandate_forces_bounds_a_looser_unconstrained_optimum_would_violate() -> (  # noqa: E501
    None
):
    """End-to-end: `load_mandate("balanced-mandate-v1")` (3.1->3.2) genuinely constrains a solve.

    Sigma is diagonal (uncorrelated assets) with variances 0.01, 0.02, 0.03, 0.04 for
    tickers A, B, C, D respectively. For a diagonal Sigma, the closed-form UNCONSTRAINED
    global-minimum-variance weight is w_i ~ 1/sigma_i^2 (hand-derived below via exact
    fractions.Fraction arithmetic, independent of SLSQP):

        1/0.01 = 100, 1/0.02 = 50, 1/0.03 = 100/3, 1/0.04 = 25
        sum = 100 + 50 + 100/3 + 25 = 625/3
        w_A = 100 / (625/3) = 300/625 = 12/25 = 0.48

    0.48 exceeds balanced-mandate-v1's own MAX_POSITION=0.25 wildcard ceiling -- the
    unconstrained optimum genuinely violates the mandate for ticker A.

    balanced-mandate-v1's own wildcard bounds (0.00, 0.25) apply uniformly to all four
    tickers here; the sum of the four upper bounds is exactly 4 * 0.25 == 1.0, so the
    ONLY point in R^4 simultaneously satisfying every ticker's [0.00, 0.25] box AND
    sum(w) == 1 is w = (0.25, 0.25, 0.25, 0.25) -- forced uniquely by the mandate's own
    bounds, regardless of the objective. This proves the wiring genuinely changes the
    solve outcome (from concentration into A) rather than merely not crashing.
    """
    from portfolio_decision_engine.adapters.mandates import load_mandate

    a, b, c, d = Fraction(1, 100), Fraction(1, 50), Fraction(3, 100), Fraction(1, 25)
    inv_variances = [1 / a, 1 / b, 1 / c, 1 / d]
    assert inv_variances == [Fraction(100), Fraction(50), Fraction(100, 3), Fraction(25)]
    total = sum(inv_variances)
    assert total == Fraction(625, 3)
    unconstrained_w_a = inv_variances[0] / total
    assert unconstrained_w_a == Fraction(12, 25)  # == 0.48
    assert float(unconstrained_w_a) > 0.25  # genuinely violates the mandate's own cap

    tickers = ("A", "B", "C", "D")
    frame = pd.DataFrame(
        {
            "A": [float(a), 0.0, 0.0, 0.0],
            "B": [0.0, float(b), 0.0, 0.0],
            "C": [0.0, 0.0, float(c), 0.0],
            "D": [0.0, 0.0, 0.0, float(d)],
        },
        index=list(tickers),
    )
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"A": 0.10, "B": 0.08, "C": 0.06, "D": 0.04})  # unused by MIN_VOLATILITY

    mandate = load_mandate("balanced-mandate-v1")

    result = optimize_portfolio(
        mu=mu,
        sigma=sigma,
        objective=Objective.MIN_VOLATILITY,
        risk_free_rate=0.0,
        universe=tickers,
        mandate=mandate,
    )

    assert result.diagnostics.converged is True
    for ticker in tickers:
        assert result.weights[ticker] == pytest.approx(0.25, abs=1e-4)
        assert 0.0 - 1e-9 <= result.weights[ticker] <= 0.25 + 1e-9


def test_optimize_portfolio_bounds_are_built_from_merged_position_bounds_not_a_separate_definition() -> (  # noqa: E501
    None
):
    """`bounds=` passed to `scipy.optimize.minimize` is exactly `merged_position_bounds`'s own
    output (in `tickers` order) -- proven by monkeypatching `optimizer.minimize` to capture
    its `bounds` kwarg and comparing it against `merged_position_bounds` called independently
    on the same mandate/universe.
    """
    from portfolio_decision_engine.domain.mandate import merged_position_bounds

    tickers = ("A", "B")
    frame = pd.DataFrame({"A": [0.04, 0.0], "B": [0.0, 0.02]}, index=list(tickers))
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"A": 0.08, "B": 0.05})
    mandate = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(id="MAX_A", type=RuleType.POSITION_UPPER_BOUND, limit=0.40, applies_to="A"),
            MandateRule(id="MIN_B", type=RuleType.POSITION_LOWER_BOUND, limit=0.10, applies_to="B"),
        ),
    )

    captured_kwargs: dict[str, Any] = {}
    real_minimize = optimizer.minimize

    def _capturing_minimize(*args: Any, **kwargs: Any) -> Any:
        captured_kwargs.update(kwargs)
        return real_minimize(*args, **kwargs)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(optimizer, "minimize", _capturing_minimize)
        optimize_portfolio(
            mu=mu,
            sigma=sigma,
            objective=Objective.MIN_VOLATILITY,
            risk_free_rate=0.0,
            universe=tickers,
            mandate=mandate,
        )

    expected_bounds_by_ticker = merged_position_bounds(mandate, tickers)
    expected_bounds = [expected_bounds_by_ticker[ticker] for ticker in tickers]

    assert captured_kwargs["bounds"] == expected_bounds


# =============================================================================
# BUILD_BACKLOG.md ticket 3.6 -- post-solve constraint verification
# =============================================================================
#
# Acceptance criterion (verbatim, AC-6): "A solution violating its own
# constraints raises rather than returning."


def test_verify_solution_raises_for_a_hand_built_solution_that_genuinely_violates_its_mandate() -> (
    None
):
    """AC-6's own core witness: a hand-built `Weights` genuinely breaching a wildcard MAX_POSITION
    rule by a real, non-trivial margin (excess 0.15, far beyond any solver-noise tolerance)
    raises `PostSolveConstraintViolationError` naming the violated rule.
    """
    mandate = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(
                id="MAX_POSITION", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="*"
            ),
        ),
    )
    # A=0.40 breaches the 0.25 wildcard cap by 0.15 -- a real violation, not solver noise.
    weights = Weights.for_universe(("A", "B"), {"A": 0.40, "B": 0.60})

    with pytest.raises(PostSolveConstraintViolationError, match="MAX_POSITION"):
        verify_solution(weights, mandate)


def test_verify_solution_does_not_raise_for_a_solution_that_satisfies_every_rule_exactly() -> None:
    """A solution satisfying every mandate rule exactly: verification passes silently."""
    mandate = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(
                id="MAX_POSITION", type=RuleType.POSITION_UPPER_BOUND, limit=0.50, applies_to="*"
            ),
            MandateRule(
                id="MIN_POSITION", type=RuleType.POSITION_LOWER_BOUND, limit=0.00, applies_to="*"
            ),
        ),
    )
    weights = Weights.for_universe(("A", "B", "C"), {"A": 0.20, "B": 0.30, "C": 0.50})

    verify_solution(weights, mandate)  # must not raise


def test_verify_solution_treats_an_excess_within_constraint_tolerance_as_compliant() -> None:
    """A weight exceeding its bound by less than `constraint_tolerance` is solver noise, not a
    genuine violation -- proving the tolerance genuinely does something and is not decorative.
    """
    mandate = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(
                id="MAX_A", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="A"
            ),
        ),
    )
    tolerance = 1e-6
    excess = 5e-7  # strictly smaller than tolerance
    assert excess < tolerance
    a_weight = 0.25 + excess
    weights = Weights.for_universe(("A", "B"), {"A": a_weight, "B": 1.0 - a_weight})

    verify_solution(weights, mandate, constraint_tolerance=tolerance)  # must not raise


def test_verify_solution_raises_for_an_excess_just_beyond_constraint_tolerance() -> None:
    """A weight exceeding its bound by more than `constraint_tolerance` genuinely raises --
    proving the tolerance boundary itself is precise, not accidentally permissive.
    """
    mandate = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(
                id="MAX_A", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="A"
            ),
        ),
    )
    tolerance = 1e-6
    excess = 2e-6  # strictly larger than tolerance
    assert excess > tolerance
    a_weight = 0.25 + excess
    weights = Weights.for_universe(("A", "B"), {"A": a_weight, "B": 1.0 - a_weight})

    with pytest.raises(PostSolveConstraintViolationError, match="MAX_A"):
        verify_solution(weights, mandate, constraint_tolerance=tolerance)


def test_optimize_portfolio_with_a_real_binding_mandate_passes_its_own_post_solve_verification() -> (  # noqa: E501
    None
):
    """End-to-end: a real `optimize_portfolio(...)` call whose mandate bounds are actually binding
    at the solution (mirrors ticket 3.5's own end-to-end scenario) returns weights that pass
    `verify_solution` without raising -- proving wiring the check into the real solve path does
    not spuriously break a genuinely converged, mandate-respecting solve.
    """
    from portfolio_decision_engine.adapters.mandates import load_mandate

    tickers = ("A", "B", "C", "D")
    a, b, c, d = Fraction(1, 100), Fraction(1, 50), Fraction(3, 100), Fraction(1, 25)
    frame = pd.DataFrame(
        {
            "A": [float(a), 0.0, 0.0, 0.0],
            "B": [0.0, float(b), 0.0, 0.0],
            "C": [0.0, 0.0, float(c), 0.0],
            "D": [0.0, 0.0, 0.0, float(d)],
        },
        index=list(tickers),
    )
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"A": 0.10, "B": 0.08, "C": 0.06, "D": 0.04})

    mandate = load_mandate("balanced-mandate-v1")

    result = optimize_portfolio(
        mu=mu,
        sigma=sigma,
        objective=Objective.MIN_VOLATILITY,
        risk_free_rate=0.0,
        universe=tickers,
        mandate=mandate,
    )

    # optimize_portfolio itself already called verify_solution internally and did not raise
    # (otherwise this call above would have raised) -- this explicit second call proves the
    # returned weights genuinely pass the same check, independent of that internal wiring.
    verify_solution(result.weights, mandate)


def test_optimize_portfolio_with_mandate_none_never_calls_verify_solution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`optimize_portfolio(mandate=None)` is completely unaffected by this ticket's change.

    `optimizer.verify_solution` is monkeypatched to unconditionally raise
    `PostSolveConstraintViolationError` -- if `optimize_portfolio` called it even once when
    `mandate is None`, this test would fail. It does not fail, proving the call is genuinely
    skipped, not merely absent from a manual code read.
    """

    def _always_raise(*args: object, **kwargs: object) -> None:
        raise PostSolveConstraintViolationError("verify_solution should not have been called")

    monkeypatch.setattr(optimizer, "verify_solution", _always_raise)

    tickers = ("A", "B")
    frame = pd.DataFrame({"A": [0.04, 0.01], "B": [0.01, 0.02]}, index=list(tickers))
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"A": 0.08, "B": 0.05})

    result = optimize_portfolio(
        mu=mu,
        sigma=sigma,
        objective=Objective.MIN_VOLATILITY,
        risk_free_rate=0.0,
        universe=tickers,
    )

    assert result.weights["A"] == pytest.approx(0.25, abs=1e-4)
    assert result.weights["B"] == pytest.approx(0.75, abs=1e-4)


def test_verify_solution_reads_from_evaluate_mandates_own_report_not_an_independent_scan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`verify_solution`'s violation decision comes from `evaluate_mandate`'s own
    `ComplianceReport.measured_value`/`.limit` numbers, not from a second, independent rule
    evaluation over the raw weights.

    Monkeypatches `optimizer.evaluate_mandate` to return a fabricated `ComplianceReport` whose
    numbers disagree with the real weights passed in: the real weights are fully compliant (both
    <= the mandate's own limit), but the fabricated report claims a breach with a large excess.
    `verify_solution` raises based on the fabricated report's own numbers -- proving it genuinely
    delegates to `evaluate_mandate`'s output rather than recomputing rule evaluation itself from
    `weights` directly (an independent reimplementation would have found no violation here, since
    the real weights are compliant).
    """
    mandate = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(
                id="MAX_A", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="A"
            ),
        ),
    )
    # The real weights are fully compliant: 0.20 <= 0.25.
    weights = Weights.for_universe(("A", "B"), {"A": 0.20, "B": 0.80})

    fabricated_evaluation = RuleEvaluation(
        rule_id="MAX_A",
        status=RuleStatus.BREACH,
        measured_value={"A": 10.0},  # disagrees with the real weights (0.20)
        limit=0.25,
        affected_tickers=("A",),
    )
    fabricated_report = ComplianceReport(
        mandate_id="test-mandate",
        rule_digest="fabricated-digest-for-test",
        evaluations=(fabricated_evaluation,),
    )

    def _fake_evaluate_mandate(spec: MandateSpec, w: Weights) -> ComplianceReport:
        return fabricated_report

    monkeypatch.setattr(optimizer, "evaluate_mandate", _fake_evaluate_mandate)

    with pytest.raises(PostSolveConstraintViolationError, match=r"measured=10\.0"):
        verify_solution(weights, mandate)


# =============================================================================
# BUILD_BACKLOG.md ticket 3.7b -- general infeasibility reporting
# =============================================================================
#
# Acceptance criterion (verbatim, AC-8 second sentence -- this ticket's own
# scope): "Any other solver infeasibility is reported as `MANDATE INFEASIBLE
# — NO COMPLIANT PORTFOLIO FOUND` with the active rules listed. Do not claim
# a minimal conflicting subset."


class _FakeInfeasibleResult:
    """A stand-in for `scipy.optimize.OptimizeResult` reporting SLSQP's own documented
    infeasibility exit mode: `status=4`, "Inequality constraints incompatible".
    """

    def __init__(self) -> None:
        self.success = False
        self.message = "Inequality constraints incompatible"
        self.status = 4
        self.nit = 7
        self.x = np.array([0.5, 0.5])
        self.fun = 999.0


def test_optimize_portfolio_raises_mandate_infeasible_with_the_exact_literal_text_and_every_active_rule(  # noqa: E501
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AC-8's own core witness (second sentence): a solver-reported infeasibility with no
    deterministic contradiction raises `MandateInfeasible` carrying the exact literal text
    `MANDATE INFEASIBLE — NO COMPLIANT PORTFOLIO FOUND` and every active rule.

    The mandate below (MAX_POSITION=0.60 wildcard, MIN_POSITION=0.00 wildcard) is, in reality,
    trivially feasible -- `scan_for_contradictions(mandate, tickers)` genuinely returns `()`
    for it (asserted directly below, as the premise this test depends on). Within the MVP-A
    grammar, `scan_for_contradictions`'s own three classes (inverted bounds, Sigma(lower) > 1,
    Sigma(upper) < 1) are exactly the necessary-and-sufficient feasibility condition for a
    box-constrained, sum-to-one linear system, so no genuinely-infeasible-yet-scan-clean
    mandate can be constructed within this grammar -- `scipy.optimize.minimize` is therefore
    monkeypatched to report SLSQP's own documented infeasibility exit mode directly, mirroring
    ticket 3.4's own established monkeypatch-`minimize` testing pattern (see this test module's
    own docstring, test 4).
    """
    tickers = ("A", "B")
    mandate = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(
                id="MAX_POSITION", type=RuleType.POSITION_UPPER_BOUND, limit=0.60, applies_to="*"
            ),
            MandateRule(
                id="MIN_POSITION", type=RuleType.POSITION_LOWER_BOUND, limit=0.00, applies_to="*"
            ),
        ),
    )
    assert scan_for_contradictions(mandate, tickers) == ()  # genuinely no deterministic finding

    frame = pd.DataFrame({"A": [0.04, 0.0], "B": [0.0, 0.02]}, index=list(tickers))
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"A": 0.08, "B": 0.05})

    def _fake_minimize(*args: Any, **kwargs: Any) -> _FakeInfeasibleResult:
        return _FakeInfeasibleResult()

    monkeypatch.setattr(optimizer, "minimize", _fake_minimize)

    with pytest.raises(MandateInfeasible) as excinfo:
        optimize_portfolio(
            mu=mu,
            sigma=sigma,
            objective=Objective.MIN_VOLATILITY,
            risk_free_rate=0.0,
            universe=tickers,
            mandate=mandate,
        )

    message = str(excinfo.value)
    assert "MANDATE INFEASIBLE — NO COMPLIANT PORTFOLIO FOUND" in message
    # Every active rule is named -- not just some.
    assert "id='MAX_POSITION'" in message
    assert "id='MIN_POSITION'" in message
    assert "type='position_upper_bound'" in message
    assert "type='position_lower_bound'" in message
    assert "limit=0.6" in message
    assert "limit=0.0" in message


def test_format_active_rules_names_every_rule_impartially_never_a_subset() -> None:
    """Direct, code-level proof of AC-8's "do not claim a minimal conflicting subset":
    `_format_active_rules` names every rule in `mandate.rules`, regardless of count, with no
    filtering/ranking/early-exit of any kind -- exercised directly, not merely inferred from
    an end-to-end test.
    """
    mandate = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(id="R1", type=RuleType.POSITION_UPPER_BOUND, limit=0.5, applies_to="A"),
            MandateRule(id="R2", type=RuleType.POSITION_LOWER_BOUND, limit=0.1, applies_to="B"),
            MandateRule(
                id="R3", type=RuleType.POSITION_UPPER_BOUND, limit=0.3, applies_to="*"
            ),
        ),
    )

    description = optimizer._format_active_rules(mandate)

    for rule in mandate.rules:
        assert f"id={rule.id!r}" in description
        assert f"type={rule.type.value!r}" in description
        assert f"limit={rule.limit!r}" in description
        assert f"applies_to={rule.applies_to!r}" in description
    # Every rule appears exactly once -- never collapsed to a subset.
    assert description.count("id=") == len(mandate.rules)


def test_optimize_portfolio_raises_mandate_infeasible_without_calling_minimize_when_scan_finds_a_contradiction(  # noqa: E501
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AC-8's first sentence, applied at `optimize_portfolio`'s own call boundary: a mandate
    `scan_for_contradictions` flags (inverted bounds: MAX_X=0.10 < MIN_X=0.20, both
    applies_to="X" -- the same hand-checked case as `test_mandate.py`'s
    `test_scan_detects_inverted_bounds_and_names_both_contradicting_rules`) never reaches
    `scipy.optimize.minimize` at all -- proven via an `assert_not_called()`-style spy,
    mirroring this codebase's established pattern (`test_market_data_yfinance_provider.py`,
    `test_invariant_no_silent_asset_loss.py`) -- and raises `MandateInfeasible` using the
    scan's own findings, not the generic no-known-cause literal text.
    """
    tickers = ("X", "Y")
    mandate = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(id="MAX_X", type=RuleType.POSITION_UPPER_BOUND, limit=0.10, applies_to="X"),
            MandateRule(id="MIN_X", type=RuleType.POSITION_LOWER_BOUND, limit=0.20, applies_to="X"),
        ),
    )
    findings = scan_for_contradictions(mandate, tickers)
    assert len(findings) == 1  # sanity-check the premise (hand-derived in test_mandate.py)

    frame = pd.DataFrame({"X": [0.04, 0.0], "Y": [0.0, 0.02]}, index=list(tickers))
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"X": 0.08, "Y": 0.05})

    minimize_spy = MagicMock(side_effect=AssertionError("minimize should not have been called"))
    monkeypatch.setattr(optimizer, "minimize", minimize_spy)

    with pytest.raises(MandateInfeasible) as excinfo:
        optimize_portfolio(
            mu=mu,
            sigma=sigma,
            objective=Objective.MIN_VOLATILITY,
            risk_free_rate=0.0,
            universe=tickers,
            mandate=mandate,
        )

    minimize_spy.assert_not_called()
    message = str(excinfo.value)
    assert "MANDATE INFEASIBLE — NO COMPLIANT PORTFOLIO FOUND" not in message
    assert "MAX_X" in message
    assert "MIN_X" in message


def test_optimize_portfolio_with_a_mandate_calls_scan_for_contradictions_before_minimize_and_proceeds_when_it_finds_nothing(  # noqa: E501
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The pre-solve scan is genuinely wired in (not merely present in source): spies on both
    `optimizer.scan_for_contradictions` and `optimizer.minimize` and confirms the scan is
    called exactly once, with `(mandate, tickers)` -- and, since it finds nothing for this
    well-formed mandate, the solve proceeds and `minimize` is still called exactly once,
    reproducing ticket 3.5's own already-reviewed end-to-end binding-mandate scenario exactly.
    """
    from portfolio_decision_engine.adapters.mandates import load_mandate

    a, b, c, d = Fraction(1, 100), Fraction(1, 50), Fraction(3, 100), Fraction(1, 25)
    tickers = ("A", "B", "C", "D")
    frame = pd.DataFrame(
        {
            "A": [float(a), 0.0, 0.0, 0.0],
            "B": [0.0, float(b), 0.0, 0.0],
            "C": [0.0, 0.0, float(c), 0.0],
            "D": [0.0, 0.0, 0.0, float(d)],
        },
        index=list(tickers),
    )
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"A": 0.10, "B": 0.08, "C": 0.06, "D": 0.04})
    mandate = load_mandate("balanced-mandate-v1")

    real_scan = optimizer.scan_for_contradictions
    scan_spy = MagicMock(wraps=real_scan)
    real_minimize = optimizer.minimize
    minimize_spy = MagicMock(wraps=real_minimize)
    monkeypatch.setattr(optimizer, "scan_for_contradictions", scan_spy)
    monkeypatch.setattr(optimizer, "minimize", minimize_spy)

    result = optimize_portfolio(
        mu=mu,
        sigma=sigma,
        objective=Objective.MIN_VOLATILITY,
        risk_free_rate=0.0,
        universe=tickers,
        mandate=mandate,
    )

    scan_spy.assert_called_once_with(mandate, tickers)
    minimize_spy.assert_called_once()
    assert result.diagnostics.converged is True
    for ticker in tickers:
        assert result.weights[ticker] == pytest.approx(0.25, abs=1e-4)


def test_optimize_portfolio_with_mandate_none_never_calls_scan_for_contradictions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`optimize_portfolio(mandate=None)` never calls `scan_for_contradictions` -- proven via
    an `assert_not_called()`-style spy, mirroring this module's existing
    `test_optimize_portfolio_with_mandate_none_never_calls_verify_solution` precedent.
    """
    scan_spy = MagicMock(
        side_effect=AssertionError("scan_for_contradictions should not have been called")
    )
    monkeypatch.setattr(optimizer, "scan_for_contradictions", scan_spy)

    tickers = ("A", "B")
    frame = pd.DataFrame({"A": [0.04, 0.01], "B": [0.01, 0.02]}, index=list(tickers))
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"A": 0.08, "B": 0.05})

    result = optimize_portfolio(
        mu=mu,
        sigma=sigma,
        objective=Objective.MIN_VOLATILITY,
        risk_free_rate=0.0,
        universe=tickers,
    )

    scan_spy.assert_not_called()
    assert result.weights["A"] == pytest.approx(0.25, abs=1e-4)
    assert result.weights["B"] == pytest.approx(0.75, abs=1e-4)


def test_optimize_portfolio_with_mandate_none_still_raises_optimizer_non_convergence_error_even_for_the_infeasibility_status(  # noqa: E501
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`mandate=None`: even SLSQP's own infeasibility-specific exit mode (`status=4`) still
    raises `OptimizerNonConvergenceError`, never `MandateInfeasible` -- there is no mandate to
    be infeasible against, so the new check must never fire without one.
    """
    tickers = ("A", "B")
    frame = pd.DataFrame({"A": [0.04, 0.0], "B": [0.0, 0.02]}, index=list(tickers))
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"A": 0.08, "B": 0.05})

    def _fake_minimize(*args: Any, **kwargs: Any) -> _FakeInfeasibleResult:
        return _FakeInfeasibleResult()

    monkeypatch.setattr(optimizer, "minimize", _fake_minimize)

    with pytest.raises(OptimizerNonConvergenceError, match="Inequality constraints incompatible"):
        optimize_portfolio(
            mu=mu,
            sigma=sigma,
            objective=Objective.MIN_VOLATILITY,
            risk_free_rate=0.0,
            universe=tickers,
        )


class _FakeNonConvergenceIterationLimitResult:
    """`.success=False` but with a non-infeasibility SLSQP exit mode (`status=9`, "Iteration
    limit reached") -- a non-convergence cause unrelated to feasibility.
    """

    def __init__(self) -> None:
        self.success = False
        self.message = "Iteration limit reached"
        self.status = 9
        self.nit = 100
        self.x = np.array([0.5, 0.5])
        self.fun = 1.23


def test_optimize_portfolio_still_raises_optimizer_non_convergence_error_for_a_non_infeasibility_status_when_mandate_is_present(  # noqa: E501
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A mandate-constrained solve whose SLSQP result reports a non-infeasibility exit mode
    (`status=9`, "Iteration limit reached") still raises `OptimizerNonConvergenceError`, not
    `MandateInfeasible` -- proving the two exception types are genuinely distinguished by
    SLSQP's own status code, not conflated merely because a mandate happens to be present.
    """
    tickers = ("A", "B")
    mandate = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(
                id="MAX_POSITION", type=RuleType.POSITION_UPPER_BOUND, limit=0.60, applies_to="*"
            ),
            MandateRule(
                id="MIN_POSITION", type=RuleType.POSITION_LOWER_BOUND, limit=0.00, applies_to="*"
            ),
        ),
    )
    assert scan_for_contradictions(mandate, tickers) == ()

    frame = pd.DataFrame({"A": [0.04, 0.0], "B": [0.0, 0.02]}, index=list(tickers))
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"A": 0.08, "B": 0.05})

    def _fake_minimize(*args: Any, **kwargs: Any) -> _FakeNonConvergenceIterationLimitResult:
        return _FakeNonConvergenceIterationLimitResult()

    monkeypatch.setattr(optimizer, "minimize", _fake_minimize)

    with pytest.raises(OptimizerNonConvergenceError, match="Iteration limit reached"):
        optimize_portfolio(
            mu=mu,
            sigma=sigma,
            objective=Objective.MIN_VOLATILITY,
            risk_free_rate=0.0,
            universe=tickers,
            mandate=mandate,
        )
