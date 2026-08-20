"""Tests for BUILD_BACKLOG.md ticket 2.4 -- `adapters/cache.py` `CachingPriceProvider`.

Acceptance criterion (verbatim): "A cache older than `cache_max_age`
produces a `WARN`, never silent reuse." Per this ticket's own scope
note (BUILD_BACKLOG.md ticket 2.4 brief), the actual
`cache_max_age`-vs-threshold gate that turns staleness into an explicit
`WARN` status belongs to a future STAGE 2 VALIDATE gating ticket
(2.5+) -- `pipeline/` remains untouched. For *this* ticket, "never
silent reuse" is interpreted and tested as: a cache hit is never
indistinguishable from a fresh fetch, and its staleness is always
truthfully, faithfully computed and reported via
`DataProvenance.cache_hit` / `.cache_age` / `.retrieval_timestamp`, so
that a future gate can act on it. These tests prove:

1. `CachingPriceProvider` genuinely `isinstance`s as `PriceProvider`.
2. A cache miss calls the wrapped provider exactly once and persists a
   two-file on-disk entry (`<key>.panel.csv` + `<key>.meta.json`) under
   the injected `cache_dir`.
3. A cache miss returns `cache_hit=False`, `cache_age=timedelta(0)`,
   and a `retrieval_timestamp` equal to the injected clock's reading at
   fetch time.
4. An immediately-following, identical request is a cache hit: the
   wrapped provider is **not called a second time** (asserted on a
   `MagicMock(wraps=...)` spy, mirroring ticket 2.3's
   `assert_not_called()`-style verification), `cache_hit=True`, and
   `cache_age` is genuinely computed as `clock() - retrieval_timestamp`
   (not zero, not fabricated) from an injected clock advanced between
   the two calls.
5. The cached panel's actual values match what the wrapped provider
   originally returned -- no corruption in the on-disk round-trip.
6. The acceptance criterion's own scenario: a cache entry stamped old
   enough that its age exceeds a chosen threshold is loaded, and
   `DataProvenance.cache_age` truthfully reflects that staleness
   (`cache_age > threshold`), available for a future gate to act on.
7. Requesting the same tickers in a different order is a cache miss,
   not a hit -- proving the documented "cache key does not sort
   tickers" design decision.
8. A corrupted cache sidecar (unparsable JSON) is treated as a miss,
   not silently reused and not a crash: the wrapped provider is called
   again and a fresh, valid entry is written.

Tests never touch the real on-disk cache location
(`adapters.cache.DEFAULT_CACHE_DIR`) -- every `CachingPriceProvider`
constructed here is given an explicit `cache_dir=tmp_path` (or a
subdirectory of it), per pytest's per-test temp directory fixture, so
no test run leaks state into another or into the repository.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd
import pandas.testing as pdt

from portfolio_decision_engine.adapters.cache import CachingPriceProvider
from portfolio_decision_engine.domain.conventions import PRICE_ADJ
from portfolio_decision_engine.domain.market_data import (
    DataProvenance,
    PriceHistoryResult,
    PriceProvider,
)


class _FakePriceProvider(PriceProvider):
    """A minimal, real `PriceProvider` returning a fixed panel, for wrapping in cache tests.

    Not a `MagicMock` itself -- tests wrap an *instance* of this in
    `MagicMock(wraps=...)` so `get_price_history` genuinely executes
    (producing a real panel + provenance) while call counts and
    arguments remain inspectable, exactly mirroring ticket 2.3's own
    spy pattern (`_install_fake_ticker`'s `MagicMock` there).
    """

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


def _request(
    tickers: list[str], as_of: date, lookback: timedelta
) -> tuple[list[str], date, timedelta]:
    """A typed, reusable `(tickers, as_of, lookback)` request tuple for `get_price_history(*_)`."""
    return tickers, as_of, lookback


def _sample_panel() -> pd.DataFrame:
    index = pd.DatetimeIndex(["2024-01-02", "2024-01-03", "2024-01-04"], name="date")
    return pd.DataFrame(
        {"AAPL": [100.0, 101.5, 102.25], "MSFT": [300.0, 301.25, 299.75]}, index=index
    )


def _spy_provider(panel: pd.DataFrame | None = None) -> MagicMock:
    """A `MagicMock` wrapping a real `_FakePriceProvider`, so calls are counted and delegated."""
    fake = _FakePriceProvider(panel if panel is not None else _sample_panel())
    return MagicMock(wraps=fake)


def _fixed_clock(instants: list[datetime]) -> tuple[MagicMock, list[datetime]]:
    """A clock callable that returns successive values from `instants` on each call."""
    remaining = list(instants)
    clock = MagicMock(side_effect=lambda: remaining.pop(0))
    return clock, instants


# --- 1. Genuine PriceProvider ------------------------------------------------


def test_caching_price_provider_is_a_genuine_price_provider(tmp_path: Path) -> None:
    provider = CachingPriceProvider(_spy_provider(), cache_dir=tmp_path)

    assert isinstance(provider, PriceProvider)


# --- 2. Cache miss: fetches from wrapped provider, persists two files -------


def test_a_cache_miss_calls_the_wrapped_provider_exactly_once(tmp_path: Path) -> None:
    spy = _spy_provider()
    provider = CachingPriceProvider(spy, cache_dir=tmp_path)

    provider.get_price_history(
        ["AAPL", "MSFT"], as_of=date(2024, 1, 4), lookback=timedelta(days=10)
    )

    spy.get_price_history.assert_called_once()


def test_a_cache_miss_persists_a_panel_csv_and_a_meta_json_under_cache_dir(
    tmp_path: Path,
) -> None:
    provider = CachingPriceProvider(_spy_provider(), cache_dir=tmp_path)

    provider.get_price_history(
        ["AAPL", "MSFT"], as_of=date(2024, 1, 4), lookback=timedelta(days=10)
    )

    entries = sorted(tmp_path.iterdir())
    suffixes = sorted(p.name.split(".", 1)[1] for p in entries)
    assert suffixes == ["meta.json", "panel.csv"]


# --- 3. Cache miss provenance: cache_hit=False, cache_age=timedelta(0) ------


def test_a_cache_miss_returns_cache_hit_false_and_zero_cache_age(tmp_path: Path) -> None:
    stamp = datetime(2024, 1, 4, 12, 0, 0)
    clock, _ = _fixed_clock([stamp])
    provider = CachingPriceProvider(_spy_provider(), cache_dir=tmp_path, clock=clock)

    result = provider.get_price_history(
        ["AAPL", "MSFT"], as_of=date(2024, 1, 4), lookback=timedelta(days=10)
    )

    assert result.provenance.cache_hit is False
    assert result.provenance.cache_age == timedelta(0)
    assert result.provenance.retrieval_timestamp == stamp


# --- 4. A second identical request is a cache hit; wrapped provider not called again ---


def test_a_second_identical_request_is_a_cache_hit_and_does_not_call_wrapped_provider_again(
    tmp_path: Path,
) -> None:
    fetch_time = datetime(2024, 1, 4, 9, 0, 0)
    read_time = datetime(2024, 1, 4, 9, 30, 0)
    clock, _ = _fixed_clock([fetch_time, read_time])
    spy = _spy_provider()
    provider = CachingPriceProvider(spy, cache_dir=tmp_path, clock=clock)
    request = _request(["AAPL", "MSFT"], date(2024, 1, 4), timedelta(days=10))

    first = provider.get_price_history(*request)
    second = provider.get_price_history(*request)

    spy.get_price_history.assert_called_once()
    assert first.provenance.cache_hit is False
    assert second.provenance.cache_hit is True
    assert second.provenance.retrieval_timestamp == fetch_time
    assert second.provenance.cache_age == read_time - fetch_time
    assert second.provenance.cache_age == timedelta(minutes=30)


# --- 5. Round-trip fidelity: cached values match the original fetch ---------


def test_the_cached_panels_values_match_the_wrapped_providers_original_values(
    tmp_path: Path,
) -> None:
    panel = _sample_panel()
    spy = _spy_provider(panel)
    clock, _ = _fixed_clock([datetime(2024, 1, 4, 9, 0, 0), datetime(2024, 1, 4, 9, 0, 1)])
    provider = CachingPriceProvider(spy, cache_dir=tmp_path, clock=clock)
    request = _request(["AAPL", "MSFT"], date(2024, 1, 4), timedelta(days=10))

    first = provider.get_price_history(*request)
    second = provider.get_price_history(*request)

    expected = panel[["AAPL", "MSFT"]]
    pdt.assert_frame_equal(first.panel, expected, check_names=False)
    pdt.assert_frame_equal(second.panel, expected, check_names=False)


# --- 6. Acceptance criterion's own scenario: truthful staleness reporting ---


def test_cache_age_of_an_old_entry_truthfully_exceeds_a_chosen_staleness_threshold(
    tmp_path: Path,
) -> None:
    """Mirrors the acceptance criterion's scenario: a cache older than a threshold.

    The actual `cache_max_age`-vs-threshold WARN gate is STAGE 2's own
    future ticket (2.5+, see this module's docstring); what this ticket
    owns and this test proves is that `cache_age` is computed and
    reported *truthfully* enough for that future gate to correctly
    decide staleness.
    """
    fetch_time = datetime(2024, 1, 1, 0, 0, 0)
    read_time = datetime(2024, 1, 10, 0, 0, 0)  # nine days later
    # a threshold this test picks, standing in for a future cache_max_age
    chosen_threshold = timedelta(days=7)
    clock, _ = _fixed_clock([fetch_time, read_time])
    provider = CachingPriceProvider(_spy_provider(), cache_dir=tmp_path, clock=clock)
    request = _request(["AAPL", "MSFT"], date(2024, 1, 1), timedelta(days=10))

    provider.get_price_history(*request)
    result = provider.get_price_history(*request)

    assert result.provenance.cache_hit is True
    assert result.provenance.cache_age == timedelta(days=9)
    assert result.provenance.cache_age > chosen_threshold


# --- 7. Ticker order participates in the cache key --------------------------


def test_requesting_the_same_tickers_in_a_different_order_is_a_cache_miss(
    tmp_path: Path,
) -> None:
    spy = _spy_provider()
    clock, _ = _fixed_clock(
        [datetime(2024, 1, 4, 9, 0, 0), datetime(2024, 1, 4, 9, 0, 1)]
    )
    provider = CachingPriceProvider(spy, cache_dir=tmp_path, clock=clock)

    provider.get_price_history(
        ["AAPL", "MSFT"], as_of=date(2024, 1, 4), lookback=timedelta(days=10)
    )
    provider.get_price_history(
        ["MSFT", "AAPL"], as_of=date(2024, 1, 4), lookback=timedelta(days=10)
    )

    assert spy.get_price_history.call_count == 2


# --- 8. A corrupted cache entry is a miss, never silently reused ------------


def test_a_corrupted_meta_json_is_treated_as_a_miss_and_the_wrapped_provider_is_called_again(
    tmp_path: Path,
) -> None:
    spy = _spy_provider()
    clock, _ = _fixed_clock(
        [datetime(2024, 1, 4, 9, 0, 0), datetime(2024, 1, 4, 9, 0, 5)]
    )
    provider = CachingPriceProvider(spy, cache_dir=tmp_path, clock=clock)
    request = _request(["AAPL", "MSFT"], date(2024, 1, 4), timedelta(days=10))

    provider.get_price_history(*request)
    (meta_file,) = tmp_path.glob("*.meta.json")
    meta_file.write_text("{not valid json", encoding="utf-8")

    result = provider.get_price_history(*request)

    assert spy.get_price_history.call_count == 2
    assert result.provenance.cache_hit is False
    assert result.provenance.cache_age == timedelta(0)


def test_a_meta_json_whose_stored_tickers_do_not_match_the_request_is_treated_as_a_miss(
    tmp_path: Path,
) -> None:
    """Defends against a SHA-256 collision: a mismatched sidecar is never trusted."""
    spy = _spy_provider()
    clock, _ = _fixed_clock(
        [datetime(2024, 1, 4, 9, 0, 0), datetime(2024, 1, 4, 9, 0, 5)]
    )
    provider = CachingPriceProvider(spy, cache_dir=tmp_path, clock=clock)
    request = _request(["AAPL", "MSFT"], date(2024, 1, 4), timedelta(days=10))

    provider.get_price_history(*request)
    (meta_file,) = tmp_path.glob("*.meta.json")
    raw_meta = json.loads(meta_file.read_text(encoding="utf-8"))
    raw_meta["tickers"] = ["SOMETHING", "ELSE"]
    meta_file.write_text(json.dumps(raw_meta), encoding="utf-8")

    result = provider.get_price_history(*request)

    assert spy.get_price_history.call_count == 2
    assert result.provenance.cache_hit is False


def test_a_panel_csv_whose_columns_do_not_match_the_request_is_treated_as_a_miss(
    tmp_path: Path,
) -> None:
    """Defends against a collision even when the sidecar's own `tickers` list matches."""
    spy = _spy_provider()
    clock, _ = _fixed_clock(
        [datetime(2024, 1, 4, 9, 0, 0), datetime(2024, 1, 4, 9, 0, 5)]
    )
    provider = CachingPriceProvider(spy, cache_dir=tmp_path, clock=clock)
    request = _request(["AAPL", "MSFT"], date(2024, 1, 4), timedelta(days=10))

    provider.get_price_history(*request)
    (panel_file,) = tmp_path.glob("*.panel.csv")
    original = panel_file.read_text(encoding="utf-8")
    corrupted = original.replace("AAPL,MSFT", "WRONG_A,WRONG_B", 1)
    assert corrupted != original
    panel_file.write_text(corrupted, encoding="utf-8")

    result = provider.get_price_history(*request)

    assert spy.get_price_history.call_count == 2
    assert result.provenance.cache_hit is False
