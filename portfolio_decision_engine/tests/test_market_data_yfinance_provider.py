"""Tests for BUILD_BACKLOG.md ticket 2.3 -- `adapters/market_data.py` `YFinanceProvider`.

Acceptance criterion (verbatim): "Returns a panel plus a populated
`DataProvenance`." These tests prove:

1. `YFinanceProvider` genuinely `isinstance`s as `PriceProvider`
   (`domain/market_data.py`, ticket 2.1).
2. A successful fetch (`yf.Ticker(...).history(...)` monkeypatched to
   return a small fake `pandas.DataFrame` shaped like yfinance's own
   return) yields a `PriceHistoryResult` with a correctly-shaped
   `.panel` and a correctly-populated `.provenance`.
3. `auto_adjust=True` is genuinely passed to the mocked
   `yf.Ticker(...).history(...)` call -- asserted directly on the
   mock's call arguments, not merely trusted.
4. An unresolvable ticker (empty or all-NaN/no-`Close` mocked history)
   raises `UnresolvableTickerError`, listing every unresolvable ticker
   requested, not only the first.
5. A duplicate ticker in the request raises `DuplicateTickerRequestError`,
   listing the duplicate(s), *before* any fetch is attempted.
6. `adapters/market_data.py` imports `yfinance` (expected here, unlike
   `domain/`) but not `fastapi`/`uvicorn`.

No test in this module makes a real network call: every test that
exercises `get_price_history` monkeypatches
`portfolio_decision_engine.adapters.market_data.yf.Ticker` itself (the
symbol `adapters/market_data.py` imports), per that module's own
docstring on why this is the correct monkeypatch point, and per
TECH_SPEC.md §7 ("All tests run offline ... No network in CI.").
"""

from __future__ import annotations

import ast
import inspect
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd
import pytest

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

MARKET_DATA_MODULE_PATH = Path(inspect.getfile(YFinanceProvider))


def _fake_history(dates: list[str], closes: list[float]) -> pd.DataFrame:
    """Builds a fake `yf.Ticker(...).history(...)` return: a `Close`-columned, date-indexed frame.

    Mirrors yfinance's own real return shape closely enough for this
    module's extraction logic (`raw["Close"]`) to exercise -- a
    `DatetimeIndex` and a `Close` column, plus an unrelated `Volume`
    column, since real yfinance history frames carry several OHLCV
    columns and this adapter must pick out only `Close`.
    """
    index = pd.DatetimeIndex(dates, name="Date")
    return pd.DataFrame({"Close": closes, "Volume": [1_000] * len(closes)}, index=index)


def _install_fake_ticker(
    monkeypatch: pytest.MonkeyPatch, histories: dict[str, pd.DataFrame]
) -> MagicMock:
    """Monkeypatches `yf.Ticker` to a mock returning a fixed history per ticker symbol.

    Returns the `MagicMock` standing in for `yf.Ticker` itself, so tests
    can inspect call arguments and call counts directly.
    """
    ticker_mock = MagicMock()

    def _ticker_side_effect(symbol: str) -> MagicMock:
        instance = MagicMock()
        instance.history.return_value = histories[symbol]
        return instance

    ticker_mock.side_effect = _ticker_side_effect
    monkeypatch.setattr("portfolio_decision_engine.adapters.market_data.yf.Ticker", ticker_mock)
    return ticker_mock


# --- 1. Genuine PriceProvider ------------------------------------------------


def test_yfinance_provider_is_a_genuine_price_provider() -> None:
    """`YFinanceProvider()` is a real, instantiable `PriceProvider` subclass."""
    provider = YFinanceProvider()

    assert isinstance(provider, PriceProvider)


# --- 2. Successful fetch: panel shape + populated provenance ----------------


def test_get_price_history_returns_a_ticker_labelled_panel_from_mocked_yfinance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    histories = {
        "AAPL": _fake_history(["2024-01-02", "2024-01-03", "2024-01-04"], [100.0, 101.0, 102.0]),
        "MSFT": _fake_history(["2024-01-02", "2024-01-03", "2024-01-04"], [300.0, 301.0, 302.0]),
    }
    _install_fake_ticker(monkeypatch, histories)
    provider = YFinanceProvider()

    result = provider.get_price_history(
        tickers=["AAPL", "MSFT"],
        as_of=date(2024, 1, 4),
        lookback=timedelta(days=10),
    )

    assert isinstance(result, PriceHistoryResult)
    panel = result.panel
    assert isinstance(panel, pd.DataFrame)
    assert isinstance(panel.index, pd.DatetimeIndex)
    assert list(panel.columns) == ["AAPL", "MSFT"]
    assert len(panel) == 3
    assert panel.iloc[0]["AAPL"] == pytest.approx(100.0)
    assert panel.iloc[-1]["MSFT"] == pytest.approx(302.0)


def test_get_price_history_returns_a_populated_data_provenance_from_mocked_yfinance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    histories = {
        "AAPL": _fake_history(["2024-01-02", "2024-01-03", "2024-01-05"], [100.0, 101.0, 103.0]),
    }
    _install_fake_ticker(monkeypatch, histories)
    provider = YFinanceProvider()

    result = provider.get_price_history(
        tickers=["AAPL"],
        as_of=date(2024, 1, 10),
        lookback=timedelta(days=30),
    )

    provenance = result.provenance
    assert isinstance(provenance, DataProvenance)
    assert provenance.provider_name == "YFinanceProvider"
    assert provenance.adjustment_convention is PRICE_ADJ
    assert provenance.as_of == date(2024, 1, 10)
    assert provenance.lookback == timedelta(days=30)
    # `aligned_start`/`aligned_end` are the panel's own actual date
    # range as returned by the mocked fetch, not the requested window.
    assert provenance.aligned_start == date(2024, 1, 2)
    assert provenance.aligned_end == date(2024, 1, 5)


# --- 3. auto_adjust=True is genuinely passed through -------------------------


def test_history_is_called_with_auto_adjust_true_and_an_explicit_start_and_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Asserts directly on the mocked `yf.Ticker(...).history(...)` call's own arguments.

    Uses a single fixed `MagicMock` instance (not the `side_effect`
    factory `_install_fake_ticker` uses for multi-ticker tests) so
    `instance.history.call_args` can be inspected directly.
    """
    instance = MagicMock()
    instance.history.return_value = _fake_history(["2024-01-02"], [100.0])
    ticker_mock = MagicMock(return_value=instance)
    monkeypatch.setattr(
        "portfolio_decision_engine.adapters.market_data.yf.Ticker", ticker_mock
    )
    provider = YFinanceProvider()

    provider.get_price_history(
        tickers=["AAPL"],
        as_of=date(2024, 1, 5),
        lookback=timedelta(days=10),
    )

    ticker_mock.assert_called_once_with("AAPL")
    instance.history.assert_called_once()
    _, call_kwargs = instance.history.call_args
    assert call_kwargs["auto_adjust"] is True
    assert call_kwargs["start"] == date(2024, 1, 5) - timedelta(days=10)
    # `end` is one day past `as_of`: yfinance's `end` is exclusive, so
    # this is what makes `as_of` itself included in the result.
    assert call_kwargs["end"] == date(2024, 1, 5) + timedelta(days=1)


# --- 4. Unresolvable ticker(s): explicit, all listed, not silent ------------


def test_get_price_history_raises_unresolvable_ticker_error_for_an_empty_mocked_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    histories = {
        "AAPL": _fake_history(["2024-01-02"], [100.0]),
        "DELISTED": pd.DataFrame(),
    }
    _install_fake_ticker(monkeypatch, histories)
    provider = YFinanceProvider()

    with pytest.raises(UnresolvableTickerError) as excinfo:
        provider.get_price_history(
            tickers=["AAPL", "DELISTED"],
            as_of=date(2024, 1, 5),
            lookback=timedelta(days=10),
        )

    assert "DELISTED" in str(excinfo.value)
    assert "AAPL" not in str(excinfo.value)


def test_get_price_history_raises_unresolvable_ticker_error_for_an_all_nan_close_column(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A `Close` column present but entirely `NaN` is treated identically to no usable data."""
    all_nan_history = pd.DataFrame(
        {"Close": [float("nan"), float("nan")], "Volume": [0, 0]},
        index=pd.DatetimeIndex(["2024-01-02", "2024-01-03"], name="Date"),
    )
    histories = {"BADTICKER": all_nan_history}
    _install_fake_ticker(monkeypatch, histories)
    provider = YFinanceProvider()

    with pytest.raises(UnresolvableTickerError) as excinfo:
        provider.get_price_history(
            tickers=["BADTICKER"],
            as_of=date(2024, 1, 5),
            lookback=timedelta(days=10),
        )

    assert "BADTICKER" in str(excinfo.value)


def test_get_price_history_lists_every_unresolvable_ticker_not_only_the_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    histories = {
        "FAKE_A": pd.DataFrame(),
        "AAPL": _fake_history(["2024-01-02"], [100.0]),
        "FAKE_B": pd.DataFrame(),
    }
    _install_fake_ticker(monkeypatch, histories)
    provider = YFinanceProvider()

    with pytest.raises(UnresolvableTickerError) as excinfo:
        provider.get_price_history(
            tickers=["FAKE_A", "AAPL", "FAKE_B"],
            as_of=date(2024, 1, 5),
            lookback=timedelta(days=10),
        )

    message = str(excinfo.value)
    assert "FAKE_A" in message
    assert "FAKE_B" in message


# --- 5. Duplicate ticker: rejected before any fetch is attempted ------------


def test_get_price_history_raises_duplicate_ticker_error_listing_the_duplicate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticker_mock = _install_fake_ticker(monkeypatch, {})
    provider = YFinanceProvider()

    with pytest.raises(DuplicateTickerRequestError) as excinfo:
        provider.get_price_history(
            tickers=["AAPL", "MSFT", "AAPL"],
            as_of=date(2024, 1, 5),
            lookback=timedelta(days=10),
        )

    assert "AAPL" in str(excinfo.value)
    ticker_mock.assert_not_called()


def test_get_price_history_raises_duplicate_ticker_error_before_any_fetch_is_attempted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No `yf.Ticker(...)` call is made at all once a duplicate is detected."""
    ticker_mock = _install_fake_ticker(monkeypatch, {})
    provider = YFinanceProvider()

    with pytest.raises(DuplicateTickerRequestError):
        provider.get_price_history(
            tickers=["AAPL", "MSFT", "AAPL"],
            as_of=date(2024, 1, 5),
            lookback=timedelta(days=10),
        )

    ticker_mock.assert_not_called()


# --- 6. Imports yfinance, but not fastapi/uvicorn ----------------------------


def test_module_imports_yfinance_but_not_fastapi_or_uvicorn() -> None:
    """`adapters/market_data.py` imports `yfinance` (expected here) but no web-framework library.

    Mirrors `test_fixtures.py`/`test_market_data.py`'s AST-based
    banned-import checks, adapted to this file's actually-expected
    import set: unlike `domain/`, this adapter is exactly where
    `yfinance` is supposed to be imported.
    """
    tree = ast.parse(MARKET_DATA_MODULE_PATH.read_text(encoding="utf-8"))

    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            found.add(node.module.split(".")[0])

    assert "yfinance" in found
    banned = frozenset({"fastapi", "uvicorn"})
    assert found & banned == set()
