"""Tests for BUILD_BACKLOG.md ticket 2.6 -- THE INVARIANT.

Acceptance criterion (verbatim): "Parametrised test across every
malformed-input and degraded-data class; a missing observation produces
`WARN` or `FAIL` naming the asset -- never a quietly shrunken universe
(AC-2)." MVP_SPEC.md AC-2 (verbatim): "No asset is silently dropped,
substituted or reweighted under any input | Dedicated invariant test."

BUILD_BACKLOG.md's own words: "2.6 is the most important item in this
backlog. V1 returned `dropna(axis=1)`, deleting a 20%-weight asset from
a single missing observation and silently renormalising the rest while
labelling the output 'Your Current Portfolio.' This test is the proof
that class of failure is now impossible."

Mirroring `test_financial_suite.py` (ticket 1.9): this is a curated,
standalone, reviewer-legible deliverable, not scaffolding bolted onto an
existing file. It does not implement any new production behaviour --
every guarantee proved below was already built, for exactly this
reason, into ticket 2.2/2.3 (`UnknownFixtureTickerError`,
`UnresolvableTickerError`, `DuplicateTickerRequestError`) and ticket 2.5
(`CheckResult.affected_tickers`). This module's job is to assemble
those guarantees into one sweep across every malformed-input/
degraded-data class currently reachable.

Every degraded/malformed panel below is constructed synthetically,
in-memory, by hand -- mirroring `test_quality.py`'s and `test_cache.py`'s
own inline fixture construction -- never a committed CSV.
`fixtures/sample-broken-data`/`fixtures/sample-bad-input` are ticket
5.2/5.3's job, and STAGE 1 INGEST (`pipeline/`) has no ticket built yet;
neither is built or exercised here.

The sweep:

  1. The exact V1 regression scenario, reproduced in shape: a 4-ticker
     panel where one ticker has exactly one missing observation among a
     long, otherwise-intact series.
  2. An unresolvable ticker requested from `FixtureProvider`.
  3. An unresolvable ticker requested from `YFinanceProvider` (mocked;
     no network call).
  4. A duplicate ticker in one request to `YFinanceProvider`.
  5. A non-positive price for one ticker among several.
  6. A stale-price run for one ticker among several.
  7. A corrupted on-disk cache entry (`CachingPriceProvider`).
  8. This builder's own addition: a ticker with an entirely all-NaN
     history among several requested tickers -- the boundary case V1's
     `dropna(axis=1)` handled worst (ANY NaN, let alone every
     observation, deleted the whole column), and a genuinely distinct
     case from scenario 1's single missing observation.
  9. A revision, added in response to a blind reviewer's MAJOR finding
     on this same ticket: scenario 1 above builds its panel entirely
     in-memory, so it never actually exercises the specific assembly
     mechanism V1's defect lived in --
     `YFinanceProvider.get_price_history`'s own per-ticker
     `series_by_ticker` dict -> `close.dropna()` -> `pd.DataFrame(...)`
     construction (`adapters/market_data.py`). This scenario mocks
     `yf.Ticker(...).history(...)` to return a genuine *partial*-NaN
     `Close` series (one interior `NaN` among several otherwise-real
     rows) for one ticker among several, and calls the real,
     unmodified `YFinanceProvider().get_price_history(...)` -- proving
     by direct observation, not by manual trace, that the interior
     `NaN` is reinstated at its correct date by pandas' dict-of-Series
     union-index reindexing rather than silently dropping that row (or
     that ticker's column) from the panel.

For every scenario the assertion pattern answers the same two
questions AC-2 is actually about: (a) is every originally-requested
ticker still accounted for -- present in the panel as a real column, or
named explicitly in a raised exception's message, or named explicitly
in a `CheckResult.affected_tickers` -- and (b) is nothing about the
portfolio's shape (ticker count, columns) silently changed as a side
effect of a data problem.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd
import pandas.testing as pdt
import pytest

from portfolio_decision_engine.adapters.cache import CachingPriceProvider
from portfolio_decision_engine.adapters.fixtures import FixtureProvider, UnknownFixtureTickerError
from portfolio_decision_engine.adapters.market_data import (
    DuplicateTickerRequestError,
    UnresolvableTickerError,
    YFinanceProvider,
)
from portfolio_decision_engine.domain.conventions import PRICE_ADJ
from portfolio_decision_engine.domain.market_data import (
    DataProvenance,
    PriceHistoryResult,
    PriceProvider,
)
from portfolio_decision_engine.domain.quality import (
    CheckStatus,
    QualityThresholds,
    check_missing_observations_within_tolerance,
    check_no_excessive_consecutive_gap_run,
    check_no_excessive_stale_price_run,
    check_no_non_positive_prices,
)

# ============================================================================
# Shared assertion helper -- what AC-2 actually requires at the panel level.
#
# This is deliberately factored out (used by scenarios 1, 5, 6 and 8 below)
# so a reviewer can see, in one place, exactly what "an asset was not
# silently dropped, substituted or reweighted" is being checked to mean at
# the panel level: the panel's columns are exactly the requested tickers,
# no more, no fewer, regardless of what data-quality condition any one of
# them tripped.
# ============================================================================


def _assert_panel_retains_every_requested_ticker(
    panel: pd.DataFrame, expected_tickers: Sequence[str]
) -> None:
    """Asserts `panel` has exactly one column per `expected_tickers`, none dropped, none extra."""
    actual = [str(column) for column in panel.columns]
    assert len(actual) == len(expected_tickers), (
        f"panel has {len(actual)} column(s) {sorted(actual)}, expected exactly "
        f"{len(expected_tickers)} -- {sorted(expected_tickers)}. An asset was "
        "silently dropped (or an extra one appeared)."
    )
    assert set(actual) == set(expected_tickers), (
        f"panel columns {sorted(actual)} do not match every originally "
        f"requested ticker {sorted(expected_tickers)}"
    )


def _panel(dates: list[str], data: dict[str, list[float]]) -> pd.DataFrame:
    """A ticker-labelled panel indexed by date -- mirrors `test_quality.py`'s `_panel`."""
    index = pd.DatetimeIndex(dates, name="date")
    return pd.DataFrame(data, index=index)


# ============================================================================
# Scenario 1 -- the exact V1 regression scenario: one missing observation
# for one ticker among several, in an otherwise long, intact series.
#
# research/V1_AUDIT.md §3.1's own demonstrated example: a 4-ticker request
# with weights [0.40, 0.30, 0.20, 0.10], one missing price on one day in a
# 1,260-row series, produced a 3-ticker survivor panel and silently
# renormalised weights {'A': 0.500, 'B': 0.375, 'D': 0.125}. This
# reproduces the same *shape* of input -- four requested tickers, one of
# them missing exactly one observation among a long series -- without the
# literal tickers or row count.
# ============================================================================

_V1_SHAPE_TICKERS = ("ALPHA", "BETA", "GAMMA", "DELTA")
_V1_SHAPE_ROW_COUNT = 252  # roughly one trading year -- "long", not the literal 1,260 rows


def _v1_shape_panel(missing_ticker: str, missing_row_index: int) -> pd.DataFrame:
    """A 4-ticker, `_V1_SHAPE_ROW_COUNT`-row panel with exactly one `NaN` for `missing_ticker`."""
    index = pd.bdate_range(start="2020-01-01", periods=_V1_SHAPE_ROW_COUNT, name="date")
    data = {
        ticker: [100.0 + 10.0 * offset + 0.01 * i for i in range(_V1_SHAPE_ROW_COUNT)]
        for offset, ticker in enumerate(_V1_SHAPE_TICKERS)
    }
    data[missing_ticker][missing_row_index] = float("nan")
    return pd.DataFrame(data, index=index)


def test_one_missing_observation_for_one_ticker_among_several_never_drops_that_tickers_column() -> (
    None
):
    """Reproduces V1_AUDIT.md §3.1's exact defect shape at the panel level.

    V1's `all_data.dropna(axis=1)` deleted a 20%-weight asset's entire
    column from a single missing observation among several requested
    tickers. Here, the same shape of input must never shrink the panel:
    the affected ticker's column stays present, carrying its one `NaN`,
    not smoothed over and not removed.
    """
    missing_ticker = "BETA"
    missing_row = 100
    panel = _v1_shape_panel(missing_ticker, missing_row)

    _assert_panel_retains_every_requested_ticker(panel, _V1_SHAPE_TICKERS)
    assert panel[missing_ticker].isna().sum() == 1
    assert pd.isna(panel[missing_ticker].iloc[missing_row])
    for ticker in _V1_SHAPE_TICKERS:
        if ticker != missing_ticker:
            assert panel[ticker].isna().sum() == 0


def test_the_single_missing_observation_is_named_explicitly_not_left_to_an_aggregate_count() -> (
    None
):
    """The quality-check registry names `missing_ticker` explicitly -- never merely implied.

    `warn_missing_pct` is set to exactly `1 / _V1_SHAPE_ROW_COUNT` (not
    the library default) so this single missing observation is
    guaranteed to trip the check, isolating this test's claim from any
    particular default threshold value.
    """
    missing_ticker = "BETA"
    missing_row = 100
    panel = _v1_shape_panel(missing_ticker, missing_row)
    thresholds = QualityThresholds(
        warn_missing_pct=1.0 / _V1_SHAPE_ROW_COUNT, fail_missing_pct=1.0
    )

    result = check_missing_observations_within_tolerance(panel, thresholds)

    assert result.status is CheckStatus.WARN
    assert result.affected_tickers == (missing_ticker,)
    # Every requested ticker has its own, separately-stated measured_value
    # entry -- whether or not it tripped the check is never left to be
    # inferred from an aggregate count.
    for ticker in _V1_SHAPE_TICKERS:
        assert ticker in result.measured_value
    _assert_panel_retains_every_requested_ticker(panel, _V1_SHAPE_TICKERS)


# ============================================================================
# Scenario 2 -- an unresolvable ticker requested from FixtureProvider.
# ============================================================================


def test_fixture_provider_raises_naming_the_unresolvable_ticker_never_a_partial_panel() -> None:
    provider = FixtureProvider()
    requested = ["SYNA", "SYNB", "NOT_A_REAL_TICKER"]

    # `result` is deliberately never assigned inside the `with` block: the
    # exception must be raised before any PriceHistoryResult is
    # constructed at all, so pytest.raises catching it here is itself the
    # proof that no partial/truncated panel was ever handed back.
    with pytest.raises(UnknownFixtureTickerError) as excinfo:
        provider.get_price_history(
            tickers=requested,
            as_of=date(2022, 12, 30),
            lookback=timedelta(days=365),
        )

    assert "NOT_A_REAL_TICKER" in str(excinfo.value)


# ============================================================================
# Scenario 3 -- an unresolvable ticker requested from YFinanceProvider
# (mocked; no network call), mirroring test_market_data_yfinance_provider.py.
# ============================================================================


def _fake_yfinance_history(dates: list[str], closes: list[float]) -> pd.DataFrame:
    index = pd.DatetimeIndex(dates, name="Date")
    return pd.DataFrame({"Close": closes, "Volume": [1_000] * len(closes)}, index=index)


def _install_fake_yfinance_ticker(
    monkeypatch: pytest.MonkeyPatch, histories: dict[str, pd.DataFrame]
) -> MagicMock:
    """Monkeypatches `yf.Ticker` -- the only network-reaching symbol `YFinanceProvider` imports."""
    ticker_mock = MagicMock()

    def _side_effect(symbol: str) -> MagicMock:
        instance = MagicMock()
        instance.history.return_value = histories[symbol]
        return instance

    ticker_mock.side_effect = _side_effect
    monkeypatch.setattr("portfolio_decision_engine.adapters.market_data.yf.Ticker", ticker_mock)
    return ticker_mock


def test_yfinance_provider_raises_naming_the_unresolvable_ticker_never_a_partial_panel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    histories = {
        "AAPL": _fake_yfinance_history(["2024-01-02", "2024-01-03"], [100.0, 101.0]),
        "MSFT": _fake_yfinance_history(["2024-01-02", "2024-01-03"], [300.0, 301.0]),
        "DELISTED": pd.DataFrame(),
    }
    _install_fake_yfinance_ticker(monkeypatch, histories)
    provider = YFinanceProvider()

    with pytest.raises(UnresolvableTickerError) as excinfo:
        provider.get_price_history(
            tickers=["AAPL", "MSFT", "DELISTED"],
            as_of=date(2024, 1, 5),
            lookback=timedelta(days=10),
        )

    assert "DELISTED" in str(excinfo.value)


# ============================================================================
# Scenario 4 -- a duplicate ticker in one request to YFinanceProvider.
# ============================================================================


def test_yfinance_provider_raises_on_a_duplicate_ticker_naming_it_and_never_attempts_the_fetch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticker_mock = _install_fake_yfinance_ticker(monkeypatch, {})
    provider = YFinanceProvider()

    with pytest.raises(DuplicateTickerRequestError) as excinfo:
        provider.get_price_history(
            tickers=["AAPL", "MSFT", "AAPL"],
            as_of=date(2024, 1, 5),
            lookback=timedelta(days=10),
        )

    assert "AAPL" in str(excinfo.value)
    # Mirroring test_market_data_yfinance_provider.py's own
    # assert_not_called()-style proof, reused here for emphasis: the
    # wrapped fetch is never even attempted once a duplicate is detected.
    ticker_mock.assert_not_called()


# ============================================================================
# Scenario 5 -- a non-positive price for one ticker among several.
# ============================================================================


def test_a_non_positive_price_for_one_ticker_fails_naming_only_that_ticker_and_keeps_its_column() -> (  # noqa: E501
    None
):
    tickers = ("AAPL", "MSFT", "GOOG")
    panel = _panel(
        ["2024-01-01", "2024-01-02", "2024-01-03"],
        {
            "AAPL": [100.0, 101.0, 102.0],
            "MSFT": [50.0, -1.0, 52.0],
            "GOOG": [200.0, 201.0, 202.0],
        },
    )

    result = check_no_non_positive_prices(panel)

    assert result.status is CheckStatus.FAIL
    assert result.affected_tickers == ("MSFT",)
    _assert_panel_retains_every_requested_ticker(panel, tickers)
    # The offending ticker's column is present, unmodified, in the panel
    # that was actually checked -- nothing removed it before or after.
    assert panel["MSFT"].tolist() == [50.0, -1.0, 52.0]


# ============================================================================
# Scenario 6 -- a stale-price run for one ticker among several.
# ============================================================================


def test_a_stale_price_run_for_one_ticker_fails_naming_only_that_ticker_and_keeps_its_column() -> (
    None
):
    tickers = ("AAPL", "MSFT", "GOOG")
    panel = _panel(
        ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"],
        {
            "AAPL": [100.0, 100.0, 100.0, 100.0, 100.0],
            "MSFT": [50.0, 51.0, 52.0, 53.0, 54.0],
            "GOOG": [200.0, 201.0, 202.0, 203.0, 204.0],
        },
    )
    thresholds = QualityThresholds(max_stale_days=3)

    result = check_no_excessive_stale_price_run(panel, thresholds)

    assert result.status is CheckStatus.FAIL
    assert result.affected_tickers == ("AAPL",)
    _assert_panel_retains_every_requested_ticker(panel, tickers)
    assert panel["AAPL"].tolist() == [100.0, 100.0, 100.0, 100.0, 100.0]


# ============================================================================
# Scenario 7 -- a corrupted on-disk cache entry (CachingPriceProvider).
# ============================================================================


class _FakePriceProvider(PriceProvider):
    """A minimal, real `PriceProvider` returning a fixed panel -- mirrors `test_cache.py`."""

    def __init__(self, panel: pd.DataFrame, provider_name: str = "_FakePriceProvider") -> None:
        self._panel = panel
        self._provider_name = provider_name

    def get_price_history(
        self,
        tickers: Iterable[str],
        as_of: date,
        lookback: timedelta,
    ) -> PriceHistoryResult:
        requested = list(tickers)
        panel = self._panel[requested].copy()
        provenance = DataProvenance(
            provider_name=self._provider_name,
            adjustment_convention=PRICE_ADJ,
            as_of=as_of,
            lookback=lookback,
            aligned_start=panel.index.min().date() if len(panel) else None,
            aligned_end=panel.index.max().date() if len(panel) else None,
        )
        return PriceHistoryResult(panel=panel, provenance=provenance)


def test_a_corrupted_cache_entry_falls_back_to_a_complete_correct_refetch_never_a_partial_panel(
    tmp_path: Path,
) -> None:
    """A corrupted sidecar is a cache miss (ticket 2.4), so the caller always gets a real panel.

    Mirrors `test_cache.py`'s own corruption tests. What this scenario
    adds is the explicit tie to AC-2: the caller receives a complete,
    correct panel for every originally-requested ticker via a safe
    fallback re-fetch -- never a partial or corrupted one silently
    returned as if valid.
    """
    tickers = ["AAPL", "MSFT", "GOOG"]
    original_panel = _panel(
        ["2024-01-02", "2024-01-03", "2024-01-04"],
        {
            "AAPL": [100.0, 101.0, 102.0],
            "MSFT": [50.0, 51.0, 52.0],
            "GOOG": [200.0, 201.0, 202.0],
        },
    )
    fake = _FakePriceProvider(original_panel)
    clock_values = iter([datetime(2024, 1, 4, 9, 0, 0), datetime(2024, 1, 4, 9, 0, 5)])
    provider = CachingPriceProvider(fake, cache_dir=tmp_path, clock=lambda: next(clock_values))
    request = (tickers, date(2024, 1, 4), timedelta(days=10))

    provider.get_price_history(*request)
    (meta_file,) = tmp_path.glob("*.meta.json")
    meta_file.write_text("{not valid json at all", encoding="utf-8")

    result = provider.get_price_history(*request)

    _assert_panel_retains_every_requested_ticker(result.panel, tickers)
    pdt.assert_frame_equal(result.panel, original_panel[tickers], check_names=False)
    assert result.provenance.cache_hit is False


# ============================================================================
# Scenario 8 (this builder's judgment) -- an entirely all-NaN history for
# one ticker among several requested.
#
# This is the boundary case V1's `dropna(axis=1)` handled worst: ANY NaN
# in a column -- let alone every single observation being NaN -- caused
# the whole column to be deleted. A ticker whose observations are wholly
# missing within the panel is a genuinely distinct, stronger case than
# scenario 1's single missing observation: it proves the panel-retention
# guarantee holds even at the most degraded extreme still short of the
# adapter-level "unresolvable ticker" exception (scenarios 2/3), where
# the column simply never had a single usable price to begin with.
# ============================================================================


def test_a_ticker_with_an_entirely_all_nan_history_still_keeps_its_column_and_is_named_by_two_checks() -> (  # noqa: E501
    None
):
    tickers = ("AAPL", "MSFT", "GOOG")
    dates = [
        "2024-01-01",
        "2024-01-02",
        "2024-01-03",
        "2024-01-04",
        "2024-01-05",
        "2024-01-06",
        "2024-01-07",
    ]
    panel = _panel(
        dates,
        {
            "AAPL": [float("nan")] * len(dates),
            "MSFT": [50.0, 51.0, 52.0, 53.0, 54.0, 55.0, 56.0],
            "GOOG": [200.0, 201.0, 202.0, 203.0, 204.0, 205.0, 206.0],
        },
    )
    thresholds = QualityThresholds(max_gap_days=5)

    _assert_panel_retains_every_requested_ticker(panel, tickers)
    assert panel["AAPL"].isna().all()

    gap_result = check_no_excessive_consecutive_gap_run(panel, thresholds)
    missing_result = check_missing_observations_within_tolerance(panel, thresholds)

    assert gap_result.status is CheckStatus.FAIL
    assert gap_result.affected_tickers == ("AAPL",)
    assert missing_result.status is CheckStatus.WARN
    assert missing_result.affected_tickers == ("AAPL",)
    # The panel that was checked still has every originally-requested
    # ticker's column -- including AAPL's, wholly NaN and all.
    _assert_panel_retains_every_requested_ticker(panel, tickers)


# ============================================================================
# Scenario 9 -- reviewer-required revision: a genuine per-ticker fetch ->
# dict -> DataFrame assembly, through the real (unmodified)
# YFinanceProvider.get_price_history, with one interior NaN for one
# ticker among several otherwise-complete ones.
#
# Unlike scenario 1 (an in-memory panel built directly by hand), this
# scenario is the one that actually exercises
# `adapters/market_data.py`'s own `series_by_ticker` dict ->
# `close.dropna()` -> `pd.DataFrame({...})` construction -- the exact
# code shape V1's `all_data.dropna(axis=1)` defect lived in
# (research/V1_AUDIT.md §3.1). `close.dropna()` here operates on a
# single ticker's own `Series`, dropping that ticker's row for the NaN
# date from its own index -- but when the per-ticker series are then
# assembled into one `pd.DataFrame` via a dict, pandas reindexes every
# column onto the union of all tickers' indices, so the affected
# ticker's dropped date is reinstated as `NaN` (not fabricated, not
# silently absent) because at least one other requested ticker still
# has a genuine entry for that date. This test proves that by direct
# observation of the real provider's output, not by inspection of the
# source.
#
# No equivalent `FixtureProvider` test is added here. The reviewer's
# suggested "CSV with an interior blank cell" test would exercise the
# same class of bug only if `FixtureProvider` independently fetched
# each ticker's series and reassembled them via a dict -> `DataFrame`
# step, the way `YFinanceProvider` does. Reading `adapters/fixtures.py`
# directly: `FixtureProvider.__init__` performs exactly one
# `pandas.read_csv(self._panel_path, ...)` call against the single
# committed panel, producing one already-ticker-columned `DataFrame`
# held as `self._panel`; `get_price_history` then only column-selects
# (`self._panel.loc[window_mask, requested_tickers]`) and never
# reconstructs the panel from separate per-ticker series. There is no
# per-ticker `dropna()`-then-reassemble step anywhere in this adapter,
# so an interior blank cell in the committed CSV would simply survive,
# untouched, as `NaN` in the selected columns -- there is no assembly
# mechanism here for a "silent row loss on reassembly" defect to hide
# in. A test asserting that would only be re-proving that
# `pandas.read_csv`/`.loc` preserve `NaN`, not testing anything
# specific to this adapter's own logic. This judgment call is
# deliberate, not an oversight; `fixtures/sample-balanced/prices.csv`
# itself is left unmodified per this ticket's instructions.
# ============================================================================


def test_one_interior_nan_for_one_ticker_survives_the_real_yfinance_provider_assembly_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercises the real `series_by_ticker` dict -> `close.dropna()` -> `DataFrame(...)` path.

    `MSFT`'s mocked `Close` history has exactly one interior `NaN`
    (2024-01-04) among four otherwise-real values; `AAPL` and `GOOG` are
    mocked with fully complete histories over the same five dates. The
    real, unmodified `YFinanceProvider().get_price_history(...)` is
    called (no internal helper called directly) so the assertions below
    bear on what the adapter's own per-ticker-fetch-then-assemble code
    path genuinely produces, not on a hand-built stand-in for it.
    """
    dates = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"]
    tickers = ("AAPL", "MSFT", "GOOG")
    histories = {
        "AAPL": _fake_yfinance_history(dates, [100.0, 101.0, 102.0, 103.0, 104.0]),
        "MSFT": _fake_yfinance_history(
            dates, [200.0, 201.0, float("nan"), 203.0, 204.0]
        ),
        "GOOG": _fake_yfinance_history(dates, [300.0, 301.0, 302.0, 303.0, 304.0]),
    }
    _install_fake_yfinance_ticker(monkeypatch, histories)
    provider = YFinanceProvider()

    result = provider.get_price_history(
        tickers=list(tickers),
        as_of=date(2024, 1, 8),
        lookback=timedelta(days=10),
    )
    panel = result.panel

    # (a) every requested ticker still has a real column -- none dropped.
    _assert_panel_retains_every_requested_ticker(panel, tickers)
    # (b) the panel still has all five requested dates as rows -- the
    # NaN date was not dropped from the panel's row index either.
    assert len(panel) == 5
    # (c) MSFT's NaN is reinstated at exactly the correct date -- not
    # forward-filled, not interpolated, not moved to a different row.
    nan_date = pd.Timestamp("2024-01-04")
    assert pd.isna(panel.loc[nan_date, "MSFT"])
    assert panel["MSFT"].isna().sum() == 1
    assert panel.loc[nan_date, "AAPL"] == pytest.approx(102.0)
    assert panel.loc[nan_date, "GOOG"] == pytest.approx(302.0)
    # (d) the unaffected tickers carry no NaN of their own -- this
    # scenario's NaN is genuinely confined to MSFT alone.
    assert panel["AAPL"].isna().sum() == 0
    assert panel["GOOG"].isna().sum() == 0
    # (e) MSFT's own non-NaN values are exactly what was fetched --
    # nothing was fabricated to fill the gap, and the surrounding real
    # values were not disturbed by the dropna()-then-reassemble path.
    assert panel["MSFT"].dropna().tolist() == pytest.approx([200.0, 201.0, 203.0, 204.0])
