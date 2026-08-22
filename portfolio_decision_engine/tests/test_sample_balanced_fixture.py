"""Tests for BUILD_BACKLOG.md ticket 5.1 — the `sample-balanced` demonstration fixture.

Ticket 5.1 (verbatim): "⚠️ `sample-balanced` (happy path) — valid
nine-asset portfolio that breaches its mandate | S | All eight stages
run; `CHECK MANDATE` returns `WARN` with named breaches; the run
completes."

MVP_SPEC.md §6.1: "A valid nine-asset portfolio that breaches its
mandate, so there is a genuine reason to rebalance." TECH_SPEC.md §4
STAGE 5 CHECK_MANDATE: "A mandate breach is a WARN, never a FAIL. A
breaching current portfolio is the interesting case — it is the reason
the run exists."

Unlike `tests/test_stages.py`'s own flagship `run_full_pipeline` test
(BUILD_BACKLOG.md ticket 4.3, which already exercises this exact
30%/8.75%-per-ticker weight vector as an inline CSV string), this file
proves the claim against the actual **committed fixture file**,
`fixtures/sample-balanced/portfolio.csv` — the permanent, on-disk,
named demonstration asset BUILD_BACKLOG.md Phase 5's own note requires
("All three fixtures are permanent product features reachable in one
click, not test artefacts"), read from disk exactly as a future UI
route would read it, not constructed by test code.
"""

from __future__ import annotations

import csv
from datetime import date, timedelta
from pathlib import Path

import pytest

from portfolio_decision_engine.adapters.fixtures import FixtureProvider
from portfolio_decision_engine.domain.mandate import RuleStatus
from portfolio_decision_engine.domain.optimizer import Objective
from portfolio_decision_engine.pipeline.context import StageName, StageStatus
from portfolio_decision_engine.pipeline.stages import FullRunResult, run_full_pipeline

SAMPLE_BALANCED_PORTFOLIO_CSV_PATH = (
    Path(__file__).resolve().parent.parent / "fixtures" / "sample-balanced" / "portfolio.csv"
)

_ALL_NINE_SYN_TICKERS = (
    "SYNA",
    "SYNB",
    "SYNC",
    "SYND",
    "SYNE",
    "SYNF",
    "SYNG",
    "SYNH",
    "SYNI",
)


# =============================================================================
# The committed file itself: exactly the documented, breaching vector
# =============================================================================


def test_committed_portfolio_csv_lists_all_nine_syn_tickers_with_no_duplicates_summing_to_one() -> (
    None
):
    """The raw committed file — read with the plain stdlib `csv` module, independent of
    this project's own ingest adapter — genuinely contains all 9 tickers, each once,
    each weight positive, summing to 1.0."""
    with SAMPLE_BALANCED_PORTFOLIO_CSV_PATH.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))

    tickers = [row["ticker"] for row in rows]
    weights = [float(row["weight"]) for row in rows]

    assert sorted(tickers) == sorted(_ALL_NINE_SYN_TICKERS)
    assert len(set(tickers)) == len(tickers)
    assert all(weight > 0.0 for weight in weights)
    assert sum(weights) == pytest.approx(1.0, abs=1e-9)


def test_committed_portfolio_csv_weights_syna_above_the_25_percent_mandate_ceiling() -> None:
    """`SYNA`'s committed weight (0.30) is independently verified to exceed
    `balanced-mandate-v1`'s own `MAX_POSITION` limit (0.25, `config/mandates.yaml`)
    — the literal condition that makes this portfolio breach its mandate."""
    with SAMPLE_BALANCED_PORTFOLIO_CSV_PATH.open(newline="", encoding="utf-8") as handle:
        rows = {row["ticker"]: float(row["weight"]) for row in csv.DictReader(handle)}

    assert rows["SYNA"] == pytest.approx(0.30)
    assert rows["SYNA"] > 0.25


# =============================================================================
# run_full_pipeline against the real, committed file — the ticket's own AC
# =============================================================================


def _run_sample_balanced_fixture() -> FullRunResult:
    csv_text = SAMPLE_BALANCED_PORTFOLIO_CSV_PATH.read_text(encoding="utf-8")
    return run_full_pipeline(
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


def test_sample_balanced_fixture_runs_all_eight_stages_and_the_run_completes() -> None:
    """"All eight stages run ... the run completes" — the ticket's own first clause.

    Every one of the eight `StageResult`s reaches a terminal status other
    than `NOT_RUN`, in `StageName` order, and the pipeline never halts.
    """
    result = _run_sample_balanced_fixture()

    assert result.outcome.halted is False
    assert result.outcome.halted_at is None
    assert [r.stage for r in result.outcome.results] == list(StageName)
    assert all(r.status is not StageStatus.NOT_RUN for r in result.outcome.results)
    assert all(r.status in (StageStatus.PASS, StageStatus.WARN) for r in result.outcome.results)


def test_sample_balanced_fixture_check_mandate_stage_result_is_warn_not_fail_not_pass() -> None:
    """"CHECK MANDATE returns WARN" — the ticket's own second clause, at the stage-result level.

    TECH_SPEC.md §4 STAGE 5: "A mandate breach is a WARN, never a FAIL."
    """
    result = _run_sample_balanced_fixture()

    by_stage = {r.stage: r for r in result.outcome.results}
    check_mandate_result = by_stage[StageName.CHECK_MANDATE]

    assert check_mandate_result.status is StageStatus.WARN
    assert check_mandate_result.status is not StageStatus.FAIL
    assert check_mandate_result.status is not StageStatus.PASS


def test_sample_balanced_fixture_compliance_report_names_max_position_breach_on_syna() -> None:
    """"with named breaches" — the ticket's own third clause: the specific rule and ticker
    are identifiable in the report, with their measured value, not merely a generic
    "non-compliant" flag."""
    result = _run_sample_balanced_fixture()

    report = result.artifacts.compliance_report
    assert report is not None
    assert report.mandate_id == "balanced-mandate-v1"
    assert report.is_compliant is False

    max_position = report.for_rule("MAX_POSITION")
    assert max_position.status is RuleStatus.BREACH
    assert "SYNA" in max_position.affected_tickers
    assert max_position.measured_value["SYNA"] == pytest.approx(0.30)
    assert max_position.limit == pytest.approx(0.25)

    # MIN_POSITION (a 0.0 floor) is not breached by any of the 9 strictly
    # positive weights -- only MAX_POSITION is the named breach here.
    min_position = report.for_rule("MIN_POSITION")
    assert min_position.status is RuleStatus.PASS


def test_sample_balanced_fixture_warn_does_not_halt_optimize_compare_and_explain() -> None:
    """The WARN at CHECK_MANDATE never halts the pipeline -- OPTIMIZE, COMPARE and EXPLAIN
    all still run and produce real, non-empty output for this exact run."""
    result = _run_sample_balanced_fixture()

    by_stage = {r.stage: r for r in result.outcome.results}
    assert by_stage[StageName.OPTIMIZE].status is not StageStatus.NOT_RUN
    assert by_stage[StageName.COMPARE].status is not StageStatus.NOT_RUN
    assert by_stage[StageName.EXPLAIN].status is not StageStatus.NOT_RUN

    artifacts = result.artifacts
    assert artifacts.optimization_result is not None
    assert artifacts.comparison_result is not None
    assert artifacts.proposed_compliance_report is not None
    assert artifacts.explanation is not None
    assert len(artifacts.explanation.statements) >= 2

    # The proposed portfolio genuinely differs from the breaching current one
    # -- COMPARE actually did something, not a no-op pass-through.
    assert artifacts.comparison_result.trade_list.turnover > 0.0
