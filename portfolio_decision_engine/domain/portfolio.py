"""Ticker-labelled `Holdings` and `Weights` — TECH_SPEC.md §3.1, §4 STAGE 1.

TECH_SPEC.md §3.1: "portfolio.py        Holdings, Weights (ticker-labelled,
never positional)". TECH_SPEC.md §4 STAGE 1 INGEST's PROCESS step
"construct ticker-labelled `Weights`" is the concrete moment this module
exists to serve; STAGE 1's OUTPUT is `PortfolioInput (ticker-labelled
weights)`.

`research/V1_AUDIT.md` records the defect this module exists to close:

    "`cagr` is built as a dict comprehension over `data.columns`;
    `normalized_weights` is a positional list. Correctness depends
    entirely on the caller preserving column order. There is no
    assertion, no named alignment, and no length check. Combined with
    the silent column-drop in §3.1, this is a live misalignment
    hazard."

`Weights` (and `Holdings`) close that off structurally, not by
convention: every value is addressed by ticker string, and there is no
supported way to ask "what is the first weight" without naming a
ticker. `obj[0]` does not silently return "the first entry" the way a
list would — unless a ticker literally is `0`, it raises `KeyError`,
exactly like asking a dict for a key it does not have.

`UniverseMismatch` is one of the five named exception types in
TECH_SPEC.md §9 ("Domain and pipeline raise typed, specific
exceptions ... No bare `except Exception`."). It is defined here,
alongside `Weights`, because this is the first ticket that needs it and
`Weights` is its natural owning module; a later ticket may relocate it
to a shared exceptions module if one is introduced.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping


class UniverseMismatch(ValueError):
    """Raised when ticker-labelled data is constructed from mismatched labels.

    Concretely: raised by `Weights.for_universe(universe, values)` when
    `values`'s ticker keys are not *exactly* `universe` — any ticker
    present in one but absent from the other is a mismatch. This is the
    validating construction path used wherever a computed set of
    weights (e.g. optimizer output) must be checked against a known
    target universe (e.g. the mandate's ticker universe) before being
    trusted, per TECH_SPEC.md §4 STAGE 1 INGEST's "construct
    ticker-labelled `Weights`".
    """


class TickerLabelled(Mapping[str, float]):
    """Shared ticker-labelled mapping mechanics for `Weights` and `Holdings`.

    Wraps a `dict[str, float]` behind the standard `Mapping` interface,
    so every access is by ticker string — `obj['AAPL']` — never by
    numeric position. `.tickers` exposes the ticker set in sorted
    (deterministic) order, per TECH_SPEC.md §7's "ticker-labelled
    structures sorted deterministically" convention.

    Not intended to be instantiated directly — `Weights` and `Holdings`
    subclass it to each carry a distinct, domain-specific type identity
    even though the storage and access mechanics are identical. Also
    the base class for `domain/analytics.py`'s `ExpectedReturns`
    (ticket 1.3) — deliberately public (no leading underscore) rather
    than module-private, since it is shared ticker-labelled mapping
    infrastructure reused across `domain/` modules, not an
    implementation detail confined to this one.
    """

    __slots__ = ("_values",)

    def __init__(self, values: Mapping[str, float]) -> None:
        self._values: dict[str, float] = dict(values)

    @property
    def tickers(self) -> tuple[str, ...]:
        """Tickers held, in sorted (deterministic) order."""
        return tuple(sorted(self._values))

    def as_dict(self) -> dict[str, float]:
        """A defensive copy of the ticker -> value mapping."""
        return dict(self._values)

    def __getitem__(self, ticker: str) -> float:
        return self._values[ticker]

    def __iter__(self) -> Iterator[str]:
        return iter(self.tickers)

    def __len__(self) -> int:
        return len(self._values)

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self._values!r})"

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, type(self)):
            return NotImplemented
        return self._values == other._values

    # Defining __eq__ without __hash__ makes instances unhashable by the
    # standard Python data-model rule — appropriate here, since these are
    # mutable-by-copy value objects, not intended as dict/set keys.


class Weights(TickerLabelled):
    """Ticker-labelled portfolio weights — TECH_SPEC.md §3.1.

    Never positional: the canonical constructor takes a
    `Mapping[str, float]` of ticker -> weight, and every access is by
    ticker (`weights['AAPL']`), never by list position.

    `Weights.for_universe(universe, values)` is the validating
    constructor: it raises `UniverseMismatch` if `values`'s ticker keys
    are not *exactly* `universe` (a ticker missing from `values`, or an
    extra ticker present in `values` but not in `universe`, are both
    mismatches). This is the acceptance-criterion-mandated path:
    "Constructing from mismatched labels raises `UniverseMismatch`."
    """

    @classmethod
    def for_universe(cls, universe: Iterable[str], values: Mapping[str, float]) -> Weights:
        """Construct `Weights`, validated against a known ticker universe.

        Raises `UniverseMismatch` if the ticker keys of `values` are not
        exactly the set of `universe` — used wherever a computed set of
        weights (e.g. optimizer output) must be reconciled against a
        known target universe (e.g. the mandate's ticker universe)
        before being trusted.
        """
        universe_set = frozenset(universe)
        values_set = frozenset(values.keys())
        if universe_set != values_set:
            missing = sorted(universe_set - values_set)
            extra = sorted(values_set - universe_set)
            raise UniverseMismatch(
                "Weights construction: value labels do not match the given "
                f"universe (missing from values={missing}, extra in values={extra})"
            )
        return cls(values)


class Holdings(TickerLabelled):
    """Ticker-labelled holdings — TECH_SPEC.md §3.1.

    The minimal ticker-labelled counterpart to `Weights`: ticker ->
    quantity (e.g. shares or a dollar amount held), addressed only by
    ticker. Construction and access semantics mirror `Weights` exactly.
    """
