"""Data-quality check registry -- TECH_SPEC.md §4 STAGE 2 VALIDATE.

BUILD_BACKLOG.md ticket 2.5 -- "Data-quality check registry: every check
from TECH_SPEC.md §4 STAGE 2, each returning id, status, measured value,
threshold, affected tickers." Acceptance criterion: "Each check has its
own test with a fixture that trips it."

TECH_SPEC.md §9's governing principle: "fail loudly, never degrade
silently into plausible wrong output." This module turns raw price-panel
anomalies into explicit, individually-attributable PASS/WARN/FAIL
signals -- never a silently-passed-through bad number.

--- Scope: this ticket is a deliberate SUBSET of STAGE 2's full table ----

TECH_SPEC.md §4 STAGE 2's FAILURE CONDITION table lists twelve distinct
conditions (7 FAIL + 6 WARN). BUILD_BACKLOG.md splits that table across
five tickets. This ticket (2.5) owns the registry *mechanism* plus
exactly six of the twelve checks:

FAIL (status is only ever PASS or FAIL -- no WARN state):
  1. `check_no_non_positive_prices`     -- any price <= 0.
  2. `check_no_excessive_consecutive_gap_run` -- a run of missing
     observations, within one ticker's own series, longer than
     `max_gap_days`.
  3. `check_no_excessive_stale_price_run` -- a run of identically
     repeated prices, within one ticker's own series, longer than
     `max_stale_days`.

WARN (status is only ever PASS or WARN -- no FAIL state, in this
ticket's scope; see `check_missing_observations_within_tolerance`'s own
docstring for the one place this needs a documented caveat):
  4. `check_missing_observations_within_tolerance` -- NaN/gap count as a
     fraction of a ticker's own observations in the panel, at or above
     `warn_missing_pct`.
  5. `check_no_excessive_daily_return_outlier` -- a single day's simple
     return more than `outlier_sigma` standard deviations from that
     ticker's own mean daily return.
  6. `check_cache_not_stale` -- `DataProvenance.cache_age` (ticket 2.4's
     `CachingPriceProvider`) older than `cache_max_age`. This is the
     first consumer of `cache_hit`/`cache_age`, closing the open thread
     ticket 2.4's reviewer flagged (`IMPLEMENTATION_STATE.md` Known Item
     7).

Explicitly NOT this ticket's job (each has its own later, named ticket
per BUILD_BACKLOG.md, or is already structurally enforced upstream):

  - "any ticker unresolvable with the provider" -- NOT re-checked here.
    Both concrete `PriceProvider` adapters built so far
    (`adapters/fixtures.py`'s `UnknownFixtureTickerError`,
    `adapters/market_data.py`'s `UnresolvableTickerError`) raise before
    ever returning a `PriceHistoryResult` -- an unresolvable ticker can
    structurally never reach this registry's `panel` argument at all.
    There is nothing for a check here to detect.
  - Coverage ratio vs. `fail_coverage_ratio`/`warn_coverage_ratio`,
    observation count vs. `min_observations_per_asset`, and
    inception-vs-lookback reporting -- ticket 2.8 ("Coverage-threshold
    decision logic") and ticket 2.7 (`HistoryCoverageReport`).
  - Aligned common window shorter than `min_common_observations`, and
    aligned window materially shorter than the requested lookback --
    ticket 2.9 ("Date alignment").
  - THE INVARIANT's own dedicated parametrised test (never silently
    drop/substitute/reweight an asset) -- ticket 2.6. This module's own
    checks are structurally compatible with that future test: no check
    below ever drops a ticker from `CheckResult.affected_tickers`
    silently -- every ticker considered by a check is either named in
    `affected_tickers` (if it tripped the check) or has its own entry in
    `measured_value` (if it did not), so nothing about a ticker's
    standing under a check is ever left unstated.

--- Design: thresholds are named, injectable, not yet YAML-loaded ------

TECH_SPEC.md §8 names `config/thresholds.yaml` as the eventual home for
every data-quality threshold, but no ticket before this one builds a
YAML config loader (`config/` is still an empty `.gitkeep`). Mirroring
`domain/conventions.py` (ticket 1.1: named Python values, not bare
literals, not yet YAML-loaded) and `adapters/cache.py` (ticket 2.4: an
injectable clock, not yet routed through the still-placeholder
`adapters/clock.py`), thresholds live here as a small, frozen,
documented `QualityThresholds` dataclass with sensible defaults,
constructible with arbitrary values so tests can trip a check without
needing a real config file. Building the YAML loader itself is future,
out-of-scope work.

--- Design: why `CheckStatus` is introduced here, for the first time ---

No `Status`-shaped type exists anywhere else in this codebase yet to
reuse. `CheckStatus` is an `enum.IntEnum` (not a bare `str`/`int`) so
`PASS < WARN < FAIL` is a genuine, correct ordering usable directly by
`DataQualityReport.worst_status` (`max(...)` over a collection of
`CheckStatus` values), while still being a named, typed value rather
than a magic 0/1/2 sprinkled through calling code.

--- Design: `CheckResult.measured_value`'s shape -------------------------

Every check below evaluates its condition independently per ticker
(check 6, cache staleness, is the one whole-request exception -- see its
own docstring). `measured_value` is therefore a `Mapping[str, float]`
keyed by ticker string, holding *every* ticker's own measured statistic
-- not only the ones that tripped the check. `affected_tickers` is the
(sorted, deduplicated) subset of those keys whose value crossed the
check's threshold. This gives both: (a) full transparency -- a reader
can see how close a passing ticker came to the threshold, not just
whether it passed -- and (b) the "never silently drop a ticker" property
`affected_tickers` alone must satisfy per this project's standing
invariant (CLAUDE.md; TECH_SPEC.md §4 STAGE 2) -- a ticker that trips a
check is always named there, never merely implied by an aggregate count.

TECH_SPEC.md §4 STAGE 2 OUTPUT: "one `CheckResult` per check" -- i.e.
exactly six results for a full run of this registry, not six-per-ticker.
`run_registered_checks` returns a `DataQualityReport` of exactly six
`CheckResult`s, always, regardless of how many (if any) tickers tripped
each one -- a PASS-ing check's `CheckResult` never vanishes from the
report; it is simply a `CheckResult` with `status=PASS` and an empty
`affected_tickers`.

--- Design: input shape --------------------------------------------------

Each check operates on exactly what STAGE 2 has available at this point
in the pipeline: the raw, not-yet-aligned ticker-labelled price panel
(`pandas.DataFrame`, one column per ticker, as returned in a
`PriceHistoryResult.panel`) -- never a `PriceSet`/`HistoryCoverageReport`
(STAGE 2's own later outputs, tickets 2.7-2.9). `check_cache_not_stale`
additionally takes the accompanying `DataProvenance`, whose
`cache_hit`/`cache_age` fields may legitimately be `None` (a provider
never wrapped in `CachingPriceProvider`) -- that is not itself a defect,
it just means there is nothing to check, and this check reports `PASS`
with an empty `measured_value` in that case, never fabricating a
staleness figure.

--- Design: "gap"/"stale" runs are measured in panel rows, not calendar
    days -----------------------------------------------------------------

`max_gap_days` and `max_stale_days` are compared against the length of
a run of consecutive rows (observations) within one ticker's own column
of the already-provided panel, not a literal calendar-day span. The
panel's row index is the provider's own observation grid (typically
trading days); reconciling that grid against literal calendar time is
STAGE 2's date-alignment concern (ticket 2.9), not this module's. This
is a documented simplification, consistent for every ticker evaluated
against the same panel.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import IntEnum

import pandas as pd
from pandas.tseries.holiday import AbstractHolidayCalendar, USFederalHolidayCalendar
from pandas.tseries.offsets import CustomBusinessDay

from portfolio_decision_engine.domain.market_data import DataProvenance

# --- Check ids -- defined once, referenced everywhere, per this
# project's `conventions.py`-established "define once, reference by
# identity" discipline (TECH_SPEC.md §2's own opening line, applied here
# to check identifiers rather than financial conventions).
CHECK_NO_NON_POSITIVE_PRICES = "no_non_positive_prices"
CHECK_NO_EXCESSIVE_GAP_RUN = "no_excessive_consecutive_gap_run"
CHECK_NO_EXCESSIVE_STALE_RUN = "no_excessive_stale_price_run"
CHECK_MISSING_OBSERVATIONS_WITHIN_TOLERANCE = "missing_observations_within_tolerance"
CHECK_NO_EXCESSIVE_RETURN_OUTLIER = "no_excessive_daily_return_outlier"
CHECK_CACHE_NOT_STALE = "cache_not_stale"

REGISTERED_CHECK_IDS: tuple[str, ...] = (
    CHECK_NO_NON_POSITIVE_PRICES,
    CHECK_NO_EXCESSIVE_GAP_RUN,
    CHECK_NO_EXCESSIVE_STALE_RUN,
    CHECK_MISSING_OBSERVATIONS_WITHIN_TOLERANCE,
    CHECK_NO_EXCESSIVE_RETURN_OUTLIER,
    CHECK_CACHE_NOT_STALE,
)


class CheckStatus(IntEnum):
    """PASS/WARN/FAIL, ordered by severity so `max(...)` finds the worst.

    First introduced here -- see this module's docstring for why no
    earlier ticket needed a status type. `IntEnum` (not a bare `str`)
    gives a genuine, comparable severity ordering: `CheckStatus.PASS <
    CheckStatus.WARN < CheckStatus.FAIL` holds by construction, which
    `DataQualityReport.worst_status` relies on directly.
    """

    PASS = 0
    WARN = 1
    FAIL = 2


@dataclass(frozen=True)
class QualityThresholds:
    """Named data-quality thresholds -- TECH_SPEC.md §4 STAGE 2 / §8.

    Not yet loaded from `config/thresholds.yaml` (no YAML loader exists
    in this repository yet -- see this module's docstring). Every field
    below is named and documented, per TECH_SPEC.md §8's "no magic
    numbers in code" -- a check function reads `thresholds.<field>`,
    never a bare literal of its own.

    Defaults are placeholder, documented values -- reasonable for a
    daily-observation-frequency price panel, not derived from any
    specific research finding, and explicitly superseded once a real
    `config/thresholds.yaml` loader lands.

    - `max_gap_days`: the longest run of consecutive missing
      observations, within one ticker's own series, tolerated before
      `check_no_excessive_consecutive_gap_run` FAILs. Default `5` --
      roughly one trading week.
    - `max_stale_days`: the longest run of consecutive, identically
      repeated prices tolerated before `check_no_excessive_stale_price_run`
      FAILs. Default `10` -- two trading weeks of a completely flat price
      is treated as implausible for a liquid security.
    - `warn_missing_pct`: the fraction of a ticker's own observations
      that may be missing (NaN) before `check_missing_observations_within_tolerance`
      WARNs. Default `0.02` (2%).
    - `fail_missing_pct`: named per TECH_SPEC.md §4 STAGE 2's threshold
      list ("warn_missing_pct and fail_missing_pct") as the WARN band's
      upper bound. Default `0.10` (10%). Declared and carried here for
      shape-stability and documentation purposes; see
      `check_missing_observations_within_tolerance`'s own docstring for
      the documented reason this ticket's check does not itself escalate
      to FAIL at this threshold.
    - `outlier_sigma`: the number of that ticker's own sample standard
      deviations a single day's simple return may deviate from that
      ticker's own mean daily return before
      `check_no_excessive_daily_return_outlier` WARNs. Default `5.0`.
    - `cache_max_age`: the longest a served cache entry
      (`DataProvenance.cache_age`, ticket 2.4) may be before
      `check_cache_not_stale` WARNs. Default `timedelta(hours=24)`.
    - `fail_coverage_ratio` / `warn_coverage_ratio`: BUILD_BACKLOG.md
      ticket 2.8's `TickerCoverage.coverage_ratio` (ticket 2.7) bands --
      see `check_coverage_ratio_meets_threshold`'s own docstring for the
      exact `<`/`<=` boundary semantics. **Direction flip, read this
      before touching either field**: `coverage_ratio`'s *good* direction
      is `1.0` (fully covered), the *opposite* of `warn_missing_pct`/
      `fail_missing_pct` above, where *bad* is high (a large missing
      fraction). The correct validation ordering here is therefore
      `0.0 <= fail_coverage_ratio <= warn_coverage_ratio <= 1.0` --
      `fail_coverage_ratio` is the *lower* (worse) bound and
      `warn_coverage_ratio` the *higher* (better) bound, the reverse of
      `warn_missing_pct <= fail_missing_pct`'s ordering above. Defaults
      `0.90`/`0.95` -- below 90% of a ticker's own eligible-window
      expected observations is treated as materially incomplete; 90-95%
      is worth flagging but not blocking.
    - `min_observations_per_asset`: the fewest raw observations
      (`TickerCoverage.observation_count`) a ticker may have before
      `check_minimum_observations_per_asset` FAILs it, independent of its
      `coverage_ratio` -- a short lookback window can produce a fine
      ratio with too few actual data points to be statistically
      meaningful. Default `60` -- roughly three trading months of daily
      observations. `0` is accepted and means the floor is effectively
      disabled (an observation count is always `>= 0`, so nothing can
      ever be `< 0`); a negative value is rejected as meaningless.
    - `min_common_observations`: BUILD_BACKLOG.md ticket 2.9's own new
      field (see that section, below, for the checks that consume it).
      The fewest holiday-aware business days the *aligned common window*
      (the one window every requested ticker shares, not any one
      ticker's own eligible window) may span before
      `check_common_window_meets_minimum_observations` FAILs the whole
      request. Same shared threshold concept TECH_SPEC.md §4 STAGE 3
      TRANSFORM's own FAILURE CONDITION reuses ("common observations
      below `min_common_observations`") -- not wired to STAGE 3 by this
      ticket, only declared and consumed here. Default `60`, mirroring
      `min_observations_per_asset`'s own default and reasoning -- a
      placeholder, not derived from a specific research finding. `0` is
      accepted and disables the floor, identically to
      `min_observations_per_asset`'s own documented `0` case; a negative
      value is rejected as meaningless.
    - `warn_common_window_ratio`: BUILD_BACKLOG.md ticket 2.9's own new
      field, distinct from `warn_coverage_ratio`/`fail_coverage_ratio`
      above (those are ticket 2.8's own *per-ticker* fields, measuring a
      single ticker's coverage against its own eligible window; this is
      a *whole-request* field measuring the shared aligned common
      window's business-day span against the full *requested* lookback's
      own business-day span). `check_common_window_not_materially_
      shorter_than_requested_lookback` WARNs when that ratio falls below
      this threshold. Default `0.90`, analogous in spirit to
      `fail_coverage_ratio`'s own `0.90` default -- a common window under
      90% of the requested lookback's own business-day span is treated as
      materially shorter. Constrained to `[0.0, 1.0]` -- see
      `__post_init__`.
    """

    max_gap_days: int = 5
    max_stale_days: int = 10
    warn_missing_pct: float = 0.02
    fail_missing_pct: float = 0.10
    outlier_sigma: float = 5.0
    cache_max_age: timedelta = field(default_factory=lambda: timedelta(hours=24))
    fail_coverage_ratio: float = 0.90
    warn_coverage_ratio: float = 0.95
    min_observations_per_asset: int = 60
    min_common_observations: int = 60
    warn_common_window_ratio: float = 0.90

    def __post_init__(self) -> None:
        if self.max_gap_days <= 0:
            raise ValueError(f"max_gap_days must be positive, got {self.max_gap_days!r}")
        if self.max_stale_days <= 0:
            raise ValueError(f"max_stale_days must be positive, got {self.max_stale_days!r}")
        if not 0.0 <= self.warn_missing_pct <= self.fail_missing_pct <= 1.0:
            raise ValueError(
                "warn_missing_pct/fail_missing_pct must satisfy "
                f"0 <= warn_missing_pct <= fail_missing_pct <= 1, got "
                f"warn={self.warn_missing_pct!r}, fail={self.fail_missing_pct!r}"
            )
        if self.outlier_sigma <= 0.0:
            raise ValueError(f"outlier_sigma must be positive, got {self.outlier_sigma!r}")
        if self.cache_max_age <= timedelta(0):
            raise ValueError(f"cache_max_age must be positive, got {self.cache_max_age!r}")
        if not 0.0 <= self.fail_coverage_ratio <= self.warn_coverage_ratio <= 1.0:
            raise ValueError(
                "fail_coverage_ratio/warn_coverage_ratio must satisfy "
                "0 <= fail_coverage_ratio <= warn_coverage_ratio <= 1 -- note this "
                "ordering is the OPPOSITE direction from warn_missing_pct/"
                "fail_missing_pct above (there 'bad' is high; here 'bad' is low, "
                "since coverage_ratio's good direction is 1.0), got "
                f"fail={self.fail_coverage_ratio!r}, warn={self.warn_coverage_ratio!r}"
            )
        if self.min_observations_per_asset < 0:
            raise ValueError(
                "min_observations_per_asset must be >= 0, got "
                f"{self.min_observations_per_asset!r}"
            )
        if self.min_common_observations < 0:
            raise ValueError(
                "min_common_observations must be >= 0, got "
                f"{self.min_common_observations!r}"
            )
        if not 0.0 <= self.warn_common_window_ratio <= 1.0:
            raise ValueError(
                "warn_common_window_ratio must be in [0.0, 1.0], got "
                f"{self.warn_common_window_ratio!r}"
            )


@dataclass(frozen=True)
class CheckResult:
    """One data-quality check's outcome -- TECH_SPEC.md §4 STAGE 2 OUTPUT.

    `check_id`: one of `REGISTERED_CHECK_IDS`, identifying which check
    produced this result -- referenced by string id (never a bare index)
    so a `DataQualityReport`'s results are self-describing.
    `status`: `CheckStatus.PASS`/`WARN`/`FAIL`.
    `measured_value`: `{ticker: measured statistic}` for every ticker
    this check evaluated -- see this module's docstring for why this is
    a full mapping, not only the offending tickers' values.
    `threshold`: the single numeric threshold this check's status was
    decided against (already resolved from `QualityThresholds` -- a
    plain float, not a re-derivable reference).
    `affected_tickers`: the sorted, deduplicated tuple of tickers whose
    `measured_value` entry crossed `threshold` -- empty for a PASS.
    Never omits a ticker that tripped the check.
    """

    check_id: str
    status: CheckStatus
    measured_value: Mapping[str, float]
    threshold: float
    affected_tickers: tuple[str, ...]

    def __post_init__(self) -> None:
        if len(set(self.affected_tickers)) != len(self.affected_tickers):
            raise ValueError(
                f"CheckResult({self.check_id!r}).affected_tickers contains a "
                f"duplicate: {self.affected_tickers!r}"
            )
        if tuple(sorted(self.affected_tickers)) != tuple(self.affected_tickers):
            raise ValueError(
                f"CheckResult({self.check_id!r}).affected_tickers must be sorted "
                f"(TECH_SPEC.md §7 determinism convention), got "
                f"{self.affected_tickers!r}"
            )
        if bool(self.affected_tickers) and self.status is CheckStatus.PASS:
            raise ValueError(
                f"CheckResult({self.check_id!r}) is PASS but names "
                f"affected_tickers={self.affected_tickers!r} -- a PASS must "
                "never carry an affected ticker"
            )


@dataclass(frozen=True)
class DataQualityReport:
    """Every registered check's outcome, bundled -- TECH_SPEC.md §4 STAGE 2 OUTPUT.

    `results`: exactly `len(REGISTERED_CHECK_IDS)` `CheckResult`s for a
    report produced by `run_registered_checks` -- one per check, always
    present regardless of PASS/WARN/FAIL (see this module's docstring).
    """

    results: tuple[CheckResult, ...]

    @property
    def worst_status(self) -> CheckStatus:
        """The single worst status across every check -- `PASS` if `results` is empty."""
        if not self.results:
            return CheckStatus.PASS
        return max(result.status for result in self.results)

    @property
    def has_failed(self) -> bool:
        """Whether any check produced `FAIL` -- the aggregate STAGE 2 gate signal."""
        return any(result.status is CheckStatus.FAIL for result in self.results)

    def non_passing(self) -> tuple[CheckResult, ...]:
        """Every `CheckResult` whose status is not `PASS`, in registration order."""
        return tuple(result for result in self.results if result.status is not CheckStatus.PASS)

    def for_check(self, check_id: str) -> CheckResult:
        """The single `CheckResult` for `check_id`. Raises `KeyError` if not present."""
        for result in self.results:
            if result.check_id == check_id:
                return result
        raise KeyError(f"no CheckResult for check_id={check_id!r} in this DataQualityReport")


# --- Internal helpers: consecutive-run measurement -------------------------


def _max_true_run(flags: Iterable[bool]) -> int:
    """Length of the longest run of consecutive `True` values in `flags`."""
    longest = 0
    current = 0
    for flag in flags:
        if flag:
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    return longest


def _max_equal_run(values: Iterable[float]) -> int:
    """Length of the longest run of consecutive, identically-valued, non-NaN entries.

    A `NaN` entry breaks any run in progress (it is neither equal nor
    unequal to a genuine price -- it is simply not comparable) and does
    not itself start a new run. Two adjacent non-`NaN` values are
    compared with plain `==` -- a stale/duplicated observation is
    expected to be bit-identical to the prior one, not merely close to
    it (unlike genuine, independently-computed floating-point noise).
    """
    longest = 0
    current = 0
    previous: float | None = None
    for value in values:
        if pd.isna(value):
            previous = None
            current = 0
            continue
        if previous is not None and value == previous:
            current += 1
        else:
            current = 1
        longest = max(longest, current)
        previous = value
    return longest


# --- The six registered checks ----------------------------------------------


def check_no_non_positive_prices(panel: pd.DataFrame) -> CheckResult:
    """FAIL if any ticker has a price observation <= 0.

    TECH_SPEC.md §4 STAGE 2 FAILURE CONDITION: "any non-positive price."
    A price of exactly `0` or negative is never a legitimate observation
    for an adjusted close price. `NaN` (a missing observation, not a
    non-positive one) is excluded from this count -- that is
    `check_missing_observations_within_tolerance`'s and
    `check_no_excessive_consecutive_gap_run`'s concern, not this one's.

    `measured_value[ticker]` is the count of non-positive observations
    for that ticker (`0.0` if none). `threshold` is `0.0` -- any count
    above zero trips the check. `affected_tickers` names every ticker
    with at least one non-positive observation.
    """
    measured: dict[str, float] = {}
    affected: list[str] = []
    for ticker in sorted(str(column) for column in panel.columns):
        series = panel[ticker]
        non_positive_count = float((series.dropna() <= 0).sum())
        measured[ticker] = non_positive_count
        if non_positive_count > 0:
            affected.append(ticker)

    status = CheckStatus.FAIL if affected else CheckStatus.PASS
    return CheckResult(
        check_id=CHECK_NO_NON_POSITIVE_PRICES,
        status=status,
        measured_value=measured,
        threshold=0.0,
        affected_tickers=tuple(sorted(affected)),
    )


def check_no_excessive_consecutive_gap_run(
    panel: pd.DataFrame, thresholds: QualityThresholds
) -> CheckResult:
    """FAIL if any ticker has a run of missing observations longer than `max_gap_days`.

    TECH_SPEC.md §4 STAGE 2 FAILURE CONDITION: "any consecutive-gap run
    longer than `max_gap_days`." A "gap" is a `NaN` (missing) entry in
    that ticker's own column; a "run" is measured in panel rows (see
    this module's docstring for why rows, not literal calendar days).

    `measured_value[ticker]` is that ticker's longest consecutive-gap
    run length (`0.0` if it has no gaps at all). `threshold` is
    `float(thresholds.max_gap_days)`. `affected_tickers` names every
    ticker whose longest run exceeds that threshold.
    """
    measured: dict[str, float] = {}
    affected: list[str] = []
    for ticker in sorted(str(column) for column in panel.columns):
        series = panel[ticker]
        longest_gap = _max_true_run(bool(flag) for flag in series.isna())
        measured[ticker] = float(longest_gap)
        if longest_gap > thresholds.max_gap_days:
            affected.append(ticker)

    status = CheckStatus.FAIL if affected else CheckStatus.PASS
    return CheckResult(
        check_id=CHECK_NO_EXCESSIVE_GAP_RUN,
        status=status,
        measured_value=measured,
        threshold=float(thresholds.max_gap_days),
        affected_tickers=tuple(sorted(affected)),
    )


def check_no_excessive_stale_price_run(
    panel: pd.DataFrame, thresholds: QualityThresholds
) -> CheckResult:
    """FAIL if any ticker has a run of identically-repeated prices longer than `max_stale_days`.

    TECH_SPEC.md §4 STAGE 2 FAILURE CONDITION: "any stale-price run
    longer than `max_stale_days`." A run of `N` consecutive, bit-identical
    non-`NaN` prices in one ticker's own series has run length `N` --
    for a liquid security this signals a data problem, not a genuinely
    flat market (see this module's docstring, WARN check 3).

    `measured_value[ticker]` is that ticker's longest stale-price run
    length (`0.0` for an empty series; `1.0` for a series with no
    repeated adjacent values, since every single observation is trivially
    a "run" of length one). `threshold` is `float(thresholds.max_stale_days)`.
    `affected_tickers` names every ticker whose longest run exceeds it.
    """
    measured: dict[str, float] = {}
    affected: list[str] = []
    for ticker in sorted(str(column) for column in panel.columns):
        series = panel[ticker]
        longest_stale_run = _max_equal_run(float(value) for value in series)
        measured[ticker] = float(longest_stale_run)
        if longest_stale_run > thresholds.max_stale_days:
            affected.append(ticker)

    status = CheckStatus.FAIL if affected else CheckStatus.PASS
    return CheckResult(
        check_id=CHECK_NO_EXCESSIVE_STALE_RUN,
        status=status,
        measured_value=measured,
        threshold=float(thresholds.max_stale_days),
        affected_tickers=tuple(sorted(affected)),
    )


def check_missing_observations_within_tolerance(
    panel: pd.DataFrame, thresholds: QualityThresholds
) -> CheckResult:
    """WARN if any ticker's missing-observation fraction is at or above `warn_missing_pct`.

    TECH_SPEC.md §4 STAGE 2 FAILURE CONDITION: "missing observations
    between `warn_missing_pct` and `fail_missing_pct`." Distinct from
    ticket 2.8's coverage-ratio-vs-lookback check: this one is about gaps
    *within* the data already present in `panel` (a ticker's own `NaN`
    count divided by `len(panel)`, the panel's own row count -- the
    observation grid this particular provider response already has), not
    about how much of the requested lookback window is covered overall.

    **Documented scope caveat**: BUILD_BACKLOG.md ticket 2.5's brief
    explicitly scopes this check under its "WARN checks (3)" list, with
    exactly 3 FAIL checks named separately and this one not among them.
    TECH_SPEC.md §4 STAGE 2's own FAILURE CONDITION table likewise lists
    no separate FAIL condition for "missing observations >=
    `fail_missing_pct`" (that phrase's only appearance is as the WARN
    band's own upper bound). This function therefore only ever produces
    `PASS` or `WARN` -- a missing fraction at or above `fail_missing_pct`
    is still reported as `WARN` (with its true, uncapped `measured_value`
    visible), never escalated to `FAIL` by this check. If a future ticket
    determines a missing-fraction FAIL gate belongs here after all, that
    is a deliberate, separate change to this function, not a silent gap.

    `measured_value[ticker]` is that ticker's missing fraction (`NaN`
    count / `len(panel)`, `0.0` if `panel` has no rows). `threshold` is
    `float(thresholds.warn_missing_pct)`. `affected_tickers` names every
    ticker at or above it.
    """
    total_rows = len(panel)
    measured: dict[str, float] = {}
    affected: list[str] = []
    for ticker in sorted(str(column) for column in panel.columns):
        missing_count = float(panel[ticker].isna().sum())
        missing_pct = missing_count / total_rows if total_rows > 0 else 0.0
        measured[ticker] = missing_pct
        if missing_pct >= thresholds.warn_missing_pct:
            affected.append(ticker)

    status = CheckStatus.WARN if affected else CheckStatus.PASS
    return CheckResult(
        check_id=CHECK_MISSING_OBSERVATIONS_WITHIN_TOLERANCE,
        status=status,
        measured_value=measured,
        threshold=float(thresholds.warn_missing_pct),
        affected_tickers=tuple(sorted(affected)),
    )


def check_no_excessive_daily_return_outlier(
    panel: pd.DataFrame, thresholds: QualityThresholds
) -> CheckResult:
    """WARN if any ticker has a daily return more than `outlier_sigma` from its own mean.

    TECH_SPEC.md §4 STAGE 2 FAILURE CONDITION: "daily return magnitude
    beyond `outlier_sigma`." Daily simple returns are computed locally
    (`Series.pct_change(fill_method=None)`, mirroring
    `domain/analytics.py`'s `daily_simple_returns` -- never
    forward-filling a missing price into a fabricated return) and
    z-scored against that *same ticker's own* sample mean/standard
    deviation (`ddof=1`) -- never a cross-ticker or panel-wide
    statistic.

    A ticker with fewer than 2 valid returns, or whose returns have zero
    sample variance (every return identical), has an undefined z-score;
    both are treated as "no outlier detected" (`measured_value=0.0`)
    rather than raising or dividing by zero -- an all-identical return
    series is definitionally not an outlier relative to itself.

    `measured_value[ticker]` is that ticker's largest `|z-score|` across
    its own return series. `threshold` is `float(thresholds.outlier_sigma)`.
    `affected_tickers` names every ticker whose largest `|z-score|`
    strictly exceeds it.
    """
    measured: dict[str, float] = {}
    affected: list[str] = []
    for ticker in sorted(str(column) for column in panel.columns):
        returns = panel[ticker].pct_change(fill_method=None).dropna()
        if len(returns) < 2:
            measured[ticker] = 0.0
            continue

        mean = float(returns.mean())
        std = float(returns.std(ddof=1))
        if std == 0.0 or not math.isfinite(std):
            measured[ticker] = 0.0
            continue

        z_scores = (returns - mean).abs() / std
        max_abs_z = float(z_scores.max())
        measured[ticker] = max_abs_z
        if max_abs_z > thresholds.outlier_sigma:
            affected.append(ticker)

    status = CheckStatus.WARN if affected else CheckStatus.PASS
    return CheckResult(
        check_id=CHECK_NO_EXCESSIVE_RETURN_OUTLIER,
        status=status,
        measured_value=measured,
        threshold=float(thresholds.outlier_sigma),
        affected_tickers=tuple(sorted(affected)),
    )


def check_cache_not_stale(
    panel: pd.DataFrame, provenance: DataProvenance, thresholds: QualityThresholds
) -> CheckResult:
    """WARN if `provenance.cache_age` exceeds `thresholds.cache_max_age`.

    TECH_SPEC.md §4 STAGE 2 FAILURE CONDITION: "cache served older than
    `cache_max_age`." Consumes `DataProvenance.cache_hit`/`.cache_age`
    (ticket 2.4, `adapters/cache.py`'s `CachingPriceProvider`) for the
    first time in this codebase -- closing the open thread ticket 2.4's
    reviewer flagged (`IMPLEMENTATION_STATE.md` Known Item 7).

    Unlike every other check in this module, cache staleness is a
    whole-request property, not a per-ticker one -- one cache entry
    backs the entire panel (`adapters/cache.py`'s cache-key design), so
    there is no per-ticker staleness to measure independently.
    `measured_value` therefore holds a single descriptive entry,
    `{"cache_age_seconds": <float>}`, rather than one entry per ticker.
    On WARN, `affected_tickers` names *every* ticker in `panel` -- since
    staleness genuinely applies to the whole panel uniformly, naming
    every ticker is the honest reading of "which tickers are affected",
    not an arbitrary/empty placeholder for a whole-panel condition.

    `provenance.cache_hit is None` or `.cache_age is None` (a provider
    that was never wrapped in `CachingPriceProvider`) is not itself a
    defect -- there is nothing to check, so this returns `PASS` with an
    empty `measured_value` and empty `affected_tickers`, never a
    fabricated staleness figure.
    """
    if provenance.cache_hit is None or provenance.cache_age is None:
        return CheckResult(
            check_id=CHECK_CACHE_NOT_STALE,
            status=CheckStatus.PASS,
            measured_value={},
            threshold=thresholds.cache_max_age.total_seconds(),
            affected_tickers=(),
        )

    age_seconds = provenance.cache_age.total_seconds()
    threshold_seconds = thresholds.cache_max_age.total_seconds()
    is_stale = provenance.cache_age > thresholds.cache_max_age

    status = CheckStatus.WARN if is_stale else CheckStatus.PASS
    affected = tuple(sorted(str(column) for column in panel.columns)) if is_stale else ()

    return CheckResult(
        check_id=CHECK_CACHE_NOT_STALE,
        status=status,
        measured_value={"cache_age_seconds": age_seconds},
        threshold=threshold_seconds,
        affected_tickers=affected,
    )


# --- The registry runner ----------------------------------------------------


def run_registered_checks(
    panel: pd.DataFrame,
    provenance: DataProvenance,
    thresholds: QualityThresholds | None = None,
) -> DataQualityReport:
    """Run every registered check against `panel`/`provenance` and bundle the results.

    TECH_SPEC.md §4 STAGE 2 PROCESS: "run every registered data-quality
    check." Runs all six checks this ticket owns (see this module's
    docstring for the checks explicitly deferred to other tickets) and
    returns a `DataQualityReport` of exactly `len(REGISTERED_CHECK_IDS)`
    (six) `CheckResult`s, in `REGISTERED_CHECK_IDS` order, always -- a
    passing check's result is still present, with `status=PASS`.

    `thresholds` defaults to `QualityThresholds()`'s documented defaults
    if not supplied.
    """
    resolved_thresholds = thresholds if thresholds is not None else QualityThresholds()

    results = (
        check_no_non_positive_prices(panel),
        check_no_excessive_consecutive_gap_run(panel, resolved_thresholds),
        check_no_excessive_stale_price_run(panel, resolved_thresholds),
        check_missing_observations_within_tolerance(panel, resolved_thresholds),
        check_no_excessive_daily_return_outlier(panel, resolved_thresholds),
        check_cache_not_stale(panel, provenance, resolved_thresholds),
    )
    return DataQualityReport(results=results)


# =============================================================================
# BUILD_BACKLOG.md ticket 2.7 -- `HistoryCoverageReport`
# =============================================================================
#
# TECH_SPEC.md §4 STAGE 2 PROCESS: "...record each security's first
# available observation, inception relative to the requested lookback,
# observation count and coverage ratio...". OUTPUT: "`HistoryCoverageReport`
# (per ticker: first/last observation, inception-vs-lookback flag,
# observations available, coverage ratio)". Acceptance criterion:
# "Reported for every ticker on every run, including passing ones."
#
# --- Scope: purely descriptive, no PASS/WARN/FAIL ---------------------------
#
# This is deliberately NOT a `CheckResult`/`CheckStatus`-shaped thing, and
# does not decide anything. TECH_SPEC.md §4's own governing callout for
# this exact concept: "Inception is reported, not punished. A security
# whose inception falls inside the requested lookback is not an automatic
# FAIL. Its inception and available history are reported, and the outcome
# is decided by the explicit coverage and minimum-observation thresholds
# above." Applying `fail_coverage_ratio`/`warn_coverage_ratio`/
# `min_observations_per_asset` to what is computed below is ticket 2.8's
# job ("Coverage-threshold decision logic"), not built in this codebase
# yet. `TickerCoverage`/`HistoryCoverageReport` below carry no status
# field at all -- a future ticket 2.8 consumes this report's numbers and
# produces its own `CheckResult`(s) from them.
#
# --- Design: where this lives ------------------------------------------------
#
# Extends this module rather than adding a new file, mirroring ticket
# 2.3's pattern of extending an existing port/module for a closely
# related STAGE 2 concept: TECH_SPEC.md §4 STAGE 2's OUTPUT row lists
# `HistoryCoverageReport` immediately alongside `DataQualityReport` as a
# sibling STAGE 2 output, and this module already holds the
# quality-adjacent frozen-dataclass-report idiom (`CheckResult`,
# `DataQualityReport`) this section reuses.
#
# --- Design: `coverage_ratio`'s exact formula --------------------------------
#
# The spec states the *principle* (inception-aware; never punish a young
# security for not existing before it did) but not the arithmetic. Chosen
# here, precisely:
#
#   eligible window = [max(first_observation, as_of - lookback), as_of]
#
# i.e. the window is bounded on the early side by whichever is later --
# the ticker's own first observation, or the requested lookback's start
# -- and bounded on the late side by `as_of` itself (NOT by the ticker's
# own `last_observation`). This is a deliberate choice: bounding by
# `as_of` means a security that stopped trading (delisted) partway
# through the requested window shows a `coverage_ratio` measurably below
# 1.0 -- it genuinely does not have current data up to `as_of`, and that
# is real, useful information for ticket 2.8's threshold decision to see.
# Bounding by `last_observation` instead would let a delisted security's
# ratio silently read as "complete" simply because it stopped being
# measured against any window it no longer has data in, which would mask
# exactly the kind of silent problem TECH_SPEC.md §9 ("fail loudly, never
# degrade silently into plausible wrong output") warns against. A young,
# still-listed security's ratio is unaffected by this choice, since its
# `last_observation` and `as_of` coincide in the normal case.
#
# Expected observation count over that eligible window is the count of
# *holiday-aware* business days in `[window_start, window_end]` inclusive:
# `pandas.bdate_range(start=window_start, end=window_end,
# freq=_HOLIDAY_AWARE_TRADING_DAY)`, where `_HOLIDAY_AWARE_TRADING_DAY =
# CustomBusinessDay(calendar=_NYSEApproximateHolidayCalendar())`
# (module-level constant, defined once, referenced here). Plain
# weekday-only `pandas.bdate_range` (no `freq=`) counts Monday-Friday
# only and ignores market holidays entirely -- Christmas, Thanksgiving,
# MLK Day, etc. that fall on a weekday are still counted as "expected"
# observations under that formula, which would make *every* genuinely
# complete real ticker (whose provider legitimately has no observation on
# those closed days) score `coverage_ratio` measurably, systematically
# below `1.0` -- not because of any real data-quality problem, but purely
# from the calendar-grid mismatch.
#
# --- Revision history on this calendar (read before changing it again) ------
#
# Round 1 used `CustomBusinessDay(calendar=USFederalHolidayCalendar())`
# directly. That closed the weekday-only gap above, but introduced a new
# one in the opposite direction: `USFederalHolidayCalendar.rules`
# includes `USColumbusDay` and a `nearest_workday`-observed Veterans Day
# rule, and **neither is an NYSE market closure** -- the stock market
# trades normally on both days. Any eligible window spanning either date,
# for a ticker with genuine, complete data on it (the normal case, not an
# edge case), produced `expected_observation_count` *undercounting* the
# true number of tradable days, so `observation_count` could legitimately
# exceed it -- `coverage_ratio > 1.0`. Round 2 had separately added a
# `TickerCoverage.__post_init__` invariant rejecting any ratio outside
# `[0.0, 1.0]`. Combined, a clean, fully-covered ticker whose window
# spanned Columbus Day or Veterans Day made the whole
# `build_history_coverage_report` call raise `ValueError` -- silently
# aborting the report for every ticker in that run, not just the one with
# the calendar-mismatch artifact. This revision (round 3) fixes both
# sides of that interaction. See CLAUDE.md/TECH_SPEC.md §9 ("fail loudly,
# never degrade silently") -- crashing the whole report over a proxy
# calendar's own inaccuracy is not "failing loudly" about anything real;
# it is a false alarm that happens to be shaped like a crash.
#
# **Fix, part 1 -- `_NYSEApproximateHolidayCalendar`**: a custom
# `AbstractHolidayCalendar` whose `rules` are `USFederalHolidayCalendar`'s
# own rules with the two non-market-closure holidays filtered out by
# name (`"Columbus Day"`, `"Veterans Day"` -- matching
# `pandas.tseries.holiday.USFederalHolidayCalendar.rules`'s own
# `Holiday.name` values; filtering the existing list rather than
# hand-reconstructing the other nine rules avoids duplicating pandas' own
# holiday-date arithmetic). Excluded from the expected count (genuine
# NYSE closures, kept): New Year's Day, Martin Luther King Jr. Day,
# Washington's Birthday/Presidents' Day, Memorial Day, Juneteenth,
# Independence Day, Labor Day, Thanksgiving Day, Christmas Day -- nine
# holidays. Deliberately *not* excluded, because the market trades
# normally on both: Columbus Day, Veterans Day.
#
# **Honest limitation, stated plainly**: this is still a proxy, not a
# genuine NYSE trading calendar, and still has a known, disclosed gap in
# the *other* direction -- NYSE also observes Good Friday (a market
# closure) which is not a US federal holiday at all, so it is not in
# `_NYSEApproximateHolidayCalendar` and is not excluded from the expected
# count. A ticker with a window spanning Good Friday and no data on it
# (the correct, honest behaviour for a real closure) will therefore read
# `coverage_ratio` marginally below what a genuine NYSE calendar would
# show -- a residual *undercount* of true coverage, not an overcount. This
# is a deliberately deferred gap, not silently overlooked: Good Friday is
# Easter-relative and meaningfully more involved to compute correctly
# than a name-based filter of already-existing rules, and this ticket is
# scoped "S" effort. Unlike the Columbus Day/Veterans Day defect this
# revision fixes, an unaddressed Good Friday gap is safe left as-is: it
# can only ever push `coverage_ratio` down, and part 2 below (the clamp)
# is specifically what makes any *upward* calendar mismatch safe --
# nothing about this residual gap can reach `> 1.0` or crash anything. A
# future ticket can close it with a genuine NYSE trading calendar if
# needed; this module's own ticket-2.5 "gap/stale runs measured in panel
# rows, not calendar days" note above is the same tone/rigor precedent
# for disclosing a simplification rather than pretending exactness.
#
# Sanity check against `domain.conventions.TRADING_DAYS` (`== 252`, the
# annualisation factor for the actual ~252 US trading days/year): a full
# calendar year (2024-01-01 through 2024-12-31) of
# `CustomBusinessDay(calendar=_NYSEApproximateHolidayCalendar())` dates
# lands at 253 (262 plain weekdays in 2024, minus the 9 holidays this
# calendar still excludes) -- within two days of `TRADING_DAYS.value`,
# and closer to the true ~251 NYSE trading days 2024 actually had than
# the ~262 a plain weekday-only count would give, though no longer as
# close a match as round 1's (now-incorrect) 251 figure, precisely
# because Columbus Day and Veterans Day are correctly no longer treated
# as closures. This is expected and correct: the earlier "closer" number
# was closer for the wrong reason (two closures counted that never
# happen).
#
#   raw_ratio = observation_count / expected_observation_count
#   coverage_ratio = min(1.0, raw_ratio)
#
# computed over the *eligible* window above -- never over the full
# requested `lookback` -- which is what makes AC-11's case work: a young
# security with dense, complete history from its own inception onward
# scores `coverage_ratio` at or near `1.0`, exactly because the
# denominator itself only counts days it could possibly have data on.
#
# **Fix, part 2 -- the `min(1.0, ...)` clamp, and why it is correct (not
# just defensive)**: `expected_observation_count` is always an
# *approximation* of the true tradable-day count (see the disclosed Good
# Friday gap above, and the Columbus Day/Veterans Day defect this
# revision fixes for one direction of that approximation). A raw ratio
# above `1.0` can only mean the *expected* side undercounted relative to
# genuine, real data the ticker legitimately has -- that is a
# proxy-calendar limitation, not evidence of anything wrong with the
# ticker. A ticker with a full, genuinely-observed history must still
# read as "fully covered" (`1.0`), never crash the run, and never produce
# a numerically confusing `>1.0` figure that would mean nothing
# meaningful to a reader or to ticket 2.8's threshold comparisons. The
# clamp is applied unconditionally, every time, *before*
# `TickerCoverage` is constructed -- not only when a specific known
# holiday triggers it -- so this finding class (a proxy-calendar artifact
# aborting the whole report) can never recur from any future direction
# of calendar mismatch, known or not yet discovered.
#
# This changes what `TickerCoverage.__post_init__`'s own
# `0.0 <= coverage_ratio <= 1.0` invariant (added in round 2) now means:
# with this clamp in place, the registry's own computation below can
# never itself construct a `TickerCoverage` with a ratio outside that
# range -- the invariant can no longer be tripped by any calendar-mismatch
# artifact, current or future. It remains in `__post_init__` as a
# **backstop against a genuine construction bug**: a future caller
# building a `TickerCoverage` directly (bypassing this function) with a
# bad/uncomputed ratio, e.g. a hand-rolled value, a refactor that forgets
# the clamp, or a new code path added later that doesn't route through
# `build_history_coverage_report` at all. It is deliberately still a hard
# `raise`, not a second, redundant clamp -- a `TickerCoverage` constructed
# directly with an out-of-range ratio is a programming error to catch
# loudly, whereas a raw ratio computed *by this registry* from real
# `panel` data is never itself a programming error, only ever a proxy-
# calendar limitation, and is therefore clamped, not rejected.
#
# --- Design: the zero-expected-observations edge case -----------------------
#
# If `window_start > window_end`, or the two dates enclose no business
# day at all (e.g. a single-day window that happens to fall on a
# weekend), `expected_observation_count` is `0`. Dividing by that would
# raise `ZeroDivisionError`. Chosen behaviour, for a ticker that has at
# least one real observation: `coverage_ratio = 1.0` -- a vacuously empty
# eligible window has nothing left to be incomplete about, and the
# ticker's own non-empty history is proof it is not simply absent. This
# is distinct from a ticker with genuinely *zero* observations at all
# (see immediately below), which is never reported as vacuously complete.
# This edge case's `1.0` is already within range and is unaffected by
# the `min(1.0, ...)` clamp above -- both simply agree here.
#
# --- Design: a ticker with zero observations at all --------------------------
#
# `first_observation`/`last_observation` are `None` only for a ticker
# with zero non-`NaN` observations anywhere in `panel` for its column.
# Per this port's own discipline (`domain/market_data.py`'s
# `PriceProvider.get_price_history` docstring; `adapters/fixtures.py`'s
# `UnknownFixtureTickerError`; `adapters/market_data.py`'s
# `UnresolvableTickerError`), a ticker this codebase's concrete
# `PriceProvider` adapters cannot resolve/fetch never reaches `panel` at
# all -- it raises before returning. An all-`NaN` column for a
# *requested* ticker is therefore not expected to occur via either
# adapter built so far. It is nonetheless handled explicitly here, not
# assumed impossible, consistent with this project's "fail loudly, never
# silently misreport" discipline (TECH_SPEC.md §9): `observation_count=0`,
# `inception_within_lookback=True` (there is no observed inception date
# at all, so it cannot be said to have existed before the lookback
# window's start -- the most literal, non-fabricated reading), and
# `coverage_ratio=0.0` (never `1.0` -- a ticker with genuinely zero
# observations must never be reported as vacuously "complete"; `0.0`
# is the only honest value when there is data to have and none was
# found).

# The two `USFederalHolidayCalendar.rules` holidays that are not genuine
# NYSE market closures -- see this section's "Revision history on this
# calendar" design note above for why these, specifically, are excluded
# from `_NYSEApproximateHolidayCalendar` below. Matched by `Holiday.name`
# (pandas' own rule-naming for these two entries).
_NON_MARKET_FEDERAL_HOLIDAY_NAMES = frozenset({"Columbus Day", "Veterans Day"})


class _NYSEApproximateHolidayCalendar(AbstractHolidayCalendar):
    """`USFederalHolidayCalendar`'s rules, minus the ones the market doesn't observe.

    Still a proxy, not a genuine NYSE trading calendar -- see this
    section's design notes (above) for the full reasoning, including the
    disclosed, still-outstanding Good Friday gap. Built by filtering
    `USFederalHolidayCalendar.rules` (not hand-reconstructing them) so
    this stays in sync with pandas' own federal-holiday date arithmetic
    for the nine holidays it does keep.
    """

    rules = [
        rule
        for rule in USFederalHolidayCalendar.rules
        if rule.name not in _NON_MARKET_FEDERAL_HOLIDAY_NAMES
    ]


# Defined once, referenced by identity (this module's own established
# discipline -- see the `CHECK_*` ids above) -- the holiday-aware
# business-day offset `build_history_coverage_report` passes to
# `pandas.bdate_range` as `freq=`. See this section's design notes
# (immediately above) for what it does and does not account for.
_HOLIDAY_AWARE_TRADING_DAY = CustomBusinessDay(calendar=_NYSEApproximateHolidayCalendar())


@dataclass(frozen=True)
class TickerCoverage:
    """One ticker's history-coverage record -- TECH_SPEC.md §4 STAGE 2 OUTPUT.

    See this module's ticket-2.7 design notes (immediately above) for the
    full reasoning behind `coverage_ratio`'s formula and edge cases. This
    type is purely descriptive -- it carries no PASS/WARN/FAIL status;
    deciding one from these numbers is ticket 2.8's job.

    - `ticker`: the ticker symbol this record describes.
    - `first_observation` / `last_observation`: this ticker's own first
      and last non-`NaN` observation dates present in the panel. Both
      `None` only for a ticker with zero observations at all (see this
      module's design notes for why that should be structurally
      unreachable via this codebase's concrete `PriceProvider` adapters,
      and why it is handled explicitly regardless).
    - `observation_count`: count of this ticker's own non-`NaN`
      observations in the panel (`0` for a ticker with none).
    - `inception_within_lookback`: `True` if `first_observation` falls
      strictly after the requested lookback's start date
      (`as_of - lookback`) -- i.e. this security did not exist for the
      full requested window. Per AC-11 (MVP_SPEC.md) and TECH_SPEC.md
      §4's "inception is reported, not punished" callout, this is a
      reported fact, never itself a FAIL.
    - `coverage_ratio`: `observation_count` divided by the expected,
      holiday-aware business-day observation count over this ticker's own
      *eligible* window (see this module's design notes) -- inception-
      aware, so a young, densely-observed security is not penalised for
      its youth. `build_history_coverage_report` clamps this to
      `min(1.0, raw_ratio)` before constructing this object -- see this
      module's "Fix, part 2" design note for why a raw ratio above `1.0`
      is a proxy-calendar limitation, never a reason to raise. Constrained
      to `[0.0, 1.0]` -- see `__post_init__`.
    """

    ticker: str
    first_observation: date | None
    last_observation: date | None
    observation_count: int
    inception_within_lookback: bool
    coverage_ratio: float

    def __post_init__(self) -> None:
        if self.observation_count < 0:
            raise ValueError(
                f"TickerCoverage({self.ticker!r}).observation_count must be "
                f">= 0, got {self.observation_count!r}"
            )
        if (self.first_observation is None) != (self.last_observation is None):
            raise ValueError(
                f"TickerCoverage({self.ticker!r}): first_observation and "
                "last_observation must both be None or both be set, got "
                f"first={self.first_observation!r}, last={self.last_observation!r}"
            )
        if (
            self.first_observation is not None
            and self.last_observation is not None
            and self.first_observation > self.last_observation
        ):
            raise ValueError(
                f"TickerCoverage({self.ticker!r}): first_observation "
                f"({self.first_observation!r}) is after last_observation "
                f"({self.last_observation!r})"
            )
        if not 0.0 <= self.coverage_ratio <= 1.0:
            # Backstop against a genuine construction bug, not a check the
            # registry's own computation can trigger: build_history_coverage_
            # report() clamps to min(1.0, raw_ratio) before constructing any
            # TickerCoverage (this module's "Fix, part 2" design note), so a
            # ratio out of range here means a caller built a TickerCoverage
            # directly (bypassing that function) with a bad/uncomputed value
            # -- e.g. a hand-rolled ratio, or a future refactor that forgets
            # the clamp -- not a proxy-calendar artifact. That is a
            # programming error worth raising loudly on, unlike a raw ratio
            # computed by the registry itself from real panel data, which is
            # never rejected here, only clamped before it ever arrives.
            raise ValueError(
                f"TickerCoverage({self.ticker!r}).coverage_ratio must be "
                f"in [0.0, 1.0], got {self.coverage_ratio!r}"
            )


@dataclass(frozen=True)
class HistoryCoverageReport:
    """Every requested ticker's `TickerCoverage`, bundled -- TECH_SPEC.md §4 STAGE 2 OUTPUT.

    `coverage`: `{ticker: TickerCoverage}` for every ticker in the panel
    `build_history_coverage_report` was run against. Acceptance criterion
    (ticket 2.7): "Reported for every ticker on every run, including
    passing ones" -- `build_history_coverage_report` populates one entry
    per panel column, always, regardless of how clean or problematic that
    ticker's history is.
    """

    coverage: Mapping[str, TickerCoverage]

    @property
    def tickers(self) -> tuple[str, ...]:
        """Every ticker named in this report, sorted."""
        return tuple(sorted(self.coverage))

    def for_ticker(self, ticker: str) -> TickerCoverage:
        """The single `TickerCoverage` for `ticker`. Raises `KeyError` if not present."""
        try:
            return self.coverage[ticker]
        except KeyError:
            raise KeyError(
                f"no TickerCoverage for ticker={ticker!r} in this HistoryCoverageReport"
            ) from None


def build_history_coverage_report(
    panel: pd.DataFrame, as_of: date, lookback: timedelta
) -> HistoryCoverageReport:
    """Build one `TickerCoverage` per column in `panel`.

    TECH_SPEC.md §4 STAGE 2 PROCESS: "record each security's first
    available observation, inception relative to the requested lookback,
    observation count and coverage ratio." See this module's ticket-2.7
    design notes for the full reasoning behind the `coverage_ratio`
    formula and its edge cases.

    `panel` is the ticker-labelled price panel (as returned in a
    `PriceHistoryResult.panel`, per `domain/market_data.py`) -- one
    column per requested ticker. `as_of` and `lookback` are the same
    explicit request values the panel was retrieved for (never
    re-derived from `today()`, per TECH_SPEC.md §8).

    Iterates tickers in sorted order (this module's established
    `sorted(...)` convention for deterministic ticker iteration, per its
    six existing check functions above), and returns exactly one
    `TickerCoverage` per panel column, always -- a ticker with a clean,
    unremarkable, fully-passing history is included exactly like any
    other, satisfying this ticket's "including passing ones" acceptance
    criterion.
    """
    lookback_start = as_of - lookback
    coverage: dict[str, TickerCoverage] = {}

    for ticker in sorted(str(column) for column in panel.columns):
        observed = panel[ticker].dropna()

        if observed.empty:
            # See this module's "a ticker with zero observations at all"
            # design note for the reasoning behind every value below.
            coverage[ticker] = TickerCoverage(
                ticker=ticker,
                first_observation=None,
                last_observation=None,
                observation_count=0,
                inception_within_lookback=True,
                coverage_ratio=0.0,
            )
            continue

        observation_dates = pd.DatetimeIndex(observed.index)
        first_observation = observation_dates.min().date()
        last_observation = observation_dates.max().date()
        observation_count = int(len(observed))
        inception_within_lookback = first_observation > lookback_start

        window_start = max(first_observation, lookback_start)
        window_end = as_of
        expected_observation_count = (
            len(
                pd.bdate_range(
                    start=window_start,
                    end=window_end,
                    freq=_HOLIDAY_AWARE_TRADING_DAY,
                )
            )
            if window_start <= window_end
            else 0
        )

        # min(1.0, ...): a raw ratio above 1.0 can only mean the *expected*
        # side undercounted relative to genuine, real data this ticker
        # legitimately has -- a proxy-calendar limitation (see this
        # module's "Fix, part 2" design note), never evidence of anything
        # wrong with the ticker. Clamped here, unconditionally, before
        # TickerCoverage is ever constructed, so this can never raise
        # TickerCoverage.__post_init__'s coverage_ratio invariant and can
        # never abort the report for any ticker.
        coverage_ratio = (
            1.0
            if expected_observation_count == 0
            else min(1.0, observation_count / expected_observation_count)
        )

        coverage[ticker] = TickerCoverage(
            ticker=ticker,
            first_observation=first_observation,
            last_observation=last_observation,
            observation_count=observation_count,
            inception_within_lookback=inception_within_lookback,
            coverage_ratio=coverage_ratio,
        )

    return HistoryCoverageReport(coverage=coverage)


# =============================================================================
# BUILD_BACKLOG.md ticket 2.8 -- Coverage-threshold decision logic
# =============================================================================
#
# TECH_SPEC.md §4 STAGE 2 FAILURE CONDITION table (the exact two clauses
# implemented below): "FAIL: ... any ticker whose coverage ratio falls
# below `fail_coverage_ratio` * any ticker whose observation count falls
# below `min_observations_per_asset` ... WARN: coverage ratio between
# `warn_coverage_ratio` and `fail_coverage_ratio` ... a security whose
# inception date falls inside the requested lookback window but which
# still meets the coverage and observation thresholds ...". Governing
# callout: "Inception is reported, not punished. A security whose
# inception falls inside the requested lookback is not an automatic
# FAIL. ... A young ETF with dense, clean history over a shorter window
# may legitimately PASS or WARN; a security with sparse history fails on
# coverage, not on age. Either way it is never silently dropped
# (AC-11)." MVP_SPEC.md AC-11: "A security whose inception falls inside
# the lookback is reported with its available history, and its
# PASS/WARN/FAIL outcome follows the configured coverage and
# minimum-observation thresholds -- never an automatic failure and never
# a silent drop."
#
# --- Scope: consumes ticket 2.7's report, never `inception_within_lookback` -
#
# Both checks below take a `HistoryCoverageReport` (ticket 2.7) as input,
# never a raw panel -- `coverage_ratio`/`observation_count` are already
# computed there; this ticket only applies explicit thresholds to numbers
# that already exist. Neither check below reads
# `TickerCoverage.inception_within_lookback` at all -- that flag exists
# purely so a human, or a future explanation stage, can see *why* a
# ticker's coverage looks the way it does; it is never itself a decision
# input here. This is the literal mechanism by which "inception is
# reported, not punished" holds: there is no code path from
# `inception_within_lookback` to either check's `status`.
#
# --- Design: two checks, not one combined check ------------------------------
#
# TECH_SPEC.md's FAILURE CONDITION table states the coverage-ratio band
# and the minimum-observation floor as two textually distinct FAIL
# bullets, with the ratio band additionally carrying its own WARN band.
# `CheckResult` (ticket 2.5, unmodified here) carries exactly one
# `threshold: float` per result. The ratio rule alone already needs two
# threshold values (`fail_coverage_ratio`, `warn_coverage_ratio`);
# folding the minimum-observation floor's own, differently-scaled
# threshold (`min_observations_per_asset`, a raw count, not a ratio)
# into the *same* `CheckResult` would need a third scalar with no field
# to hold it, and would conflate two numerically incomparable
# quantities under one `threshold`. Two checks, each owning its own
# single, well-defined threshold, is the design that fits
# `CheckResult`'s existing, unmodified shape without stretching it --
# mirroring ticket 2.5's own one-condition-per-check granularity (its
# six checks each own exactly one threshold quantity).
#
# The ratio rule's own two-band shape (`fail_coverage_ratio`,
# `warn_coverage_ratio`) is still represented as a *single* `CheckResult`
# (`check_coverage_ratio_meets_threshold`), not split further, because it
# is genuinely one rule about one measured quantity
# (`coverage_ratio`) with three possible outcomes -- unlike the
# observation-count floor, which is a wholly separate quantity.
# `CheckResult.threshold` is set to `fail_coverage_ratio` (the more
# severe, FAIL-defining boundary); `warn_coverage_ratio` is not itself
# representable in that single scalar field and is documented here
# instead -- precedented by ticket 2.5's own
# `check_missing_observations_within_tolerance`, whose `CheckResult` also
# carries only one of `QualityThresholds`' two related fields
# (`warn_missing_pct`, not `fail_missing_pct`). A caller holding the same
# `QualityThresholds` object already has `warn_coverage_ratio` directly
# available; nothing is lost, only not duplicated onto the result.
#
# --- Design: NOT folded into `run_registered_checks` -------------------------
#
# `run_registered_checks`'s signature (`panel`, `provenance`,
# `thresholds`) has no way to receive a `HistoryCoverageReport` -- that
# report is itself built from `panel`/`as_of`/`lookback` by
# `build_history_coverage_report` (ticket 2.7), a separate call a caller
# must already have made before either check below can run at all.
# Extending `run_registered_checks` to also accept a
# `HistoryCoverageReport` would change an existing, already-reviewed
# function's contract (four review cycles' worth of scrutiny on this
# exact module, per `IMPLEMENTATION_STATE.md`) for a capability a
# not-yet-built STAGE 2 pipeline-assembly ticket will need to wire up
# regardless -- it must call `build_history_coverage_report` itself
# before it can call anything downstream of it, so there is no call site
# today that could pass a real `HistoryCoverageReport` into
# `run_registered_checks` even if its signature grew one.
# `run_registered_checks`, `REGISTERED_CHECK_IDS` (whose own tests assert
# `len(...) == 6` and an exact iteration order), `CheckStatus`,
# `CheckResult`, and `DataQualityReport` are therefore all left
# completely unmodified by this ticket. The narrower, more conservative
# option is chosen instead:
# `check_coverage_ratio_meets_threshold`/`check_minimum_observations_per_asset`
# are standalone, separately callable functions, plus
# `run_coverage_threshold_checks` -- a small, NEW bundler mirroring
# `run_registered_checks`'s own "bundle every registered result into one
# `DataQualityReport`" shape, scoped to exactly these two checks under
# its own new `COVERAGE_THRESHOLD_CHECK_IDS` tuple (deliberately separate
# from, and never merged into, `REGISTERED_CHECK_IDS`). A future
# pipeline-wiring ticket calls both `run_registered_checks` and
# `run_coverage_threshold_checks` alongside each other and combines their
# `DataQualityReport`s (e.g. by concatenating `.results`).
#
# --- Design: per-ticker "worse of the two" combination -----------------------
#
# This ticket's own brief: "A ticker's overall status ... is the worse of
# the two (FAIL if either rule fails it; else WARN if the coverage-ratio
# rule warns it; else PASS)." This combination is a property of *reading
# both `CheckResult`s together for one ticker*, not a third, merged
# `CheckResult` -- exactly how `DataQualityReport.worst_status` already
# combines multiple `CheckResult`s' severities via `max(...)` over
# `CheckStatus` (an `IntEnum`, `PASS < WARN < FAIL` by construction, per
# this module's own ticket-2.5 design note). For one ticker `t` and the
# two `CheckResult`s `ratio_result`/`obs_result` produced by
# `run_coverage_threshold_checks`:
#
#   ratio_status(t) = FAIL   if t in ratio_result.affected_tickers and
#                              ratio_result.measured_value[t] < thresholds.fail_coverage_ratio
#                     WARN   elif t in ratio_result.affected_tickers
#                     PASS   otherwise
#   obs_status(t)   = FAIL   if t in obs_result.affected_tickers else PASS
#   overall(t)      = max(ratio_status(t), obs_status(t))   # CheckStatus ordering
#
# `tests/test_coverage_threshold_checks.py` proves this combination
# directly for a matrix of PASS/WARN/FAIL cases -- see that file's own
# module docstring.

CHECK_COVERAGE_RATIO_MEETS_THRESHOLD = "coverage_ratio_meets_threshold"
CHECK_MIN_OBSERVATIONS_PER_ASSET = "min_observations_per_asset"

COVERAGE_THRESHOLD_CHECK_IDS: tuple[str, ...] = (
    CHECK_COVERAGE_RATIO_MEETS_THRESHOLD,
    CHECK_MIN_OBSERVATIONS_PER_ASSET,
)


def check_coverage_ratio_meets_threshold(
    report: HistoryCoverageReport, thresholds: QualityThresholds
) -> CheckResult:
    """FAIL/WARN/PASS a ticker by its `TickerCoverage.coverage_ratio` alone -- never by age.

    TECH_SPEC.md §4 STAGE 2 FAILURE CONDITION: "any ticker whose coverage
    ratio falls below `fail_coverage_ratio`" (FAIL); "coverage ratio
    between `warn_coverage_ratio` and `fail_coverage_ratio`" (WARN).
    Exact boundary semantics, per ticket 2.8's own brief:

      coverage_ratio <  fail_coverage_ratio                       -> FAIL
      fail_coverage_ratio <= coverage_ratio < warn_coverage_ratio  -> WARN
      coverage_ratio >= warn_coverage_ratio                        -> PASS

    i.e. a ratio exactly equal to `fail_coverage_ratio` is WARN, not
    FAIL; a ratio exactly equal to `warn_coverage_ratio` is PASS, not
    WARN. This function never reads `TickerCoverage.
    inception_within_lookback` -- see this section's own design notes for
    why that flag must never itself be a decision input (AC-11).

    `measured_value[ticker]` is that ticker's own `coverage_ratio`, for
    every ticker in `report` (never omitted, per AC-11's "never a silent
    drop"). `threshold` is `thresholds.fail_coverage_ratio` -- the single
    scalar `CheckResult.threshold` can only hold one of this rule's two
    threshold values; `thresholds.warn_coverage_ratio` is not itself
    represented on the returned `CheckResult` (see this section's design
    notes for the precedent and reasoning). `affected_tickers` names
    every ticker whose ratio is below `warn_coverage_ratio` -- i.e. every
    ticker that is not a clean PASS under this rule, WARN- and
    FAIL-banded tickers alike; for any named ticker, comparing its own
    `measured_value` entry against `threshold` recovers which of the two
    bands it fell into. `status` is the worst single band reached by any
    ticker (`FAIL` if any ticker is below `fail_coverage_ratio`, else
    `WARN` if any ticker is below `warn_coverage_ratio`, else `PASS`).
    """
    measured: dict[str, float] = {}
    affected: list[str] = []
    worst = CheckStatus.PASS
    for ticker in report.tickers:
        ratio = report.for_ticker(ticker).coverage_ratio
        measured[ticker] = ratio
        if ratio < thresholds.fail_coverage_ratio:
            affected.append(ticker)
            worst = CheckStatus.FAIL
        elif ratio < thresholds.warn_coverage_ratio:
            affected.append(ticker)
            if worst is not CheckStatus.FAIL:
                worst = CheckStatus.WARN

    return CheckResult(
        check_id=CHECK_COVERAGE_RATIO_MEETS_THRESHOLD,
        status=worst,
        measured_value=measured,
        threshold=thresholds.fail_coverage_ratio,
        affected_tickers=tuple(sorted(affected)),
    )


def check_minimum_observations_per_asset(
    report: HistoryCoverageReport, thresholds: QualityThresholds
) -> CheckResult:
    """FAIL a ticker whose raw `observation_count` is below `min_observations_per_asset`.

    TECH_SPEC.md §4 STAGE 2 FAILURE CONDITION: "any ticker whose
    observation count falls below `min_observations_per_asset`" -- a
    second, standalone FAIL condition, wholly independent of
    `check_coverage_ratio_meets_threshold`'s ratio band above: a ticker
    can have a fine `coverage_ratio` (a short lookback window fully,
    densely observed) and still fail this floor, because too few raw
    data points exist to be statistically meaningful regardless of how
    complete that short window's own coverage looks. This function never
    reads `TickerCoverage.inception_within_lookback` -- see this
    section's own design notes (AC-11).

    Boundary: `observation_count < min_observations_per_asset` -> FAIL;
    `observation_count == min_observations_per_asset` -> PASS (strict
    `<`, matching every other FAIL-only check in this module's ticket-2.5
    section, e.g. `check_no_excessive_consecutive_gap_run`'s own strict
    `>` on the opposite side).

    `measured_value[ticker]` is that ticker's own `observation_count`
    (as a `float`, matching `CheckResult.measured_value`'s established
    `Mapping[str, float]` shape), for every ticker in `report`. `threshold`
    is `float(thresholds.min_observations_per_asset)`. `affected_tickers`
    names every ticker below it.
    """
    measured: dict[str, float] = {}
    affected: list[str] = []
    for ticker in report.tickers:
        observation_count = report.for_ticker(ticker).observation_count
        measured[ticker] = float(observation_count)
        if observation_count < thresholds.min_observations_per_asset:
            affected.append(ticker)

    status = CheckStatus.FAIL if affected else CheckStatus.PASS
    return CheckResult(
        check_id=CHECK_MIN_OBSERVATIONS_PER_ASSET,
        status=status,
        measured_value=measured,
        threshold=float(thresholds.min_observations_per_asset),
        affected_tickers=tuple(sorted(affected)),
    )


def run_coverage_threshold_checks(
    report: HistoryCoverageReport,
    thresholds: QualityThresholds | None = None,
) -> DataQualityReport:
    """Run both ticket 2.8 checks against `report` and bundle the results.

    Mirrors `run_registered_checks`'s own "bundle every registered result
    into one `DataQualityReport`" shape (ticket 2.5), scoped to exactly
    `COVERAGE_THRESHOLD_CHECK_IDS`'s two checks -- deliberately a separate
    function/registry from `run_registered_checks`/`REGISTERED_CHECK_IDS`;
    see this section's design notes for why. Returns a `DataQualityReport`
    of exactly `len(COVERAGE_THRESHOLD_CHECK_IDS)` (two) `CheckResult`s, in
    that order, always -- a passing check's result is still present, with
    `status=PASS`, exactly like `run_registered_checks`'s own convention.

    `thresholds` defaults to `QualityThresholds()`'s documented defaults
    if not supplied.
    """
    resolved_thresholds = thresholds if thresholds is not None else QualityThresholds()

    results = (
        check_coverage_ratio_meets_threshold(report, resolved_thresholds),
        check_minimum_observations_per_asset(report, resolved_thresholds),
    )
    return DataQualityReport(results=results)


# =============================================================================
# BUILD_BACKLOG.md ticket 2.9 -- Date alignment producing an explicit
# common window, with coverage reported per ticker
# =============================================================================
#
# Acceptance criterion (verbatim): "Alignment never removes an asset;
# short common windows FAIL or WARN per threshold." This is the last
# ticket in Phase 2 ("Data layer and the invariant").
#
# TECH_SPEC.md §4 STAGE 2 PROCESS: "...align to the common date index...".
# OUTPUT: "`PriceSet` (aligned panel)...". FAILURE CONDITION (the exact
# two clauses this section implements): "FAIL: ... aligned common window
# shorter than `min_common_observations` ... WARN: ... aligned window
# materially shorter than the requested lookback ...".
#
# --- Definitions, precisely -------------------------------------------------
#
# "Common window": the date range over which *every* requested ticker has
# at least one real observation.
#
#   common_start = max(TickerCoverage.first_observation across all tickers)
#   common_end   = min(TickerCoverage.last_observation across all tickers)
#
# Computed from ticket 2.7's own `HistoryCoverageReport`/`TickerCoverage`
# (`first_observation`/`last_observation` per ticker), reused directly --
# not recomputed from a raw panel (`compute_common_window`, below).
#
# Two ways this can come out empty, both represented identically, as
# `(None, None)`:
#
#   1. Any requested ticker has zero observations at all
#      (`first_observation`/`last_observation` both `None`, ticket 2.7's
#      own "a ticker with zero observations at all" case). A ticker that
#      never has any observation can, by definition, never overlap with
#      anything -- there is no date on which *every* ticker has data, so
#      the common window across the whole request is vacuously empty,
#      regardless of what any other ticker's own history looks like.
#   2. Every ticker has at least one observation, but their histories
#      simply never coincide (`common_start > common_end` -- e.g. one
#      ticker's history ends before another's begins).
#
# `(None, None)` (rather than, say, a `common_start > common_end` pair
# left as-is) is the chosen representation for "no overlapping window at
# all" -- it is unambiguous or comparable (`None` reads immediately as
# "no such date", never accidentally usable in date arithmetic), and lets
# every downstream computation below (`PriceSet`'s own row count, the
# holiday-aware business-day count) treat "empty" as a single, explicit
# case rather than trusting every caller to separately notice an inverted
# range.
#
# --- "Alignment never removes an asset" -------------------------------------
#
# `build_price_set` restricts the row/date index to `[common_start,
# common_end]` while keeping *every* column `panel` already had -- this is
# the same "never silently drop a ticker" invariant every prior Phase 2
# ticket upholds (`domain/quality.py`'s own ticket-2.5 docstring; ticket
# 2.6's own dedicated proof test for the adapters/quality-registry layer).
# `panel.loc[...]`/`panel.iloc[0:0]` (used below) both filter *rows* only
# and never touch `.columns` -- there is no code path in this section that
# can produce a `PriceSet.panel` with fewer columns than `panel` started
# with, for any input, including the fully-empty-common-window case.
#
# --- `PriceSet`'s aligned panel ----------------------------------------------
#
# Every ticker's column is kept, `NaN` where a ticker genuinely has no
# observation on a given date within `[common_start, common_end]` --
# those per-date gaps are ticket 2.5's own gap/missing-observation checks'
# concern, not re-checked here. If the common window is empty, the
# aligned panel has zero rows but still every ticker's column (`panel.
# iloc[0:0]` -- an empty-but-column-complete `DataFrame`, never `None`
# and never missing a column).
#
# --- The two FAIL/WARN conditions, and their exact boundaries ---------------
#
# Both reuse ticket 2.5/2.7's `CheckStatus`/`CheckResult`/
# `DataQualityReport` machinery -- no parallel result type is introduced.
# Both reuse ticket 2.7's `_HOLIDAY_AWARE_TRADING_DAY`/
# `_NYSEApproximateHolidayCalendar` (that machinery is imported/called
# directly below, never reimplemented -- see ticket 2.7's own "Revision
# history on this calendar" design note for why a second implementation
# would be a real regression risk).
#
#   1. `check_common_window_meets_minimum_observations` -- FAIL if the
#      aligned common window's own holiday-aware business-day count is
#      *strictly less than* `min_common_observations` (`<`, matching this
#      module's existing FAIL-only-check convention, e.g.
#      `check_minimum_observations_per_asset`'s own strict `<`). Exactly
#      at the threshold is PASS, not FAIL.
#   2. `check_common_window_not_materially_shorter_than_requested_lookback`
#      -- WARN if `aligned_window_business_days /
#      requested_lookback_business_days` is *strictly less than*
#      `warn_common_window_ratio` (`<`, matching
#      `check_coverage_ratio_meets_threshold`'s own strict-`<` boundary
#      convention). `requested_lookback_business_days` is the same
#      holiday-aware business-day count, applied to the full requested
#      `[as_of - lookback, as_of]` span (not the narrower common one).
#      Exactly at the threshold ratio is PASS, not WARN. If the requested
#      lookback itself spans zero business days (an edge case, e.g. a
#      same-day `as_of`/zero `lookback` request), the ratio is defined as
#      `1.0` -- mirroring ticket 2.7's own "zero expected observations"
#      edge case (`build_history_coverage_report`'s own `window_start >
#      window_end` guard): a vacuously empty requested window has nothing
#      left to be "materially shorter" than.
#
# Both are single, whole-request checks (like ticket 2.5's
# `check_cache_not_stale`), not per-ticker ones -- there is one common
# window for the whole request, not one per ticker. Mirroring
# `check_cache_not_stale`'s own convention for a whole-request condition:
# on FAIL/WARN, `affected_tickers` names *every* ticker in the aligned
# `PriceSet` (never an arbitrary/empty placeholder) -- a too-short common
# window genuinely constrains every ticker's own downstream return/
# covariance sample equally, so naming every ticker is the honest reading
# of "which tickers are affected", exactly as `check_cache_not_stale`
# reasons for a whole-panel condition. `measured_value` therefore holds a
# single descriptive entry (not one per ticker), again mirroring
# `check_cache_not_stale`'s own `{"cache_age_seconds": <float>}` shape.
#
# --- Design: NOT folded into `run_registered_checks` or
#     `run_coverage_threshold_checks` -------------------------------------
#
# Neither existing bundler's signature has a way to receive a `PriceSet`
# (a value these two checks require and which does not exist until
# `build_price_set` -- itself dependent on a `HistoryCoverageReport` --
# has already been called). The same reasoning ticket 2.8 gave for not
# extending `run_registered_checks` applies here: extending an existing,
# already-reviewed function's contract for a capability only a
# not-yet-built pipeline-assembly ticket will ever have a real call site
# for is the less conservative option. A small, new, separate bundler is
# added instead: `run_common_window_checks`, scoped to exactly these two
# checks under its own new `COMMON_WINDOW_CHECK_IDS` tuple (deliberately
# separate from, and never merged into, `REGISTERED_CHECK_IDS` or
# `COVERAGE_THRESHOLD_CHECK_IDS`). `run_registered_checks`,
# `run_coverage_threshold_checks`, and every ticket 2.5/2.7/2.8 type
# remain completely unmodified by this ticket (`QualityThresholds` gains
# two new fields, per this ticket's own explicit brief -- see that
# dataclass's docstring/`__post_init__`, above -- but no existing field
# or check function is altered).
#
# --- "Coverage reported per ticker" ------------------------------------------
#
# Distinct from ticket 2.7's `TickerCoverage.coverage_ratio` (a ticker's
# own *eligible* window, not the common window every ticker shares).
# `CommonWindowCoverage`/`CommonWindowCoverageReport` (below) report, for
# every ticker, how much of the *common window specifically* that ticker
# actually has data for -- `observation_count` (that ticker's own
# non-`NaN` count within the aligned `PriceSet.panel`) and
# `coverage_ratio` (`observation_count / len(PriceSet.panel)`, the
# aligned panel's own row count -- deliberately the panel's own existing
# row index, not a separately re-derived holiday-aware business-day
# count; mirrors ticket 2.5's own "gap/stale runs measured in panel rows,
# not calendar days" precedent, and keeps this reporting-only type simple,
# per this ticket's own "do not over-build this" guidance). A new,
# small, purely descriptive type -- not reusing `TickerCoverage` directly,
# since its `coverage_ratio` is defined against a materially different
# denominator (a ticker's own eligible window vs. the one shared common
# window); a reader comparing the two ratios for the same ticker is
# comparing two deliberately different, separately named quantities, not
# the same field computed twice.
#
# If the common window is empty (`len(PriceSet.panel) == 0`),
# `coverage_ratio` is `1.0` for every ticker -- mirroring ticket 2.7's own
# "zero expected observations" vacuous-`1.0` convention: an empty window
# has nothing left for any ticker to be incomplete about. This is a
# purely descriptive edge case, not a decision -- the FAIL condition that
# actually flags an empty/too-short common window as a problem is
# `check_common_window_meets_minimum_observations`, above, which is
# unaffected by this convention.

CHECK_COMMON_WINDOW_MEETS_MINIMUM_OBSERVATIONS = "common_window_meets_minimum_observations"
CHECK_COMMON_WINDOW_NOT_MATERIALLY_SHORTER_THAN_LOOKBACK = (
    "common_window_not_materially_shorter_than_requested_lookback"
)

COMMON_WINDOW_CHECK_IDS: tuple[str, ...] = (
    CHECK_COMMON_WINDOW_MEETS_MINIMUM_OBSERVATIONS,
    CHECK_COMMON_WINDOW_NOT_MATERIALLY_SHORTER_THAN_LOOKBACK,
)


def compute_common_window(report: HistoryCoverageReport) -> tuple[date | None, date | None]:
    """The intersection window every ticker in `report` has at least one observation in.

    `common_start = max(first_observation across all tickers)`,
    `common_end = min(last_observation across all tickers)` -- see this
    section's design notes for the full reasoning. Returns `(None, None)`
    if `report` names no tickers at all, if any named ticker has zero
    observations (`first_observation`/`last_observation` both `None`), or
    if the computed `common_start > common_end` (histories that never
    coincide) -- every "no overlapping window" case is represented
    identically, never a crash and never a `common_start > common_end`
    pair left unresolved.
    """
    if not report.tickers:
        return None, None

    firsts: list[date] = []
    lasts: list[date] = []
    for ticker in report.tickers:
        coverage = report.for_ticker(ticker)
        if coverage.first_observation is None or coverage.last_observation is None:
            return None, None
        firsts.append(coverage.first_observation)
        lasts.append(coverage.last_observation)

    common_start = max(firsts)
    common_end = min(lasts)
    if common_start > common_end:
        return None, None
    return common_start, common_end


def _holiday_aware_business_day_count(start: date | None, end: date | None) -> int:
    """Count of holiday-aware business days in `[start, end]` inclusive.

    Reuses `_HOLIDAY_AWARE_TRADING_DAY` (ticket 2.7's own holiday-calendar
    machinery, imported/called directly -- never reimplemented; see this
    section's design notes). Returns `0` if either bound is `None` (an
    empty/undefined window) or if `start > end` (an inverted or
    zero-length span) -- a documented zero, never a crash.
    """
    if start is None or end is None or start > end:
        return 0
    return len(pd.bdate_range(start=start, end=end, freq=_HOLIDAY_AWARE_TRADING_DAY))


@dataclass(frozen=True)
class PriceSet:
    """The aligned price panel -- TECH_SPEC.md §4 STAGE 2 OUTPUT.

    `panel`: the ticker-labelled price panel, restricted to
    `[common_start, common_end]` inclusive, with *every* originally
    -requested ticker's column retained -- alignment never removes an
    asset (see this section's design notes). `NaN` where a ticker
    genuinely has no observation on a given date within that window.

    `common_start` / `common_end`: the aligned window's own bounds, as
    computed by `compute_common_window`. Both `None` together if the
    common window is empty (see `compute_common_window`'s docstring for
    the two ways that can happen) -- in which case `panel` has zero rows
    but still every column.
    """

    panel: pd.DataFrame
    common_start: date | None
    common_end: date | None

    def __post_init__(self) -> None:
        if (self.common_start is None) != (self.common_end is None):
            raise ValueError(
                "PriceSet: common_start and common_end must both be None or "
                f"both be set, got common_start={self.common_start!r}, "
                f"common_end={self.common_end!r}"
            )
        if (
            self.common_start is not None
            and self.common_end is not None
            and self.common_start > self.common_end
        ):
            raise ValueError(
                f"PriceSet: common_start ({self.common_start!r}) is after "
                f"common_end ({self.common_end!r})"
            )
        if self.common_start is None and len(self.panel) != 0:
            raise ValueError(
                "PriceSet: common_start/common_end are None (an empty common "
                f"window) but panel has {len(self.panel)} row(s) -- an empty "
                "common window must produce a zero-row panel"
            )


def build_price_set(panel: pd.DataFrame, coverage_report: HistoryCoverageReport) -> PriceSet:
    """Align `panel` to the common date index defined by `coverage_report`.

    TECH_SPEC.md §4 STAGE 2 PROCESS: "align to the common date index."
    `coverage_report` supplies `first_observation`/`last_observation` per
    ticker (ticket 2.7) -- `compute_common_window` is used directly here,
    never a raw-panel recomputation of those bounds.

    If the common window is empty, returns a `PriceSet` whose `panel` is
    `panel.iloc[0:0]` -- zero rows, every column retained unchanged
    (`.iloc[0:0]` slices rows only; it can never drop a column). Otherwise
    returns a `PriceSet` whose `panel` is `panel` filtered to rows whose
    index falls within `[common_start, common_end]` inclusive -- again,
    row-only filtering that can never drop a column, satisfying "alignment
    never removes an asset" for every input, including a ticker with very
    little or zero data inside the resulting window.
    """
    common_start, common_end = compute_common_window(coverage_report)

    if common_start is None or common_end is None:
        return PriceSet(panel=panel.iloc[0:0], common_start=None, common_end=None)

    start_ts = pd.Timestamp(common_start)
    end_ts = pd.Timestamp(common_end)
    aligned = panel.loc[(panel.index >= start_ts) & (panel.index <= end_ts)]
    return PriceSet(panel=aligned, common_start=common_start, common_end=common_end)


def check_common_window_meets_minimum_observations(
    price_set: PriceSet, thresholds: QualityThresholds
) -> CheckResult:
    """FAIL if the aligned common window is shorter than `min_common_observations`.

    TECH_SPEC.md §4 STAGE 2 FAILURE CONDITION: "aligned common window
    shorter than `min_common_observations`." A whole-request check (see
    this section's design notes) -- there is one common window for the
    whole request, not one per ticker.

    `measured_value` holds a single descriptive entry,
    `{"common_window_business_days": <float>}` -- the aligned window's own
    holiday-aware business-day count (`0.0` for an empty common window).
    `threshold` is `float(thresholds.min_common_observations)`. Boundary:
    `business_days < min_common_observations` -> FAIL; `==` -> PASS
    (strict `<`, matching this module's existing FAIL-only-check
    convention). On FAIL, `affected_tickers` names every ticker in
    `price_set.panel` -- mirroring `check_cache_not_stale`'s own
    whole-request convention (see this section's design notes for why).
    """
    business_days = _holiday_aware_business_day_count(
        price_set.common_start, price_set.common_end
    )
    tickers = tuple(sorted(str(column) for column in price_set.panel.columns))
    is_fail = business_days < thresholds.min_common_observations

    status = CheckStatus.FAIL if is_fail else CheckStatus.PASS
    return CheckResult(
        check_id=CHECK_COMMON_WINDOW_MEETS_MINIMUM_OBSERVATIONS,
        status=status,
        measured_value={"common_window_business_days": float(business_days)},
        threshold=float(thresholds.min_common_observations),
        affected_tickers=tickers if is_fail else (),
    )


def check_common_window_not_materially_shorter_than_requested_lookback(
    price_set: PriceSet,
    as_of: date,
    lookback: timedelta,
    thresholds: QualityThresholds,
) -> CheckResult:
    """WARN if the aligned common window is materially shorter than the requested lookback.

    TECH_SPEC.md §4 STAGE 2 FAILURE CONDITION: "aligned window materially
    shorter than the requested lookback." "Materially shorter" is defined
    here as a ratio -- see this section's design notes for the full
    reasoning and the zero-requested-business-days edge case. A
    whole-request check, like the FAIL condition above.

    `measured_value` holds a single descriptive entry,
    `{"common_window_ratio": <float>}` -- `aligned_window_business_days /
    requested_lookback_business_days` (or `1.0` if the requested lookback
    itself spans zero business days). `threshold` is
    `thresholds.warn_common_window_ratio`. Boundary: `ratio <
    warn_common_window_ratio` -> WARN; `==` -> PASS (strict `<`, matching
    `check_coverage_ratio_meets_threshold`'s own boundary convention). On
    WARN, `affected_tickers` names every ticker in `price_set.panel` --
    same whole-request convention as the FAIL check above.
    """
    common_business_days = _holiday_aware_business_day_count(
        price_set.common_start, price_set.common_end
    )
    requested_start = as_of - lookback
    requested_business_days = _holiday_aware_business_day_count(requested_start, as_of)

    ratio = (
        1.0
        if requested_business_days == 0
        else common_business_days / requested_business_days
    )

    tickers = tuple(sorted(str(column) for column in price_set.panel.columns))
    is_warn = ratio < thresholds.warn_common_window_ratio

    status = CheckStatus.WARN if is_warn else CheckStatus.PASS
    return CheckResult(
        check_id=CHECK_COMMON_WINDOW_NOT_MATERIALLY_SHORTER_THAN_LOOKBACK,
        status=status,
        measured_value={"common_window_ratio": ratio},
        threshold=thresholds.warn_common_window_ratio,
        affected_tickers=tickers if is_warn else (),
    )


def run_common_window_checks(
    price_set: PriceSet,
    as_of: date,
    lookback: timedelta,
    thresholds: QualityThresholds | None = None,
) -> DataQualityReport:
    """Run both ticket 2.9 common-window checks and bundle the results.

    Mirrors `run_registered_checks`/`run_coverage_threshold_checks`'s own
    "bundle every registered result into one `DataQualityReport`" shape,
    scoped to exactly `COMMON_WINDOW_CHECK_IDS`'s two checks -- a new,
    separate bundler (see this section's design notes for why this is not
    folded into either existing one). Returns a `DataQualityReport` of
    exactly `len(COMMON_WINDOW_CHECK_IDS)` (two) `CheckResult`s, in that
    order, always -- a passing check's result is still present, with
    `status=PASS`.

    `thresholds` defaults to `QualityThresholds()`'s documented defaults
    if not supplied.
    """
    resolved_thresholds = thresholds if thresholds is not None else QualityThresholds()

    results = (
        check_common_window_meets_minimum_observations(price_set, resolved_thresholds),
        check_common_window_not_materially_shorter_than_requested_lookback(
            price_set, as_of, lookback, resolved_thresholds
        ),
    )
    return DataQualityReport(results=results)


@dataclass(frozen=True)
class CommonWindowCoverage:
    """One ticker's coverage against the shared aligned common window -- ticket 2.9.

    Distinct from ticket 2.7's `TickerCoverage.coverage_ratio` (measured
    against that ticker's own *eligible* window); this measures the same
    kind of statistic against the *one shared* common window every
    ticker in the request was aligned to. See this section's design notes
    for `coverage_ratio`'s exact denominator and its empty-window edge
    case.

    - `ticker`: the ticker symbol this record describes.
    - `observation_count`: count of this ticker's own non-`NaN`
      observations within the aligned `PriceSet.panel` (`0` if it has
      none within the common window, or if the common window itself is
      empty).
    - `coverage_ratio`: `observation_count / len(PriceSet.panel)` -- the
      aligned panel's own row count, not a separately re-derived
      business-day count (see this section's design notes). `1.0` for
      every ticker when the common window is empty (`len(PriceSet.panel)
      == 0`) -- a purely descriptive vacuous case, not a decision (the
      FAIL condition for a too-short/empty common window is
      `check_common_window_meets_minimum_observations`, above).
      Constrained to `[0.0, 1.0]` -- see `__post_init__`.
    """

    ticker: str
    observation_count: int
    coverage_ratio: float

    def __post_init__(self) -> None:
        if self.observation_count < 0:
            raise ValueError(
                f"CommonWindowCoverage({self.ticker!r}).observation_count must "
                f"be >= 0, got {self.observation_count!r}"
            )
        if not 0.0 <= self.coverage_ratio <= 1.0:
            raise ValueError(
                f"CommonWindowCoverage({self.ticker!r}).coverage_ratio must be "
                f"in [0.0, 1.0], got {self.coverage_ratio!r}"
            )


@dataclass(frozen=True)
class CommonWindowCoverageReport:
    """Every ticker's `CommonWindowCoverage`, bundled -- ticket 2.9.

    `coverage`: `{ticker: CommonWindowCoverage}` for every ticker in the
    `PriceSet` `build_common_window_coverage_report` was run against --
    populated for every column, always, mirroring
    `HistoryCoverageReport`'s own "reported for every ticker" convention.
    """

    coverage: Mapping[str, CommonWindowCoverage]

    @property
    def tickers(self) -> tuple[str, ...]:
        """Every ticker named in this report, sorted."""
        return tuple(sorted(self.coverage))

    def for_ticker(self, ticker: str) -> CommonWindowCoverage:
        """The single `CommonWindowCoverage` for `ticker`. Raises `KeyError` if not present."""
        try:
            return self.coverage[ticker]
        except KeyError:
            raise KeyError(
                f"no CommonWindowCoverage for ticker={ticker!r} in this "
                "CommonWindowCoverageReport"
            ) from None


def build_common_window_coverage_report(price_set: PriceSet) -> CommonWindowCoverageReport:
    """Build one `CommonWindowCoverage` per column in `price_set.panel`.

    See this section's design notes and `CommonWindowCoverage`'s own
    docstring for the exact `coverage_ratio` formula and its
    empty-common-window edge case. Iterates tickers in sorted order
    (this module's established convention), and returns exactly one
    `CommonWindowCoverage` per panel column, always -- including a ticker
    with full coverage and one with zero or sparse coverage within the
    window alike.
    """
    total_rows = len(price_set.panel)
    coverage: dict[str, CommonWindowCoverage] = {}

    for ticker in sorted(str(column) for column in price_set.panel.columns):
        observation_count = int(price_set.panel[ticker].notna().sum())
        ratio = 1.0 if total_rows == 0 else observation_count / total_rows
        coverage[ticker] = CommonWindowCoverage(
            ticker=ticker,
            observation_count=observation_count,
            coverage_ratio=ratio,
        )

    return CommonWindowCoverageReport(coverage=coverage)
