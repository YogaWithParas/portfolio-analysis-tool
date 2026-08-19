"""Tests for BUILD_BACKLOG.md ticket 1.2 — ticker-labelled `Weights` and `Holdings`.

Acceptance criterion: "Constructing from mismatched labels raises
`UniverseMismatch`."

TECH_SPEC.md §3.1: "portfolio.py        Holdings, Weights (ticker-labelled,
never positional)". This module tests three things:

1. `Weights` is genuinely ticker-labelled — looked up by ticker string,
   with no defined positional-index behaviour (clause (a)).
2. `Weights.for_universe(...)` raises `UniverseMismatch` when the
   value labels do not exactly match the given universe — the literal
   acceptance criterion (clause (b)) — and succeeds when they do match
   (clause (c)).
3. `Holdings` provides the same minimal ticker-labelled construction
   and access behaviour (clause (d)).
"""

from __future__ import annotations

import pytest

from portfolio_decision_engine.domain.portfolio import Holdings, UniverseMismatch, Weights

# --- (a) Weights is genuinely ticker-labelled, never positional -----------


def test_weights_value_is_looked_up_by_ticker_string() -> None:
    """`Weights['AAPL']` returns the weight recorded against that ticker."""
    w = Weights({"AAPL": 0.6, "MSFT": 0.4})

    assert w["AAPL"] == pytest.approx(0.6)
    assert w["MSFT"] == pytest.approx(0.4)


def test_weights_has_no_defined_positional_index_behaviour() -> None:
    """`Weights[0]` is not "the first weight" the way a list's `[0]` would be.

    There is no ticker named `0` in this portfolio, so integer indexing
    raises `KeyError` — exactly like asking a dict for an absent key —
    rather than silently returning whichever entry happens to be first
    in insertion or sorted order. This is the concrete difference
    between "ticker-labelled" and "positional".
    """
    w = Weights({"AAPL": 0.6, "MSFT": 0.4})

    with pytest.raises(KeyError):
        _ = w[0]  # type: ignore[index]


def test_weights_tickers_property_is_sorted_and_complete() -> None:
    """`.tickers` exposes every ticker, in deterministic sorted order (TECH_SPEC.md §7)."""
    w = Weights({"MSFT": 0.4, "AAPL": 0.6})

    assert w.tickers == ("AAPL", "MSFT")


def test_weights_as_dict_returns_a_defensive_copy() -> None:
    """`.as_dict()` returns the ticker->weight mapping; mutating it does not alter `Weights`."""
    w = Weights({"AAPL": 0.6, "MSFT": 0.4})

    d = w.as_dict()
    d["AAPL"] = 999.0

    assert w["AAPL"] == pytest.approx(0.6)


def test_weights_supports_ticker_membership_and_length() -> None:
    """Standard mapping protocol works by ticker: `in`, `len`, iteration yields tickers."""
    w = Weights({"AAPL": 0.6, "MSFT": 0.4})

    assert "AAPL" in w
    assert "GOOG" not in w
    assert len(w) == 2
    assert set(iter(w)) == {"AAPL", "MSFT"}


# --- (b) constructing from mismatched labels raises UniverseMismatch ------


def test_for_universe_raises_universe_mismatch_when_a_ticker_is_missing_from_values() -> None:
    """A universe ticker absent from the supplied values is a mismatch.

    Universe declares {AAPL, MSFT, GOOG}; values only cover
    {AAPL, MSFT} — GOOG is missing. This is the literal acceptance
    criterion: "Constructing from mismatched labels raises
    UniverseMismatch."
    """
    universe = ["AAPL", "MSFT", "GOOG"]
    values = {"AAPL": 0.5, "MSFT": 0.5}

    with pytest.raises(UniverseMismatch):
        Weights.for_universe(universe, values)


def test_for_universe_raises_universe_mismatch_when_values_has_an_extra_ticker() -> None:
    """A ticker present in the supplied values but not in the declared universe is a mismatch."""
    universe = ["AAPL", "MSFT"]
    values = {"AAPL": 0.4, "MSFT": 0.4, "TSLA": 0.2}

    with pytest.raises(UniverseMismatch):
        Weights.for_universe(universe, values)


def test_for_universe_mismatch_reports_missing_and_extra_tickers() -> None:
    """The raised UniverseMismatch names which tickers are missing and which are extra."""
    universe = ["AAPL", "MSFT", "GOOG"]
    values = {"AAPL": 0.5, "TSLA": 0.5}

    with pytest.raises(UniverseMismatch) as excinfo:
        Weights.for_universe(universe, values)

    message = str(excinfo.value)
    assert "MSFT" in message
    assert "GOOG" in message
    assert "TSLA" in message


# --- (c) constructing from matching/consistent labels succeeds ------------


def test_for_universe_succeeds_when_value_labels_exactly_match_the_universe() -> None:
    """No mismatch when the value labels are exactly the declared universe (any order)."""
    universe = ["GOOG", "AAPL", "MSFT"]
    values = {"AAPL": 0.2, "MSFT": 0.3, "GOOG": 0.5}

    w = Weights.for_universe(universe, values)

    assert w.tickers == ("AAPL", "GOOG", "MSFT")
    assert w["GOOG"] == pytest.approx(0.5)


def test_canonical_constructor_accepts_a_plain_ticker_to_weight_mapping() -> None:
    """The ordinary `Weights({...})` constructor (no universe check) succeeds for a plain dict."""
    w = Weights({"AAPL": 0.6, "MSFT": 0.4})

    assert w.as_dict() == {"AAPL": 0.6, "MSFT": 0.4}


def test_weights_equality_is_by_ticker_content_not_identity() -> None:
    """Two `Weights` built from equal mappings compare equal, independent of construction order."""
    w1 = Weights({"AAPL": 0.6, "MSFT": 0.4})
    w2 = Weights.for_universe(["MSFT", "AAPL"], {"MSFT": 0.4, "AAPL": 0.6})

    assert w1 == w2


# --- (d) Holdings: minimal ticker-labelled counterpart --------------------


def test_holdings_is_constructed_from_a_ticker_to_quantity_mapping_and_looked_up_by_ticker() -> (
    None
):
    """`Holdings` stores ticker -> quantity and is addressed only by ticker, like `Weights`."""
    h = Holdings({"AAPL": 100.0, "MSFT": 50.0})

    assert h["AAPL"] == pytest.approx(100.0)
    assert h.tickers == ("AAPL", "MSFT")
    assert h.as_dict() == {"AAPL": 100.0, "MSFT": 50.0}


def test_holdings_has_no_defined_positional_index_behaviour() -> None:
    """`Holdings[0]` raises `KeyError`, mirroring `Weights`'s never-positional guarantee."""
    h = Holdings({"AAPL": 100.0, "MSFT": 50.0})

    with pytest.raises(KeyError):
        _ = h[0]  # type: ignore[index]


def test_weights_repr_names_the_type_and_shows_its_contents() -> None:
    """`repr(Weights(...))` identifies the type by name, aiding debugging/test failure output."""
    w = Weights({"AAPL": 0.6})

    assert repr(w) == "Weights({'AAPL': 0.6})"


def test_holdings_and_weights_are_distinct_types() -> None:
    """`Holdings` and `Weights` are distinct, non-interchangeable domain types."""
    h = Holdings({"AAPL": 100.0})
    w = Weights({"AAPL": 100.0})

    assert type(h) is not type(w)
    assert h != w
