"""Tests for BUILD_BACKLOG.md ticket 4.1 — `StageResult`, `RunContext`, status vocabulary.

Acceptance criterion (verbatim): "`NOT_RUN` is a distinct value, not a
flavour of `FAIL`."

The most important tests in this file are the ones directly under
"THE ACCEPTANCE CRITERION" below — they prove `NOT_RUN` is not merely a
differently-labelled `FAIL` by attempting to construct exactly that
(a `NOT_RUN` result carrying a stage-specific reason, or a FAIL-style
detail payload) and asserting it is rejected.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from portfolio_decision_engine.domain.mandate import MandateRule, MandateSpec, RuleType
from portfolio_decision_engine.domain.portfolio import Weights
from portfolio_decision_engine.pipeline.context import (
    NOT_RUN_SUMMARY,
    RunContext,
    StageName,
    StageResult,
    StageStatus,
)

# =============================================================================
# THE ACCEPTANCE CRITERION — NOT_RUN is a distinct value, not a flavour of FAIL
# =============================================================================


def test_not_run_and_fail_are_distinct_enum_members() -> None:
    """`StageStatus.NOT_RUN` is not equal to, and is not, `StageStatus.FAIL`."""
    assert StageStatus.NOT_RUN != StageStatus.FAIL
    assert StageStatus.NOT_RUN is not StageStatus.FAIL


def test_not_run_result_cannot_be_given_a_stage_specific_reason_string() -> None:
    """Constructing NOT_RUN with a FAIL-like custom reason is rejected, not silently accepted.

    This is the crux of the acceptance criterion: if NOT_RUN were "just a
    FAIL with a special reason string", this construction would succeed
    and simply store the caller's string. It must not.
    """
    with pytest.raises(ValueError):
        StageResult(
            stage=StageName.TRANSFORM,
            status=StageStatus.NOT_RUN,
            summary="TRANSFORM failed: covariance matrix not PSD",
        )


def test_not_run_result_cannot_carry_a_fail_style_detail_payload() -> None:
    """NOT_RUN cannot be given a measured-value/threshold-style detail dict, unlike FAIL.

    Nothing was evaluated for a stage that never ran, so there is
    nothing to attach a measured value or threshold to.
    """
    with pytest.raises(ValueError):
        StageResult(
            stage=StageName.VALIDATE,
            status=StageStatus.NOT_RUN,
            summary=NOT_RUN_SUMMARY,
            detail={"measured_value": 0.42, "threshold": 0.9},
        )


def test_stageresult_not_run_classmethod_takes_no_summary_or_detail_parameter() -> None:
    """`StageResult.not_run(stage)` has no parameter through which a reason could be smuggled in.

    Proven at the type level here by calling it with only the one
    parameter it accepts; a `TypeError` on any extra argument would
    demonstrate the same thing, but the simplest proof is that the
    zero-extra-argument call is the *only* supported call shape.
    """
    result = StageResult.not_run(StageName.OPTIMIZE)

    assert result.status is StageStatus.NOT_RUN
    assert result.summary == NOT_RUN_SUMMARY
    assert result.detail == {}

    with pytest.raises(TypeError):
        StageResult.not_run(StageName.OPTIMIZE, "custom reason")  # type: ignore[call-arg]


def test_a_fail_result_freely_carries_a_stage_specific_reason_and_detail_unlike_not_run() -> None:
    """FAIL genuinely can carry a stage-specific reason and detail -- the asymmetry NOT_RUN lacks.

    This is the direct contrast: the exact same shape of construction
    that is forbidden for NOT_RUN above succeeds for FAIL, proving the
    restriction is specific to NOT_RUN's semantics, not a general
    restriction on StageResult.
    """
    result = StageResult.fail(
        StageName.VALIDATE,
        "2 checks failed: unresolved ticker, insufficient history",
        detail={"failed_checks": ("UNRESOLVED_TICKER", "INSUFFICIENT_HISTORY")},
    )

    assert result.status is StageStatus.FAIL
    assert result.summary == "2 checks failed: unresolved ticker, insufficient history"
    assert result.detail == {"failed_checks": ("UNRESOLVED_TICKER", "INSUFFICIENT_HISTORY")}


def test_downstream_not_run_results_do_not_collapse_into_indistinguishable_fail_results() -> None:
    """A halted-run's per-stage results are reliably distinguishable by any inspecting code.

    Simulates MVP_SPEC.md §3's failure-path run strip: VALIDATE FAILs,
    the six stages downstream of it are NOT_RUN. Code inspecting the
    resulting list of StageResults can partition FAIL from NOT_RUN
    exactly, with no ambiguity and no reliance on string content.
    """
    validate_result = StageResult.fail(
        StageName.VALIDATE,
        "1 ticker unresolvable, 1 ticker below minimum observations",
    )
    downstream = [
        StageResult.not_run(stage)
        for stage in (
            StageName.TRANSFORM,
            StageName.ANALYZE,
            StageName.CHECK_MANDATE,
            StageName.OPTIMIZE,
            StageName.COMPARE,
            StageName.EXPLAIN,
        )
    ]

    all_results = [validate_result, *downstream]
    fails = [r for r in all_results if r.status is StageStatus.FAIL]
    not_runs = [r for r in all_results if r.status is StageStatus.NOT_RUN]

    assert fails == [validate_result]
    assert not_runs == downstream
    assert len(fails) + len(not_runs) == len(all_results)


# =============================================================================
# StageStatus — the four-value vocabulary
# =============================================================================


def test_stage_status_has_exactly_four_members() -> None:
    """PASS, WARN, FAIL, NOT_RUN -- no more, no fewer."""
    assert {member.name for member in StageStatus} == {"PASS", "WARN", "FAIL", "NOT_RUN"}


def test_stage_status_members_have_no_ordering_relationship() -> None:
    """StageStatus is a plain Enum, not an IntEnum -- comparison operators are unsupported.

    See pipeline/context.py's own docstring ("Design: StageStatus is a
    plain Enum, not an IntEnum") for why: NOT_RUN is not "worse" or
    "better" than FAIL, it is a different kind of outcome, and giving
    the vocabulary a severity ordering would invite exactly the
    conflation MVP_SPEC.md §3 warns against.
    """
    with pytest.raises(TypeError):
        StageStatus.FAIL < StageStatus.NOT_RUN  # type: ignore[operator]


# =============================================================================
# StageResult -- PASS / WARN / FAIL construction and validation
# =============================================================================


def test_passed_result_allows_an_empty_summary() -> None:
    """A PASS result is not obligated to narrate itself."""
    result = StageResult.passed(StageName.INGEST)

    assert result.status is StageStatus.PASS
    assert result.summary == ""
    assert result.detail == {}


def test_passed_result_can_still_carry_a_summary_and_detail() -> None:
    """PASS may optionally carry narration and detail, same shape as WARN/FAIL."""
    result = StageResult.passed(
        StageName.INGEST, "9 tickers ingested", detail={"ticker_count": 9}
    )

    assert result.summary == "9 tickers ingested"
    assert result.detail == {"ticker_count": 9}


def test_warn_result_requires_a_non_empty_summary() -> None:
    """WARN must state what the user needs to see -- an empty summary is rejected."""
    with pytest.raises(ValueError):
        StageResult(stage=StageName.CHECK_MANDATE, status=StageStatus.WARN, summary="")


def test_warn_result_rejects_a_whitespace_only_summary() -> None:
    """A summary of only whitespace is treated the same as empty."""
    with pytest.raises(ValueError):
        StageResult(stage=StageName.CHECK_MANDATE, status=StageStatus.WARN, summary="   ")


def test_fail_result_requires_a_non_empty_summary() -> None:
    """FAIL must state what could not be trusted, and why -- an empty summary is rejected."""
    with pytest.raises(ValueError):
        StageResult(stage=StageName.VALIDATE, status=StageStatus.FAIL, summary="")


def test_warn_classmethod_constructs_a_warn_result() -> None:
    """`StageResult.warn(...)` is the intended construction path for WARN outcomes."""
    result = StageResult.warn(
        StageName.CHECK_MANDATE,
        "1 rule breached: MAX_POSITION",
        detail={"breached_rule_ids": ("MAX_POSITION",)},
    )

    assert result.status is StageStatus.WARN
    assert result.stage is StageName.CHECK_MANDATE
    assert result.summary == "1 rule breached: MAX_POSITION"
    assert result.detail == {"breached_rule_ids": ("MAX_POSITION",)}


def test_stageresult_rejects_a_non_stagename_stage() -> None:
    """`stage` must be a `StageName` member, not an arbitrary string."""
    with pytest.raises(TypeError):
        StageResult(stage="VALIDATE", status=StageStatus.PASS, summary="")  # type: ignore[arg-type]


def test_stageresult_rejects_a_non_stagestatus_status() -> None:
    """`status` must be a `StageStatus` member, not an arbitrary string."""
    with pytest.raises(TypeError):
        StageResult(stage=StageName.VALIDATE, status="PASS", summary="")  # type: ignore[arg-type]


def test_stageresult_is_frozen() -> None:
    """`StageResult` instances are immutable once constructed."""
    result = StageResult.passed(StageName.INGEST)

    with pytest.raises(AttributeError):
        result.summary = "mutated"  # type: ignore[misc]


# =============================================================================
# StageName -- the eight software stages
# =============================================================================


def test_stage_name_has_exactly_the_eight_software_stages() -> None:
    """MVP_SPEC.md §1.1: eight software stages, never described as a ten-step pipeline."""
    assert {member.name for member in StageName} == {
        "INGEST",
        "VALIDATE",
        "TRANSFORM",
        "ANALYZE",
        "CHECK_MANDATE",
        "OPTIMIZE",
        "COMPARE",
        "EXPLAIN",
    }


# =============================================================================
# RunContext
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
            MandateRule(
                id="MIN_POSITION",
                type=RuleType.POSITION_LOWER_BOUND,
                limit=0.00,
                applies_to="*",
            ),
        ),
    )


def _weights() -> Weights:
    return Weights({"AAPL": 0.6, "MSFT": 0.4})


def _run_context(**overrides: object) -> RunContext:
    defaults: dict[str, object] = dict(
        portfolio=_weights(),
        mandate=_mandate(),
        as_of=date(2026, 8, 14),
        lookback=timedelta(days=365 * 5),
        config_version="v1",
        code_version="abc1234",
        seed=42,
    )
    defaults.update(overrides)
    return RunContext(**defaults)  # type: ignore[arg-type]


def test_run_context_holds_the_semantic_inputs_it_is_constructed_with() -> None:
    """Every field round-trips exactly as given -- RunContext threads inputs, not derives them."""
    portfolio = _weights()
    mandate = _mandate()
    as_of = date(2026, 8, 14)
    lookback = timedelta(days=365 * 5)

    ctx = RunContext(
        portfolio=portfolio,
        mandate=mandate,
        as_of=as_of,
        lookback=lookback,
        config_version="v1",
        code_version="abc1234",
        seed=42,
    )

    assert ctx.portfolio == portfolio
    assert ctx.mandate == mandate
    assert ctx.as_of == as_of
    assert ctx.lookback == lookback
    assert ctx.config_version == "v1"
    assert ctx.code_version == "abc1234"
    assert ctx.seed == 42


def test_run_context_rejects_a_non_weights_portfolio() -> None:
    """`portfolio` must be a `Weights` instance -- ticker-labelled, never a raw dict."""
    with pytest.raises(TypeError):
        _run_context(portfolio={"AAPL": 0.6, "MSFT": 0.4})


def test_run_context_rejects_a_non_mandatespec_mandate() -> None:
    """`mandate` must be a `MandateSpec` instance."""
    with pytest.raises(TypeError):
        _run_context(mandate="balanced-mandate-v1")


def test_run_context_rejects_a_non_positive_lookback() -> None:
    """A zero or negative lookback window is nonsensical and rejected."""
    with pytest.raises(ValueError):
        _run_context(lookback=timedelta(days=0))


def test_run_context_rejects_an_empty_config_version() -> None:
    """`config_version` is a genuine STAGE 1 INGEST input (TECH_SPEC.md §4) and must be stated."""
    with pytest.raises(ValueError):
        _run_context(config_version="")


def test_run_context_rejects_an_empty_code_version() -> None:
    """`code_version` must be stated -- TECH_SPEC.md §4 STAGE 1 LOGGED: "code version (git SHA)"."""
    with pytest.raises(ValueError):
        _run_context(code_version="  ")


def test_run_context_is_frozen() -> None:
    """`RunContext` instances are immutable once constructed."""
    ctx = _run_context()

    with pytest.raises(AttributeError):
        ctx.seed = 99  # type: ignore[misc]


def test_run_context_does_not_expose_analysis_fingerprint_execution_id_or_result_digest() -> None:
    """RunContext deliberately does not own identity fields -- tickets 4.4a/4.4b/4.4c's job.

    Directly verifies the scope boundary stated in this ticket's brief
    and in pipeline/context.py's own docstring: constructing a RunContext
    with an identity-shaped keyword argument is rejected, because no such
    field exists yet.
    """
    ctx = _run_context()

    assert not hasattr(ctx, "analysis_fingerprint")
    assert not hasattr(ctx, "execution_id")
    assert not hasattr(ctx, "result_digest")

    with pytest.raises(TypeError):
        _run_context(execution_id="01J9XQEXAMPLE")
