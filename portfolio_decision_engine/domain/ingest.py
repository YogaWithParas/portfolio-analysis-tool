"""Pure STAGE 1 INGEST decision logic — column mapping, units, duplicates, sums.

BUILD_BACKLOG.md ticket 4.3 — TECH_SPEC.md §4 STAGE 1 INGEST. This module
holds the pure parsing/validation logic named in the ticket brief's "WHERE
NEW CODE GOES": "Column-alias matching, unit-interpretation logic,
duplicate-ticker detection, and weight-sum validation are pure decision
logic — put that in domain/, called by the thin I/O adapter
(adapters/ingest.py)." No file I/O, no `csv`/`open()` call lives here —
this module accepts an already-split header row and already-split data
rows (`Sequence[str]` each), exactly like `domain/mandate.py`'s
`mandate_spec_from_mapping` accepts an already-`yaml.safe_load`ed mapping
rather than reading the file itself.

--- FAIL/WARN arithmetic, precisely, per TECH_SPEC.md §4 STAGE 1 --------

FAIL bullets this module implements: no ticker column identifiable · no
weight column identifiable · column mapping ambiguous (two columns match
the same role) · zero data rows · non-numeric weights · duplicate
tickers · any weight <= 0 (long-only) · raw weight sum outside [0.5, 1.5]
after unit interpretation.

WARN bullets: raw weight sum outside [0.99, 1.01] but inside [0.5, 1.5]
-> normalise and report the adjustment · weights interpreted as
percentages rather than decimals -> report the interpretation.

Unit interpretation, exactly:

    raw_sum = sum(the literal parsed numeric values, no conversion)
    if raw_sum in [0.5, 1.5]:
        unit = DECIMAL; interpreted = raw values as-is
    else:
        pct_sum = raw_sum / 100
        if pct_sum in [0.5, 1.5]:
            unit = PERCENTAGE; interpreted = raw values / 100
        else:
            FAIL: WeightSumOutOfRangeError

Then, on the interpreted values: any value <= 0 -> FAIL
(NonPositiveWeightError). Then, if the interpreted sum is outside
[0.99, 1.01] -> normalise every weight by dividing by that sum, and
report the adjustment (WARN, carried on `PortfolioInput.normalized` /
`.normalization_magnitude`, not raised — normalisation is not a failure).

This directly repairs the exact V1 defect TECH_SPEC.md §4 STAGE 1 names:
"V1 guessed percent-vs-decimal with `if max > 1: /= 100` and silently
rewrote user input; it also used `if/elif` column detection where a
column named `ticker_weight` was captured as the ticker and never as the
weight, with no ambiguity reported." Column matching below is exact,
case-insensitive matching against a closed alias set — never a substring
match — so `ticker_weight` matches neither role and is correctly reported
as "no ticker/weight column identifiable" rather than silently miscast;
and the sum-based unit decision is made once, for the whole vector, and
always reported via `PortfolioInput`, never silently applied per-entry.

Duplicate-ticker detection must happen on the raw `(ticker, weight)` pairs
*before* any dict/`Weights` construction — a `dict`/`Weights` cannot
represent a duplicate key at all (the second occurrence would silently
overwrite the first), so detecting duplicates any later than this module
is structurally impossible. This module always receives and checks a
plain `Sequence[tuple[str, float]]` of pairs, never a pre-built mapping.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum

from portfolio_decision_engine.domain.portfolio import Weights

# --- Column alias sets -- exact, case-insensitive match, never substring ---
# Disjoint by construction (checked by test_ingest.py) so a single column
# name can never simultaneously match both roles.
TICKER_COLUMN_ALIASES: frozenset[str] = frozenset({"ticker", "tickers", "symbol", "symbols"})
WEIGHT_COLUMN_ALIASES: frozenset[str] = frozenset(
    {"weight", "weights", "allocation", "pct", "percent", "percentage"}
)

# The plausible raw-sum band a weight vector must land in, either read as
# decimals directly or after dividing by 100 -- TECH_SPEC.md §4 STAGE 1's
# own named FAIL boundary.
_PLAUSIBLE_SUM_RANGE = (0.5, 1.5)
# The band within which a sum is treated as "close enough to 1.0", no
# normalisation WARN -- TECH_SPEC.md §4 STAGE 1's own named WARN boundary.
_NORMALISATION_TOLERANCE_RANGE = (0.99, 1.01)


class MalformedPortfolioCsvError(ValueError):
    """The CSV's own shape does not describe a valid portfolio table.

    Covers: no ticker column identifiable, no weight column identifiable,
    column mapping ambiguous (more than one column matches the same
    role), zero data rows, and a non-numeric weight value -- mirroring
    `domain/mandate.py`'s `MalformedMandateConfigError` precedent of one
    exception type covering several distinct textual shape defects rather
    than a family of near-identical types.
    """


class DuplicateTickerInPortfolioError(ValueError):
    """The same ticker appears in more than one data row.

    Raised before any `Weights`/dict is constructed -- see this module's
    docstring for why duplicate detection cannot happen any later.
    Mirrors `adapters/market_data.py`'s `DuplicateTickerRequestError` for
    the analogous "never silently de-duplicate or overwrite" discipline
    (research/V1_AUDIT.md; CLAUDE.md's standing invariant).
    """


class NonPositiveWeightError(ValueError):
    """At least one interpreted weight is <= 0 -- the long-only violation."""


class WeightSumOutOfRangeError(ValueError):
    """The raw weight sum is outside [0.5, 1.5] even after a percentage-unit retry."""


class WeightUnit(Enum):
    """How the raw weight values were interpreted -- a closed, two-member grammar.

    Mirrors `domain/mandate.py`'s `RuleType` / `domain/quality.py`'s
    `CheckStatus` precedent: a named, typed value, not a bare string.
    """

    DECIMAL = "decimal"
    PERCENTAGE = "percentage"


@dataclass(frozen=True)
class ColumnMapping:
    """Which header entries were selected for the ticker and weight roles."""

    ticker_column: str
    weight_column: str


@dataclass(frozen=True)
class PortfolioInput:
    """STAGE 1 INGEST's own OUTPUT — TECH_SPEC.md §4: "PortfolioInput (ticker-labelled weights)".

    Extended here with the narrative fields needed to report STAGE 1's
    two WARN conditions truthfully (a bare `Weights` has no field for
    "was this normalised" or "what was the raw sum") — `pipeline/stages.py`'s
    INGEST stage reads these to build its `StageResult.warn(...)` summary.

    - `weights`: the final, ticker-labelled, unit-interpreted,
      possibly-normalised weights.
    - `raw_weight_sum`: the literal sum of the parsed values exactly as
      given in the CSV, before any unit interpretation.
    - `unit_interpretation`: `WeightUnit.DECIMAL` or `.PERCENTAGE`.
    - `normalized`: whether the interpreted sum required normalisation to
      land within `_NORMALISATION_TOLERANCE_RANGE` of 1.0.
    - `normalization_magnitude`: `abs(interpreted_sum - 1.0)` if
      `normalized`, else `None` — never a fabricated `0.0` for "nothing
      to report".
    """

    weights: Weights
    raw_weight_sum: float
    unit_interpretation: WeightUnit
    normalized: bool
    normalization_magnitude: float | None

    def __post_init__(self) -> None:
        if self.normalized and self.normalization_magnitude is None:
            raise ValueError(
                "PortfolioInput.normalized is True but normalization_magnitude is None"
            )
        if not self.normalized and self.normalization_magnitude is not None:
            raise ValueError(
                "PortfolioInput.normalized is False but normalization_magnitude is "
                f"{self.normalization_magnitude!r} -- should be None"
            )


def select_ticker_and_weight_columns(header: Sequence[str]) -> ColumnMapping:
    """Select the ticker and weight columns from `header` by exact, case-insensitive alias match.

    Raises `MalformedPortfolioCsvError` if zero or more than one column
    matches either role. Matching is exact (`cell.strip().lower()` against
    `TICKER_COLUMN_ALIASES`/`WEIGHT_COLUMN_ALIASES`), never a substring
    match — see this module's docstring for the exact V1 defect
    ("`ticker_weight` captured as the ticker") this prevents.
    """
    normalized = [(original, original.strip().lower()) for original in header]

    ticker_matches = [original for original, norm in normalized if norm in TICKER_COLUMN_ALIASES]
    if not ticker_matches:
        raise MalformedPortfolioCsvError(
            f"no ticker column identifiable in header {list(header)!r} "
            f"(recognised aliases: {sorted(TICKER_COLUMN_ALIASES)!r})"
        )
    if len(ticker_matches) > 1:
        raise MalformedPortfolioCsvError(
            f"column mapping ambiguous: {len(ticker_matches)} columns match the ticker role: "
            f"{ticker_matches!r}"
        )

    weight_matches = [original for original, norm in normalized if norm in WEIGHT_COLUMN_ALIASES]
    if not weight_matches:
        raise MalformedPortfolioCsvError(
            f"no weight column identifiable in header {list(header)!r} "
            f"(recognised aliases: {sorted(WEIGHT_COLUMN_ALIASES)!r})"
        )
    if len(weight_matches) > 1:
        raise MalformedPortfolioCsvError(
            f"column mapping ambiguous: {len(weight_matches)} columns match the weight role: "
            f"{weight_matches!r}"
        )

    return ColumnMapping(ticker_column=ticker_matches[0], weight_column=weight_matches[0])


def parse_raw_weight(raw: str) -> float:
    """Parse one CSV cell as a float. Raises `MalformedPortfolioCsvError` if non-numeric."""
    try:
        return float(raw.strip())
    except (ValueError, AttributeError) as exc:
        raise MalformedPortfolioCsvError(f"non-numeric weight value: {raw!r}") from exc


def find_duplicate_tickers(tickers: Sequence[str]) -> tuple[str, ...]:
    """The sorted, deduplicated tuple of tickers appearing more than once in `tickers`."""
    seen: set[str] = set()
    duplicates: set[str] = set()
    for ticker in tickers:
        if ticker in seen:
            duplicates.add(ticker)
        seen.add(ticker)
    return tuple(sorted(duplicates))


def interpret_units_and_build_weights(pairs: Sequence[tuple[str, float]]) -> PortfolioInput:
    """Apply unit interpretation, the long-only check, and normalisation — see module docstring.

    `pairs`: `(ticker, raw_weight)` tuples, already free of duplicate
    tickers (checked upstream — see this module's docstring). Raises
    `WeightSumOutOfRangeError` or `NonPositiveWeightError` per the exact
    arithmetic documented at module level.
    """
    raw_sum = sum(weight for _, weight in pairs)
    lo, hi = _PLAUSIBLE_SUM_RANGE

    if lo <= raw_sum <= hi:
        unit = WeightUnit.DECIMAL
        interpreted = list(pairs)
        effective_sum = raw_sum
    else:
        pct_sum = raw_sum / 100.0
        if lo <= pct_sum <= hi:
            unit = WeightUnit.PERCENTAGE
            interpreted = [(ticker, weight / 100.0) for ticker, weight in pairs]
            effective_sum = pct_sum
        else:
            raise WeightSumOutOfRangeError(
                f"raw weight sum {raw_sum!r} is outside [{lo}, {hi}] after unit interpretation "
                f"(also outside as a percentage reading: {pct_sum!r})"
            )

    non_positive = sorted(ticker for ticker, weight in interpreted if weight <= 0.0)
    if non_positive:
        raise NonPositiveWeightError(
            f"ticker(s) with a non-positive weight (long-only violated): {non_positive}"
        )

    tol_lo, tol_hi = _NORMALISATION_TOLERANCE_RANGE
    if tol_lo <= effective_sum <= tol_hi:
        normalized = False
        normalization_magnitude = None
        final_weights = dict(interpreted)
    else:
        normalized = True
        normalization_magnitude = abs(effective_sum - 1.0)
        final_weights = {ticker: weight / effective_sum for ticker, weight in interpreted}

    return PortfolioInput(
        weights=Weights(final_weights),
        raw_weight_sum=raw_sum,
        unit_interpretation=unit,
        normalized=normalized,
        normalization_magnitude=normalization_magnitude,
    )


def build_portfolio_input(header: Sequence[str], rows: Sequence[Sequence[str]]) -> PortfolioInput:
    """Orchestrate STAGE 1's pure decision logic over an already-split header and data rows.

    `header`: the CSV's own header row, already split into cells.
    `rows`: the CSV's data rows, each already split into cells, in the
    same column order as `header`.

    Raises `MalformedPortfolioCsvError` (column mapping, zero data rows,
    non-numeric weight), `DuplicateTickerInPortfolioError`,
    `NonPositiveWeightError`, or `WeightSumOutOfRangeError` — see this
    module's docstring for the exact order and arithmetic.
    """
    mapping = select_ticker_and_weight_columns(header)

    if not rows:
        raise MalformedPortfolioCsvError("portfolio CSV has zero data rows")

    ticker_index = list(header).index(mapping.ticker_column)
    weight_index = list(header).index(mapping.weight_column)

    tickers: list[str] = []
    pairs: list[tuple[str, float]] = []
    for row in rows:
        ticker = row[ticker_index].strip()
        weight = parse_raw_weight(row[weight_index])
        tickers.append(ticker)
        pairs.append((ticker, weight))

    duplicates = find_duplicate_tickers(tickers)
    if duplicates:
        raise DuplicateTickerInPortfolioError(f"duplicate ticker(s) in portfolio CSV: {duplicates}")

    return interpret_units_and_build_weights(pairs)
