"""Tests for BUILD_BACKLOG.md ticket 2.9 -- Date alignment producing an
explicit common window, with coverage reported per ticker (`domain/quality.py`).

Acceptance criterion (verbatim): "Alignment never removes an asset; short
common windows FAIL or WARN per threshold."

Per CLAUDE.md's hand-computed-reference-value discipline, every numeric
assertion below is checked against an independently derived expected
value, not merely against whatever the implementation happens to
produce.

--- The shared eleven-date panel -----------------------------------------

Reused from `tests/test_history_coverage.py`'s own fixture: eleven
business days, 2024-01-19 (Fri) through 2024-02-02 (Fri) inclusive --
19, 22, 23, 24, 25, 26, 29, 30, 31, 02-01, 02-02 -- deliberately spanning
no US federal holiday (nearest are MLK Day, 2024-01-15, before the
window, and Presidents Day, 2024-02-19, after it), so every business-day
count below is a plain 11-weekday count, unaffected by the holiday-aware
calendar. `as_of = 2024-02-02`, `lookback = 14 days`, so
`lookback_start = 2024-01-19` -- coinciding exactly with the panel's own
first date.

Three tickers share `_align_panel()`:

- `FULL`: a value on all 11 dates -- dense throughout.
- `LATE`: `NaN` on the first 5 dates (19/22/23/24/25), a value on the
  remaining 6 (26/29/30/31/02-01/02-02) -- its own first_observation is
  2024-01-26, materially later than FULL's.
- `SPARSE_IN_WINDOW`: a value on exactly two dates, 2024-01-19 (the
  panel's first date) and 2024-02-02 (the panel's last date), `NaN` on
  all 9 dates in between.

Hand-derived common window: `common_start = max(2024-01-19 [FULL],
2024-01-26 [LATE], 2024-01-19 [SPARSE_IN_WINDOW]) = 2024-01-26`.
`common_end = min(2024-02-02, 2024-02-02, 2024-02-02) = 2024-02-02`.
The aligned window is therefore `[2024-01-26, 2024-02-02]` -- 6 business
days: 26, 29, 30, 31, 02-01, 02-02 -- strictly narrower than the full
11-date panel, driven by LATE's later start. Within that 6-day window,
SPARSE_IN_WINDOW has exactly one real observation (02-02; its 01-19
observation falls outside the aligned window) -- the "very little data
inside the common window" witness for the "alignment never removes an
asset" acceptance criterion.
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import pytest

from portfolio_decision_engine.domain.quality import (
    CHECK_COMMON_WINDOW_MEETS_MINIMUM_OBSERVATIONS,
    CHECK_COMMON_WINDOW_NOT_MATERIALLY_SHORTER_THAN_LOOKBACK,
    COMMON_WINDOW_CHECK_IDS,
    CheckStatus,
    CommonWindowCoverage,
    CommonWindowCoverageReport,
    HistoryCoverageReport,
    PriceSet,
    QualityThresholds,
    TickerCoverage,
    build_common_window_coverage_report,
    build_history_coverage_report,
    build_price_set,
    check_common_window_meets_minimum_observations,
    check_common_window_not_materially_shorter_than_requested_lookback,
    compute_common_window,
    run_common_window_checks,
)

_AS_OF = date(2024, 2, 2)
_LOOKBACK = timedelta(days=14)

_ELEVEN_DATES = [
    "2024-01-19",
    "2024-01-22",
    "2024-01-23",
    "2024-01-24",
    "2024-01-25",
    "2024-01-26",
    "2024-01-29",
    "2024-01-30",
    "2024-01-31",
    "2024-02-01",
    "2024-02-02",
]

_NAN = float("nan")


def _align_panel() -> pd.DataFrame:
    index = pd.DatetimeIndex(_ELEVEN_DATES, name="date")
    return pd.DataFrame(
        {
            "FULL": [
                100.0,
                101.0,
                102.0,
                103.0,
                104.0,
                105.0,
                106.0,
                107.0,
                108.0,
                109.0,
                110.0,
            ],
            "LATE": [_NAN, _NAN, _NAN, _NAN, _NAN, 205.0, 206.0, 207.0, 208.0, 209.0, 210.0],
            "SPARSE_IN_WINDOW": [
                300.0,
                _NAN,
                _NAN,
                _NAN,
                _NAN,
                _NAN,
                _NAN,
                _NAN,
                _NAN,
                _NAN,
                310.0,
            ],
        },
        index=index,
    )


def _align_coverage_report() -> HistoryCoverageReport:
    return build_history_coverage_report(_align_panel(), as_of=_AS_OF, lookback=_LOOKBACK)


def _placeholder_coverage(
    ticker: str, first: date | None, last: date | None
) -> TickerCoverage:
    """A `TickerCoverage` constructed directly, bypassing `build_history_coverage_report`
    -- mirrors ticket 2.8's own test-file precedent for isolating a specific first/last
    observation combination without needing a real panel."""
    if first is None or last is None:
        return TickerCoverage(
            ticker=ticker,
            first_observation=None,
            last_observation=None,
            observation_count=0,
            inception_within_lookback=True,
            coverage_ratio=0.0,
        )
    return TickerCoverage(
        ticker=ticker,
        first_observation=first,
        last_observation=last,
        observation_count=1,
        inception_within_lookback=False,
        coverage_ratio=1.0,
    )


# ============================================================================
# 1. Trivial case: identical date ranges -- common window equals each
#    ticker's own full range.
# ============================================================================


def test_two_tickers_sharing_an_identical_date_range_produce_a_common_window_equal_to_it() -> (
    None
):
    index = pd.DatetimeIndex(_ELEVEN_DATES, name="date")
    panel = pd.DataFrame(
        {
            "A": [1.0] * 11,
            "B": [2.0] * 11,
        },
        index=index,
    )
    coverage_report = build_history_coverage_report(panel, as_of=_AS_OF, lookback=_LOOKBACK)

    common_start, common_end = compute_common_window(coverage_report)
    assert common_start == date(2024, 1, 19)
    assert common_end == date(2024, 2, 2)

    price_set = build_price_set(panel, coverage_report)
    assert price_set.common_start == date(2024, 1, 19)
    assert price_set.common_end == date(2024, 2, 2)
    assert len(price_set.panel) == 11
    pd.testing.assert_frame_equal(price_set.panel, panel)


# ============================================================================
# 2. Different first/last observations -- common_start/common_end are the
#    intersection (max of firsts, min of lasts), and the aligned panel's
#    row index is trimmed accordingly.
# ============================================================================


def test_tickers_with_different_first_and_last_observations_produce_the_intersection_window() -> (  # noqa: E501
    None
):
    report = _align_coverage_report()

    full = report.for_ticker("FULL")
    late = report.for_ticker("LATE")
    sparse = report.for_ticker("SPARSE_IN_WINDOW")
    assert full.first_observation == date(2024, 1, 19)
    assert full.last_observation == date(2024, 2, 2)
    assert late.first_observation == date(2024, 1, 26)
    assert late.last_observation == date(2024, 2, 2)
    assert sparse.first_observation == date(2024, 1, 19)
    assert sparse.last_observation == date(2024, 2, 2)

    common_start, common_end = compute_common_window(report)
    # Hand-derived: common_start = max(01-19, 01-26, 01-19) = 01-26 (LATE
    # drives it); common_end = min(02-02, 02-02, 02-02) = 02-02.
    assert common_start == date(2024, 1, 26)
    assert common_end == date(2024, 2, 2)

    price_set = build_price_set(_align_panel(), report)
    assert price_set.common_start == date(2024, 1, 26)
    assert price_set.common_end == date(2024, 2, 2)
    expected_index = pd.DatetimeIndex(
        ["2024-01-26", "2024-01-29", "2024-01-30", "2024-01-31", "2024-02-01", "2024-02-02"],
        name="date",
    )
    assert len(price_set.panel) == 6
    pd.testing.assert_index_equal(price_set.panel.index, expected_index)


# ============================================================================
# 3. The acceptance criterion's own core witness: alignment never removes
#    an asset, even one with very little (or zero) data inside the
#    resulting common window.
# ============================================================================


def test_alignment_never_removes_a_ticker_even_one_with_almost_no_data_in_the_common_window() -> (  # noqa: E501
    None
):
    report = _align_coverage_report()
    price_set = build_price_set(_align_panel(), report)

    # All three originally-requested tickers still have a column, in the
    # aligned panel, regardless of how little data SPARSE_IN_WINDOW has
    # inside the resulting 6-day common window.
    assert set(price_set.panel.columns) == {"FULL", "LATE", "SPARSE_IN_WINDOW"}

    sparse_in_window = price_set.panel["SPARSE_IN_WINDOW"]
    # Hand-derived: within [2024-01-26, 2024-02-02], SPARSE_IN_WINDOW has
    # exactly one non-NaN value (2024-02-02); its 2024-01-19 observation
    # falls outside this aligned window.
    assert int(sparse_in_window.notna().sum()) == 1
    assert sparse_in_window.loc["2024-02-02"] == 310.0


def test_alignment_never_removes_a_ticker_with_zero_observations_at_all_in_the_panel() -> None:
    """A degenerate but structurally-representable case: a requested ticker's column is
    entirely NaN (see `domain/quality.py`'s own "a ticker with zero observations at all"
    design note). It still keeps its column in the aligned panel -- an empty common window
    in this case (see compute_common_window's own docstring), so the aligned panel has zero
    rows, but EMPTY's column is still present, never dropped."""
    index = pd.DatetimeIndex(_ELEVEN_DATES, name="date")
    panel = pd.DataFrame(
        {
            "FULL": [1.0] * 11,
            "EMPTY": [_NAN] * 11,
        },
        index=index,
    )
    report = build_history_coverage_report(panel, as_of=_AS_OF, lookback=_LOOKBACK)

    common_start, common_end = compute_common_window(report)
    assert common_start is None
    assert common_end is None

    price_set = build_price_set(panel, report)
    assert set(price_set.panel.columns) == {"FULL", "EMPTY"}
    assert len(price_set.panel) == 0


# ============================================================================
# 4. A common window at or below `min_common_observations` -> FAIL.
# ============================================================================


def test_a_common_window_shorter_than_the_minimum_fails_and_names_every_ticker() -> None:
    report = _align_coverage_report()
    price_set = build_price_set(_align_panel(), report)
    # Hand-derived business-day count over [2024-01-26, 2024-02-02]: 26,
    # 29, 30, 31, 02-01, 02-02 -- 6 business days, no holiday in range.
    thresholds = QualityThresholds(min_common_observations=7)

    result = check_common_window_meets_minimum_observations(price_set, thresholds)

    assert result.check_id == CHECK_COMMON_WINDOW_MEETS_MINIMUM_OBSERVATIONS
    assert result.status is CheckStatus.FAIL
    assert result.measured_value == {"common_window_business_days": 6.0}
    assert result.threshold == 7.0
    assert result.affected_tickers == ("FULL", "LATE", "SPARSE_IN_WINDOW")


# ============================================================================
# 5. An aligned window materially shorter than the requested lookback ->
#    WARN.
# ============================================================================


def test_a_common_window_materially_shorter_than_the_requested_lookback_warns() -> None:
    report = _align_coverage_report()
    price_set = build_price_set(_align_panel(), report)
    # Hand-derived: common window = 6 business days (see above). Requested
    # lookback span [as_of - lookback, as_of] = [2024-01-19, 2024-02-02]
    # -- the full 11-date panel's own range, 11 business days (no
    # holiday). ratio = 6 / 11 ~= 0.5455, well below a 0.90 threshold.
    thresholds = QualityThresholds(warn_common_window_ratio=0.90)

    result = check_common_window_not_materially_shorter_than_requested_lookback(
        price_set, as_of=_AS_OF, lookback=_LOOKBACK, thresholds=thresholds
    )

    assert result.check_id == CHECK_COMMON_WINDOW_NOT_MATERIALLY_SHORTER_THAN_LOOKBACK
    assert result.status is CheckStatus.WARN
    assert result.measured_value["common_window_ratio"] == pytest.approx(6 / 11)
    assert result.threshold == 0.90
    assert result.affected_tickers == ("FULL", "LATE", "SPARSE_IN_WINDOW")


# ============================================================================
# 6. Boundary-value tests, exact `<`/`==` semantics stated precisely.
# ============================================================================


def test_a_common_window_exactly_at_the_minimum_passes_not_fails() -> None:
    """business_days == min_common_observations -> PASS (strict `<`, not `<=`, per this
    check's own documented boundary convention)."""
    report = _align_coverage_report()
    price_set = build_price_set(_align_panel(), report)
    thresholds = QualityThresholds(min_common_observations=6)

    result = check_common_window_meets_minimum_observations(price_set, thresholds)

    assert result.status is CheckStatus.PASS
    assert result.affected_tickers == ()
    assert result.measured_value == {"common_window_business_days": 6.0}
    assert result.threshold == 6.0


def test_a_common_window_one_below_the_minimum_fails() -> None:
    report = _align_coverage_report()
    price_set = build_price_set(_align_panel(), report)
    thresholds = QualityThresholds(min_common_observations=7)

    result = check_common_window_meets_minimum_observations(price_set, thresholds)

    assert result.status is CheckStatus.FAIL


def test_a_common_window_ratio_exactly_at_the_warn_threshold_passes_not_warns() -> None:
    """ratio == warn_common_window_ratio -> PASS (strict `<`, not `<=`)."""
    report = _align_coverage_report()
    price_set = build_price_set(_align_panel(), report)
    exact_ratio = 6 / 11
    thresholds = QualityThresholds(warn_common_window_ratio=exact_ratio)

    result = check_common_window_not_materially_shorter_than_requested_lookback(
        price_set, as_of=_AS_OF, lookback=_LOOKBACK, thresholds=thresholds
    )

    assert result.status is CheckStatus.PASS
    assert result.affected_tickers == ()
    assert result.measured_value["common_window_ratio"] == pytest.approx(exact_ratio)


def test_a_common_window_ratio_marginally_below_the_warn_threshold_warns() -> None:
    report = _align_coverage_report()
    price_set = build_price_set(_align_panel(), report)
    exact_ratio = 6 / 11
    thresholds = QualityThresholds(warn_common_window_ratio=exact_ratio + 1e-9)

    result = check_common_window_not_materially_shorter_than_requested_lookback(
        price_set, as_of=_AS_OF, lookback=_LOOKBACK, thresholds=thresholds
    )

    assert result.status is CheckStatus.WARN


def test_a_requested_lookback_spanning_zero_business_days_defines_the_ratio_as_one() -> None:
    """Edge case: `as_of` on a Saturday with `lookback=0` -- the requested span
    [as_of - lookback, as_of] = [Saturday, Saturday] contains no business day, so
    requested_lookback_business_days == 0. Mirrors ticket 2.7's own zero-expected-window
    vacuous-1.0 convention: dividing by zero is never attempted; the ratio is defined as 1.0
    regardless of the common window's own business-day count."""
    index = pd.DatetimeIndex(["2024-01-05", "2024-01-06"], name="date")
    panel = pd.DataFrame({"X": [1.0, 2.0], "Y": [3.0, 4.0]}, index=index)
    report = build_history_coverage_report(
        panel, as_of=date(2024, 1, 6), lookback=timedelta(days=0)
    )
    price_set = build_price_set(panel, report)
    thresholds = QualityThresholds()

    result = check_common_window_not_materially_shorter_than_requested_lookback(
        price_set, as_of=date(2024, 1, 6), lookback=timedelta(days=0), thresholds=thresholds
    )

    assert result.measured_value["common_window_ratio"] == 1.0
    assert result.status is CheckStatus.PASS


# ============================================================================
# 7. The empty-common-window edge case (common_start > common_end, i.e.
#    histories that never coincide) does not crash and produces an
#    honest, FAIL-per-default-thresholds result.
# ============================================================================


def test_a_report_naming_no_tickers_at_all_produces_an_empty_common_window() -> None:
    report = HistoryCoverageReport(coverage={})

    common_start, common_end = compute_common_window(report)

    assert common_start is None
    assert common_end is None


def test_two_tickers_whose_histories_never_coincide_produce_an_empty_common_window() -> None:
    report = HistoryCoverageReport(
        coverage={
            "EARLY": _placeholder_coverage("EARLY", date(2024, 1, 1), date(2024, 1, 10)),
            "LATE_ONLY": _placeholder_coverage("LATE_ONLY", date(2024, 3, 1), date(2024, 3, 10)),
        }
    )

    common_start, common_end = compute_common_window(report)

    assert common_start is None
    assert common_end is None


def test_an_empty_common_window_does_not_crash_build_price_set_and_keeps_every_column() -> None:
    index = pd.DatetimeIndex(
        ["2024-01-01", "2024-01-10", "2024-03-01", "2024-03-10"], name="date"
    )
    panel = pd.DataFrame(
        {
            "EARLY": [1.0, 2.0, _NAN, _NAN],
            "LATE_ONLY": [_NAN, _NAN, 3.0, 4.0],
        },
        index=index,
    )
    report = build_history_coverage_report(
        panel, as_of=date(2024, 3, 10), lookback=timedelta(days=90)
    )

    price_set = build_price_set(panel, report)

    assert price_set.common_start is None
    assert price_set.common_end is None
    assert set(price_set.panel.columns) == {"EARLY", "LATE_ONLY"}
    assert len(price_set.panel) == 0


def test_an_empty_common_window_fails_against_any_positive_minimum_and_reports_zero_days() -> (
    None
):
    price_set = PriceSet(
        panel=pd.DataFrame({"A": pd.Series(dtype=float), "B": pd.Series(dtype=float)}),
        common_start=None,
        common_end=None,
    )
    thresholds = QualityThresholds(min_common_observations=1)

    result = check_common_window_meets_minimum_observations(price_set, thresholds)

    assert result.status is CheckStatus.FAIL
    assert result.measured_value == {"common_window_business_days": 0.0}
    assert result.affected_tickers == ("A", "B")


def test_an_empty_common_window_passes_the_minimum_check_only_when_the_floor_is_disabled() -> (
    None
):
    """min_common_observations=0 disables the floor entirely -- 0 business days is not `< 0`,
    matching min_observations_per_asset's own documented `0`-disables-the-floor precedent."""
    price_set = PriceSet(
        panel=pd.DataFrame({"A": pd.Series(dtype=float)}),
        common_start=None,
        common_end=None,
    )
    thresholds = QualityThresholds(min_common_observations=0)

    result = check_common_window_meets_minimum_observations(price_set, thresholds)

    assert result.status is CheckStatus.PASS
    assert result.affected_tickers == ()


# ============================================================================
# 8. Per-ticker coverage against the common window: one ticker with full
#    coverage, one with partial/sparse coverage inside the window.
# ============================================================================


def test_per_ticker_coverage_against_the_common_window_reports_full_and_sparse_tickers() -> None:
    report = _align_coverage_report()
    price_set = build_price_set(_align_panel(), report)

    coverage_report = build_common_window_coverage_report(price_set)

    assert coverage_report.tickers == ("FULL", "LATE", "SPARSE_IN_WINDOW")

    full = coverage_report.for_ticker("FULL")
    # Hand-derived: FULL has a value on every one of the 6 aligned-window
    # rows (26/29/30/31/02-01/02-02).
    assert full.observation_count == 6
    assert full.coverage_ratio == pytest.approx(6 / 6)
    assert full.coverage_ratio == 1.0

    late = coverage_report.for_ticker("LATE")
    # LATE's own data starts exactly at the aligned window's start, so it
    # also has a value on all 6 rows within the window.
    assert late.observation_count == 6
    assert late.coverage_ratio == 1.0

    sparse = coverage_report.for_ticker("SPARSE_IN_WINDOW")
    # Hand-derived: within the 6-row aligned window, SPARSE_IN_WINDOW has
    # exactly 1 non-NaN value (2024-02-02).
    assert sparse.observation_count == 1
    assert sparse.coverage_ratio == pytest.approx(1 / 6)
    assert sparse.coverage_ratio < 1.0

    with pytest.raises(KeyError):
        coverage_report.for_ticker("NOT_REQUESTED")


def test_per_ticker_coverage_against_an_empty_common_window_is_vacuously_one_for_every_ticker() -> (  # noqa: E501
    None
):
    price_set = PriceSet(
        panel=pd.DataFrame({"A": pd.Series(dtype=float), "B": pd.Series(dtype=float)}),
        common_start=None,
        common_end=None,
    )

    coverage_report = build_common_window_coverage_report(price_set)

    for ticker in ("A", "B"):
        entry = coverage_report.for_ticker(ticker)
        assert entry.observation_count == 0
        assert entry.coverage_ratio == 1.0


# ============================================================================
# 9. `QualityThresholds`'s two new fields -- validation.
# ============================================================================


def test_quality_thresholds_rejects_a_negative_min_common_observations() -> None:
    with pytest.raises(ValueError, match="min_common_observations must be"):
        QualityThresholds(min_common_observations=-1)


def test_quality_thresholds_accepts_a_zero_min_common_observations() -> None:
    thresholds = QualityThresholds(min_common_observations=0)
    assert thresholds.min_common_observations == 0


def test_quality_thresholds_rejects_a_warn_common_window_ratio_below_zero() -> None:
    with pytest.raises(ValueError, match="warn_common_window_ratio must be"):
        QualityThresholds(warn_common_window_ratio=-0.01)


def test_quality_thresholds_rejects_a_warn_common_window_ratio_above_one() -> None:
    with pytest.raises(ValueError, match="warn_common_window_ratio must be"):
        QualityThresholds(warn_common_window_ratio=1.01)


def test_quality_thresholds_accepts_warn_common_window_ratio_boundary_values() -> None:
    QualityThresholds(warn_common_window_ratio=0.0)
    QualityThresholds(warn_common_window_ratio=1.0)


# ============================================================================
# 10. `PriceSet`'s own construction invariants.
# ============================================================================


def test_price_set_rejects_mismatched_common_start_and_common_end_none_ness() -> None:
    with pytest.raises(ValueError, match="both be None or both be set"):
        PriceSet(
            panel=pd.DataFrame({"A": [1.0]}),
            common_start=date(2024, 1, 1),
            common_end=None,
        )


def test_price_set_rejects_common_start_after_common_end() -> None:
    with pytest.raises(ValueError, match="is after common_end"):
        PriceSet(
            panel=pd.DataFrame({"A": [1.0]}),
            common_start=date(2024, 1, 10),
            common_end=date(2024, 1, 1),
        )


def test_price_set_rejects_a_non_empty_panel_paired_with_an_empty_common_window() -> None:
    with pytest.raises(ValueError, match="empty common window"):
        PriceSet(
            panel=pd.DataFrame({"A": [1.0]}),
            common_start=None,
            common_end=None,
        )


# ============================================================================
# 11. `run_common_window_checks` bundles exactly the two ticket 2.9 checks,
#     in order, both always present.
# ============================================================================


def test_run_common_window_checks_returns_exactly_two_results_in_registered_order() -> None:
    report = _align_coverage_report()
    price_set = build_price_set(_align_panel(), report)

    bundled = run_common_window_checks(price_set, as_of=_AS_OF, lookback=_LOOKBACK)

    assert len(bundled.results) == 2
    assert tuple(result.check_id for result in bundled.results) == COMMON_WINDOW_CHECK_IDS
    assert bundled.results[0].check_id == CHECK_COMMON_WINDOW_MEETS_MINIMUM_OBSERVATIONS
    assert bundled.results[1].check_id == CHECK_COMMON_WINDOW_NOT_MATERIALLY_SHORTER_THAN_LOOKBACK


def test_run_common_window_checks_defaults_to_quality_thresholds_defaults() -> None:
    report = _align_coverage_report()
    price_set = build_price_set(_align_panel(), report)

    bundled = run_common_window_checks(price_set, as_of=_AS_OF, lookback=_LOOKBACK)

    # Default min_common_observations=60 >> 6 actual business days -> FAIL.
    fail_result = bundled.results[0]
    assert fail_result.status is CheckStatus.FAIL
    assert fail_result.threshold == 60.0


def test_common_window_coverage_rejects_a_negative_observation_count() -> None:
    with pytest.raises(ValueError, match="observation_count must be"):
        CommonWindowCoverage(ticker="X", observation_count=-1, coverage_ratio=0.5)


def test_common_window_coverage_rejects_a_coverage_ratio_above_one() -> None:
    with pytest.raises(ValueError, match="coverage_ratio must be"):
        CommonWindowCoverage(ticker="X", observation_count=1, coverage_ratio=1.1)


def test_common_window_coverage_report_for_ticker_raises_key_error_for_an_unrequested_ticker() -> (  # noqa: E501
    None
):
    report = CommonWindowCoverageReport(coverage={})

    with pytest.raises(KeyError):
        report.for_ticker("AAPL")
