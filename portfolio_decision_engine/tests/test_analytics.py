"""Tests for BUILD_BACKLOG.md tickets 1.3 and 1.4 — analytics.py.

Ticket 1.3 acceptance criterion: "Matches a hand-computed 5-row example
to 1e-10."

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

Ticket 1.4 acceptance criterion: "Matches a hand-computed example; a
test asserts it is *not* equal to `Sum_i w_i . CAGR_i` — V1's error,
pinned as a regression." Sections 6-9 below test `realized_cagr()` and
`daily_rebalanced_portfolio_returns()`:

6. The hand-computed example: a two-asset, daily-rebalanced portfolio
   whose exact growth factor is derived via `fractions.Fraction`
   (exact rational compounding), then annualised via a raw `**`
   computation written independently in the test (not by calling
   `realized_cagr`), matched to 1e-9.
7. The mandatory regression test pinning V1's exact historical bug:
   the correct, compounded, daily-rebalanced portfolio
   `RET_CAGR_REALIZED` is asserted to differ *substantially* from the
   naive `Sum_i w_i . CAGR_i` (each `CAGR_i` independently compounded
   on that asset's own return series) — V1's actual formula.
8. `daily_rebalanced_portfolio_returns` correctness/invariants: matches
   `Sum_i w_i . r_i,t` per day; raises `UniverseMismatch` on a
   ticker-label mismatch; propagates (never silently drops) a NaN.
9. `RealizedCAGR`/`realized_cagr` edge cases and identity: zero/negative
   growth and non-positive calendar span both raise `ValueError`;
   `RealizedCAGR.convention is RET_CAGR_REALIZED`.
"""

from __future__ import annotations

from fractions import Fraction

import pandas as pd
import pytest

from portfolio_decision_engine.domain import conventions
from portfolio_decision_engine.domain.analytics import (
    RET_ARITH_ANN,
    RET_CAGR_REALIZED,
    TRADING_DAYS,
    ExpectedReturns,
    RealizedCAGR,
    ReturnSet,
    daily_rebalanced_portfolio_returns,
    daily_simple_returns,
    expected_returns,
    realized_cagr,
)
from portfolio_decision_engine.domain.portfolio import UniverseMismatch, Weights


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


# ============================================================================
# Ticket 1.4 — RET_CAGR_REALIZED (realized_cagr, daily_rebalanced_portfolio_returns)
# ============================================================================


def _quarterly_dates() -> pd.DatetimeIndex:
    """Five quarterly dates spanning exactly one calendar year (2023-01-01..2024-01-01).

    Deliberately spaced apart (rather than daily) so a small, four-return
    hand-computed example spans a plausible ~1-year calendar window —
    keeping the calendar-span annualisation exponent (`365.25 /
    calendar_days_elapsed`) close to 1, which keeps floating-point
    rounding in the underlying (non-exact-binary) decimal prices from
    being amplified into a visible discrepancy once raised to a large
    power. 2023 is not a leap year, so this span is exactly 365 days
    from 2023-01-01 to 2024-01-01.
    """
    return pd.DatetimeIndex(
        ["2023-01-01", "2023-04-01", "2023-07-01", "2023-10-01", "2024-01-01"]
    )


# --- 6. The hand-computed example -------------------------------------------


def test_realized_cagr_of_daily_rebalanced_portfolio_matches_a_hand_computed_example() -> None:
    """AC (ticket 1.4): "Matches a hand-computed example."

    Two tickers, each growing (or shrinking) at an exact constant rate
    every period:

        TICKER_A: +10% every period  -> prices 100, 110, 121, 133.1, 146.41
        TICKER_B:  -5% every period  -> prices 100, 95, 90.25, 85.7375, 81.450625

    Weights: 0.5 / 0.5. Under daily (here: per-period) rebalancing to
    fixed target weights, the portfolio's return each period is exactly
    the simple weighted sum of the two constituent returns (no drift
    term — see `daily_rebalanced_portfolio_returns`'s docstring):

        r_portfolio = 0.5 x (1/10) + 0.5 x (-1/20) = 1/20 - 1/40 = 1/40 = 0.025

    This is the same every period (both constituent returns are
    constant), so the cumulative growth factor over the 4 periods is,
    as an exact `Fraction` (rational arithmetic, no floating-point
    rounding):

        growth = (1 + 1/40)^4 = (41/40)^4 = 41^4 / 40^4 = 2825761 / 2560000
               = 1.103812890625  (exact decimal — 2560000 = 2^13 x 5^7 x ...
                 handles this particular fraction exactly in decimal)

    The four return dates span 2023-04-01 (first quarterly return) to
    2024-01-01 (last), which is 275 calendar days (verified directly by
    `pandas.Timestamp` subtraction — ordinary calendar arithmetic, not
    part of the compounding logic under test). Annualising by calendar
    span (TECH_SPEC.md §2, NOT `TRADING_DAYS.value` — see
    `analytics.py`'s module docstring):

        years_elapsed = 275 / 365.25
        CAGR = growth ** (1 / years_elapsed) - 1
             = growth ** (365.25 / 275) - 1

    The `growth ** (...)` exponentiation itself is irrational in
    general and cannot be done with exact `Fraction` arithmetic, so
    that final step is computed here with plain Python `**` — a
    calculation path written independently in this test, not by
    calling `realized_cagr()` and trusting it.
    """
    dates = _quarterly_dates()
    prices = pd.DataFrame(
        {
            "TICKER_A": [100.0, 110.0, 121.0, 133.1, 146.41],
            "TICKER_B": [100.0, 95.0, 90.25, 85.7375, 81.450625],
        },
        index=dates,
    )
    weights = Weights.for_universe(
        ["TICKER_A", "TICKER_B"], {"TICKER_A": 0.5, "TICKER_B": 0.5}
    )

    # --- independent hand-derived reference ---
    exact_period_return = Fraction(1, 2) * Fraction(1, 10) + Fraction(1, 2) * Fraction(-1, 20)
    assert exact_period_return == Fraction(1, 40)

    exact_growth = (1 + exact_period_return) ** 4
    assert exact_growth == Fraction(2825761, 2560000)
    growth_float = float(exact_growth)
    assert growth_float == pytest.approx(1.103812890625, abs=1e-12)

    return_dates = dates[1:]  # first price row is dropped by daily_simple_returns
    calendar_days_elapsed = (return_dates[-1] - return_dates[0]).days
    assert calendar_days_elapsed == 275

    years_elapsed = calendar_days_elapsed / 365.25
    reference_cagr = growth_float ** (1.0 / years_elapsed) - 1.0

    # --- implementation under test ---
    returns = daily_simple_returns(prices)
    portfolio_returns = daily_rebalanced_portfolio_returns(returns, weights)
    result = realized_cagr(portfolio_returns)

    assert isinstance(result, RealizedCAGR)
    assert result.value == pytest.approx(reference_cagr, abs=1e-9)


# --- 7. The mandatory regression test pinning V1's exact bug ----------------


def test_correct_portfolio_cagr_differs_from_v1s_naive_weighted_sum_of_per_asset_cagr() -> None:
    """AC (ticket 1.4): "a test asserts it is *not* equal to `Sum_i w_i . CAGR_i` — V1's error."

    `research/V1_AUDIT.md`: V1 computed portfolio return as
    `np.dot(normalized_weights, list(cagr.values()))` — i.e.
    `Sum_i w_i . CAGR_i`, the weighted average of each asset's own,
    independently-compounded geometric return. Geometric returns are
    not linear in weights (Jensen's inequality / volatility drag), so
    this is not the CAGR of any actual portfolio; V1_AUDIT.md's real
    example found the two bases 1.48-2.60 percentage points apart.

    Two tickers with alternating, substantially different daily returns
    (so each has real volatility, not a flat trend) over a 40-day
    (39-return) window:

        TICKER_X: alternates +8% / -3%
        TICKER_Y: alternates -6% / +9%

    Weights 0.5 / 0.5. This test computes:

    (a) the CORRECT `RET_CAGR_REALIZED`: `realized_cagr()` applied to
        the actual daily-rebalanced portfolio return series built by
        `daily_rebalanced_portfolio_returns()`;
    (b) V1's NAIVE formula: `Sum_i w_i . CAGR_i`, where each `CAGR_i`
        is `realized_cagr()` applied to that ticker's own return series
        independently (a different, legitimate call site from (a) — not
        the same computation reused).

    and asserts they differ by a substantial, non-rounding-noise
    margin, permanently pinning V1's historical bug as a regression.

    Note: because the window is only 38 calendar days, calendar-span
    annualisation (dividing by `38/365.25`) extrapolates these large
    daily swings into large annualised percentages on both sides of the
    comparison. That is an expected, correct consequence of the
    calendar-span annualisation convention applied to a short, volatile
    window -- not a realism claim about actual portfolio returns -- and
    it does not affect the validity of the inequality being tested.
    """
    n_periods = 39
    x_period_returns = [0.08 if i % 2 == 0 else -0.03 for i in range(n_periods)]
    y_period_returns = [-0.06 if i % 2 == 0 else 0.09 for i in range(n_periods)]

    x_prices = [100.0]
    for r in x_period_returns:
        x_prices.append(x_prices[-1] * (1.0 + r))
    y_prices = [100.0]
    for r in y_period_returns:
        y_prices.append(y_prices[-1] * (1.0 + r))

    dates = pd.date_range("2023-01-01", periods=n_periods + 1, freq="D")
    prices = pd.DataFrame({"TICKER_X": x_prices, "TICKER_Y": y_prices}, index=dates)
    weights = Weights.for_universe(
        ["TICKER_X", "TICKER_Y"], {"TICKER_X": 0.5, "TICKER_Y": 0.5}
    )

    returns = daily_simple_returns(prices)

    # (a) correct: compounded, daily-rebalanced portfolio CAGR
    portfolio_returns = daily_rebalanced_portfolio_returns(returns, weights)
    correct_portfolio_cagr = realized_cagr(portfolio_returns).value

    # (b) V1's naive formula: Sum_i w_i . CAGR_i (each compounded on its OWN series)
    cagr_x = realized_cagr(returns.for_ticker("TICKER_X")).value
    cagr_y = realized_cagr(returns.for_ticker("TICKER_Y")).value
    v1_naive_weighted_sum = weights["TICKER_X"] * cagr_x + weights["TICKER_Y"] * cagr_y

    difference = abs(correct_portfolio_cagr - v1_naive_weighted_sum)

    # V1_AUDIT.md's real-world example differed by 1.48-2.60 percentage
    # points (0.0148-0.0260 in decimal terms). 0.01 (one percentage
    # point) is comfortably below that and far above any plausible
    # floating-point rounding noise (which would be ~1e-9 or smaller).
    assert difference > 0.01
    assert correct_portfolio_cagr != pytest.approx(v1_naive_weighted_sum, rel=1e-6, abs=1e-9)


# --- 8. daily_rebalanced_portfolio_returns correctness/invariants ----------


def test_daily_rebalanced_portfolio_returns_matches_the_simple_weighted_sum_per_day() -> None:
    """Each day's portfolio return is exactly `Sum_i w_i . r_i,t` — verified per row."""
    dates = _dates(4)
    prices = pd.DataFrame(
        {
            "TICKER_A": [100.0, 108.0, 101.0, 115.0],
            "TICKER_B": [50.0, 49.0, 52.5, 50.0],
        },
        index=dates,
    )
    weights = Weights.for_universe(
        ["TICKER_A", "TICKER_B"], {"TICKER_A": 0.3, "TICKER_B": 0.7}
    )

    returns = daily_simple_returns(prices)
    portfolio_returns = daily_rebalanced_portfolio_returns(returns, weights)

    ret_a = returns.for_ticker("TICKER_A")
    ret_b = returns.for_ticker("TICKER_B")
    for i in range(len(portfolio_returns)):
        expected_row = 0.3 * ret_a.iloc[i] + 0.7 * ret_b.iloc[i]
        assert portfolio_returns.iloc[i] == pytest.approx(expected_row, abs=1e-12)


def test_daily_rebalanced_portfolio_returns_raises_on_ticker_mismatch() -> None:
    """A `Weights` universe that does not exactly match the return set's tickers raises."""
    prices = pd.DataFrame(
        {
            "TICKER_A": [100.0, 105.0, 100.0, 110.0, 99.0],
            "TICKER_B": [200.0, 220.0, 198.0, 220.0, 242.0],
        },
        index=_dates(5),
    )
    returns = daily_simple_returns(prices)
    mismatched_weights = Weights({"TICKER_A": 0.5, "TICKER_C": 0.5})

    with pytest.raises(UniverseMismatch):
        daily_rebalanced_portfolio_returns(returns, mismatched_weights)


def test_daily_rebalanced_portfolio_returns_propagates_a_nan_rather_than_dropping_it() -> None:
    """CLAUDE.md: never silently drop/reweight an asset — a missing return yields NaN, not 0.

    If the implementation used `.sum(skipna=True)` (pandas' default),
    a NaN in one ticker's return on a given day would be silently
    treated as a zero contribution, effectively and invisibly
    reweighting the portfolio onto the remaining asset(s) for that day.
    """
    prices = pd.DataFrame(
        {
            "TICKER_A": [100.0, 105.0, 100.0, 110.0, 99.0],
            "TICKER_B": [200.0, 220.0, float("nan"), 220.0, 242.0],
        },
        index=_dates(5),
    )
    weights = Weights.for_universe(
        ["TICKER_A", "TICKER_B"], {"TICKER_A": 0.5, "TICKER_B": 0.5}
    )

    returns = daily_simple_returns(prices)
    portfolio_returns = daily_rebalanced_portfolio_returns(returns, weights)

    # TICKER_B's price is NaN at original index 2, which makes its
    # return rows at .iloc[1] and .iloc[2] (after the first row drop) NaN.
    assert pd.isna(portfolio_returns.iloc[1])
    assert pd.isna(portfolio_returns.iloc[2])
    assert not pd.isna(portfolio_returns.iloc[0])
    assert not pd.isna(portfolio_returns.iloc[3])


# --- 9. RealizedCAGR / realized_cagr edge cases and identity ---------------


def test_realized_cagr_raises_value_error_for_a_non_positive_calendar_span() -> None:
    """A return series whose first and last dates coincide has no well-defined CAGR."""
    single_date = pd.DatetimeIndex(["2024-01-02"])
    returns = pd.Series([0.05], index=single_date)

    with pytest.raises(ValueError):
        realized_cagr(returns)


def test_realized_cagr_raises_value_error_for_a_non_positive_growth_factor() -> None:
    """A -100%-or-worse cumulative return (value wiped out) has no well-defined CAGR."""
    dates = _dates(3)
    # A single -100% return anywhere collapses the cumulative growth factor to <= 0.
    returns = pd.Series([-1.0, 0.05], index=dates[1:])

    with pytest.raises(ValueError):
        realized_cagr(returns)


def test_realized_cagr_raises_value_error_for_a_nan_return_rather_than_propagating_nan() -> None:
    """A NaN anywhere in the return series must raise, not silently yield a NaN CAGR."""
    dates = _dates(3)
    returns = pd.Series([0.05, float("nan")], index=dates[1:])

    with pytest.raises(ValueError):
        realized_cagr(returns)


def test_realized_cagr_records_the_ret_cagr_realized_convention_by_identity() -> None:
    """`RealizedCAGR.convention` is the actual `RET_CAGR_REALIZED` object, not a restatement."""
    assert RealizedCAGR.convention is conventions.RET_CAGR_REALIZED
    assert RET_CAGR_REALIZED is conventions.RET_CAGR_REALIZED


def test_realized_cagr_result_repr_names_the_value_and_marks_it_backward_looking() -> None:
    """`repr(RealizedCAGR(...))` makes the backward-looking label visible, not just documented."""
    result = RealizedCAGR(value=0.15)

    assert "backward_looking=True" in repr(result)
    assert "0.15" in repr(result)
