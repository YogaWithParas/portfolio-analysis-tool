"""SLSQP optimizer: max-Sharpe and min-volatility, long-only, fully invested.

BUILD_BACKLOG.md ticket 3.4. TECH_SPEC.md §4 STAGE 6 OPTIMIZE. This module
builds only the **core solver mechanism** for exactly two objectives
(`Objective.MAX_SHARPE`, `Objective.MIN_VOLATILITY`), constrained by only
the two constraints TECH_SPEC.md §3.3 itself calls "implicit" and always
present regardless of any specific mandate: fully-invested (`sum(w) == 1`)
and long-only (`w >= 0`).

--- Scope: what this ticket is, and is not -------------------------------

This module deliberately does NOT build:

  - Post-solve constraint verification as its own dedicated, re-checked
    step — ticket 3.6's job. This module's own non-convergence /
    weight-sanity checks (see below) are a narrower, distinct concern:
    whether the solver itself reports a usable result, not an independent
    re-verification of that result against every constraint.
  - Deterministic contradiction detection, general infeasibility
    reporting, no-silent-relaxation — tickets 3.7a/3.7b/3.7c.
  - Transaction costs, turnover penalty (MVP B), frontier generation (A+).
  - Any pipeline stage wiring — `pipeline/` remains an untouched
    placeholder.

--- Design: reuse, never reimplement, Phase 1's analytics ----------------

Every objective function below calls the already-built, already-reviewed
`domain/analytics.py` functions (`portfolio_expected_return`,
`portfolio_volatility`, `sharpe_ratio`) on every SLSQP iteration, wrapping
each candidate raw numpy weight vector into a `Weights` object first. This
is deliberate, not incidental: TECH_SPEC.md §3.3's design note — "mu and
Sigma are computed once here and passed by reference to every downstream
stage. No stage recomputes either" — means, in practice, that there is no
second, parallel implementation of `w^T . mu` or `w^T . Sigma . w`
anywhere in this codebase for the optimizer to drift from. Constructing a
`Weights` object on every SLSQP iteration is an acceptable, deliberate
cost at this MVP's scale (small asset universes), not a performance
concern worth trading away correctness/reuse for.

--- Design: deterministic starting point (TECH_SPEC.md §6.4) -------------

TECH_SPEC.md §6.4's determinism table: "SLSQP is deterministic given a
fixed starting point; the starting point is derived from the input, not
randomised." The starting point here is equal weighting (`1/n` per
ticker, for `n` tickers in the universe) — derived directly from the
ticker universe size, never randomised, never seeded from wall-clock time
or any other non-reproducible source.

--- Design: degenerate mid-solve candidates are penalised, not fatal -----

`portfolio_volatility`/`portfolio_expected_return`/`sharpe_ratio` can
raise `PortfolioMetricError` for a degenerate candidate point (most
plausibly: SLSQP evaluates a raw weight vector during its internal line
search / finite-difference Jacobian estimation whose entries sum near
zero — every entry sits inside the `[0.0, 1.0]` box bound, but the
equality constraint `sum(w) == 1` is only enforced once SLSQP converges,
not at every intermediate evaluation, so a near-all-zero candidate is a
genuinely reachable transient point, not a hypothetical one — see
`test_optimizer.py`'s direct test of this). Each objective function below
catches `PortfolioMetricError` at exactly that point and returns
`_DEGENERATE_OBJECTIVE_PENALTY` (a large, finite value) instead of the
undefined metric, letting SLSQP's own step-size logic steer away from
that region on the next iteration. A finite penalty (not `inf`/`nan`) is
used deliberately: SLSQP's finite-difference gradient estimate at a
neighbouring point would itself become `nan`/`inf`-contaminated if the
objective ever returned a non-finite value, which could silently corrupt
the solve in a much harder-to-diagnose way than a large-but-finite
penalty steering the search elsewhere. This narrowly targets the one
already-understood degenerate-candidate failure mode `PortfolioMetricError`
describes; it does not swallow any other exception type, so a genuine bug
elsewhere in the objective still raises and fails the solve loudly.

--- Design: never silently accept a non-converged solution ---------------

If `scipy.optimize.minimize`'s result reports `.success is False`,
`optimize_portfolio` raises `OptimizerNonConvergenceError` rather than
returning the (possibly nonsensical) `.x` anyway. This is this ticket's
own responsibility, distinct from ticket 3.6's dedicated post-solve
*constraint* re-verification: this check is specifically about the
solver's own reported convergence status, not a re-check of the
constraints themselves. Two further, narrow checks (still this ticket's
own job, not 3.6's) guard against a solver that reports `.success is
True` but still returns an unusable result, per STAGE 6's own FAILURE
CONDITION wording ("weights do not sum to 1 within tolerance ... any
weight non-finite"):

  - Any non-finite entry in the returned raw weight vector is treated as
    a non-convergence-equivalent failure and raises
    `OptimizerNonConvergenceError` — a `.success is True` result carrying
    a NaN/inf weight would still be a solver malfunction this module must
    not silently accept.
  - `sum(w)` is enforced only up to SLSQP's own numerical tolerance on its
    equality constraint, not exactly. See the next section for how this
    is resolved.

--- Design: bounded renormalization, not silent renormalization ----------

SLSQP's equality constraint `sum(w) == 1` is satisfied by the returned
`.x` only up to the solver's own numerical tolerance (typically on the
order of its `ftol`), never exactly in floating point. This module
applies a small, explicitly-bounded renormalization (`raw_weights /
raw_weights.sum()`) before constructing the returned `Weights`, rather
than exposing the raw, off-by-epsilon solver output directly. This is
deliberately different from the silent-renormalization defects
`research/V1_AUDIT.md` records elsewhere in this codebase's history
(CLAUDE.md's standing rule against silently dropping/substituting/
reweighting an asset):

  1. It is *bounded*: `_MAX_TOLERATED_WEIGHT_SUM_CORRECTION` (1e-6) caps
     how large a `|sum(w) - 1.0|` deviation this function is willing to
     absorb. A deviation larger than that is not "SLSQP's own numerical
     tolerance around its own declared equality constraint" — it is
     treated as a genuine solver problem and raises
     `OptimizerNonConvergenceError`, never silently forced to sum to 1
     regardless of how far off it started.
  2. It only ever adjusts a result the solver itself already reported as
     `.success is True` against the *exact same* equality constraint
     (`sum(w) == 1`) it was asked to satisfy — it never invents a target
     the solver was not already trying to hit, and never rescales a
     result the solver reported as failed.
  3. It is a *uniform* scalar rescaling of every weight by the same
     factor (`1 / sum(w)`) — not a reweighting that changes the *relative*
     proportions between tickers (which is what V1_AUDIT.md's silent
     "drop an asset, keep the rest, and pretend nothing changed" defect
     did) — it corrects only the solver's own arithmetic slack around its
     own equality constraint, not the asset allocation itself.

--- `SolveDiagnostics`: a subset of STAGE 6's eventual OUTPUT shape -------

STAGE 6's own OUTPUT row lists `SolveDiagnostics (exit status, iterations,
binding constraints, verification residuals)`. This module's
`SolveDiagnostics` carries `converged`, `iterations`, `message` and
`objective_value` now — the subset genuinely produced by *this* ticket's
narrower scope. `binding constraints` and `verification residuals` belong
to ticket 3.6's own post-solve verification (not yet built) and are
deliberately not invented here as placeholder fields; a small,
already-real, already-tested dataclass now is cleaner than either
inventing speculative fields or a second, competing type in ticket 3.6.
`.objective_value` is exactly `result.fun` — the raw scalar SLSQP itself
minimised (volatility for `MIN_VOLATILITY`; the *negative* Sharpe ratio
for `MAX_SHARPE`, per this module's docstring above) — not a
re-derivation, so it cannot drift from what the solver actually optimised.

=============================================================================
BUILD_BACKLOG.md ticket 3.5 addendum — an optional `mandate` parameter
=============================================================================

Everything above this point describes ticket 3.4 exactly as originally
built and reviewed, and remains unmodified: same objectives, same
non-convergence handling, same renormalization, same `SolveDiagnostics`
shape. Ticket 3.4's own docstring originally said `optimize_portfolio`
"deliberately does **not** take a `MandateSpec`" — that is ticket 3.5's
own job, and this addendum is exactly that: a single, additive, optional
`mandate: MandateSpec | None = None` parameter on `optimize_portfolio`.

--- Design: default-preserving extension -----------------------------------

`mandate` defaults to `None`. When `None` (the default, and every ticket
3.4 test's own call site, which passes no `mandate` argument at all),
`optimize_portfolio`'s behavior is byte-for-byte identical to ticket 3.4's
original implementation: `bounds = [(0.0, 1.0)] * n`, exactly as before.
No other logic path in this function changes for that case — none of the
objective functions, non-convergence handling, or renormalization logic
is touched.

When a real `MandateSpec` is supplied, `domain/mandate.py`'s
`merged_position_bounds(mandate, tickers)` (ticket 3.5) computes one
merged `(lower, upper)` bound per ticker from that mandate's own rules,
and `bounds` is built from that merged mapping (in `tickers` order,
matching `scipy.optimize.minimize`'s own positional `bounds=` contract)
instead of the hardcoded `(0.0, 1.0)` box. This is the only behavioral
difference the new parameter introduces. `merged_position_bounds` reads
bounds exclusively from `MandateRule.bound_contribution` (ticket 3.1) —
see `domain/mandate.py`'s own docstring for why no second, parallel bounds
representation exists.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

import numpy as np
from scipy.optimize import minimize

from portfolio_decision_engine.domain.analytics import (
    CovarianceMatrix,
    ExpectedReturns,
    PortfolioMetricError,
    portfolio_expected_return,
    portfolio_volatility,
    sharpe_ratio,
)
from portfolio_decision_engine.domain.mandate import MandateSpec, merged_position_bounds
from portfolio_decision_engine.domain.portfolio import UniverseMismatch, Weights

# See this module's "Design: degenerate mid-solve candidates are penalised,
# not fatal" docstring section above. Large and finite, never inf/nan.
_DEGENERATE_OBJECTIVE_PENALTY = 1e10

# See this module's "Design: bounded renormalization, not silent
# renormalization" docstring section above. The maximum |sum(w) - 1.0|
# this function is willing to silently absorb as SLSQP's own numerical
# slack around its own declared equality constraint, before treating the
# deviation as a genuine solver problem instead.
_MAX_TOLERATED_WEIGHT_SUM_CORRECTION = 1e-6


class Objective(Enum):
    """The two objectives this ticket's optimizer supports — TECH_SPEC.md §4 STAGE 6 INPUT.

    A closed, finite grammar (an `enum.Enum`, not a validated string),
    mirroring `domain/mandate.py`'s `RuleType` / `domain/quality.py`'s
    `CheckStatus` precedent for "a named, typed value rather than a magic
    literal sprinkled through calling code."
    """

    MAX_SHARPE = "max_sharpe"
    MIN_VOLATILITY = "min_volatility"


class OptimizerNonConvergenceError(ValueError):
    """Raised when SLSQP does not converge, or reports success but returns an unusable result.

    Covers three cases, all treated identically (a solution this function
    refuses to trust):

      1. `scipy.optimize.minimize`'s own `.success is False`.
      2. `.success is True` but the returned raw weight vector contains a
         non-finite entry.
      3. `.success is True` but `|sum(w) - 1.0|` exceeds
         `_MAX_TOLERATED_WEIGHT_SUM_CORRECTION`.

    See this module's docstring, "Design: never silently accept a
    non-converged solution", for the full reasoning. Deliberately not one
    of TECH_SPEC.md §9's five named domain exceptions (`DataQualityFailure`,
    `InsufficientHistory`, `MandateInfeasible`, `ConventionMismatch`,
    `UniverseMismatch`) — none of those describe a solver's own reported
    convergence failure; `MandateInfeasible` in particular belongs to a
    later ticket's (3.7b) general infeasibility reporting over a real
    `MandateSpec`-derived constraint set, not this ticket's fixed,
    always-feasible-for-n>=1 long-only/fully-invested region.
    """


@dataclass(frozen=True)
class SolveDiagnostics:
    """A subset of STAGE 6's eventual `SolveDiagnostics` OUTPUT — see this module's docstring.

    - `converged`: `scipy.optimize.minimize`'s own `.success`.
    - `iterations`: `scipy.optimize.minimize`'s own `.nit`.
    - `message`: `scipy.optimize.minimize`'s own `.message`, as `str`.
    - `objective_value`: the raw scalar SLSQP minimised at the solution —
      `.fun` — i.e. volatility for `MIN_VOLATILITY`, or the *negative*
      Sharpe ratio for `MAX_SHARPE`. Not re-derived independently.
    """

    converged: bool
    iterations: int
    message: str
    objective_value: float

    def __repr__(self) -> str:
        return (
            f"SolveDiagnostics(converged={self.converged!r}, "
            f"iterations={self.iterations!r}, message={self.message!r}, "
            f"objective_value={self.objective_value!r})"
        )


@dataclass(frozen=True)
class OptimizationResult:
    """The optimizer's own output: ticker-labelled weights plus this ticket's `SolveDiagnostics`.

    `.weights` is the `ProposedPortfolio` STAGE 6's OUTPUT row names
    (ticker-labelled weights, per `domain/portfolio.py`'s `Weights`).
    """

    weights: Weights
    diagnostics: SolveDiagnostics


def _weights_from_array(tickers: tuple[str, ...], raw_weights: np.ndarray) -> Weights:
    """Wrap one SLSQP candidate raw numpy weight vector into a ticker-labelled `Weights`.

    Called on every SLSQP iteration by the objective functions below — see
    this module's docstring, "Design: reuse, never reimplement, Phase 1's
    analytics", for why this is deliberate rather than reimplementing
    `w^T . mu` / `w^T . Sigma . w` directly with numpy here instead.
    """
    return Weights.for_universe(
        tickers, dict(zip(tickers, (float(w) for w in raw_weights), strict=True))
    )


def _min_volatility_objective(
    raw_weights: np.ndarray, tickers: tuple[str, ...], sigma: CovarianceMatrix
) -> float:
    """SLSQP's `MIN_VOLATILITY` objective: `portfolio_volatility(weights, sigma).value`.

    Minimizes volatility directly (not variance) — mathematically
    equivalent for the optimum's *location*, and keeps this function
    calling the one already-reviewed volatility formula rather than
    reimplementing variance computation to save a `sqrt`.
    """
    weights = _weights_from_array(tickers, raw_weights)
    try:
        volatility = portfolio_volatility(weights, sigma)
    except PortfolioMetricError:
        # See this module's docstring, "Design: degenerate mid-solve
        # candidates are penalised, not fatal".
        return _DEGENERATE_OBJECTIVE_PENALTY
    return volatility.value


def _negative_sharpe_objective(
    raw_weights: np.ndarray,
    tickers: tuple[str, ...],
    mu: ExpectedReturns,
    sigma: CovarianceMatrix,
    risk_free_rate: float,
) -> float:
    """SLSQP's `MAX_SHARPE` objective: the *negative* Sharpe ratio (SLSQP minimizes).

    `-sharpe_ratio(portfolio_expected_return(weights, mu),
    portfolio_volatility(weights, sigma), risk_free_rate).value` —
    maximizing Sharpe means minimizing its negation.
    """
    weights = _weights_from_array(tickers, raw_weights)
    try:
        expected_return = portfolio_expected_return(weights, mu)
        volatility = portfolio_volatility(weights, sigma)
        sharpe = sharpe_ratio(expected_return, volatility, risk_free_rate)
    except PortfolioMetricError:
        # See this module's docstring, "Design: degenerate mid-solve
        # candidates are penalised, not fatal".
        return _DEGENERATE_OBJECTIVE_PENALTY
    return -sharpe.value


def optimize_portfolio(
    mu: ExpectedReturns,
    sigma: CovarianceMatrix,
    objective: Objective,
    risk_free_rate: float,
    universe: tuple[str, ...],
    mandate: MandateSpec | None = None,
) -> OptimizationResult:
    """Solve for fully-invested weights maximizing Sharpe or minimizing volatility.

    `universe` must match `mu.tickers` and `sigma.tickers` exactly (both
    of which are already sorted, per `ExpectedReturns`/`CovarianceMatrix`'s
    own ticker-labelled discipline) — a mismatch raises `UniverseMismatch`,
    mirroring TECH_SPEC.md §4 STAGE 4's "weight labels do not match
    mu/Sigma labels exactly" discipline, applied here at optimizer input
    time. This is a plain input-validation check, not ticket 3.6's later,
    dedicated post-solve constraint re-verification.

    Deliberately does **not** take `current weights` (STAGE 6's own INPUT
    row) — this ticket's narrower scope has no turnover penalty (MVP B)
    to compute a starting-point/anchor from, so it is omitted here.

    `mandate`: optional, defaults to `None` — see this module's docstring,
    "BUILD_BACKLOG.md ticket 3.5 addendum", for the full design note. When
    `None`, every ticker's bound is the implicit long-only box `(0.0,
    1.0)`, exactly as ticket 3.4 originally built this function. When a
    `MandateSpec` is supplied, `domain/mandate.py`'s
    `merged_position_bounds` (ticket 3.5) computes the real per-ticker
    bound from that mandate's own rules instead.

    Constraints: one equality constraint `sum(w) == 1` (the dict-based
    `{'type': 'eq', 'fun': ...}` SLSQP form), and a per-ticker `bounds=`
    list — `(0.0, 1.0)` for every ticker when `mandate is None`, or the
    mandate's own merged bounds otherwise. Starting point: equal weighting
    (`1/n`) — see this module's docstring, "Design: deterministic starting
    point".

    Raises `OptimizerNonConvergenceError` if SLSQP does not converge, or
    reports success but returns a non-finite weight or a weight vector
    whose sum deviates from 1.0 by more than
    `_MAX_TOLERATED_WEIGHT_SUM_CORRECTION` — see this module's docstring,
    "Design: never silently accept a non-converged solution". Raises
    `domain/mandate.py`'s `InvertedPositionBoundError` if `mandate` is
    supplied and its rules merge to an inverted per-ticker bound — see
    `merged_position_bounds`'s own docstring.

    Otherwise returns an `OptimizationResult` whose `.weights` have been
    uniformly, boundedly renormalized to sum to exactly 1.0 — see this
    module's docstring, "Design: bounded renormalization, not silent
    renormalization".
    """
    tickers = tuple(sorted(universe))
    if tickers != mu.tickers:
        raise UniverseMismatch(
            "optimize_portfolio: universe does not match mu.tickers exactly "
            f"(universe={tickers!r}, mu.tickers={mu.tickers!r})"
        )
    if tickers != sigma.tickers:
        raise UniverseMismatch(
            "optimize_portfolio: universe does not match sigma.tickers exactly "
            f"(universe={tickers!r}, sigma.tickers={sigma.tickers!r})"
        )

    n = len(tickers)
    if n == 0:
        raise ValueError("optimize_portfolio requires at least one ticker in universe")

    # Deterministic starting point, derived from the input (n), never
    # randomised — TECH_SPEC.md §6.4.
    x0 = np.full(n, 1.0 / n, dtype=float)
    if mandate is None:
        bounds = [(0.0, 1.0)] * n
    else:
        merged_bounds = merged_position_bounds(mandate, tickers)
        bounds = [merged_bounds[ticker] for ticker in tickers]
    constraints = ({"type": "eq", "fun": lambda w: float(np.sum(w) - 1.0)},)

    if objective is Objective.MIN_VOLATILITY:

        def objective_fn(raw_weights: np.ndarray) -> float:
            return _min_volatility_objective(raw_weights, tickers, sigma)

    elif objective is Objective.MAX_SHARPE:

        def objective_fn(raw_weights: np.ndarray) -> float:
            return _negative_sharpe_objective(raw_weights, tickers, mu, sigma, risk_free_rate)

    else:  # pragma: no cover — Objective is a closed, two-member Enum.
        raise ValueError(f"unsupported objective: {objective!r}")

    result = minimize(
        objective_fn,
        x0,
        method="SLSQP",
        bounds=bounds,
        constraints=constraints,
    )

    if not result.success:
        raise OptimizerNonConvergenceError(
            f"SLSQP did not converge for objective={objective!r}: "
            f"message={result.message!r}, status={result.status!r}, nit={result.nit!r}"
        )

    raw_weights = np.asarray(result.x, dtype=float)
    if not np.all(np.isfinite(raw_weights)):
        raise OptimizerNonConvergenceError(
            f"SLSQP reported success but returned a non-finite weight vector "
            f"({raw_weights!r}) for objective={objective!r} -- treated as a genuine "
            "solver failure despite the reported convergence status"
        )

    raw_sum = float(raw_weights.sum())
    sum_deviation = abs(raw_sum - 1.0)
    if sum_deviation > _MAX_TOLERATED_WEIGHT_SUM_CORRECTION:
        raise OptimizerNonConvergenceError(
            f"SLSQP reported success but its equality constraint (sum(w) == 1) is "
            f"violated by {sum_deviation!r} for objective={objective!r}, exceeding "
            f"the {_MAX_TOLERATED_WEIGHT_SUM_CORRECTION!r} correction this function "
            "silently absorbs -- treated as a genuine solver problem, not a "
            "normalization opportunity"
        )

    normalized_weights = raw_weights / raw_sum if raw_sum != 1.0 else raw_weights
    weights = Weights.for_universe(
        tickers, dict(zip(tickers, (float(w) for w in normalized_weights), strict=True))
    )

    diagnostics = SolveDiagnostics(
        converged=bool(result.success),
        iterations=int(result.nit),
        message=str(result.message),
        objective_value=float(result.fun),
    )
    return OptimizationResult(weights=weights, diagnostics=diagnostics)
