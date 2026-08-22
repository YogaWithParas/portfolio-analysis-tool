"""Tests for BUILD_BACKLOG.md ticket 5.3 — the `sample-bad-input` demonstration fixture.

Ticket 5.3 (verbatim): "`sample-bad-input` (secondary failure path) —
duplicate tickers and a weight total outside the acceptable range | S |
`INGEST` `FAIL` → seven stages `NOT_RUN`."

=============================================================================
A verified mechanical detail: only ONE FAIL reason is ever raised, not two
=============================================================================

`domain/ingest.py`'s `build_portfolio_input` checks duplicate tickers
(`find_duplicate_tickers`, over the raw, not-yet-deduplicated ticker list)
and raises `DuplicateTickerInPortfolioError` UNCONDITIONALLY BEFORE ever
calling `interpret_units_and_build_weights` — the function that computes
`raw_weight_sum` and would raise `WeightSumOutOfRangeError`. Read directly
(not assumed from TECH_SPEC.md's prose): `build_portfolio_input`'s own
body constructs `pairs`, then immediately checks
`duplicates = find_duplicate_tickers(tickers)` and raises if any are
found — `interpret_units_and_build_weights(pairs)` is only reached on the
line after that check returns cleanly. Consequently, for a CSV with BOTH
defects (as this fixture's `portfolio.csv` deliberately has), the actual
exception raised — and hence the actual `run_full_pipeline`-reported
`StageResult.fail(StageName.INGEST, f"ingestion failed: {exc}")` message
— names only the duplicate-ticker condition. The weight-sum check is
never reached for this specific input, because the function that would
perform it is never called.

This file therefore proves the ticket's two named defect classes two
different ways:

1. The actual pipeline-reported `FAIL` message is asserted to reference
   duplicate tickers (`test_sample_bad_input_fixture_ingest_fails_citing_
   duplicate_tickers`) — this is what the code genuinely does.
2. The raw committed CSV's own weight column is independently proved to
   sum to a value outside `[0.5, 1.5]` (`test_committed_portfolio_csv_has_
   a_duplicate_ticker_and_an_implausible_raw_weight_sum`), using a plain
   re-read of the file with the stdlib `csv` module — proving the second
   named defect genuinely exists in the fixture's own data, independent
   of which single condition the pipeline's fixed check-ordering happens
   to surface first for this particular input.

See `fixtures/sample-bad-input/README.md` for the same reasoning.
"""

from __future__ import annotations

import csv
from datetime import date, timedelta
from pathlib import Path

import pytest

from portfolio_decision_engine.adapters.fixtures import FixtureProvider
from portfolio_decision_engine.pipeline.context import StageName, StageStatus
from portfolio_decision_engine.pipeline.stages import (
    FullRunResult,
    RunArtifacts,
    run_full_pipeline,
)

SAMPLE_BAD_INPUT_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "sample-bad-input"
SAMPLE_BAD_INPUT_PORTFOLIO_CSV_PATH = SAMPLE_BAD_INPUT_DIR / "portfolio.csv"

# Arbitrary, unused values — INGEST fails before `as_of`/`lookback`/
# `provider` are ever consulted (see this file's own module docstring and
# `run_full_pipeline`'s "DESIGN DECISION 2": ingestion happens entirely
# outside `run_pipeline`, and a `ValueError` there is caught before any
# `RunContext`, hence any provider call, exists).
_AS_OF = date(2022, 8, 12)
_LOOKBACK = timedelta(days=221)


# =============================================================================
# The committed file itself — independent of this project's own ingest code
# =============================================================================


def test_committed_portfolio_csv_has_a_duplicate_ticker_and_an_implausible_raw_weight_sum() -> (
    None
):
    """The raw committed file — read with the plain stdlib `csv` module, independent of
    this project's own `domain/ingest.py` — genuinely has both of this ticket's named
    defects: a ticker listed twice, and a raw weight sum outside `[0.5, 1.5]` under
    either a direct-decimal or a percentage unit reading."""
    with SAMPLE_BAD_INPUT_PORTFOLIO_CSV_PATH.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))

    tickers = [row["ticker"] for row in rows]
    weights = [float(row["weight"]) for row in rows]

    # Duplicate ticker: AAA appears twice.
    assert len(tickers) == 3
    assert len(set(tickers)) < len(tickers)
    assert tickers.count("AAA") == 2

    # Implausible raw weight sum: 3.0, outside [0.5, 1.5] as a direct
    # decimal reading, and outside [0.5, 1.5] as a percentage reading
    # (3.0 / 100 == 0.03) too — not merely the [0.99, 1.01] WARN-only band.
    raw_sum = sum(weights)
    assert raw_sum == pytest.approx(3.0)
    assert not (0.5 <= raw_sum <= 1.5)
    assert not (0.5 <= raw_sum / 100.0 <= 1.5)


# =============================================================================
# run_full_pipeline against the real, committed file — the ticket's own AC
# =============================================================================


def _run_sample_bad_input_fixture() -> FullRunResult:
    csv_text = SAMPLE_BAD_INPUT_PORTFOLIO_CSV_PATH.read_text(encoding="utf-8")
    return run_full_pipeline(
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


def test_sample_bad_input_fixture_ingest_fails_citing_duplicate_tickers() -> None:
    """"INGEST FAIL" — the ticket's own first clause. The actual reported FAIL summary
    genuinely names the duplicate-ticker condition (see this file's own module docstring
    for why the weight-sum condition is not separately named in this same message)."""
    result = _run_sample_bad_input_fixture()

    by_stage = {r.stage: r for r in result.outcome.results}
    ingest_result = by_stage[StageName.INGEST]
    assert ingest_result.status is StageStatus.FAIL
    assert "duplicate" in ingest_result.summary.lower()
    assert "AAA" in ingest_result.summary


def test_sample_bad_input_fixture_halts_at_ingest() -> None:
    """The pipeline halts at INGEST — `pipeline/runner.py`'s own "only FAIL halts" rule,
    and INGEST is the first of eight stages."""
    result = _run_sample_bad_input_fixture()

    assert result.outcome.halted is True
    assert result.outcome.halted_at is StageName.INGEST


def test_sample_bad_input_fixture_seven_downstream_stages_are_not_run() -> None:
    """"seven stages NOT_RUN" — the ticket's own second clause, named exhaustively and
    cross-checked against `list(StageName)` so nothing is silently omitted. One more
    than ticket 5.2's six, since ticket 5.2 passes INGEST and fails one stage later at
    VALIDATE; this ticket fails at INGEST itself, the very first stage."""
    result = _run_sample_bad_input_fixture()
    by_stage = {r.stage: r for r in result.outcome.results}

    seven_downstream_stages = (
        StageName.VALIDATE,
        StageName.TRANSFORM,
        StageName.ANALYZE,
        StageName.CHECK_MANDATE,
        StageName.OPTIMIZE,
        StageName.COMPARE,
        StageName.EXPLAIN,
    )
    assert len(seven_downstream_stages) == 7
    assert set(seven_downstream_stages) == set(StageName) - {StageName.INGEST}
    for stage in seven_downstream_stages:
        assert by_stage[stage].status is StageStatus.NOT_RUN

    # Every one of the eight stages is accounted for, in StageName order --
    # nothing silently omitted from result.outcome.results.
    assert [r.stage for r in result.outcome.results] == list(StageName)


def test_sample_bad_input_fixture_produces_no_analytics_artifacts_and_no_run_context() -> None:
    """No analytics artefact of any kind is produced. `result.context is None` entirely --
    no `RunContext` is ever built when ingestion itself fails (`run_full_pipeline`'s own
    docstring, "DESIGN DECISION 2") -- a stronger, more exhaustive statement than ticket
    5.2's "every field on a built RunArtifacts is None/empty", since here `RunArtifacts`
    itself is a freshly constructed, entirely-default instance."""
    result = _run_sample_bad_input_fixture()

    assert result.context is None
    # A freshly constructed, entirely-default RunArtifacts() -- exhaustive
    # over every field the dataclass declares, not merely the subset named
    # below, since dataclass equality compares every field.
    assert result.artifacts == RunArtifacts()

    artifacts = result.artifacts
    assert artifacts.price_history is None
    assert artifacts.coverage_report is None
    assert artifacts.price_set is None
    assert artifacts.quality_report is None
    assert artifacts.returns is None
    assert artifacts.mu is None
    assert artifacts.sigma is None
    assert artifacts.realized_cagr == {}
    assert artifacts.current_expected_return is None
    assert artifacts.current_volatility is None
    assert artifacts.current_sharpe is None
    assert artifacts.compliance_report is None
    assert artifacts.optimization_result is None
    assert artifacts.comparison_result is None
    assert artifacts.proposed_compliance_report is None
    assert artifacts.explanation is None
    assert artifacts.assumptions_and_limitations is None
