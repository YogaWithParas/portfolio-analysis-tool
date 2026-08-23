"""Tests for BUILD_BACKLOG.md ticket 4.3 — `pipeline/stages.py`, the eight real stages.

Acceptance criterion (verbatim): "Each stage's failure conditions are
individually tested." Every `_stage_*` function's FAIL and WARN branches
are exercised individually below, plus a PASS case per stage, plus an
end-to-end `run_full_pipeline` proof (both a halted-at-INGEST path and a
full eight-stage PASS/WARN-only run against the real, committed
`FixtureProvider` panel and `balanced-mandate-v1`).

Two testing strategies are used, chosen per condition:

1. **Naturally triggered** — real domain calls with deliberately chosen
   inputs/thresholds that are cheap and reliable to construct (e.g. an
   absurdly low `max_condition_number` guarantees a FAIL; a non-positive
   price cell guarantees `check_no_non_positive_prices` FAILs).
2. **Monkeypatched exception injection** — for a handful of conditions
   that are either already exhaustively proven reachable by an earlier
   ticket's own domain-level test suite (e.g. `OptimizerNonConvergenceError`
   is `test_optimizer.py`'s own job) or are structurally pre-empted by an
   earlier stage in this codebase's own pipeline ordering (e.g.
   `RuleTickerNotFound`/`InvertedPositionBoundError`, both already
   documented in `pipeline/stages.py` as defensive backstops). For these,
   this file monkeypatches the one already-imported domain function a
   `_stage_*` closure calls, to directly and reliably prove THIS ticket's
   own contribution — the stage's typed-exception-to-`StageResult`
   conversion — without re-proving the underlying domain exception's own
   reachability a second time.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from portfolio_decision_engine.adapters.fixtures import (
    DEFAULT_SAMPLE_BALANCED_PANEL_PATH,
    FixtureProvider,
)
from portfolio_decision_engine.domain.analytics import (
    CovarianceMatrix,
    ExpectedReturns,
    PortfolioMetricError,
    RiskContributionReconciliationError,
)
from portfolio_decision_engine.domain.comparison import TurnoverRangeError
from portfolio_decision_engine.domain.conventions import PRICE_ADJ
from portfolio_decision_engine.domain.explanation import (
    TEMPLATE_PROPOSED_COMPLIANCE_BREACH,
    TEMPLATE_PROPOSED_COMPLIANCE_WITHIN_TOLERANCE,
    ExplanationInputError,
)
from portfolio_decision_engine.domain.ingest import PortfolioInput, WeightUnit
from portfolio_decision_engine.domain.mandate import (
    ComplianceReport,
    InvertedPositionBoundError,
    MandateRule,
    MandateSpec,
    RuleEvaluation,
    RuleStatus,
    RuleTickerNotFound,
    RuleType,
)
from portfolio_decision_engine.domain.market_data import (
    DataProvenance,
    PriceHistoryResult,
    PriceProvider,
)
from portfolio_decision_engine.domain.optimizer import (
    MandateInfeasible,
    Objective,
    OptimizationResult,
    OptimizerNonConvergenceError,
    PostSolveConstraintViolationError,
    SolveDiagnostics,
)
from portfolio_decision_engine.domain.portfolio import Weights
from portfolio_decision_engine.domain.quality import QualityThresholds
from portfolio_decision_engine.pipeline import stages as stages_module
from portfolio_decision_engine.pipeline.context import (
    RunContext,
    StageName,
    StageStatus,
)
from portfolio_decision_engine.pipeline.runner import run_pipeline
from portfolio_decision_engine.pipeline.stages import (
    AnalyzeThresholds,
    OptimizeThresholds,
    RunArtifacts,
    TransformThresholds,
    build_stage_sequence,
    run_full_pipeline,
)

# =============================================================================
# Shared fixtures
# =============================================================================


def _mandate(
    rules: tuple[MandateRule, ...] | None = None, mandate_id: str = "test-mandate"
) -> MandateSpec:
    if rules is None:
        rules = (
            MandateRule(id="MAX", type=RuleType.POSITION_UPPER_BOUND, limit=0.60, applies_to="*"),
            MandateRule(id="MIN", type=RuleType.POSITION_LOWER_BOUND, limit=0.00, applies_to="*"),
        )
    return MandateSpec(mandate_id=mandate_id, rules=rules)


def _weights(**kwargs: float) -> Weights:
    return Weights(kwargs)


def _context(
    portfolio: Weights | None = None,
    mandate: MandateSpec | None = None,
    as_of: date = date(2022, 6, 30),
    lookback: timedelta = timedelta(days=365 * 2),
) -> RunContext:
    return RunContext(
        portfolio=portfolio if portfolio is not None else _weights(AAPL=0.6, MSFT=0.4),
        mandate=mandate if mandate is not None else _mandate(),
        as_of=as_of,
        lookback=lookback,
        config_version="v1",
        code_version="abc1234",
        seed=42,
    )


def _synthetic_panel(
    tickers: tuple[str, ...], n_days: int = 300, start: str = "2020-01-02", seed: int = 7
) -> pd.DataFrame:
    """A deterministic, clean (no gaps, no non-positive prices) synthetic price panel."""
    dates = pd.bdate_range(start=start, periods=n_days)
    rng = np.random.default_rng(seed)
    data = {}
    for offset, ticker in enumerate(tickers):
        daily_returns = rng.normal(loc=0.0004, scale=0.01, size=n_days)
        prices = 100.0 * (offset + 1) * np.cumprod(1.0 + daily_returns)
        data[ticker] = prices
    return pd.DataFrame(data, index=dates)


class _StubPriceProvider(PriceProvider):
    """A hand-controlled `PriceProvider` for VALIDATE-focused tests. See module docstring."""

    def __init__(self, panel: pd.DataFrame, raise_error: Exception | None = None) -> None:
        self._panel = panel
        self._raise_error = raise_error

    def get_price_history(self, tickers, as_of, lookback) -> PriceHistoryResult:
        if self._raise_error is not None:
            raise self._raise_error
        requested = list(tickers)
        missing = [t for t in requested if t not in self._panel.columns]
        if missing:
            raise ValueError(f"unknown tickers: {missing}")
        as_of_ts = pd.Timestamp(as_of)
        start_ts = pd.Timestamp(as_of - lookback)
        mask = (self._panel.index >= start_ts) & (self._panel.index <= as_of_ts)
        windowed = self._panel.loc[mask, requested].copy()
        aligned_start = windowed.index.min().date() if len(windowed) else None
        aligned_end = windowed.index.max().date() if len(windowed) else None
        provenance = DataProvenance(
            provider_name="StubPriceProvider",
            adjustment_convention=PRICE_ADJ,
            as_of=as_of,
            lookback=lookback,
            aligned_start=aligned_start,
            aligned_end=aligned_end,
        )
        return PriceHistoryResult(panel=windowed, provenance=provenance)


_TWO_TICKER_PANEL = _synthetic_panel(("AAPL", "MSFT"), n_days=750)
# The panel spans ~750 business days from 2020-01-02 (~3 years). Chosen
# so the requested [as_of - lookback, as_of] window sits comfortably
# inside that span with margin at both ends -- avoiding a spurious
# "common window materially shorter than requested lookback" WARN, and
# giving Ledoit-Wolf enough observations that its shrinkage intensity
# stays below TransformThresholds' default warn_shrinkage (0.8) for the
# "PASS with default thresholds" scenarios below.
_TWO_TICKER_AS_OF = date(2022, 10, 3)
_TWO_TICKER_LOOKBACK = timedelta(days=700)


def _stub_provider() -> _StubPriceProvider:
    return _StubPriceProvider(_TWO_TICKER_PANEL)


# =============================================================================
# Stage-level threshold dataclasses -- construction validation
# =============================================================================


def test_transform_thresholds_rejects_a_negative_min_common_observations() -> None:
    with pytest.raises(ValueError):
        TransformThresholds(min_common_observations=-1)


def test_transform_thresholds_default_min_common_observations_is_one_below_validates_own() -> None:
    """This round's F2 -- the STAGE 2 / STAGE 3 off-by-one boundary, at the threshold level."""
    assert TransformThresholds().min_common_observations == (
        QualityThresholds().min_common_observations - 1
    )


def test_transform_thresholds_rejects_a_non_positive_max_condition_number() -> None:
    with pytest.raises(ValueError):
        TransformThresholds(max_condition_number=0.0)


def test_transform_thresholds_rejects_a_non_positive_warn_condition_number() -> None:
    with pytest.raises(ValueError):
        TransformThresholds(warn_condition_number=0.0)


def test_transform_thresholds_rejects_warn_above_max_condition_number() -> None:
    with pytest.raises(ValueError):
        TransformThresholds(max_condition_number=10.0, warn_condition_number=20.0)


def test_transform_thresholds_rejects_a_shrinkage_threshold_outside_unit_interval() -> None:
    with pytest.raises(ValueError):
        TransformThresholds(warn_shrinkage=1.5)


def test_analyze_thresholds_rejects_a_non_positive_warn_effective_n() -> None:
    with pytest.raises(ValueError):
        AnalyzeThresholds(warn_effective_n=0.0)


def test_analyze_thresholds_rejects_a_risk_concentration_threshold_outside_range() -> None:
    with pytest.raises(ValueError):
        AnalyzeThresholds(warn_risk_concentration=0.0)


def test_optimize_thresholds_rejects_a_binding_fraction_outside_range() -> None:
    with pytest.raises(ValueError):
        OptimizeThresholds(warn_binding_constraint_fraction=1.5)


# =============================================================================
# STAGE 1 — INGEST
# =============================================================================


def test_ingest_fails_for_a_non_positive_weight() -> None:
    context = _context(portfolio=_weights(AAPL=0.6, MSFT=-0.4))
    artifacts = RunArtifacts()

    result = stages_module._stage_ingest(context, artifacts, None)

    assert result.status is StageStatus.FAIL
    assert "non-positive" in result.summary


def test_ingest_fails_for_a_weight_sum_out_of_plausible_range() -> None:
    context = _context(portfolio=_weights(AAPL=3.0, MSFT=3.0))
    artifacts = RunArtifacts()

    result = stages_module._stage_ingest(context, artifacts, None)

    assert result.status is StageStatus.FAIL
    assert "plausible range" in result.summary


def test_ingest_warns_when_portfolio_input_reports_normalisation() -> None:
    context = _context()
    artifacts = RunArtifacts()
    portfolio_input = PortfolioInput(
        weights=context.portfolio,
        raw_weight_sum=0.9,
        unit_interpretation=WeightUnit.DECIMAL,
        normalized=True,
        normalization_magnitude=0.1,
    )

    result = stages_module._stage_ingest(context, artifacts, portfolio_input)

    assert result.status is StageStatus.WARN
    assert "normalised" in result.summary


def test_ingest_warns_when_portfolio_input_reports_percentage_interpretation() -> None:
    context = _context()
    artifacts = RunArtifacts()
    portfolio_input = PortfolioInput(
        weights=context.portfolio,
        raw_weight_sum=100.0,
        unit_interpretation=WeightUnit.PERCENTAGE,
        normalized=False,
        normalization_magnitude=None,
    )

    result = stages_module._stage_ingest(context, artifacts, portfolio_input)

    assert result.status is StageStatus.WARN
    assert "percentages" in result.summary


def test_ingest_passes_for_clean_weights_with_no_portfolio_input() -> None:
    context = _context()
    artifacts = RunArtifacts()

    result = stages_module._stage_ingest(context, artifacts, None)

    assert result.status is StageStatus.PASS


# =============================================================================
# STAGE 2 — VALIDATE
# =============================================================================


def test_validate_fails_when_the_provider_raises() -> None:
    provider = _StubPriceProvider(_TWO_TICKER_PANEL, raise_error=ValueError("unresolvable ticker"))
    context = _context(as_of=_TWO_TICKER_AS_OF, lookback=_TWO_TICKER_LOOKBACK)
    artifacts = RunArtifacts()

    result = stages_module._stage_validate(context, artifacts, provider, QualityThresholds())

    assert result.status is StageStatus.FAIL
    assert "price retrieval failed" in result.summary


def test_validate_fails_for_a_non_positive_price() -> None:
    panel = _TWO_TICKER_PANEL.copy()
    panel.iloc[400, 0] = -5.0
    provider = _StubPriceProvider(panel)
    context = _context(as_of=_TWO_TICKER_AS_OF, lookback=_TWO_TICKER_LOOKBACK)
    artifacts = RunArtifacts()

    result = stages_module._stage_validate(context, artifacts, provider, QualityThresholds())

    assert result.status is StageStatus.FAIL
    assert "no_non_positive_prices" in result.summary


def test_validate_warns_for_an_aggressive_outlier_threshold() -> None:
    """`outlier_sigma=0.001` guarantees at least one real daily return trips the WARN check."""
    context = _context(as_of=_TWO_TICKER_AS_OF, lookback=_TWO_TICKER_LOOKBACK)
    artifacts = RunArtifacts()
    thresholds = QualityThresholds(outlier_sigma=0.001)

    result = stages_module._stage_validate(context, artifacts, _stub_provider(), thresholds)

    assert result.status is StageStatus.WARN
    assert "no_excessive_daily_return_outlier" in result.summary


def test_validate_passes_for_a_clean_panel_with_default_thresholds() -> None:
    context = _context(as_of=_TWO_TICKER_AS_OF, lookback=_TWO_TICKER_LOOKBACK)
    artifacts = RunArtifacts()

    result = stages_module._stage_validate(
        context, artifacts, _stub_provider(), QualityThresholds()
    )

    assert result.status is StageStatus.PASS
    assert artifacts.price_set is not None
    assert artifacts.quality_report is not None


# =============================================================================
# STAGE 3 — TRANSFORM
# =============================================================================


def _validated_artifacts() -> tuple[RunContext, RunArtifacts]:
    context = _context(as_of=_TWO_TICKER_AS_OF, lookback=_TWO_TICKER_LOOKBACK)
    artifacts = RunArtifacts()
    validate_result = stages_module._stage_validate(
        context, artifacts, _stub_provider(), QualityThresholds()
    )
    assert validate_result.status is StageStatus.PASS
    return context, artifacts


def test_transform_fails_when_common_observations_are_below_the_configured_minimum() -> None:
    """F1 -- TECH_SPEC.md §4 STAGE 3's own FAILURE CONDITION: 'common observations below
    `min_common_observations`', checked against the actual RETURNS panel (one row shorter
    than the price panel VALIDATE already cleared, since `daily_simple_returns` drops the
    first row), not re-derived from the price panel's own row count.
    """
    from portfolio_decision_engine.domain.quality import PriceSet

    context = _context(portfolio=_weights(AAPL=0.6, MSFT=0.4))
    panel = _synthetic_panel(("AAPL", "MSFT"), n_days=10)
    artifacts = RunArtifacts()
    artifacts.price_set = PriceSet(
        panel=panel,
        common_start=panel.index.min().date(),
        common_end=panel.index.max().date(),
    )

    # 10 price rows -> 9 return observations; configuring the floor at 10
    # puts the actual returns count exactly one below it.
    result = stages_module._stage_transform(
        context, artifacts, TransformThresholds(min_common_observations=10)
    )

    assert result.status is StageStatus.FAIL
    assert "9 common observation" in result.summary
    assert "min_common_observations=10" in result.summary


def test_transform_accepts_a_panel_exactly_at_validates_own_default_floor() -> None:
    """This round's F2 -- the STAGE 2 / STAGE 3 off-by-one boundary.

    A price panel with exactly `QualityThresholds().min_common_observations`
    (60) rows -- the minimum that legitimately PASSES STAGE 2 VALIDATE
    under default config -- produces exactly one fewer (59) return
    observations (`daily_simple_returns` drops the first row).
    `TransformThresholds()`'s own default
    (`QualityThresholds().min_common_observations - 1` == 59) must not
    spuriously FAIL that same panel at STAGE 3 TRANSFORM.
    """
    from portfolio_decision_engine.domain.quality import PriceSet

    context = _context(portfolio=_weights(AAPL=0.6, MSFT=0.4))
    panel = _synthetic_panel(("AAPL", "MSFT"), n_days=QualityThresholds().min_common_observations)
    artifacts = RunArtifacts()
    artifacts.price_set = PriceSet(
        panel=panel,
        common_start=panel.index.min().date(),
        common_end=panel.index.max().date(),
    )

    result = stages_module._stage_transform(context, artifacts, TransformThresholds())

    assert "common observation" not in result.summary
    assert result.status is not StageStatus.FAIL


def test_transform_fails_when_the_return_panel_contains_a_nan() -> None:
    """F3 -- STAGE 3's 'any NaN or infinity in mu or Sigma' FAILURE CONDITION.

    Simulates a WARN-tolerated single gap cell (STAGE 2's own gap/missing
    checks are WARN-only, so a panel with one unfilled gap cell can reach
    TRANSFORM) reaching TRANSFORM directly, by hand-building a
    `PriceSet` whose panel carries a genuine `NaN`.
    """
    from portfolio_decision_engine.domain.quality import PriceSet

    context, artifacts = _validated_artifacts()
    assert artifacts.price_set is not None
    panel_with_gap = artifacts.price_set.panel.copy()
    panel_with_gap.iloc[300, 0] = float("nan")
    artifacts.price_set = PriceSet(
        panel=panel_with_gap,
        common_start=artifacts.price_set.common_start,
        common_end=artifacts.price_set.common_end,
    )

    result = stages_module._stage_transform(context, artifacts, TransformThresholds())

    assert result.status is StageStatus.FAIL
    assert "NaN" in result.summary


def test_transform_converts_a_mu_sigma_ticker_label_mismatch_to_fail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F4 -- defensive backstop.

    Structurally unreachable via any real call path through this stage
    (see this check's own comment in `pipeline/stages.py`: mu's/Sigma's
    `.tickers` are always derived from the same `returns.tickers` already
    proven to match the universe above) -- proven reachable here only via
    monkeypatch, mirroring this file's own established strategy for such
    cases (`RuleTickerNotFound`/`InvertedPositionBoundError`).
    """
    context, artifacts = _validated_artifacts()

    def _fake_expected_returns(*args: object, **kwargs: object) -> ExpectedReturns:
        return ExpectedReturns({"AAPL": 0.1, "GOOG": 0.08})

    monkeypatch.setattr(stages_module, "expected_returns", _fake_expected_returns)

    result = stages_module._stage_transform(context, artifacts, TransformThresholds())

    assert result.status is StageStatus.FAIL
    assert "mu/Sigma do not match" in result.summary


def test_transform_fails_for_an_absurdly_low_max_condition_number() -> None:
    context, artifacts = _validated_artifacts()

    result = stages_module._stage_transform(
        context, artifacts, TransformThresholds(max_condition_number=1.0, warn_condition_number=0.5)
    )

    assert result.status is StageStatus.FAIL
    assert "condition number" in result.summary


def test_transform_warns_for_a_low_warn_condition_number() -> None:
    context, artifacts = _validated_artifacts()

    result = stages_module._stage_transform(
        context,
        artifacts,
        TransformThresholds(warn_condition_number=1.0, max_condition_number=1e12),
    )

    assert result.status is StageStatus.WARN
    assert "condition number" in result.summary


def test_transform_warns_for_a_zero_warn_shrinkage_threshold() -> None:
    context, artifacts = _validated_artifacts()

    result = stages_module._stage_transform(
        context, artifacts, TransformThresholds(warn_shrinkage=0.0)
    )

    assert result.status is StageStatus.WARN
    assert "shrinkage" in result.summary


def test_transform_fails_when_ticker_labels_do_not_match_the_universe() -> None:
    """Unit-level proof: a PriceSet whose columns diverge from context.portfolio's universe.

    Structurally unreachable through the normal VALIDATE->TRANSFORM call
    path (VALIDATE always retrieves exactly context.portfolio.tickers) --
    exercised directly here by hand-building a divergent artifacts.price_set.
    """
    context = _context(
        portfolio=_weights(AAPL=0.6, MSFT=0.4),
        as_of=_TWO_TICKER_AS_OF,
        lookback=_TWO_TICKER_LOOKBACK,
    )
    artifacts = RunArtifacts()
    from portfolio_decision_engine.domain.quality import PriceSet

    mismatched_panel = _TWO_TICKER_PANEL.rename(columns={"MSFT": "GOOG"})
    artifacts.price_set = PriceSet(
        panel=mismatched_panel,
        common_start=mismatched_panel.index.min().date(),
        common_end=mismatched_panel.index.max().date(),
    )

    result = stages_module._stage_transform(context, artifacts, TransformThresholds())

    assert result.status is StageStatus.FAIL
    assert "return panel" in result.summary


def test_transform_converts_covariance_integrity_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Defensive backstop -- see `domain/analytics.py`'s own docstring for why Ledoit-Wolf
    shrinkage should never actually produce a non-symmetric/non-PSD Sigma; proven reachable
    here via monkeypatch, mirroring this file's own established strategy for such cases.
    """
    context, artifacts = _validated_artifacts()

    def _raise(*args: object, **kwargs: object) -> None:
        from portfolio_decision_engine.domain.analytics import CovarianceIntegrityError

        raise CovarianceIntegrityError("forced for test")

    monkeypatch.setattr(stages_module, "covariance_matrix", _raise)

    result = stages_module._stage_transform(context, artifacts, TransformThresholds())

    assert result.status is StageStatus.FAIL
    assert "integrity check failed" in result.summary


def test_transform_passes_for_a_clean_panel_with_default_thresholds() -> None:
    context, artifacts = _validated_artifacts()

    result = stages_module._stage_transform(context, artifacts, TransformThresholds())

    assert result.status is StageStatus.PASS
    assert artifacts.mu is not None
    assert artifacts.sigma is not None
    assert artifacts.mu.tickers == ("AAPL", "MSFT")


# =============================================================================
# STAGE 4 — ANALYZE
# =============================================================================


def _transformed_artifacts() -> tuple[RunContext, RunArtifacts]:
    context, artifacts = _validated_artifacts()
    transform_result = stages_module._stage_transform(context, artifacts, TransformThresholds())
    assert transform_result.status is StageStatus.PASS
    return context, artifacts


def test_analyze_fails_for_a_universe_mismatch() -> None:
    context = _context(portfolio=_weights(AAPL=0.6, GOOG=0.4))
    artifacts = RunArtifacts()
    artifacts.mu = ExpectedReturns({"AAPL": 0.1, "MSFT": 0.08})
    artifacts.sigma = CovarianceMatrix(
        pd.DataFrame([[0.04, 0.0], [0.0, 0.02]], index=["AAPL", "MSFT"], columns=["AAPL", "MSFT"]),
        shrinkage_intensity=0.1,
        condition_number=2.0,
        smallest_eigenvalue=0.02,
        is_symmetric=True,
        is_psd=True,
    )

    result = stages_module._stage_analyze(context, artifacts, 0.02, AnalyzeThresholds())

    assert result.status is StageStatus.FAIL
    assert "labels" in result.summary


def test_analyze_fails_for_a_zero_volatility_covariance_matrix() -> None:
    context = _context(portfolio=_weights(AAPL=0.6, MSFT=0.4))
    artifacts = RunArtifacts()
    artifacts.mu = ExpectedReturns({"AAPL": 0.1, "MSFT": 0.08})
    artifacts.sigma = CovarianceMatrix(
        pd.DataFrame([[0.0, 0.0], [0.0, 0.0]], index=["AAPL", "MSFT"], columns=["AAPL", "MSFT"]),
        shrinkage_intensity=0.0,
        condition_number=1.0,
        smallest_eigenvalue=0.0,
        is_symmetric=True,
        is_psd=True,
    )

    result = stages_module._stage_analyze(context, artifacts, 0.02, AnalyzeThresholds())

    assert result.status is StageStatus.FAIL
    assert "portfolio metric" in result.summary


def test_analyze_converts_risk_contribution_reconciliation_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Defensive backstop, proven via monkeypatch -- see this file's own docstring."""
    context, artifacts = _transformed_artifacts()

    def _raise(*args: object, **kwargs: object) -> None:
        from portfolio_decision_engine.domain.analytics import (
            RiskContributionReconciliationError,
        )

        raise RiskContributionReconciliationError("forced for test")

    monkeypatch.setattr(stages_module, "component_risk_contribution", _raise)

    result = stages_module._stage_analyze(context, artifacts, 0.02, AnalyzeThresholds())

    assert result.status is StageStatus.FAIL
    assert "sum to total volatility" in result.summary


def test_analyze_warns_for_a_high_warn_effective_n_threshold() -> None:
    context, artifacts = _transformed_artifacts()

    result = stages_module._stage_analyze(
        context, artifacts, 0.02, AnalyzeThresholds(warn_effective_n=100.0)
    )

    assert result.status is StageStatus.WARN
    assert "effective N" in result.summary


def test_analyze_warns_for_a_low_warn_risk_concentration_threshold() -> None:
    context, artifacts = _transformed_artifacts()

    result = stages_module._stage_analyze(
        context, artifacts, 0.02, AnalyzeThresholds(warn_risk_concentration=0.01)
    )

    assert result.status is StageStatus.WARN
    assert "of total risk" in result.summary


def test_analyze_passes_and_records_the_mu_sigma_references_used() -> None:
    context, artifacts = _transformed_artifacts()

    # This synthetic two-asset panel's own weights (AAPL 0.6/MSFT 0.4 over
    # differently-scaled, uncorrelated series) is naturally concentrated
    # under the default thresholds -- loosened here so this PASS-path
    # test genuinely PASSes while still proving the mu/sigma references
    # are recorded; concentration WARN itself is separately proven above.
    result = stages_module._stage_analyze(
        context,
        artifacts,
        0.02,
        AnalyzeThresholds(warn_effective_n=1.0, warn_risk_concentration=0.99),
    )

    assert result.status is StageStatus.PASS
    assert artifacts.mu_ref_used_in_analyze is artifacts.mu
    assert artifacts.sigma_ref_used_in_analyze is artifacts.sigma
    assert artifacts.top_risk_ticker in ("AAPL", "MSFT")


# =============================================================================
# STAGE 5 — CHECK MANDATE
# =============================================================================


def test_check_mandate_fails_when_a_rule_names_a_ticker_absent_from_the_universe() -> None:
    mandate = _mandate(
        rules=(
            MandateRule(
                id="MAX_GOOG", type=RuleType.POSITION_UPPER_BOUND, limit=0.5, applies_to="GOOG"
            ),
        )
    )
    context = _context(portfolio=_weights(AAPL=0.6, MSFT=0.4), mandate=mandate)
    artifacts = RunArtifacts()

    result = stages_module._stage_check_mandate(context, artifacts)

    assert result.status is StageStatus.FAIL
    assert "absent from the universe" in result.summary


def test_check_mandate_fails_for_a_deterministic_contradiction() -> None:
    """Sigma(upper bounds) = 0.1 + 0.1 = 0.2 < 1.0 -- SUM_OF_UPPER_BOUNDS_BELOW_ONE."""
    mandate = _mandate(
        rules=(
            MandateRule(id="MAX", type=RuleType.POSITION_UPPER_BOUND, limit=0.1, applies_to="*"),
        )
    )
    context = _context(portfolio=_weights(AAPL=0.6, MSFT=0.4), mandate=mandate)
    artifacts = RunArtifacts()

    result = stages_module._stage_check_mandate(context, artifacts)

    assert result.status is StageStatus.FAIL
    assert "contradictory" in result.summary


def test_check_mandate_warns_for_a_breach() -> None:
    mandate = _mandate(
        rules=(
            MandateRule(id="MAX", type=RuleType.POSITION_UPPER_BOUND, limit=0.5, applies_to="*"),
        )
    )
    context = _context(portfolio=_weights(AAPL=0.6, MSFT=0.4), mandate=mandate)
    artifacts = RunArtifacts()

    result = stages_module._stage_check_mandate(context, artifacts)

    assert result.status is StageStatus.WARN
    assert "MAX" in result.summary
    assert artifacts.compliance_report is not None


def test_check_mandate_passes_for_a_compliant_portfolio() -> None:
    context = _context(portfolio=_weights(AAPL=0.5, MSFT=0.5))
    artifacts = RunArtifacts()

    result = stages_module._stage_check_mandate(context, artifacts)

    assert result.status is StageStatus.PASS
    assert artifacts.compliance_report is not None
    assert artifacts.compliance_report.is_compliant


def test_check_mandate_converts_rule_ticker_not_found_to_fail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Defensive backstop, proven via monkeypatch -- see module docstring."""
    context = _context()
    artifacts = RunArtifacts()

    def _raise(*args: object, **kwargs: object) -> None:
        raise RuleTickerNotFound("forced for test")

    monkeypatch.setattr(stages_module, "evaluate_mandate", _raise)

    result = stages_module._stage_check_mandate(context, artifacts)

    assert result.status is StageStatus.FAIL
    assert "absent from the universe" in result.summary


# =============================================================================
# STAGE 6 — OPTIMIZE
# =============================================================================


def test_optimize_fails_for_a_deterministic_mandate_contradiction() -> None:
    context, artifacts = _transformed_artifacts()
    contradictory_mandate = _mandate(
        rules=(
            MandateRule(id="MAX", type=RuleType.POSITION_UPPER_BOUND, limit=0.1, applies_to="*"),
        )
    )
    context = RunContext(
        portfolio=context.portfolio,
        mandate=contradictory_mandate,
        as_of=context.as_of,
        lookback=context.lookback,
        config_version=context.config_version,
        code_version=context.code_version,
        seed=context.seed,
    )

    result = stages_module._stage_optimize(
        context, artifacts, 0.02, Objective.MAX_SHARPE, OptimizeThresholds()
    )

    assert result.status is StageStatus.FAIL


def _fake_optimization_result(weights: Weights) -> OptimizationResult:
    return OptimizationResult(
        weights=weights,
        diagnostics=SolveDiagnostics(
            converged=True, iterations=5, message="ok", objective_value=0.1
        ),
    )


def test_optimize_converts_optimizer_non_convergence_error(monkeypatch: pytest.MonkeyPatch) -> None:
    context, artifacts = _transformed_artifacts()

    def _raise(*args: object, **kwargs: object) -> None:
        raise OptimizerNonConvergenceError("forced for test")

    monkeypatch.setattr(stages_module, "optimize_portfolio", _raise)

    result = stages_module._stage_optimize(
        context, artifacts, 0.02, Objective.MAX_SHARPE, OptimizeThresholds()
    )

    assert result.status is StageStatus.FAIL
    assert "did not converge" in result.summary


def test_optimize_converts_post_solve_constraint_violation_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context, artifacts = _transformed_artifacts()

    def _raise(*args: object, **kwargs: object) -> None:
        raise PostSolveConstraintViolationError("forced for test")

    monkeypatch.setattr(stages_module, "optimize_portfolio", _raise)

    result = stages_module._stage_optimize(
        context, artifacts, 0.02, Objective.MAX_SHARPE, OptimizeThresholds()
    )

    assert result.status is StageStatus.FAIL
    assert "post-solve verification failed" in result.summary


def test_optimize_converts_inverted_position_bound_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Defensive backstop, proven via monkeypatch -- see module docstring."""
    context, artifacts = _transformed_artifacts()

    def _raise(*args: object, **kwargs: object) -> None:
        raise InvertedPositionBoundError("forced for test")

    monkeypatch.setattr(stages_module, "optimize_portfolio", _raise)

    result = stages_module._stage_optimize(
        context, artifacts, 0.02, Objective.MAX_SHARPE, OptimizeThresholds()
    )

    assert result.status is StageStatus.FAIL
    assert "inverted bound" in result.summary


def test_optimize_converts_mandate_infeasible(monkeypatch: pytest.MonkeyPatch) -> None:
    context, artifacts = _transformed_artifacts()

    def _raise(*args: object, **kwargs: object) -> None:
        raise MandateInfeasible("MANDATE INFEASIBLE — forced for test")

    monkeypatch.setattr(stages_module, "optimize_portfolio", _raise)

    result = stages_module._stage_optimize(
        context, artifacts, 0.02, Objective.MAX_SHARPE, OptimizeThresholds()
    )

    assert result.status is StageStatus.FAIL
    assert "MANDATE INFEASIBLE" in result.summary


def test_optimize_warns_when_most_of_the_universe_is_at_a_binding_bound() -> None:
    """A tight [0.45, 0.55] band around 0.5 forces both tickers to a binding bound.

    Deliberately not MAX=MIN=0.5 exactly -- that degenerately fixes every
    weight and SciPy short-circuits without populating `.nit`, an edge
    case in the already-reviewed `domain/optimizer.py` (ticket 3.4) this
    test has no reason to exercise.
    """
    context, artifacts = _transformed_artifacts()
    tight_mandate = _mandate(
        rules=(
            MandateRule(id="MAX", type=RuleType.POSITION_UPPER_BOUND, limit=0.55, applies_to="*"),
            MandateRule(id="MIN", type=RuleType.POSITION_LOWER_BOUND, limit=0.45, applies_to="*"),
        )
    )
    context = RunContext(
        portfolio=context.portfolio,
        mandate=tight_mandate,
        as_of=context.as_of,
        lookback=context.lookback,
        config_version=context.config_version,
        code_version=context.code_version,
        seed=context.seed,
    )

    result = stages_module._stage_optimize(
        context,
        artifacts,
        0.02,
        Objective.MAX_SHARPE,
        OptimizeThresholds(warn_binding_constraint_fraction=0.5),
    )

    assert result.status is StageStatus.WARN
    assert "binding" in result.summary
    assert artifacts.optimization_result is not None


def test_optimize_passes_for_a_loosely_constrained_solve() -> None:
    context, artifacts = _transformed_artifacts()

    result = stages_module._stage_optimize(
        context, artifacts, 0.02, Objective.MIN_VOLATILITY, OptimizeThresholds()
    )

    assert result.status is StageStatus.PASS
    assert artifacts.optimization_result is not None
    assert artifacts.optimization_result.weights.tickers == ("AAPL", "MSFT")


# =============================================================================
# STAGE 7 — COMPARE
# =============================================================================


def _optimized_artifacts() -> tuple[RunContext, RunArtifacts]:
    context, artifacts = _transformed_artifacts()
    analyze_result = stages_module._stage_analyze(context, artifacts, 0.02, AnalyzeThresholds())
    assert analyze_result.status in (StageStatus.PASS, StageStatus.WARN)
    check_mandate_result = stages_module._stage_check_mandate(context, artifacts)
    assert check_mandate_result.status in (StageStatus.PASS, StageStatus.WARN)
    optimize_result = stages_module._stage_optimize(
        context, artifacts, 0.02, Objective.MIN_VOLATILITY, OptimizeThresholds()
    )
    assert optimize_result.status in (StageStatus.PASS, StageStatus.WARN)
    return context, artifacts


def test_compare_fails_when_analyze_used_a_different_mu_object() -> None:
    context, artifacts = _optimized_artifacts()
    # Simulate a divergent mu reference -- see this module's docstring.
    artifacts.mu_ref_used_in_analyze = ExpectedReturns({"AAPL": 0.05, "MSFT": 0.05})

    result = stages_module._stage_compare(context, artifacts, 0.02)

    assert result.status is StageStatus.FAIL
    assert "convention identity" in result.summary


def test_compare_fails_for_a_universe_mismatch() -> None:
    context, artifacts = _optimized_artifacts()
    artifacts.optimization_result = _fake_optimization_result(_weights(AAPL=0.5, GOOG=0.5))

    result = stages_module._stage_compare(context, artifacts, 0.02)

    assert result.status is StageStatus.FAIL
    assert "universes differ" in result.summary


def test_compare_converts_turnover_range_error(monkeypatch: pytest.MonkeyPatch) -> None:
    context, artifacts = _optimized_artifacts()

    def _raise(*args: object, **kwargs: object) -> None:
        raise TurnoverRangeError("forced for test")

    monkeypatch.setattr(stages_module, "compare_portfolios", _raise)

    result = stages_module._stage_compare(context, artifacts, 0.02)

    assert result.status is StageStatus.FAIL
    assert "turnover" in result.summary


def test_compare_converts_risk_contribution_reconciliation_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Defensive backstop for `compare_portfolios`'s ticket-6.6 risk-contribution calls --
    mirrors `test_analyze_converts_risk_contribution_reconciliation_error`'s own
    established monkeypatch pattern, proven here for COMPARE instead of ANALYZE."""
    context, artifacts = _optimized_artifacts()

    def _raise(*args: object, **kwargs: object) -> None:
        raise RiskContributionReconciliationError("forced for test")

    monkeypatch.setattr(stages_module, "compare_portfolios", _raise)

    result = stages_module._stage_compare(context, artifacts, 0.02)

    assert result.status is StageStatus.FAIL
    assert "sum to total volatility" in result.summary


def test_compare_converts_portfolio_metric_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Defensive backstop for `compare_portfolios`'s ticket-6.6 risk-contribution calls --
    the `PortfolioMetricError` sibling of the reconciliation-error backstop immediately
    above."""
    context, artifacts = _optimized_artifacts()

    def _raise(*args: object, **kwargs: object) -> None:
        raise PortfolioMetricError("forced for test")

    monkeypatch.setattr(stages_module, "compare_portfolios", _raise)

    result = stages_module._stage_compare(context, artifacts, 0.02)

    assert result.status is StageStatus.FAIL
    assert "portfolio metric" in result.summary


def test_compare_converts_post_solve_constraint_violation_from_verify_solution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context, artifacts = _optimized_artifacts()

    def _raise(*args: object, **kwargs: object) -> None:
        raise PostSolveConstraintViolationError("forced for test")

    monkeypatch.setattr(stages_module, "verify_solution", _raise)

    result = stages_module._stage_compare(context, artifacts, 0.02)

    assert result.status is StageStatus.FAIL
    assert "contradicts the optimizer's post-solve verification" in result.summary


def test_compare_fails_when_evaluate_mandate_disagrees_beyond_compliance_tolerance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F2 -- the genuine internal-inconsistency bug signal.

    `verify_solution` (called just above, inside `_stage_compare`) has
    already certified the proposed portfolio compliant *within
    `_COMPLIANCE_TOLERANCE`*. If a separate, independent `evaluate_mandate`
    call disagrees and reports a breach on that SAME portfolio whose
    measured excess (0.9 - 0.6 = 0.3) is far beyond `_COMPLIANCE_TOLERANCE`
    (1e-6) -- i.e. not solver floating-point noise at an active bound, a
    materially different number -- the two verdicts genuinely contradict
    each other. Proven here by monkeypatching `evaluate_mandate` to return
    such a breaching `ComplianceReport` for a portfolio that legitimately
    passed `verify_solution`.
    """
    context, artifacts = _optimized_artifacts()

    breaching_report = ComplianceReport(
        mandate_id=context.mandate.mandate_id,
        rule_digest="forced-for-test",
        evaluations=(
            RuleEvaluation(
                rule_id="MAX",
                status=RuleStatus.BREACH,
                measured_value={"AAPL": 0.9, "MSFT": 0.1},
                limit=0.6,
                affected_tickers=("AAPL",),
            ),
        ),
    )

    def _fake_evaluate_mandate(*args: object, **kwargs: object) -> ComplianceReport:
        return breaching_report

    monkeypatch.setattr(stages_module, "evaluate_mandate", _fake_evaluate_mandate)

    result = stages_module._stage_compare(context, artifacts, 0.02)

    assert result.status is StageStatus.FAIL
    assert "contradicts the optimizer's post-solve verification" in result.summary
    assert "MAX" in result.summary
    # The disagreement must be surfaced, not silently swallowed -- COMPARE's
    # own artifacts must not carry the contradictory result forward as if
    # it were trustworthy.
    assert artifacts.proposed_compliance_report is None


def test_compare_passes_when_evaluate_mandate_disagrees_only_within_compliance_tolerance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F2 regression test -- the tolerance boundary itself.

    Mirrors the real flagship end-to-end scenario against the committed
    fixture panel: a solved weight sitting on a mandate bound to
    floating-point precision (excess ~1e-16, far below `_COMPLIANCE_
    TOLERANCE`'s 1e-6) is exactly the class of solver noise
    `verify_solution` (domain/optimizer.py, ticket 3.6) already treats as
    "not a real violation" -- `evaluate_mandate`'s own exact,
    zero-tolerance verdict disagreeing at this scale must NOT be treated
    as a genuine internal inconsistency, or COMPARE would FAIL on every
    real mandate with a binding bound. This is the regression case the
    original, literal `is_compliant` implementation of F2 got wrong (it
    FAILed the real flagship fixture on exactly this kind of epsilon-level
    disagreement).
    """
    context, artifacts = _optimized_artifacts()

    noise_level_excess = stages_module._COMPLIANCE_TOLERANCE / 2
    breaching_report = ComplianceReport(
        mandate_id=context.mandate.mandate_id,
        rule_digest="forced-for-test",
        evaluations=(
            RuleEvaluation(
                rule_id="MAX",
                status=RuleStatus.BREACH,
                measured_value={"AAPL": 0.6 + noise_level_excess, "MSFT": 0.4},
                limit=0.6,
                affected_tickers=("AAPL",),
            ),
        ),
    )

    def _fake_evaluate_mandate(*args: object, **kwargs: object) -> ComplianceReport:
        return breaching_report

    monkeypatch.setattr(stages_module, "evaluate_mandate", _fake_evaluate_mandate)

    result = stages_module._stage_compare(context, artifacts, 0.02)

    assert result.status is StageStatus.PASS
    assert artifacts.proposed_compliance_report is breaching_report
    assert not artifacts.proposed_compliance_report.is_compliant


def test_compare_passes_and_records_the_comparison_result() -> None:
    context, artifacts = _optimized_artifacts()

    result = stages_module._stage_compare(context, artifacts, 0.02)

    assert result.status is StageStatus.PASS
    assert artifacts.comparison_result is not None
    assert artifacts.proposed_compliance_report is not None
    assert 0.0 <= artifacts.comparison_result.trade_list.turnover <= 1.0

    # BUILD_BACKLOG.md ticket 6.6 -- both sides' component risk
    # contribution are genuinely populated and each independently
    # reconciles to that side's own total volatility (AC-5).
    comparison = artifacts.comparison_result
    assert set(comparison.current_risk_contribution.tickers) == set(context.portfolio.tickers)
    assert set(comparison.proposed_risk_contribution.tickers) == set(context.portfolio.tickers)
    assert sum(comparison.current_risk_contribution.values()) == pytest.approx(
        comparison.current_volatility.value, abs=1e-9
    )
    assert sum(comparison.proposed_risk_contribution.values()) == pytest.approx(
        comparison.proposed_volatility.value, abs=1e-9
    )


# =============================================================================
# STAGE 8 — EXPLAIN
# =============================================================================


def _compared_artifacts() -> tuple[RunContext, RunArtifacts]:
    context, artifacts = _optimized_artifacts()
    compare_result = stages_module._stage_compare(context, artifacts, 0.02)
    assert compare_result.status is StageStatus.PASS
    return context, artifacts


def test_explain_fails_when_analyze_output_is_unavailable() -> None:
    context = _context()
    artifacts = RunArtifacts()

    result = stages_module._stage_explain(context, artifacts)

    assert result.status is StageStatus.FAIL
    assert "absent from the run" in result.summary or "unavailable" in result.summary


def test_explain_converts_zero_statements_to_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    context, artifacts = _compared_artifacts()

    def _raise(*args: object, **kwargs: object) -> None:
        raise ExplanationInputError("forced for test")

    monkeypatch.setattr(stages_module, "build_explanation", _raise)

    result = stages_module._stage_explain(context, artifacts)

    assert result.status is StageStatus.FAIL
    assert "zero statements" in result.summary


def test_explain_passes_and_produces_current_and_proposed_statements() -> None:
    context, artifacts = _compared_artifacts()

    result = stages_module._stage_explain(context, artifacts)

    assert result.status is StageStatus.PASS
    assert artifacts.explanation is not None
    assert len(artifacts.explanation.statements) >= 2


def test_explain_renders_a_qualified_statement_for_a_within_tolerance_compliance_breach(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """This round's F1 -- EXPLAIN must never contradict COMPARE's own accepted verdict.

    Mirrors the real flagship scenario: COMPARE PASSes because every
    reported breach is within `_COMPLIANCE_TOLERANCE`
    (`artifacts.proposed_compliance_within_tolerance` is recorded `True`),
    but `proposed_compliance_report.is_compliant` is still `False`
    (`evaluate_mandate` stays exact/zero-tolerance). EXPLAIN must render
    the qualified `TEMPLATE_PROPOSED_COMPLIANCE_WITHIN_TOLERANCE`
    statement here, never the unqualified `TEMPLATE_PROPOSED_COMPLIANCE_
    BREACH` one -- rendering the latter in the same run COMPARE accepted
    is exactly the misleading, self-contradictory statement this finding
    exists to prevent.
    """
    context, artifacts = _optimized_artifacts()

    noise_level_excess = stages_module._COMPLIANCE_TOLERANCE / 2
    breaching_report = ComplianceReport(
        mandate_id=context.mandate.mandate_id,
        rule_digest="forced-for-test",
        evaluations=(
            RuleEvaluation(
                rule_id="MAX",
                status=RuleStatus.BREACH,
                measured_value={"AAPL": 0.6 + noise_level_excess, "MSFT": 0.4},
                limit=0.6,
                affected_tickers=("AAPL",),
            ),
        ),
    )

    def _fake_evaluate_mandate(*args: object, **kwargs: object) -> ComplianceReport:
        return breaching_report

    monkeypatch.setattr(stages_module, "evaluate_mandate", _fake_evaluate_mandate)
    compare_result = stages_module._stage_compare(context, artifacts, 0.02)
    assert compare_result.status is StageStatus.PASS
    assert artifacts.proposed_compliance_within_tolerance is True

    result = stages_module._stage_explain(context, artifacts)

    assert result.status is StageStatus.PASS
    assert artifacts.explanation is not None
    template_ids = [s.template_id for s in artifacts.explanation.statements]
    assert TEMPLATE_PROPOSED_COMPLIANCE_WITHIN_TOLERANCE in template_ids
    assert TEMPLATE_PROPOSED_COMPLIANCE_BREACH not in template_ids
    within_tolerance_statement = next(
        s
        for s in artifacts.explanation.statements
        if s.template_id == TEMPLATE_PROPOSED_COMPLIANCE_WITHIN_TOLERANCE
    )
    assert "breaches" not in within_tolerance_statement.text
    assert "tolerance" in within_tolerance_statement.text


def test_explain_reports_current_portfolio_only_when_optimize_never_ran() -> None:
    context, artifacts = _transformed_artifacts()
    analyze_result = stages_module._stage_analyze(context, artifacts, 0.02, AnalyzeThresholds())
    assert analyze_result.status in (StageStatus.PASS, StageStatus.WARN)
    check_mandate_result = stages_module._stage_check_mandate(context, artifacts)
    assert check_mandate_result.status in (StageStatus.PASS, StageStatus.WARN)

    result = stages_module._stage_explain(context, artifacts)

    assert result.status is StageStatus.PASS
    assert artifacts.comparison_result is None


# =============================================================================
# STAGE 8 EXPLAIN -- BUILD_BACKLOG.md ticket 4.11, AssumptionsAndLimitations
# =============================================================================


def test_explain_populates_assumptions_and_limitations_from_this_run_own_objects() -> None:
    """`AssumptionsAndLimitations` is assembled by reference to THIS run's own context/artifacts
    -- `mandate` is `context.mandate` itself (not a copy), and `mandate_rule_digest` is the
    same digest STAGE 5 CHECK_MANDATE already computed, reused rather than recomputed."""
    context, artifacts = _compared_artifacts()

    result = stages_module._stage_explain(context, artifacts)

    assert result.status is StageStatus.PASS
    assert artifacts.assumptions_and_limitations is not None
    disclosure = artifacts.assumptions_and_limitations
    assert disclosure.mandate is context.mandate
    assert artifacts.compliance_report is not None
    assert disclosure.mandate_rule_digest == artifacts.compliance_report.rule_digest
    assert artifacts.current_sharpe is not None
    assert disclosure.risk_free_rate == artifacts.current_sharpe.risk_free_rate


def test_explain_discloses_the_exact_quality_thresholds_instance_passed_in_by_identity() -> None:
    """Two distinct `QualityThresholds` instances produce two distinct disclosed objects --
    proof `_stage_explain` reads whatever instance it was given, not a fresh hardcoded default."""
    context, artifacts = _compared_artifacts()
    strict_thresholds = QualityThresholds(fail_coverage_ratio=0.81, warn_coverage_ratio=0.91)

    result = stages_module._stage_explain(context, artifacts, strict_thresholds)

    assert result.status is StageStatus.PASS
    assert artifacts.assumptions_and_limitations is not None
    assert artifacts.assumptions_and_limitations.quality_thresholds is strict_thresholds
    assert artifacts.assumptions_and_limitations.quality_thresholds.fail_coverage_ratio == 0.81


def test_explain_defaults_quality_thresholds_disclosure_when_none_is_given() -> None:
    """Omitting `quality_thresholds` (existing call sites, unmodified) still populates
    disclosure, using `QualityThresholds()`'s own documented defaults."""
    context, artifacts = _compared_artifacts()

    result = stages_module._stage_explain(context, artifacts)

    assert result.status is StageStatus.PASS
    assert artifacts.assumptions_and_limitations is not None
    assert (
        artifacts.assumptions_and_limitations.quality_thresholds.fail_coverage_ratio
        == QualityThresholds().fail_coverage_ratio
    )


def test_explain_does_not_populate_assumptions_and_limitations_when_it_fails() -> None:
    context = _context()
    artifacts = RunArtifacts()

    result = stages_module._stage_explain(context, artifacts)

    assert result.status is StageStatus.FAIL
    assert artifacts.assumptions_and_limitations is None


def test_build_stage_sequence_wires_resolved_quality_thresholds_into_disclosure_by_identity() -> (
    None
):
    """`build_stage_sequence`'s own EXPLAIN closure passes the SAME resolved `QualityThresholds`
    instance STAGE 2 VALIDATE evaluated this run's checks against -- not a second, freshly
    constructed one -- so disclosure can never silently disagree with what VALIDATE used."""
    custom_thresholds = QualityThresholds(fail_coverage_ratio=0.5, warn_coverage_ratio=0.6)
    tickers = ("SYNA", "SYNB", "SYNC", "SYND", "SYNE", "SYNF", "SYNG", "SYNH", "SYNI")
    csv_rows = [f"{ticker},{1.0 / len(tickers):.6f}" for ticker in tickers]
    csv_text = "ticker,weight\n" + "\n".join(csv_rows) + "\n"

    result = run_full_pipeline(
        csv_text=csv_text,
        mandate_id="balanced-mandate-v1",
        as_of=date(2022, 12, 30),
        lookback=timedelta(days=365 * 3),
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=FixtureProvider(),
        risk_free_rate=0.02,
        quality_thresholds=custom_thresholds,
    )

    assert result.artifacts.assumptions_and_limitations is not None
    assert result.artifacts.assumptions_and_limitations.quality_thresholds is custom_thresholds


# =============================================================================
# build_stage_sequence -- two calls never share state
# =============================================================================


def test_build_stage_sequence_gives_two_calls_independent_artifacts() -> None:
    assembly_one = build_stage_sequence(provider=_stub_provider(), risk_free_rate=0.02)
    assembly_two = build_stage_sequence(provider=_stub_provider(), risk_free_rate=0.02)

    assert assembly_one.artifacts is not assembly_two.artifacts
    assert len(assembly_one.stages) == 8
    assert [stage.name for stage in assembly_one.stages] == list(StageName)


def test_build_stage_sequence_run_through_run_pipeline_records_every_stage_result() -> None:
    assembly = build_stage_sequence(provider=_stub_provider(), risk_free_rate=0.02)
    context = _context(as_of=_TWO_TICKER_AS_OF, lookback=_TWO_TICKER_LOOKBACK)

    outcome = run_pipeline(context, assembly.stages)

    assert len(assembly.artifacts.stage_results) == len(outcome.results)
    assert tuple(assembly.artifacts.stage_results) == outcome.results


# =============================================================================
# run_full_pipeline -- the composition root. See pipeline/stages.py's own
# "DESIGN DECISION 2" docstring.
# =============================================================================


def test_run_full_pipeline_halts_at_ingest_for_a_malformed_csv_and_marks_seven_not_run() -> None:
    csv_text = "ticker,weight\nAAPL,0.6\nAAPL,0.4\n"  # duplicate ticker

    result = run_full_pipeline(
        csv_text=csv_text,
        mandate_id="balanced-mandate-v1",
        as_of=date(2022, 12, 30),
        lookback=timedelta(days=365 * 3),
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=FixtureProvider(),
        risk_free_rate=0.02,
    )

    assert result.context is None
    assert result.outcome.halted is True
    assert result.outcome.halted_at is StageName.INGEST
    assert len(result.outcome.results) == 8
    assert result.outcome.results[0].status is StageStatus.FAIL
    assert all(r.status is StageStatus.NOT_RUN for r in result.outcome.results[1:])


def test_run_full_pipeline_halts_at_ingest_for_an_unknown_mandate_id() -> None:
    csv_text = "ticker,weight\nAAPL,0.6\nMSFT,0.4\n"

    result = run_full_pipeline(
        csv_text=csv_text,
        mandate_id="no-such-mandate",
        as_of=date(2022, 12, 30),
        lookback=timedelta(days=365 * 3),
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=FixtureProvider(),
        risk_free_rate=0.02,
    )

    assert result.outcome.halted_at is StageName.INGEST
    assert all(r.status is StageStatus.NOT_RUN for r in result.outcome.results[1:])


def test_run_full_pipeline_end_to_end_happy_path_against_the_real_fixture_panel() -> None:
    """The flagship integration proof: real CSV, real FixtureProvider, real balanced-mandate-v1.

    Mirrors MVP_SPEC.md §6.1's own happy-path narrative: a breaching
    current portfolio (SYNA overweight at 30%, breaching MAX_POSITION's
    25% cap) rebalanced into a compliant proposal.
    """
    assert DEFAULT_SAMPLE_BALANCED_PANEL_PATH.exists()
    tickers = ("SYNA", "SYNB", "SYNC", "SYND", "SYNE", "SYNF", "SYNG", "SYNH", "SYNI")
    rows = [f"{tickers[0]},0.30"] + [f"{ticker},0.0875" for ticker in tickers[1:]]
    csv_text = "ticker,weight\n" + "\n".join(rows) + "\n"

    result = run_full_pipeline(
        csv_text=csv_text,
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

    assert result.context is not None
    assert result.outcome.halted is False
    assert [r.stage for r in result.outcome.results] == list(StageName)
    assert all(r.status in (StageStatus.PASS, StageStatus.WARN) for r in result.outcome.results)

    # The current portfolio genuinely breaches MAX_POSITION (SYNA at 30% > 25%).
    by_stage = {r.stage: r for r in result.outcome.results}
    assert by_stage[StageName.CHECK_MANDATE].status is StageStatus.WARN
    assert result.artifacts.compliance_report is not None
    assert not result.artifacts.compliance_report.is_compliant

    # The proposed portfolio is genuinely different and its own compliance was verified.
    assert result.artifacts.optimization_result is not None
    assert result.artifacts.comparison_result is not None
    assert result.artifacts.proposed_compliance_report is not None
    # F5 (revision cycle) -- deliberately NOT `assert ... .is_compliant`.
    # `evaluate_mandate` is exact/zero-tolerance (correct for its own
    # STAGE 5 use case); a solved weight legitimately sitting on a
    # mandate bound to floating-point precision can report a technical
    # BREACH here even though STAGE 7's own tolerance-aware cross-check
    # (this same `_stage_compare` run, which already passed COMPARE --
    # see `halted is False` above) correctly treated it as solver noise,
    # not a real violation. What genuinely proves STAGE 7 accepted the
    # proposed portfolio is (a) the run did not halt at COMPARE, already
    # asserted above, and (b) every breach the report DOES carry, if any,
    # is within `_COMPLIANCE_TOLERANCE` -- the same tolerance `_stage_
    # compare` itself used to decide to PASS.
    for evaluation in result.artifacts.proposed_compliance_report.evaluations:
        if evaluation.status is not RuleStatus.BREACH:
            continue
        for ticker in evaluation.affected_tickers:
            excess = abs(evaluation.measured_value[ticker] - evaluation.limit)
            assert excess <= stages_module._COMPLIANCE_TOLERANCE, (
                f"rule={evaluation.rule_id!r} ticker={ticker!r} excess={excess!r} "
                f"exceeds _COMPLIANCE_TOLERANCE={stages_module._COMPLIANCE_TOLERANCE!r}"
            )
    assert 0.0 <= result.artifacts.comparison_result.trade_list.turnover <= 1.0

    # A real, non-empty explanation was produced.
    assert result.artifacts.explanation is not None
    assert len(result.artifacts.explanation.statements) >= 2

    # BUILD_BACKLOG.md ticket 4.11 -- AssumptionsAndLimitations discloses
    # the real balanced-mandate-v1 rules, genuinely read from the
    # committed config/mandates.yaml (TECH_SPEC.md §3.3's own worked
    # example: a 25% per-position ceiling, a 0% floor).
    assert result.artifacts.assumptions_and_limitations is not None
    disclosed_mandate = result.artifacts.assumptions_and_limitations.mandate
    assert disclosed_mandate.mandate_id == "balanced-mandate-v1"
    assert disclosed_mandate is result.context.mandate
    max_position_rule = next(r for r in disclosed_mandate.rules if r.id == "MAX_POSITION")
    assert max_position_rule.limit == 0.25

    # This round's F1 -- EXPLAIN must never contradict COMPARE's own
    # accepted verdict for the same run. The real fixture's proposed
    # portfolio has three noise-level (~1e-16 excess) MAX_POSITION
    # "breaches" that COMPARE already correctly judged as solver
    # tolerance (asserted above) -- EXPLAIN must render the qualified
    # TEMPLATE_PROPOSED_COMPLIANCE_WITHIN_TOLERANCE statement for the
    # PROPOSED portfolio, never the unqualified TEMPLATE_PROPOSED_
    # COMPLIANCE_BREACH one, and that statement's own text must not claim
    # an unqualified "breaches". (The CURRENT portfolio's own statement
    # legitimately says "breaches" -- SYNA at 30% is a real, non-noise
    # breach of MAX_POSITION's 25% cap -- so this check is scoped to only
    # the proposed-portfolio statements, not the whole explanation.)
    assert result.artifacts.proposed_compliance_within_tolerance is True
    proposed_statements = [
        s
        for s in result.artifacts.explanation.statements
        if s.template_id.startswith("proposed_portfolio")
    ]
    proposed_template_ids = [s.template_id for s in proposed_statements]
    assert TEMPLATE_PROPOSED_COMPLIANCE_WITHIN_TOLERANCE in proposed_template_ids
    assert TEMPLATE_PROPOSED_COMPLIANCE_BREACH not in proposed_template_ids
    assert all("breaches" not in s.text for s in proposed_statements)
