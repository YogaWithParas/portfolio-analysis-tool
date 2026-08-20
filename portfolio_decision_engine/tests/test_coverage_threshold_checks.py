"""Tests for BUILD_BACKLOG.md ticket 2.8 -- Coverage-threshold decision logic.

Acceptance criterion (AC-11, verbatim): "A young security with dense
adequate history PASSes or WARNs; one below threshold FAILs; neither is
ever dropped."

TECH_SPEC.md §4's governing callout, this ticket's whole reason for
existing: "Inception is reported, not punished." `check_coverage_ratio_
meets_threshold`/`check_minimum_observations_per_asset` (`domain/
quality.py`) decide PASS/WARN/FAIL from `TickerCoverage.coverage_ratio`
and `.observation_count` alone -- never from `.inception_within_lookback`.
Every `TickerCoverage` fixture below is constructed directly (bypassing
`build_history_coverage_report`, per the ticket brief's own suggestion),
so `inception_within_lookback` can be set independently of
`coverage_ratio`/`observation_count` and its irrelevance to the decision
proven directly, not merely assumed.

`first_observation`/`last_observation` are filled with placeholder dates
that satisfy `TickerCoverage.__post_init__`'s own invariants; they play
no role in this ticket's decision logic and are not asserted on.
"""

from __future__ import annotations

from datetime import date

import pytest

from portfolio_decision_engine.domain.quality import (
    CHECK_COVERAGE_RATIO_MEETS_THRESHOLD,
    CHECK_MIN_OBSERVATIONS_PER_ASSET,
    COVERAGE_THRESHOLD_CHECK_IDS,
    CheckStatus,
    HistoryCoverageReport,
    QualityThresholds,
    TickerCoverage,
    check_coverage_ratio_meets_threshold,
    check_minimum_observations_per_asset,
    run_coverage_threshold_checks,
)

_PLACEHOLDER_FIRST = date(2024, 1, 1)
_PLACEHOLDER_LAST = date(2024, 6, 1)


def _coverage(
    ticker: str,
    *,
    coverage_ratio: float,
    observation_count: int,
    inception_within_lookback: bool,
) -> TickerCoverage:
    return TickerCoverage(
        ticker=ticker,
        first_observation=_PLACEHOLDER_FIRST,
        last_observation=_PLACEHOLDER_LAST,
        observation_count=observation_count,
        inception_within_lookback=inception_within_lookback,
        coverage_ratio=coverage_ratio,
    )


def _report(*entries: TickerCoverage) -> HistoryCoverageReport:
    return HistoryCoverageReport(coverage={entry.ticker: entry for entry in entries})


_THRESHOLDS = QualityThresholds(
    fail_coverage_ratio=0.90,
    warn_coverage_ratio=0.95,
    min_observations_per_asset=60,
)


# ============================================================================
# 1. Core AC-11 witness: a young security with dense, adequate history
#    PASSes -- age alone is never a decision input.
# ============================================================================


def test_a_young_security_with_dense_adequate_history_passes_the_ratio_check() -> None:
    """inception_within_lookback=True, ratio/count comfortably above threshold -- PASS.

    This is the ticket's own core acceptance-criterion witness: a
    security whose inception falls inside the lookback is not punished
    for its youth."""
    young_dense = _coverage(
        "YOUNG",
        coverage_ratio=1.0,
        observation_count=200,
        inception_within_lookback=True,
    )
    report = _report(young_dense)

    ratio_result = check_coverage_ratio_meets_threshold(report, _THRESHOLDS)
    obs_result = check_minimum_observations_per_asset(report, _THRESHOLDS)

    assert ratio_result.status is CheckStatus.PASS
    assert ratio_result.affected_tickers == ()
    assert obs_result.status is CheckStatus.PASS
    assert obs_result.affected_tickers == ()


def test_a_young_security_with_borderline_but_still_adequate_history_warns_not_fails() -> None:
    """inception_within_lookback=True, ratio in the WARN band -- WARN, not FAIL, on age alone."""
    young_borderline = _coverage(
        "YOUNG",
        coverage_ratio=0.93,  # between fail=0.90 and warn=0.95
        observation_count=200,
        inception_within_lookback=True,
    )
    report = _report(young_borderline)

    ratio_result = check_coverage_ratio_meets_threshold(report, _THRESHOLDS)

    assert ratio_result.status is CheckStatus.WARN
    assert ratio_result.affected_tickers == ("YOUNG",)


# ============================================================================
# 2. A young security with genuinely inadequate coverage FAILs -- and an
#    old ticker with the identical low ratio is treated identically,
#    proving the reason is the number, never the age.
# ============================================================================


def test_a_young_security_with_inadequate_coverage_fails_identically_to_an_old_one() -> None:
    """Two tickers share the exact same low coverage_ratio; only inception_within_lookback
    differs. Both FAIL identically -- proof the check reads the ratio, never the flag."""
    young_sparse = _coverage(
        "YOUNG",
        coverage_ratio=0.50,
        observation_count=200,
        inception_within_lookback=True,
    )
    old_sparse = _coverage(
        "OLD",
        coverage_ratio=0.50,
        observation_count=200,
        inception_within_lookback=False,
    )
    report = _report(young_sparse, old_sparse)

    result = check_coverage_ratio_meets_threshold(report, _THRESHOLDS)

    assert result.status is CheckStatus.FAIL
    assert result.affected_tickers == ("OLD", "YOUNG")
    assert result.measured_value == {"OLD": 0.50, "YOUNG": 0.50}


# ============================================================================
# 3. An old security (not inception-affected) with a low coverage ratio
#    FAILs/WARNs per the band, proving the rule applies uniformly by age.
# ============================================================================


def test_an_old_security_with_a_low_coverage_ratio_fails_the_ratio_band() -> None:
    old_sparse = _coverage(
        "OLD",
        coverage_ratio=0.80,
        observation_count=200,
        inception_within_lookback=False,
    )
    report = _report(old_sparse)

    result = check_coverage_ratio_meets_threshold(report, _THRESHOLDS)

    assert result.status is CheckStatus.FAIL
    assert result.affected_tickers == ("OLD",)


def test_an_old_security_with_a_warn_band_coverage_ratio_warns() -> None:
    old_warn = _coverage(
        "OLD",
        coverage_ratio=0.92,
        observation_count=200,
        inception_within_lookback=False,
    )
    report = _report(old_warn)

    result = check_coverage_ratio_meets_threshold(report, _THRESHOLDS)

    assert result.status is CheckStatus.WARN
    assert result.affected_tickers == ("OLD",)


# ============================================================================
# 4. min_observations_per_asset is a genuinely separate, standalone gate --
#    a fine ratio does not mask a too-thin observation count.
# ============================================================================


def test_minimum_observation_count_fails_independently_of_a_fine_coverage_ratio() -> None:
    """coverage_ratio=1.0 (fully covered) but observation_count=10 < min=60 -- FAIL on the
    observation-count floor alone; the ratio check PASSes the very same ticker."""
    thin_but_complete = _coverage(
        "THIN",
        coverage_ratio=1.0,
        observation_count=10,
        inception_within_lookback=True,
    )
    report = _report(thin_but_complete)

    obs_result = check_minimum_observations_per_asset(report, _THRESHOLDS)
    ratio_result = check_coverage_ratio_meets_threshold(report, _THRESHOLDS)

    assert obs_result.status is CheckStatus.FAIL
    assert obs_result.affected_tickers == ("THIN",)
    assert obs_result.measured_value == {"THIN": 10.0}
    # The ratio check alone does not see a problem -- proving the floor is a
    # genuinely separate gate, not folded into or masked by the ratio band.
    assert ratio_result.status is CheckStatus.PASS
    assert ratio_result.affected_tickers == ()


# ============================================================================
# 5. Never dropped: every ticker across a PASS/WARN/FAIL spread appears in
#    both checks' measured_value -- AC-11's "never a silent drop".
# ============================================================================


def test_every_ticker_across_a_pass_warn_fail_spread_appears_in_both_checks_measured_value() -> (
    None
):
    passer = _coverage(
        "PASSER", coverage_ratio=1.00, observation_count=200, inception_within_lookback=False
    )
    warner = _coverage(
        "WARNER", coverage_ratio=0.93, observation_count=200, inception_within_lookback=True
    )
    failer = _coverage(
        "FAILER", coverage_ratio=0.50, observation_count=10, inception_within_lookback=True
    )
    report = _report(passer, warner, failer)

    ratio_result = check_coverage_ratio_meets_threshold(report, _THRESHOLDS)
    obs_result = check_minimum_observations_per_asset(report, _THRESHOLDS)

    assert set(ratio_result.measured_value) == {"PASSER", "WARNER", "FAILER"}
    assert set(obs_result.measured_value) == {"PASSER", "WARNER", "FAILER"}
    assert ratio_result.affected_tickers == ("FAILER", "WARNER")
    assert obs_result.affected_tickers == ("FAILER",)

    bundled = run_coverage_threshold_checks(report, _THRESHOLDS)
    assert len(bundled.results) == len(COVERAGE_THRESHOLD_CHECK_IDS) == 2
    assert {result.check_id for result in bundled.results} == {
        CHECK_COVERAGE_RATIO_MEETS_THRESHOLD,
        CHECK_MIN_OBSERVATIONS_PER_ASSET,
    }
    for result in bundled.results:
        assert set(result.measured_value) == {"PASSER", "WARNER", "FAILER"}

    # Per-ticker "worse of the two" combination -- documented in
    # domain/quality.py's ticket-2.8 design notes.
    def _overall(ticker: str) -> CheckStatus:
        ratio_status = (
            CheckStatus.FAIL
            if ticker in ratio_result.affected_tickers
            and ratio_result.measured_value[ticker] < _THRESHOLDS.fail_coverage_ratio
            else CheckStatus.WARN
            if ticker in ratio_result.affected_tickers
            else CheckStatus.PASS
        )
        obs_status = (
            CheckStatus.FAIL if ticker in obs_result.affected_tickers else CheckStatus.PASS
        )
        return max(ratio_status, obs_status)

    assert _overall("PASSER") is CheckStatus.PASS
    assert _overall("WARNER") is CheckStatus.WARN
    assert _overall("FAILER") is CheckStatus.FAIL  # fails both rules


# ============================================================================
# 6. Boundary values, exact.
# ============================================================================


def test_coverage_ratio_exactly_at_fail_coverage_ratio_is_warn_not_fail() -> None:
    """fail_coverage_ratio <= ratio < warn_coverage_ratio -- the fail bound itself is WARN."""
    at_fail_bound = _coverage(
        "T", coverage_ratio=0.90, observation_count=200, inception_within_lookback=False
    )
    report = _report(at_fail_bound)

    result = check_coverage_ratio_meets_threshold(report, _THRESHOLDS)

    assert result.status is CheckStatus.WARN
    assert result.affected_tickers == ("T",)


def test_coverage_ratio_just_below_fail_coverage_ratio_fails() -> None:
    just_below_fail = _coverage(
        "T", coverage_ratio=0.899999, observation_count=200, inception_within_lookback=False
    )
    report = _report(just_below_fail)

    result = check_coverage_ratio_meets_threshold(report, _THRESHOLDS)

    assert result.status is CheckStatus.FAIL
    assert result.affected_tickers == ("T",)


def test_coverage_ratio_exactly_at_warn_coverage_ratio_passes() -> None:
    """coverage_ratio >= warn_coverage_ratio -- the warn bound itself is PASS."""
    at_warn_bound = _coverage(
        "T", coverage_ratio=0.95, observation_count=200, inception_within_lookback=False
    )
    report = _report(at_warn_bound)

    result = check_coverage_ratio_meets_threshold(report, _THRESHOLDS)

    assert result.status is CheckStatus.PASS
    assert result.affected_tickers == ()


def test_observation_count_exactly_at_min_observations_per_asset_passes() -> None:
    """observation_count == min_observations_per_asset -- strict '<' means this PASSes."""
    at_min = _coverage(
        "T", coverage_ratio=1.0, observation_count=60, inception_within_lookback=False
    )
    report = _report(at_min)

    result = check_minimum_observations_per_asset(report, _THRESHOLDS)

    assert result.status is CheckStatus.PASS
    assert result.affected_tickers == ()


def test_observation_count_one_below_min_observations_per_asset_fails() -> None:
    just_below_min = _coverage(
        "T", coverage_ratio=1.0, observation_count=59, inception_within_lookback=False
    )
    report = _report(just_below_min)

    result = check_minimum_observations_per_asset(report, _THRESHOLDS)

    assert result.status is CheckStatus.FAIL
    assert result.affected_tickers == ("T",)


# ============================================================================
# 7. QualityThresholds' new validation.
# ============================================================================


def test_quality_thresholds_rejects_fail_coverage_ratio_above_warn_coverage_ratio() -> None:
    with pytest.raises(ValueError, match="fail_coverage_ratio/warn_coverage_ratio"):
        QualityThresholds(fail_coverage_ratio=0.96, warn_coverage_ratio=0.95)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"fail_coverage_ratio": -0.1},
        {"warn_coverage_ratio": 1.1},
        {"fail_coverage_ratio": 0.5, "warn_coverage_ratio": 0.2},
        {"min_observations_per_asset": -1},
    ],
)
def test_quality_thresholds_rejects_an_invalid_coverage_threshold_combination(
    kwargs: dict[str, object],
) -> None:
    with pytest.raises(ValueError):
        QualityThresholds(**kwargs)  # type: ignore[arg-type]


def test_quality_thresholds_accepts_a_zero_min_observations_per_asset_as_a_disabled_floor() -> (
    None
):
    """0 is a legitimate, documented value -- observation_count is always >= 0, so nothing
    is ever < 0; this effectively disables the floor rather than being rejected."""
    thresholds = QualityThresholds(min_observations_per_asset=0)
    report = _report(
        _coverage("T", coverage_ratio=1.0, observation_count=0, inception_within_lookback=True)
    )

    result = check_minimum_observations_per_asset(report, thresholds)

    assert result.status is CheckStatus.PASS
    assert result.affected_tickers == ()
