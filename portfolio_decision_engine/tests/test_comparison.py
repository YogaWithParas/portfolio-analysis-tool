"""Tests for BUILD_BACKLOG.md ticket 4.3 — `domain/comparison.py` (STAGE 7 COMPARE).

Covers: hand-verified turnover/trade-list arithmetic, the AC-7
signature-level structural proof (mirroring `test_analytics.py`'s own
`sharpe_ratio` precedent), and STAGE 7's own individually-tested FAILURE
CONDITIONS (universes differ, turnover out of range).
"""

from __future__ import annotations

import inspect

import numpy as np
import pandas as pd
import pytest

from portfolio_decision_engine.domain.analytics import CovarianceMatrix, ExpectedReturns
from portfolio_decision_engine.domain.comparison import (
    TradeList,
    TurnoverRangeError,
    build_trade_list,
    compare_portfolios,
)
from portfolio_decision_engine.domain.portfolio import UniverseMismatch, Weights


def _covariance_matrix_from_frame(frame: pd.DataFrame) -> CovarianceMatrix:
    values = frame.to_numpy(dtype=float)
    eigenvalues = np.linalg.eigvalsh(values)
    return CovarianceMatrix(
        frame,
        shrinkage_intensity=0.1,
        condition_number=float(np.linalg.cond(values)),
        smallest_eigenvalue=float(eigenvalues.min()),
        is_symmetric=True,
        is_psd=True,
    )


def _mu() -> ExpectedReturns:
    return ExpectedReturns({"AAPL": 0.10, "MSFT": 0.08, "GOOG": 0.12})


def _sigma() -> CovarianceMatrix:
    frame = pd.DataFrame(
        [[0.04, 0.006, 0.008], [0.006, 0.0225, 0.005], [0.008, 0.005, 0.0625]],
        index=["AAPL", "MSFT", "GOOG"],
        columns=["AAPL", "MSFT", "GOOG"],
    )
    return _covariance_matrix_from_frame(frame)


# =============================================================================
# build_trade_list / turnover -- hand-verified arithmetic
# =============================================================================


def test_build_trade_list_hand_verified_turnover_and_directions() -> None:
    """Hand check: current (0.6, 0.4, 0.0), proposed (0.4, 0.3, 0.3).

    Deltas: AAPL -0.2 (SELL), MSFT -0.1 (SELL), GOOG +0.3 (BUY).
    sum(|delta|) = 0.2 + 0.1 + 0.3 = 0.6; turnover = 0.5 * 0.6 = 0.3.
    Ordered by |delta| descending: GOOG (0.3), AAPL (0.2), MSFT (0.1).
    """
    current = Weights({"AAPL": 0.6, "MSFT": 0.4, "GOOG": 0.0})
    proposed = Weights({"AAPL": 0.4, "MSFT": 0.3, "GOOG": 0.3})

    trade_list = build_trade_list(current, proposed)

    assert trade_list.turnover == pytest.approx(0.3)
    assert [trade.ticker for trade in trade_list.trades] == ["GOOG", "AAPL", "MSFT"]

    by_ticker = {trade.ticker: trade for trade in trade_list.trades}
    assert by_ticker["AAPL"].direction == "SELL"
    assert by_ticker["AAPL"].delta_weight == pytest.approx(-0.2)
    assert by_ticker["MSFT"].direction == "SELL"
    assert by_ticker["GOOG"].direction == "BUY"
    assert by_ticker["GOOG"].delta_weight == pytest.approx(0.3)


def test_build_trade_list_reports_hold_for_an_unchanged_ticker() -> None:
    current = Weights({"AAPL": 0.5, "MSFT": 0.5})
    proposed = Weights({"AAPL": 0.5, "MSFT": 0.5})

    trade_list = build_trade_list(current, proposed)

    assert trade_list.turnover == pytest.approx(0.0)
    assert all(trade.direction == "HOLD" for trade in trade_list.trades)
    assert len(trade_list.trades) == 2


def test_build_trade_list_identical_weights_have_zero_turnover_exactly() -> None:
    weights = Weights({"AAPL": 0.3, "MSFT": 0.3, "GOOG": 0.4})

    trade_list = build_trade_list(weights, weights)

    assert trade_list.turnover == 0.0


def test_build_trade_list_full_reallocation_has_turnover_one() -> None:
    """Hand check: current all-AAPL, proposed all-MSFT -- turnover is exactly 1.0."""
    current = Weights({"AAPL": 1.0, "MSFT": 0.0})
    proposed = Weights({"AAPL": 0.0, "MSFT": 1.0})

    trade_list = build_trade_list(current, proposed)

    assert trade_list.turnover == pytest.approx(1.0)


# =============================================================================
# FAILURE CONDITION: universes differ between current and proposed
# =============================================================================


def test_build_trade_list_raises_universe_mismatch_for_differing_universes() -> None:
    current = Weights({"AAPL": 0.6, "MSFT": 0.4})
    proposed = Weights({"AAPL": 0.6, "GOOG": 0.4})

    with pytest.raises(UniverseMismatch):
        build_trade_list(current, proposed)


# =============================================================================
# FAILURE CONDITION: turnover outside [0, 1] -- defensive construction check
# =============================================================================


def test_tradelist_construction_rejects_a_turnover_above_one() -> None:
    with pytest.raises(TurnoverRangeError):
        TradeList(trades=(), turnover=1.5)


def test_tradelist_construction_rejects_a_negative_turnover() -> None:
    with pytest.raises(TurnoverRangeError):
        TradeList(trades=(), turnover=-0.1)


# =============================================================================
# AC-7 -- structural proof that compare_portfolios cannot be called with
# two different mu/Sigma pairs, mirroring test_analytics.py's own
# sharpe_ratio precedent.
# =============================================================================


def test_compare_portfolios_signature_has_exactly_one_mu_and_one_sigma_parameter() -> None:
    """AC-7, proven structurally: there is no `current_mu`/`proposed_mu` pair of parameters."""
    parameters = inspect.signature(compare_portfolios).parameters
    assert "mu" in parameters
    assert "sigma" in parameters
    assert not any(name.endswith("_mu") for name in parameters)
    assert not any(name.endswith("_sigma") for name in parameters)


def test_compare_portfolios_uses_the_identical_mu_and_sigma_for_both_sides() -> None:
    """Both sides' analytics derive from literally the same mu/Sigma objects passed once."""
    mu = _mu()
    sigma = _sigma()
    current = Weights({"AAPL": 0.6, "MSFT": 0.4, "GOOG": 0.0})
    proposed = Weights({"AAPL": 0.3, "MSFT": 0.3, "GOOG": 0.4})

    result = compare_portfolios(current, proposed, mu, sigma, risk_free_rate=0.02)

    # Hand-verified: current expected return = 0.6*0.10 + 0.4*0.08 + 0.0*0.12 = 0.092
    assert result.current_expected_return.value == pytest.approx(0.092)
    # proposed expected return = 0.3*0.10 + 0.3*0.08 + 0.4*0.12 = 0.102
    assert result.proposed_expected_return.value == pytest.approx(0.102)
    assert result.delta_expected_return == pytest.approx(0.102 - 0.092)
    assert result.trade_list.turnover == pytest.approx(0.5 * (0.3 + 0.1 + 0.4))
