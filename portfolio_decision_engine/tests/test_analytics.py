"""Tests for BUILD_BACKLOG.md ticket 1.3 — returns and mu per `RET_ARITH_ANN`.

Acceptance criterion: "Matches a hand-computed 5-row example to 1e-10."

TECH_SPEC.md §2: `RET_ARITH_ANN` = "mean(daily simple returns) x 252".
TECH_SPEC.md §4 STAGE 3 PROCESS: "Compute daily simple returns; drop
the first row only; estimate mu per RET_ARITH_ANN". This module tests:

1. The literal acceptance criterion: a hand-computed 5-row single-ticker
   example, derived independently via `fractions.Fraction` (exact
   rational arithmetic) — a calculation path with no dependency on this
   repository's implementation — matched to 1e-10.
2. Per-ticker independence: a second ticker's prices do not leak into
   the first ticker's mu.
3. "Drop the first row only": a 5-row price panel yields exactly 4
   return rows, and a NaN elsewhere in the panel does not cause an
   unrelated ticker's return row to be dropped.
4. `ExpectedReturns` is genuinely ticker-labelled, never positional.
5. `RET_ARITH_ANN` and `TRADING_DAYS` are referenced by identity from
   `conventions.py`, not restated.
"""

from __future__ import annotations

from fractions import Fraction

import pandas as pd
import pytest

from portfolio_decision_engine.domain import conventions
from portfolio_decision_engine.domain.analytics import (
    RET_ARITH_ANN,
    TRADING_DAYS,
    ExpectedReturns,
    ReturnSet,
    daily_simple_returns,
    expected_returns,
)


def _dates(n: int) -> pd.DatetimeIndex:
    return pd.date_range("2024-01-01", periods=n, freq="D")


# TRADING_DAYS.value is typed `int | float | None` in conventions.py (None
# is valid for conventions that are formulas rather than a single number);
# for TRADING_DAYS specifically it is always the real usable int 252
# (test_conventions.py asserts this identity as ticket 1.1's acceptance
# criterion). This local, type-narrowed constant lets the hand-computed
# reference derivations below multiply a `Fraction` by it directly, while
# still deriving from `TRADING_DAYS.value` itself (identity reference, not
# a restated literal).
assert TRADING_DAYS.value is not None
TRADING_DAYS_VALUE: int = int(TRADING_DAYS.value)


# --- 1. The literal acceptance criterion: hand-computed 5-row example -----


def test_expected_return_matches_hand_computed_five_row_example_to_1e_10() -> None:
    """AC (ticket 1.3): "Matches a hand-computed 5-row example to 1e-10."

    Five AAPL closing prices (date0..date4): 100, 105, 100, 110, 99.
    Daily simple returns (r_t = (p_t - p_{t-1}) / p_{t-1}), as exact
    fractions:

        r1 = (105 - 100) / 100 =   5/100  =  1/20
        r2 = (100 - 105) / 105 =  -5/105  = -1/21
        r3 = (110 - 100) / 100 =  10/100  =  1/10
        r4 = ( 99 - 110) / 110 = -11/110  = -1/10

    Sum   = 1/20 - 1/21 + 1/10 - 1/10
          = 1/20 - 1/21                       (+1/10 and -1/10 cancel)
          = (21 - 20) / 420 = 1/420
    Mean  = (1/420) / 4 = 1/1680
    mu (RET_ARITH_ANN) = mean x TRADING_DAYS.value = (1/1680) x 252
                       = 252/1680 = 3/20 = 0.15

    This derivation uses `Fraction` (exact rational arithmetic) — a
    calculation path entirely independent of the DataFrame-based
    implementation under test — so the two can only agree if the
    implementation's arithmetic is genuinely correct, not merely
    self-consistent.
    """
    prices = pd.DataFrame({"AAPL": [100.0, 105.0, 100.0, 110.0, 99.0]}, index=_dates(5))

    r1 = Fraction(105 - 100, 100)
    r2 = Fraction(100 - 105, 105)
    r3 = Fraction(110 - 100, 100)
    r4 = Fraction(99 - 110, 110)
    exact_mean = (r1 + r2 + r3 + r4) / 4
    exact_mu = exact_mean * TRADING_DAYS_VALUE

    assert exact_mu == Fraction(3, 20)  # sanity-check the hand derivation itself
    reference_mu = float(exact_mu)
    assert reference_mu == pytest.approx(0.15, abs=1e-10)

    returns = daily_simple_returns(prices)
    mu = expected_returns(returns)

    assert mu["AAPL"] == pytest.approx(reference_mu, abs=1e-10)


# --- 2. Per-ticker independence --------------------------------------------


def test_expected_return_is_computed_independently_per_ticker() -> None:
    """A second ticker's prices do not influence the first ticker's mu.

    TICKER_A carries the same five prices as the hand-computed example
    above (mu = 0.15, exactly). TICKER_B carries unrelated prices:
    200, 220, 198, 220, 242, independently hand-computed as:

        r1 = (220 - 200) / 200 =  20/200 =  1/10
        r2 = (198 - 220) / 220 = -22/220 = -1/10
        r3 = (220 - 198) / 198 =  22/198 =  1/9
        r4 = (242 - 220) / 220 =  22/220 =  1/10

    Sum  = 1/10 - 1/10 + 1/9 + 1/10 = 1/9 + 1/10 = (10 + 9)/90 = 19/90
    Mean = (19/90) / 4 = 19/360
    mu   = (19/360) x 252 = 4788/360 = 133/10 = 13.3

    If TICKER_A's mu here differed from the single-ticker case, or if
    TICKER_B's mu were contaminated by TICKER_A's data, this would be a
    cross-ticker leakage bug.
    """
    prices = pd.DataFrame(
        {
            "TICKER_A": [100.0, 105.0, 100.0, 110.0, 99.0],
            "TICKER_B": [200.0, 220.0, 198.0, 220.0, 242.0],
        },
        index=_dates(5),
    )

    r1_b = Fraction(220 - 200, 200)
    r2_b = Fraction(198 - 220, 220)
    r3_b = Fraction(220 - 198, 198)
    r4_b = Fraction(242 - 220, 220)
    exact_mean_b = (r1_b + r2_b + r3_b + r4_b) / 4
    exact_mu_b = exact_mean_b * TRADING_DAYS_VALUE

    assert exact_mu_b == Fraction(133, 10)
    reference_mu_b = float(exact_mu_b)

    returns = daily_simple_returns(prices)
    mu = expected_returns(returns)

    assert mu["TICKER_A"] == pytest.approx(0.15, abs=1e-10)
    assert mu["TICKER_B"] == pytest.approx(reference_mu_b, abs=1e-10)


# --- 3. "Drop the first row only" -------------------------------------------


def test_daily_simple_returns_drops_only_the_first_row() -> None:
    """A 5-row price panel yields exactly 4 return rows, not fewer.

    Guards against an accidental `dropna()`-across-all-columns bug: only
    the first (necessarily undefined) row is dropped, regardless of
    whether some other row/ticker combination contains a NaN.
    """
    prices = pd.DataFrame(
        {
            "TICKER_A": [100.0, 105.0, 100.0, 110.0, 99.0],
            "TICKER_B": [200.0, 220.0, float("nan"), 220.0, 242.0],
        },
        index=_dates(5),
    )

    returns = daily_simple_returns(prices)

    assert len(returns) == 4


def test_a_nan_in_one_ticker_does_not_drop_another_tickers_return_row() -> None:
    """TICKER_B's mid-series NaN price must not remove TICKER_A's data for that date.

    CLAUDE.md / TECH_SPEC.md §4 STAGE 2: "Never silently drop, substitute
    or reweight an asset." A joint `dropna()` across the whole panel
    would silently discard TICKER_A's perfectly good return for the
    affected date merely because TICKER_B was missing a price that day —
    this test would fail against such an implementation.

    TICKER_B's own missing price (index 2) must surface as a genuine NaN
    return, not be silently forward-filled into a fabricated return —
    `pandas.DataFrame.pct_change`'s historical default does exactly that
    substitution, which is why the implementation must pass
    `fill_method=None` explicitly.
    """
    prices = pd.DataFrame(
        {
            "TICKER_A": [100.0, 105.0, 100.0, 110.0, 99.0],
            "TICKER_B": [200.0, 220.0, float("nan"), 220.0, 242.0],
        },
        index=_dates(5),
    )

    returns = daily_simple_returns(prices)
    ticker_a_returns = returns.for_ticker("TICKER_A")
    ticker_b_returns = returns.for_ticker("TICKER_B")

    assert len(ticker_a_returns) == 4
    assert ticker_a_returns.isna().sum() == 0
    # Third return row (original price index 3 vs 2): (110 - 100) / 100.
    assert ticker_a_returns.iloc[2] == pytest.approx((110.0 - 100.0) / 100.0, abs=1e-10)

    # TICKER_B's return rows that depend on the missing price (original
    # price index 2, i.e. return rows at .iloc[1] and .iloc[2] after the
    # first row is dropped) are genuinely NaN — not a fabricated
    # forward-filled value.
    assert pd.isna(ticker_b_returns.iloc[1])
    assert pd.isna(ticker_b_returns.iloc[2])


# --- 4. ExpectedReturns is genuinely ticker-labelled, never positional -----


def test_expected_returns_is_looked_up_by_ticker_string() -> None:
    """`ExpectedReturns['AAPL']` returns AAPL's mu, addressed only by ticker."""
    prices = pd.DataFrame({"AAPL": [100.0, 105.0, 100.0, 110.0, 99.0]}, index=_dates(5))

    mu = expected_returns(daily_simple_returns(prices))

    assert isinstance(mu, ExpectedReturns)
    assert mu.tickers == ("AAPL",)
    assert mu["AAPL"] == pytest.approx(0.15, abs=1e-10)


def test_expected_returns_has_no_defined_positional_index_behaviour() -> None:
    """`ExpectedReturns[0]` raises `KeyError`, mirroring `Weights`/`Holdings`."""
    prices = pd.DataFrame({"AAPL": [100.0, 105.0, 100.0, 110.0, 99.0]}, index=_dates(5))

    mu = expected_returns(daily_simple_returns(prices))

    with pytest.raises(KeyError):
        _ = mu[0]  # type: ignore[index]


def test_return_set_for_ticker_raises_key_error_for_an_unknown_ticker() -> None:
    """`ReturnSet.for_ticker` on an absent ticker raises `KeyError`, not a silent default."""
    prices = pd.DataFrame({"AAPL": [100.0, 105.0, 100.0, 110.0, 99.0]}, index=_dates(5))

    returns = daily_simple_returns(prices)

    with pytest.raises(KeyError):
        returns.for_ticker("MSFT")


def test_return_set_repr_names_the_type_tickers_and_row_count() -> None:
    """`repr(ReturnSet(...))` identifies the type, tickers and row count, aiding debugging."""
    prices = pd.DataFrame({"AAPL": [100.0, 105.0, 100.0, 110.0, 99.0]}, index=_dates(5))

    returns = daily_simple_returns(prices)

    assert repr(returns) == "ReturnSet(tickers=('AAPL',), rows=4)"


def test_return_set_tickers_property_is_sorted() -> None:
    """`ReturnSet.tickers` lists tickers in deterministic sorted order (TECH_SPEC.md §7)."""
    prices = pd.DataFrame(
        {
            "MSFT": [100.0, 101.0, 102.0, 103.0, 104.0],
            "AAPL": [100.0, 105.0, 100.0, 110.0, 99.0],
        },
        index=_dates(5),
    )

    returns = daily_simple_returns(prices)

    assert isinstance(returns, ReturnSet)
    assert returns.tickers == ("AAPL", "MSFT")


# --- 5. Conventions are referenced by identity, not restated ---------------


def test_ret_arith_ann_and_trading_days_are_the_same_objects_as_in_conventions_module() -> None:
    """analytics.py imports RET_ARITH_ANN/TRADING_DAYS by identity, not by restating them."""
    assert RET_ARITH_ANN is conventions.RET_ARITH_ANN
    assert TRADING_DAYS is conventions.TRADING_DAYS


def test_expected_returns_records_the_ret_arith_ann_convention_by_identity() -> None:
    """`ExpectedReturns.convention` is the actual `RET_ARITH_ANN` object, not a copy/restatement."""
    assert ExpectedReturns.convention is conventions.RET_ARITH_ANN
