"""Tests for `web/security_names.py` -- IMPLEMENTATION_STATE.md Known Item 29 ("ticket
6.13b"), items 10/11: a small, explicit, local security-name lookup used for presentation
only.

No pipeline, no fixture, no HTTP round trip -- this module is pure Python
with no dependency on `domain/`/`pipeline/`/`adapters/`, so its own tests
exercise it directly.
"""

from __future__ import annotations

from portfolio_decision_engine.web.security_names import (
    SYNTHETIC_TICKERS,
    all_tickers_are_recognized_synthetic,
    is_recognized_synthetic_ticker,
    security_name,
)


def test_every_sample_balanced_synthetic_ticker_maps_to_a_synthetic_asset_name() -> None:
    """`fixtures/sample-balanced/portfolio.csv`'s own nine tickers (SYNA..SYNI, read
    directly this session) each resolve to a distinct, honestly-labelled synthetic name."""
    expected = {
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
    for ticker, name in expected.items():
        assert security_name(ticker) == name


def test_every_sample_broken_data_synthetic_ticker_maps_to_a_labelled_synthetic_name() -> None:
    """`fixtures/sample-broken-data/portfolio.csv`'s own four tickers (BRKNA..BRKND, read
    directly this session) each resolve to a synthetic name naming the broken-data
    demonstration, distinct from the sample-balanced set."""
    for letter in "ABCD":
        ticker = f"BRKN{letter}"
        name = security_name(ticker)
        assert name is not None
        assert name.startswith(f"Synthetic Asset {letter}")
        assert "broken-data" in name


def test_recognized_real_world_tickers_map_to_their_real_company_names() -> None:
    """The start page's own labelled real-world example (item 12): AAPL/MSFT/AMZN/GOOGL/NVDA."""
    expected = {
        "AAPL": "Apple Inc.",
        "MSFT": "Microsoft Corporation",
        "AMZN": "Amazon.com, Inc.",
        "GOOGL": "Alphabet Inc.",
        "NVDA": "NVIDIA Corporation",
    }
    for ticker, name in expected.items():
        assert security_name(ticker) == name


def test_an_unrecognized_ticker_returns_none_rather_than_a_guessed_name() -> None:
    """Item 10's own explicit instruction: "unknown ticker: display ticker only. Do not
    guess company names." -- proven for a ticker genuinely absent from the registry."""
    assert security_name("ZZZZ-NOT-A-REAL-OR-FIXTURE-TICKER") is None
    assert security_name("") is None


def test_is_recognized_synthetic_ticker_is_true_only_for_the_committed_fixture_tickers() -> None:
    for ticker in ("SYNA", "SYNI", "BRKNA", "BRKND"):
        assert is_recognized_synthetic_ticker(ticker) is True
    for ticker in ("AAPL", "MSFT", "UNKNOWN"):
        assert is_recognized_synthetic_ticker(ticker) is False


def test_synthetic_tickers_constant_matches_the_dedicated_per_fixture_checks_above() -> None:
    """`SYNTHETIC_TICKERS` is exactly the union of the two fixtures' own ticker sets --
    never silently wider or narrower than what the two tests above independently checked."""
    expected = {f"SYN{letter}" for letter in "ABCDEFGHI"} | {f"BRKN{letter}" for letter in "ABCD"}
    assert SYNTHETIC_TICKERS == expected


def test_all_tickers_are_recognized_synthetic_true_only_when_every_ticker_is_synthetic() -> None:
    assert all_tickers_are_recognized_synthetic(["SYNA", "SYNB", "SYNI"]) is True
    assert all_tickers_are_recognized_synthetic(["BRKNA", "BRKNB"]) is True
    # Mixed -- one real-world ticker among synthetic ones -- is not "entirely synthetic".
    assert all_tickers_are_recognized_synthetic(["SYNA", "AAPL"]) is False
    # Entirely real-world -- not synthetic at all.
    assert all_tickers_are_recognized_synthetic(["AAPL", "MSFT"]) is False
    # An unrecognized ticker is not evidence of a synthetic demonstration either.
    assert all_tickers_are_recognized_synthetic(["SYNA", "UNKNOWN"]) is False


def test_all_tickers_are_recognized_synthetic_is_false_for_an_empty_ticker_set() -> None:
    """No tickers is not evidence of a synthetic demonstration -- never a vacuous `True`."""
    assert all_tickers_are_recognized_synthetic([]) is False
