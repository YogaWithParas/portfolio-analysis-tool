"""Tests for BUILD_BACKLOG.md ticket 2.7 -- `HistoryCoverageReport` (`domain/quality.py`).

Acceptance criterion (verbatim): "Reported for every ticker on every
run, including passing ones."

This is a purely descriptive, reporting-only ticket -- no PASS/WARN/FAIL
decision is made here (that is ticket 2.8's job). Per CLAUDE.md's
hand-computed-reference-value discipline, every numeric assertion below
(`coverage_ratio` especially) is checked against an independently
derived expected value, not merely against whatever the implementation
happens to produce.

--- The shared hand-built panel -----------------------------------------

Eleven business days, 2024-01-19 (Fri) through 2024-02-02 (Fri)
inclusive:

    2024-01-19 (Fri), 22 (Mon), 23 (Tue), 24 (Wed), 25 (Thu), 26 (Fri),
    29 (Mon), 30 (Tue), 31 (Wed), 02-01 (Thu), 02-02 (Fri)

-- 11 dates total (6 in the first week: 19/22/23/24/25/26; 5 in the
second: 29/30/31/02-01/02-02). `as_of = 2024-02-02`, `lookback = 14
days`, so `lookback_start = as_of - lookback = 2024-01-19` -- i.e. the
requested window's start coincides exactly with this panel's first
date, and the panel's own business-day index *is* the full
expected-observation calendar for a ticker present for the whole
window.

This window is deliberately chosen to contain **no US federal
holiday** -- the nearest ones are MLK Day (2024-01-15, before this
window starts) and Presidents Day (2024-02-19, after it ends) -- so
every count below is unaffected by `build_history_coverage_report`'s
holiday-aware `expected_observation_count` calendar (see
`domain/quality.py`'s ticket-2.7 design notes) and stays a plain
11-weekday count, identical to what a plain weekday-only count would
also give. (An earlier version of this fixture used 2024-01-05 through
2024-01-19, which -- unnoticed at the time -- spans MLK Day, a real US
federal holiday that this synthetic panel nonetheless carries a
fabricated observation on; that combination would make the
holiday-aware expected count fall below the observed count, driving
`coverage_ratio` above `1.0`.
`test_a_window_spanning_a_us_federal_holiday_excludes_it_from_the_expected_count`
below covers holiday-exclusion behaviour directly, with a small,
dedicated fixture built specifically to demonstrate it -- see that
test for the reasoning.)

Four tickers share this one panel:

- `OLD`: a value on all 11 dates (gap-free, spans the full requested
  window from day one).
- `CLEAN`: identical shape to `OLD` (a second, differently-valued,
  unremarkable full-history ticker) -- this is the ticket's own
  acceptance-criterion witness: a ticker with nothing wrong at all must
  still get its own `TickerCoverage` entry.
- `YOUNG`: `NaN` for the first four dates (19/22/23/24), a value on
  every date from 2024-01-25 onward (7 dates: 25/26/29/30/31/02-01/02-02)
  -- its own inception falls inside the requested lookback, but it is
  densely observed from that inception onward (the AC-11 case this
  whole ticket exists to get right).
- `SPARSE`: a value on 8 of the 11 dates, `NaN` on exactly three
  (2024-01-23, 2024-01-26, 2024-01-31) -- present for the entire
  requested window (like `OLD`) but genuinely gappy within it.
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import pytest

from portfolio_decision_engine.domain.quality import (
    HistoryCoverageReport,
    TickerCoverage,
    build_history_coverage_report,
)

_AS_OF = date(2024, 2, 2)
_LOOKBACK = timedelta(days=14)
_LOOKBACK_START = _AS_OF - _LOOKBACK  # 2024-01-19, by construction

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


def _shared_panel() -> pd.DataFrame:
    index = pd.DatetimeIndex(_ELEVEN_DATES, name="date")
    return pd.DataFrame(
        {
            "OLD": [100.0, 101.0, 102.0, 103.0, 104.0, 105.0, 106.0, 107.0, 108.0, 109.0, 110.0],
            "CLEAN": [50.0, 51.0, 52.0, 53.0, 54.0, 55.0, 56.0, 57.0, 58.0, 59.0, 60.0],
            "YOUNG": [_NAN, _NAN, _NAN, _NAN, 200.0, 201.0, 202.0, 203.0, 204.0, 205.0, 206.0],
            "SPARSE": [
                300.0,
                301.0,
                _NAN,  # 2024-01-23
                303.0,
                304.0,
                _NAN,  # 2024-01-26
                306.0,
                307.0,
                _NAN,  # 2024-01-31
                309.0,
                310.0,
            ],
        },
        index=index,
    )


def test_a_ticker_with_a_full_gap_free_history_spanning_the_whole_lookback_has_ratio_one() -> (
    None
):
    """OLD: 11/11 observations over its own eligible window (== the full requested window).

    This window (2024-01-19 through 2024-02-02) deliberately contains no US federal
    holiday, so the holiday-aware expected-observation count equals the plain 11-weekday
    count -- see this module's docstring for why."""
    report = build_history_coverage_report(_shared_panel(), as_of=_AS_OF, lookback=_LOOKBACK)

    old = report.for_ticker("OLD")

    assert old.first_observation == date(2024, 1, 19)
    assert old.last_observation == date(2024, 2, 2)
    assert old.observation_count == 11
    assert old.inception_within_lookback is False
    assert old.coverage_ratio == pytest.approx(11 / 11)
    assert old.coverage_ratio == 1.0


def test_a_young_ticker_densely_observed_from_its_own_inception_is_not_penalised_for_its_youth() -> (  # noqa: E501
    None
):
    """AC-11: YOUNG's inception (2024-01-25) falls inside the lookback, but its ratio is
    computed over its own eligible window (7 business days from its own inception through
    as_of, not the full 11-day requested window), so a dense history still scores 1.0."""
    report = build_history_coverage_report(_shared_panel(), as_of=_AS_OF, lookback=_LOOKBACK)

    young = report.for_ticker("YOUNG")

    assert young.first_observation == date(2024, 1, 25)
    assert young.last_observation == date(2024, 2, 2)
    assert young.observation_count == 7
    assert young.inception_within_lookback is True
    # Hand-derived expected observation count over YOUNG's own eligible
    # window [2024-01-25, 2024-02-02]: 25, 26, 29, 30, 31, 02-01, 02-02
    # -- 7 business days, none a US federal holiday.
    assert young.coverage_ratio == pytest.approx(7 / 7)
    assert young.coverage_ratio == 1.0


def test_a_ticker_with_a_genuinely_gappy_history_scores_measurably_below_one() -> None:
    """SPARSE spans the whole requested window (like OLD) but is missing exactly 3 of the
    11 expected business-day observations -- 8/11, not near 1.0."""
    report = build_history_coverage_report(_shared_panel(), as_of=_AS_OF, lookback=_LOOKBACK)

    sparse = report.for_ticker("SPARSE")

    assert sparse.first_observation == date(2024, 1, 19)
    assert sparse.last_observation == date(2024, 2, 2)
    assert sparse.observation_count == 8
    assert sparse.inception_within_lookback is False
    assert sparse.coverage_ratio == pytest.approx(8 / 11)
    assert sparse.coverage_ratio < 1.0


def test_every_requested_ticker_is_reported_including_a_clean_passing_one() -> None:
    """The acceptance criterion itself: build a report for a multi-ticker panel and assert
    every single ticker has an entry -- including CLEAN, which has nothing wrong with it at
    all, proving 'reported... including passing ones' is genuinely true."""
    panel = _shared_panel()

    report = build_history_coverage_report(panel, as_of=_AS_OF, lookback=_LOOKBACK)

    assert report.tickers == ("CLEAN", "OLD", "SPARSE", "YOUNG")
    assert set(report.coverage) == {"OLD", "CLEAN", "YOUNG", "SPARSE"}

    clean = report.for_ticker("CLEAN")
    assert clean.first_observation == date(2024, 1, 19)
    assert clean.last_observation == date(2024, 2, 2)
    assert clean.observation_count == 11
    assert clean.inception_within_lookback is False
    assert clean.coverage_ratio == 1.0

    with pytest.raises(KeyError):
        report.for_ticker("NOT_REQUESTED")


def test_a_window_spanning_a_us_federal_holiday_excludes_it_from_the_expected_count() -> None:
    """A ticker with data on every *actual* US trading day in a window that spans New Year's
    Day 2024 (Monday 2024-01-01, a US federal holiday) -- i.e. every weekday except the
    holiday itself -- must score coverage_ratio == 1.0, not something below 1.0.

    Window: [2023-12-29 (Fri), 2024-01-05 (Fri)]. Plain weekdays in that span: Dec 29 (Fri),
    Jan 1 (Mon), 2 (Tue), 3 (Wed), 4 (Thu), 5 (Fri) -- 6 weekdays, one of which (Jan 1) is a
    US federal holiday. HOLIDAY has real observations on the 5 that are not: Dec 29, Jan 2, 3,
    4, 5 (deliberately no observation, and no NaN placeholder, on Jan 1 -- a genuinely absent
    row, exactly as a real market-holiday-closed exchange would produce).

    Hand-derived expected_observation_count over this ticker's own eligible window (its own
    first_observation Dec 29 coincides with lookback_start, so window_start == Dec 29;
    window_end == as_of == Jan 5): holiday-aware business days are Dec 29, Jan 2, 3, 4, 5 -- 5
    days (Jan 1 excluded as a US federal holiday). observation_count is also 5, so
    coverage_ratio == 5/5 == 1.0. A plain weekday-only count (no holiday awareness) would
    instead give an expected count of 6 (Jan 1 wrongly counted as expected), producing
    coverage_ratio == 5/6 ~= 0.833 -- this test fails under that formula and passes under the
    holiday-aware one, proving the fix."""
    index = pd.DatetimeIndex(
        ["2023-12-29", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"],
        name="date",
    )
    panel = pd.DataFrame({"HOLIDAY": [400.0, 401.0, 402.0, 403.0, 404.0]}, index=index)

    report = build_history_coverage_report(
        panel, as_of=date(2024, 1, 5), lookback=timedelta(days=7)
    )

    holiday = report.for_ticker("HOLIDAY")
    assert holiday.first_observation == date(2023, 12, 29)
    assert holiday.last_observation == date(2024, 1, 5)
    assert holiday.observation_count == 5
    assert holiday.coverage_ratio == pytest.approx(5 / 5)
    assert holiday.coverage_ratio == 1.0


def test_a_window_spanning_columbus_day_with_genuinely_complete_data_does_not_crash_and_scores_one() -> (  # noqa: E501
    None
):
    """Reviewer finding (round 3, BLOCKING): under the pre-fix
    `USFederalHolidayCalendar`-based expected count, Columbus Day (2024-10-14, the 2nd Monday
    of October -- verified by hand: 2024-10-01 is a Tuesday, so Mondays fall on 7/14/21/28)
    was wrongly excluded as 'not expected', even though the market trades normally on it. A
    ticker with genuine, complete data on every actual weekday in a window spanning it --
    including Columbus Day itself -- would have observation_count (6) exceed the *old*
    calendar's expected count (5, Columbus Day excluded), driving coverage_ratio to 6/5 = 1.2
    and tripping TickerCoverage's coverage_ratio<=1.0 invariant, aborting the whole report.

    Window: [2024-10-11 (Fri), 2024-10-18 (Fri)]. Weekdays in that span: 10-11 (Fri), 10-14
    (Mon, Columbus Day), 10-15 (Tue), 10-16 (Wed), 10-17 (Thu), 10-18 (Fri) -- 6 weekdays, none
    a genuine NYSE closure. COLUMBUS_FULL has real data on all 6. Under the fixed
    `_NYSEApproximateHolidayCalendar` (Columbus Day no longer excluded), expected_observation_
    count == 6 == observation_count, so coverage_ratio == 6/6 == 1.0 exactly -- no raise, and
    not some value above 1.0."""
    index = pd.DatetimeIndex(
        [
            "2024-10-11",
            "2024-10-14",
            "2024-10-15",
            "2024-10-16",
            "2024-10-17",
            "2024-10-18",
        ],
        name="date",
    )
    panel = pd.DataFrame(
        {"COLUMBUS_FULL": [500.0, 501.0, 502.0, 503.0, 504.0, 505.0]}, index=index
    )

    report = build_history_coverage_report(
        panel, as_of=date(2024, 10, 18), lookback=timedelta(days=7)
    )

    columbus_full = report.for_ticker("COLUMBUS_FULL")
    assert columbus_full.first_observation == date(2024, 10, 11)
    assert columbus_full.last_observation == date(2024, 10, 18)
    assert columbus_full.observation_count == 6
    assert columbus_full.coverage_ratio == pytest.approx(6 / 6)
    assert columbus_full.coverage_ratio == 1.0


def test_columbus_day_is_genuinely_counted_as_an_expected_business_day_not_silently_excluded() -> (  # noqa: E501
    None
):
    """Direct test of the corrected calendar itself (Part 2): a ticker with data on every
    actual weekday spanning Columbus Day -- including Columbus Day itself -- but genuinely
    missing one *other*, non-holiday business day (2024-10-17) in the same window must show a
    ratio measurably below 1.0.

    Window: [2024-10-11 (Fri), 2024-10-18 (Fri)] -- same 6 weekdays as the test above.
    COLUMBUS_GAP has data on 10-11, 10-14 (Columbus Day), 10-15, 10-16, 10-18 (5 observations),
    and NaN on 10-17 -- a genuine gap unrelated to any holiday.

    Under the *old*, pre-fix federal calendar (Columbus Day wrongly excluded from expected):
    expected_observation_count would have been 5 (6 weekdays minus Columbus Day), coincidentally
    equal to observation_count (5), giving a false coverage_ratio == 1.0 -- silently masking the
    real gap on 10-17 by mis-crediting the calendar's own Columbus Day exclusion for it.

    Under the corrected `_NYSEApproximateHolidayCalendar` (Columbus Day counted as expected,
    since the market trades on it): expected_observation_count == 6, observation_count == 5,
    coverage_ratio == 5/6 ~= 0.833 -- correctly, measurably below 1.0, proving Columbus Day is
    genuinely no longer excluded from the expected count."""
    index = pd.DatetimeIndex(
        [
            "2024-10-11",
            "2024-10-14",
            "2024-10-15",
            "2024-10-16",
            "2024-10-17",
            "2024-10-18",
        ],
        name="date",
    )
    panel = pd.DataFrame(
        {"COLUMBUS_GAP": [600.0, 601.0, 602.0, 603.0, _NAN, 605.0]}, index=index
    )

    report = build_history_coverage_report(
        panel, as_of=date(2024, 10, 18), lookback=timedelta(days=7)
    )

    columbus_gap = report.for_ticker("COLUMBUS_GAP")
    assert columbus_gap.first_observation == date(2024, 10, 11)
    assert columbus_gap.last_observation == date(2024, 10, 18)
    assert columbus_gap.observation_count == 5
    assert columbus_gap.coverage_ratio == pytest.approx(5 / 6)
    assert columbus_gap.coverage_ratio < 1.0


def test_a_single_observation_on_a_non_business_day_does_not_crash_on_a_zero_expected_window() -> (  # noqa: E501
    None
):
    """WEEKEND's only observation falls on Saturday 2024-01-06, with as_of the same Saturday
    and a zero lookback -- its eligible window [2024-01-06, 2024-01-06] contains no business
    day at all (bdate_range excludes weekends), so the naive observation_count /
    expected_observation_count division would be a ZeroDivisionError without the documented
    guard. The chosen behaviour is coverage_ratio == 1.0 (a vacuously empty window, and the
    ticker demonstrably has data), not a crash and not a silently fabricated partial ratio."""
    index = pd.DatetimeIndex(["2024-01-06"], name="date")
    panel = pd.DataFrame({"WEEKEND": [999.0]}, index=index)

    report = build_history_coverage_report(
        panel, as_of=date(2024, 1, 6), lookback=timedelta(days=0)
    )

    weekend = report.for_ticker("WEEKEND")
    assert weekend.first_observation == date(2024, 1, 6)
    assert weekend.last_observation == date(2024, 1, 6)
    assert weekend.observation_count == 1
    assert weekend.inception_within_lookback is False
    assert weekend.coverage_ratio == 1.0


def test_a_weekend_observation_drives_a_genuine_raw_ratio_above_one_and_the_clamp_holds_it_at_one() -> (  # noqa: E501
    None
):
    """Reviewer finding (round 4, BLOCKING): every one of this suite's other 15 fixtures was
    hand-verified to keep observation_count <= expected_observation_count under the current
    `_NYSEApproximateHolidayCalendar`, so `min(1.0, observation_count / expected_observation_
    count)` in `build_history_coverage_report` never actually executes its clamping branch --
    only its pass-through one. This test constructs a genuine overcount and proves the clamp
    itself, not merely the formula's ordinary case.

    A weekend date is chosen deliberately, not a specific holiday: `pandas.bdate_range` (with
    any `freq=CustomBusinessDay(...)`, current calendar or any future one) never generates a
    Saturday or Sunday as an expected business day, regardless of which holidays that
    calendar's rules do or do not exclude. A fabricated observation dated on a weekend is
    therefore guaranteed to count in `observation_count` (the panel row is simply present,
    non-NaN) while never counting in `expected_observation_count` -- an overcount that cannot
    be undone by any future holiday-composition change to the calendar, unlike the
    Columbus-Day-shaped fixtures above (which depend on that one specific holiday's continued
    treatment). This directly closes the reviewer's concern: any future refactor that drops the
    clamp (e.g. "simplifying" the ternary to a bare division) will fail this test immediately,
    independent of what the holiday calendar looks like at the time.

    Window: WEEKEND_OVERCOUNT has real observations on 2024-01-19 (Fri), 2024-01-20 (Sat --
    the fabricated weekend row), and 2024-01-22 (Mon); as_of=2024-01-22, lookback=3 days, so
    lookback_start = 2024-01-19, coinciding with this ticker's own first_observation exactly as
    the OLD/HOLIDAY fixtures above do. window_start = max(first_observation, lookback_start) =
    2024-01-19; window_end = as_of = 2024-01-22.

    Hand-derived expected_observation_count over [2024-01-19, 2024-01-22]: the holiday-aware
    business days in that span are 2024-01-19 (Fri) and 2024-01-22 (Mon) only -- 2024-01-20
    (Sat) and 2024-01-21 (Sun) are never business days under any `CustomBusinessDay` offset,
    and this short span contains no US federal holiday -- so expected_observation_count == 2.

    observation_count == 3 (all three panel rows are real, non-NaN values, including the
    weekend one). raw_ratio = observation_count / expected_observation_count = 3 / 2 = 1.5,
    genuinely and unambiguously above 1.0 -- an unclamped computation would produce 1.5, not
    1.0, by coincidence or otherwise. The assertion below is that coverage_ratio == 1.0, proving
    the clamp actively changed the result, and that no ValueError was raised in doing so."""
    index = pd.DatetimeIndex(["2024-01-19", "2024-01-20", "2024-01-22"], name="date")
    panel = pd.DataFrame({"WEEKEND_OVERCOUNT": [700.0, 701.0, 702.0]}, index=index)

    report = build_history_coverage_report(
        panel, as_of=date(2024, 1, 22), lookback=timedelta(days=3)
    )

    weekend_overcount = report.for_ticker("WEEKEND_OVERCOUNT")
    assert weekend_overcount.first_observation == date(2024, 1, 19)
    assert weekend_overcount.last_observation == date(2024, 1, 22)
    assert weekend_overcount.observation_count == 3
    # Hand-derived: expected_observation_count == 2 (2024-01-19, 2024-01-22 only), so
    # raw_ratio == 3 / 2 == 1.5 -- genuinely above 1.0, before clamping.
    assert weekend_overcount.observation_count / 2 == pytest.approx(1.5)
    assert weekend_overcount.coverage_ratio == 1.0


def test_a_ticker_with_zero_observations_at_all_reports_none_dates_and_zero_ratio_not_a_crash() -> (  # noqa: E501
    None
):
    """An all-NaN column (structurally unreachable via this codebase's concrete
    PriceProvider adapters per their typed-exception-on-unresolvable-ticker discipline, but
    handled explicitly and honestly here regardless) must never report a fabricated
    first/last observation or a vacuously 'complete' 1.0 ratio."""
    index = pd.DatetimeIndex(["2024-01-06"], name="date")
    panel = pd.DataFrame({"EMPTY": [float("nan")]}, index=index)

    report = build_history_coverage_report(
        panel, as_of=date(2024, 1, 6), lookback=timedelta(days=0)
    )

    empty = report.for_ticker("EMPTY")
    assert empty.first_observation is None
    assert empty.last_observation is None
    assert empty.observation_count == 0
    assert empty.inception_within_lookback is True
    assert empty.coverage_ratio == 0.0


def test_ticker_coverage_rejects_mismatched_first_and_last_observation_none_ness() -> None:
    """Invariant: first_observation and last_observation must both be set or both be None."""
    with pytest.raises(ValueError, match="both be None or both be set"):
        TickerCoverage(
            ticker="X",
            first_observation=date(2024, 1, 1),
            last_observation=None,
            observation_count=1,
            inception_within_lookback=False,
            coverage_ratio=1.0,
        )


def test_ticker_coverage_rejects_a_negative_observation_count() -> None:
    with pytest.raises(ValueError, match="observation_count must be"):
        TickerCoverage(
            ticker="X",
            first_observation=date(2024, 1, 1),
            last_observation=date(2024, 1, 2),
            observation_count=-1,
            inception_within_lookback=False,
            coverage_ratio=1.0,
        )


def test_ticker_coverage_rejects_first_observation_after_last_observation() -> None:
    with pytest.raises(ValueError, match="is after last_observation"):
        TickerCoverage(
            ticker="X",
            first_observation=date(2024, 1, 5),
            last_observation=date(2024, 1, 1),
            observation_count=1,
            inception_within_lookback=False,
            coverage_ratio=1.0,
        )


def test_ticker_coverage_rejects_a_negative_coverage_ratio() -> None:
    with pytest.raises(ValueError, match="coverage_ratio must be"):
        TickerCoverage(
            ticker="X",
            first_observation=date(2024, 1, 1),
            last_observation=date(2024, 1, 2),
            observation_count=1,
            inception_within_lookback=False,
            coverage_ratio=-0.1,
        )


def test_ticker_coverage_rejects_a_coverage_ratio_above_one() -> None:
    """Reviewer finding F2: coverage_ratio must never silently exceed 1.0 -- a reachable
    panel shape (e.g. a future 24/7-market provider) could otherwise produce a ratio above
    1.0 that flows unflagged into a future threshold comparison. Mirrors
    test_ticker_coverage_rejects_a_negative_coverage_ratio's shape for the upper bound."""
    with pytest.raises(ValueError, match="coverage_ratio must be"):
        TickerCoverage(
            ticker="X",
            first_observation=date(2024, 1, 1),
            last_observation=date(2024, 1, 2),
            observation_count=2,
            inception_within_lookback=False,
            coverage_ratio=1.1,
        )


def test_history_coverage_report_for_ticker_raises_key_error_for_an_unrequested_ticker() -> None:
    report = HistoryCoverageReport(coverage={})

    with pytest.raises(KeyError):
        report.for_ticker("AAPL")
