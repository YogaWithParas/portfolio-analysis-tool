"""BUILD_BACKLOG.md ticket 5.4 -- end-to-end tests for all three demonstration paths.

Ticket 5.4 (verbatim, `BUILD_BACKLOG.md:119`): "End-to-end tests for all
three paths | S | Each asserts terminal status and stage statuses; both
failure paths assert the **absence** of analytics."

Phase 5's own framing, quoted in full (`BUILD_BACKLOG.md:121,123`):

    "The primary interview demonstration is `sample-broken-data`: valid
    request + untrustworthy data → system refuses to calculate. That is
    the harder and more interesting judgment, and it maps to the
    highest-recurrence market problem. `sample-bad-input` is a useful
    second click showing that input validation and data validation are
    distinct concerns handled at distinct stages — but it is not the
    headline.

    All three fixtures are permanent product features reachable in one
    click, not test artefacts."

TECH_SPEC.md §7: "The suite is a deliverable, not scaffolding." Mirroring
ticket 1.9's (`tests/test_financial_suite.py`) and ticket 3.8's
(`tests/test_optimizer_suite.py`) own precedent, this module is one
legible, reviewer-facing home for the CROSS-fixture, comparative claims
ticket 5.4 names -- not a second copy of the mechanism-level proofs each
fixture already has in its own dedicated file:

  - `tests/test_sample_balanced_fixture.py` (ticket 5.1) already proves,
    in exhaustive detail, that the happy path runs all eight stages, that
    `CHECK_MANDATE` names the specific `MAX_POSITION`/`SYNA` breach, and
    that the WARN never halts OPTIMIZE/COMPARE/EXPLAIN.
  - `tests/test_sample_broken_data_fixture.py` (ticket 5.2) already
    proves, in exhaustive detail, that `INGEST` passes, `VALIDATE` fails
    with three distinct, independently hand-verified `CheckResult`
    classes, six downstream stages are `NOT_RUN`, and every analytics
    artefact is `None`/empty.
  - `tests/test_sample_bad_input_fixture.py` (ticket 5.3) already proves,
    in exhaustive detail, that `INGEST` fails citing the duplicate
    ticker, seven downstream stages are `NOT_RUN`, and -- uniquely among
    the three -- no `RunContext` is ever built at all.

This file's own value-add, genuinely new relative to the three files
above, is the SIDE-BY-SIDE comparison a reader cannot get from any one
of them alone:

  1. All three paths' full eight-stage status sequences, laid out
     together in one test, so the shapes are visually comparable.
  2. All three paths' terminal status (`halted`/`halted_at`), laid out
     together.
  3. The literal claim Phase 5's own framing text (above) makes: that
     `sample-broken-data` reaches one stage further into the pipeline
     (passing `INGEST`, failing at `VALIDATE`, the SECOND stage) than
     `sample-bad-input` (failing at `INGEST`, the FIRST stage) --
     "input validation and data validation are distinct concerns handled
     at distinct stages" made into an executable assertion, rather than
     left as two separate per-fixture facts a reader has to mentally
     line up themselves.
  4. That "no analytics" is a property of BOTH failure paths specifically
     (never `sample-balanced`, which produces every analytics artefact),
     proved once via a shared helper reused for both failure paths, and
     then contrasted directly against `sample-balanced`'s own analytics
     presence.

A few individual-path facts (e.g. `sample-balanced`'s own exact
eight-stage status tuple) are necessarily re-stated here to establish the
comparative baseline a side-by-side view requires -- this is expected
overlap with the per-fixture files, not a design flaw, since the value of
this suite is the comparison itself, not novel per-path claims. Nothing
below duplicates a per-fixture file's OWN exhaustive check-by-check reasoning
(e.g. the hand-verified `coverage_ratio`/gap-run numbers in
`test_sample_broken_data_fixture.py`, or the duplicate-ticker-vs-weight-sum
mechanical analysis in `test_sample_bad_input_fixture.py`) -- for that,
see the three files named above.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from portfolio_decision_engine.adapters.fixtures import FixtureProvider
from portfolio_decision_engine.domain.optimizer import Objective
from portfolio_decision_engine.pipeline.context import StageName, StageStatus
from portfolio_decision_engine.pipeline.stages import FullRunResult, RunArtifacts, run_full_pipeline

_FIXTURES_ROOT = Path(__file__).resolve().parent.parent / "fixtures"

# =============================================================================
# Fixture runners -- one per path, each mirroring its own dedicated per-
# fixture test file's `run_full_pipeline` call exactly (same mandate,
# as-of, lookback, provider, seed), so the runs compared below are the
# SAME runs those files already individually proved correct, not a
# freshly invented variant.
# =============================================================================


def _run_sample_balanced() -> FullRunResult:
    """Mirrors `test_sample_balanced_fixture.py`'s own `_run_sample_balanced_fixture`."""
    portfolio_csv = _FIXTURES_ROOT / "sample-balanced" / "portfolio.csv"
    return run_full_pipeline(
        csv_text=portfolio_csv.read_text(encoding="utf-8"),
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


def _run_sample_broken_data() -> FullRunResult:
    """Mirrors `test_sample_broken_data_fixture.py`'s own `_run_sample_broken_data_fixture`."""
    fixture_dir = _FIXTURES_ROOT / "sample-broken-data"
    portfolio_csv = fixture_dir / "portfolio.csv"
    prices_csv = fixture_dir / "prices.csv"
    return run_full_pipeline(
        csv_text=portfolio_csv.read_text(encoding="utf-8"),
        mandate_id="balanced-mandate-v1",
        as_of=date(2022, 8, 12),
        lookback=timedelta(days=221),
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=FixtureProvider(panel_path=prices_csv),
        risk_free_rate=0.02,
    )


def _run_sample_bad_input() -> FullRunResult:
    """Mirrors `test_sample_bad_input_fixture.py`'s own `_run_sample_bad_input_fixture`."""
    portfolio_csv = _FIXTURES_ROOT / "sample-bad-input" / "portfolio.csv"
    return run_full_pipeline(
        csv_text=portfolio_csv.read_text(encoding="utf-8"),
        mandate_id="balanced-mandate-v1",
        as_of=date(2022, 8, 12),
        lookback=timedelta(days=221),
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=FixtureProvider(),
        risk_free_rate=0.02,
    )


# =============================================================================
# 1. "Each asserts ... stage statuses" -- the full eight-stage sequence,
#    all three paths laid out together
# =============================================================================


def test_the_three_demonstration_paths_stage_status_sequences_side_by_side() -> None:
    """The three paths' full, ordered, eight-stage status sequences, compared in one place.

    Each is independently verified against `list(StageName)` (nothing
    silently omitted or reordered -- this project's own standing
    "no silent narrowing" discipline), then checked against the exact
    sequence observed for that path:

      sample-balanced:    PASS PASS PASS PASS WARN WARN PASS PASS  (never halts)
      sample-broken-data: PASS FAIL then six NOT_RUN                (halts at stage 2)
      sample-bad-input:   FAIL then seven NOT_RUN                   (halts at stage 1)

    The `sample-balanced` WARN at `CHECK_MANDATE` (breach) and at
    `OPTIMIZE` (a binding mandate bound in the proposed solution) is the
    same run `test_sample_balanced_fixture.py` already proves completes
    end to end; the exact per-stage WARN placement is additional detail
    this comparative view makes visible.
    """
    balanced = _run_sample_balanced()
    broken_data = _run_sample_broken_data()
    bad_input = _run_sample_bad_input()

    for result in (balanced, broken_data, bad_input):
        assert [r.stage for r in result.outcome.results] == list(StageName)

    balanced_statuses = tuple(r.status for r in balanced.outcome.results)
    assert balanced_statuses == (
        StageStatus.PASS,  # INGEST
        StageStatus.PASS,  # VALIDATE
        StageStatus.PASS,  # TRANSFORM
        StageStatus.PASS,  # ANALYZE
        StageStatus.WARN,  # CHECK_MANDATE -- the named MAX_POSITION/SYNA breach
        StageStatus.WARN,  # OPTIMIZE -- a binding mandate bound in the solution
        StageStatus.PASS,  # COMPARE
        StageStatus.PASS,  # EXPLAIN
    )

    broken_data_statuses = tuple(r.status for r in broken_data.outcome.results)
    assert broken_data_statuses == (
        StageStatus.PASS,  # INGEST
        StageStatus.FAIL,  # VALIDATE
        StageStatus.NOT_RUN,  # TRANSFORM
        StageStatus.NOT_RUN,  # ANALYZE
        StageStatus.NOT_RUN,  # CHECK_MANDATE
        StageStatus.NOT_RUN,  # OPTIMIZE
        StageStatus.NOT_RUN,  # COMPARE
        StageStatus.NOT_RUN,  # EXPLAIN
    )

    bad_input_statuses = tuple(r.status for r in bad_input.outcome.results)
    assert bad_input_statuses == (
        StageStatus.FAIL,  # INGEST
        StageStatus.NOT_RUN,  # VALIDATE
        StageStatus.NOT_RUN,  # TRANSFORM
        StageStatus.NOT_RUN,  # ANALYZE
        StageStatus.NOT_RUN,  # CHECK_MANDATE
        StageStatus.NOT_RUN,  # OPTIMIZE
        StageStatus.NOT_RUN,  # COMPARE
        StageStatus.NOT_RUN,  # EXPLAIN
    )

    # The two failure paths' own ticket-mandated NOT_RUN counts (5.2: six,
    # 5.3: seven), read directly off the sequences just asserted above,
    # placed side by side.
    assert sum(1 for s in broken_data_statuses if s is StageStatus.NOT_RUN) == 6
    assert sum(1 for s in bad_input_statuses if s is StageStatus.NOT_RUN) == 7
    assert sum(1 for s in balanced_statuses if s is StageStatus.NOT_RUN) == 0


# =============================================================================
# 2. "Each asserts terminal status" -- halted / halted_at, all three
#    paths laid out together
# =============================================================================


def test_the_three_demonstration_paths_terminal_status_side_by_side() -> None:
    """`RunOutcome.halted`/`.halted_at` for all three paths, compared in one place.

    Only `sample-balanced` completes; the two failure paths halt at two
    DIFFERENT stages, which is exactly claim 3 below made concrete at the
    `RunOutcome` level.
    """
    balanced = _run_sample_balanced()
    broken_data = _run_sample_broken_data()
    bad_input = _run_sample_bad_input()

    assert balanced.outcome.halted is False
    assert balanced.outcome.halted_at is None

    assert broken_data.outcome.halted is True
    assert broken_data.outcome.halted_at is StageName.VALIDATE

    assert bad_input.outcome.halted is True
    assert bad_input.outcome.halted_at is StageName.INGEST

    # The two failure paths halt at two distinct stages -- neither
    # "failure" collapses into the other.
    assert broken_data.outcome.halted_at is not bad_input.outcome.halted_at


# =============================================================================
# 3. The comparative narrative claim Phase 5's own framing text makes:
#    input validation and data validation are distinct concerns, handled
#    at distinct (and differently-deep) stages
# =============================================================================


def test_sample_broken_data_reaches_one_stage_further_than_sample_bad_input_before_halting() -> (
    None
):
    """Operationalises Phase 5's own framing text (quoted in this file's module docstring):
    "`sample-bad-input` is a useful second click showing that input validation and
    data validation are distinct concerns handled at distinct stages."

    `sample-bad-input` fails at `INGEST` -- `StageName`'s own FIRST member,
    a pure input-shape problem (a duplicate ticker) detectable without
    ever consulting a market-data provider. `sample-broken-data` passes
    that same `INGEST` stage (its portfolio file has no such input-shape
    defect) and instead fails one stage later, at `VALIDATE` -- a
    market/data-quality problem (insufficient coverage, an excessive gap)
    that can only be detected AFTER a provider has actually been
    consulted. The pipeline's own fixed `StageName` ordering makes this a
    literal, checkable "one stage further" claim, not merely a narrative
    one.
    """
    broken_data = _run_sample_broken_data()
    bad_input = _run_sample_bad_input()

    stage_order = list(StageName)
    assert broken_data.outcome.halted_at is not None
    assert bad_input.outcome.halted_at is not None

    broken_data_halt_index = stage_order.index(broken_data.outcome.halted_at)
    bad_input_halt_index = stage_order.index(bad_input.outcome.halted_at)

    assert bad_input_halt_index == 0  # INGEST: the very first stage
    assert broken_data_halt_index == 1  # VALIDATE: the second stage
    assert broken_data_halt_index == bad_input_halt_index + 1


# =============================================================================
# 4. "Both failure paths assert the absence of analytics" -- a shared
#    helper, reused for both, then contrasted against sample-balanced
# =============================================================================


def _assert_no_analytics_artifacts_produced(artifacts: RunArtifacts) -> None:
    """The ticket's own "absence of analytics" bar, shared by both failure-path tests below.

    `mu`/`sigma` (TRANSFORM's own output), `optimization_result`
    (OPTIMIZE's), `comparison_result` (COMPARE's), and `explanation`
    (EXPLAIN's) are each a distinct downstream stage's own analytics
    artefact -- every one of them `None` is only possible if none of
    those four stages ever produced real output, i.e. the run genuinely
    refused to calculate rather than merely omitting one number.
    """
    assert artifacts.mu is None
    assert artifacts.sigma is None
    assert artifacts.optimization_result is None
    assert artifacts.comparison_result is None
    assert artifacts.explanation is None


def test_sample_broken_data_asserts_the_absence_of_analytics_the_ticket_names() -> None:
    """`sample-broken-data` -- the primary failure path -- produces no analytics artefact."""
    result = _run_sample_broken_data()
    _assert_no_analytics_artifacts_produced(result.artifacts)


def test_sample_bad_input_asserts_the_absence_of_analytics_the_ticket_names() -> None:
    """`sample-bad-input` -- the secondary failure path -- produces no analytics artefact."""
    result = _run_sample_bad_input()
    _assert_no_analytics_artifacts_produced(result.artifacts)


def test_sample_balanced_by_contrast_produces_every_analytics_artifact_the_failure_paths_lack() -> (
    None
):
    """The "absence of analytics" is a property of the two FAILURE paths specifically --
    not of every path. `sample-balanced` (which completes) produces a real, non-`None`
    value in every one of the same five fields `_assert_no_analytics_artifacts_produced`
    checks for absence above, making the contrast in claim 4 explicit rather than merely
    implied by two separate per-fixture files.
    """
    result = _run_sample_balanced()
    artifacts = result.artifacts

    assert artifacts.mu is not None
    assert artifacts.sigma is not None
    assert artifacts.optimization_result is not None
    assert artifacts.comparison_result is not None
    assert artifacts.explanation is not None


# =============================================================================
# 5. The single, at-a-glance comparison table -- TECH_SPEC.md §7's "the
#    suite is a deliverable, not scaffolding" made literal as one table
# =============================================================================


def test_the_three_demonstration_paths_at_a_glance_comparison_table() -> None:
    """One table, one test: terminal status, NOT_RUN count, and analytics presence for all
    three paths side by side -- the single artefact a reviewer (or an interview panel) can
    read at a glance, restating (never re-deriving independently of) every fact the four
    tests above already proved individually.
    """
    balanced = _run_sample_balanced()
    broken_data = _run_sample_broken_data()
    bad_input = _run_sample_bad_input()

    def _not_run_count(result: FullRunResult) -> int:
        return sum(1 for r in result.outcome.results if r.status is StageStatus.NOT_RUN)

    def _has_analytics(result: FullRunResult) -> bool:
        artifacts = result.artifacts
        return (
            artifacts.mu is not None
            and artifacts.sigma is not None
            and artifacts.optimization_result is not None
            and artifacts.comparison_result is not None
            and artifacts.explanation is not None
        )

    # name, halted, halted_at, not_run_count, has_analytics
    table = (
        ("sample-balanced", balanced, False, None, 0, True),
        ("sample-broken-data", broken_data, True, StageName.VALIDATE, 6, False),
        ("sample-bad-input", bad_input, True, StageName.INGEST, 7, False),
    )

    for name, result, expected_halted, expected_halted_at, expected_not_run, expected_analytics in (
        table
    ):
        assert result.outcome.halted is expected_halted, name
        assert result.outcome.halted_at is expected_halted_at, name
        assert _not_run_count(result) == expected_not_run, name
        assert _has_analytics(result) is expected_analytics, name
