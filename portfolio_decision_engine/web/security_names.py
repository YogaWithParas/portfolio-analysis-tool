"""A small, explicit, local security-name lookup — presentation metadata only.

IMPLEMENTATION_STATE.md Known Item 29 ("ticket 6.13b", a UI/UX polish pass
inserted between backlog tickets 6.13 and 6.14, since BUILD_BACKLOG.md
itself is frozen and does not contain this ticket), items 10/11, restated
in this module's own words (not quoted from that entry):

    - a synthetic fixture ticker (e.g. `SYNA`) should be shown alongside a
      human-readable name (e.g. "Synthetic Asset A"),
    - a recognized real-world ticker (e.g. `AAPL`) should be shown
      alongside its real company name (e.g. "Apple Inc."),
    - an unrecognized ticker should be shown as the ticker alone — never a
      guessed or invented name.

This module is a plain, hand-maintained `dict` lookup — no network call,
no heuristic pattern-matching, no external service. It is imported only by
`web/` (via `api/app.py`'s Jinja environment wiring, see that module's own
"Ticket 6.13b" section) and is never imported by `domain/`, `pipeline/`,
or `adapters/` — it has no bearing on any run's analytics, mandate
evaluation, or optimization; it only decorates already-computed tickers
for display.
"""

from __future__ import annotations

from collections.abc import Iterable

# --- Synthetic fixture tickers ----------------------------------------------
#
# `fixtures/sample-balanced/portfolio.csv` -- nine synthetic tickers,
# `SYNA`..`SYNI` (read directly this session).
_SYNTHETIC_BALANCED_NAMES: dict[str, str] = {
    "SYNA": "Synthetic Asset A",
    "SYNB": "Synthetic Asset B",
    "SYNC": "Synthetic Asset C",
    "SYND": "Synthetic Asset D",
    "SYNE": "Synthetic Asset E",
    "SYNF": "Synthetic Asset F",
    "SYNG": "Synthetic Asset G",
    "SYNH": "Synthetic Asset H",
    "SYNI": "Synthetic Asset I",
}

# `fixtures/sample-broken-data/portfolio.csv` -- four synthetic tickers,
# `BRKNA`..`BRKND` (read directly this session). That fixture's own
# `README.md` (read directly this session) explains the "BRKN" prefix: "a
# deliberate 'BRKN' ['broken'] prefix, chosen specifically so it cannot be
# visually mistaken for Berkshire Hathaway's real BRK.A/BRK.B tickers."
# Also synthetic, also fabricated for this fixture's own data-quality
# demonstration -- named accordingly, distinct from the sample-balanced set.
_SYNTHETIC_BROKEN_DATA_NAMES: dict[str, str] = {
    "BRKNA": "Synthetic Asset A (broken-data demonstration)",
    "BRKNB": "Synthetic Asset B (broken-data demonstration)",
    "BRKNC": "Synthetic Asset C (broken-data demonstration)",
    "BRKND": "Synthetic Asset D (broken-data demonstration)",
}

SYNTHETIC_TICKERS: frozenset[str] = frozenset(
    {*_SYNTHETIC_BALANCED_NAMES, *_SYNTHETIC_BROKEN_DATA_NAMES}
)

# --- A small set of recognized real-world tickers ---------------------------
#
# The start page's own labelled real-world example (item 12) — a portfolio
# a reader would actually recognize, distinct from the synthetic fixtures
# above. Also consulted for any of the same tickers a user might type into
# the free-form CSV upload path; not an exhaustive market-data reference of
# any kind.
_REAL_WORLD_NAMES: dict[str, str] = {
    "AAPL": "Apple Inc.",
    "MSFT": "Microsoft Corporation",
    "AMZN": "Amazon.com, Inc.",
    "GOOGL": "Alphabet Inc.",
    "NVDA": "NVIDIA Corporation",
}

_ALL_NAMES: dict[str, str] = {
    **_SYNTHETIC_BALANCED_NAMES,
    **_SYNTHETIC_BROKEN_DATA_NAMES,
    **_REAL_WORLD_NAMES,
}


def security_name(ticker: str) -> str | None:
    """The human-readable name for `ticker`, or `None` if not recognized.

    A plain `dict` lookup, never a heuristic or a guess — item 10's own
    instruction ("unknown ticker: display ticker only. Do not guess
    company names.") is satisfied by returning `None` for anything not
    explicitly listed above, so the caller falls back to the raw ticker.
    """
    return _ALL_NAMES.get(ticker)


def is_recognized_synthetic_ticker(ticker: str) -> bool:
    """`True` iff `ticker` is one of this codebase's own committed synthetic fixture tickers."""
    return ticker in SYNTHETIC_TICKERS


def all_tickers_are_recognized_synthetic(tickers: Iterable[str]) -> bool:
    """`True` iff every ticker in `tickers` is a recognized synthetic fixture ticker.

    Used by `web/templates/_decision_summary.html` (item 9) to decide
    whether a run's own holdings are entirely drawn from this codebase's
    built-in synthetic demonstration fixtures, so the page can label it
    "REPRODUCIBLE SYNTHETIC DEMONSTRATION" — never inferred from anything
    other than the tickers actually present, and `False` for an empty
    input (no tickers is not evidence of a synthetic demonstration).
    """
    tickers_list = list(tickers)
    if not tickers_list:
        return False
    return all(is_recognized_synthetic_ticker(ticker) for ticker in tickers_list)
