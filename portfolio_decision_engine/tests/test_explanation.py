"""Tests for BUILD_BACKLOG.md ticket 4.3 — `domain/explanation.py` (STAGE 8 EXPLAIN)."""

from __future__ import annotations

import pytest

from portfolio_decision_engine.domain.analytics import (
    ConcentrationMetrics,
    PortfolioExpectedReturn,
    PortfolioSharpeRatio,
    PortfolioVolatility,
)
from portfolio_decision_engine.domain.comparison import compare_portfolios
from portfolio_decision_engine.domain.explanation import (
    TEMPLATE_CURRENT_COMPLIANCE_BREACH,
    TEMPLATE_CURRENT_COMPLIANCE_CLEAN,
    TEMPLATE_CURRENT_METRICS,
    TEMPLATE_PROPOSED_COMPLIANCE_BREACH,
    TEMPLATE_PROPOSED_COMPLIANCE_WITHIN_TOLERANCE,
    TEMPLATE_TOP_RISK_CONTRIBUTOR,
    ExplanationInputError,
    build_current_portfolio_explanation,
    build_explanation,
    build_proposed_portfolio_explanation,
)
from portfolio_decision_engine.domain.mandate import (
    ComplianceReport,
    MandateRule,
    MandateSpec,
    RuleEvaluation,
    RuleStatus,
    RuleType,
    evaluate_mandate,
)
from portfolio_decision_engine.domain.portfolio import Weights


def _clean_compliance() -> ComplianceReport:
    spec = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(id="MAX", type=RuleType.POSITION_UPPER_BOUND, limit=0.5, applies_to="*"),
        ),
    )
    weights = Weights({"AAPL": 0.5, "MSFT": 0.5})
    return evaluate_mandate(spec, weights)


def _breaching_compliance() -> ComplianceReport:
    spec = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(id="MAX", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="*"),
        ),
    )
    weights = Weights({"AAPL": 0.7, "MSFT": 0.3})
    return evaluate_mandate(spec, weights)


def _within_tolerance_breach_compliance(excess: float = 5e-16) -> ComplianceReport:
    """A `ComplianceReport` carrying one noise-level "breach" -- mirrors a solved weight
    sitting on a mandate bound to floating-point precision (the real flagship
    end-to-end scenario against the committed fixture panel)."""
    return ComplianceReport(
        mandate_id="test-mandate",
        rule_digest="forced-for-test",
        evaluations=(
            RuleEvaluation(
                rule_id="MAX",
                status=RuleStatus.BREACH,
                measured_value={"AAPL": 0.25 + excess, "MSFT": 0.75 - excess},
                limit=0.25,
                affected_tickers=("AAPL",),
            ),
        ),
    )


def _metrics() -> tuple[
    PortfolioExpectedReturn, PortfolioVolatility, PortfolioSharpeRatio, ConcentrationMetrics
]:
    return (
        PortfolioExpectedReturn(value=0.10),
        PortfolioVolatility(value=0.15),
        PortfolioSharpeRatio(value=0.53, risk_free_rate=0.02),
        ConcentrationMetrics(hhi=0.5, effective_n=2.0),
    )


# =============================================================================
# build_current_portfolio_explanation
# =============================================================================


def test_current_explanation_always_includes_the_metrics_statement() -> None:
    expected_return, volatility, sharpe, concentration = _metrics()

    statements = build_current_portfolio_explanation(
        expected_return, volatility, sharpe, concentration, _clean_compliance(), None, None
    )

    template_ids = [s.template_id for s in statements]
    assert TEMPLATE_CURRENT_METRICS in template_ids
    assert "10.00%" in statements[0].text
    assert statements[0].values["expected_return"] == pytest.approx(0.10)


def test_current_explanation_reports_clean_compliance() -> None:
    expected_return, volatility, sharpe, concentration = _metrics()

    statements = build_current_portfolio_explanation(
        expected_return, volatility, sharpe, concentration, _clean_compliance(), None, None
    )

    template_ids = [s.template_id for s in statements]
    assert TEMPLATE_CURRENT_COMPLIANCE_CLEAN in template_ids
    assert TEMPLATE_CURRENT_COMPLIANCE_BREACH not in template_ids


def test_current_explanation_names_every_breached_rule() -> None:
    expected_return, volatility, sharpe, concentration = _metrics()
    compliance = _breaching_compliance()

    statements = build_current_portfolio_explanation(
        expected_return, volatility, sharpe, concentration, compliance, None, None
    )

    breach_statement = next(
        s for s in statements if s.template_id == TEMPLATE_CURRENT_COMPLIANCE_BREACH
    )
    assert "MAX" in breach_statement.text
    assert breach_statement.values["breach_count"] == 1


def test_current_explanation_includes_top_risk_contributor_when_given() -> None:
    expected_return, volatility, sharpe, concentration = _metrics()

    statements = build_current_portfolio_explanation(
        expected_return, volatility, sharpe, concentration, _clean_compliance(), "AAPL", 0.55
    )

    top_risk = next(s for s in statements if s.template_id == TEMPLATE_TOP_RISK_CONTRIBUTOR)
    assert "AAPL" in top_risk.text
    assert "55.00%" in top_risk.text


def test_current_explanation_omits_top_risk_contributor_when_not_given() -> None:
    expected_return, volatility, sharpe, concentration = _metrics()

    statements = build_current_portfolio_explanation(
        expected_return, volatility, sharpe, concentration, _clean_compliance(), None, None
    )

    assert all(s.template_id != TEMPLATE_TOP_RISK_CONTRIBUTOR for s in statements)


# =============================================================================
# build_proposed_portfolio_explanation
# =============================================================================


def test_proposed_explanation_reports_trade_count_and_turnover() -> None:
    """Hand check: AAPL 0.6->0.5 (SELL), MSFT 0.4->0.5 (BUY) -- 2 active trades,
    turnover = 0.5 * (0.1 + 0.1) = 0.1.
    """
    comparison = _fake_comparison()

    statements = build_proposed_portfolio_explanation(comparison, _clean_compliance())

    trade_statement = next(s for s in statements if "trade" in s.template_id)
    assert trade_statement.values["trade_count"] == 2
    assert trade_statement.values["turnover"] == pytest.approx(0.1)
    assert "10.00%" in trade_statement.text


def test_proposed_explanation_reports_breach_for_a_breaching_proposal() -> None:
    statements = build_proposed_portfolio_explanation(
        _fake_comparison(), _breaching_compliance()
    )

    breach_statement = next(
        s for s in statements if s.template_id == TEMPLATE_PROPOSED_COMPLIANCE_BREACH
    )
    assert "MAX" in breach_statement.text


def test_proposed_explanation_ignores_compliance_within_tolerance_flag_by_default() -> None:
    """The `compliance_within_tolerance` default (`False`) preserves the original,
    tolerance-unaware behaviour for callers with no STAGE 7 judgment to pass -- a
    genuinely breaching proposal (not merely called with a noise-level report) still
    renders the unqualified breach template even for a within-tolerance-shaped report,
    unless the caller explicitly says so."""
    statements = build_proposed_portfolio_explanation(
        _fake_comparison(), _within_tolerance_breach_compliance()
    )

    template_ids = [s.template_id for s in statements]
    assert TEMPLATE_PROPOSED_COMPLIANCE_BREACH in template_ids
    assert TEMPLATE_PROPOSED_COMPLIANCE_WITHIN_TOLERANCE not in template_ids


def test_proposed_explanation_renders_a_qualified_statement_within_tolerance() -> None:
    """This round's F1 -- EXPLAIN must never contradict COMPARE's own accepted verdict.

    A `ComplianceReport` whose only "breach" is noise-level (excess 5e-16, far below
    STAGE 7's `_COMPLIANCE_TOLERANCE` of 1e-6), passed with
    `compliance_within_tolerance=True` (as `_stage_compare`/`_stage_explain` do once
    COMPARE itself has judged it within tolerance), must render the qualified
    `TEMPLATE_PROPOSED_COMPLIANCE_WITHIN_TOLERANCE` statement -- never the unqualified
    `TEMPLATE_PROPOSED_COMPLIANCE_BREACH` one, and the rendered text must not claim an
    unqualified "breaches"."""
    statements = build_proposed_portfolio_explanation(
        _fake_comparison(),
        _within_tolerance_breach_compliance(),
        compliance_within_tolerance=True,
    )

    template_ids = [s.template_id for s in statements]
    assert TEMPLATE_PROPOSED_COMPLIANCE_WITHIN_TOLERANCE in template_ids
    assert TEMPLATE_PROPOSED_COMPLIANCE_BREACH not in template_ids
    within_tolerance_statement = next(
        s for s in statements if s.template_id == TEMPLATE_PROPOSED_COMPLIANCE_WITHIN_TOLERANCE
    )
    assert "breaches" not in within_tolerance_statement.text
    assert "MAX" in within_tolerance_statement.text
    assert "tolerance" in within_tolerance_statement.text


def test_proposed_explanation_within_tolerance_flag_is_ignored_when_actually_compliant() -> None:
    """`compliance_within_tolerance=True` must not override a genuinely clean report --
    `is_compliant` is still checked first, per `build_proposed_portfolio_explanation`'s
    own branch order."""
    statements = build_proposed_portfolio_explanation(
        _fake_comparison(), _clean_compliance(), compliance_within_tolerance=True
    )

    template_ids = [s.template_id for s in statements]
    assert "proposed_portfolio_compliant" in template_ids
    assert TEMPLATE_PROPOSED_COMPLIANCE_WITHIN_TOLERANCE not in template_ids
    assert TEMPLATE_PROPOSED_COMPLIANCE_BREACH not in template_ids


def _fake_comparison():
    import numpy as np
    import pandas as pd

    from portfolio_decision_engine.domain.analytics import (
        CovarianceMatrix,
        ExpectedReturns,
    )

    mu = ExpectedReturns({"AAPL": 0.10, "MSFT": 0.08})
    frame = pd.DataFrame(
        [[0.04, 0.0], [0.0, 0.02]], index=["AAPL", "MSFT"], columns=["AAPL", "MSFT"]
    )
    sigma = CovarianceMatrix(
        frame,
        shrinkage_intensity=0.1,
        condition_number=float(np.linalg.cond(frame.to_numpy())),
        smallest_eigenvalue=0.02,
        is_symmetric=True,
        is_psd=True,
    )
    current = Weights({"AAPL": 0.6, "MSFT": 0.4})
    proposed = Weights({"AAPL": 0.5, "MSFT": 0.5})
    return compare_portfolios(current, proposed, mu, sigma, risk_free_rate=0.02)


# =============================================================================
# build_explanation -- FAILURE CONDITION: zero statements produced
# =============================================================================


def test_build_explanation_combines_current_and_proposed_statements_in_order() -> None:
    current = (build_current_portfolio_explanation(*_metrics(), _clean_compliance(), None, None))
    proposed = build_proposed_portfolio_explanation(_fake_comparison(), _clean_compliance())

    explanation = build_explanation(current, proposed)

    assert explanation.statements[: len(current)] == current
    assert explanation.statements[len(current) :] == proposed


def test_build_explanation_raises_for_zero_statements() -> None:
    with pytest.raises(ExplanationInputError):
        build_explanation((), ())
