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
two clauses -- retrieving adjusted price history and capturing
provenance -- are this port's responsibility (see ticket 2.3's addition
of `DataProvenance` below). Per-ticker inception/coverage reporting,
data-quality checks, alignment to a common date index and the aggregate
gate status remain STAGE 2's own logic, to be built in later tickets
(2.4+) on top of what this port supplies; they are explicitly deferred,
not modelled here as extra return values or extra methods. This keeps
the port minimal and keeps a future adapter's job simple: hand back
whatever raw (but adjusted-close, per `PRICE_ADJ`) price history it has
for the requested tickers, as-of date and lookback window, in the
ticker-labelled panel shape `domain/analytics.py`'s functions (tickets
1.3+) already consume -- a `pandas.DataFrame` indexed by date, one
column per ticker -- plus the provenance of how that panel was obtained.

--- Ticket 2.3 addition: `DataProvenance` and the port's return shape ---

Ticket 2.1's original `get_price_history` returned only the price
panel. Ticket 2.3 ("`YFinanceProvider` — adjusted prices, provenance
captured, no silent behaviour") has an acceptance criterion of
"Returns a panel plus a populated `DataProvenance`" that the original,
panel-only contract has no way to satisfy — a concrete adapter cannot
hand back provenance through a return type that has no slot for it.
This is resolved here, at the port level, the same way ticket 1.4
extended `domain/analytics.py`'s contract when its own acceptance
criterion needed a return value the original signature did not have:
`get_price_history` now returns a `PriceHistoryResult`, a small frozen
dataclass bundling the panel together with a `DataProvenance` value
describing how it was produced. `PriceHistoryResult` was chosen over a
bare two-tuple so callers access `.panel` / `.provenance` by name
(clearer than `result[0]` / `result[1]`, and immune to accidental
transposition) and over `NamedTuple` for consistency with every other
domain value type in this codebase (`Convention`, `ExpectedReturns`,
`CovarianceMatrix`), which are all `@dataclass(frozen=True)`, not
`NamedTuple`.

Because this changes a shared port's abstract contract, both existing
concrete implementations must follow: `FixtureProvider`
(`adapters/fixtures.py`, ticket 2.2) is updated in the same commit as
this ticket to return a `PriceHistoryResult` too, populating its own
`DataProvenance` (provider name `"FixtureProvider"`); `YFinanceProvider`
(`adapters/market_data.py`, ticket 2.3 itself) is the new, second
concrete implementation.

`DataProvenance` carries exactly the *semantic* provenance fields
TECH_SPEC.md §6.2/§6.6 name -- "provider name, adjustment convention,
as-of, requested lookback, aligned window" -- populated for real by
every concrete adapter. The *operational* fields TECH_SPEC.md §6.6 also
names alongside them -- "retrieval timestamp, cache hit/miss, cache
age" -- depend on the cache this port does not yet have (ticket 2.4);
they are declared here (so `DataProvenance`'s shape does not need to
change again once caching lands) but left at documented, honestly-
labelled "not yet cached" defaults (`None`) by every adapter built so
far, rather than fabricated or omitted. Ticket 2.4 is expected to
populate them for real once a cache exists to report on.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import pandas as pd

from portfolio_decision_engine.domain.conventions import PRICE_ADJ, Convention


@dataclass(frozen=True)
class DataProvenance:
    """Where a price panel came from, per TECH_SPEC.md §6.2/§6.6.

    Semantic fields (populated for real by every concrete adapter,
    per this module's docstring above):

    - `provider_name`: identifies which concrete adapter produced the
      panel (e.g. `"YFinanceProvider"`, `"FixtureProvider"`) -- a plain
      string, not a class reference, so it survives serialisation into
      a run record (TECH_SPEC.md §6.6's `provenance:` block) unchanged.
    - `adjustment_convention`: the `Convention` this panel's prices are
      stated in, referenced by identity from `domain/conventions.py`
      (`PRICE_ADJ`) -- never restated as a string, per TECH_SPEC.md §2.
    - `as_of` / `lookback`: the exact request this provenance describes
      -- the as-of date and lookback window the caller asked for, not
      derived or re-computed here.
    - `aligned_start` / `aligned_end`: the first and last date actually
      present in the panel this provenance accompanies (i.e. the
      *returned* window, which may be narrower than `[as_of - lookback,
      as_of]` if the underlying history does not cover the full
      request -- e.g. a recently-listed ticker). `None` for both when
      the returned panel is empty.

    Operational fields (TECH_SPEC.md §6.6's "operational (retrieval
    timestamp, cache hit/miss, cache age)"): declared here so this
    dataclass's shape is stable across ticket 2.4 (caching), but left at
    an honestly-labelled "not yet cached" default of `None` by every
    adapter built so far (tickets 2.2/2.3) -- there is no cache yet for
    them to report on truthfully. Ticket 2.4 is expected to populate
    them for real.
    """

    provider_name: str
    adjustment_convention: Convention
    as_of: date
    lookback: timedelta
    aligned_start: date | None
    aligned_end: date | None
    retrieval_timestamp: datetime | None = None
    cache_hit: bool | None = None
    cache_age: timedelta | None = None

    def __post_init__(self) -> None:
        if self.adjustment_convention is not PRICE_ADJ:
            raise ValueError(
                "DataProvenance.adjustment_convention must be "
                "domain.conventions.PRICE_ADJ, referenced by identity -- "
                f"got {self.adjustment_convention!r}"
            )


@dataclass(frozen=True)
class PriceHistoryResult:
    """Bundles a price panel together with the `DataProvenance` describing it.

    `panel`: the ticker-labelled price panel itself -- see
    `PriceProvider.get_price_history`'s docstring for its exact shape.
    `provenance`: a populated `DataProvenance` describing how `panel`
    was obtained.

    Field access by name (`result.panel`, `result.provenance`) rather
    than position -- see this module's docstring for why this was
    chosen over a bare two-tuple or `NamedTuple`.
    """

    panel: pd.DataFrame
    provenance: DataProvenance


class PriceProvider(ABC):
    """Port: supplies split- and dividend-adjusted close price history plus provenance.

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
    ) -> PriceHistoryResult:
        """Return adjusted close prices for `tickers` up to `as_of`, plus provenance.

        `tickers` is the set of tickers to retrieve. `as_of` is the
        explicit as-of date the history is requested relative to --
        never computed mid-call from `today()` (TECH_SPEC.md §8: "as-of
        date is an explicit input, never `today()` computed
        mid-run"). `lookback` is the requested lookback window, as a
        `timedelta` measured back from `as_of`.

        Returns a `PriceHistoryResult` bundling:

        - `.panel`: a ticker-labelled price panel -- a `pandas.DataFrame`
          indexed by date (a `pandas.DatetimeIndex`), one column per
          requested ticker, values being split- and dividend-adjusted
          close prices per `PRICE_ADJ` (`domain/conventions.py`). This is
          exactly the shape `domain/analytics.py`'s functions (e.g.
          `daily_simple_returns`) already consume, so a future adapter's
          output flows directly into them without reshaping.
        - `.provenance`: a populated `DataProvenance` (this module)
          describing which provider produced the panel, under which
          adjustment convention, for which requested as-of/lookback, and
          the aligned window actually returned.

        Per-ticker inception/coverage reporting, data-quality checks,
        alignment to a common date index and the aggregate gate status
        are explicitly out of scope for this method -- see this module's
        docstring. A concrete adapter may return a raw, unaligned panel
        (e.g. containing gaps or a shorter history for a recently-listed
        ticker); reconciling that is STAGE 2 VALIDATE's own later
        responsibility, not this port's.

        A ticker this adapter cannot resolve/fetch data for must never
        be silently dropped from `.panel` -- a concrete adapter must
        raise a clear, typed exception instead (see
        `adapters/fixtures.py`'s `UnknownFixtureTickerError` and
        `adapters/market_data.py`'s `UnresolvableTickerError` for the
        two adapters built so far). This port makes no promise about
        *which* exception type; each adapter documents its own.
        """
