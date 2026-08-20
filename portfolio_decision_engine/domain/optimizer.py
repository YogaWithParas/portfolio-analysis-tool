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

=============================================================================
BUILD_BACKLOG.md ticket 3.6 addendum — post-solve constraint verification
=============================================================================

Everything above this point (tickets 3.4 and 3.5) is unmodified by this
addendum. Ticket 3.5 wires a `MandateSpec`'s bounds into the solve itself,
via `bounds=` handed to `scipy.optimize.minimize` — but nothing before this
addendum re-checks, after the solve completes, that the returned weights
genuinely satisfy that same `MandateSpec`'s rules using the actual
rule-evaluation logic. Ticket 3.4's own non-convergence checks (`.success`,
non-finite weights, `sum(w)` deviation — all unmodified above) are a check
on whether SLSQP itself produced a usable *number*; they are not a
re-verification of the solution against the mandate rules it was supposed
to satisfy. This addendum is exactly that re-check — TECH_SPEC.md §4
STAGE 6's own PROCESS row: "verify the solution against its own
constraints after solving."

--- Design: reuse ticket 3.3's own evaluate_mandate, never reimplement ----

`verify_solution` below calls `domain/mandate.py`'s `evaluate_mandate`
(ticket 3.3, unmodified) — the identical evaluation logic `CHECK_MANDATE`
itself will use — rather than re-deriving PASS/BREACH from `MandateRule`
fields independently. This is TECH_SPEC.md §3.3's "one definition ...
cannot drift apart" property, reinforced one level further than ticket
3.5's own bounds-construction proof: the same `MandateRule.evaluate` that
will later drive `CHECK_MANDATE`'s own compliance report is now also what
`OPTIMIZE` uses to verify its own output.

--- Design: constraint_tolerance separates solver noise from genuine breach

`MandateRule.evaluate` (ticket 3.1, unmodified) uses strict `>`/`<`
comparisons with no tolerance parameter, by design — `CHECK_MANDATE`'s own
compliance evaluation of a human-supplied portfolio must stay exact. But
SLSQP's own solved weights carry small floating-point imprecision even
when they genuinely satisfy their box bounds (e.g. a weight of
`0.250000001` for a `0.25` cap is solver noise, not a real mandate
violation). `verify_solution` does not touch `MandateRule.evaluate` or
`RuleEvaluation` to add a tolerance parameter to them — instead it reads
`ComplianceReport`'s already-reported `measured_value`/`limit` numbers per
breached rule (ticket 3.3's own output, unmodified) and computes its own
tolerance-aware verdict on top: `excess = abs(measured - limit)` for every
ticker `evaluate_mandate` already named as `affected_tickers` on a
`RuleStatus.BREACH` evaluation. `abs(measured - limit)` is exactly the
magnitude of the boundary crossing regardless of which side (upper or
lower bound) was breached, since `evaluate_mandate` already determined
*that* a breach occurred — `verify_solution` only decides whether that
already-detected breach is large enough to matter. `excess` at or below
`constraint_tolerance` (default `1e-6`, mirroring ticket 3.4's own
`_MAX_TOLERATED_WEIGHT_SUM_CORRECTION` precedent for "how much solver
numerical slack is acceptable") is solver noise, treated as compliant for
this purpose; `excess` strictly greater than `constraint_tolerance` is a
genuine violation and raises `PostSolveConstraintViolationError`.

--- Design: wired inside optimize_portfolio, before it returns -----------

AC-6's own wording — "a solution violating its own constraints raises
**rather than returning**" — means this check happens *inside*
`optimize_portfolio` itself, immediately before it returns, whenever a
`mandate` was supplied (mirroring ticket 3.4's own "never silently accept
a non-converged solution" precedent, applied one level higher: checking
the mandate's actual rules rather than just the solver's raw numerics).
When `mandate is None`, `verify_solution` is never called — there is
nothing to verify — leaving ticket 3.4's original `mandate=None` behavior
byte-for-byte unchanged, exactly as ticket 3.5's own addendum already
preserved it.

=============================================================================
BUILD_BACKLOG.md ticket 3.7b addendum — general infeasibility reporting
=============================================================================

Everything above this point (tickets 3.4, 3.5, 3.6) is unmodified by this
addendum: the same objectives, non-convergence checks (`.success`,
non-finite weights, `sum(w)` deviation), renormalization, and
`verify_solution` post-solve check remain exactly as previously built and
reviewed, reached in exactly the same order for exactly the same inputs.
This addendum only adds two new, additive checks around them — one before
`scipy.optimize.minimize` is ever called, one immediately after it returns
— both guarded by `mandate is not None` and both raising the new
`MandateInfeasible` exception, never altering any existing branch's own
condition or message.

MVP_SPEC.md AC-8, second sentence (this ticket's own scope — the first
sentence is ticket 3.7a's, already built): "Any other solver infeasibility
is reported as `MANDATE INFEASIBLE — NO COMPLIANT PORTFOLIO FOUND` with
the active rules listed. No mandate rule is ever silently relaxed or
discarded."

--- Design: two distinct raise sites, one exception type -------------------

Both new checks raise `MandateInfeasible` (TECH_SPEC.md §9's canonical
domain-exception name — the first ticket to actually define it; see its
own docstring immediately above it in this module). They are deliberately
the *same* exception type, carrying two different message shapes, rather
than two different exception types:

  1. **Pre-solve, deterministic contradiction found.** Before `minimize`
     is called at all, `optimize_portfolio` runs `domain/mandate.py`'s
     `scan_for_contradictions` (ticket 3.7a, unmodified) over
     `mandate`/`tickers`. If it returns any `ContradictionFinding`s,
     `MandateInfeasible` is raised immediately, built from those
     findings' own descriptions and rule ids — `scipy.optimize.minimize`
     is never called in this case (proven directly by
     `test_optimizer.py`'s `assert_not_called()`-style test). This is the
     more spec-faithful reading of TECH_SPEC.md §6.1(a)'s own callout that
     this class of infeasibility "is decidable without solving" — running
     SLSQP against a self-contradictory bound set would be a wasted call
     against an undefined problem, not a genuine solve attempt. The
     message in this case does **not** contain the literal `MANDATE
     INFEASIBLE — NO COMPLIANT PORTFOLIO FOUND` text: that literal text is
     reserved for case 2 below, where the cause is genuinely unknown; here
     the cause is known and named, which is a materially different, more
     informative claim (this is proven directly, not merely described —
     see `test_optimizer.py`'s own test asserting the pre-emption message
     omits the generic literal and instead carries the scan's own rule
     ids).
  2. **Post-solve, no deterministic contradiction, solver reports
     infeasible anyway.** This is this ticket's own specific, narrower
     job (BUILD_BACKLOG.md's own row: "where the solver reports infeasible
     and no deterministic contradiction was found"). Reached only when the
     pre-solve scan above already found nothing (or case 1 above would
     already have raised and this code would never run) and SLSQP's own
     result reports `.success is False` with `.status == 4` — see "Design:
     detecting infeasibility specifically" below for why `4` is the
     detection signal used. The message contains the exact literal text
     `MANDATE INFEASIBLE — NO COMPLIANT PORTFOLIO FOUND`, followed by
     every rule in `mandate.rules` (id, type, limit, applies_to) via the
     module-level `_format_active_rules` helper — impartially, in
     `mandate.rules`'s own order, with no ranking, filtering, or "likely
     cause" reasoning of any kind. This is this ticket's own direct,
     code-level proof of AC-8's "do not claim a minimal conflicting
     subset": `_format_active_rules` has no branch, sort-by-relevance, or
     early-exit that could ever produce anything other than the full rule
     list.

--- Design: detecting infeasibility specifically -----------------------

SLSQP's own result carries a `.status` integer alongside `.success` and
`.message`. This is not this codebase's own invention — it directly
reflects the exit-mode codes of the underlying Fortran SLSQP
implementation `scipy.optimize.minimize(method="SLSQP")` wraps, which
`scipy` has exposed unchanged for a long time (mode `0`: success; `1`:
"Function evaluation required"; `4`: "Inequality constraints
incompatible"; `9`: "Iteration limit reached"; etc — see
`scipy.optimize.minimize`'s own SLSQP documentation for the full table).
Mode `4` is SLSQP's own documented signal for exactly this situation: the
solver's inequality constraints (here, the per-ticker box bounds derived
from `mandate`) cannot be simultaneously satisfied — i.e. genuine
infeasibility, not merely "ran out of iterations" (`9`) or some other
non-convergence cause unrelated to feasibility. This module therefore uses
`result.status == 4` directly as the infeasibility-specific signal, rather
than the more conservative fallback of treating *any* non-convergence as a
feasibility question once a `mandate` is present — that fallback was
considered and rejected here specifically because it would make
`MandateInfeasible` swallow every non-convergence case indiscriminately
whenever a mandate happens to be present (e.g. a genuine iteration-limit
non-convergence that has nothing to do with feasibility), which the
Backward-compatibility requirement below explicitly forbids. `getattr(
result, "status", None)` (not a bare `result.status`) is used defensively
so a future/alternate solver result object lacking `.status` entirely
falls through to the original, unmodified `OptimizerNonConvergenceError`
check rather than raising an `AttributeError`.

--- Design: backward compatibility — nothing existing is disturbed --------

Both new checks are additive code inserted immediately *before* an
existing, completely unmodified line (`result = minimize(...)` for check
1; `if not result.success:` for check 2) — neither existing line, nor
anything inside the block that line introduces, is edited. Three
consequences, each directly tested in `test_optimizer.py`:

  1. `optimize_portfolio(mandate=None)` is completely unaffected: both new
     checks are guarded by `mandate is not None` and never evaluate their
     bodies otherwise — there is nothing to be infeasible about without a
     mandate.
  2. A `mandate`-constrained solve that genuinely converges is completely
     unaffected: check 1 only fires when `scan_for_contradictions` returns
     a non-empty result (a well-formed mandate returns `()`, per that
     function's own docstring), and check 2 only fires inside `if not
     result.success` territory that a converged solve never enters.
  3. `OptimizerNonConvergenceError` remains the correct, reachable
     exception for a non-convergence that is genuinely not a feasibility
     issue (`result.status != 4`), even when a mandate is present — check
     2's own condition requires `result.status == 4` specifically; any
     other status value falls through unchanged to the original
     `OptimizerNonConvergenceError` raise immediately below it.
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
from portfolio_decision_engine.domain.mandate import (
    MandateSpec,
    RuleStatus,
    evaluate_mandate,
    merged_position_bounds,
    scan_for_contradictions,
)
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

# See this module's "BUILD_BACKLOG.md ticket 3.6 addendum" docstring
# section above, "Design: constraint_tolerance separates solver noise from
# genuine breach". The default maximum |measured - limit| excess
# `verify_solution` is willing to treat as SLSQP's own floating-point
# imprecision around a bound it genuinely satisfies, rather than a real
# mandate violation.
_POST_SOLVE_CONSTRAINT_TOLERANCE = 1e-6

# See this module's docstring, "BUILD_BACKLOG.md ticket 3.7b addendum",
# "Design: detecting infeasibility specifically". SLSQP's own documented
# exit-mode code for "Inequality constraints incompatible" -- the
# underlying Fortran SLSQP implementation's own signal for genuine
# infeasibility, distinct from other non-convergence causes (e.g. mode 9,
# "Iteration limit reached").
_SLSQP_INEQUALITY_CONSTRAINTS_INCOMPATIBLE_STATUS = 4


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


class PostSolveConstraintViolationError(ValueError):
    """Raised when `verify_solution` finds a genuine mandate breach beyond `constraint_tolerance`.

    See this module's docstring, "BUILD_BACKLOG.md ticket 3.6 addendum",
    for the full design reasoning. Distinct from
    `OptimizerNonConvergenceError`: that exception describes SLSQP's own
    reported numerics being unusable; this one describes a solution SLSQP
    reported as usable (converged, finite, sum-to-one) that nonetheless
    fails to satisfy the actual `MandateSpec` rules it was constrained
    against, once solver floating-point noise is accounted for. Also
    deliberately not one of TECH_SPEC.md §9's five named domain exceptions,
    for the same reasoning `OptimizerNonConvergenceError` documents above
    — `MandateInfeasible` belongs to ticket 3.7b's later, general
    solver-infeasibility reporting, not this narrower post-solve re-check
    of a solution the solver already reported as successful.

    The message names every genuinely-violated `(rule_id, ticker)` pair
    together with its `measured` value, the rule's `limit`, and the
    `excess` beyond `constraint_tolerance` — mirroring `RuleEvaluation`'s
    own `affected_tickers`/`measured_value` shape, so the error names
    specifics rather than merely "something's wrong".
    """


class MandateInfeasible(ValueError):
    """No compliant portfolio exists for a `MandateSpec` — TECH_SPEC.md §9's canonical name.

    BUILD_BACKLOG.md ticket 3.7b / MVP_SPEC.md AC-8's second sentence. See
    this module's docstring, "BUILD_BACKLOG.md ticket 3.7b addendum", for
    the full design reasoning. Raised from exactly two sites inside
    `optimize_portfolio`, both only when `mandate is not None`:

      1. **Pre-solve, deterministic contradiction found** (before
         `scipy.optimize.minimize` is ever called) — the message is built
         from `domain/mandate.py`'s `scan_for_contradictions` (ticket
         3.7a, unmodified) own findings: their `contradiction_class` and
         `description`, naming the specific contradicting rule ids. Does
         **not** contain the literal `MANDATE INFEASIBLE — NO COMPLIANT
         PORTFOLIO FOUND` text — that text specifically signals case 2,
         where the cause is unknown; here it is known and named.
      2. **Post-solve, no deterministic contradiction, solver reports
         infeasible anyway** (SLSQP's own `.status == 4`, "Inequality
         constraints incompatible") — the message contains the exact
         literal text `MANDATE INFEASIBLE — NO COMPLIANT PORTFOLIO
         FOUND`, followed by every rule in `mandate.rules` (id, type,
         limit, applies_to), listed impartially via `_format_active_rules`
         — never a claimed minimal conflicting subset (TECH_SPEC.md
         §6.1(b)).

    Distinct from `OptimizerNonConvergenceError`: an SLSQP non-convergence
    whose `.status` is anything other than `4`, or that occurs when
    `mandate is None`, still raises `OptimizerNonConvergenceError` exactly
    as ticket 3.4 originally built it — this exception does not replace
    that one for every non-convergence case, only the feasibility-specific
    one.
    """


def _format_active_rules(mandate: MandateSpec) -> str:
    """Every rule in `mandate.rules`, impartially, in `mandate.rules`'s own order.

    Used only by `MandateInfeasible`'s case-2 (post-solve, no known cause)
    raise site below. This is this ticket's own direct, code-level proof of
    AC-8's "do not claim a minimal conflicting subset": this function
    contains no filtering, ranking, sorting-by-relevance, or early-exit of
    any kind — it iterates `mandate.rules` exactly once, in the order the
    `MandateSpec` itself lists them, and names every one.
    """
    return "; ".join(
        f"id={rule.id!r} type={rule.type.value!r} limit={rule.limit!r} "
        f"applies_to={rule.applies_to!r}"
        for rule in mandate.rules
    )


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


def verify_solution(
    weights: Weights,
    mandate: MandateSpec,
    constraint_tolerance: float = _POST_SOLVE_CONSTRAINT_TOLERANCE,
) -> None:
    """Re-verify `weights` against `mandate`'s own rules — TECH_SPEC.md §4 STAGE 6's PROCESS.

    "verify the solution against its own constraints after solving." See
    this module's docstring, "BUILD_BACKLOG.md ticket 3.6 addendum", for
    the full design reasoning.

    Calls `domain/mandate.py`'s `evaluate_mandate(mandate, weights)`
    (ticket 3.3, unmodified) — the identical evaluation logic
    `CHECK_MANDATE` itself uses — never a second, independent
    reimplementation of rule evaluation. For every `RuleEvaluation` in the
    resulting `ComplianceReport` whose `status` is `RuleStatus.BREACH`,
    and for every ticker that evaluation names in `affected_tickers`,
    computes `excess = abs(measured_value[ticker] - limit)` directly from
    that `RuleEvaluation`'s own already-reported numbers (`abs` is exact
    here regardless of whether the breach is an upper- or lower-bound
    crossing, since `evaluate_mandate` already determined that a crossing
    occurred — this function only decides whether it is large enough to
    matter).

    A ticker whose `excess` is `<= constraint_tolerance` is treated as
    solver floating-point noise around a bound it genuinely satisfies, not
    a real violation. A ticker whose `excess` is `> constraint_tolerance`
    is a genuine violation: raises `PostSolveConstraintViolationError`
    naming every such `(rule_id, ticker, measured, limit, excess)` tuple
    found, across all rules, in one call (never raising on only the first
    one found and silently leaving others unreported).

    Returns `None` (no exception) if every breach `evaluate_mandate`
    reports, if any, is within `constraint_tolerance` — including the
    trivial case where `mandate` reports zero breaches at all.
    """
    report = evaluate_mandate(mandate, weights)

    genuine_violations: list[tuple[str, str, float, float, float]] = []
    for evaluation in report.evaluations:
        if evaluation.status is RuleStatus.PASS:
            continue
        for ticker in evaluation.affected_tickers:
            measured = evaluation.measured_value[ticker]
            excess = abs(measured - evaluation.limit)
            if excess > constraint_tolerance:
                genuine_violations.append(
                    (evaluation.rule_id, ticker, measured, evaluation.limit, excess)
                )

    if genuine_violations:
        details = "; ".join(
            f"rule={rule_id!r} ticker={ticker!r} measured={measured!r} "
            f"limit={limit!r} excess={excess!r}"
            for rule_id, ticker, measured, limit, excess in genuine_violations
        )
        raise PostSolveConstraintViolationError(
            f"post-solve verification failed for mandate={mandate.mandate_id!r}: "
            f"{len(genuine_violations)} rule breach(es) exceed "
            f"constraint_tolerance={constraint_tolerance!r}: {details}"
        )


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
    `merged_position_bounds`'s own docstring. When `mandate` is supplied,
    also calls `verify_solution` on the final renormalized weights before
    returning, and raises `PostSolveConstraintViolationError` if that
    re-check finds a genuine mandate breach beyond
    `_POST_SOLVE_CONSTRAINT_TOLERANCE` — see this module's docstring,
    "BUILD_BACKLOG.md ticket 3.6 addendum", and `verify_solution`'s own
    docstring. When `mandate is None`, `verify_solution` is never called —
    AC-6 (MVP_SPEC.md) applies to a solution constrained against a
    `MandateSpec`; there is nothing to verify otherwise.

    Raises `MandateInfeasible` when `mandate` is supplied and either: (a)
    `domain/mandate.py`'s `scan_for_contradictions` finds a deterministic
    contradiction before any solve is attempted (`scipy.optimize.minimize`
    is never called in this case), or (b) SLSQP itself reports its
    documented infeasibility exit mode (`.status == 4`) and no
    deterministic contradiction was found — see `MandateInfeasible`'s own
    docstring and this module's "BUILD_BACKLOG.md ticket 3.7b addendum"
    docstring section for the full reasoning and exact message shapes.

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

    # BUILD_BACKLOG.md ticket 3.7b addendum -- pre-solve deterministic
    # contradiction pre-emption. See MandateInfeasible's own docstring,
    # case 1, and this module's "BUILD_BACKLOG.md ticket 3.7b addendum"
    # docstring section, for the full reasoning. Never runs when mandate
    # is None -- nothing to scan.
    if mandate is not None:
        contradictions = scan_for_contradictions(mandate, tickers)
        if contradictions:
            findings_description = "; ".join(
                f"[{finding.contradiction_class.value}] {finding.description}"
                for finding in contradictions
            )
            raise MandateInfeasible(
                f"mandate={mandate.mandate_id!r} is contradictory within the supported rule "
                f"grammar -- the deterministic contradiction scan found "
                f"{len(contradictions)} finding(s) before any solve was attempted: "
                f"{findings_description}"
            )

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

    # BUILD_BACKLOG.md ticket 3.7b addendum -- general infeasibility
    # reporting. See MandateInfeasible's own docstring, case 2, and this
    # module's "BUILD_BACKLOG.md ticket 3.7b addendum" docstring section,
    # for the full reasoning. Only reachable when mandate is not None and
    # SLSQP's own result reports its documented infeasibility exit mode
    # (status == 4). The pre-solve scan above already ran and found
    # nothing, or this line would never have been reached (see case 1) --
    # so this genuinely is "no deterministic contradiction was found" per
    # AC-8's own second sentence.
    if (
        mandate is not None
        and not result.success
        and getattr(result, "status", None) == _SLSQP_INEQUALITY_CONSTRAINTS_INCOMPATIBLE_STATUS
    ):
        raise MandateInfeasible(
            "MANDATE INFEASIBLE — NO COMPLIANT PORTFOLIO FOUND "
            f"(mandate={mandate.mandate_id!r}): SLSQP reported its own inequality-constraints-"
            f"incompatible exit mode (status=4, message={result.message!r}) and the "
            "deterministic contradiction scan (run before this solve was attempted) found no "
            "decidable cause. This message does not, and must not, claim a minimal conflicting "
            "subset of rules (TECH_SPEC.md §6.1(b)) -- every active rule is listed impartially. "
            f"Active rules: {_format_active_rules(mandate)}"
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

    # BUILD_BACKLOG.md ticket 3.6 addendum, AC-6: verify the solution
    # against its own constraints after solving, before returning it. See
    # this module's docstring, "BUILD_BACKLOG.md ticket 3.6 addendum" and
    # "Design: wired inside optimize_portfolio, before it returns". Never
    # called when mandate is None -- nothing to verify.
    if mandate is not None:
        verify_solution(weights, mandate)

    diagnostics = SolveDiagnostics(
        converged=bool(result.success),
        iterations=int(result.nit),
        message=str(result.message),
        objective_value=float(result.fun),
    )
    return OptimizationResult(weights=weights, diagnostics=diagnostics)
