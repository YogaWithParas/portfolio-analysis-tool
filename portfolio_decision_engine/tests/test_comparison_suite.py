"""BUILD_BACKLOG.md ticket 4.9 -- the curated STAGE 7 COMPARE suite.

Acceptance criterion (verbatim): "Turnover matches a worked example;
convention-identity assertion in place (AC-7)".

TECH_SPEC.md §7: "The suite is a deliverable, not scaffolding. Test names
are read by reviewers; they are written as sentences." Mirroring ticket
1.9's (`test_financial_suite.py`), 3.8's (`test_optimizer_suite.py`) and
4.6's (`test_golden_determinism.py`) own precedent, this module is the
curated, standalone, reviewer-legible home for STAGE 7 COMPARE's own
acceptance criterion, not a re-implementation of the mechanism it proves.

--- What this ticket found already built (ticket 4.3) ------------------

`domain/comparison.py`'s `Trade`/`TradeList`/`build_trade_list`/
`ComparisonResult`/`compare_portfolios` and `pipeline/stages.py`'s
`_stage_compare` already implement every noun this ticket's own headline
names -- weight diff, trade list, one-way turnover, before/after
analytics, proposed compliance -- and `tests/test_comparison.py` (ticket
4.3) already proves a hand-verified turnover/trade-list worked example
and AC-7's structural, signature-level claim (`compare_portfolios` takes
exactly one `mu`/one `sigma`). `tests/test_stages.py` (ticket 4.3)
already exercises STAGE 7's full pipeline wiring end-to-end against the
real fixture, including the orchestration-level AC-7 identity guard
firing FAIL on a deliberately mismatched `mu` reference. None of that is
duplicated here -- see each test below's own docstring for exactly which
existing test it is deliberately not re-proving.

This module's own, genuinely new job is narrower: (a) one *fresh*,
independently `fractions.Fraction`-verified turnover worked example,
distinct from ticket 4.3's own fixture; (b) before/after analytics
(current vs. proposed expected return / volatility / Sharpe /
concentration) proven, in one place, to be genuinely computed AND
genuinely different where the portfolios differ, against a fresh
hand-derived reference (mirroring `test_financial_suite.py`'s own
"exact `Fraction`, sanity-checked, then `math.sqrt`" discipline); (c)
proposed compliance proven, against the real fixture, to be a genuine,
independent `ComplianceReport` evaluated for OPTIMIZE's *proposed*
weights (not a copy of CHECK_MANDATE's current-portfolio report); and
(d) AC-7's convention-identity claim proven at the level ticket 4.3's own
existing tests do not reach -- that `_stage_compare`, in a real,
un-mocked `run_full_pipeline` execution, actually passes TRANSFORM's own
`mu`/`sigma` object references through to `compare_portfolios`, not
merely that the orchestration-level guard *would* fire FAIL if fed a
hand-built mismatch (`test_stages.py`'s existing proof) and not merely
that the isolated function's own signature structurally cannot be misused
(`test_comparison.py`'s existing proof).
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from fractions import Fraction

import pandas as pd
import pytest

from portfolio_decision_engine.adapters.fixtures import (
    DEFAULT_SAMPLE_BALANCED_PANEL_PATH,
    FixtureProvider,
)
from portfolio_decision_engine.domain.analytics import CovarianceMatrix, ExpectedReturns
from portfolio_decision_engine.domain.comparison import build_trade_list, compare_portfolios
from portfolio_decision_engine.domain.mandate import ComplianceReport, RuleStatus
from portfolio_decision_engine.domain.optimizer import Objective
from portfolio_decision_engine.domain.portfolio import Weights
from portfolio_decision_engine.pipeline import stages as stages_module
from portfolio_decision_engine.pipeline.stages import run_full_pipeline

# =============================================================================
# 1. Weight diff / trade list / one-way turnover -- a fresh worked example
#    (TECH_SPEC.md §7's "turnover matches a worked example"; distinct
#    fixture from ticket 4.3's own AAPL/MSFT/GOOG example in
#    test_comparison.py).
# =============================================================================


def test_build_trade_list_turnover_matches_a_fresh_hand_computed_worked_example() -> None:
    """Fresh worked example (AMZN/NFLX/TSLA), independently verified with `fractions.Fraction`.

    current: AMZN=0.5, NFLX=0.3, TSLA=0.2
    proposed: AMZN=0.2, NFLX=0.45, TSLA=0.35

    Deltas (proposed - current), as exact `Fraction`:
        AMZN: 1/5 - 1/2   = -3/10  (SELL)
        NFLX: 9/20 - 3/10 =  3/20  (BUY)
        TSLA: 7/20 - 1/5  =  3/20  (BUY)

    sum(|delta|) = 3/10 + 3/20 + 3/20 = 12/20 = 3/5
    turnover (TURNOVER_ONE_WAY = 0.5 * sum(|delta|)) = 1/2 * 3/5 = 3/10 = 0.3

    Ordered by |delta| descending: AMZN (0.3) first; NFLX and TSLA tie at
    0.15 -- broken by ticker alphabetical order (NFLX < TSLA), per
    `TradeList`'s own documented tie-break rule.
    """
    current = Weights({"AMZN": 0.5, "NFLX": 0.3, "TSLA": 0.2})
    proposed = Weights({"AMZN": 0.2, "NFLX": 0.45, "TSLA": 0.35})

    exact_delta_amzn = Fraction(1, 5) - Fraction(1, 2)
    exact_delta_nflx = Fraction(9, 20) - Fraction(3, 10)
    exact_delta_tsla = Fraction(7, 20) - Fraction(1, 5)
    assert exact_delta_amzn == Fraction(-3, 10)
    assert exact_delta_nflx == Fraction(3, 20)
    assert exact_delta_tsla == Fraction(3, 20)

    exact_abs_sum = abs(exact_delta_amzn) + abs(exact_delta_nflx) + abs(exact_delta_tsla)
    assert exact_abs_sum == Fraction(3, 5)
    exact_turnover = Fraction(1, 2) * exact_abs_sum
    assert exact_turnover == Fraction(3, 10)
    reference_turnover = float(exact_turnover)

    trade_list = build_trade_list(current, proposed)

    assert trade_list.turnover == pytest.approx(reference_turnover, abs=1e-12)
    assert [trade.ticker for trade in trade_list.trades] == ["AMZN", "NFLX", "TSLA"]

    by_ticker = {trade.ticker: trade for trade in trade_list.trades}
    assert by_ticker["AMZN"].direction == "SELL"
    assert by_ticker["AMZN"].delta_weight == pytest.approx(float(exact_delta_amzn), abs=1e-12)
    assert by_ticker["NFLX"].direction == "BUY"
    assert by_ticker["NFLX"].delta_weight == pytest.approx(float(exact_delta_nflx), abs=1e-12)
    assert by_ticker["TSLA"].direction == "BUY"
    assert by_ticker["TSLA"].delta_weight == pytest.approx(float(exact_delta_tsla), abs=1e-12)


# =============================================================================
# 2. Before/after analytics -- genuinely computed, genuinely different
#    where the portfolios differ (a fresh AAPL/MSFT scenario; independent
#    Fraction/math.sqrt reference, mirroring test_financial_suite.py's own
#    AC-4 discipline).
# =============================================================================


def _analytics_mu() -> ExpectedReturns:
    return ExpectedReturns({"AAPL": 0.12, "MSFT": 0.08})


def _analytics_sigma() -> CovarianceMatrix:
    frame = pd.DataFrame(
        [[0.04, 0.006], [0.006, 0.01]],
        index=["AAPL", "MSFT"],
        columns=["AAPL", "MSFT"],
    )
    return CovarianceMatrix(
        frame,
        shrinkage_intensity=0.0,
        condition_number=1.0,
        smallest_eigenvalue=0.0,
        is_symmetric=True,
        is_psd=True,
    )


def test_compare_portfolios_before_after_analytics_are_genuinely_computed_and_differ() -> None:
    """AAPL/MSFT, current=(0.8, 0.2) vs. proposed=(0.5, 0.5); risk_free_rate=0.02.

    Expected return, as exact `Fraction` (mu: AAPL=3/25, MSFT=2/25):
        current: 4/5*3/25 + 1/5*2/25 = 14/125 = 0.112
        proposed: 1/2*3/25 + 1/2*2/25 = 1/10   = 0.100

    Variance w^T.Sigma.w, as exact `Fraction`
    (Sigma: AAPL var=1/25, MSFT var=1/100, cov=3/500):
        current:  349/12500 = 0.02792
        proposed: 31/2000   = 0.0155
    volatility = sqrt(variance) -- irrational; computed independently via
    `math.sqrt`, never by calling the implementation.

    Sharpe = (expected_return - 0.02) / volatility.

    Concentration (HHI = sum(w_i^2), effective_n = 1/HHI):
        current:  HHI = 16/25 + 1/25 = 17/25 = 0.68, effective_n = 25/17
        proposed: HHI = 1/4 + 1/4    = 1/2   = 0.50, effective_n = 2.0
    """
    current = Weights({"AAPL": 0.8, "MSFT": 0.2})
    proposed = Weights({"AAPL": 0.5, "MSFT": 0.5})
    mu = _analytics_mu()
    sigma = _analytics_sigma()
    risk_free_rate = 0.02

    exact_current_return = Fraction(4, 5) * Fraction(3, 25) + Fraction(1, 5) * Fraction(2, 25)
    exact_proposed_return = Fraction(1, 2) * Fraction(3, 25) + Fraction(1, 2) * Fraction(2, 25)
    assert exact_current_return == Fraction(14, 125)
    assert exact_proposed_return == Fraction(1, 10)

    exact_current_variance = Fraction(349, 12500)
    exact_proposed_variance = Fraction(31, 2000)
    # Sanity-check the hand derivation shown in this test's own docstring.
    sigma_w_current_aapl = Fraction(1, 25) * Fraction(4, 5) + Fraction(3, 500) * Fraction(1, 5)
    sigma_w_current_msft = Fraction(3, 500) * Fraction(4, 5) + Fraction(1, 100) * Fraction(1, 5)
    assert Fraction(4, 5) * sigma_w_current_aapl + Fraction(1, 5) * sigma_w_current_msft == (
        exact_current_variance
    )
    sigma_w_proposed_aapl = Fraction(1, 25) * Fraction(1, 2) + Fraction(3, 500) * Fraction(1, 2)
    sigma_w_proposed_msft = Fraction(3, 500) * Fraction(1, 2) + Fraction(1, 100) * Fraction(1, 2)
    assert Fraction(1, 2) * sigma_w_proposed_aapl + Fraction(1, 2) * sigma_w_proposed_msft == (
        exact_proposed_variance
    )

    reference_current_return = float(exact_current_return)
    reference_proposed_return = float(exact_proposed_return)
    reference_current_volatility = math.sqrt(float(exact_current_variance))
    reference_proposed_volatility = math.sqrt(float(exact_proposed_variance))
    reference_current_sharpe = (
        reference_current_return - risk_free_rate
    ) / reference_current_volatility
    reference_proposed_sharpe = (
        reference_proposed_return - risk_free_rate
    ) / reference_proposed_volatility
    reference_current_hhi = Fraction(4, 5) ** 2 + Fraction(1, 5) ** 2
    reference_proposed_hhi = Fraction(1, 2) ** 2 + Fraction(1, 2) ** 2
    assert reference_current_hhi == Fraction(17, 25)
    assert reference_proposed_hhi == Fraction(1, 2)
    reference_current_effective_n = 1.0 / float(reference_current_hhi)
    reference_proposed_effective_n = 1.0 / float(reference_proposed_hhi)

    result = compare_portfolios(current, proposed, mu, sigma, risk_free_rate)

    assert result.current_expected_return.value == pytest.approx(
        reference_current_return, abs=1e-12
    )
    assert result.proposed_expected_return.value == pytest.approx(
        reference_proposed_return, abs=1e-12
    )
    assert result.current_volatility.value == pytest.approx(
        reference_current_volatility, abs=1e-12
    )
    assert result.proposed_volatility.value == pytest.approx(
        reference_proposed_volatility, abs=1e-12
    )
    assert result.current_sharpe.value == pytest.approx(reference_current_sharpe, abs=1e-12)
    assert result.proposed_sharpe.value == pytest.approx(reference_proposed_sharpe, abs=1e-12)
    assert result.current_concentration.effective_n == pytest.approx(
        reference_current_effective_n, abs=1e-12
    )
    assert result.proposed_concentration.effective_n == pytest.approx(
        reference_proposed_effective_n, abs=1e-12
    )

    # Genuinely different where the portfolios differ -- not a constant
    # delta and not accidentally zero.
    assert result.delta_expected_return == pytest.approx(
        reference_proposed_return - reference_current_return, abs=1e-12
    )
    assert result.delta_volatility == pytest.approx(
        reference_proposed_volatility - reference_current_volatility, abs=1e-12
    )
    assert result.delta_sharpe == pytest.approx(
        reference_proposed_sharpe - reference_current_sharpe, abs=1e-12
    )
    assert result.delta_effective_n == pytest.approx(
        reference_proposed_effective_n - reference_current_effective_n, abs=1e-12
    )
    assert result.delta_expected_return != 0.0
    assert result.delta_volatility != 0.0
    assert result.delta_sharpe != 0.0
    assert result.delta_effective_n != 0.0


# =============================================================================
# 2b. BUILD_BACKLOG.md ticket 6.6's additive risk-contribution work --
#     current_risk_contribution/proposed_risk_contribution, hand-verified
#     against the identical AAPL/MSFT scenario immediately above (same
#     mu/sigma/current/proposed), independently `fractions.Fraction`-derived,
#     never by calling the implementation under test.
# =============================================================================


def test_compare_portfolios_risk_contribution_matches_hand_computed_reference_for_both_sides() -> (
    None
):
    """Component risk contribution component_i = w_i * (Sigma . w)_i / sigma, for both sides.

    Reuses this module's own AAPL/MSFT scenario immediately above
    (current=(0.8, 0.2), proposed=(0.5, 0.5); Sigma: AAPL var=1/25, MSFT
    var=1/100, cov=3/500) and its own already-verified exact `Fraction`
    values for `(Sigma . w)` and variance, extended one step further to
    the per-ticker component risk contribution:

    current: (Sigma.w)_AAPL = 83/2500, (Sigma.w)_MSFT = 17/2500
        component_AAPL = 0.8 * (83/2500) / sigma_current = (332/12500) / sigma_current
        component_MSFT = 0.2 * (17/2500) / sigma_current = (17/12500)  / sigma_current
        sum == variance/sigma_current == sigma_current (AC-5, by construction)

    proposed: (Sigma.w)_AAPL = 23/1000, (Sigma.w)_MSFT = 8/1000
        component_AAPL = 0.5 * (23/1000) / sigma_proposed = (23/2000) / sigma_proposed
        component_MSFT = 0.5 * (8/1000)  / sigma_proposed = (8/2000)  / sigma_proposed
        sum == sigma_proposed (AC-5)
    """
    current = Weights({"AAPL": 0.8, "MSFT": 0.2})
    proposed = Weights({"AAPL": 0.5, "MSFT": 0.5})
    mu = _analytics_mu()
    sigma = _analytics_sigma()
    risk_free_rate = 0.02

    sigma_w_current_aapl = Fraction(83, 2500)
    sigma_w_current_msft = Fraction(17, 2500)
    sigma_w_proposed_aapl = Fraction(23, 1000)
    sigma_w_proposed_msft = Fraction(8, 1000)

    # Sanity-check these hand-derived (Sigma . w) entries the same way this
    # module's own before/after-analytics test already sanity-checks the
    # variance they roll up into.
    assert Fraction(1, 25) * Fraction(4, 5) + Fraction(3, 500) * Fraction(1, 5) == (
        sigma_w_current_aapl
    )
    assert Fraction(3, 500) * Fraction(4, 5) + Fraction(1, 100) * Fraction(1, 5) == (
        sigma_w_current_msft
    )
    assert Fraction(1, 25) * Fraction(1, 2) + Fraction(3, 500) * Fraction(1, 2) == (
        sigma_w_proposed_aapl
    )
    assert Fraction(3, 500) * Fraction(1, 2) + Fraction(1, 100) * Fraction(1, 2) == (
        sigma_w_proposed_msft
    )

    reference_current_volatility = math.sqrt(float(Fraction(349, 12500)))
    reference_proposed_volatility = math.sqrt(float(Fraction(31, 2000)))

    reference_current_component_aapl = (
        float(Fraction(4, 5) * sigma_w_current_aapl) / reference_current_volatility
    )
    reference_current_component_msft = (
        float(Fraction(1, 5) * sigma_w_current_msft) / reference_current_volatility
    )
    reference_proposed_component_aapl = (
        float(Fraction(1, 2) * sigma_w_proposed_aapl) / reference_proposed_volatility
    )
    reference_proposed_component_msft = (
        float(Fraction(1, 2) * sigma_w_proposed_msft) / reference_proposed_volatility
    )

    result = compare_portfolios(current, proposed, mu, sigma, risk_free_rate)

    assert result.current_risk_contribution["AAPL"] == pytest.approx(
        reference_current_component_aapl, abs=1e-9
    )
    assert result.current_risk_contribution["MSFT"] == pytest.approx(
        reference_current_component_msft, abs=1e-9
    )
    assert result.proposed_risk_contribution["AAPL"] == pytest.approx(
        reference_proposed_component_aapl, abs=1e-9
    )
    assert result.proposed_risk_contribution["MSFT"] == pytest.approx(
        reference_proposed_component_msft, abs=1e-9
    )

    # AC-5, both sides: component risk contributions sum to that side's
    # own total portfolio volatility.
    assert sum(result.current_risk_contribution.values()) == pytest.approx(
        result.current_volatility.value, abs=1e-9
    )
    assert sum(result.proposed_risk_contribution.values()) == pytest.approx(
        result.proposed_volatility.value, abs=1e-9
    )

    # Genuinely two different objects/portfolios -- proposed is not a copy
    # of current's own risk contribution.
    assert result.current_risk_contribution["AAPL"] != pytest.approx(
        result.proposed_risk_contribution["AAPL"]
    )


# =============================================================================
# 3. Proposed compliance -- a genuine, independent ComplianceReport for
#    OPTIMIZE's *proposed* weights, not a copy of CHECK_MANDATE's
#    current-portfolio report. Against the real committed fixture panel,
#    mirroring test_stages.py's own flagship scenario (SYNA overweight at
#    30%, breaching MAX_POSITION's 25% cap) but read here for this
#    ticket's own, narrower claim.
# =============================================================================

_TICKERS = ("SYNA", "SYNB", "SYNC", "SYND", "SYNE", "SYNF", "SYNG", "SYNH", "SYNI")


def _breaching_current_csv_text() -> str:
    rows = [f"{_TICKERS[0]},0.30"] + [f"{ticker},0.0875" for ticker in _TICKERS[1:]]
    return "ticker,weight\n" + "\n".join(rows) + "\n"


def _run_flagship_scenario() -> stages_module.FullRunResult:
    assert DEFAULT_SAMPLE_BALANCED_PANEL_PATH.exists()
    return run_full_pipeline(
        csv_text=_breaching_current_csv_text(),
        mandate_id="balanced-mandate-v1",
        as_of=date(2022, 12, 30),
        lookback=timedelta(days=365 * 3),
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=FixtureProvider(),
        risk_free_rate=0.02,
        objective=Objective.MAX_SHARPE,
    )


def test_proposed_compliance_report_is_evaluated_for_the_optimized_weights_not_current() -> None:
    """The current portfolio genuinely breaches MAX_POSITION (SYNA at 30% > 25% cap); the
    proposed (OPTIMIZE-stage) portfolio does not carry that same breach -- proving
    `proposed_compliance_report` is a fresh evaluation of `optimization_result.weights`, not
    `compliance_report` (CHECK_MANDATE's current-portfolio report) reused or copied."""
    result = _run_flagship_scenario()

    assert result.context is not None
    assert result.outcome.halted is False
    assert result.artifacts.optimization_result is not None
    assert result.artifacts.compliance_report is not None
    assert result.artifacts.proposed_compliance_report is not None
    assert isinstance(result.artifacts.proposed_compliance_report, ComplianceReport)

    current_report = result.artifacts.compliance_report
    proposed_report = result.artifacts.proposed_compliance_report
    proposed_weights = result.artifacts.optimization_result.weights

    assert current_report.mandate_id == "balanced-mandate-v1"
    assert proposed_report.mandate_id == "balanced-mandate-v1"

    # The current portfolio's own report carries a genuine, non-noise
    # MAX_POSITION breach for SYNA (measured 0.30, limit 0.25, excess 0.05).
    current_max_position = current_report.for_rule("MAX_POSITION")
    assert current_max_position.status is RuleStatus.BREACH
    assert current_max_position.measured_value["SYNA"] == pytest.approx(0.30)

    # The proposed report was evaluated against optimization_result.weights
    # itself -- its own measured value for SYNA is the *solved* weight, not
    # the 0.30 the current portfolio carried.
    proposed_max_position = proposed_report.for_rule("MAX_POSITION")
    assert proposed_max_position.measured_value["SYNA"] == pytest.approx(
        proposed_weights["SYNA"], abs=1e-12
    )
    assert proposed_max_position.measured_value["SYNA"] != pytest.approx(0.30)

    # Any breach the proposed report does carry is solver-noise-level only
    # (STAGE 7 already PASSed -- halted is False, asserted above -- which
    # is only reachable when every breach is within _COMPLIANCE_TOLERANCE).
    for evaluation in proposed_report.evaluations:
        if evaluation.status is not RuleStatus.BREACH:
            continue
        for ticker in evaluation.affected_tickers:
            excess = abs(evaluation.measured_value[ticker] - evaluation.limit)
            assert excess <= stages_module._COMPLIANCE_TOLERANCE


# =============================================================================
# 4. AC-7's convention-identity assertion, at the level ticket 4.3's own
#    existing tests do not reach: a real, un-mocked run_full_pipeline
#    execution genuinely passes TRANSFORM's own mu/Sigma object
#    references through to compare_portfolios -- not merely that the
#    orchestration-level guard *would* fire FAIL on a hand-built mismatch
#    (test_stages.py's existing proof), and not merely that the isolated
#    function's own signature cannot be misused (test_comparison.py's
#    existing proof).
# =============================================================================


def test_stage_compare_passes_transforms_own_mu_and_sigma_objects_through_by_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spies on `pipeline.stages.compare_portfolios` during a real `run_full_pipeline` call,
    capturing the exact `mu`/`sigma` object references `_stage_compare` invoked it with, then
    asserts those are the identical objects (`is`, never `==`) the finished run's own
    `artifacts.mu`/`artifacts.sigma` carry -- i.e. TRANSFORM's canonical mu/Sigma, genuinely
    unmodified and un-copied, all the way through to COMPARE in actual production wiring."""
    real_compare_portfolios = stages_module.compare_portfolios
    captured: dict[str, object] = {}

    def _spy_compare_portfolios(
        current: Weights,
        proposed: Weights,
        mu: ExpectedReturns,
        sigma: CovarianceMatrix,
        risk_free_rate: float,
    ) -> object:
        captured["mu"] = mu
        captured["sigma"] = sigma
        return real_compare_portfolios(current, proposed, mu, sigma, risk_free_rate)

    monkeypatch.setattr(stages_module, "compare_portfolios", _spy_compare_portfolios)

    result = _run_flagship_scenario()

    assert result.outcome.halted is False
    assert result.artifacts.comparison_result is not None
    assert result.artifacts.mu is not None
    assert result.artifacts.sigma is not None

    assert "mu" in captured and "sigma" in captured
    assert captured["mu"] is result.artifacts.mu
    assert captured["sigma"] is result.artifacts.sigma

    # The orchestration-level bookkeeping this same guard's FAIL path reads
    # (test_stages.py's `test_compare_fails_when_analyze_used_a_different_
    # mu_object`) also holds true here, in a genuine successful run.
    assert result.artifacts.mu_ref_used_in_analyze is result.artifacts.mu
    assert result.artifacts.sigma_ref_used_in_analyze is result.artifacts.sigma
