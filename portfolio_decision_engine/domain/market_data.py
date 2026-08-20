"""`PriceProvider` — the market-data port declared in `domain/`.

BUILD_BACKLOG.md ticket 2.1 — TECH_SPEC.md §3.2 Ports and adapters:
"The domain declares what it needs; adapters supply it.

    PriceProvider (port, declared in domain)
        |-- YFinanceProvider   (production)
        `-- FixtureProvider    (tests, demos, CI)

Because the price provider is injected, the entire test suite and all
three demo paths run with zero network access, against frozen price
panels committed to the repository." This module is the domain-side
half of that boundary: it declares the contract a future adapter must
satisfy. It does not, and per this ticket's acceptance criterion must
not, implement it — `YFinanceProvider` and `FixtureProvider` are
separate later tickets (2.2/2.3) living in `adapters/`.

Module naming: TECH_SPEC.md §3.1's file listing for `domain/`
enumerates `conventions.py`, `portfolio.py`, `mandate.py`,
`analytics.py`, `optimizer.py`, `comparison.py`, `explanation.py`,
`quality.py` -- none of which is a natural home for a market-data port
declaration. `market_data.py` is a new, minimal addition, named after
what it declares and mirroring the already-existing
`adapters/market_data.py` placeholder stub that will one day house the
concrete adapters implementing this port.

Why `abc.ABC` rather than `typing.Protocol`: a port in the
ports-and-adapters sense is a contract that concrete adapters commit to
by explicit inheritance and that the rest of the codebase depends on by
name (`isinstance(provider, PriceProvider)`, dependency injection of a
`PriceProvider` into a future STAGE 2 implementation). `abc.ABC` with
`@abstractmethod` gives that: an adapter that forgets to implement the
method fails loudly at *instantiation* time with `TypeError`, not
silently at first structural-typing mismatch, and the base class itself
cannot be instantiated directly -- which is exactly the split this
ticket's acceptance criterion asks for ("Domain declares it; domain
does not implement it"). `typing.Protocol` is the right tool for
incidental, unnamed structural compatibility; it is not the idiom this
repository otherwise uses (`Weights`/`Holdings` in `portfolio.py`,
`ExpectedReturns`/`CovarianceMatrix` in `analytics.py` are all concrete
classes, not protocols), and this ticket is where the ABC pattern is
introduced for the first time, per the ticket's own guidance to lean on
the standard library's own idioms.

Scope of the contract declared here: TECH_SPEC.md §4 STAGE 2 VALIDATE's
full PROCESS is "Retrieve adjusted price history per ticker; capture
provenance; record each security's first available observation,
inception relative to the requested lookback, observation count and
coverage ratio; run every registered data-quality check; align to the
common date index; compute the aggregate gate status." Only the first
clause -- retrieving adjusted price history -- is this port's
responsibility. Provenance capture, inception/coverage reporting,
data-quality checks, alignment to a common date index and the aggregate
gate status are STAGE 2's own logic, to be built in later tickets
(2.4+) on top of what this port supplies; they are explicitly deferred,
not modelled here as extra return values or extra methods. This keeps
the port minimal and keeps a future adapter's job simple: hand back
whatever raw (but adjusted-close, per `PRICE_ADJ`) price history it has
for the requested tickers, as-of date and lookback window, in the
ticker-labelled panel shape `domain/analytics.py`'s functions (tickets
1.3+) already consume -- a `pandas.DataFrame` indexed by date, one
column per ticker.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable
from datetime import date, timedelta

import pandas as pd


class PriceProvider(ABC):
    """Port: supplies split- and dividend-adjusted close price history.

    Declared here, in `domain/`, per TECH_SPEC.md §3.2 -- the domain
    declares what it needs; adapters (`YFinanceProvider`,
    `FixtureProvider`, tickets 2.2/2.3, in `adapters/`) supply it. This
    class is abstract and cannot be instantiated directly (attempting
    `PriceProvider()` raises `TypeError`, per `abc.ABC`'s standard
    behaviour) -- only a concrete subclass implementing
    `get_price_history` below is usable.
    """

    @abstractmethod
    def get_price_history(
        self,
        tickers: Iterable[str],
        as_of: date,
        lookback: timedelta,
    ) -> pd.DataFrame:
        """Return adjusted close prices for `tickers` up to `as_of`.

        `tickers` is the set of tickers to retrieve. `as_of` is the
        explicit as-of date the history is requested relative to --
        never computed mid-call from `today()` (TECH_SPEC.md §8: "as-of
        date is an explicit input, never `today()` computed
        mid-run"). `lookback` is the requested lookback window, as a
        `timedelta` measured back from `as_of`.

        Returns a ticker-labelled price panel: a `pandas.DataFrame`
        indexed by date (a `pandas.DatetimeIndex`), one column per
        requested ticker, values being split- and dividend-adjusted
        close prices per `PRICE_ADJ` (`domain/conventions.py`). This is
        exactly the shape `domain/analytics.py`'s functions (e.g.
        `daily_simple_returns`) already consume, so a future adapter's
        output flows directly into them without reshaping.

        Provenance capture, per-ticker inception/coverage reporting,
        data-quality checks, alignment to a common date index and the
        aggregate gate status are explicitly out of scope for this
        method -- see this module's docstring. A concrete adapter may
        return a raw, unaligned panel (e.g. containing gaps or a
        shorter history for a recently-listed ticker); reconciling that
        is STAGE 2 VALIDATE's own later responsibility, not this port's.
        """
