"""Tests for BUILD_BACKLOG.md ticket 2.5 -- `domain/quality.py` data-quality check registry.

Acceptance criterion (verbatim): "Each check has its own test with a
fixture that trips it." Per this ticket's own documented scope (see
`domain/quality.py`'s module docstring), this covers exactly the six
checks this ticket owns:

1. `check_no_non_positive_prices` (FAIL)
2. `check_no_excessive_consecutive_gap_run` (FAIL)
3. `check_no_excessive_stale_price_run` (FAIL)
4. `check_missing_observations_within_tolerance` (WARN)
5. `check_no_excessive_daily_return_outlier` (WARN)
6. `check_cache_not_stale` (WARN) -- closes `IMPLEMENTATION_STATE.md`
   Known Item 7 (ticket 2.4's deferred "produces a WARN" half).

Each check gets a test with a fixture that trips it, plus a companion
test proving a clean panel/threshold combination passes it, per
CLAUDE.md's discipline against asserting only "the code agrees with
itself" -- numeric assertions below (check 5's z-scores in particular)
are checked against an independently, algebraically hand-derived
reference value, not merely against whatever the implementation
produces.

`run_registered_checks` is additionally tested to prove it bundles all
six checks into one `DataQualityReport`, naming exactly the tickers that
tripped each of two simultaneously-tripped checks and leaving the other
four `PASS`.
"""

from __future__ import annotations

import math
from datetime import date, timedelta

import pandas as pd
import pytest

from portfolio_decision_engine.domain.conventions import PRICE_ADJ
from portfolio_decision_engine.domain.market_data import DataProvenance
from portfolio_decision_engine.domain.quality import (
    CHECK_CACHE_NOT_STALE,
    CHECK_MISSING_OBSERVATIONS_WITHIN_TOLERANCE,
    CHECK_NO_EXCESSIVE_GAP_RUN,
    CHECK_NO_EXCESSIVE_RETURN_OUTLIER,
    CHECK_NO_EXCESSIVE_STALE_RUN,
    CHECK_NO_NON_POSITIVE_PRICES,
    REGISTERED_CHECK_IDS,
    CheckResult,
    CheckStatus,
    DataQualityReport,
    QualityThresholds,
    check_cache_not_stale,
    check_missing_observations_within_tolerance,
    check_no_excessive_consecutive_gap_run,
    check_no_excessive_daily_return_outlier,
    check_no_excessive_stale_price_run,
    check_no_non_positive_prices,
    run_registered_checks,
)


def _panel(dates: list[str], data: dict[str, list[float]]) -> pd.DataFrame:
    """A ticker-labelled panel indexed by date -- mirrors `test_cache.py`'s `_sample_panel`."""
    index = pd.DatetimeIndex(dates, name="date")
    return pd.DataFrame(data, index=index)


def _provenance(
    cache_hit: bool | None = None, cache_age: timedelta | None = None
) -> DataProvenance:
    return DataProvenance(
        provider_name="_TestProvider",
        adjustment_convention=PRICE_ADJ,
        as_of=date(2024, 1, 10),
        lookback=timedelta(days=30),
        aligned_start=date(2024, 1, 1),
        aligned_end=date(2024, 1, 10),
        cache_hit=cache_hit,
        cache_age=cache_age,
    )


_SIX_DATES = ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-06"]


# ============================================================================
# Check 1: check_no_non_positive_prices (FAIL)
# ============================================================================


def test_check_no_non_positive_prices_fails_when_a_ticker_has_a_zero_or_negative_price() -> None:
    """A single non-positive observation trips the check for that ticker only."""
    panel = _panel(
        _SIX_DATES[:3],
        {"AAPL": [100.0, -5.0, 102.0], "MSFT": [50.0, 51.0, 52.0]},
    )

    result = check_no_non_positive_prices(panel)

    assert result.check_id == CHECK_NO_NON_POSITIVE_PRICES
    assert result.status is CheckStatus.FAIL
    assert result.measured_value == {"AAPL": 1.0, "MSFT": 0.0}
    assert result.threshold == 0.0
    assert result.affected_tickers == ("AAPL",)


def test_check_no_non_positive_prices_passes_when_every_price_is_positive() -> None:
    panel = _panel(
        _SIX_DATES[:3],
        {"AAPL": [100.0, 101.0, 102.0], "MSFT": [50.0, 51.0, 52.0]},
    )

    result = check_no_non_positive_prices(panel)

    assert result.status is CheckStatus.PASS
    assert result.measured_value == {"AAPL": 0.0, "MSFT": 0.0}
    assert result.affected_tickers == ()


# ============================================================================
# Check 2: check_no_excessive_consecutive_gap_run (FAIL)
# ============================================================================


def _gap_run_panel() -> pd.DataFrame:
    """AAPL has a 3-row consecutive NaN run; MSFT has none."""
    return _panel(
        _SIX_DATES,
        {
            "AAPL": [100.0, float("nan"), float("nan"), float("nan"), 104.0, 105.0],
            "MSFT": [50.0, 51.0, 52.0, 53.0, 54.0, 55.0],
        },
    )


def test_check_no_excessive_consecutive_gap_run_fails_on_a_gap_run_longer_than_max_gap_days() -> (
    None
):
    thresholds = QualityThresholds(max_gap_days=2)

    result = check_no_excessive_consecutive_gap_run(_gap_run_panel(), thresholds)

    assert result.check_id == CHECK_NO_EXCESSIVE_GAP_RUN
    assert result.status is CheckStatus.FAIL
    assert result.measured_value == {"AAPL": 3.0, "MSFT": 0.0}
    assert result.threshold == 2.0
    assert result.affected_tickers == ("AAPL",)


def test_check_no_excessive_consecutive_gap_run_passes_when_the_run_is_within_max_gap_days() -> (
    None
):
    thresholds = QualityThresholds(max_gap_days=5)

    result = check_no_excessive_consecutive_gap_run(_gap_run_panel(), thresholds)

    assert result.status is CheckStatus.PASS
    assert result.measured_value == {"AAPL": 3.0, "MSFT": 0.0}
    assert result.affected_tickers == ()


# ============================================================================
# Check 3: check_no_excessive_stale_price_run (FAIL)
# ============================================================================


def _stale_run_panel() -> pd.DataFrame:
    """AAPL repeats 100.0 for 3 consecutive rows; MSFT has no repeats."""
    return _panel(
        _SIX_DATES[:5],
        {
            "AAPL": [100.0, 100.0, 100.0, 101.0, 102.0],
            "MSFT": [50.0, 51.0, 52.0, 53.0, 54.0],
        },
    )


def test_check_no_excessive_stale_price_run_fails_on_a_repeated_price_run_longer_than_max_stale_days() -> (  # noqa: E501
    None
):
    thresholds = QualityThresholds(max_stale_days=2)

    result = check_no_excessive_stale_price_run(_stale_run_panel(), thresholds)

    assert result.check_id == CHECK_NO_EXCESSIVE_STALE_RUN
    assert result.status is CheckStatus.FAIL
    assert result.measured_value == {"AAPL": 3.0, "MSFT": 1.0}
    assert result.threshold == 2.0
    assert result.affected_tickers == ("AAPL",)


def test_check_no_excessive_stale_price_run_passes_when_the_repeated_run_is_within_max_stale_days() -> (  # noqa: E501
    None
):
    thresholds = QualityThresholds(max_stale_days=5)

    result = check_no_excessive_stale_price_run(_stale_run_panel(), thresholds)

    assert result.status is CheckStatus.PASS
    assert result.measured_value == {"AAPL": 3.0, "MSFT": 1.0}
    assert result.affected_tickers == ()


# ============================================================================
# Check 4: check_missing_observations_within_tolerance (WARN)
# ============================================================================


def _missing_pct_panel(aapl_nan_count: int) -> pd.DataFrame:
    """A 10-row panel; AAPL has `aapl_nan_count` NaNs, MSFT has none."""
    dates = [f"2024-01-{day:02d}" for day in range(1, 11)]
    aapl = [100.0 + i for i in range(10)]
    for i in range(aapl_nan_count):
        aapl[i] = float("nan")
    return _panel(dates, {"AAPL": aapl, "MSFT": [50.0 + i for i in range(10)]})


def test_check_missing_observations_within_tolerance_warns_when_missing_fraction_reaches_warn_missing_pct() -> (  # noqa: E501
    None
):
    """AAPL has 2/10 = 0.2 missing; warn_missing_pct = 0.1, so 0.2 >= 0.1 trips it."""
    thresholds = QualityThresholds(warn_missing_pct=0.1, fail_missing_pct=0.5)

    result = check_missing_observations_within_tolerance(_missing_pct_panel(2), thresholds)

    assert result.check_id == CHECK_MISSING_OBSERVATIONS_WITHIN_TOLERANCE
    assert result.status is CheckStatus.WARN
    assert result.measured_value == {"AAPL": 0.2, "MSFT": 0.0}
    assert result.threshold == 0.1
    assert result.affected_tickers == ("AAPL",)


def test_check_missing_observations_within_tolerance_passes_when_missing_fraction_is_below_warn_missing_pct() -> (  # noqa: E501
    None
):
    """AAPL has 1/10 = 0.1 missing; warn_missing_pct = 0.15, so 0.1 < 0.15 passes."""
    thresholds = QualityThresholds(warn_missing_pct=0.15, fail_missing_pct=0.5)

    result = check_missing_observations_within_tolerance(_missing_pct_panel(1), thresholds)

    assert result.status is CheckStatus.PASS
    assert result.measured_value == {"AAPL": 0.1, "MSFT": 0.0}
    assert result.affected_tickers == ()


# ============================================================================
# Check 5: check_no_excessive_daily_return_outlier (WARN)
#
# Hand-derived reference (independent of the implementation): returns
# r = [0, 0, 0, 0, x] for x = 1.0 (five daily returns from six prices
# [100, 100, 100, 100, 100, 200]).
#   mean = x/5
#   sum of squared deviations = 4*(x/5)^2 + (x - x/5)^2 = 4x^2/5
#   sample variance (ddof=1, divide by n-1=4) = x^2/5
#   std = x/sqrt(5)
#   z(outlier) = (x - x/5) / std = (4x/5) / (x/sqrt5) = 4/sqrt(5) = 1.7888543819998317
#   z(each zero-return day) = (x/5) / (x/sqrt5) = 1/sqrt(5) = 0.4472135954999579
# ============================================================================

_HAND_COMPUTED_MAX_ABS_Z = 4.0 / math.sqrt(5.0)
_HAND_COMPUTED_ZERO_DAY_ABS_Z = 1.0 / math.sqrt(5.0)


def _outlier_panel() -> pd.DataFrame:
    """OUT has one wild return (z = 4/sqrt(5)); DOUBLING doubles every day (return exactly 1.0
    every day -- an exact power-of-two compounding chosen so every return is bit-identical in
    IEEE-754 float, giving a genuinely zero sample standard deviation, not merely a
    floating-point-rounding-noise-sized one)."""
    return _panel(
        _SIX_DATES,
        {
            "OUT": [100.0, 100.0, 100.0, 100.0, 100.0, 200.0],
            "DOUBLING": [100.0, 200.0, 400.0, 800.0, 1600.0, 3200.0],
        },
    )


def test_check_no_excessive_daily_return_outlier_warns_on_a_return_far_from_the_tickers_own_mean() -> (  # noqa: E501
    None
):
    thresholds = QualityThresholds(outlier_sigma=1.5)

    result = check_no_excessive_daily_return_outlier(_outlier_panel(), thresholds)

    assert result.check_id == CHECK_NO_EXCESSIVE_RETURN_OUTLIER
    assert result.status is CheckStatus.WARN
    assert result.measured_value["OUT"] == pytest.approx(_HAND_COMPUTED_MAX_ABS_Z, rel=1e-12)
    assert result.measured_value["DOUBLING"] == 0.0
    assert result.threshold == 1.5
    assert result.affected_tickers == ("OUT",)
    # Sanity check on the hand-derived reference values themselves.
    assert _HAND_COMPUTED_MAX_ABS_Z == pytest.approx(1.7888543819998317, rel=1e-12)
    assert _HAND_COMPUTED_ZERO_DAY_ABS_Z == pytest.approx(0.4472135954999579, rel=1e-12)


def test_check_no_excessive_daily_return_outlier_passes_when_every_z_score_is_within_sigma() -> (
    None
):
    """outlier_sigma = 2.0 > 4/sqrt(5) (~1.789), so nothing trips."""
    thresholds = QualityThresholds(outlier_sigma=2.0)

    result = check_no_excessive_daily_return_outlier(_outlier_panel(), thresholds)

    assert result.status is CheckStatus.PASS
    assert result.measured_value["OUT"] == pytest.approx(_HAND_COMPUTED_MAX_ABS_Z, rel=1e-12)
    assert result.affected_tickers == ()


def test_check_no_excessive_daily_return_outlier_reports_zero_for_a_ticker_with_too_few_returns() -> (  # noqa: E501
    None
):
    """A single-price ticker (zero daily returns) has no outlier -- measured 0.0, no crash."""
    panel = _panel(["2024-01-01"], {"SOLO": [100.0]})
    thresholds = QualityThresholds()

    result = check_no_excessive_daily_return_outlier(panel, thresholds)

    assert result.status is CheckStatus.PASS
    assert result.measured_value == {"SOLO": 0.0}


# ============================================================================
# Check 6: check_cache_not_stale (WARN) -- closes IMPLEMENTATION_STATE.md Known Item 7
# ============================================================================


def test_check_cache_not_stale_warns_when_cache_age_exceeds_cache_max_age() -> None:
    thresholds = QualityThresholds(cache_max_age=timedelta(hours=24))
    panel = _panel(_SIX_DATES[:2], {"AAPL": [100.0, 101.0], "MSFT": [50.0, 51.0]})
    provenance = _provenance(cache_hit=True, cache_age=timedelta(days=3))

    result = check_cache_not_stale(panel, provenance, thresholds)

    assert result.check_id == CHECK_CACHE_NOT_STALE
    assert result.status is CheckStatus.WARN
    assert result.measured_value == {"cache_age_seconds": 3 * 24 * 3600.0}
    assert result.threshold == 24 * 3600.0
    assert result.affected_tickers == ("AAPL", "MSFT")


def test_check_cache_not_stale_passes_when_cache_age_is_within_cache_max_age() -> None:
    thresholds = QualityThresholds(cache_max_age=timedelta(hours=24))
    panel = _panel(_SIX_DATES[:2], {"AAPL": [100.0, 101.0]})
    provenance = _provenance(cache_hit=True, cache_age=timedelta(hours=1))

    result = check_cache_not_stale(panel, provenance, thresholds)

    assert result.status is CheckStatus.PASS
    assert result.measured_value == {"cache_age_seconds": 3600.0}
    assert result.affected_tickers == ()


def test_check_cache_not_stale_passes_when_provenance_carries_no_cache_information() -> None:
    """A provider never wrapped in `CachingPriceProvider` (cache_hit/cache_age None) is fine."""
    thresholds = QualityThresholds()
    panel = _panel(_SIX_DATES[:2], {"AAPL": [100.0, 101.0]})
    provenance = _provenance(cache_hit=None, cache_age=None)

    result = check_cache_not_stale(panel, provenance, thresholds)

    assert result.status is CheckStatus.PASS
    assert result.measured_value == {}
    assert result.affected_tickers == ()


# ============================================================================
# run_registered_checks / DataQualityReport
# ============================================================================


def test_run_registered_checks_bundles_all_six_and_names_exactly_the_tickers_that_tripped_each_of_two_checks() -> (  # noqa: E501
    None
):
    """A panel tripping check 1 (via one ticker) and check 2 (a different ticker); the rest pass."""
    thresholds = QualityThresholds(
        max_gap_days=2,
        max_stale_days=50,
        warn_missing_pct=0.9,
        fail_missing_pct=0.95,
        outlier_sigma=1000.0,
        cache_max_age=timedelta(hours=24),
    )
    panel = _panel(
        _SIX_DATES,
        {
            "NEG": [100.0, -5.0, 102.0, 103.0, 104.0, 105.0],
            "GAP": [50.0, 51.0, float("nan"), float("nan"), float("nan"), 56.0],
        },
    )
    provenance = _provenance(cache_hit=None, cache_age=None)

    report = run_registered_checks(panel, provenance, thresholds)

    assert len(report.results) == len(REGISTERED_CHECK_IDS) == 6
    assert [result.check_id for result in report.results] == list(REGISTERED_CHECK_IDS)

    non_positive_result = report.for_check(CHECK_NO_NON_POSITIVE_PRICES)
    assert non_positive_result.status is CheckStatus.FAIL
    assert non_positive_result.affected_tickers == ("NEG",)

    gap_result = report.for_check(CHECK_NO_EXCESSIVE_GAP_RUN)
    assert gap_result.status is CheckStatus.FAIL
    assert gap_result.affected_tickers == ("GAP",)

    for check_id in REGISTERED_CHECK_IDS:
        if check_id in (CHECK_NO_NON_POSITIVE_PRICES, CHECK_NO_EXCESSIVE_GAP_RUN):
            continue
        assert report.for_check(check_id).status is CheckStatus.PASS, check_id

    assert report.worst_status is CheckStatus.FAIL
    assert report.has_failed is True
    non_passing_ids = {result.check_id for result in report.non_passing()}
    assert non_passing_ids == {CHECK_NO_NON_POSITIVE_PRICES, CHECK_NO_EXCESSIVE_GAP_RUN}


def test_run_registered_checks_produces_an_all_pass_report_for_a_clean_panel_with_default_thresholds() -> (  # noqa: E501
    None
):
    panel = _panel(
        _SIX_DATES,
        {
            "AAPL": [100.0, 101.0, 102.0, 103.0, 104.0, 105.0],
            "MSFT": [50.0, 50.5, 51.0, 51.5, 52.0, 52.5],
        },
    )
    provenance = _provenance(cache_hit=None, cache_age=None)

    report = run_registered_checks(panel, provenance)

    assert report.worst_status is CheckStatus.PASS
    assert report.has_failed is False
    assert report.non_passing() == ()


def test_data_quality_report_with_no_results_is_vacuously_passing() -> None:
    report = DataQualityReport(results=())

    assert report.worst_status is CheckStatus.PASS
    assert report.has_failed is False
    assert report.non_passing() == ()
    with pytest.raises(KeyError):
        report.for_check(CHECK_NO_NON_POSITIVE_PRICES)


# ============================================================================
# CheckResult / QualityThresholds invariants
# ============================================================================


def test_check_result_rejects_a_pass_status_that_names_an_affected_ticker() -> None:
    with pytest.raises(ValueError, match="never carry an affected ticker"):
        CheckResult(
            check_id=CHECK_NO_NON_POSITIVE_PRICES,
            status=CheckStatus.PASS,
            measured_value={"AAPL": 0.0},
            threshold=0.0,
            affected_tickers=("AAPL",),
        )


def test_check_result_rejects_duplicate_affected_tickers() -> None:
    with pytest.raises(ValueError, match="duplicate"):
        CheckResult(
            check_id=CHECK_NO_NON_POSITIVE_PRICES,
            status=CheckStatus.FAIL,
            measured_value={"AAPL": 1.0},
            threshold=0.0,
            affected_tickers=("AAPL", "AAPL"),
        )


def test_check_result_rejects_unsorted_affected_tickers() -> None:
    with pytest.raises(ValueError, match="sorted"):
        CheckResult(
            check_id=CHECK_NO_NON_POSITIVE_PRICES,
            status=CheckStatus.FAIL,
            measured_value={"AAPL": 1.0, "MSFT": 1.0},
            threshold=0.0,
            affected_tickers=("MSFT", "AAPL"),
        )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"max_gap_days": 0},
        {"max_stale_days": -1},
        {"warn_missing_pct": 0.5, "fail_missing_pct": 0.1},
        {"outlier_sigma": 0.0},
        {"cache_max_age": timedelta(0)},
    ],
)
def test_quality_thresholds_rejects_an_invalid_combination(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        QualityThresholds(**kwargs)  # type: ignore[arg-type]
