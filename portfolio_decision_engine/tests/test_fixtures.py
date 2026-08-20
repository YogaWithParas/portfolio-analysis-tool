"""Tests for BUILD_BACKLOG.md ticket 2.2 -- `adapters/fixtures.py` `FixtureProvider`.

Acceptance criterion (verbatim): "Full suite runs with no network
access." These tests prove:

1. `FixtureProvider` genuinely `isinstance`s as `PriceProvider`
   (`domain/market_data.py`, ticket 2.1).
2. Neither `adapters/fixtures.py` nor
   `fixtures/sample-balanced/generate_prices.py` imports any
   network-capable library -- a direct, AST-based structural guarantee
   that nothing in this code path can reach the network (mirroring
   `test_market_data.py`'s equivalent banned-import check for
   `domain/market_data.py`), which is what makes "the entire test suite
   ... run[s] with zero network access" true for every test injected
   with a `FixtureProvider`.
3. `get_price_history` returns a correctly-shaped, ticker-labelled,
   date-filtered panel, with values that genuinely match the committed
   CSV (not recomputed / not fabricated).
4. `as_of`/`lookback` windowing behaves exactly as documented:
   inclusive on both `as_of - lookback` and `as_of`.
5. Requesting an unknown ticker raises `UnknownFixtureTickerError`,
   listing every missing ticker.
6. The committed `prices.csv` is genuinely reproducible from
   `generate_prices.py`'s documented, fixed-seed generative model --
   proving the panel was not hand-edited after generation, and that the
   "deterministic (fixed-seed)" claim in this ticket's brief is real,
   not merely asserted.
"""

from __future__ import annotations

import ast
import importlib.util
import inspect
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pandas.testing as pdt
import pytest

from portfolio_decision_engine.adapters.fixtures import (
    DEFAULT_SAMPLE_BALANCED_PANEL_PATH,
    FixtureProvider,
    UnknownFixtureTickerError,
)
from portfolio_decision_engine.domain.market_data import (
    PriceHistoryResult,
    PriceProvider,
)

FIXTURES_MODULE_PATH = Path(inspect.getfile(FixtureProvider))
GENERATOR_SCRIPT_PATH = (
    Path(__file__).resolve().parent.parent / "fixtures" / "sample-balanced" / "generate_prices.py"
)

ALL_TICKERS = (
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


# --- 1. Genuine PriceProvider ------------------------------------------------


def test_fixture_provider_is_a_genuine_price_provider() -> None:
    """`FixtureProvider()` is a real, instantiable `PriceProvider` subclass."""
    provider = FixtureProvider()

    assert isinstance(provider, PriceProvider)


# --- 2. No network-capable import, anywhere in this code path ---------------


def _imported_top_level_modules(source_path: Path) -> set[str]:
    tree = ast.parse(source_path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            found.add(node.module.split(".")[0])
    return found


@pytest.mark.parametrize(
    "source_path",
    [FIXTURES_MODULE_PATH, GENERATOR_SCRIPT_PATH],
    ids=["adapters/fixtures.py", "fixtures/sample-balanced/generate_prices.py"],
)
def test_module_imports_no_network_capable_library(source_path: Path) -> None:
    """Neither the adapter nor the generator script imports a network-capable library.

    This is what structurally guarantees `FixtureProvider.get_price_history`
    cannot reach the network -- there is no `yfinance`/`requests`/`httpx`/
    `urllib`/`socket`/`http` import anywhere in this code path for it to
    call through.
    """
    banned = frozenset({"yfinance", "requests", "httpx", "aiohttp", "urllib", "socket", "http"})
    found = _imported_top_level_modules(source_path)

    assert found & banned == set()


# --- 3. Shape, tickers, values genuinely match the committed CSV ------------


def test_get_price_history_returns_a_ticker_labelled_datetime_indexed_panel() -> None:
    provider = FixtureProvider()

    result = provider.get_price_history(
        tickers=["SYNA", "SYNI"],
        as_of=date(2022, 12, 30),
        lookback=timedelta(days=3650),
    )

    assert isinstance(result, PriceHistoryResult)
    panel = result.panel
    assert isinstance(panel, pd.DataFrame)
    assert isinstance(panel.index, pd.DatetimeIndex)
    assert list(panel.columns) == ["SYNA", "SYNI"]
    assert len(panel) > 700  # roughly three years of business days


def test_get_price_history_preserves_the_caller_supplied_ticker_order_not_sorted() -> None:
    """Columns come back in the order `tickers` was given, mirroring the port's stub example."""
    provider = FixtureProvider()

    panel = provider.get_price_history(
        tickers=["SYNI", "SYNA"],
        as_of=date(2020, 1, 2),
        lookback=timedelta(0),
    ).panel

    assert list(panel.columns) == ["SYNI", "SYNA"]


def test_get_price_history_values_match_the_committed_csv_exactly_for_the_first_observation() -> (
    None
):
    """First row equals the generator's documented `START_PRICE` constants -- an
    independently-stated reference value, not derived from reading the
    implementation back at itself.
    """
    provider = FixtureProvider()

    panel = provider.get_price_history(
        tickers=["SYNA", "SYNI"],
        as_of=date(2020, 1, 2),
        lookback=timedelta(0),
    ).panel

    assert len(panel) == 1
    assert panel.iloc[0]["SYNA"] == pytest.approx(100.0)
    assert panel.iloc[0]["SYNI"] == pytest.approx(220.0)


def test_get_price_history_values_match_a_direct_pandas_read_of_the_committed_csv() -> None:
    """Every value returned genuinely comes from the committed CSV, not recomputed."""
    raw = pd.read_csv(
        DEFAULT_SAMPLE_BALANCED_PANEL_PATH, index_col="date", parse_dates=["date"]
    ).sort_index()
    provider = FixtureProvider()

    panel = provider.get_price_history(
        tickers=list(ALL_TICKERS),
        as_of=date(2022, 12, 30),
        lookback=timedelta(days=10000),
    ).panel

    pdt.assert_frame_equal(panel, raw[list(ALL_TICKERS)], check_exact=True)


# --- 4. as_of / lookback windowing, inclusive both ends ---------------------


def test_get_price_history_window_is_inclusive_of_both_as_of_and_as_of_minus_lookback() -> None:
    """Requesting [2020-01-03, 2020-01-10] returns exactly the six business days in that span."""
    provider = FixtureProvider()

    panel = provider.get_price_history(
        tickers=["SYNA"],
        as_of=date(2020, 1, 10),
        lookback=timedelta(days=7),
    ).panel

    expected_dates = pd.to_datetime(
        ["2020-01-03", "2020-01-06", "2020-01-07", "2020-01-08", "2020-01-09", "2020-01-10"]
    )
    assert list(panel.index) == list(expected_dates)


def test_get_price_history_returns_empty_panel_for_a_window_before_the_committed_data() -> None:
    """An `as_of` before the panel's own earliest date yields an empty (not fabricated) panel."""
    provider = FixtureProvider()

    panel = provider.get_price_history(
        tickers=["SYNA"],
        as_of=date(2019, 1, 1),
        lookback=timedelta(days=1),
    ).panel

    assert len(panel) == 0
    assert list(panel.columns) == ["SYNA"]


# --- 5. Unknown ticker: explicit, listed, not silent -------------------------


def test_get_price_history_raises_for_an_unknown_ticker_listing_it_explicitly() -> None:
    provider = FixtureProvider()

    with pytest.raises(UnknownFixtureTickerError) as excinfo:
        provider.get_price_history(
            tickers=["SYNA", "NOT_A_REAL_TICKER"],
            as_of=date(2020, 6, 1),
            lookback=timedelta(days=30),
        )

    assert "NOT_A_REAL_TICKER" in str(excinfo.value)


def test_get_price_history_raises_and_lists_every_unknown_ticker_not_only_the_first() -> None:
    provider = FixtureProvider()

    with pytest.raises(UnknownFixtureTickerError) as excinfo:
        provider.get_price_history(
            tickers=["FAKE_A", "SYNA", "FAKE_B"],
            as_of=date(2020, 6, 1),
            lookback=timedelta(days=30),
        )

    message = str(excinfo.value)
    assert "FAKE_A" in message
    assert "FAKE_B" in message


# --- 6. The committed panel is genuinely reproducible from its generator ----


def test_committed_prices_csv_is_reproducible_from_generate_prices_py() -> None:
    """Re-running the documented, fixed-seed generator reproduces the committed CSV exactly.

    Proves the "deterministic (fixed-seed)" claim in the ticket brief is
    real -- the committed panel is not a one-off, hand-edited file --
    and that it was not silently altered after generation.
    """
    spec = importlib.util.spec_from_file_location("generate_prices", GENERATOR_SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    regenerated = module.generate_panel()
    committed = pd.read_csv(
        DEFAULT_SAMPLE_BALANCED_PANEL_PATH, index_col="date", parse_dates=["date"]
    )

    # `check_freq=False`: `generate_panel()`'s index carries pandas'
    # inferred `BusinessDay` frequency metadata (from `pd.bdate_range`);
    # `pd.read_csv`'s parsed index does not carry that metadata. The
    # underlying dates and values -- what this test actually verifies --
    # are otherwise required to match exactly (`check_exact=True`).
    pdt.assert_frame_equal(regenerated, committed, check_exact=True, check_freq=False)
