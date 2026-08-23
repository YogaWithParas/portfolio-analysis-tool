"""The eight stages — TECH_SPEC.md §3.1 / §4. BUILD_BACKLOG.md ticket 4.3.

Thin orchestration around already-built, already-reviewed `domain/`
logic — TECH_SPEC.md §9: "A stage catches its own typed exceptions and
converts them to `StageResult(FAIL, ...)`. Unexpected exceptions
propagate ... A crash is preferable to a wrong number." Every `_stage_*`
function below catches only the specific, already-defined typed
exceptions its own underlying domain calls document, and lets anything
else propagate uncaught, exactly as `pipeline/runner.py`'s own
already-tested behaviour (ticket 4.2) requires.

=============================================================================
DESIGN DECISION 1 — inter-stage data threading
=============================================================================

`pipeline/runner.py`'s own docstring (ticket 4.2) left this open
deliberately: "How a later stage obtains state produced by an earlier one
(e.g. TRANSFORM's μ/Σ for ANALYZE) ... is that ticket's own design
question." `PipelineStage.run: Callable[[RunContext], StageResult]` and
`RunContext`'s frozen field set (ticket 4.1) are both already reviewed
and are not modified by this ticket — see the ticket brief's own
instruction to prefer an additive extension over touching either.

**Chosen design: closures over a private, mutable, per-run accumulator
(`RunArtifacts`), built fresh by `build_stage_sequence()` on every call.**
Nothing is added to `RunContext` or to `PipelineStage`/`run_pipeline`'s
signatures. `build_stage_sequence(...)` is a factory: given the run's
injected dependencies (a `PriceProvider`, thresholds, the risk-free rate,
the optimizer objective), it constructs ONE fresh `RunArtifacts()` and
returns eight `PipelineStage` objects, each a closure over that SAME
`RunArtifacts` instance and over whichever dependencies that one stage
needs. A stage that computes something a later stage needs (TRANSFORM's
μ/Σ; VALIDATE's aligned `PriceSet`; ANALYZE's current-portfolio
analytics; CHECK_MANDATE's `ComplianceReport`; OPTIMIZE's proposed
weights) writes it onto `artifacts`; a later stage reads it back off the
SAME object. Two separate calls to `build_stage_sequence()` (e.g. two
different runs) never share an `artifacts` instance — each call's
closures capture their own, independent object — so there is no
cross-run leakage.

This was chosen over the alternative the ticket brief raised (a mutable
field added to `RunContext` itself, e.g. `artifacts: dict`) because it
requires touching NEITHER of ticket 4.1/4.2's already-reviewed,
already-tested public contracts at all — not even an additive field —
which is the more conservative of the two options the brief explicitly
permitted, and keeps `RunContext` exactly what its own docstring already
says it is: "the semantic inputs a single run threads through every one
of its eight stages" (i.e. inputs, not scratch space).

`RunArtifacts` also accumulates each stage's own `StageResult` (via
`build_stage_sequence`'s generic `_record` wrapper, applied uniformly to
every stage) — this is what lets EXPLAIN (STAGE 8's own INPUT is "all
prior stage outputs" per TECH_SPEC.md §4) see the WARN history of every
stage that ran before it, which is otherwise invisible to any individual
stage closure under `PipelineStage.run`'s minimal, already-reviewed
contract.

=============================================================================
DESIGN DECISION 2 — reconciling STAGE 1 INGEST's raw-CSV failure surface
with RunContext's already-ingested shape
=============================================================================

TECH_SPEC.md §4 STAGE 1's own FAILURE CONDITION table is a raw-CSV-facing
surface (unreadable file, ambiguous columns, duplicate tickers,
non-numeric weights, unknown mandate id, ...). But `RunContext.portfolio`
is typed `Weights` and `RunContext.mandate` is typed `MandateSpec`
(ticket 4.1, unmodified) — both are already-valid, already-resolved
values by construction; `RunContext` structurally cannot represent "a CSV
whose columns are ambiguous" (there is no raw-source field to hold one).
Given `PipelineStage.run`'s fixed `Callable[[RunContext], StageResult]`
contract, a `PipelineStage` closure reachable only via an already-built
`RunContext` cannot be the thing that first parses a raw CSV — by the
time a `RunContext` exists, real ingestion must already have happened.

**Resolution, made explicit, not silently assumed:** this module builds
TWO complementary things.

1. **The real, standalone STAGE 1 capability**
   (`domain/ingest.py` + `adapters/ingest.py`, this same ticket) —
   directly callable, independent of `RunContext`/`run_pipeline`
   entirely, implementing literally every FAILURE CONDITION in TECH_SPEC's
   table against a raw CSV source. `tests/test_ingest.py` proves every one
   of them against fabricated CSV fixtures, per the ticket brief's own
   instruction.
2. **`run_full_pipeline()`** (this module, below) — the composition root
   that reconciles the two: it calls `adapters/ingest.py`'s
   `ingest_portfolio_from_csv_text` FIRST. If that raises, `run_pipeline`
   is never called at all (there is no `RunContext` to give it) — instead
   this function hand-builds the exact `RunOutcome` shape `run_pipeline`
   itself would have produced for an INGEST-stage `FAIL` (one `FAIL` for
   `StageName.INGEST`, `NOT_RUN` for the remaining seven, in
   `StageName`'s own — already pipeline-ordered — enum order), so the
   caller sees the identical AC-1 shape (MVP_SPEC.md §6.3: "Sequence:
   `INGEST` `FAIL` -> all seven downstream stages `NOT_RUN`") regardless
   of which of the two paths actually detected the failure. If ingestion
   succeeds, a `RunContext` is built directly from its result and handed
   to `run_pipeline` as normal.

Given this, the `INGEST` `PipelineStage` closone built by
`build_stage_sequence` (`_stage_ingest`, below) is only ever reached once
ingestion has already succeeded (whether via `run_full_pipeline` or a
caller who built a valid `RunContext` some other way) — within
`run_pipeline`'s own sequential execution it is a genuine, real,
independently-testable re-validation of the two numeric invariants that
remain meaningful given only an already-constructed `Weights`
(long-only; plausible weight sum), a defensive backstop against a
`RunContext` built by hand (e.g. directly in a test) bypassing real
ingestion — and, when `build_stage_sequence` was given the
`PortfolioInput` ingestion actually produced (as `run_full_pipeline`
always supplies), it reports the two WARN conditions (percentage-unit
interpretation; normalisation) truthfully from that narrative. It never
raises the CSV-shape FAIL conditions itself — those are raised earlier,
by `ingest_portfolio_from_csv_text`, and are proven via
`run_full_pipeline`'s own end-to-end tests plus `test_ingest.py`'s direct
unit tests.

=============================================================================
DESIGN DECISION 3 — AC-7 identity assertion, at the orchestration layer
=============================================================================

`domain/comparison.py`'s `compare_portfolios` structurally prevents
supplying two different mu/Sigma pairs (one `mu`, one `sigma` parameter,
used for both sides — see that module's own docstring). This module adds
the complementary, genuinely runtime check: `RunArtifacts` records which
`mu`/`sigma` OBJECT REFERENCE `_stage_analyze` actually used
(`mu_ref_used_in_analyze`/`sigma_ref_used_in_analyze`), and
`_stage_compare` asserts, by `is` identity (never `==`), that those match
the canonical `artifacts.mu`/`artifacts.sigma` TRANSFORM produced —
raising `domain/comparison.py`'s `ConventionMismatch` if not. In normal
operation this can never fire (every stage in this module reads
`artifacts.mu`/`.sigma` directly, never a copy) — it exists, and is
directly tested, as a genuine structural safety net: `tests/test_stages.py`
constructs a `RunArtifacts` by hand with a deliberately mismatched
recorded reference and proves the check fires.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from portfolio_decision_engine.adapters.ingest import ingest_portfolio_from_csv_text
from portfolio_decision_engine.domain.analytics import (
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
    daily_simple_returns,
    expected_returns,
    marginal_risk_contribution,
    portfolio_expected_return,
    portfolio_volatility,
    realized_cagr,
    sharpe_ratio,
)
from portfolio_decision_engine.domain.comparison import (
    ComparisonResult,
    ConventionMismatch,
    TurnoverRangeError,
    compare_portfolios,
)
from portfolio_decision_engine.domain.explanation import (
    AssumptionsAndLimitations,
    Explanation,
    ExplanationInputError,
    Statement,
    assemble_assumptions_and_limitations,
    build_current_portfolio_explanation,
    build_explanation,
    build_proposed_portfolio_explanation,
)
from portfolio_decision_engine.domain.ingest import PortfolioInput
from portfolio_decision_engine.domain.mandate import (
    ComplianceReport,
    InvertedPositionBoundError,
    RuleStatus,
    RuleTickerNotFound,
    RuleTickerNotInUniverse,
    evaluate_mandate,
    merged_position_bounds,
    scan_for_contradictions,
)
from portfolio_decision_engine.domain.market_data import PriceHistoryResult, PriceProvider
from portfolio_decision_engine.domain.optimizer import (
    MandateInfeasible,
    Objective,
    OptimizationResult,
    OptimizerNonConvergenceError,
    PostSolveConstraintViolationError,
    optimize_portfolio,
    verify_solution,
)
from portfolio_decision_engine.domain.portfolio import UniverseMismatch
from portfolio_decision_engine.domain.quality import (
    CheckStatus,
    DataQualityReport,
    HistoryCoverageReport,
    PriceSet,
    QualityThresholds,
    build_history_coverage_report,
    build_price_set,
    run_common_window_checks,
    run_coverage_threshold_checks,
    run_registered_checks,
)
from portfolio_decision_engine.pipeline.context import (
    RunContext,
    StageName,
    StageResult,
    StageStatus,
)
from portfolio_decision_engine.pipeline.logging import get_stage_logger, log_stage_result
from portfolio_decision_engine.pipeline.runner import PipelineStage, RunOutcome, run_pipeline

# The maximum |weight - bound| a solved weight may sit from a mandate
# bound before it is considered genuinely "at" that bound for STAGE 6's
# own "solution is on the boundary of many constraints simultaneously"
# WARN condition. Mirrors `domain/optimizer.py`'s own
# `_POST_SOLVE_CONSTRAINT_TOLERANCE` (1e-6) precedent for "how much
# solver floating-point noise is acceptable" — named here, not a bare
# literal, per TECH_SPEC.md §8's "no magic numbers in code".
_BINDING_BOUND_TOLERANCE = 1e-6

# STAGE 7 COMPARE's own tolerance for its "proposed compliance evaluation
# contradicts the optimizer's post-solve verification" cross-check (see
# `_stage_compare`, below). `domain/mandate.py`'s `evaluate_mandate` is
# deliberately exact/zero-tolerance -- correct for its own STAGE 5
# CHECK_MANDATE use case (a human-declared portfolio, where even a tiny
# real excess over a bound is worth reporting) -- but `optimize_portfolio`'s
# solved weights legitimately carry floating-point noise at active bounds
# (SLSQP drives a binding variable to its bound to machine precision, not
# exactly to it). Re-running `evaluate_mandate` on that solved output and
# trusting its raw, exact verdict therefore produces false positives at
# the ~1e-16 scale on every mandate with a binding bound -- not a real
# internal inconsistency. This mirrors `domain/optimizer.py`'s own,
# already-reviewed `_POST_SOLVE_CONSTRAINT_TOLERANCE` (1e-6) value and its
# `verify_solution` docstring's own reasoning ("solver floating-point
# noise around a bound it genuinely satisfies, not a real violation") --
# the identical class of noise, at STAGE 7 instead of STAGE 6. Not
# imported directly from `domain/optimizer.py` since that name is
# module-private there; kept as its own named constant here (never a bare
# literal, per TECH_SPEC.md §8) so STAGE 7's own tolerance can be reasoned
# about and tested independently of STAGE 6's.
_COMPLIANCE_TOLERANCE = 1e-6


# =============================================================================
# Stage-level thresholds — see this module's own docstring for why these
# live here (pipeline-orchestration-level decision thresholds specific to
# TRANSFORM/ANALYZE/OPTIMIZE's own FAIL/WARN cutoffs) rather than in
# domain/analytics.py or domain/optimizer.py, mirroring
# `domain/quality.py`'s own `QualityThresholds` precedent: named,
# injectable, documented, sensible defaults, not yet YAML-loaded (no
# config/thresholds.yaml loader exists in this repository yet).
# =============================================================================


@dataclass(frozen=True)
class TransformThresholds:
    """STAGE 3 TRANSFORM's own condition-number/shrinkage/observation-count FAIL/WARN cutoffs.

    - `min_common_observations`: the fewest observations the *returns*
      panel (`daily_simple_returns`'s own output, i.e. `len(returns)`)
      TRANSFORM actually estimates mu/Sigma from may have before FAILing
      -- TECH_SPEC.md §4 STAGE 3's own FAILURE CONDITION: "common
      observations below `min_common_observations`". This is deliberately
      a DIFFERENT count from `domain/quality.py`'s
      `QualityThresholds.min_common_observations`, which gates the raw
      *price panel's* business-day span at STAGE 2 VALIDATE --
      `daily_simple_returns` drops the panel's first row
      (`pct_change().iloc[1:]`), so the returns series is always exactly
      one observation shorter than the price panel it was built from.
      this field is STAGE 3's own, independent check against the actual
      returns count, not a re-check of STAGE 2's already-passed panel
      count. Defaults to `QualityThresholds().min_common_observations - 1`
      (`59`, one less than STAGE 2's own `60`) precisely so a panel that
      exactly clears STAGE 2 VALIDATE's floor also clears STAGE 3
      TRANSFORM's floor -- a panel of exactly `QualityThresholds().
      min_common_observations` price rows produces exactly one fewer
      return observation, so subtracting 1 from that same default keeps
      the two thresholds' *intent* aligned (the same "roughly three
      trading months" floor, applied consistently across the one-row
      offset) rather than spuriously re-FAILing a panel STAGE 2 itself
      just accepted. A caller who wants a specific STAGE 3 floor,
      independent of STAGE 2's own default, can still set this field
      explicitly.
    - `max_condition_number`: Sigma's condition number above this FAILs.
    - `warn_condition_number`: Sigma's condition number above this (but
      at or below `max_condition_number`) WARNs.
    - `warn_shrinkage`: Ledoit-Wolf shrinkage intensity above this WARNs
      (a very noisy sample covariance, per TECH_SPEC.md §4 STAGE 3).
    """

    min_common_observations: int = QualityThresholds().min_common_observations - 1
    max_condition_number: float = 1e8
    warn_condition_number: float = 1e6
    warn_shrinkage: float = 0.8

    def __post_init__(self) -> None:
        if self.min_common_observations < 0:
            raise ValueError(
                "min_common_observations must be >= 0, got "
                f"{self.min_common_observations!r}"
            )
        if self.max_condition_number <= 0.0:
            raise ValueError("max_condition_number must be positive")
        if self.warn_condition_number <= 0.0:
            raise ValueError("warn_condition_number must be positive")
        if self.warn_condition_number > self.max_condition_number:
            raise ValueError("warn_condition_number must be <= max_condition_number")
        if not 0.0 <= self.warn_shrinkage <= 1.0:
            raise ValueError("warn_shrinkage must be in [0.0, 1.0]")


@dataclass(frozen=True)
class AnalyzeThresholds:
    """STAGE 4 ANALYZE's own concentration WARN cutoffs.

    - `warn_effective_n`: effective N below this WARNs.
    - `warn_risk_concentration`: a single holding's share of total risk
      above this WARNs.
    """

    warn_effective_n: float = 3.0
    warn_risk_concentration: float = 0.40

    def __post_init__(self) -> None:
        if self.warn_effective_n <= 0.0:
            raise ValueError("warn_effective_n must be positive")
        if not 0.0 < self.warn_risk_concentration <= 1.0:
            raise ValueError("warn_risk_concentration must be in (0.0, 1.0]")


@dataclass(frozen=True)
class OptimizeThresholds:
    """STAGE 6 OPTIMIZE's own "many binding constraints" WARN cutoff.

    `warn_binding_constraint_fraction`: WARN if more than this fraction
    of the universe's tickers sit at a binding mandate bound.
    """

    warn_binding_constraint_fraction: float = 0.5

    def __post_init__(self) -> None:
        if not 0.0 < self.warn_binding_constraint_fraction <= 1.0:
            raise ValueError("warn_binding_constraint_fraction must be in (0.0, 1.0]")


# =============================================================================
# RunArtifacts — see this module's docstring, "DESIGN DECISION 1".
# =============================================================================


@dataclass
class RunArtifacts:
    """Mutable, per-run, inter-stage accumulator. See this module's own docstring.

    Deliberately NOT frozen — this is a working buffer stage closures
    write to and read from, not a value object with an identity/equality
    contract (unlike every `frozen=True` domain type in this codebase).
    A fresh instance is created by every call to `build_stage_sequence`;
    never shared across two different runs.
    """

    price_history: PriceHistoryResult | None = None
    coverage_report: HistoryCoverageReport | None = None
    price_set: PriceSet | None = None
    quality_report: DataQualityReport | None = None

    returns: ReturnSet | None = None
    mu: ExpectedReturns | None = None
    sigma: CovarianceMatrix | None = None
    realized_cagr: dict[str, RealizedCAGR] = field(default_factory=dict)

    current_expected_return: PortfolioExpectedReturn | None = None
    current_volatility: PortfolioVolatility | None = None
    current_sharpe: PortfolioSharpeRatio | None = None
    current_marginal_risk: MarginalRiskContribution | None = None
    current_component_risk: ComponentRiskContribution | None = None
    current_concentration: ConcentrationMetrics | None = None
    top_risk_ticker: str | None = None
    top_risk_share: float | None = None
    # See this module's docstring, "DESIGN DECISION 3" — the mu/sigma
    # object references ANALYZE actually used, recorded for COMPARE's own
    # identity check.
    mu_ref_used_in_analyze: ExpectedReturns | None = None
    sigma_ref_used_in_analyze: CovarianceMatrix | None = None

    compliance_report: ComplianceReport | None = None

    optimization_result: OptimizationResult | None = None

    comparison_result: ComparisonResult | None = None
    proposed_compliance_report: ComplianceReport | None = None
    # STAGE 7's own tolerance-aware judgment (see `_COMPLIANCE_TOLERANCE`,
    # `_stage_compare`) about `proposed_compliance_report`: `True` iff
    # `_stage_compare` reached its PASS return -- i.e. every breach (if
    # any) `proposed_compliance_report` carries has a measured excess
    # within `_COMPLIANCE_TOLERANCE`. Threaded to EXPLAIN (STAGE 8) so it
    # never renders an unqualified "breaches" statement about a portfolio
    # COMPARE itself already accepted one stage earlier -- see this
    # module's own revision-cycle notes on `_stage_compare`/`_stage_explain`.
    # `False` (never set) is the correct default for a run where COMPARE
    # never reached that PASS return (e.g. it FAILed, or never ran).
    proposed_compliance_within_tolerance: bool = False

    explanation: Explanation | None = None
    assumptions_and_limitations: AssumptionsAndLimitations | None = None

    # Every stage's own StageResult, appended by build_stage_sequence's
    # generic wrapper as each stage completes — see this module's
    # docstring, "DESIGN DECISION 1", final paragraph.
    stage_results: list[StageResult] = field(default_factory=list)


# =============================================================================
# STAGE 1 — INGEST
# =============================================================================


def _stage_ingest(
    context: RunContext,
    artifacts: RunArtifacts,
    portfolio_input: PortfolioInput | None,
) -> StageResult:
    """Re-validate `context.portfolio`'s numeric invariants. See this module's docstring.

    `portfolio_input`, when supplied (always the case via
    `run_full_pipeline`), carries the WARN-worthy narrative
    (unit interpretation, normalisation) a bare `Weights` cannot hold —
    used to report STAGE 1's two WARN conditions truthfully.
    """
    weights = context.portfolio

    non_positive = sorted(ticker for ticker in weights.tickers if weights[ticker] <= 0.0)
    if non_positive:
        return StageResult.fail(
            StageName.INGEST,
            f"{len(non_positive)} ticker(s) have a non-positive weight (long-only "
            f"violated): {non_positive}",
            detail={"non_positive_tickers": tuple(non_positive)},
        )

    total = sum(weights.values())
    if not 0.5 <= total <= 1.5:
        return StageResult.fail(
            StageName.INGEST,
            f"portfolio weight sum {total!r} is outside the plausible range [0.5, 1.5]",
            detail={"weight_sum": total},
        )

    warnings: list[str] = []
    detail: dict[str, object] = {}
    if portfolio_input is not None:
        if portfolio_input.unit_interpretation.value == "percentage":
            warnings.append(
                "weights were interpreted as percentages rather than decimals (raw sum "
                f"{portfolio_input.raw_weight_sum!r})"
            )
            detail["unit_interpretation"] = "percentage"
        if portfolio_input.normalized:
            warnings.append(
                f"raw weight sum was normalised to 1.0 (magnitude "
                f"{portfolio_input.normalization_magnitude!r})"
            )
            detail["normalization_magnitude"] = portfolio_input.normalization_magnitude

    if warnings:
        return StageResult.warn(StageName.INGEST, "; ".join(warnings), detail=detail)

    return StageResult.passed(StageName.INGEST, f"{len(weights)} ticker(s) ingested")


# =============================================================================
# STAGE 2 — VALIDATE
# =============================================================================


def _stage_validate(
    context: RunContext,
    artifacts: RunArtifacts,
    provider: PriceProvider,
    thresholds: QualityThresholds,
) -> StageResult:
    """Retrieve price history, run every registered data-quality check, align to a common window."""
    try:
        price_history = provider.get_price_history(
            context.portfolio.tickers, context.as_of, context.lookback
        )
    except ValueError as exc:
        # PriceProvider.get_price_history's own port docstring
        # (domain/market_data.py) makes "no promise about which
        # exception type; each adapter documents its own" -- every
        # concrete adapter built so far (UnresolvableTickerError,
        # UnknownFixtureTickerError, DuplicateTickerRequestError) is a
        # ValueError subclass. This is this stage's own typed conversion
        # of "the requested universe could not be resolved by the
        # provider" into StageResult.FAIL, scoped narrowly to this one
        # call so it cannot swallow a bug elsewhere in this function.
        return StageResult.fail(
            StageName.VALIDATE,
            f"price retrieval failed: {exc}",
            detail={"error": str(exc)},
        )

    artifacts.price_history = price_history
    panel = price_history.panel
    provenance = price_history.provenance

    coverage_report = build_history_coverage_report(panel, context.as_of, context.lookback)
    price_set = build_price_set(panel, coverage_report)
    artifacts.coverage_report = coverage_report
    artifacts.price_set = price_set

    combined_results = (
        run_registered_checks(panel, provenance, thresholds).results
        + run_coverage_threshold_checks(coverage_report, thresholds).results
        + run_common_window_checks(price_set, context.as_of, context.lookback, thresholds).results
    )
    quality_report = DataQualityReport(results=combined_results)
    artifacts.quality_report = quality_report

    non_passing = quality_report.non_passing()
    if quality_report.has_failed:
        failed = sorted(
            result.check_id for result in non_passing if result.status is CheckStatus.FAIL
        )
        return StageResult.fail(
            StageName.VALIDATE,
            f"{len(failed)} data-quality check(s) failed: {failed}",
            detail={"failed_checks": tuple(failed)},
        )
    if non_passing:
        warned = sorted(result.check_id for result in non_passing)
        return StageResult.warn(
            StageName.VALIDATE,
            f"{len(warned)} data-quality check(s) warned: {warned}",
            detail={"warned_checks": tuple(warned)},
        )

    return StageResult.passed(
        StageName.VALIDATE,
        f"{len(context.portfolio)} ticker(s) validated over "
        f"[{price_set.common_start}, {price_set.common_end}]",
    )


# =============================================================================
# STAGE 3 — TRANSFORM
# =============================================================================


def _stage_transform(
    context: RunContext,
    artifacts: RunArtifacts,
    thresholds: TransformThresholds,
) -> StageResult:
    """Compute daily returns, mu, Sigma and per-asset realized CAGR from VALIDATE's `PriceSet`."""
    assert artifacts.price_set is not None, "TRANSFORM requires VALIDATE's PriceSet"
    panel = artifacts.price_set.panel

    returns = daily_simple_returns(panel)
    artifacts.returns = returns

    observation_count = len(returns)
    if observation_count < thresholds.min_common_observations:
        return StageResult.fail(
            StageName.TRANSFORM,
            f"the return panel has {observation_count} common observation(s), below "
            f"min_common_observations={thresholds.min_common_observations!r}",
            detail={
                "observation_count": observation_count,
                "min_common_observations": thresholds.min_common_observations,
            },
        )

    if returns.tickers != context.portfolio.tickers:
        return StageResult.fail(
            StageName.TRANSFORM,
            "ticker labels of the return panel do not match the portfolio universe exactly "
            f"(returns={returns.tickers!r}, universe={context.portfolio.tickers!r})",
        )

    try:
        mu = expected_returns(returns)
        sigma = covariance_matrix(returns)
    except CovarianceIntegrityError as exc:
        return StageResult.fail(
            StageName.TRANSFORM, f"covariance matrix integrity check failed: {exc}"
        )
    except ValueError as exc:
        return StageResult.fail(StageName.TRANSFORM, f"unable to estimate mu/Sigma: {exc}")

    # Defensive backstop -- structurally pre-empted by the `returns.tickers`
    # check immediately above: `expected_returns`/`covariance_matrix` both
    # derive mu's/Sigma's own `.tickers` from that same `returns` object's
    # column set (`TickerLabelled.tickers`/`CovarianceMatrix.tickers` both
    # always return `sorted(...)` of their own frame's columns -- see
    # `domain/portfolio.py`'s `TickerLabelled.tickers` and
    # `domain/analytics.py`'s `covariance_matrix`), so mu.tickers and
    # sigma.tickers cannot actually diverge from `returns.tickers` (already
    # proven == `context.portfolio.tickers` above) for any real call
    # through this stage. Retained and tested directly via monkeypatch
    # (TECH_SPEC.md §9: never trust, always verify), mirroring this
    # module's own `RuleTickerNotFound`/`InvertedPositionBoundError`
    # precedent for a backstop that cannot fire via this stage's own call
    # path today.
    if mu.tickers != context.portfolio.tickers or sigma.tickers != context.portfolio.tickers:
        return StageResult.fail(
            StageName.TRANSFORM,
            "ticker labels of mu/Sigma do not match the portfolio universe exactly "
            f"(mu={mu.tickers!r}, sigma={sigma.tickers!r}, universe={context.portfolio.tickers!r})",
        )

    if sigma.condition_number > thresholds.max_condition_number:
        return StageResult.fail(
            StageName.TRANSFORM,
            f"Sigma condition number {sigma.condition_number!r} exceeds "
            f"max_condition_number={thresholds.max_condition_number!r}",
            detail={"condition_number": sigma.condition_number},
        )

    realized: dict[str, RealizedCAGR] = {}
    for ticker in returns.tickers:
        try:
            realized[ticker] = realized_cagr(returns.for_ticker(ticker))
        except ValueError:
            # A too-short/degenerate per-asset series has no well-defined
            # calendar-span CAGR -- RET_CAGR_REALIZED is a backward-looking
            # display statistic only (never a FAIL input, never plotted on
            # the plane), so a ticker without one is simply omitted here,
            # not a stage failure.
            continue

    artifacts.mu = mu
    artifacts.sigma = sigma
    artifacts.realized_cagr = realized

    warnings: list[str] = []
    if sigma.condition_number > thresholds.warn_condition_number:
        warnings.append(
            f"Sigma condition number {sigma.condition_number!r} exceeds "
            f"warn_condition_number={thresholds.warn_condition_number!r}"
        )
    if sigma.shrinkage_intensity > thresholds.warn_shrinkage:
        warnings.append(
            f"Ledoit-Wolf shrinkage intensity {sigma.shrinkage_intensity!r} exceeds "
            f"warn_shrinkage={thresholds.warn_shrinkage!r}"
        )

    if warnings:
        return StageResult.warn(StageName.TRANSFORM, "; ".join(warnings))

    return StageResult.passed(
        StageName.TRANSFORM,
        f"mu/Sigma estimated over {len(returns)} observation(s) for {len(mu)} ticker(s)",
    )


# =============================================================================
# STAGE 4 — ANALYZE
# =============================================================================


def _stage_analyze(
    context: RunContext,
    artifacts: RunArtifacts,
    risk_free_rate: float,
    thresholds: AnalyzeThresholds,
) -> StageResult:
    """Portfolio-level metrics, risk contribution and concentration for the current portfolio."""
    assert artifacts.mu is not None and artifacts.sigma is not None, (
        "ANALYZE requires TRANSFORM's mu/Sigma"
    )
    weights = context.portfolio
    mu = artifacts.mu
    sigma = artifacts.sigma

    try:
        expected_return = portfolio_expected_return(weights, mu)
        volatility = portfolio_volatility(weights, sigma)
        sharpe = sharpe_ratio(expected_return, volatility, risk_free_rate)
        marginal = marginal_risk_contribution(weights, sigma, volatility)
        component = component_risk_contribution(weights, marginal, volatility)
        concentration = concentration_metrics(weights)
    except UniverseMismatch as exc:
        return StageResult.fail(
            StageName.ANALYZE, f"weight labels do not match mu/Sigma labels exactly: {exc}"
        )
    except RiskContributionReconciliationError as exc:
        return StageResult.fail(
            StageName.ANALYZE,
            f"component risk contributions do not sum to total volatility: {exc}",
        )
    except PortfolioMetricError as exc:
        return StageResult.fail(StageName.ANALYZE, f"portfolio metric is invalid: {exc}")

    artifacts.current_expected_return = expected_return
    artifacts.current_volatility = volatility
    artifacts.current_sharpe = sharpe
    artifacts.current_marginal_risk = marginal
    artifacts.current_component_risk = component
    artifacts.current_concentration = concentration
    artifacts.mu_ref_used_in_analyze = mu
    artifacts.sigma_ref_used_in_analyze = sigma

    top_ticker = max(component.tickers, key=lambda ticker: component[ticker])
    top_share = component[top_ticker] / volatility.value
    artifacts.top_risk_ticker = top_ticker
    artifacts.top_risk_share = top_share

    warnings: list[str] = []
    if concentration.effective_n < thresholds.warn_effective_n:
        warnings.append(
            f"effective N {concentration.effective_n!r} is below "
            f"warn_effective_n={thresholds.warn_effective_n!r}"
        )
    if top_share > thresholds.warn_risk_concentration:
        warnings.append(
            f"{top_ticker} contributes {top_share!r} of total risk, exceeding "
            f"warn_risk_concentration={thresholds.warn_risk_concentration!r}"
        )

    detail = {"top_risk_contributor": top_ticker, "top_risk_share": top_share}
    if warnings:
        return StageResult.warn(StageName.ANALYZE, "; ".join(warnings), detail=detail)

    return StageResult.passed(
        StageName.ANALYZE,
        f"expected return {expected_return.value!r}, volatility {volatility.value!r}, "
        f"Sharpe {sharpe.value!r}",
        detail=detail,
    )


# =============================================================================
# STAGE 5 — CHECK MANDATE
# =============================================================================


def _stage_check_mandate(context: RunContext, artifacts: RunArtifacts) -> StageResult:
    """Run the deterministic contradiction scan, then evaluate every rule against current weights.
    """
    mandate = context.mandate
    weights = context.portfolio
    universe = weights.tickers

    try:
        contradictions = scan_for_contradictions(mandate, universe)
    except RuleTickerNotInUniverse as exc:
        return StageResult.fail(
            StageName.CHECK_MANDATE,
            f"a rule references a ticker or group absent from the universe: {exc}",
        )

    if contradictions:
        classes = sorted({finding.contradiction_class.value for finding in contradictions})
        rule_ids = sorted({rule_id for finding in contradictions for rule_id in finding.rule_ids})
        return StageResult.fail(
            StageName.CHECK_MANDATE,
            f"mandate {mandate.mandate_id!r} is contradictory under the deterministic scan "
            f"({len(contradictions)} finding(s), classes={classes}, rules={rule_ids})",
            detail={"contradiction_classes": tuple(classes), "rule_ids": tuple(rule_ids)},
        )

    try:
        report = evaluate_mandate(mandate, weights)
    except RuleTickerNotFound as exc:
        # Defensive backstop -- see this module's docstring: given this
        # stage always evaluates the mandate against the same `weights`
        # already validated (by identical universe) against
        # `scan_for_contradictions` immediately above, this branch is not
        # reachable via this stage's own call path, but is retained and
        # tested directly (never trust, always verify -- TECH_SPEC.md §9).
        return StageResult.fail(
            StageName.CHECK_MANDATE,
            f"a rule references a ticker or group absent from the universe: {exc}",
        )

    artifacts.compliance_report = report

    if not report.is_compliant:
        breached = sorted(
            evaluation.rule_id
            for evaluation in report.evaluations
            if evaluation.status is RuleStatus.BREACH
        )
        return StageResult.warn(
            StageName.CHECK_MANDATE,
            f"{report.breach_count} mandate rule(s) breached: {breached}",
            detail={"breached_rule_ids": tuple(breached)},
        )

    return StageResult.passed(
        StageName.CHECK_MANDATE, f"mandate {mandate.mandate_id!r}: fully compliant"
    )


# =============================================================================
# STAGE 6 — OPTIMIZE
# =============================================================================


def _stage_optimize(
    context: RunContext,
    artifacts: RunArtifacts,
    risk_free_rate: float,
    objective: Objective,
    thresholds: OptimizeThresholds,
) -> StageResult:
    """Solve for a mandate-compliant portfolio, verified against its own constraints."""
    assert artifacts.mu is not None and artifacts.sigma is not None, (
        "OPTIMIZE requires TRANSFORM's mu/Sigma"
    )
    mu = artifacts.mu
    sigma = artifacts.sigma
    universe = context.portfolio.tickers

    try:
        result = optimize_portfolio(
            mu, sigma, objective, risk_free_rate, universe, mandate=context.mandate
        )
    except MandateInfeasible as exc:
        return StageResult.fail(StageName.OPTIMIZE, str(exc))
    except OptimizerNonConvergenceError as exc:
        return StageResult.fail(StageName.OPTIMIZE, f"solver did not converge: {exc}")
    except PostSolveConstraintViolationError as exc:
        return StageResult.fail(StageName.OPTIMIZE, f"post-solve verification failed: {exc}")
    except InvertedPositionBoundError as exc:
        # Defensive backstop -- structurally pre-empted by
        # scan_for_contradictions inside CHECK_MANDATE (STAGE 5), which
        # already halts the run before OPTIMIZE is ever reached for a
        # mandate whose rules merge to an inverted per-ticker bound.
        # Retained and tested directly (TECH_SPEC.md §9: never trust,
        # always verify).
        return StageResult.fail(
            StageName.OPTIMIZE, f"mandate rules merge to an inverted bound: {exc}"
        )

    artifacts.optimization_result = result

    bounds = merged_position_bounds(context.mandate, universe)
    binding = sorted(
        ticker
        for ticker in universe
        if abs(result.weights[ticker] - bounds[ticker][0]) <= _BINDING_BOUND_TOLERANCE
        or abs(result.weights[ticker] - bounds[ticker][1]) <= _BINDING_BOUND_TOLERANCE
    )
    fraction = len(binding) / len(universe) if universe else 0.0

    if fraction > thresholds.warn_binding_constraint_fraction:
        return StageResult.warn(
            StageName.OPTIMIZE,
            f"{len(binding)} of {len(universe)} ticker(s) are at a binding mandate bound "
            f"({fraction:.0%}): {binding}",
            detail={"binding_tickers": tuple(binding)},
        )

    return StageResult.passed(
        StageName.OPTIMIZE,
        f"objective={objective.value}, converged in {result.diagnostics.iterations} "
        "iteration(s)",
    )


# =============================================================================
# STAGE 7 — COMPARE
# =============================================================================


def _stage_compare(
    context: RunContext, artifacts: RunArtifacts, risk_free_rate: float
) -> StageResult:
    """Assert convention identity, build the trade list, and cross-check proposed compliance."""
    assert artifacts.optimization_result is not None, "COMPARE requires OPTIMIZE's result"
    assert artifacts.mu is not None and artifacts.sigma is not None, (
        "COMPARE requires TRANSFORM's mu/Sigma"
    )

    # See this module's docstring, "DESIGN DECISION 3" -- AC-7's identity
    # assertion, made genuinely runtime-checkable.
    if (
        artifacts.mu_ref_used_in_analyze is not artifacts.mu
        or artifacts.sigma_ref_used_in_analyze is not artifacts.sigma
    ):
        return StageResult.fail(
            StageName.COMPARE,
            str(
                ConventionMismatch(
                    "convention identity violated: ANALYZE did not use the same mu/Sigma "
                    "object(s) TRANSFORM produced"
                )
            ),
        )

    current = context.portfolio
    proposed = artifacts.optimization_result.weights

    try:
        comparison = compare_portfolios(
            current, proposed, artifacts.mu, artifacts.sigma, risk_free_rate
        )
    except UniverseMismatch as exc:
        return StageResult.fail(
            StageName.COMPARE, f"universes differ between current and proposed: {exc}"
        )
    except TurnoverRangeError as exc:
        return StageResult.fail(StageName.COMPARE, f"turnover outside [0, 1]: {exc}")
    except RiskContributionReconciliationError as exc:
        # Defensive backstop, mirroring ANALYZE's own identical guard
        # (`_stage_analyze`, above) -- `compare_portfolios` (BUILD_BACKLOG.md
        # ticket 6.6) now computes each side's own component risk
        # contribution via the same already-reviewed
        # marginal_risk_contribution/component_risk_contribution functions
        # ANALYZE calls, so this should not fire in practice given ANALYZE
        # and OPTIMIZE already validated the current/proposed weights
        # respectively -- checked anyway, per TECH_SPEC.md §9.
        return StageResult.fail(
            StageName.COMPARE,
            f"component risk contributions do not sum to total volatility: {exc}",
        )
    except PortfolioMetricError as exc:
        # Defensive backstop -- see the RiskContributionReconciliationError
        # branch immediately above for why this should not fire in
        # practice.
        return StageResult.fail(StageName.COMPARE, f"portfolio metric is invalid: {exc}")

    try:
        verify_solution(proposed, context.mandate)
    except PostSolveConstraintViolationError as exc:
        return StageResult.fail(
            StageName.COMPARE,
            "proposed compliance evaluation contradicts the optimizer's post-solve "
            f"verification: {exc}",
        )

    proposed_compliance = evaluate_mandate(context.mandate, proposed)

    # The genuine internal-inconsistency check: `verify_solution` above
    # (redundantly re-confirming what OPTIMIZE's own post-solve check
    # already certified) just succeeded, which means the proposed
    # portfolio is certified compliant *within `_POST_SOLVE_CONSTRAINT_
    # TOLERANCE`*. `evaluate_mandate` -- a separate, exact/zero-tolerance
    # compliance evaluation -- is expected to report a breach for a
    # solved weight sitting on a bound to floating-point precision; that
    # alone is not a genuine disagreement (see `_COMPLIANCE_TOLERANCE`'s
    # own docstring above). Only a breach whose measured excess exceeds
    # `_COMPLIANCE_TOLERANCE` -- the same scale `verify_solution` itself
    # already uses to separate solver noise from a real violation -- is
    # the actual bug signal this stage must FAIL on.
    genuine_breaches: list[tuple[str, str, float, float, float]] = []
    for evaluation in proposed_compliance.evaluations:
        if evaluation.status is not RuleStatus.BREACH:
            continue
        for ticker in evaluation.affected_tickers:
            measured = evaluation.measured_value[ticker]
            excess = abs(measured - evaluation.limit)
            if excess > _COMPLIANCE_TOLERANCE:
                genuine_breaches.append(
                    (evaluation.rule_id, ticker, measured, evaluation.limit, excess)
                )

    if genuine_breaches:
        rule_ids = sorted({rule_id for rule_id, *_ in genuine_breaches})
        details = "; ".join(
            f"rule={rule_id!r} ticker={ticker!r} measured={measured!r} "
            f"limit={limit!r} excess={excess!r}"
            for rule_id, ticker, measured, limit, excess in genuine_breaches
        )
        return StageResult.fail(
            StageName.COMPARE,
            "proposed compliance evaluation contradicts the optimizer's post-solve "
            "verification: verify_solution certified the proposed portfolio compliant, "
            f"but evaluate_mandate reports {len(genuine_breaches)} breach(es) exceeding "
            f"_COMPLIANCE_TOLERANCE={_COMPLIANCE_TOLERANCE!r}: {details}",
            detail={"breached_rule_ids": tuple(rule_ids)},
        )

    artifacts.comparison_result = comparison
    artifacts.proposed_compliance_report = proposed_compliance
    # Reached only when `genuine_breaches` is empty -- i.e. every breach
    # (if any) `proposed_compliance` carries is within `_COMPLIANCE_
    # TOLERANCE`. See `RunArtifacts.proposed_compliance_within_tolerance`'s
    # own docstring for why EXPLAIN needs this alongside the raw report.
    artifacts.proposed_compliance_within_tolerance = True

    return StageResult.passed(
        StageName.COMPARE,
        f"turnover {comparison.trade_list.turnover:.2%}, delta expected return "
        f"{comparison.delta_expected_return:+.2%}",
    )


# =============================================================================
# STAGE 8 — EXPLAIN
# =============================================================================


def _stage_explain(
    context: RunContext,
    artifacts: RunArtifacts,
    quality_thresholds: QualityThresholds | None = None,
) -> StageResult:
    """Assemble the deterministic explanation from every upstream artifact. See module docstring.

    `quality_thresholds`, when omitted, defaults to `QualityThresholds()`'s
    documented defaults — an additive, optional parameter so every
    existing direct call site (this module's own tests) keeps working
    unchanged. `build_stage_sequence` always passes the exact resolved
    instance STAGE 2 VALIDATE actually evaluated this run's checks
    against, so `AssumptionsAndLimitations.quality_thresholds`
    (ticket 4.11) never silently disagrees with what VALIDATE itself used.
    """
    if artifacts.current_concentration is None or artifacts.compliance_report is None:
        return StageResult.fail(
            StageName.EXPLAIN,
            "EXPLAIN references a value absent from the run: ANALYZE's and/or "
            "CHECK_MANDATE's output is unavailable",
        )
    assert artifacts.current_expected_return is not None
    assert artifacts.current_volatility is not None
    assert artifacts.current_sharpe is not None

    current_statements = build_current_portfolio_explanation(
        artifacts.current_expected_return,
        artifacts.current_volatility,
        artifacts.current_sharpe,
        artifacts.current_concentration,
        artifacts.compliance_report,
        artifacts.top_risk_ticker,
        artifacts.top_risk_share,
    )

    proposed_statements: tuple[Statement, ...] = ()
    if artifacts.comparison_result is not None and artifacts.proposed_compliance_report is not None:
        proposed_statements = build_proposed_portfolio_explanation(
            artifacts.comparison_result,
            artifacts.proposed_compliance_report,
            artifacts.proposed_compliance_within_tolerance,
        )

    unacknowledged_warn_count = sum(
        1 for result in artifacts.stage_results if result.status is StageStatus.WARN
    )

    try:
        explanation = build_explanation(current_statements, proposed_statements)
    except ExplanationInputError as exc:
        return StageResult.fail(StageName.EXPLAIN, f"zero statements produced: {exc}")

    artifacts.explanation = explanation

    # BUILD_BACKLOG.md ticket 4.11 — assemble AssumptionsAndLimitations,
    # STAGE 8's second OUTPUT. Every value below is the actual object this
    # run used, passed by reference — see domain/explanation.py's own
    # ticket-4.11 design notes.
    resolved_quality_thresholds = (
        quality_thresholds if quality_thresholds is not None else QualityThresholds()
    )
    artifacts.assumptions_and_limitations = assemble_assumptions_and_limitations(
        risk_free_rate=artifacts.current_sharpe.risk_free_rate,
        quality_thresholds=resolved_quality_thresholds,
        mandate=context.mandate,
        mandate_rule_digest=artifacts.compliance_report.rule_digest,
    )

    return StageResult.passed(
        StageName.EXPLAIN,
        f"{len(explanation.statements)} statement(s) produced "
        f"({unacknowledged_warn_count} unacknowledged upstream WARN(s))",
        detail={
            "statement_count": len(explanation.statements),
            "template_ids": tuple(statement.template_id for statement in explanation.statements),
        },
    )


# =============================================================================
# Assembly — build_stage_sequence, run_full_pipeline
# =============================================================================


@dataclass(frozen=True)
class StageAssembly:
    """`build_stage_sequence`'s own return value: the eight stages plus their shared artifacts.

    `execution_id` is the value every per-stage log record emitted while
    running `stages` will carry (see `_record`, below) — either the
    caller's own `execution_id=` argument to `build_stage_sequence`, or,
    when omitted, one freshly generated here. Exposed so a caller (e.g.
    `run_full_pipeline`) can thread the identical value into its own
    return value / a later `build_run_record` call, rather than a second,
    independently-generated id that would not match the one actually
    logged.
    """

    stages: tuple[PipelineStage, ...]
    artifacts: RunArtifacts
    execution_id: str


def build_stage_sequence(
    *,
    provider: PriceProvider,
    risk_free_rate: float,
    objective: Objective = Objective.MAX_SHARPE,
    quality_thresholds: QualityThresholds | None = None,
    transform_thresholds: TransformThresholds | None = None,
    analyze_thresholds: AnalyzeThresholds | None = None,
    optimize_thresholds: OptimizeThresholds | None = None,
    portfolio_input: PortfolioInput | None = None,
    execution_id: str | None = None,
) -> StageAssembly:
    """Build a fresh eight-stage sequence wired to the given injected dependencies.

    A NEW `RunArtifacts()` is created on every call — see this module's
    docstring, "DESIGN DECISION 1": two calls (e.g. two separate runs)
    never share mutable state.

    `execution_id`, when omitted (`None`), is generated fresh here via
    `pipeline.identity.execution_id()` — a plain, additive keyword-only
    parameter with a sensible default, so every existing caller that
    does not pass it keeps working unchanged. See BUILD_BACKLOG.md
    ticket 4.7 / TECH_SPEC.md §9: every per-stage log record this
    sequence's own closures emit (see `_record`, below) carries this
    same `execution_id`, plus `analysis_fingerprint(context)` (computed
    fresh per stage call, since `RunContext` is not available until a
    stage is actually invoked — see this module's own "DESIGN DECISION
    2") and the stage's own name.
    """
    # Deferred import -- `pipeline.identity` imports `RunArtifacts` FROM
    # this module at ITS OWN module level (see `pipeline/context.py`'s
    # own top-of-file comment for the identical, already-documented
    # `context.py` <-> `identity.py`/`stages.py` import cycle). A
    # module-level `from portfolio_decision_engine.pipeline.identity
    # import ...` here would therefore be a genuine circular import;
    # resolved the same way `context.py`'s `build_run_record` already
    # resolves it -- a local import, inside this function body.
    from portfolio_decision_engine.pipeline.identity import (
        analysis_fingerprint as compute_analysis_fingerprint,
    )
    from portfolio_decision_engine.pipeline.identity import (
        execution_id as generate_execution_id,
    )

    artifacts = RunArtifacts()
    resolved_execution_id = execution_id if execution_id is not None else generate_execution_id()
    resolved_quality = quality_thresholds if quality_thresholds is not None else QualityThresholds()
    resolved_transform = (
        transform_thresholds if transform_thresholds is not None else TransformThresholds()
    )
    resolved_analyze = analyze_thresholds if analyze_thresholds is not None else AnalyzeThresholds()
    resolved_optimize = (
        optimize_thresholds if optimize_thresholds is not None else OptimizeThresholds()
    )

    def _record(name: StageName, body: Callable[[RunContext], StageResult]) -> PipelineStage:
        def _wrapped(context: RunContext) -> StageResult:
            result = body(context)
            artifacts.stage_results.append(result)
            fingerprint = compute_analysis_fingerprint(context)
            logger = get_stage_logger(resolved_execution_id, fingerprint, name)
            log_stage_result(logger, result)
            return result

        return PipelineStage(name, _wrapped)

    stages = (
        _record(StageName.INGEST, lambda ctx: _stage_ingest(ctx, artifacts, portfolio_input)),
        _record(
            StageName.VALIDATE,
            lambda ctx: _stage_validate(ctx, artifacts, provider, resolved_quality),
        ),
        _record(
            StageName.TRANSFORM, lambda ctx: _stage_transform(ctx, artifacts, resolved_transform)
        ),
        _record(
            StageName.ANALYZE,
            lambda ctx: _stage_analyze(ctx, artifacts, risk_free_rate, resolved_analyze),
        ),
        _record(StageName.CHECK_MANDATE, lambda ctx: _stage_check_mandate(ctx, artifacts)),
        _record(
            StageName.OPTIMIZE,
            lambda ctx: _stage_optimize(
                ctx, artifacts, risk_free_rate, objective, resolved_optimize
            ),
        ),
        _record(StageName.COMPARE, lambda ctx: _stage_compare(ctx, artifacts, risk_free_rate)),
        _record(
            StageName.EXPLAIN,
            lambda ctx: _stage_explain(ctx, artifacts, resolved_quality),
        ),
    )
    return StageAssembly(stages=stages, artifacts=artifacts, execution_id=resolved_execution_id)


@dataclass(frozen=True)
class FullRunResult:
    """`run_full_pipeline`'s own return value.

    `context` is `None` only when ingestion itself failed (no
    `RunContext` could be built) — see this module's docstring, "DESIGN
    DECISION 2".

    `execution_id` is always populated, even when `context` is `None` --
    `pipeline.identity.execution_id()`'s own contract (TECH_SPEC.md §6.1)
    is "[not] derived" from any semantic input, so it exists independent
    of whether ingestion succeeded. It is the exact value every log
    record this run emitted (see `build_stage_sequence`'s `_record`,
    and the INGEST-failure branch immediately below) carries, so a
    caller can correlate this `FullRunResult` with its own emitted logs
    without generating (and thereby duplicating) a second id.
    """

    outcome: RunOutcome
    artifacts: RunArtifacts
    context: RunContext | None
    execution_id: str


def run_full_pipeline(
    *,
    csv_text: str,
    mandate_id: str,
    as_of: date,
    lookback: timedelta,
    config_version: str,
    code_version: str,
    seed: int,
    provider: PriceProvider,
    risk_free_rate: float,
    objective: Objective = Objective.MAX_SHARPE,
    mandates_config_path: Path | str | None = None,
    quality_thresholds: QualityThresholds | None = None,
    transform_thresholds: TransformThresholds | None = None,
    analyze_thresholds: AnalyzeThresholds | None = None,
    optimize_thresholds: OptimizeThresholds | None = None,
    execution_id: str | None = None,
) -> FullRunResult:
    """The composition root: raw CSV text in, a full `RunOutcome` out. See this module's docstring.

    Ingests `csv_text`/`mandate_id` FIRST, outside of `run_pipeline`
    entirely (see "DESIGN DECISION 2"). On any ingestion failure,
    `run_pipeline` is never called; a hand-built `RunOutcome` carrying
    `StageName.INGEST` `FAIL` and `NOT_RUN` for the remaining seven
    stages (in `StageName`'s own, already pipeline-ordered, enum order)
    is returned instead, matching MVP_SPEC.md §6.3's own "INGEST FAIL ->
    all seven downstream stages NOT_RUN" sequence exactly.

    `execution_id`, when omitted (`None`), is generated fresh here, once,
    at the very top of this function -- covering BOTH the INGEST-failure
    early-return branch and the full eight-stage path uniformly, per
    TECH_SPEC.md §9/§6.1: "every record carrying `execution_id`,
    `analysis_fingerprint` and `stage`" applies equally to a run that
    fails at INGEST (its own log record's `analysis_fingerprint` is
    `None` -- no `RunContext` was ever built to fingerprint; see this
    module's "honest absence" precedent in `pipeline/context.py`'s
    `RunIdentity` docstring for the identical, already-established
    pattern) and to a run that completes all eight stages.
    """
    # Deferred import -- see `build_stage_sequence`'s own docstring for
    # why `pipeline.identity` cannot be imported at this module's top
    # level. `get_stage_logger`/`log_stage_result` (used just below) are
    # already imported at this module's own top level -- no circularity
    # involves `pipeline.logging`.
    from portfolio_decision_engine.pipeline.identity import execution_id as generate_execution_id

    resolved_execution_id = execution_id if execution_id is not None else generate_execution_id()

    try:
        portfolio_input, mandate = ingest_portfolio_from_csv_text(
            csv_text, mandate_id, mandates_config_path
        )
    except ValueError as exc:
        # Every exception ingest_portfolio_from_csv_text can raise
        # (domain/ingest.py's MalformedPortfolioCsvError/
        # DuplicateTickerInPortfolioError/NonPositiveWeightError/
        # WeightSumOutOfRangeError; adapters/mandates.py's
        # UnknownMandateError/MalformedMandatesConfigFileError;
        # domain/mandate.py's MalformedMandateConfigError or a plain
        # ValueError for one malformed rule) is a ValueError subclass --
        # this codebase's established "malformed configuration" signal.
        ingest_failure = StageResult.fail(StageName.INGEST, f"ingestion failed: {exc}")
        # No RunContext exists at all in this branch (see this module's
        # own "DESIGN DECISION 2") -- there is nothing to compute
        # analysis_fingerprint FROM, so the log record's own
        # analysis_fingerprint is honestly None, never fabricated.
        log_stage_result(
            get_stage_logger(resolved_execution_id, None, StageName.INGEST), ingest_failure
        )
        downstream = tuple(
            StageResult.not_run(name) for name in StageName if name is not StageName.INGEST
        )
        outcome = RunOutcome(
            results=(ingest_failure, *downstream), halted=True, halted_at=StageName.INGEST
        )
        return FullRunResult(
            outcome=outcome,
            artifacts=RunArtifacts(),
            context=None,
            execution_id=resolved_execution_id,
        )

    context = RunContext(
        portfolio=portfolio_input.weights,
        mandate=mandate,
        as_of=as_of,
        lookback=lookback,
        config_version=config_version,
        code_version=code_version,
        seed=seed,
    )
    assembly = build_stage_sequence(
        provider=provider,
        risk_free_rate=risk_free_rate,
        objective=objective,
        quality_thresholds=quality_thresholds,
        transform_thresholds=transform_thresholds,
        analyze_thresholds=analyze_thresholds,
        optimize_thresholds=optimize_thresholds,
        portfolio_input=portfolio_input,
        execution_id=resolved_execution_id,
    )
    outcome = run_pipeline(context, assembly.stages)
    return FullRunResult(
        outcome=outcome,
        artifacts=assembly.artifacts,
        context=context,
        execution_id=resolved_execution_id,
    )
