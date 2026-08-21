"""Tests for BUILD_BACKLOG.md ticket 4.7 — structured JSON logging (TECH_SPEC.md §9).

Acceptance criterion (verbatim): "Every record carries `execution_id`,
`analysis_fingerprint` and `stage`; a grep for `print(` in `domain/`,
`pipeline/`, `adapters/` returns nothing." (The `print()` half is
covered by `test_no_print_statements.py`; this file covers the
"every record carries ..." half.)

Two layers of proof, mirroring this codebase's established
"mechanism-level, then real-wiring" testing discipline (e.g.
`test_import_boundary.py`'s `find_banned_imports`):

1. **Mechanism-level** — `pipeline/logging.py`'s own
   `get_stage_logger`/`log_stage_result`, exercised directly against
   fabricated `StageResult`s, via pytest's `caplog` fixture.
2. **Real wiring** — a genuine `run_full_pipeline` call (the flagship
   fixture already established by `test_stages.py`, plus the
   INGEST-failure path), proving records are actually emitted during a
   real run and carry the SAME `execution_id`/`analysis_fingerprint`
   values the run itself reports on `FullRunResult` — not fabricated
   placeholders that merely happen to look right.
"""

from __future__ import annotations

import json
import logging
from datetime import date, timedelta

import pytest

from portfolio_decision_engine.adapters.fixtures import (
    DEFAULT_SAMPLE_BALANCED_PANEL_PATH,
    FixtureProvider,
)
from portfolio_decision_engine.pipeline.context import StageName, StageResult
from portfolio_decision_engine.pipeline.identity import analysis_fingerprint
from portfolio_decision_engine.pipeline.logging import get_stage_logger, log_stage_result
from portfolio_decision_engine.pipeline.stages import run_full_pipeline

# =============================================================================
# Mechanism-level tests — fabricated StageResults, no real pipeline run.
# =============================================================================


def _records_as_json(caplog: pytest.LogCaptureFixture) -> list[dict]:
    return [json.loads(record.getMessage()) for record in caplog.records]


def test_get_stage_logger_binds_execution_id_analysis_fingerprint_and_stage_on_every_record(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A record emitted through a bound stage logger carries all three required fields."""
    caplog.set_level(logging.DEBUG)
    logger = get_stage_logger("EXEC-0001", "fp-abc123", StageName.TRANSFORM)

    logger.info("some_event", extra_field=42)

    [record] = _records_as_json(caplog)
    assert record["execution_id"] == "EXEC-0001"
    assert record["analysis_fingerprint"] == "fp-abc123"
    assert record["stage"] == "TRANSFORM"
    assert record["extra_field"] == 42


def test_get_stage_logger_carries_analysis_fingerprint_none_honestly_when_absent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A logger built with `analysis_fingerprint=None` carries `None`, not a fabricated string.

    Mirrors the run's own INGEST-failure case (`pipeline/context.py`'s
    `RunIdentity.analysis_fingerprint` docstring): no `RunContext` was
    ever built, so there is nothing genuine to fingerprint.
    """
    caplog.set_level(logging.DEBUG)
    logger = get_stage_logger("EXEC-0002", None, StageName.INGEST)

    logger.error("ingest_failed")

    [record] = _records_as_json(caplog)
    assert record["analysis_fingerprint"] is None
    assert record["execution_id"] == "EXEC-0002"
    assert record["stage"] == "INGEST"


@pytest.mark.parametrize(
    ("status_factory", "expected_level"),
    [
        (lambda: StageResult.passed(StageName.ANALYZE, "ok"), "info"),
        (lambda: StageResult.warn(StageName.ANALYZE, "concentrated"), "warning"),
        (lambda: StageResult.fail(StageName.ANALYZE, "broke"), "error"),
    ],
    ids=["PASS-is-INFO", "WARN-is-WARNING", "FAIL-is-ERROR"],
)
def test_log_stage_result_uses_the_tech_spec_level_mapping(
    caplog: pytest.LogCaptureFixture, status_factory, expected_level: str
) -> None:
    """TECH_SPEC.md §9's table: PASS->INFO, WARN->WARNING, FAIL->ERROR."""
    caplog.set_level(logging.DEBUG)
    result = status_factory()
    logger = get_stage_logger("EXEC-0003", "fp-xyz", StageName.ANALYZE)

    log_stage_result(logger, result)

    [record] = _records_as_json(caplog)
    assert record["level"] == expected_level
    assert record["summary"] == result.summary


def test_log_stage_result_emits_nothing_for_not_run(caplog: pytest.LogCaptureFixture) -> None:
    """A `NOT_RUN` `StageResult` produces no log record at all — nothing genuine happened."""
    caplog.set_level(logging.DEBUG)
    logger = get_stage_logger("EXEC-0004", "fp-xyz", StageName.OPTIMIZE)
    result = StageResult.not_run(StageName.OPTIMIZE)

    log_stage_result(logger, result)

    assert caplog.records == []


def test_get_stage_logger_supports_debug_level_for_solver_internals(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """TECH_SPEC.md §9's fourth level (`DEBUG` for solver internals) is available on the
    same bound logger, carrying the same three required fields — the mechanism supports
    it even though no `_stage_*` call site is wired to it yet (see `pipeline/logging.py`'s
    own module docstring for why)."""
    caplog.set_level(logging.DEBUG)
    logger = get_stage_logger("EXEC-0006", "fp-xyz", StageName.OPTIMIZE)

    logger.debug("solver_iteration", iteration=3, objective_value=-0.42)

    [record] = _records_as_json(caplog)
    assert record["level"] == "debug"
    assert record["execution_id"] == "EXEC-0006"
    assert record["analysis_fingerprint"] == "fp-xyz"
    assert record["stage"] == "OPTIMIZE"
    assert record["iteration"] == 3


def test_configure_once_installs_a_root_stream_handler_when_none_exists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`_configure_once` installs exactly one root `StreamHandler` when the root logger has
    none configured yet — the branch that makes JSON records actually reach a real sink in
    a fresh process, not merely appear via pytest's own `caplog` handler."""
    import portfolio_decision_engine.pipeline.logging as logging_module

    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", [])
    monkeypatch.setattr(logging_module, "_configured", False)

    logging_module._configure_once()

    assert len(root.handlers) == 1
    assert isinstance(root.handlers[0], logging.StreamHandler)


def test_log_stage_result_includes_the_stage_results_own_detail_mapping(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A `StageResult.detail` payload (e.g. failed check ids) reaches the emitted record."""
    caplog.set_level(logging.DEBUG)
    result = StageResult.fail(
        StageName.VALIDATE,
        "2 data-quality check(s) failed",
        detail={"failed_checks": ("CHECK_A", "CHECK_B")},
    )
    logger = get_stage_logger("EXEC-0005", "fp-xyz", StageName.VALIDATE)

    log_stage_result(logger, result)

    [record] = _records_as_json(caplog)
    assert record["detail"]["failed_checks"] == ["CHECK_A", "CHECK_B"]


# =============================================================================
# Real wiring — a genuine run_full_pipeline call actually emits records.
# =============================================================================

_AS_OF = date(2022, 12, 30)
_LOOKBACK = timedelta(days=365 * 3)
_TICKERS = ("SYNA", "SYNB", "SYNC", "SYND", "SYNE", "SYNF", "SYNG", "SYNH", "SYNI")


def _flagship_csv_text() -> str:
    """The same breaching-then-compliant portfolio `test_stages.py`'s flagship test uses."""
    rows = [f"{_TICKERS[0]},0.30"] + [f"{ticker},0.0875" for ticker in _TICKERS[1:]]
    return "ticker,weight\n" + "\n".join(rows) + "\n"


def test_run_full_pipeline_happy_path_emits_one_record_per_stage_with_real_ids(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Every one of the 8 stage records carries the run's OWN execution_id/analysis_fingerprint.

    Not fabricated: `analysis_fingerprint` is independently recomputed
    here by calling `pipeline.identity.analysis_fingerprint` directly
    against `result.context` — the same pure, deterministic function
    production code calls — and asserted equal to what every record
    actually carries.
    """
    assert DEFAULT_SAMPLE_BALANCED_PANEL_PATH.exists()
    caplog.set_level(logging.DEBUG)

    result = run_full_pipeline(
        csv_text=_flagship_csv_text(),
        mandate_id="balanced-mandate-v1",
        as_of=_AS_OF,
        lookback=_LOOKBACK,
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=FixtureProvider(),
        risk_free_rate=0.02,
    )

    assert result.context is not None
    expected_fingerprint = analysis_fingerprint(result.context)

    records = _records_as_json(caplog)
    assert len(records) == 8
    assert [record["stage"] for record in records] == [name.value for name in StageName]
    for record in records:
        assert record["execution_id"] == result.execution_id
        assert record["analysis_fingerprint"] == expected_fingerprint


def test_run_full_pipeline_happy_path_log_levels_match_each_stages_real_status(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Each emitted record's level matches its stage's REAL `StageResult.status` from the run.

    The flagship fixture's current portfolio genuinely breaches
    MAX_POSITION (SYNA at 30% > 25%), so CHECK_MANDATE genuinely WARNs;
    every other stage genuinely PASSes — this is not asserted in the
    abstract, it is read off `result.outcome.results` and compared
    record-by-record against what was actually logged.
    """
    caplog.set_level(logging.DEBUG)

    result = run_full_pipeline(
        csv_text=_flagship_csv_text(),
        mandate_id="balanced-mandate-v1",
        as_of=_AS_OF,
        lookback=_LOOKBACK,
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=FixtureProvider(),
        risk_free_rate=0.02,
    )
    assert result.outcome.halted is False

    expected_level_by_stage = {
        r.stage.value: {"PASS": "info", "WARN": "warning", "FAIL": "error"}[r.status.value]
        for r in result.outcome.results
    }
    records_by_stage = {record["stage"]: record for record in _records_as_json(caplog)}

    assert set(records_by_stage) == set(expected_level_by_stage)
    for stage_value, expected_level in expected_level_by_stage.items():
        assert records_by_stage[stage_value]["level"] == expected_level

    # The flagship fixture's own genuine WARN, spelled out explicitly so
    # this test does not vacuously pass if the fixture ever stopped
    # breaching MAX_POSITION.
    assert expected_level_by_stage[StageName.CHECK_MANDATE.value] == "warning"


def test_run_full_pipeline_ingest_failure_emits_one_error_record_with_no_fingerprint(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A run that halts at INGEST logs exactly one ERROR record, analysis_fingerprint=None.

    No `RunContext` was ever built in this path (a malformed CSV never
    reaches `RunContext` construction — see `pipeline/stages.py`'s own
    "DESIGN DECISION 2") — so there is nothing genuine to fingerprint,
    and the record must say so honestly rather than fabricate one.
    """
    caplog.set_level(logging.DEBUG)
    csv_text = "ticker,weight\nAAPL,0.6\nAAPL,0.4\n"  # duplicate ticker -> INGEST FAIL

    result = run_full_pipeline(
        csv_text=csv_text,
        mandate_id="balanced-mandate-v1",
        as_of=_AS_OF,
        lookback=_LOOKBACK,
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=FixtureProvider(),
        risk_free_rate=0.02,
    )

    assert result.context is None
    assert result.outcome.halted_at is StageName.INGEST

    records = _records_as_json(caplog)
    assert len(records) == 1
    [record] = records
    assert record["stage"] == "INGEST"
    assert record["level"] == "error"
    assert record["analysis_fingerprint"] is None
    assert record["execution_id"] == result.execution_id


def test_two_separate_run_full_pipeline_calls_log_different_execution_ids(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Two independent runs of the identical analysis carry two different `execution_id`s in
    their logs — `execution_id` is per-EXECUTION, not per-analysis (TECH_SPEC.md §6.1)."""
    caplog.set_level(logging.DEBUG)

    result_one = run_full_pipeline(
        csv_text=_flagship_csv_text(),
        mandate_id="balanced-mandate-v1",
        as_of=_AS_OF,
        lookback=_LOOKBACK,
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=FixtureProvider(),
        risk_free_rate=0.02,
    )
    result_two = run_full_pipeline(
        csv_text=_flagship_csv_text(),
        mandate_id="balanced-mandate-v1",
        as_of=_AS_OF,
        lookback=_LOOKBACK,
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=FixtureProvider(),
        risk_free_rate=0.02,
    )

    assert result_one.execution_id != result_two.execution_id

    execution_ids_logged = {record["execution_id"] for record in _records_as_json(caplog)}
    assert execution_ids_logged == {result_one.execution_id, result_two.execution_id}
