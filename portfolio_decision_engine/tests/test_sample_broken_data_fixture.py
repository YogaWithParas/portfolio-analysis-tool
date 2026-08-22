"""Tests for BUILD_BACKLOG.md ticket 5.2 — the `sample-broken-data` demonstration fixture.

Ticket 5.2 (verbatim): "⚠️🔴 `sample-broken-data` (primary failure path) —
syntactically valid at `INGEST`. Contains no duplicate tickers, no
malformed weights, and a plausible weight total. Trips market/data checks
only: one unresolvable ticker · one with insufficient usable history under
the coverage/observation thresholds · one with a gap condition beyond the
FAIL threshold | M | `INGEST` `PASS` → `VALIDATE` `FAIL` → six stages
`NOT_RUN`; no analytics produced; ≥ 2 distinct check classes reported with
measured values and thresholds."

BUILD_BACKLOG.md's own framing for this ticket, quoted in full: "The
primary interview demonstration is `sample-broken-data`: *valid request +
untrustworthy data → system refuses to calculate.* That is the harder and
more interesting judgment ... All three fixtures are permanent product
features reachable in one click, not test artefacts."

=============================================================================
A documented scope decision: why this fixture has no "unresolvable
ticker" column, and why that is not a silent narrowing of this ticket
=============================================================================

TECH_SPEC.md §4 STAGE 2 VALIDATE's FAILURE CONDITION row (verbatim): "FAIL:
any ticker unresolvable with the provider · any ticker whose coverage
ratio falls below `fail_coverage_ratio` · any ticker whose observation
count falls below `min_observations_per_asset` · aligned common window
shorter than `min_common_observations` · ...". `pipeline/stages.py`'s
`_stage_validate` calls `provider.get_price_history(...)` inside a
`try/except ValueError` block; if the provider raises — exactly what
`adapters/fixtures.py`'s `FixtureProvider` does via
`UnknownFixtureTickerError` (a `ValueError` subclass) the MOMENT any
requested ticker is entirely absent from the panel's own columns —
`_stage_validate` returns `StageResult.fail(...)` **immediately**, with a
bare `{"error": str(exc)}` detail, **before**
`build_history_coverage_report`/`run_registered_checks`/
`run_coverage_threshold_checks`/`run_common_window_checks` ever run (read
`pipeline/stages.py`'s `_stage_validate`, the `except ValueError` branch,
to confirm this directly). A genuinely provider-unresolvable ticker can
therefore structurally never co-occur, in one reported
`DataQualityReport`, with a separate ticker's coverage-ratio/
observation-count/gap-run `CheckResult`-shaped FAIL — the exception path
short-circuits before any registered check executes, and its own
`{"error": ...}` detail carries no `check_id`/`measured_value`/`threshold`
the way a real `CheckResult` does (contrast `domain/quality.py`'s
`CheckResult` fields).

This ticket's own acceptance criterion requires "≥ 2 distinct check
classes reported with measured values and thresholds" — a bare
`{"error": ...}` string does not have that shape. Two options were
considered here: (a) build the fixture so all "broken" tickers are
genuinely present as panel columns (no provider exception at all) and
either represent "one unresolvable ticker" some other honest way or omit
it; (b) use a genuinely provider-unresolvable ticker as one of the ≥2
classes and accept that only one distinct check-shaped class is
mechanically achievable alongside it. **Option (a) is chosen here, with
the "unresolvable ticker" archetype omitted** (not represented by a
substitute), for a reason specific to this codebase's mechanics, not for
convenience: the one candidate substitute investigated — a ticker present
as a column but with zero real observations anywhere in the requested
window — does reach the registry (no exception raised), but
`domain.quality.compute_common_window` returns `(None, None)` (an empty
aligned common window) the moment **any** requested ticker has zero
observations, per that function's own documented behaviour. This collapses
the *shared* common window for the **entire** portfolio (not merely the
one broken ticker), which would trip
`check_common_window_meets_minimum_observations` as a single whole-request
FAIL naming *every* ticker as affected (`domain/quality.py`'s own
documented whole-request-check convention) — an honest but
disproportionately large blast radius for a single ticker's data problem,
and one that would overshadow, not cleanly sit alongside, the two
individually-attributable failures this fixture demonstrates instead.
`fixtures/sample-broken-data/README.md` and `generate_prices.py`'s own
module docstring record this same reasoning.

No separate document or instruction explicitly "sanctions" omitting the
unresolvable-ticker archetype. BUILD_BACKLOG.md's ticket 5.2 row
(`BUILD_BACKLOG.md:117`) and the Application-Ready gate criterion
(`BUILD_BACKLOG.md` line ~156, "names each failed check with measured
value and threshold") both express the testable bar as "≥ 2 distinct
check classes reported with measured values and thresholds" — neither one
names the unresolvable-ticker archetype specifically in its
acceptance-criterion clause (that phrase appears only in the row's
descriptive "Item" column, not its "Acceptance criterion" column). The
omission above is justified solely by the verified architectural
constraint just described, not by any textual permission in
BUILD_BACKLOG.md.

This fixture therefore demonstrates exactly the other two named
archetypes — "insufficient usable history under the coverage/observation
thresholds" and "a gap condition beyond the FAIL threshold" — cleanly
isolated onto two different tickers, for a combined **three** distinct
FAIL `CheckResult` classes (`coverage_ratio_meets_threshold`,
`min_observations_per_asset`, `no_excessive_consecutive_gap_run`),
comfortably exceeding this ticket's actual literal numeric bar of two
distinct check classes.

=============================================================================
Where the exact numbers below come from
=============================================================================

Every measured value asserted below is computed directly from
`generate_prices.py`'s own construction parameters (row counts, missing-row
schedule), NOT read back out of the check functions under test — see that
script's own module docstring for the full reasoning. `expected_observation_
count == 155` (the holiday-aware denominator `check_coverage_ratio_meets_
threshold` divides by) is independently reproduced by this file's own
`_independently_computed_holiday_aware_business_day_count`, below, built
directly from `pandas`' own `CustomBusinessDay`/`USFederalHolidayCalendar`
primitives (never by importing `domain/quality.py`'s private
`_NYSEApproximateHolidayCalonday`/`_HOLIDAY_AWARE_TRADING_DAY`) — an
independent oracle, not a self-referential one.
"""

from __future__ import annotations

import csv
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest
from pandas.tseries.holiday import AbstractHolidayCalendar, USFederalHolidayCalendar
from pandas.tseries.offsets import CustomBusinessDay

from portfolio_decision_engine.adapters.fixtures import FixtureProvider
from portfolio_decision_engine.domain.quality import (
    CHECK_COVERAGE_RATIO_MEETS_THRESHOLD,
    CHECK_MIN_OBSERVATIONS_PER_ASSET,
    CHECK_NO_EXCESSIVE_GAP_RUN,
    CheckStatus,
)
from portfolio_decision_engine.pipeline.context import StageName, StageStatus
from portfolio_decision_engine.pipeline.stages import FullRunResult, run_full_pipeline

SAMPLE_BROKEN_DATA_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "sample-broken-data"
SAMPLE_BROKEN_PORTFOLIO_CSV_PATH = SAMPLE_BROKEN_DATA_DIR / "portfolio.csv"
SAMPLE_BROKEN_PRICES_CSV_PATH = SAMPLE_BROKEN_DATA_DIR / "prices.csv"

_ALL_FOUR_BRKN_TICKERS = ("BRKNA", "BRKNB", "BRKNC", "BRKND")

# Matches `generate_prices.py`'s own `START_DATE`/`N_DAYS` -- this fixture's
# 160-plain-business-day panel runs 2022-01-03 through 2022-08-12 inclusive.
_AS_OF = date(2022, 8, 12)
# Chosen so `as_of - lookback` lands exactly on the panel's own first date
# (`date(2022, 8, 12) - date(2022, 1, 3) == timedelta(days=221)`, verified
# directly below) -- this keeps `check_common_window_not_materially_shorter_
# than_requested_lookback`'s own ratio at a clean `1.0` (`PASS`), so the
# only non-`PASS` findings this run produces are the three deliberately
# engineered ones this file asserts on, not an incidental side effect of an
# arbitrarily chosen lookback.
_LOOKBACK = timedelta(days=221)


def test_as_of_minus_lookback_lands_exactly_on_the_panel_first_date() -> None:
    """Confirms `_LOOKBACK`'s own documented justification, independent of any pipeline code."""
    assert _AS_OF - _LOOKBACK == date(2022, 1, 3)


# =============================================================================
# Independent ground truth: holiday-aware business-day count, computed here
# directly from pandas' own primitives, never by importing domain/quality.py
# =============================================================================

_NON_MARKET_FEDERAL_HOLIDAY_NAMES = frozenset({"Columbus Day", "Veterans Day"})


class _IndependentNYSEApproximateHolidayCalendar(AbstractHolidayCalendar):
    """Reproduces `domain/quality.py`'s own calendar filter independently, from pandas primitives.

    Deliberately a separate class, written from scratch in this test file
    rather than imported from `domain/quality.py` -- using the SUT's own
    private calendar object as this test's "independent" ground truth would
    not actually be independent of the code under test.
    """

    rules = [
        rule
        for rule in USFederalHolidayCalendar.rules
        if rule.name not in _NON_MARKET_FEDERAL_HOLIDAY_NAMES
    ]


def _independently_computed_holiday_aware_business_day_count(start: date, end: date) -> int:
    holiday_aware_business_day = CustomBusinessDay(
        calendar=_IndependentNYSEApproximateHolidayCalendar()
    )
    return len(pd.bdate_range(start=start, end=end, freq=holiday_aware_business_day))


def test_independently_computed_holiday_aware_business_day_count_over_fixture_window_is_155() -> (
    None
):
    """Ground truth for every `coverage_ratio`/`common_window_business_days` assertion below.

    160 plain business days (2022-01-03 through 2022-08-12) minus the five
    US federal holidays that fall on a weekday within that span (MLK Day
    2022-01-17, Washington's Birthday 2022-02-21, Memorial Day 2022-05-30,
    Juneteenth-observed 2022-06-20, Independence Day 2022-07-04) = 155.
    """
    count = _independently_computed_holiday_aware_business_day_count(
        date(2022, 1, 3), date(2022, 8, 12)
    )
    assert count == 155


# =============================================================================
# The committed files themselves
# =============================================================================


def test_committed_portfolio_csv_lists_four_brkn_tickers_no_duplicates_summing_to_one() -> None:
    """The raw committed file — read with the plain stdlib `csv` module, independent of
    this project's own ingest adapter — genuinely contains all 4 tickers, each once,
    each weight positive, summing to 1.0: syntactically valid at INGEST."""
    with SAMPLE_BROKEN_PORTFOLIO_CSV_PATH.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))

    tickers = [row["ticker"] for row in rows]
    weights = [float(row["weight"]) for row in rows]

    assert sorted(tickers) == sorted(_ALL_FOUR_BRKN_TICKERS)
    assert len(set(tickers)) == len(tickers)
    assert all(weight > 0.0 for weight in weights)
    assert sum(weights) == pytest.approx(1.0, abs=1e-9)


def test_committed_prices_csv_has_the_documented_observation_counts_and_gap_lengths() -> None:
    """The raw committed panel — read directly with `pandas`, independent of `FixtureProvider`
    — has exactly the row counts/gap lengths `generate_prices.py`'s own docstring documents."""
    panel = pd.read_csv(
        SAMPLE_BROKEN_PRICES_CSV_PATH, index_col="date", parse_dates=["date"]
    ).sort_index()

    assert len(panel) == 160
    assert list(panel.columns) == list(_ALL_FOUR_BRKN_TICKERS)
    assert panel.index.min().date() == date(2022, 1, 3)
    assert panel.index.max().date() == date(2022, 8, 12)

    assert int(panel["BRKNA"].notna().sum()) == 160
    assert int(panel["BRKNB"].notna().sum()) == 160
    assert int(panel["BRKNC"].notna().sum()) == 40
    assert int(panel["BRKND"].notna().sum()) == 152

    # Every ticker's own first/last real observation matches the panel's
    # own bounds -- the shared aligned common window is unaffected by
    # either broken ticker's own sparseness (see this file's module
    # docstring for why that matters).
    for ticker in _ALL_FOUR_BRKN_TICKERS:
        observed = panel[ticker].dropna()
        assert observed.index.min().date() == date(2022, 1, 3)
        assert observed.index.max().date() == date(2022, 8, 12)

    # No non-positive price anywhere -- this fixture's brokenness is
    # confined to coverage/gaps, never a fabricated non-positive price.
    for ticker in _ALL_FOUR_BRKN_TICKERS:
        assert (panel[ticker].dropna() <= 0).sum() == 0


# =============================================================================
# run_full_pipeline against the real, committed files — the ticket's own AC
# =============================================================================


def _run_sample_broken_data_fixture() -> FullRunResult:
    csv_text = SAMPLE_BROKEN_PORTFOLIO_CSV_PATH.read_text(encoding="utf-8")
    return run_full_pipeline(
        csv_text=csv_text,
        mandate_id="balanced-mandate-v1",
        as_of=_AS_OF,
        lookback=_LOOKBACK,
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=FixtureProvider(panel_path=SAMPLE_BROKEN_PRICES_CSV_PATH),
        risk_free_rate=0.02,
    )


def test_sample_broken_data_fixture_ingest_passes() -> None:
    """"syntactically valid at INGEST" — the ticket's own first clause."""
    result = _run_sample_broken_data_fixture()

    by_stage = {r.stage: r for r in result.outcome.results}
    assert by_stage[StageName.INGEST].status is StageStatus.PASS


def test_sample_broken_data_fixture_validate_fails_and_halts_the_pipeline() -> None:
    """"VALIDATE FAIL" and the pipeline halts there — the ticket's own second clause."""
    result = _run_sample_broken_data_fixture()

    by_stage = {r.stage: r for r in result.outcome.results}
    assert by_stage[StageName.VALIDATE].status is StageStatus.FAIL
    assert result.outcome.halted is True
    assert result.outcome.halted_at is StageName.VALIDATE


def test_sample_broken_data_fixture_six_downstream_stages_are_not_run() -> None:
    """"six stages NOT_RUN" — the ticket's own third clause, named exhaustively."""
    result = _run_sample_broken_data_fixture()
    by_stage = {r.stage: r for r in result.outcome.results}

    six_downstream_stages = (
        StageName.TRANSFORM,
        StageName.ANALYZE,
        StageName.CHECK_MANDATE,
        StageName.OPTIMIZE,
        StageName.COMPARE,
        StageName.EXPLAIN,
    )
    assert len(six_downstream_stages) == 6
    for stage in six_downstream_stages:
        assert by_stage[stage].status is StageStatus.NOT_RUN

    # Every one of the eight stages is accounted for, in StageName order --
    # nothing silently omitted from result.outcome.results.
    assert [r.stage for r in result.outcome.results] == list(StageName)


def test_sample_broken_data_fixture_produces_no_analytics_artifacts() -> None:
    """"no analytics produced" — the ticket's own fourth clause.

    Every downstream analytics artefact `RunArtifacts` can hold is `None`
    (or, for the dict-valued `realized_cagr`, empty) -- ANALYZE/OPTIMIZE/
    COMPARE/EXPLAIN never ran, so nothing about a real number's presence
    could ever be mistaken for a genuine analysis of this run's data.
    """
    result = _run_sample_broken_data_fixture()
    artifacts = result.artifacts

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


def test_sample_broken_data_fixture_reports_distinct_fail_check_classes_with_measured_values() -> (
    None
):
    """"≥ 2 distinct check classes reported with measured values and thresholds" — the
    ticket's own final clause, verbatim. This fixture actually reports three, each
    independently hand-verified against `generate_prices.py`'s own construction parameters,
    not against whatever the check functions under test happen to compute."""
    result = _run_sample_broken_data_fixture()
    quality_report = result.artifacts.quality_report
    assert quality_report is not None
    assert quality_report.has_failed is True

    failed_check_ids = {
        r.check_id for r in quality_report.results if r.status is CheckStatus.FAIL
    }
    assert failed_check_ids == {
        CHECK_NO_EXCESSIVE_GAP_RUN,
        CHECK_COVERAGE_RATIO_MEETS_THRESHOLD,
        CHECK_MIN_OBSERVATIONS_PER_ASSET,
    }
    assert len(failed_check_ids) >= 2

    gap_run_result = quality_report.for_check(CHECK_NO_EXCESSIVE_GAP_RUN)
    assert gap_run_result.affected_tickers == ("BRKND",)
    assert gap_run_result.measured_value["BRKND"] == pytest.approx(8.0)
    assert gap_run_result.threshold == pytest.approx(5.0)

    coverage_ratio_result = quality_report.for_check(CHECK_COVERAGE_RATIO_MEETS_THRESHOLD)
    assert coverage_ratio_result.affected_tickers == ("BRKNC",)
    # 40 real observations / 155 independently-computed holiday-aware
    # expected observations over the shared request window.
    assert coverage_ratio_result.measured_value["BRKNC"] == pytest.approx(40 / 155)
    assert coverage_ratio_result.threshold == pytest.approx(0.90)

    min_observations_result = quality_report.for_check(CHECK_MIN_OBSERVATIONS_PER_ASSET)
    assert min_observations_result.affected_tickers == ("BRKNC",)
    assert min_observations_result.measured_value["BRKNC"] == pytest.approx(40.0)
    assert min_observations_result.threshold == pytest.approx(60.0)


def test_sample_broken_data_fixture_control_tickers_are_never_flagged_by_any_fail_check() -> None:
    """The two clean control tickers (`BRKNA`/`BRKNB`) are named in every check's own
    `measured_value` (never silently dropped, per this project's standing invariant) but
    never appear in any FAIL check's `affected_tickers` -- the failures below are
    genuinely attributable to `BRKNC`/`BRKND` specifically, not the whole universe."""
    result = _run_sample_broken_data_fixture()
    quality_report = result.artifacts.quality_report
    assert quality_report is not None

    for check_id in (
        CHECK_NO_EXCESSIVE_GAP_RUN,
        CHECK_COVERAGE_RATIO_MEETS_THRESHOLD,
        CHECK_MIN_OBSERVATIONS_PER_ASSET,
    ):
        check_result = quality_report.for_check(check_id)
        assert "BRKNA" not in check_result.affected_tickers
        assert "BRKNB" not in check_result.affected_tickers
        assert "BRKNA" in check_result.measured_value
        assert "BRKNB" in check_result.measured_value
