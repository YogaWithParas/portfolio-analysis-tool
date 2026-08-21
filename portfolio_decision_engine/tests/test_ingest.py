"""Tests for BUILD_BACKLOG.md ticket 4.3 — `domain/ingest.py` + `adapters/ingest.py`.

STAGE 1 INGEST's own FAILURE CONDITION table (TECH_SPEC.md §4), tested
individually against fabricated in-memory/temp-file CSV fixtures, per
the ticket brief's own instruction — never against the named demo
fixtures (`sample-bad-input`/`sample-broken-data`), which are Phase 5's
job.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from portfolio_decision_engine.adapters.ingest import (
    PortfolioFileUnreadableError,
    ingest_portfolio_from_csv_file,
    ingest_portfolio_from_csv_text,
    parse_portfolio_csv_text,
    read_portfolio_csv_file,
)
from portfolio_decision_engine.adapters.mandates import UnknownMandateError
from portfolio_decision_engine.domain.ingest import (
    TICKER_COLUMN_ALIASES,
    WEIGHT_COLUMN_ALIASES,
    DuplicateTickerInPortfolioError,
    MalformedPortfolioCsvError,
    NonPositiveWeightError,
    WeightSumOutOfRangeError,
    WeightUnit,
    build_portfolio_input,
    find_duplicate_tickers,
    interpret_units_and_build_weights,
    parse_raw_weight,
    select_ticker_and_weight_columns,
)

# =============================================================================
# Alias sets are disjoint -- a precondition every "ambiguous mapping"
# reasoning in this module depends on.
# =============================================================================


def test_ticker_and_weight_column_alias_sets_are_disjoint() -> None:
    """No column name can simultaneously match both roles -- a load-bearing invariant."""
    assert TICKER_COLUMN_ALIASES.isdisjoint(WEIGHT_COLUMN_ALIASES)


# =============================================================================
# select_ticker_and_weight_columns -- FAIL: no ticker/weight column,
# ambiguous mapping. V1 repair: exact match, never substring.
# =============================================================================


def test_select_columns_succeeds_for_a_well_formed_header() -> None:
    mapping = select_ticker_and_weight_columns(["ticker", "weight"])
    assert mapping.ticker_column == "ticker"
    assert mapping.weight_column == "weight"


def test_select_columns_matches_aliases_case_insensitively() -> None:
    mapping = select_ticker_and_weight_columns(["Symbol", "Allocation"])
    assert mapping.ticker_column == "Symbol"
    assert mapping.weight_column == "Allocation"


def test_select_columns_raises_when_no_ticker_column_identifiable() -> None:
    with pytest.raises(MalformedPortfolioCsvError, match="no ticker column"):
        select_ticker_and_weight_columns(["name", "weight"])


def test_select_columns_raises_when_no_weight_column_identifiable() -> None:
    with pytest.raises(MalformedPortfolioCsvError, match="no weight column"):
        select_ticker_and_weight_columns(["ticker", "amount"])


def test_select_columns_raises_when_two_columns_match_the_ticker_role() -> None:
    """Column mapping ambiguous: two columns match the same role (TECH_SPEC.md §4 STAGE 1)."""
    with pytest.raises(MalformedPortfolioCsvError, match="ambiguous"):
        select_ticker_and_weight_columns(["ticker", "symbol", "weight"])


def test_select_columns_raises_when_two_columns_match_the_weight_role() -> None:
    with pytest.raises(MalformedPortfolioCsvError, match="ambiguous"):
        select_ticker_and_weight_columns(["ticker", "weight", "pct"])


def test_select_columns_does_not_capture_ticker_weight_as_either_role() -> None:
    """The exact V1 defect this repairs: a column named `ticker_weight` is captured as
    neither the ticker nor the weight role (no substring matching), so the ambiguity
    is reported plainly rather than silently miscast.
    """
    with pytest.raises(MalformedPortfolioCsvError, match="no ticker column"):
        select_ticker_and_weight_columns(["ticker_weight", "date"])


# =============================================================================
# parse_raw_weight -- FAIL: non-numeric weights
# =============================================================================


def test_parse_raw_weight_accepts_a_valid_number() -> None:
    assert parse_raw_weight(" 0.25 ") == pytest.approx(0.25)


def test_parse_raw_weight_rejects_a_non_numeric_value() -> None:
    with pytest.raises(MalformedPortfolioCsvError, match="non-numeric"):
        parse_raw_weight("not-a-number")


# =============================================================================
# find_duplicate_tickers -- FAIL: duplicate tickers
# =============================================================================


def test_find_duplicate_tickers_returns_empty_for_no_duplicates() -> None:
    assert find_duplicate_tickers(["AAPL", "MSFT", "GOOG"]) == ()


def test_find_duplicate_tickers_names_every_duplicate_sorted() -> None:
    assert find_duplicate_tickers(["AAPL", "MSFT", "AAPL", "GOOG", "MSFT"]) == ("AAPL", "MSFT")


# =============================================================================
# interpret_units_and_build_weights -- the unit-interpretation / normalisation
# / long-only arithmetic, hand-verified.
# =============================================================================


def test_interpret_units_decimal_sum_within_tolerance_needs_no_normalisation() -> None:
    """Hand check: 0.6 + 0.4 = 1.0, already within [0.99, 1.01] -- decimal, not normalised."""
    result = interpret_units_and_build_weights([("AAPL", 0.6), ("MSFT", 0.4)])

    assert result.unit_interpretation is WeightUnit.DECIMAL
    assert result.normalized is False
    assert result.normalization_magnitude is None
    assert result.weights["AAPL"] == pytest.approx(0.6)
    assert result.weights["MSFT"] == pytest.approx(0.4)
    assert result.raw_weight_sum == pytest.approx(1.0)


def test_interpret_units_decimal_sum_outside_tolerance_normalises_and_reports_it() -> None:
    """Hand check: 0.5 + 0.4 = 0.9, outside [0.99,1.01] but inside [0.5,1.5] -- WARN-shaped
    normalisation: 0.5/0.9 = 0.5555..., 0.4/0.9 = 0.4444....
    """
    result = interpret_units_and_build_weights([("AAPL", 0.5), ("MSFT", 0.4)])

    assert result.unit_interpretation is WeightUnit.DECIMAL
    assert result.normalized is True
    assert result.normalization_magnitude == pytest.approx(0.1)
    assert result.weights["AAPL"] == pytest.approx(0.5 / 0.9)
    assert result.weights["MSFT"] == pytest.approx(0.4 / 0.9)
    assert sum(result.weights.values()) == pytest.approx(1.0)


def test_interpret_units_reads_a_plausible_percentage_sum_as_percentages() -> None:
    """Hand check: 60 + 40 = 100 -- outside [0.5,1.5] as decimal, but 100/100=1.0 is a
    plausible percentage reading -- WARN-shaped percentage interpretation, no further
    normalisation needed since the interpreted sum (1.0) is already within tolerance.
    """
    result = interpret_units_and_build_weights([("AAPL", 60.0), ("MSFT", 40.0)])

    assert result.unit_interpretation is WeightUnit.PERCENTAGE
    assert result.normalized is False
    assert result.weights["AAPL"] == pytest.approx(0.6)
    assert result.weights["MSFT"] == pytest.approx(0.4)
    assert result.raw_weight_sum == pytest.approx(100.0)


def test_interpret_units_percentage_reading_can_still_need_normalisation() -> None:
    """Hand check: 55 + 40 = 95 -- as percentage, 0.55 + 0.40 = 0.95, within [0.5,1.5] but
    outside [0.99,1.01] -- percentage interpretation AND normalisation both apply.
    Normalised: 0.55/0.95, 0.40/0.95.
    """
    result = interpret_units_and_build_weights([("AAPL", 55.0), ("MSFT", 40.0)])

    assert result.unit_interpretation is WeightUnit.PERCENTAGE
    assert result.normalized is True
    assert result.normalization_magnitude == pytest.approx(0.05)
    assert result.weights["AAPL"] == pytest.approx(0.55 / 0.95)
    assert result.weights["MSFT"] == pytest.approx(0.40 / 0.95)


def test_interpret_units_raises_when_sum_is_out_of_range_even_as_a_percentage() -> None:
    """Hand check: 5 + 3 = 8 -- as decimal, way outside [0.5,1.5]; as percentage,
    0.08, also outside [0.5,1.5] -- genuinely implausible under either reading.
    """
    with pytest.raises(WeightSumOutOfRangeError):
        interpret_units_and_build_weights([("AAPL", 5.0), ("MSFT", 3.0)])


def test_interpret_units_raises_for_a_non_positive_weight_long_only() -> None:
    with pytest.raises(NonPositiveWeightError):
        interpret_units_and_build_weights([("AAPL", 0.6), ("MSFT", -0.4), ("GOOG", 0.8)])


def test_interpret_units_raises_for_a_zero_weight_long_only() -> None:
    """A weight of exactly 0.0 is non-positive -- long-only means strictly greater than zero."""
    with pytest.raises(NonPositiveWeightError):
        interpret_units_and_build_weights([("AAPL", 0.0), ("MSFT", 1.0)])


# =============================================================================
# build_portfolio_input -- zero data rows, duplicate tickers via full orchestration
# =============================================================================


def test_build_portfolio_input_raises_for_zero_data_rows() -> None:
    with pytest.raises(MalformedPortfolioCsvError, match="zero data rows"):
        build_portfolio_input(["ticker", "weight"], [])


def test_build_portfolio_input_raises_for_duplicate_tickers() -> None:
    with pytest.raises(DuplicateTickerInPortfolioError):
        build_portfolio_input(
            ["ticker", "weight"], [["AAPL", "0.5"], ["AAPL", "0.5"]]
        )


def test_build_portfolio_input_succeeds_for_a_well_formed_table() -> None:
    result = build_portfolio_input(
        ["ticker", "weight"], [["AAPL", "0.6"], ["MSFT", "0.4"]]
    )
    assert result.weights.as_dict() == {"AAPL": pytest.approx(0.6), "MSFT": pytest.approx(0.4)}


def test_build_portfolio_input_column_order_can_differ_from_role_order() -> None:
    """The weight column appearing before the ticker column is handled correctly."""
    result = build_portfolio_input(
        ["weight", "ticker"], [["0.6", "AAPL"], ["0.4", "MSFT"]]
    )
    assert result.weights.as_dict() == {"AAPL": pytest.approx(0.6), "MSFT": pytest.approx(0.4)}


# =============================================================================
# adapters/ingest.py -- file unreadable / not CSV, plus the combined orchestration
# =============================================================================


def test_read_portfolio_csv_file_raises_for_a_missing_file(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist.csv"
    with pytest.raises(PortfolioFileUnreadableError):
        read_portfolio_csv_file(missing)


def test_read_portfolio_csv_file_reads_a_real_file(tmp_path: Path) -> None:
    csv_path = tmp_path / "portfolio.csv"
    csv_path.write_text("ticker,weight\nAAPL,0.6\nMSFT,0.4\n", encoding="utf-8")

    text = read_portfolio_csv_file(csv_path)

    assert "AAPL" in text


def test_parse_portfolio_csv_text_raises_for_empty_text() -> None:
    with pytest.raises(MalformedPortfolioCsvError):
        parse_portfolio_csv_text("")


def test_parse_portfolio_csv_text_drops_blank_trailing_lines() -> None:
    header, rows = parse_portfolio_csv_text("ticker,weight\nAAPL,0.6\nMSFT,0.4\n\n")

    assert header == ["ticker", "weight"]
    assert rows == [["AAPL", "0.6"], ["MSFT", "0.4"]]


def test_ingest_portfolio_from_csv_text_succeeds_against_the_real_committed_mandate() -> None:
    """End-to-end success: a well-formed CSV plus the real, committed `balanced-mandate-v1`."""
    csv_text = "ticker,weight\nAAPL,0.6\nMSFT,0.4\n"

    portfolio_input, mandate = ingest_portfolio_from_csv_text(csv_text, "balanced-mandate-v1")

    assert portfolio_input.weights.as_dict() == {
        "AAPL": pytest.approx(0.6),
        "MSFT": pytest.approx(0.4),
    }
    assert mandate.mandate_id == "balanced-mandate-v1"


def test_ingest_portfolio_from_csv_text_raises_unknown_mandate_error() -> None:
    """FAIL: unknown mandate id (TECH_SPEC.md §4 STAGE 1)."""
    csv_text = "ticker,weight\nAAPL,0.6\nMSFT,0.4\n"

    with pytest.raises(UnknownMandateError):
        ingest_portfolio_from_csv_text(csv_text, "no-such-mandate-id")


def test_ingest_portfolio_from_csv_text_propagates_a_csv_shape_defect() -> None:
    """A malformed portfolio CSV fails before the mandate is even resolved."""
    csv_text = "ticker,weight\nAAPL,0.6\nAAPL,0.4\n"

    with pytest.raises(DuplicateTickerInPortfolioError):
        ingest_portfolio_from_csv_text(csv_text, "balanced-mandate-v1")


def test_ingest_portfolio_from_csv_file_succeeds_end_to_end(tmp_path: Path) -> None:
    csv_path = tmp_path / "portfolio.csv"
    csv_path.write_text("ticker,weight\nAAPL,0.6\nMSFT,0.4\n", encoding="utf-8")

    portfolio_input, mandate = ingest_portfolio_from_csv_file(csv_path, "balanced-mandate-v1")

    assert portfolio_input.weights.as_dict() == {
        "AAPL": pytest.approx(0.6),
        "MSFT": pytest.approx(0.4),
    }
    assert mandate.mandate_id == "balanced-mandate-v1"


def test_ingest_portfolio_from_csv_file_raises_for_an_unreadable_file(tmp_path: Path) -> None:
    """FAIL: file unreadable (TECH_SPEC.md §4 STAGE 1)."""
    missing = tmp_path / "does-not-exist.csv"

    with pytest.raises(PortfolioFileUnreadableError):
        ingest_portfolio_from_csv_file(missing, "balanced-mandate-v1")
