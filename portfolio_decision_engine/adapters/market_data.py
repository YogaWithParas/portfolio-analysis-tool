"""`YFinanceProvider` — production `PriceProvider` backed by Yahoo Finance.

BUILD_BACKLOG.md ticket 2.3 — "⚠️ `YFinanceProvider` — adjusted prices,
provenance captured, no silent behaviour". Acceptance criterion:
"Returns a panel plus a populated `DataProvenance`". Marked ⚠️ because
it directly repairs specific defects `research/V1_AUDIT.md` records in
V1's `data_fetcher.py`:

- **Invalid tickers**: V1 printed a message and `continue`d, so the
  caller received no signal that a ticker was silently dropped. Here,
  any requested ticker `yfinance` cannot resolve/returns no data for
  raises `UnresolvableTickerError` (below), listing every such ticker
  -- never a silent skip.
- **Duplicate tickers**: V1 had no handling; `all_data[asset] = data`
  silently overwrote, producing fewer columns than weights. Here, a
  duplicate ticker in the request raises `DuplicateTickerRequestError`
  (below) before any fetch is attempted -- never a silent de-dupe or
  overwrite.
- **Adjusted prices** (V1_AUDIT.md's one positive note, kept
  deliberately): `auto_adjust=True` is passed to yfinance explicitly
  (see `_fetch_single_ticker_history` below), so returned prices are
  split- and dividend-adjusted close, per `PRICE_ADJ`
  (`domain/conventions.py`).
- **Cache with no staleness or provenance**: this ticket is exactly
  about capturing provenance in the first place (`DataProvenance`,
  `domain/market_data.py`, ticket 2.3); a cache with staleness checks
  is ticket 2.4's job, not this one's -- this provider performs no
  caching and its `DataProvenance`'s operational fields (retrieval
  timestamp, cache hit/miss, cache age) are left at their documented
  "not yet cached" defaults.

Deliberately NOT built here (out of scope for this ticket, per
BUILD_BACKLOG.md ticket 2.3 and `domain/market_data.py`'s own
docstring): history-length/coverage thresholds, data-quality checks,
alignment to a common date index, and the aggregate gate status are all
STAGE 2 VALIDATE's own later responsibility (ticket 2.5+). This
provider only answers "did the fetch itself succeed and return
something for every requested ticker" -- never "was what came back
sufficient".

--- The network seam ------------------------------------------------------

`_fetch_single_ticker_history` is the *only* place in this module that
calls out to `yfinance` (and therefore the only place that can reach
the network). Every test in `tests/test_market_data_yfinance_provider.py`
monkeypatches the `yf.Ticker` symbol this module imports below, so no
test in this codebase exercises the real network path -- per
TECH_SPEC.md §7, "All tests run offline ... No network in CI."
Monkeypatching `yf.Ticker` itself (rather than monkeypatching
`_fetch_single_ticker_history` as a whole) is deliberate: it lets tests
assert on the exact keyword arguments (`auto_adjust=True` in
particular) this module passes to yfinance's own call, rather than only
trusting that the wrapper function does the right thing internally.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta

import pandas as pd
import yfinance as yf

from portfolio_decision_engine.domain.conventions import PRICE_ADJ
from portfolio_decision_engine.domain.market_data import (
    DataProvenance,
    PriceHistoryResult,
    PriceProvider,
)


class UnresolvableTickerError(ValueError):
    """Raised when yfinance returns no usable price history for a requested ticker.

    Not one of TECH_SPEC.md §9's five named domain exceptions
    (`DataQualityFailure`, `InsufficientHistory`, `MandateInfeasible`,
    `ConventionMismatch`, `UniverseMismatch`) -- those describe STAGE 2's
    own data-quality gate, STAGE 3's mandate feasibility, or STAGE 4's
    ticker-universe alignment, all evaluated *after* a price history has
    already been successfully retrieved. This is narrower and earlier:
    "the fetch itself did not produce any data for this ticker at all"
    (e.g. a delisted, mistyped, or otherwise unresolvable symbol) --
    mirroring `adapters/fixtures.py`'s `UnknownFixtureTickerError` for
    the analogous "requested a ticker this provider cannot supply" case.
    Deliberately not silent and not swallowed into a missing column or a
    `NaN`-filled one -- this repairs V1's "invalid tickers" defect
    (`research/V1_AUDIT.md`; CLAUDE.md's standing rule against silently
    dropping, substituting or reweighting an asset). Lists every
    unresolvable ticker, not merely the first.
    """


class DuplicateTickerRequestError(ValueError):
    """Raised when `get_price_history` is asked for the same ticker more than once.

    Repairs V1's "duplicate tickers" defect (`research/V1_AUDIT.md`):
    V1 had no handling at all, and `all_data[asset] = data` silently
    overwrote an earlier fetch for the same ticker, producing a panel
    with fewer columns than the caller's weights expected. Rather than
    silently de-duplicating (which would hide a caller bug -- a
    ticker-labelled weights structure, `domain/portfolio.py`'s
    `Weights`, should never contain a ticker twice in the first place)
    this adapter rejects the request outright, listing every ticker
    that was requested more than once. Raised before any yfinance call
    is made for the request.
    """


def _fetch_single_ticker_history(ticker: str, start: date, end: date) -> pd.DataFrame:
    """The sole network-reaching call in this module. See module docstring.

    `end` is passed one day past the caller's actual `as_of` because
    yfinance's `end` parameter is exclusive of the end date itself;
    adding one day makes `as_of` itself included in the result --
    mirroring `FixtureProvider`'s already-established "inclusive of
    both `as_of - lookback` and `as_of`" windowing convention
    (`adapters/fixtures.py`). Callers of this function pass the
    already-adjusted `end` boundary; see `YFinanceProvider.get_price_history`.

    `auto_adjust=True` is passed explicitly (not relied upon as a
    yfinance default, which has changed across versions) so the
    returned `Close` column is split- and dividend-adjusted close, per
    `PRICE_ADJ` (`domain/conventions.py`) -- V1_AUDIT.md's one kept
    positive note, made deliberate here rather than accidental.
    """
    return yf.Ticker(ticker).history(start=start, end=end, auto_adjust=True)


class YFinanceProvider(PriceProvider):
    """Production `PriceProvider`: fetches adjusted close prices from Yahoo Finance.

    Per-ticker fetching (one `yfinance.Ticker(...).history(...)` call
    per requested ticker, via `_fetch_single_ticker_history`) rather
    than a single batched `yfinance.download(...)` call: yfinance's
    batched multi-ticker return shape varies with the number of tickers
    requested (a flat-columned `DataFrame` for one ticker, a
    ticker-keyed `MultiIndex`-columned one for several), which would
    make both this adapter's extraction logic and its tests fragile.
    Per-ticker fetching keeps the shape this module has to reason about
    -- and the shape tests have to construct -- uniform regardless of
    how many tickers are requested, and keeps "which specific ticker(s)
    failed to resolve" trivial to identify and report (see
    `UnresolvableTickerError`).

    No caching: every call to `get_price_history` fetches fresh from
    yfinance. Caching, staleness checks, and the operational half of
    `DataProvenance` (retrieval timestamp, cache hit/miss, cache age)
    are ticket 2.4's job, not this one's -- see this module's docstring.
    """

    __slots__ = ()

    def get_price_history(
        self,
        tickers: Iterable[str],
        as_of: date,
        lookback: timedelta,
    ) -> PriceHistoryResult:
        """Fetch adjusted close prices for `tickers` from yfinance, plus provenance.

        Raises `DuplicateTickerRequestError` if `tickers` contains the
        same ticker more than once (checked before any fetch is made).
        Raises `UnresolvableTickerError`, listing every affected ticker,
        if yfinance returns no usable `Close` history for one or more
        requested tickers. Neither failure mode drops a ticker silently
        from the returned panel -- see this module's docstring.

        Returns a `PriceHistoryResult` (`domain/market_data.py`)
        bundling the fetched panel with a `DataProvenance`:
        `provider_name="YFinanceProvider"`, `adjustment_convention` is
        `PRICE_ADJ` referenced by identity, `as_of`/`lookback` are
        exactly the values requested, and `aligned_start`/`aligned_end`
        are the first and last dates genuinely present across the
        fetched panel. The panel itself is not aligned to a common date
        index across tickers (e.g. a recently-listed ticker may have a
        shorter history than another requested ticker) -- reconciling
        that is STAGE 2 VALIDATE's own, later responsibility, per
        `domain/market_data.py`'s port docstring.
        """
        requested_tickers = list(tickers)
        self._raise_on_duplicate_tickers(requested_tickers)

        start = as_of - lookback
        end_exclusive_boundary = as_of + timedelta(days=1)

        series_by_ticker: dict[str, pd.Series] = {}
        unresolvable: list[str] = []
        for ticker in requested_tickers:
            raw = _fetch_single_ticker_history(ticker, start, end_exclusive_boundary)
            close = raw["Close"] if "Close" in raw.columns else pd.Series(dtype="float64")
            close = close.dropna()
            if close.empty:
                unresolvable.append(ticker)
                continue
            series_by_ticker[ticker] = close

        if unresolvable:
            raise UnresolvableTickerError(
                "YFinanceProvider.get_price_history: yfinance returned no "
                f"usable price history for the following requested "
                f"ticker(s): {sorted(unresolvable)}"
            )

        panel = pd.DataFrame({ticker: series_by_ticker[ticker] for ticker in requested_tickers})
        if isinstance(panel.index, pd.DatetimeIndex) and panel.index.tz is not None:
            panel.index = panel.index.tz_localize(None)
        panel = panel.sort_index()

        aligned_start = panel.index.min().date() if len(panel) else None
        aligned_end = panel.index.max().date() if len(panel) else None

        provenance = DataProvenance(
            provider_name="YFinanceProvider",
            adjustment_convention=PRICE_ADJ,
            as_of=as_of,
            lookback=lookback,
            aligned_start=aligned_start,
            aligned_end=aligned_end,
        )

        return PriceHistoryResult(panel=panel, provenance=provenance)

    @staticmethod
    def _raise_on_duplicate_tickers(requested_tickers: list[str]) -> None:
        seen: set[str] = set()
        duplicates: set[str] = set()
        for ticker in requested_tickers:
            if ticker in seen:
                duplicates.add(ticker)
            seen.add(ticker)

        if duplicates:
            raise DuplicateTickerRequestError(
                "YFinanceProvider.get_price_history: the following ticker(s) "
                f"were requested more than once: {sorted(duplicates)} -- a "
                "duplicate ticker is never silently de-duplicated or "
                "overwritten (research/V1_AUDIT.md)"
            )
