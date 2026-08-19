"""The conventions register — TECH_SPEC.md §2, MVP_SPEC.md §7.2.

"Every convention is defined once, in one module, and referenced by
identity everywhere. A convention mismatch across two call sites was
V1's most visible defect — the portfolio marker was displaced by 78%
of the plotted y-range because two modules disagreed about what
'return' meant." (TECH_SPEC.md §2)

This module is that one place. Every convention in the TECH_SPEC.md §2
table is defined here exactly once as a named, importable ``Convention``
instance carrying its own ``id``. Downstream code (domain/analytics.py,
domain/optimizer.py, domain/comparison.py, ...) must import these
objects and reference them by identity rather than re-deriving or
re-stating a convention's definition, and in particular must never
hardcode the annualisation factor as a bare numeric literal — it must
come from ``TRADING_DAYS.value``. See
``portfolio_decision_engine/tests/test_conventions.py`` for the
standing AST-based check that enforces the latter.

Adding a new convention: define it once here as a new module-level
``Convention`` instance, give it an ``id`` matching how it will be
referred to elsewhere, and export it. Do not define a convention's
definition string, numeric value, or applicability inline at a call
site — that duplication is exactly the defect class this module exists
to close off structurally.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Convention:
    """A single named, referenceable entry in the conventions register.

    ``id`` is the identity every other module must reference — never a
    convention's ``definition`` string or a re-derived literal. ``value``
    carries the convention's genuinely usable numeric payload where one
    exists (e.g. ``TRADING_DAYS.value == 252``); it is ``None`` for
    conventions that are formulas or basis descriptions rather than a
    single number.
    """

    id: str
    name: str
    definition: str
    where_used: str
    value: int | float | None = None


# --- TECH_SPEC.md §2 register, in table order ---------------------------

RET_ARITH_ANN = Convention(
    id="RET_ARITH_ANN",
    name="Expected return",
    definition="mean(daily simple returns) x 252",
    where_used=(
        "The only convention permitted on the risk/return plane, and the "
        "optimizer's objective."
    ),
)

RET_CAGR_REALIZED = Convention(
    id="RET_CAGR_REALIZED",
    name="Realized CAGR",
    definition=(
        "Compounded daily-rebalanced portfolio return series, annualised "
        "by calendar span"
    ),
    where_used="Backward-looking analytics table only. Never plotted on the plane.",
)

VOL_ANN = Convention(
    id="VOL_ANN",
    name="Volatility",
    definition="sqrt(w^T . Sigma . w), Sigma annualised x 252",
    where_used="Everywhere",
)

COV_LW_ANN = Convention(
    id="COV_LW_ANN",
    name="Covariance",
    definition="Ledoit-Wolf shrunk sample covariance of daily simple returns x 252",
    where_used="Everywhere",
)

SHARPE = Convention(
    id="SHARPE",
    name="Sharpe ratio",
    definition="(RET_ARITH_ANN - rf) / VOL_ANN",
    where_used="Everywhere; numerator and denominator must share a basis.",
)

TURNOVER_ONE_WAY = Convention(
    id="TURNOVER_ONE_WAY",
    name="Turnover",
    definition="1/2 * sum(|w_new - w_old|)",
    where_used="Everywhere; convention printed beside the number.",
)

TRADING_DAYS = Convention(
    id="TRADING_DAYS",
    name="Annualisation factor",
    definition="252",
    where_used="Config value, not a literal.",
    value=252,
)

PRICE_ADJ = Convention(
    id="PRICE_ADJ",
    name="Price basis",
    definition="Split- and dividend-adjusted close",
    where_used="Recorded in provenance.",
)

# --- Full register, for enumeration (e.g. provenance recording) ---------

REGISTER: tuple[Convention, ...] = (
    RET_ARITH_ANN,
    RET_CAGR_REALIZED,
    VOL_ANN,
    COV_LW_ANN,
    SHARPE,
    TURNOVER_ONE_WAY,
    TRADING_DAYS,
    PRICE_ADJ,
)
