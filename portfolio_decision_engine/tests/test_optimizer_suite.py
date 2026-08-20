"""BUILD_BACKLOG.md ticket 3.8 -- the curated optimizer/mandate test suite.

Acceptance criterion (verbatim): "Convergence, boundary behaviour, all
three contradiction classes, general infeasibility, post-solve
verification."

TECH_SPEC.md §7: "The suite is a deliverable, not scaffolding. Test names
are read by reviewers; they are written as sentences." Mirroring ticket
1.9's own precedent (`tests/test_financial_suite.py`), this module is one
legible, reviewer-facing home for exactly the five capabilities AC-3.8
names, each with its own dedicated, sentence-named test and (where
feasible) its own hand-derived reference value shown in its docstring.

This file is deliberately **not** a re-export or thin wrapper around
`test_optimizer.py` / `test_mandate.py` / `test_invariant_no_silent_
mandate_relaxation.py` -- every fixture below is fresh (different tickers,
different numbers) from those files' own equivalent scenarios, mirroring
`test_financial_suite.py`'s own "fresh, self-contained worked example"
discipline. It is the curated summary of the five specific capabilities
BUILD_BACKLOG.md ticket 3.8 names, not a replacement for the exhaustive,
ticket-by-ticket coverage, which stays exactly as it is:

  - the implementation under test lives in `domain/optimizer.py` (tickets
    3.4, 3.5, 3.6, 3.7b) and `domain/mandate.py` (tickets 3.1, 3.2, 3.3,
    3.5, 3.7a, 3.7c);
  - the exhaustive, ticket-by-ticket test coverage lives in
    `tests/test_optimizer.py` (30 tests), `tests/test_mandate.py`
    (86 tests), and the dedicated invariant proof
    `tests/test_invariant_no_silent_mandate_relaxation.py` (14 tests).

The five capabilities, each covered by at least one dedicated test below:

  1. Convergence -- a small analytic case where `optimize_portfolio`'s
     result agrees with a closed-form solution (ticket 3.4).
  2. Boundary behaviour -- a mandate cap forcing the optimum away from its
     unconstrained value, landing exactly at the cap (ticket 3.5).
  3. All three contradiction classes -- inverted bounds, Sigma(lower
     bounds) > 1, Sigma(upper bounds) < 1 -- each pre-empting a solve,
     proven via a `minimize`-spy (ticket 3.7a).
  4. General infeasibility -- the solver-reports-infeasible-with-no-
     deterministic-contradiction path (SLSQP `status == 4`), including
     that the `MandateInfeasible` message lists every active rule and
     never claims a minimal conflicting subset (ticket 3.7b).
  5. Post-solve verification -- a genuine constraint violation on an
     already-"solved" portfolio raises `PostSolveConstraintViolationError`
     rather than being silently returned (ticket 3.6).
"""

from __future__ import annotations

from fractions import Fraction
from typing import Any
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest

from portfolio_decision_engine.domain import optimizer
from portfolio_decision_engine.domain.analytics import CovarianceMatrix, ExpectedReturns
from portfolio_decision_engine.domain.mandate import (
    ContradictionClass,
    MandateRule,
    MandateSpec,
    RuleType,
    scan_for_contradictions,
)
from portfolio_decision_engine.domain.optimizer import (
    MandateInfeasible,
    Objective,
    PostSolveConstraintViolationError,
    optimize_portfolio,
    verify_solution,
)
from portfolio_decision_engine.domain.portfolio import Weights


def _covariance_matrix_from_frame(frame: pd.DataFrame) -> CovarianceMatrix:
    """Directly construct a `CovarianceMatrix` from an already-built symmetric frame.

    Bypasses `covariance_matrix()`'s Ledoit-Wolf estimation -- this suite
    needs exact, hand-controlled Sigma matrices for closed-form checks, not
    an estimate from a synthetic return sample. Mirrors `test_optimizer.py`
    and `test_invariant_no_silent_mandate_relaxation.py`'s own identically
    named helper, redefined locally so this file stays self-contained.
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


def _never_calls_minimize_spy() -> MagicMock:
    """A `scipy.optimize.minimize` stand-in that fails the test loudly if it is ever called.

    Mirrors `test_optimizer.py`'s and `test_invariant_no_silent_mandate_
    relaxation.py`'s own established pattern for proving pre-solve
    pre-emption is genuine, not merely asserted.
    """
    return MagicMock(
        side_effect=AssertionError(
            "scipy.optimize.minimize must never be called for a pre-solve-decidable "
            "contradictory mandate"
        )
    )


# ============================================================================
# 1. Convergence (ticket 3.4) -- a fresh closed-form minimum-variance case
# ============================================================================


def test_min_volatility_converges_to_a_fresh_closed_form_minimum_variance_solution() -> None:
    """`optimize_portfolio(objective=MIN_VOLATILITY)` agrees with a closed-form solution.

    Sigma = [[0.09, 0.02],
             [0.02, 0.05]]   (tickers P, Q)

    A genuine (positive-definite) covariance matrix: det =
    0.09*0.05 - 0.02^2 = 0.0045 - 0.0004 = 0.0041 > 0, both diagonal
    entries positive.

    Closed-form **unconstrained** global-minimum-variance portfolio:

        w* = (Sigma^-1 . 1) / (1^T . Sigma^-1 . 1)

    Hand-derived below via exact `Fraction` arithmetic (independent of the
    SLSQP implementation under test), using the standard 2x2 inverse
    formula for `[[a, b], [b, d]]`:

        [[a, b], [b, d]]^-1 = (1/det) * [[d, -b], [-b, a]],  det = a*d - b^2

        a = 9/100, b = 2/100, d = 5/100   (== 0.09, 0.02, 0.05)
        det = a*d - b^2 = 45/10000 - 4/10000 = 41/10000

        Sigma^-1 . [1, 1]^T = [(d - b)/det, (a - b)/det]
                            = [(3/100)/(41/10000), (7/100)/(41/10000)]
                            = [300/41, 700/41]

        sum = 1000/41

        w* = [ (300/41)/(1000/41), (700/41)/(1000/41) ] = [300/1000, 700/1000]
           = [0.3, 0.7]

    Both components of w* are already >= 0 -- the long-only constraint is
    not binding at this unconstrained optimum -- so the SLSQP-constrained
    `MIN_VOLATILITY` solution must converge to this same point.
    """
    a, b, d = Fraction(9, 100), Fraction(2, 100), Fraction(5, 100)
    det = a * d - b * b
    assert det == Fraction(41, 10000)  # sanity-check the hand derivation itself

    sigma_inv_ones = [(d - b) / det, (a - b) / det]
    total = sigma_inv_ones[0] + sigma_inv_ones[1]
    w_star = [sigma_inv_ones[0] / total, sigma_inv_ones[1] / total]

    assert w_star == [Fraction(3, 10), Fraction(7, 10)]  # == [0.3, 0.7]

    tickers = ("P", "Q")
    frame = pd.DataFrame(
        {"P": [float(a), float(b)], "Q": [float(b), float(d)]},
        index=list(tickers),
    )
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"P": 0.07, "Q": 0.11})  # unused by MIN_VOLATILITY

    result = optimize_portfolio(
        mu=mu,
        sigma=sigma,
        objective=Objective.MIN_VOLATILITY,
        risk_free_rate=0.0,
        universe=tickers,
    )

    assert result.diagnostics.converged is True
    assert result.weights["P"] == pytest.approx(0.3, abs=1e-3)
    assert result.weights["Q"] == pytest.approx(0.7, abs=1e-3)
    assert result.weights["P"] + result.weights["Q"] == pytest.approx(1.0, abs=1e-9)


def test_max_sharpe_converges_to_a_fresh_closed_form_tangency_solution() -> None:
    """`optimize_portfolio(objective=MAX_SHARPE)` agrees with a closed-form solution.

    Two uncorrelated tickers M, N. `risk_free_rate = 0.05`. M's expected
    return exactly equals `risk_free_rate` (excess return of exactly zero);
    N's expected return is `0.09` (excess return `0.04 > 0`). For any
    portfolio mixing an asset with zero excess return and an asset with
    positive excess return, adding any weight to the zero-excess asset
    strictly dilutes the numerator of the Sharpe ratio while still adding
    variance (uncorrelated, so no diversification benefit against a
    zero-mean-excess asset can improve the ratio) -- the closed-form
    tangency portfolio is full concentration into N: w* = (0.0, 1.0).
    """
    tickers = ("M", "N")
    frame = pd.DataFrame(
        {"M": [0.02, 0.0], "N": [0.0, 0.03]},
        index=list(tickers),
    )
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"M": 0.05, "N": 0.09})
    risk_free_rate = 0.05

    result = optimize_portfolio(
        mu=mu,
        sigma=sigma,
        objective=Objective.MAX_SHARPE,
        risk_free_rate=risk_free_rate,
        universe=tickers,
    )

    assert result.diagnostics.converged is True
    assert result.weights["M"] == pytest.approx(0.0, abs=5e-3)
    assert result.weights["N"] == pytest.approx(1.0, abs=5e-3)


# ============================================================================
# 2. Boundary behaviour (ticket 3.5) -- a mandate cap forces the optimum
#    away from its unconstrained value, landing exactly at the cap
# ============================================================================


def test_a_specific_ticker_position_cap_forces_the_optimum_away_from_its_unconstrained_value_landing_exactly_at_the_cap() -> (  # noqa: E501
    None
):
    """`merged_position_bounds` (ticket 3.5) genuinely constrains a solve, at the boundary.

    Two uncorrelated tickers R, S with variances 0.01 and 0.09
    respectively. The closed-form UNCONSTRAINED global-minimum-variance
    weight for a diagonal Sigma is `w_i ~ 1/sigma_i^2` (hand-derived below
    via exact `Fraction` arithmetic, independent of SLSQP):

        1/0.01 = 100, 1/0.09 = 100/9
        sum = 100 + 100/9 = 1000/9
        w_R = 100 / (1000/9) = 900/1000 = 9/10 = 0.9

    A mandate applying `MAX_POSITION=0.60` to ticker R ONLY (a
    specific-ticker rule, not a wildcard) makes 0.9 infeasible. Portfolio
    variance as a function of `a = w_R` (with `w_S = 1 - a`) is
    `var(a) = 0.01*a^2 + 0.09*(1-a)^2`, a convex parabola whose vertex
    (the unconstrained optimum) sits at `a* = 0.9`. Restricted to
    `a in [0.0, 0.6]`, `var(a)` is strictly decreasing on that entire
    interval (moving toward, but never reaching, the vertex at 0.9) --
    so the constrained minimum is at the right endpoint of the feasible
    interval, `a = 0.6`, exactly the mandate's own cap. This is a genuine
    boundary solution, not an incidental one: `S`'s own weight is then
    forced to exactly `0.4` by the fully-invested constraint alone.
    """
    var_r, var_s = Fraction(1, 100), Fraction(9, 100)
    inv_var_r, inv_var_s = 1 / var_r, 1 / var_s
    assert (inv_var_r, inv_var_s) == (Fraction(100), Fraction(100, 9))
    total = inv_var_r + inv_var_s
    assert total == Fraction(1000, 9)
    unconstrained_w_r = inv_var_r / total
    assert unconstrained_w_r == Fraction(9, 10)  # == 0.9
    assert float(unconstrained_w_r) > 0.60  # genuinely violates the mandate's own cap

    tickers = ("R", "S")
    frame = pd.DataFrame(
        {"R": [float(var_r), 0.0], "S": [0.0, float(var_s)]},
        index=list(tickers),
    )
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"R": 0.06, "S": 0.10})  # unused by MIN_VOLATILITY

    mandate = MandateSpec(
        mandate_id="boundary-behaviour-mandate",
        rules=(
            MandateRule(
                id="MAX_R", type=RuleType.POSITION_UPPER_BOUND, limit=0.60, applies_to="R"
            ),
        ),
    )

    result = optimize_portfolio(
        mu=mu,
        sigma=sigma,
        objective=Objective.MIN_VOLATILITY,
        risk_free_rate=0.0,
        universe=tickers,
        mandate=mandate,
    )

    assert result.diagnostics.converged is True
    assert result.weights["R"] == pytest.approx(0.60, abs=1e-4)
    assert result.weights["S"] == pytest.approx(0.40, abs=1e-4)
    # Genuinely at the boundary, never over it.
    assert result.weights["R"] <= 0.60 + 1e-6


# ============================================================================
# 3. All three deterministic contradiction classes (ticket 3.7a) -- each
#    pre-empts a solve, proven via a minimize-spy
# ============================================================================


def _mu_sigma_for(tickers: tuple[str, ...]) -> tuple[ExpectedReturns, CovarianceMatrix]:
    """A diagonal, genuinely positive-definite Sigma plus a companion mu for `tickers`.

    The exact numeric optimum is irrelevant to every test in this section
    -- each mandate below is contradictory by construction, so no solve is
    ever genuinely reachable; these fixtures exist only so `optimize_
    portfolio`'s own preliminary `UniverseMismatch` checks pass before the
    contradiction scan runs.
    """
    n = len(tickers)
    frame = pd.DataFrame(
        np.eye(n, dtype=float) * 0.02,
        index=list(tickers),
        columns=list(tickers),
    )
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({ticker: 0.05 + 0.01 * i for i, ticker in enumerate(tickers)})
    return mu, sigma


def test_inverted_bounds_pre_empts_the_solve_and_names_the_two_contradicting_rules(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Class 1: `INVERTED_BOUNDS`. A specific-ticker MAX below a specific-ticker MIN.

    Hand check: `MAX_Z=0.15` and `MIN_Z=0.35`, both `applies_to="Z"`, merge
    to `(lower=0.35, upper=0.15)` -- inverted, since `0.35 > 0.15`.
    """
    tickers = ("Z", "W")
    mandate = MandateSpec(
        mandate_id="inverted-bounds-suite-mandate",
        rules=(
            MandateRule(id="MAX_Z", type=RuleType.POSITION_UPPER_BOUND, limit=0.15, applies_to="Z"),
            MandateRule(id="MIN_Z", type=RuleType.POSITION_LOWER_BOUND, limit=0.35, applies_to="Z"),
        ),
    )
    findings = scan_for_contradictions(mandate, tickers)
    assert len(findings) == 1  # sanity-check the premise
    assert findings[0].contradiction_class is ContradictionClass.INVERTED_BOUNDS
    assert set(findings[0].rule_ids) == {"MAX_Z", "MIN_Z"}

    mu, sigma = _mu_sigma_for(tickers)
    minimize_spy = _never_calls_minimize_spy()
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
    assert "MAX_Z" in message
    assert "MIN_Z" in message


def test_sum_of_lower_bounds_exceeding_one_pre_empts_the_solve(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Class 2: `SUM_OF_LOWER_BOUNDS_EXCEEDS_ONE`. A wildcard floor over four tickers.

    Hand check: `MIN_POSITION=0.26` applied to all four tickers ->
    Sigma(lower) = 0.26 * 4 = 1.04 > 1.0 -- even holding every ticker at
    its own minimum floor already over-allocates the portfolio beyond
    100%, a genuine, decidable-without-solving infeasibility.
    """
    tickers = ("T1", "T2", "T3", "T4")
    mandate = MandateSpec(
        mandate_id="over-committed-floor-suite-mandate",
        rules=(
            MandateRule(
                id="MIN_POSITION", type=RuleType.POSITION_LOWER_BOUND, limit=0.26, applies_to="*"
            ),
        ),
    )
    findings = scan_for_contradictions(mandate, tickers)
    assert len(findings) == 1  # sanity-check the premise
    assert findings[0].contradiction_class is ContradictionClass.SUM_OF_LOWER_BOUNDS_EXCEEDS_ONE
    assert findings[0].computed_sum == pytest.approx(1.04)
    # The specific contradicting rule is named both on the finding's own structured
    # rule_ids field, and interpolated into its free-text description (AC-8's "naming
    # the contradicting rules"), mirroring the INVERTED_BOUNDS class above.
    assert findings[0].rule_ids == ("MIN_POSITION",)
    assert "MIN_POSITION" in findings[0].description

    mu, sigma = _mu_sigma_for(tickers)
    minimize_spy = _never_calls_minimize_spy()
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
    assert ContradictionClass.SUM_OF_LOWER_BOUNDS_EXCEEDS_ONE.value in message
    # The MandateInfeasible message itself -- not merely the finding's structured
    # rule_ids field -- names the specific contradicting rule id (AC-8).
    assert "MIN_POSITION" in message


def test_sum_of_upper_bounds_below_one_pre_empts_the_solve(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Class 3: `SUM_OF_UPPER_BOUNDS_BELOW_ONE`. A wildcard ceiling over four tickers.

    Hand check: `MAX_POSITION=0.24` applied to all four tickers ->
    Sigma(upper) = 0.24 * 4 = 0.96 < 1.0 -- even holding every ticker at
    its own maximum ceiling still cannot reach full investment, a genuine,
    decidable-without-solving infeasibility.
    """
    tickers = ("T1", "T2", "T3", "T4")
    mandate = MandateSpec(
        mandate_id="under-committed-ceiling-suite-mandate",
        rules=(
            MandateRule(
                id="MAX_POSITION", type=RuleType.POSITION_UPPER_BOUND, limit=0.24, applies_to="*"
            ),
        ),
    )
    findings = scan_for_contradictions(mandate, tickers)
    assert len(findings) == 1  # sanity-check the premise
    assert findings[0].contradiction_class is ContradictionClass.SUM_OF_UPPER_BOUNDS_BELOW_ONE
    assert findings[0].computed_sum == pytest.approx(0.96)
    # The specific contradicting rule is named both on the finding's own structured
    # rule_ids field, and interpolated into its free-text description (AC-8's "naming
    # the contradicting rules"), mirroring the INVERTED_BOUNDS class above.
    assert findings[0].rule_ids == ("MAX_POSITION",)
    assert "MAX_POSITION" in findings[0].description

    mu, sigma = _mu_sigma_for(tickers)
    minimize_spy = _never_calls_minimize_spy()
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
    assert ContradictionClass.SUM_OF_UPPER_BOUNDS_BELOW_ONE.value in message
    # The MandateInfeasible message itself -- not merely the finding's structured
    # rule_ids field -- names the specific contradicting rule id (AC-8).
    assert "MAX_POSITION" in message


# ============================================================================
# 4. General infeasibility (ticket 3.7b) -- solver-reported infeasibility
#    with no deterministic contradiction; every active rule is named, no
#    minimal-subset claim is made
# ============================================================================


class _FakeSlsqpInequalityConstraintsIncompatibleResult:
    """A stand-in for `scipy.optimize.OptimizeResult` reporting SLSQP's own documented
    infeasibility exit mode: `status=4`, "Inequality constraints incompatible".
    """

    def __init__(self) -> None:
        self.success = False
        self.message = "Inequality constraints incompatible"
        self.status = 4
        self.nit = 11
        self.x = np.array([0.5, 0.5])
        self.fun = 999.0


def test_general_infeasibility_lists_every_active_rule_and_never_claims_a_minimal_conflicting_subset(  # noqa: E501
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AC-8's second sentence: solver-reported infeasibility with no deterministic contradiction.

    The mandate below (`MAX_POSITION=0.55` wildcard, `MIN_POSITION=0.05`
    wildcard, over two tickers) is, in reality, trivially feasible --
    `scan_for_contradictions` genuinely returns `()` for it (asserted
    below as the premise this test depends on: Sigma(lower)=0.10 < 1.0,
    Sigma(upper)=1.10 > 1.0, no inverted bound). Within the MVP-A grammar,
    `scan_for_contradictions`'s three classes are exactly the
    necessary-and-sufficient feasibility condition for this box-
    constrained, sum-to-one linear system, so no genuinely infeasible-yet-
    scan-clean mandate can be constructed within this grammar --
    `scipy.optimize.minimize` is monkeypatched to report SLSQP's own
    documented infeasibility exit mode directly, mirroring ticket 3.4's
    own established monkeypatch-`minimize` testing pattern.
    """
    tickers = ("A", "B")
    mandate = MandateSpec(
        mandate_id="general-infeasibility-suite-mandate",
        rules=(
            MandateRule(
                id="MAX_POSITION", type=RuleType.POSITION_UPPER_BOUND, limit=0.55, applies_to="*"
            ),
            MandateRule(
                id="MIN_POSITION", type=RuleType.POSITION_LOWER_BOUND, limit=0.05, applies_to="*"
            ),
        ),
    )
    assert scan_for_contradictions(mandate, tickers) == ()  # genuinely no deterministic finding

    frame = pd.DataFrame({"A": [0.04, 0.0], "B": [0.0, 0.02]}, index=list(tickers))
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({"A": 0.08, "B": 0.05})

    def _fake_minimize(
        *args: Any, **kwargs: Any
    ) -> _FakeSlsqpInequalityConstraintsIncompatibleResult:
        return _FakeSlsqpInequalityConstraintsIncompatibleResult()

    monkeypatch.setattr(optimizer, "minimize", _fake_minimize)

    result = None
    with pytest.raises(MandateInfeasible) as excinfo:
        result = optimize_portfolio(
            mu=mu,
            sigma=sigma,
            objective=Objective.MIN_VOLATILITY,
            risk_free_rate=0.0,
            universe=tickers,
            mandate=mandate,
        )

    assert result is None  # no OptimizationResult was ever assigned

    message = str(excinfo.value)
    assert "MANDATE INFEASIBLE — NO COMPLIANT PORTFOLIO FOUND" in message

    # Every active rule is named -- not a subset. Proven by exact field
    # presence per rule AND by an occurrence count that equals the total
    # number of rules (mirroring test_optimizer.py's own
    # test_format_active_rules_names_every_rule_impartially_never_a_subset).
    for rule in mandate.rules:
        assert f"id={rule.id!r}" in message
        assert f"type={rule.type.value!r}" in message
        assert f"limit={rule.limit!r}" in message
        assert f"applies_to={rule.applies_to!r}" in message
    assert message.count("id=") == len(mandate.rules)


# ============================================================================
# 5. Post-solve verification (ticket 3.6) -- a genuine constraint violation
#    on an already-"solved" portfolio raises, rather than being returned
# ============================================================================


def test_a_genuine_post_solve_constraint_violation_raises_rather_than_being_silently_returned() -> (
    None
):
    """MVP_SPEC.md AC-6, verbatim: "a solution violating its own constraints raises rather than
    returning."

    A hand-built `Weights` standing in for an already-"solved" portfolio,
    genuinely breaching a wildcard `MAX_POSITION=0.30` rule by a real,
    non-trivial margin (ticker `K` at `0.55`, excess `0.25`, far beyond
    any plausible solver-noise tolerance) raises
    `PostSolveConstraintViolationError` naming the violated rule, the
    ticker, the measured value, the limit, and the excess -- rather than
    `verify_solution` returning silently and the caller treating the
    portfolio as compliant.
    """
    mandate = MandateSpec(
        mandate_id="post-solve-verification-suite-mandate",
        rules=(
            MandateRule(
                id="MAX_POSITION", type=RuleType.POSITION_UPPER_BOUND, limit=0.30, applies_to="*"
            ),
        ),
    )
    weights = Weights.for_universe(("J", "K"), {"J": 0.45, "K": 0.55})

    with pytest.raises(PostSolveConstraintViolationError) as excinfo:
        verify_solution(weights, mandate)

    message = str(excinfo.value)
    assert "MAX_POSITION" in message
    assert "'K'" in message
    assert "0.55" in message
    assert "0.3" in message


def test_a_compliant_solved_portfolio_passes_post_solve_verification_without_raising() -> None:
    """Control: a portfolio that genuinely satisfies its own mandate passes verification silently
    -- proving the raise above is about a genuine violation specifically, not a blanket "always
    raises" defect that would make it vacuously true.

    Four tickers, each at 0.25 -- every ticker sits strictly under the same
    `MAX_POSITION=0.30` wildcard cap the violation test above uses.
    """
    mandate = MandateSpec(
        mandate_id="post-solve-verification-suite-mandate",
        rules=(
            MandateRule(
                id="MAX_POSITION", type=RuleType.POSITION_UPPER_BOUND, limit=0.30, applies_to="*"
            ),
        ),
    )
    weights = Weights.for_universe(
        ("J", "K", "L", "M"), {"J": 0.25, "K": 0.25, "L": 0.25, "M": 0.25}
    )

    verify_solution(weights, mandate)  # must not raise
