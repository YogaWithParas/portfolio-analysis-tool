"""`CachingPriceProvider` — on-disk cache with as-of stamping and age reporting.

BUILD_BACKLOG.md ticket 2.4 — "⚠️ On-disk cache with as-of stamping and
age reporting". Acceptance criterion: "A cache older than
`cache_max_age` produces a `WARN`, never silent reuse." Marked ⚠️
because it directly repairs a specific defect `research/V1_AUDIT.md`
records in V1's `data_fetcher.py`:

"❌ Cache with no staleness or provenance ... It does not check the
date range, the as-of date, the source, or the fetch timestamp. A
cache written months ago is silently reused and the dashboard's 'Last
updated' indicator reports *when the app started*, not when the data
was retrieved -- actively misleading."

--- Scope: what this ticket is, and what it deliberately is not ------------

`cache_max_age` is a config threshold (`RunConfig`/`thresholds.yaml`)
that does not exist yet, and STAGE 2 VALIDATE's actual WARN-issuing
gate ("cache served older than `cache_max_age`", TECH_SPEC.md §4 STAGE
2 FAILURE CONDITION) is ticket 2.5+'s job -- `pipeline/` remains an
untouched placeholder. This ticket builds the mechanism that later gate
depends on: an on-disk cache that (a) never conflates a cache hit with
a fresh fetch, and (b) always truthfully reports, via
`DataProvenance.cache_hit` / `.cache_age` / `.retrieval_timestamp`
(`domain/market_data.py`, declared but left `None` by every adapter
until now), whether a given `get_price_history` call was served from
cache and exactly how stale that cache entry is. "Never silent reuse"
is satisfied here in the narrower sense this ticket owns: a cache hit
is *never indistinguishable* from a fresh fetch to the caller -- the
truthful, computed `cache_age` is always available for a future gate to
compare against `cache_max_age` and turn into an explicit `WARN`. This
module does not itself emit a `WARN` status -- there is no STAGE 2
status object for it to emit yet.

--- Design: a decorator over `PriceProvider` -------------------------------

`CachingPriceProvider` wraps another `PriceProvider` (dependency
injection, mirroring how this whole ports-and-adapters design is
already wired everywhere else) and is itself a `PriceProvider`, so
`CachingPriceProvider(YFinanceProvider())` is a drop-in replacement for
`YFinanceProvider()` to every caller -- it transparently caches
underneath. On `get_price_history(tickers, as_of, lookback)`:

- A cache key is derived from the exact request: the wrapped
  provider's class name, the requested tickers *in the order given*
  (not sorted -- see `_cache_key` below for why), `as_of`, and
  `lookback`, hashed with SHA-256 so the on-disk filename is fixed-
  length and filesystem-safe regardless of ticker count.
- A cache hit loads the persisted panel and its stamped
  `retrieval_timestamp`, computes `cache_age = clock() - retrieval_timestamp`
  and returns `DataProvenance(cache_hit=True, cache_age=<computed>,
  retrieval_timestamp=<the original stamp>)`. The wrapped provider is
  never called.
- A cache miss calls the wrapped provider, stamps the result with
  `clock()` at the moment it was retrieved, persists it to disk, and
  returns `DataProvenance(cache_hit=False, cache_age=timedelta(0),
  retrieval_timestamp=<the fresh stamp>)`.

--- Design decision: `cache_age=timedelta(0)` on a miss, not `None` --------

`DataProvenance.cache_age` is declared `timedelta | None`. On a fresh
fetch this module reports `timedelta(0)` rather than `None`: the data
was retrieved *now*, so its age relative to `clock()` is genuinely,
truthfully zero -- not "unknown" or "not applicable". This also gives
ticket 2.5+'s future `cache_age > cache_max_age` gate a single
comparison it can apply uniformly to every response, cache hit or not,
without a `None`-check branch for the miss case.

--- Design decision: `provenance.provider_name` on a cache hit -------------

A cache hit's `DataProvenance.provider_name` is the *wrapped* provider's
own name (e.g. `"YFinanceProvider"`), not `"CachingPriceProvider"`:
`provider_name` answers "where did this price data ultimately come
from", which does not change because it was served from a local cache
instead of fetched again -- that fact is exactly what `cache_hit` and
`cache_age` exist to report separately. Conflating the two into one
field would make it impossible to tell "which real data source" from
"was this cached" at the same time.

--- Design decision: an injectable clock, kept local to this module -------

TECH_SPEC.md §8: "Injectable clock; as-of date is an explicit input,
never `today()` computed mid-run." That principle is about the as-of
*date* driving a run's financial content -- it must never silently
change mid-run. Cache age is a different, purely operational concern:
"how much wall-clock time has elapsed since this cache entry was
written", which is inherently about real elapsed time, not about the
as-of date at all (TECH_SPEC.md §6.2's own list separates "wall-clock
timestamps ... cache age" out as operational metadata, explicitly
"inherently non-reproducible"). It still deserves to be injectable so
tests can construct a cache entry of a known, exact age without
sleeping a real clock -- hence the `clock: Callable[[], datetime]`
constructor parameter here, defaulting to `datetime.now`. This is
deliberately *not* routed through `adapters/clock.py`: that module is
still an untouched, separate placeholder stub (TECH_SPEC.md §3.1 lists
it as its own adapter file, out of scope for this ticket, and
`pyproject.toml`'s coverage omit list still excludes it) -- building it
out is a different ticket's job. A plain injectable callable here is
sufficient for this ticket's own needs and does not reach into or
depend on that placeholder.

--- Design decision: cache storage location and format ---------------------

Default cache directory: `<repo root>/.cache/price_history/`.
`.gitignore` already ignores `/.cache/` (added by ticket 0.2
specifically anticipating this ticket -- see its own comment: "on-disk
cache of fetched price data"), so this is the already-prepared,
already-gitignored home; no cache file is ever committed.
`cache_dir` is a constructor parameter so tests inject a `tmp_path`
instead, never touching this real location or leaking state between
test runs.

Each cache entry is two files, named by the request's SHA-256 key:
- `<key>.panel.csv` -- the price panel itself, written with
  `DataFrame.to_csv(index_label="date")`, mirroring
  `adapters/fixtures.py`'s own `index_col="date"` CSV convention.
- `<key>.meta.json` -- a small JSON sidecar carrying exactly what is
  needed to reconstruct provenance on a later hit and to defend against
  a hash collision or a corrupted entry: `provider_name`,
  `retrieval_timestamp` (ISO 8601), `aligned_start`/`aligned_end` (ISO
  date or `null`), and the requested `tickers` (for the collision check
  below).

--- Design decision: cache key does not sort tickers -----------------------

The cache key includes `tickers` in the exact order requested, not
sorted. A returned panel's column order must match the order the
caller asked for (`PriceProvider`'s port contract, and both existing
adapters' own documented behaviour); persisting under an order-
insensitive key would require re-ordering columns on every load to
recover that guarantee. The documented trade-off: two requests for the
same tickers in a different order are treated as different cache
entries (a cache miss, not corruption) -- a minor loss of hit rate in
exchange for never having to reconstruct or second-guess column order
from a cached file.

--- Design decision: a corrupted or mismatched cache entry is a miss -------

If a cache entry's sidecar is missing, unparsable, or its stored
`tickers` do not match the request (defending against a SHA-256
collision, vanishingly unlikely but cheap to check), this module treats
it exactly like a cache miss: fetch fresh from the wrapped provider and
overwrite the entry. It never raises on a corrupted cache file and it
never returns corrupted or mismatched data -- "never silent reuse"
extends to never silently reusing a *broken* entry, either.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

from portfolio_decision_engine.domain.conventions import PRICE_ADJ
from portfolio_decision_engine.domain.market_data import (
    DataProvenance,
    PriceHistoryResult,
    PriceProvider,
)

# `Path(__file__).resolve().parent.parent.parent` from
# `portfolio_decision_engine/adapters/cache.py` is the repository root
# (`portfolio_decision_engine/` -> repo root), matching the `/.cache/`
# entry `.gitignore` already carries for exactly this purpose.
DEFAULT_CACHE_DIR = Path(__file__).resolve().parent.parent.parent / ".cache" / "price_history"

_CACHE_KEY_VERSION = "v1"


@dataclasses.dataclass(frozen=True)
class _CacheEntryMeta:
    """The sidecar JSON's decoded contents for one cache entry. Module-private."""

    provider_name: str
    retrieval_timestamp: datetime
    aligned_start: date | None
    aligned_end: date | None
    tickers: list[str]


class CachingPriceProvider(PriceProvider):
    """Wraps a `PriceProvider`, caching its results on disk with a truthful age.

    See this module's docstring for the full design rationale. In
    short: a drop-in `PriceProvider` decorator. A cache hit never calls
    the wrapped provider and reports `cache_hit=True` with a genuinely
    computed `cache_age`; a cache miss fetches from the wrapped
    provider, persists the result, and reports `cache_hit=False` with
    `cache_age=timedelta(0)`.
    """

    __slots__ = ("_wrapped", "_cache_dir", "_clock")

    def __init__(
        self,
        wrapped: PriceProvider,
        cache_dir: Path | str | None = None,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._wrapped = wrapped
        self._cache_dir: Path = Path(cache_dir) if cache_dir is not None else DEFAULT_CACHE_DIR
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._clock = clock

    def get_price_history(
        self,
        tickers: Iterable[str],
        as_of: date,
        lookback: timedelta,
    ) -> PriceHistoryResult:
        """Serve `tickers`/`as_of`/`lookback` from cache if present, else fetch and cache it.

        See this module's docstring for the exact cache-hit and
        cache-miss provenance each path produces.
        """
        requested_tickers = list(tickers)
        key = self._cache_key(requested_tickers, as_of, lookback)

        cached = self._load_cache_entry(key, requested_tickers)
        if cached is not None:
            panel, meta = cached
            cache_age = self._clock() - meta.retrieval_timestamp
            provenance = DataProvenance(
                provider_name=meta.provider_name,
                adjustment_convention=PRICE_ADJ,
                as_of=as_of,
                lookback=lookback,
                aligned_start=meta.aligned_start,
                aligned_end=meta.aligned_end,
                retrieval_timestamp=meta.retrieval_timestamp,
                cache_hit=True,
                cache_age=cache_age,
            )
            return PriceHistoryResult(panel=panel, provenance=provenance)

        result = self._wrapped.get_price_history(requested_tickers, as_of, lookback)
        retrieval_timestamp = self._clock()
        fresh_provenance = dataclasses.replace(
            result.provenance,
            retrieval_timestamp=retrieval_timestamp,
            cache_hit=False,
            cache_age=timedelta(0),
        )
        self._store_cache_entry(
            key,
            result.panel,
            provider_name=fresh_provenance.provider_name,
            retrieval_timestamp=retrieval_timestamp,
            aligned_start=fresh_provenance.aligned_start,
            aligned_end=fresh_provenance.aligned_end,
        )
        return PriceHistoryResult(panel=result.panel, provenance=fresh_provenance)

    # --- Cache key -----------------------------------------------------

    def _cache_key(self, tickers: list[str], as_of: date, lookback: timedelta) -> str:
        """SHA-256 of the wrapped provider, requested tickers (order preserved), as_of, lookback.

        See this module's docstring ("cache key does not sort tickers")
        for why ticker order is preserved rather than normalised.
        """
        raw = "|".join(
            [
                _CACHE_KEY_VERSION,
                type(self._wrapped).__name__,
                *tickers,
                as_of.isoformat(),
                f"{lookback.total_seconds():.6f}",
            ]
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _panel_path(self, key: str) -> Path:
        return self._cache_dir / f"{key}.panel.csv"

    def _meta_path(self, key: str) -> Path:
        return self._cache_dir / f"{key}.meta.json"

    # --- Load ------------------------------------------------------------

    def _load_cache_entry(
        self, key: str, expected_tickers: list[str]
    ) -> tuple[pd.DataFrame, _CacheEntryMeta] | None:
        """Returns `(panel, meta)` for a valid entry, or `None` for a miss/corrupted entry.

        See this module's docstring ("a corrupted or mismatched cache
        entry is a miss") -- any failure here falls through to `None`
        rather than raising or returning something unverified.
        """
        panel_path = self._panel_path(key)
        meta_path = self._meta_path(key)
        if not panel_path.exists() or not meta_path.exists():
            return None

        try:
            raw_meta = json.loads(meta_path.read_text(encoding="utf-8"))
            meta = _CacheEntryMeta(
                provider_name=raw_meta["provider_name"],
                retrieval_timestamp=datetime.fromisoformat(raw_meta["retrieval_timestamp"]),
                aligned_start=(
                    date.fromisoformat(raw_meta["aligned_start"])
                    if raw_meta["aligned_start"] is not None
                    else None
                ),
                aligned_end=(
                    date.fromisoformat(raw_meta["aligned_end"])
                    if raw_meta["aligned_end"] is not None
                    else None
                ),
                tickers=list(raw_meta["tickers"]),
            )
            if meta.tickers != expected_tickers:
                return None
            panel = pd.read_csv(panel_path, index_col="date", parse_dates=["date"]).sort_index()
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
            return None

        if list(panel.columns) != expected_tickers:
            return None

        return panel, meta

    # --- Store -------------------------------------------------------------

    def _store_cache_entry(
        self,
        key: str,
        panel: pd.DataFrame,
        provider_name: str,
        retrieval_timestamp: datetime,
        aligned_start: date | None,
        aligned_end: date | None,
    ) -> None:
        panel.to_csv(self._panel_path(key), index_label="date")
        raw_meta = {
            "provider_name": provider_name,
            "retrieval_timestamp": retrieval_timestamp.isoformat(),
            "aligned_start": aligned_start.isoformat() if aligned_start is not None else None,
            "aligned_end": aligned_end.isoformat() if aligned_end is not None else None,
            "tickers": list(panel.columns),
        }
        self._meta_path(key).write_text(json.dumps(raw_meta, indent=2), encoding="utf-8")
