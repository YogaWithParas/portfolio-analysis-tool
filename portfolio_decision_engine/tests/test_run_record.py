"""Tests for BUILD_BACKLOG.md ticket 4.5 -- `RunRecord`, `pipeline/context.py`.

Acceptance criterion (verbatim): "Contains identity, provenance (semantic +
operational, labelled), conventions, all eight stage outcomes, results. A
halted run carries no `result_digest`."

Every `RunRecord` used below is built from a real `run_full_pipeline` call
(never a hand-constructed fake `FullRunResult`), reusing the established
`FixtureProvider`/`sample-balanced`/`balanced-mandate-v1` pattern from
`tests/test_stages.py` and `tests/test_identity_canonical_result.py`, per
this ticket's own instructions.
"""

from __future__ import annotations

import dataclasses
from datetime import date, timedelta

from portfolio_decision_engine.adapters.fixtures import FixtureProvider
from portfolio_decision_engine.domain.comparison import ComparisonResult
from portfolio_decision_engine.domain.conventions import (
    COV_LW_ANN,
    PRICE_ADJ,
    RET_ARITH_ANN,
    RET_CAGR_REALIZED,
    SHARPE,
    TRADING_DAYS,
    TURNOVER_ONE_WAY,
    VOL_ANN,
)
from portfolio_decision_engine.domain.explanation import Explanation
from portfolio_decision_engine.domain.mandate import ComplianceReport
from portfolio_decision_engine.domain.optimizer import Objective
from portfolio_decision_engine.pipeline.context import (
    RunProvenanceOperational,
    RunProvenanceSemantic,
    RunRecord,
    StageName,
    StageStatus,
    build_run_record,
)
from portfolio_decision_engine.pipeline.identity import (
    analysis_fingerprint,
    build_canonical_analytical_result,
    execution_id,
    result_digest,
)
from portfolio_decision_engine.pipeline.stages import (
    FullRunResult,
    TransformThresholds,
    run_full_pipeline,
)

_TICKERS = ("SYNA", "SYNB", "SYNC", "SYND", "SYNE", "SYNF", "SYNG", "SYNH", "SYNI")


def _csv_text(first_weight: float = 0.30) -> str:
    """A CSV over `_TICKERS`, mirroring `tests/test_identity_canonical_result.py`'s own
    `_csv_text` -- SYNA overweight, breaching balanced-mandate-v1's 25% MAX_POSITION cap
    on the current-portfolio side only."""
    remaining = (1.0 - first_weight) / (len(_TICKERS) - 1)
    rows = [f"{_TICKERS[0]},{first_weight}"] + [
        f"{ticker},{remaining}" for ticker in _TICKERS[1:]
    ]
    return "ticker,weight\n" + "\n".join(rows) + "\n"


def _run_completed() -> FullRunResult:
    """A real, complete eight-stage run against `FixtureProvider`'s committed panel."""
    run = run_full_pipeline(
        csv_text=_csv_text(),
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
    assert run.context is not None, "the fixture run unexpectedly halted at INGEST"
    assert run.outcome.halted is False, "the fixture run unexpectedly halted"
    return run


def _run_halted_mid_pipeline() -> FullRunResult:
    """A real run that builds a `RunContext`, completes INGEST and VALIDATE, then genuinely
    FAILs at TRANSFORM (an absurdly high `min_common_observations` no real panel clears) --
    i.e. `context is not None` but `outcome.halted is True`, with ANALYZE onward `NOT_RUN`.
    """
    run = run_full_pipeline(
        csv_text=_csv_text(),
        mandate_id="balanced-mandate-v1",
        as_of=date(2022, 12, 30),
        lookback=timedelta(days=365 * 3),
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=FixtureProvider(),
        risk_free_rate=0.02,
        objective=Objective.MAX_SHARPE,
        transform_thresholds=TransformThresholds(min_common_observations=10**9),
    )
    assert run.context is not None, "expected a RunContext to have been built"
    assert run.outcome.halted is True
    assert run.outcome.halted_at is StageName.TRANSFORM
    return run


def _run_halted_at_ingest() -> FullRunResult:
    """A run that fails INGEST itself, before any `RunContext` can be built (duplicate ticker)."""
    run = run_full_pipeline(
        csv_text="ticker,weight\nAAPL,0.6\nAAPL,0.4\n",
        mandate_id="balanced-mandate-v1",
        as_of=date(2022, 12, 30),
        lookback=timedelta(days=365 * 3),
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=FixtureProvider(),
        risk_free_rate=0.02,
    )
    assert run.context is None
    assert run.outcome.halted is True
    assert run.outcome.halted_at is StageName.INGEST
    return run


# =============================================================================
# A completed run
# =============================================================================


def test_run_record_of_a_completed_run_carries_a_present_result_digest_matching_a_direct_call() -> (
    None
):
    run = _run_completed()
    eid = execution_id()

    record = build_run_record(run, eid)

    assert record.identity.result_digest is not None
    assert run.context is not None
    expected = result_digest(build_canonical_analytical_result(run.context, run.artifacts))
    assert record.identity.result_digest == expected


def test_run_record_of_a_completed_run_carries_a_fingerprint_and_id_matching_direct_calls() -> None:
    run = _run_completed()
    eid = execution_id()

    record = build_run_record(run, eid)

    assert record.identity.analysis_fingerprint is not None
    assert run.context is not None
    assert record.identity.analysis_fingerprint == analysis_fingerprint(run.context)
    assert record.identity.execution_id == eid


def test_run_record_of_a_completed_run_carries_all_eight_stages_in_order() -> None:
    run = _run_completed()
    record = build_run_record(run, execution_id())

    assert [entry.stage for entry in record.stages] == list(StageName)
    valid_statuses = (StageStatus.PASS, StageStatus.WARN, StageStatus.FAIL, StageStatus.NOT_RUN)
    for entry in record.stages:
        assert entry.status in valid_statuses
    # A genuinely completed run: no stage is NOT_RUN.
    assert all(entry.status is not StageStatus.NOT_RUN for entry in record.stages)


def test_run_record_of_a_completed_run_has_populated_results_explanation_provenance() -> None:
    run = _run_completed()
    record = build_run_record(run, execution_id())

    assert isinstance(record.results.comparison, ComparisonResult)
    assert isinstance(record.results.current_compliance, ComplianceReport)
    assert isinstance(record.results.proposed_compliance, ComplianceReport)
    assert record.results.proposed_weights is not None

    assert isinstance(record.explanation, Explanation)
    assert len(record.explanation.statements) > 0

    assert record.provenance.semantic is not None
    assert record.provenance.operational is not None

    assert len(record.conventions) > 0
    for convention_id in (
        PRICE_ADJ.id,
        RET_ARITH_ANN.id,
        TRADING_DAYS.id,
        COV_LW_ANN.id,
        VOL_ANN.id,
        SHARPE.id,
        TURNOVER_ONE_WAY.id,
    ):
        assert convention_id in record.conventions

    assert record.terminal_status.completed is True
    assert record.terminal_status.halted_at is None


def test_run_record_conventions_omits_ret_cagr_realized_when_no_ticker_produced_one() -> None:
    """Sanity check on the disclosed conventions-used mapping: `RET_CAGR_REALIZED` is only
    listed when `artifacts.realized_cagr` is genuinely non-empty, never unconditionally."""
    run = _run_completed()
    record = build_run_record(run, execution_id())

    assert bool(run.artifacts.realized_cagr) == (RET_CAGR_REALIZED.id in record.conventions)


# =============================================================================
# A run halted mid-pipeline (RunContext built, but a later stage FAILed)
# =============================================================================


def test_run_record_of_a_run_halted_mid_pipeline_carries_no_result_digest() -> None:
    run = _run_halted_mid_pipeline()

    record = build_run_record(run, execution_id())

    assert record.identity.result_digest is None


def test_run_record_of_a_run_halted_mid_pipeline_still_carries_a_fingerprint_and_execution_id() -> (
    None
):
    run = _run_halted_mid_pipeline()
    eid = execution_id()

    record = build_run_record(run, eid)

    assert record.identity.analysis_fingerprint is not None
    assert run.context is not None
    assert record.identity.analysis_fingerprint == analysis_fingerprint(run.context)
    assert record.identity.execution_id == eid


def test_run_record_of_a_run_halted_mid_pipeline_marks_downstream_stages_not_run() -> None:
    run = _run_halted_mid_pipeline()

    record = build_run_record(run, execution_id())

    by_stage = {entry.stage: entry for entry in record.stages}
    assert by_stage[StageName.INGEST].status in (StageStatus.PASS, StageStatus.WARN)
    assert by_stage[StageName.VALIDATE].status in (StageStatus.PASS, StageStatus.WARN)
    assert by_stage[StageName.TRANSFORM].status is StageStatus.FAIL
    for stage in (
        StageName.ANALYZE,
        StageName.CHECK_MANDATE,
        StageName.OPTIMIZE,
        StageName.COMPARE,
        StageName.EXPLAIN,
    ):
        assert by_stage[stage].status is StageStatus.NOT_RUN
        # NOT_RUN carries no stage-specific narrative -- StageResult's own invariant.
        assert by_stage[stage].warnings == ()
        assert by_stage[stage].key_outputs == {}


def test_run_record_of_a_run_halted_mid_pipeline_reports_no_downstream_results_or_explanation() -> (
    None
):
    """TRANSFORM FAILed before CHECK_MANDATE/OPTIMIZE/COMPARE/EXPLAIN ever ran -- nothing
    those stages would have produced is fabricated."""
    run = _run_halted_mid_pipeline()

    record = build_run_record(run, execution_id())

    assert record.results.comparison is None
    assert record.results.current_compliance is None
    assert record.results.proposed_compliance is None
    assert record.results.proposed_weights is None
    assert record.explanation is None


def test_run_record_of_a_run_halted_mid_pipeline_still_reports_provenance_from_validate() -> None:
    """VALIDATE genuinely completed before the halt -- its provenance is real, not fabricated,
    and is honestly reported even though the run as a whole did not finish."""
    run = _run_halted_mid_pipeline()

    record = build_run_record(run, execution_id())

    assert record.provenance.semantic is not None
    assert record.provenance.operational is not None
    assert record.provenance.semantic.provider_name == "FixtureProvider"


def test_run_record_of_a_run_halted_mid_pipeline_lists_only_conventions_genuinely_used() -> None:
    """PRICE_ADJ was used (VALIDATE completed); RET_ARITH_ANN/TRADING_DAYS/COV_LW_ANN were not
    (TRANSFORM never produced mu/Sigma before FAILing)."""
    run = _run_halted_mid_pipeline()

    record = build_run_record(run, execution_id())

    assert PRICE_ADJ.id in record.conventions
    assert RET_ARITH_ANN.id not in record.conventions
    assert TRADING_DAYS.id not in record.conventions
    assert COV_LW_ANN.id not in record.conventions
    assert VOL_ANN.id not in record.conventions
    assert SHARPE.id not in record.conventions
    assert TURNOVER_ONE_WAY.id not in record.conventions


def test_run_record_of_a_run_halted_mid_pipeline_reports_terminal_status_halted_at_transform() -> (
    None
):
    run = _run_halted_mid_pipeline()

    record = build_run_record(run, execution_id())

    assert record.terminal_status.completed is False
    assert record.terminal_status.halted_at is StageName.TRANSFORM


# =============================================================================
# A run halted at INGEST itself (no RunContext ever built)
# =============================================================================


def test_run_record_of_a_pre_context_ingest_failure_carries_no_result_digest() -> None:
    run = _run_halted_at_ingest()

    record = build_run_record(run, execution_id())

    assert record.identity.result_digest is None


def test_run_record_of_a_pre_context_ingest_failure_has_no_fingerprint() -> None:
    """Disclosed judgment call: `analysis_fingerprint` is `None` (not a fabricated hash of
    partially-parsed input) when no `RunContext` was ever successfully built -- see
    `pipeline/context.py`'s own "Design: honest absence" docstring section."""
    run = _run_halted_at_ingest()
    eid = execution_id()

    record = build_run_record(run, eid)

    assert record.identity.analysis_fingerprint is None
    assert record.identity.execution_id == eid


def test_run_record_of_a_pre_context_ingest_failure_has_empty_inputs() -> None:
    run = _run_halted_at_ingest()

    record = build_run_record(run, execution_id())

    assert record.inputs.holdings is None
    assert record.inputs.mandate_id is None
    assert record.inputs.mandate_rule_digest is None
    assert record.inputs.as_of is None
    assert record.inputs.lookback is None
    assert record.inputs.config_version is None
    assert record.inputs.code_version is None
    assert record.inputs.seed is None
    assert record.inputs.portfolio_source is None


def test_run_record_of_a_pre_context_ingest_failure_has_no_provenance_conventions_results() -> None:
    run = _run_halted_at_ingest()

    record = build_run_record(run, execution_id())

    assert record.provenance.semantic is None
    assert record.provenance.operational is None
    assert record.conventions == ()
    assert record.results.comparison is None
    assert record.results.current_compliance is None
    assert record.results.proposed_compliance is None
    assert record.results.proposed_weights is None
    assert record.explanation is None


def test_run_record_of_a_pre_context_ingest_failure_reports_ingest_fail_and_seven_not_run() -> None:
    run = _run_halted_at_ingest()

    record = build_run_record(run, execution_id())

    assert [entry.stage for entry in record.stages] == list(StageName)
    assert record.stages[0].status is StageStatus.FAIL
    assert record.stages[0].stage is StageName.INGEST
    assert all(entry.status is StageStatus.NOT_RUN for entry in record.stages[1:])

    assert record.terminal_status.completed is False
    assert record.terminal_status.halted_at is StageName.INGEST


# =============================================================================
# The semantic/operational provenance split is genuinely structural
# =============================================================================


def test_provenance_semantic_and_operational_fields_are_at_distinct_structural_locations() -> None:
    """Direct proof the split is structural, not merely a naming convention: the semantic
    fields (provider, adjustment convention, as-of, coverage, aligned window) live on
    `record.provenance.semantic`, a `RunProvenanceSemantic`; the operational fields
    (retrieval timestamp, cache hit/miss, cache age) live on the DIFFERENT object
    `record.provenance.operational`, a `RunProvenanceOperational` -- neither object carries
    the other's fields."""
    run = _run_completed()
    record = build_run_record(run, execution_id())

    semantic = record.provenance.semantic
    operational = record.provenance.operational
    assert semantic is not None
    assert operational is not None
    assert isinstance(semantic, RunProvenanceSemantic)
    assert isinstance(operational, RunProvenanceOperational)
    assert semantic is not operational
    assert type(semantic) is not type(operational)

    semantic_field_names = {f.name for f in dataclasses.fields(semantic)}
    operational_field_names = {f.name for f in dataclasses.fields(operational)}
    assert semantic_field_names.isdisjoint(operational_field_names)

    # The semantic fields TECH_SPEC.md §6.5 names are on `semantic`, not `operational`.
    assert hasattr(semantic, "provider_name")
    assert hasattr(semantic, "adjustment_convention_id")
    assert hasattr(semantic, "as_of")
    assert hasattr(semantic, "coverage")
    assert hasattr(semantic, "aligned_start")
    assert not hasattr(semantic, "retrieval_timestamp")
    assert not hasattr(semantic, "cache_hit")
    assert not hasattr(semantic, "cache_age")

    # The operational fields TECH_SPEC.md §6.5 names are on `operational`, not `semantic`.
    assert hasattr(operational, "retrieval_timestamp")
    assert hasattr(operational, "cache_hit")
    assert hasattr(operational, "cache_age")
    assert not hasattr(operational, "provider_name")
    assert not hasattr(operational, "coverage")


def test_provenance_coverage_per_ticker_is_reported_on_the_semantic_sub_block() -> None:
    run = _run_completed()
    record = build_run_record(run, execution_id())

    assert record.provenance.semantic is not None
    assert len(record.provenance.semantic.coverage) == len(_TICKERS)
    reported_tickers = {entry.ticker for entry in record.provenance.semantic.coverage}
    assert reported_tickers == set(_TICKERS)


# =============================================================================
# `RunRecord.results` genuinely reuses ComparisonResult/ComplianceReport --
# not a reimplementation
# =============================================================================


def test_run_record_results_are_the_identical_objects_run_full_pipeline_produced() -> None:
    run = _run_completed()
    record = build_run_record(run, execution_id())

    assert run.artifacts.optimization_result is not None
    assert record.results.comparison is run.artifacts.comparison_result
    assert record.results.current_compliance is run.artifacts.compliance_report
    assert record.results.proposed_compliance is run.artifacts.proposed_compliance_report
    assert record.results.proposed_weights is run.artifacts.optimization_result.weights
    assert record.explanation is run.artifacts.explanation


# =============================================================================
# Sanity: `build_run_record` returns a `RunRecord`
# =============================================================================


def test_build_run_record_returns_a_run_record_instance() -> None:
    run = _run_completed()

    record = build_run_record(run, execution_id())

    assert isinstance(record, RunRecord)
