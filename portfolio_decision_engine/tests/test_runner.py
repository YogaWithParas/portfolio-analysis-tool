"""Tests for BUILD_BACKLOG.md ticket 4.2 — sequential runner, short-circuit on FAIL.

Acceptance criterion (verbatim): "On `FAIL`, downstream stages report
`NOT_RUN`; the run terminates cleanly (AC-1)."

`pipeline/stages.py` (the eight real stages, ticket 4.3) does not exist
yet, so every test here exercises `run_pipeline` against fabricated
fake `PipelineStage`s -- the same "prove it against fabricated
fixtures independent of the not-yet-built real thing" pattern used by
`test_import_boundary.py` (ticket 0.5) and `test_conventions.py`
(ticket 1.1).
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from portfolio_decision_engine.domain.mandate import MandateRule, MandateSpec, RuleType
from portfolio_decision_engine.domain.portfolio import Weights
from portfolio_decision_engine.pipeline.context import RunContext, StageName, StageResult
from portfolio_decision_engine.pipeline.runner import PipelineStage, RunOutcome, run_pipeline

# =============================================================================
# Fixtures: a RunContext, and fabricated fake stages
# =============================================================================


def _mandate() -> MandateSpec:
    return MandateSpec(
        mandate_id="balanced-mandate-v1",
        rules=(
            MandateRule(
                id="MAX_POSITION",
                type=RuleType.POSITION_UPPER_BOUND,
                limit=0.25,
                applies_to="*",
            ),
        ),
    )


def _context() -> RunContext:
    return RunContext(
        portfolio=Weights({"AAPL": 0.6, "MSFT": 0.4}),
        mandate=_mandate(),
        as_of=date(2026, 8, 14),
        lookback=timedelta(days=365 * 5),
        config_version="v1",
        code_version="abc1234",
        seed=42,
    )


class _NeverCalled:
    """A fake stage body that fails the test if it is ever invoked.

    Used to prove that stages downstream of a FAIL are not merely
    recorded as NOT_RUN, but are genuinely never executed.
    """

    def __call__(self, context: RunContext) -> StageResult:
        raise AssertionError(
            "a stage downstream of a FAIL must never actually be called"
        )


class _RecordingStage:
    """A fake stage body that records that it was called, then returns a fixed result."""

    def __init__(self, result: StageResult) -> None:
        self._result = result
        self.called = False

    def __call__(self, context: RunContext) -> StageResult:
        self.called = True
        return self._result


def _passing(name: StageName) -> _RecordingStage:
    return _RecordingStage(StageResult.passed(name, f"{name.value} ok"))


def _warning(name: StageName) -> _RecordingStage:
    return _RecordingStage(StageResult.warn(name, f"{name.value} warns"))


def _failing(name: StageName) -> _RecordingStage:
    return _RecordingStage(StageResult.fail(name, f"{name.value} failed"))


# =============================================================================
# THE ACCEPTANCE CRITERION -- FAIL halts, downstream stages report NOT_RUN
# =============================================================================


def test_a_fail_result_halts_and_every_downstream_stage_reports_not_run() -> None:
    """VALIDATE FAILs; the six stages downstream of it are all recorded as NOT_RUN.

    Mirrors MVP_SPEC.md §3's failure-path run strip and TECH_SPEC.md
    §4's "NOT_RUN propagates to every stage downstream of a FAIL."
    """
    ingest = _passing(StageName.INGEST)
    validate = _failing(StageName.VALIDATE)
    downstream_names = (
        StageName.TRANSFORM,
        StageName.ANALYZE,
        StageName.CHECK_MANDATE,
        StageName.OPTIMIZE,
        StageName.COMPARE,
        StageName.EXPLAIN,
    )
    stages = [
        PipelineStage(StageName.INGEST, ingest),
        PipelineStage(StageName.VALIDATE, validate),
        *[PipelineStage(name, _NeverCalled()) for name in downstream_names],
    ]

    outcome = run_pipeline(_context(), stages)

    assert outcome.halted is True
    assert outcome.halted_at is StageName.VALIDATE
    assert len(outcome.results) == 8
    assert outcome.results[0].stage is StageName.INGEST
    assert outcome.results[0].status.name == "PASS"
    assert outcome.results[1].stage is StageName.VALIDATE
    assert outcome.results[1].status.name == "FAIL"
    for result, name in zip(outcome.results[2:], downstream_names):
        assert result.stage is name
        assert result.status.name == "NOT_RUN"


def test_downstream_stages_are_never_actually_invoked_after_a_fail() -> None:
    """A stage downstream of a FAIL is not called at all, not merely marked NOT_RUN.

    `_NeverCalled` raises `AssertionError` if invoked; the run completing
    without that assertion firing is itself the proof.
    """
    stages = [
        PipelineStage(StageName.INGEST, _failing(StageName.INGEST)),
        PipelineStage(StageName.VALIDATE, _NeverCalled()),
        PipelineStage(StageName.TRANSFORM, _NeverCalled()),
    ]

    outcome = run_pipeline(_context(), stages)

    assert outcome.halted is True
    assert outcome.halted_at is StageName.INGEST


def test_not_run_results_use_the_stageresult_not_run_constructor() -> None:
    """Downstream NOT_RUN results carry the fixed NOT_RUN_SUMMARY, per StageResult.not_run.

    Proves the runner constructs NOT_RUN results the one supported way
    (ticket 4.1's own contract) rather than fabricating its own summary
    text for a stage that never ran.
    """
    from portfolio_decision_engine.pipeline.context import NOT_RUN_SUMMARY

    stages = [
        PipelineStage(StageName.INGEST, _failing(StageName.INGEST)),
        PipelineStage(StageName.VALIDATE, _NeverCalled()),
    ]

    outcome = run_pipeline(_context(), stages)

    not_run_result = outcome.results[1]
    assert not_run_result.summary == NOT_RUN_SUMMARY
    assert not_run_result.detail == {}


# =============================================================================
# PASS and WARN both continue -- only FAIL halts
# =============================================================================


def test_all_passing_stages_run_in_order_and_the_run_does_not_halt() -> None:
    """A full run of eight PASS stages executes every stage and does not halt."""
    all_names = list(StageName)
    fakes = [_passing(name) for name in all_names]
    stages = [PipelineStage(name, fake) for name, fake in zip(all_names, fakes)]

    outcome = run_pipeline(_context(), stages)

    assert outcome.halted is False
    assert outcome.halted_at is None
    assert len(outcome.results) == 8
    assert all(fake.called for fake in fakes)
    assert [r.status.name for r in outcome.results] == ["PASS"] * 8


def test_a_warn_result_continues_to_the_next_stage_rather_than_halting() -> None:
    """MVP_SPEC.md §3: WARN means 'continue', same as PASS -- only FAIL halts."""
    check_mandate = _warning(StageName.CHECK_MANDATE)
    optimize = _passing(StageName.OPTIMIZE)
    stages = [
        PipelineStage(StageName.CHECK_MANDATE, check_mandate),
        PipelineStage(StageName.OPTIMIZE, optimize),
    ]

    outcome = run_pipeline(_context(), stages)

    assert outcome.halted is False
    assert outcome.halted_at is None
    assert optimize.called is True
    assert [r.status.name for r in outcome.results] == ["WARN", "PASS"]


def test_stages_execute_in_the_exact_order_given() -> None:
    """Execution order follows the given stage sequence, not StageName's own enum order."""
    call_order: list[StageName] = []

    def make(name: StageName) -> PipelineStage:
        def body(context: RunContext) -> StageResult:
            call_order.append(name)
            return StageResult.passed(name)

        return PipelineStage(name, body)

    # Deliberately out of the eight-stage business order.
    stages = [make(StageName.EXPLAIN), make(StageName.INGEST), make(StageName.COMPARE)]

    run_pipeline(_context(), stages)

    assert call_order == [StageName.EXPLAIN, StageName.INGEST, StageName.COMPARE]


# =============================================================================
# Edge cases: empty sequence, FAIL as the last stage, multiple FAILs
# =============================================================================


def test_an_empty_stage_sequence_returns_an_empty_unhalted_outcome() -> None:
    """No stages at all is a degenerate but well-defined case: nothing ran, nothing halted."""
    outcome = run_pipeline(_context(), [])

    assert outcome.results == ()
    assert outcome.halted is False
    assert outcome.halted_at is None


def test_a_fail_as_the_final_stage_halts_with_no_downstream_stages_to_mark() -> None:
    """FAIL on the last stage in the sequence is still recorded as a halt, with an empty tail."""
    stages = [
        PipelineStage(StageName.INGEST, _passing(StageName.INGEST)),
        PipelineStage(StageName.EXPLAIN, _failing(StageName.EXPLAIN)),
    ]

    outcome = run_pipeline(_context(), stages)

    assert outcome.halted is True
    assert outcome.halted_at is StageName.EXPLAIN
    assert len(outcome.results) == 2


def test_only_the_first_fail_is_recorded_as_the_halting_stage() -> None:
    """If a FAIL occurred, every later stage is NOT_RUN and therefore cannot itself FAIL.

    Proven structurally: the second stage is `_NeverCalled`, so if the
    runner incorrectly tried to execute it and it somehow returned
    FAIL, the AssertionError inside `_NeverCalled` would fire first.
    """
    stages = [
        PipelineStage(StageName.INGEST, _failing(StageName.INGEST)),
        PipelineStage(StageName.VALIDATE, _NeverCalled()),
    ]

    outcome = run_pipeline(_context(), stages)

    assert outcome.halted_at is StageName.INGEST
    assert outcome.results[1].status.name == "NOT_RUN"


# =============================================================================
# Exception behaviour -- TECH_SPEC.md §9: "a crash is preferable to a wrong number"
# =============================================================================


class _StageBug(Exception):
    """A stand-in for an exception type no stage has declared it catches."""


def test_an_unexpected_exception_from_a_stage_propagates_out_of_run_pipeline() -> None:
    """The runner does not catch, log, or convert an unanticipated stage exception.

    TECH_SPEC.md §9: "Unexpected exceptions propagate ... A crash is
    preferable to a wrong number." Proves the runner performs no
    exception handling of its own on the stage's behalf.
    """

    def buggy_stage(context: RunContext) -> StageResult:
        raise _StageBug("something no typed-exception handler in the stage caught")

    stages = [PipelineStage(StageName.TRANSFORM, buggy_stage)]

    with pytest.raises(_StageBug):
        run_pipeline(_context(), stages)


def test_a_stage_that_catches_its_own_typed_exception_produces_a_fail_result_not_a_crash() -> None:
    """A stage that converts its own exception to FAIL (per §9) behaves exactly like any other FAIL.

    Demonstrates the division of labour this module's docstring
    describes: the *stage* is responsible for catching its own typed
    exceptions and converting them to `StageResult.fail(...)`; the
    runner does nothing special to make that happen and does not need
    to -- from the runner's point of view this is an ordinary FAIL.
    """

    class InsufficientHistory(Exception):
        pass

    def self_handling_stage(context: RunContext) -> StageResult:
        try:
            raise InsufficientHistory("GLD: 40 of 1258 observations")
        except InsufficientHistory as exc:
            return StageResult.fail(StageName.VALIDATE, str(exc))

    stages = [
        PipelineStage(StageName.VALIDATE, self_handling_stage),
        PipelineStage(StageName.TRANSFORM, _NeverCalled()),
    ]

    outcome = run_pipeline(_context(), stages)

    assert outcome.halted is True
    assert outcome.halted_at is StageName.VALIDATE
    assert outcome.results[0].summary == "GLD: 40 of 1258 observations"
    assert outcome.results[1].status.name == "NOT_RUN"


def test_an_exception_raised_after_some_stages_already_passed_still_propagates_uncaught() -> None:
    """A mid-run unexpected exception is not swallowed just because earlier stages succeeded."""

    def buggy_stage(context: RunContext) -> StageResult:
        raise _StageBug("boom")

    stages = [
        PipelineStage(StageName.INGEST, _passing(StageName.INGEST)),
        PipelineStage(StageName.VALIDATE, buggy_stage),
        PipelineStage(StageName.TRANSFORM, _NeverCalled()),
    ]

    with pytest.raises(_StageBug):
        run_pipeline(_context(), stages)


# =============================================================================
# RunOutcome -- the runner's own return value
# =============================================================================


def test_run_outcome_results_length_always_equals_the_number_of_stages_given() -> None:
    """Whether halted or not, RunOutcome.results has exactly one entry per input stage."""
    stages = [
        PipelineStage(StageName.INGEST, _passing(StageName.INGEST)),
        PipelineStage(StageName.VALIDATE, _failing(StageName.VALIDATE)),
        PipelineStage(StageName.TRANSFORM, _NeverCalled()),
        PipelineStage(StageName.ANALYZE, _NeverCalled()),
    ]

    outcome = run_pipeline(_context(), stages)

    assert len(outcome.results) == len(stages)


def test_run_outcome_rejects_halted_true_without_a_halted_at_stage() -> None:
    """RunOutcome enforces its own halted/halted_at consistency invariant."""
    with pytest.raises(ValueError):
        RunOutcome(results=(), halted=True, halted_at=None)


def test_run_outcome_rejects_a_halted_at_stage_when_not_halted() -> None:
    """RunOutcome rejects a halted_at value when halted is False -- the two must agree."""
    with pytest.raises(ValueError):
        RunOutcome(results=(), halted=False, halted_at=StageName.VALIDATE)


def test_run_outcome_is_frozen() -> None:
    """RunOutcome instances are immutable once constructed."""
    outcome = run_pipeline(_context(), [])

    with pytest.raises(AttributeError):
        outcome.halted = True  # type: ignore[misc]


def test_pipeline_stage_is_frozen() -> None:
    """PipelineStage instances are immutable once constructed."""
    stage = PipelineStage(StageName.INGEST, _passing(StageName.INGEST))

    with pytest.raises(AttributeError):
        stage.name = StageName.VALIDATE  # type: ignore[misc]
