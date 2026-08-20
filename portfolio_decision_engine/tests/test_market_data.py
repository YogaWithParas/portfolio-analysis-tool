"""Tests for BUILD_BACKLOG.md ticket 2.1 -- `domain/market_data.py`.

Acceptance criterion (verbatim): "Domain declares it; domain does not
implement it." This module tests:

1. `PriceProvider` cannot be instantiated directly -- proving the
   "domain does not implement it" half of the criterion structurally
   (`abc.ABC` + `@abstractmethod` raises `TypeError` at instantiation,
   not merely by convention or docstring).
2. A minimal concrete implementation, defined here in the test file
   (never in `adapters/` -- implementing an adapter is ticket 2.2/2.3,
   out of scope for this ticket), *can* be instantiated and returns a
   panel shaped exactly as `domain/analytics.py`'s functions (tickets
   1.3+) already consume -- proving the contract is genuinely usable by
   a future real implementation, not just an inert stub.
3. `domain/market_data.py` itself contains no `fastapi`/`yfinance`/
   `uvicorn` import -- this ticket's own direct check, in addition to
   the standing tree-wide sweep already performed automatically by
   `test_import_boundary.py` (ticket 0.5, AC-10), which covers every
   file under `domain/` including this new one with no changes needed
   to that test.

Ticket 2.3 addition: `get_price_history` now returns a
`PriceHistoryResult` (panel + `DataProvenance`), not a bare
`pandas.DataFrame` -- see `domain/market_data.py`'s own docstring for
why. `_StubPriceProvider` below and the tests exercising it are updated
to the new return shape as the necessary, minimal consequence of that
port-level contract change; none of the assertions about the panel
itself (shape, column order, values) were weakened.
"""

from __future__ import annotations

import ast
import inspect
from collections.abc import Iterable
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from portfolio_decision_engine.domain.conventions import PRICE_ADJ
from portfolio_decision_engine.domain.market_data import (
    DataProvenance,
    PriceHistoryResult,
    PriceProvider,
)

MARKET_DATA_MODULE_PATH = Path(inspect.getfile(PriceProvider))


def test_price_provider_cannot_be_instantiated_directly() -> None:
    """`PriceProvider()` raises `TypeError` -- domain declares the port, not the implementation."""
    with pytest.raises(TypeError):
        PriceProvider()  # type: ignore[abstract]


def test_a_subclass_that_does_not_implement_get_price_history_is_still_abstract() -> None:
    """A subclass omitting `get_price_history` is likewise uninstantiable.

    Guards against a trivial way the "domain does not implement it"
    guarantee could be hollow: merely subclassing `PriceProvider`
    without supplying the abstract method must not be enough to make
    it concrete.
    """

    class _IncompleteProvider(PriceProvider):
        pass

    with pytest.raises(TypeError):
        _IncompleteProvider()  # type: ignore[abstract]


class _StubPriceProvider(PriceProvider):
    """A minimal, genuinely usable concrete implementation, local to this test file.

    Not an adapter (that's `adapters/`, tickets 2.2/2.3, out of scope
    here) -- this exists purely to prove `PriceProvider`'s contract can
    actually be satisfied and consumed, per the ticket's own
    instructions.
    """

    def get_price_history(
        self,
        tickers: Iterable[str],
        as_of: date,
        lookback: timedelta,
    ) -> PriceHistoryResult:
        index = pd.date_range(end=as_of, periods=3, freq="B")
        panel = pd.DataFrame({ticker: [100.0, 101.0, 102.5] for ticker in tickers}, index=index)
        provenance = DataProvenance(
            provider_name="_StubPriceProvider",
            adjustment_convention=PRICE_ADJ,
            as_of=as_of,
            lookback=lookback,
            aligned_start=index.min().date() if len(index) else None,
            aligned_end=index.max().date() if len(index) else None,
        )
        return PriceHistoryResult(panel=panel, provenance=provenance)


def test_a_minimal_concrete_subclass_can_be_instantiated() -> None:
    """A concrete subclass implementing `get_price_history` instantiates without error."""
    provider = _StubPriceProvider()

    assert isinstance(provider, PriceProvider)


def test_the_concrete_subclass_returns_a_ticker_labelled_price_panel_shaped_for_analytics_py() -> (
    None
):
    """The panel returned is a DatetimeIndex-indexed DataFrame, one column per ticker.

    This is exactly the shape `domain/analytics.py`'s docstring already
    describes its functions as consuming ("a `pandas.DataFrame` indexed
    by date, one column per ticker") -- proving a future adapter's
    output can flow directly into those already-built functions.
    """
    provider = _StubPriceProvider()

    result = provider.get_price_history(
        tickers=["AAPL", "MSFT"],
        as_of=date(2024, 1, 31),
        lookback=timedelta(days=5),
    )

    assert isinstance(result, PriceHistoryResult)
    panel = result.panel
    assert isinstance(panel, pd.DataFrame)
    assert isinstance(panel.index, pd.DatetimeIndex)
    assert list(panel.columns) == ["AAPL", "MSFT"]
    assert len(panel) == 3


def test_the_concrete_subclass_returns_a_populated_data_provenance() -> None:
    """`.provenance` carries the requested as-of/lookback and `PRICE_ADJ` by identity."""
    provider = _StubPriceProvider()

    result = provider.get_price_history(
        tickers=["AAPL", "MSFT"],
        as_of=date(2024, 1, 31),
        lookback=timedelta(days=5),
    )

    assert isinstance(result.provenance, DataProvenance)
    assert result.provenance.provider_name == "_StubPriceProvider"
    assert result.provenance.adjustment_convention is PRICE_ADJ
    assert result.provenance.as_of == date(2024, 1, 31)
    assert result.provenance.lookback == timedelta(days=5)


def test_market_data_module_imports_no_banned_market_data_or_web_framework_library() -> None:
    """`domain/market_data.py` itself imports none of fastapi, yfinance, uvicorn.

    Ticket 2.1's own direct assertion; `test_import_boundary.py`
    (ticket 0.5, AC-10) already sweeps the whole `domain/` tree
    including this file automatically, with no registration required.
    """
    banned = frozenset({"fastapi", "yfinance", "uvicorn"})
    tree = ast.parse(MARKET_DATA_MODULE_PATH.read_text(encoding="utf-8"))

    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            found.add(node.module.split(".")[0])

    assert found & banned == set()
