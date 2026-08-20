"""Tests for BUILD_BACKLOG.md ticket 3.7c -- "no silent relaxation".

Acceptance criterion (verbatim): "Dedicated test: an infeasible mandate
never returns a portfolio."

MVP_SPEC.md AC-8, full text: "A mandate that is contradictory within the
supported rule grammar is reported as infeasible naming the contradicting
rules. Any other solver infeasibility is reported as `MANDATE INFEASIBLE
-- NO COMPLIANT PORTFOLIO FOUND` with the active rules listed. **No
mandate rule is ever silently relaxed or discarded.**"

CLAUDE.md's own standing rule, the project-wide analogue of this ticket's
specific concern: "Never silently relax a mandate rule to obtain a
solution."

This ticket carries the same ⚠️🔴 severity marker BUILD_BACKLOG.md reserves
for the project's most important behavioural commitments -- the same
marker ticket 2.6 ("THE INVARIANT: no asset is ever silently dropped,
substituted or reweighted") carried. Mirroring ticket 2.6's own precedent
exactly, this ticket implements no new production behaviour: every
guarantee proved below was already built by tickets 3.1 through 3.7b. This
module's job is a dedicated, standalone, curated proof-test module, not
scaffolding bolted onto an existing test file (mirroring
`test_invariant_no_silent_asset_loss.py`, ticket 2.6, and
`test_financial_suite.py`, ticket 1.9).

--- Item 1: audit findings ("does any code path silently weaken, discard, --
--- or reinterpret a mandate rule to force a solution?") -----------------

**Revision note (BUILD_BACKLOG.md ticket 3.7c, second round):** this
module's own first round claimed, below, that "no gap was found." A blind
review of that first round found that claim to be FALSE: a genuine,
BLOCKING gap existed in the OPTIMIZE-side consumer of `MandateRule` --
`MandateRule.bound_contribution` returned `(None, None)` for every ticker
in `universe` whenever a non-wildcard rule's own `applies_to` was not a
member of `universe` AT ALL, and neither `_merge_one_ticker`,
`merged_position_bounds`, `scan_for_contradictions`, nor
`optimize_portfolio` itself ever checked for that condition -- the rule
was silently and completely ignored, with no exception and no signal,
reachable directly through `optimize_portfolio`'s own public signature.
This is precisely "a mandate rule silently discarded," and this audit
missed it on its own first pass. The audit list below has been corrected
to add item (e), the class of defect actually found, together with the
finding and the fix (`RuleTickerNotInUniverse` /
`_validate_rules_reference_universe`, `domain/mandate.py`) -- this is an
honest record of what was actually found, not a claim that a gap-free
first pass happened to remain true after independent review. See Item 5
below for the dedicated tests proving the fix.

`domain/mandate.py` and `domain/optimizer.py` (as built by tickets
3.1-3.7b, and this ticket's own second-round fix) were read
function-by-function looking specifically for:

  (a) Any code path that catches an exception from the solve, verification,
      or bound-merging machinery and substitutes a fallback/default weight
      vector instead of propagating it.
  (b) Any code path that silently drops a rule from `MandateSpec.rules`
      before evaluating/solving.
  (c) Any code path that bypasses or overrides `merged_position_bounds`'s
      own max/min merge across multiple rules for one ticker -- treating
      one rule as "the real one" and ignoring another.
  (d) Any retry/fallback logic anywhere that loosens a bound and tries
      again after a failure.
  (e) Any code path where a rule's own `applies_to` is never validated
      against the `universe`/`Weights` it is being merged, scanned, or
      solved over -- causing that rule to be silently invisible to a
      consumer despite being nominally present in `spec.rules`.

Findings, each with the evidence that rules it out:

  (a) `domain/optimizer.py`'s objective functions (`_min_volatility_
      objective`, `_negative_sharpe_objective`) catch exactly one
      exception type, `PortfolioMetricError`, at exactly one point (a
      degenerate mid-solve SLSQP candidate whose weights sum near zero
      before the equality constraint has converged) and return a large,
      finite objective *penalty* -- they never construct or return a
      fallback `Weights`/`OptimizationResult`; this only steers SLSQP's
      own search away from that transient point on a later iteration, it
      does not become the returned solution (see that module's own
      docstring, "Design: degenerate mid-solve candidates are penalised,
      not fatal", and `test_optimizer.py`'s direct test of this path).
      Every other exception in both modules (`RuleTickerNotFound`,
      `InvertedPositionBoundError`, `OptimizerNonConvergenceError`,
      `PostSolveConstraintViolationError`, `MandateInfeasible`,
      `UniverseMismatch`) is raised and left to propagate uncaught by
      every caller in these two modules -- nowhere is one of these caught
      and replaced with a substitute result. `optimize_portfolio` itself
      contains no `try`/`except` around `minimize(...)`,
      `merged_position_bounds(...)`, `scan_for_contradictions(...)`, or
      `verify_solution(...)` at all.
  (b) `evaluate_mandate` builds `evaluations` from
      `tuple(rule.evaluate(weights) for rule in spec.rules)` -- every rule
      in `spec.rules`, unconditionally, no filter/slice/condition of any
      kind. `merged_position_bounds`/`_scan_inverted_bounds`/
      `_scan_sum_bounds` all iterate `spec.rules` (via
      `MandateRule.bound_contribution`, inside the single shared
      `_merge_one_ticker` primitive) for every ticker, unconditionally.
      `ComplianceReport.__post_init__` additionally asserts
      `evaluations`' rule ids are unique, which would fail loudly rather
      than silently coexist if two rules ever collapsed into one entry.
      Proven directly, not merely read, by this module's own Part 3 tests
      below (dropping one specific rule from a `MandateSpec` measurably
      changes `merged_position_bounds`/`evaluate_mandate`/
      `scan_for_contradictions`'s own output).
  (c) `_merge_one_ticker` is the single shared implementation of the
      max(lower)/min(upper) merge (ticket 3.5's own module docstring
      documents this consolidation, made in response to a 3.7a review
      finding that a second, independent copy of this arithmetic once
      existed and was removed specifically to close this exact class of
      gap). `merged_position_bounds`, `_scan_inverted_bounds`, and
      `_scan_sum_bounds` all call this one function and nothing else --
      there is no second, competing merge path anywhere in either module
      that could be reached instead.
  (d) No `while`/retry loop, no second `minimize(...)` call, no bound
      adjustment following a `MandateInfeasible`/
      `OptimizerNonConvergenceError`/`PostSolveConstraintViolationError`
      raise exists anywhere in `domain/optimizer.py`. Each of the three
      exceptions above is raised exactly once, at one call site, and nothing
      downstream of that `raise` statement executes.
  (e) **This is the gap the first round of this audit missed.**
      `MandateRule.bound_contribution` (`domain/mandate.py`, ticket 3.1,
      unmodified -- its own narrow per-rule contract is not itself wrong)
      returns `(None, None)` for any ticker its own `applies_to` does not
      cover, INCLUDING when `applies_to` itself is not a member of the
      `universe` passed in at all. Nothing consuming that mapping
      (`_merge_one_ticker`, and transitively `merged_position_bounds`,
      `_scan_inverted_bounds`, `_scan_sum_bounds`, `scan_for_contradictions`)
      distinguished "this rule doesn't constrain this particular ticker"
      from "this rule's own ticker isn't even in the universe at all" --
      both looked identical: an all-`None` contribution, silently
      contributing nothing, no different from a rule that was never
      declared. `optimize_portfolio` itself never separately validated
      `mandate.rules` against `universe` either (it validates `mu`/`sigma`
      against `universe` via `UniverseMismatch`, but nothing analogous
      existed for `mandate`). Fixed by
      `_validate_rules_reference_universe`, called once at the top of both
      `merged_position_bounds` and `scan_for_contradictions`, raising the
      new `RuleTickerNotInUniverse` -- see `domain/mandate.py`'s own
      "BUILD_BACKLOG.md ticket 3.7c -- revision" docstring section for the
      full fix and placement reasoning, and Item 5 below for the tests
      proving it closes exactly this gap at all three of
      `merged_position_bounds`, `scan_for_contradictions`, and
      `optimize_portfolio`'s own end-to-end call path.

This second round's own audit, informed directly by the reviewer finding
above, found no further gap of any kind (including no second instance of
class (e) elsewhere in either module) beyond the one already fixed. This
module's job, per this ticket's own SCOPE section, is the dedicated
proof-test module described below, now covering the fix as well as the
pre-existing guarantees tickets 3.1-3.7b already built.

--- Item 2: "an infeasible mandate never returns a portfolio" -----------

For every distinct way this codebase can currently produce a genuinely
infeasible mandate/universe combination, `optimize_portfolio` must always
raise, never return an `OptimizationResult`:

  A. A single-rule internally-contradictory `MandateRule` -- rejected at
     construction by `MandateRule.__post_init__` (ticket 3.1) before a
     `MandateSpec` or a solve ever exists.
  B. Inverted per-ticker bounds from two jointly-contradicting rules --
     pre-empted by `scan_for_contradictions`/`MandateInfeasible` before
     `optimize_portfolio` ever calls `scipy.optimize.minimize` (ticket
     3.7a/3.7b's wiring). `merged_position_bounds`'s own
     `InvertedPositionBoundError` is confirmed structurally unreachable
     *through* `optimize_portfolio` for this same input (ticket 3.7b's own
     reviewer already noted this), but remains directly testable on
     `merged_position_bounds` itself, and is tested directly below.
  C. Sigma(lower bounds) > 1 -- pre-empted the same way.
  D. Sigma(upper bounds) < 1 -- pre-empted the same way.
  E. Not deterministically contradictory by any of the three known
     classes, but still infeasible when actually solved -- SLSQP's own
     post-solve `status == 4` path (ticket 3.7b), exercised via the same
     monkeypatch-`minimize` pattern ticket 3.4/3.7b's own tests already
     established (no genuinely-infeasible-yet-scan-clean mandate can be
     constructed within the MVP-A grammar -- see
     `test_optimizer.py`'s own equivalent test for the full reasoning,
     reused here).

For B/C/D/E, the assertion pattern below never assigns the result of
`optimize_portfolio(...)` inside the `pytest.raises` block (mirroring
`test_invariant_no_silent_asset_loss.py` scenario 2's own "the exception
must be raised before anything is constructed" pattern) and additionally
spies on `scipy.optimize.minimize` with `assert_not_called()` for B/C/D --
proving not merely that an exception happens to propagate, but that no
solve, and therefore no candidate solution of any kind, was ever attempted
for a pre-solve-decidable infeasibility.

--- Item 3: "never discarded" proven against the rule objects themselves -

Part 3 below constructs, for each of `merged_position_bounds`,
`evaluate_mandate`, and `scan_for_contradictions`, a pair of
`MandateSpec`s that differ by exactly one rule, chosen so that if that one
rule were silently ignored the function under test would report a
different (wrong) answer than the one it actually reports with the rule
present -- a stronger proof than merely checking `len(spec.rules)`,
per this ticket's own design note.

--- Item 4: `verify_solution`'s `constraint_tolerance` is not a loophole -

`constraint_tolerance` is not a parameter of `MandateRule.evaluate` or
`evaluate_mandate` at all -- those remain strict `>`/`<` comparisons with
no tolerance of any kind (ticket 3.1, unmodified; proven directly below:
a weight `1e-9` over a bound already reports `RuleStatus.BREACH`).
`constraint_tolerance` exists only as `verify_solution`'s own narrow,
explicitly-bounded post-solve layer *on top of* that already-exact
PASS/BREACH verdict, absorbing only SLSQP's own floating-point slack
around a bound it genuinely satisfies -- ticket 3.6's own already-reviewed
tests (`test_optimizer.py`'s
`test_verify_solution_treats_an_excess_within_constraint_tolerance_as_
compliant` and `test_verify_solution_raises_for_an_excess_just_beyond_
constraint_tolerance`) already prove the boundary is exact on both sides
(`5e-7` does not raise, `2e-6` does, for the same `1e-6` tolerance) and are
cited here rather than duplicated, per this ticket's own judgment
allowance. A strict `RuleStatus.PASS` from `MandateRule.evaluate` itself is
definitionally exact compliance; `constraint_tolerance` never changes what
"compliant" means, it only decides whether an already-detected breach is
large enough to be a genuine solver problem worth raising over.

--- Item 5: the specific gap the reviewer found -- a rule naming a ticker --
--- absent from the universe is never silently ignored ---------------------

BUILD_BACKLOG.md ticket 3.7c's second-round fix (see Item 1's own revision
note above): a `MandateSpec` containing a specific-ticker rule whose
`applies_to` is not a member of `universe` at all must raise loudly --
`RuleTickerNotInUniverse` -- from every one of the three places that gap
was reachable: `merged_position_bounds`, `scan_for_contradictions`
directly, and `optimize_portfolio` end-to-end (which calls
`scan_for_contradictions` before `merged_position_bounds`, so the fix at
the `domain/mandate.py` level alone makes the defect unreachable via
`optimize_portfolio`'s own call path -- proven directly below, not merely
asserted, with a `scipy.optimize.minimize` spy confirming no solve is ever
attempted).
"""

from __future__ import annotations

from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest

from portfolio_decision_engine.domain import optimizer
from portfolio_decision_engine.domain.analytics import CovarianceMatrix, ExpectedReturns
from portfolio_decision_engine.domain.mandate import (
    ContradictionClass,
    InvertedPositionBoundError,
    MandateRule,
    MandateSpec,
    RuleStatus,
    RuleTickerNotInUniverse,
    RuleType,
    evaluate_mandate,
    merged_position_bounds,
    scan_for_contradictions,
)
from portfolio_decision_engine.domain.optimizer import (
    MandateInfeasible,
    Objective,
    OptimizationResult,
    optimize_portfolio,
)
from portfolio_decision_engine.domain.portfolio import Weights

# ============================================================================
# Shared helpers -- a small, hand-controlled, genuinely positive-definite
# Sigma for n tickers, and a companion mu. Mirrors
# `test_optimizer.py`'s own `_covariance_matrix_from_frame` helper (a
# deliberate, small, standalone duplication -- this module is a curated,
# standalone deliverable, mirroring `test_invariant_no_silent_asset_loss.py`
# scenario 1's own `_panel` helper precedent).
# ============================================================================


def _covariance_matrix_from_frame(frame: pd.DataFrame) -> CovarianceMatrix:
    values = frame.to_numpy(dtype=float)
    eigenvalues = np.linalg.eigvalsh(values)
    return CovarianceMatrix(
        frame,
        shrinkage_intensity=0.0,
        condition_number=float(np.linalg.cond(values)),
        smallest_eigenvalue=float(eigenvalues.min()),
        is_symmetric=True,
        is_psd=bool(eigenvalues.min() >= 0.0),
    )


def _mu_sigma_for(tickers: tuple[str, ...]) -> tuple[ExpectedReturns, CovarianceMatrix]:
    """A diagonal, genuinely positive-definite Sigma plus a companion mu for `tickers`.

    The exact numeric optimum is irrelevant to every test in this module --
    what matters is only whether `optimize_portfolio` raises or returns,
    never the specific weights of a (non-existent, in every scenario here)
    solution.
    """
    n = len(tickers)
    frame = pd.DataFrame(
        np.eye(n, dtype=float) * 0.02,
        index=list(tickers),
        columns=list(tickers),
    )
    sigma = _covariance_matrix_from_frame(frame)
    mu = ExpectedReturns({ticker: 0.05 + 0.01 * i for i, ticker in enumerate(tickers)})
    return mu, sigma


def _never_calls_minimize_spy() -> MagicMock:
    """A `scipy.optimize.minimize` stand-in that fails the test loudly if it is ever called.

    Mirrors `test_optimizer.py`'s own
    `test_optimize_portfolio_raises_mandate_infeasible_without_calling_minimize_when_scan_
    finds_a_contradiction` pattern.
    """
    return MagicMock(
        side_effect=AssertionError(
            "scipy.optimize.minimize must never be called for a pre-solve-decidable "
            "infeasible mandate"
        )
    )


# ============================================================================
# Part 2 -- "an infeasible mandate never returns a portfolio", across every
# distinct infeasibility class this codebase can currently produce.
# ============================================================================

# --- A. Single-rule internally-contradictory MandateRule -------------------


def test_a_single_rule_that_is_internally_contradictory_is_rejected_at_construction_before_any_mandatespec_or_solve_exists() -> (  # noqa: E501
    None
):
    """Class A: rejected by `MandateRule.__post_init__` -- the earliest possible point.

    A negative `position_upper_bound` limit would breach every long-only
    weight (always `>= 0`) unconditionally; a `position_lower_bound` limit
    above `1.0` would breach every fully-invested weight (always `<= 1.0`)
    unconditionally. Both are rejected the moment `MandateRule(...)` is
    called -- no `MandateSpec` is ever built from either, and
    `optimize_portfolio` is never even reachable with them.
    """
    with pytest.raises(ValueError, match="position_upper_bound"):
        MandateRule(id="BAD_MAX", type=RuleType.POSITION_UPPER_BOUND, limit=-0.01, applies_to="*")

    with pytest.raises(ValueError, match="position_lower_bound"):
        MandateRule(
            id="BAD_MIN", type=RuleType.POSITION_LOWER_BOUND, limit=1.01, applies_to="*"
        )


# --- B. Inverted bounds across two jointly-contradicting rules -------------


def test_inverted_bounds_across_two_rules_never_reaches_minimize_and_never_returns_a_portfolio(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Class B, via `optimize_portfolio`: pre-empted before any solve is attempted.

    Hand check: `MAX_X=0.10` and `MIN_X=0.20`, both `applies_to="X"`, merge
    to `(lower=0.20, upper=0.10)` -- inverted, since `0.20 > 0.10`.
    """
    tickers = ("X", "Y")
    mandate = MandateSpec(
        mandate_id="inverted-bounds-mandate",
        rules=(
            MandateRule(id="MAX_X", type=RuleType.POSITION_UPPER_BOUND, limit=0.10, applies_to="X"),
            MandateRule(id="MIN_X", type=RuleType.POSITION_LOWER_BOUND, limit=0.20, applies_to="X"),
        ),
    )
    findings = scan_for_contradictions(mandate, tickers)
    assert len(findings) == 1  # sanity-check the premise
    assert findings[0].contradiction_class is ContradictionClass.INVERTED_BOUNDS

    mu, sigma = _mu_sigma_for(tickers)
    minimize_spy = _never_calls_minimize_spy()
    monkeypatch.setattr(optimizer, "minimize", minimize_spy)

    result = None
    with pytest.raises(MandateInfeasible):
        result = optimize_portfolio(
            mu=mu,
            sigma=sigma,
            objective=Objective.MIN_VOLATILITY,
            risk_free_rate=0.0,
            universe=tickers,
            mandate=mandate,
        )

    assert result is None  # no OptimizationResult was ever assigned
    minimize_spy.assert_not_called()


def test_the_same_inverted_bounds_mandate_also_raises_directly_from_merged_position_bounds() -> (
    None
):
    """Confirms `InvertedPositionBoundError` remains directly testable on
    `merged_position_bounds` itself, even though the test above proves
    `optimize_portfolio` never reaches it for this same input (ticket 3.7b's
    own reviewer note: `scan_for_contradictions` pre-empts this case first).
    Both are genuine infeasibility signals; neither ever manufactures a
    portfolio.
    """
    tickers = ("X", "Y")
    mandate = MandateSpec(
        mandate_id="inverted-bounds-mandate",
        rules=(
            MandateRule(id="MAX_X", type=RuleType.POSITION_UPPER_BOUND, limit=0.10, applies_to="X"),
            MandateRule(id="MIN_X", type=RuleType.POSITION_LOWER_BOUND, limit=0.20, applies_to="X"),
        ),
    )

    with pytest.raises(InvertedPositionBoundError, match="X"):
        merged_position_bounds(mandate, tickers)


# --- C. Sigma(lower bounds) > 1 ---------------------------------------------


def test_sum_of_lower_bounds_exceeding_one_never_reaches_minimize_and_never_returns_a_portfolio(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Class C: a wildcard floor of `0.40` over three tickers.

    Hand check: Sigma(lower) = 0.40 * 3 = 1.20 > 1.0 -- even holding every
    ticker at its own minimum floor already over-allocates the portfolio
    beyond 100%, a genuine, decidable-without-solving infeasibility.
    """
    tickers = ("A", "B", "C")
    mandate = MandateSpec(
        mandate_id="over-committed-floor-mandate",
        rules=(
            MandateRule(
                id="MIN_POSITION", type=RuleType.POSITION_LOWER_BOUND, limit=0.40, applies_to="*"
            ),
        ),
    )
    findings = scan_for_contradictions(mandate, tickers)
    assert len(findings) == 1  # sanity-check the premise
    assert findings[0].contradiction_class is ContradictionClass.SUM_OF_LOWER_BOUNDS_EXCEEDS_ONE
    assert findings[0].computed_sum == pytest.approx(1.20)

    mu, sigma = _mu_sigma_for(tickers)
    minimize_spy = _never_calls_minimize_spy()
    monkeypatch.setattr(optimizer, "minimize", minimize_spy)

    result = None
    with pytest.raises(MandateInfeasible):
        result = optimize_portfolio(
            mu=mu,
            sigma=sigma,
            objective=Objective.MIN_VOLATILITY,
            risk_free_rate=0.0,
            universe=tickers,
            mandate=mandate,
        )

    assert result is None
    minimize_spy.assert_not_called()


# --- D. Sigma(upper bounds) < 1 ---------------------------------------------


def test_sum_of_upper_bounds_below_one_never_reaches_minimize_and_never_returns_a_portfolio(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Class D: a wildcard ceiling of `0.20` over three tickers.

    Hand check: Sigma(upper) = 0.20 * 3 = 0.60 < 1.0 -- even holding every
    ticker at its own maximum ceiling still cannot reach full investment, a
    genuine, decidable-without-solving infeasibility.
    """
    tickers = ("A", "B", "C")
    mandate = MandateSpec(
        mandate_id="under-committed-ceiling-mandate",
        rules=(
            MandateRule(
                id="MAX_POSITION", type=RuleType.POSITION_UPPER_BOUND, limit=0.20, applies_to="*"
            ),
        ),
    )
    findings = scan_for_contradictions(mandate, tickers)
    assert len(findings) == 1  # sanity-check the premise
    assert findings[0].contradiction_class is ContradictionClass.SUM_OF_UPPER_BOUNDS_BELOW_ONE
    assert findings[0].computed_sum == pytest.approx(0.60)

    mu, sigma = _mu_sigma_for(tickers)
    minimize_spy = _never_calls_minimize_spy()
    monkeypatch.setattr(optimizer, "minimize", minimize_spy)

    result = None
    with pytest.raises(MandateInfeasible):
        result = optimize_portfolio(
            mu=mu,
            sigma=sigma,
            objective=Objective.MIN_VOLATILITY,
            risk_free_rate=0.0,
            universe=tickers,
            mandate=mandate,
        )

    assert result is None
    minimize_spy.assert_not_called()


# --- E. Not deterministically contradictory, but infeasible when solved ----


class _FakeSlsqpInequalityConstraintsIncompatibleResult:
    """A stand-in for `scipy.optimize.OptimizeResult` reporting SLSQP's own documented
    infeasibility exit mode: `status=4`, "Inequality constraints incompatible" -- mirrors
    `test_optimizer.py`'s own `_FakeInfeasibleResult`.
    """

    def __init__(self) -> None:
        self.success = False
        self.message = "Inequality constraints incompatible"
        self.status = 4
        self.nit = 7
        self.x = np.array([0.5, 0.5])
        self.fun = 999.0


def test_a_solver_only_infeasibility_with_no_deterministic_contradiction_never_returns_a_portfolio(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Class E: `scan_for_contradictions` genuinely finds nothing for this mandate (asserted
    below as the premise), yet SLSQP itself reports its documented infeasibility exit mode.

    As `test_optimizer.py`'s own equivalent test explains: within the MVP-A grammar,
    `scan_for_contradictions`'s three classes are exactly the necessary-and-sufficient
    feasibility condition for a box-constrained, sum-to-one linear system, so no genuinely
    infeasible-yet-scan-clean mandate can be constructed within this grammar --
    `scipy.optimize.minimize` is monkeypatched to report `status=4` directly, mirroring
    ticket 3.4's own established pattern.
    """
    tickers = ("A", "B")
    mandate = MandateSpec(
        mandate_id="scan-clean-mandate",
        rules=(
            MandateRule(
                id="MAX_POSITION", type=RuleType.POSITION_UPPER_BOUND, limit=0.60, applies_to="*"
            ),
            MandateRule(
                id="MIN_POSITION", type=RuleType.POSITION_LOWER_BOUND, limit=0.00, applies_to="*"
            ),
        ),
    )
    assert scan_for_contradictions(mandate, tickers) == ()  # genuinely scan-clean premise

    mu, sigma = _mu_sigma_for(tickers)

    def _fake_minimize(
        *args: object, **kwargs: object
    ) -> _FakeSlsqpInequalityConstraintsIncompatibleResult:
        return _FakeSlsqpInequalityConstraintsIncompatibleResult()

    monkeypatch.setattr(optimizer, "minimize", _fake_minimize)

    result = None
    with pytest.raises(MandateInfeasible) as excinfo:
        result = optimize_portfolio(
            mu=mu,
            sigma=sigma,
            objective=Objective.MIN_VOLATILITY,
            risk_free_rate=0.0,
            universe=tickers,
            mandate=mandate,
        )

    assert result is None
    assert "MANDATE INFEASIBLE" in str(excinfo.value)


# --- Control: a structurally similar, genuinely feasible mandate does ------
# --- return a portfolio -- proving the raises above are about genuine ------
# --- infeasibility, not an unrelated defect. --------------------------------


def test_control_a_feasible_mandate_of_the_same_shape_does_return_a_portfolio() -> None:
    """A single floor on only ONE of three tickers (not all three, unlike Class C above) is
    genuinely feasible: Sigma(lower) = 0.40 + 0.00 + 0.00 = 0.40, not > 1.0.

    This proves the `MandateInfeasible`/no-return behaviour proven above is genuinely a
    property of infeasible mandates specifically, not a blanket "mandate=... always fails"
    defect in `optimize_portfolio` that would make the tests above vacuously true.
    """
    tickers = ("A", "B", "C")
    mandate = MandateSpec(
        mandate_id="feasible-single-floor-mandate",
        rules=(
            MandateRule(
                id="MIN_A", type=RuleType.POSITION_LOWER_BOUND, limit=0.40, applies_to="A"
            ),
        ),
    )
    assert scan_for_contradictions(mandate, tickers) == ()
    mu, sigma = _mu_sigma_for(tickers)

    result = optimize_portfolio(
        mu=mu,
        sigma=sigma,
        objective=Objective.MIN_VOLATILITY,
        risk_free_rate=0.0,
        universe=tickers,
        mandate=mandate,
    )

    assert isinstance(result, OptimizationResult)
    assert result.weights["A"] >= 0.40 - 1e-6


# ============================================================================
# Part 3 -- "never discarded", proven against the rule objects themselves:
# a MandateSpec with several rules where one specific rule, if silently
# ignored, would produce a different (wrong) answer than if correctly
# consulted.
# ============================================================================


def test_merged_position_bounds_genuinely_consults_a_ticker_specific_rule_not_only_the_wildcard() -> (  # noqa: E501
    None
):
    """A wildcard cap (0.90) plus a tighter ticker-specific cap (0.15) on `X` alone.

    Hand check: without the ticker-specific rule, `X`'s merged upper bound
    is `min(0.90) = 0.90`. With it, `min(0.90, 0.15) = 0.15`. If the
    ticker-specific rule were silently ignored while nominally present in
    `spec.rules`, the merged bound would still read `0.90` -- a materially
    looser, wrong answer for the mandate actually supplied.
    """
    tickers = ("X", "Y")
    wildcard_only = MandateSpec(
        mandate_id="wildcard-only",
        rules=(
            MandateRule(
                id="MAX_ALL", type=RuleType.POSITION_UPPER_BOUND, limit=0.90, applies_to="*"
            ),
        ),
    )
    wildcard_plus_tight_ticker_rule = MandateSpec(
        mandate_id="wildcard-plus-ticker",
        rules=(
            MandateRule(
                id="MAX_ALL", type=RuleType.POSITION_UPPER_BOUND, limit=0.90, applies_to="*"
            ),
            MandateRule(
                id="MAX_X_TIGHT", type=RuleType.POSITION_UPPER_BOUND, limit=0.15, applies_to="X"
            ),
        ),
    )

    bounds_without = merged_position_bounds(wildcard_only, tickers)
    bounds_with = merged_position_bounds(wildcard_plus_tight_ticker_rule, tickers)

    assert bounds_without["X"] == (0.0, 0.90)
    assert bounds_with["X"] == (0.0, 0.15)
    assert bounds_with["X"] != bounds_without["X"]
    # Y is unaffected -- MAX_X_TIGHT applies only to X, proving the merge
    # is genuinely per-ticker, not a global override.
    assert bounds_with["Y"] == bounds_without["Y"] == (0.0, 0.90)


def test_evaluate_mandate_genuinely_consults_a_ticker_specific_rule_not_only_the_wildcard() -> (
    None
):
    """The same paired mandates as above, evaluated against fixed weights `X=0.50, Y=0.50`.

    Hand check: `X=0.50` is compliant against the `0.90` wildcard cap alone
    (`0.50 <= 0.90`), but breaches the `0.15` ticker-specific cap
    (`0.50 > 0.15`). If `MAX_X_TIGHT` were silently ignored, this mandate
    would incorrectly report fully compliant.
    """
    tickers = ("X", "Y")
    weights = Weights.for_universe(tickers, {"X": 0.50, "Y": 0.50})
    wildcard_only = MandateSpec(
        mandate_id="wildcard-only",
        rules=(
            MandateRule(
                id="MAX_ALL", type=RuleType.POSITION_UPPER_BOUND, limit=0.90, applies_to="*"
            ),
        ),
    )
    wildcard_plus_tight_ticker_rule = MandateSpec(
        mandate_id="wildcard-plus-ticker",
        rules=(
            MandateRule(
                id="MAX_ALL", type=RuleType.POSITION_UPPER_BOUND, limit=0.90, applies_to="*"
            ),
            MandateRule(
                id="MAX_X_TIGHT", type=RuleType.POSITION_UPPER_BOUND, limit=0.15, applies_to="X"
            ),
        ),
    )

    report_without = evaluate_mandate(wildcard_only, weights)
    report_with = evaluate_mandate(wildcard_plus_tight_ticker_rule, weights)

    assert report_without.is_compliant is True
    assert report_with.is_compliant is False
    assert report_with.for_rule("MAX_X_TIGHT").status is RuleStatus.BREACH
    assert report_with.for_rule("MAX_X_TIGHT").affected_tickers == ("X",)
    # The wildcard rule's own verdict is unaffected -- X still passes it
    # (0.50 <= 0.90) -- proving the ticker-specific rule was consulted
    # ADDITIONALLY, not as a replacement for the wildcard rule's own result.
    assert report_with.for_rule("MAX_ALL").status is RuleStatus.PASS


def test_scan_for_contradictions_genuinely_consults_every_rule_dropping_one_flips_the_verdict() -> (  # noqa: E501
    None
):
    """Three per-ticker floors of `0.40` each vs. the same two, with the third rule removed.

    Hand check: with `MIN_A`, `MIN_B`, `MIN_C` all present, Sigma(lower) =
    0.40 * 3 = 1.20 > 1.0 -- contradictory. Without `MIN_C` (as if it were
    silently ignored while nominally still part of the mandate), Sigma(lower)
    = 0.40 + 0.40 + 0.00 (C's implicit default floor) = 0.80, not > 1.0 --
    no contradiction at all. A rule that were silently ignored would hide
    this mandate's genuine infeasibility from the pre-solve scan entirely.
    """
    tickers = ("A", "B", "C")
    all_three_floors = MandateSpec(
        mandate_id="three-floors",
        rules=(
            MandateRule(id="MIN_A", type=RuleType.POSITION_LOWER_BOUND, limit=0.40, applies_to="A"),
            MandateRule(id="MIN_B", type=RuleType.POSITION_LOWER_BOUND, limit=0.40, applies_to="B"),
            MandateRule(id="MIN_C", type=RuleType.POSITION_LOWER_BOUND, limit=0.40, applies_to="C"),
        ),
    )
    two_floors_only = MandateSpec(
        mandate_id="two-floors",
        rules=(
            MandateRule(id="MIN_A", type=RuleType.POSITION_LOWER_BOUND, limit=0.40, applies_to="A"),
            MandateRule(id="MIN_B", type=RuleType.POSITION_LOWER_BOUND, limit=0.40, applies_to="B"),
        ),
    )

    findings_with_all_three = scan_for_contradictions(all_three_floors, tickers)
    findings_with_two_only = scan_for_contradictions(two_floors_only, tickers)

    assert len(findings_with_all_three) == 1
    assert (
        findings_with_all_three[0].contradiction_class
        is ContradictionClass.SUM_OF_LOWER_BOUNDS_EXCEEDS_ONE
    )
    assert findings_with_all_three[0].computed_sum == pytest.approx(1.20)
    assert findings_with_all_three[0].rule_ids == ("MIN_A", "MIN_B", "MIN_C")

    assert findings_with_two_only == ()


# ============================================================================
# Part 4 -- `verify_solution`'s `constraint_tolerance` is not itself a
# relaxation mechanism.
# ============================================================================


def test_mandate_rule_evaluate_itself_uses_zero_tolerance_a_tiny_epsilon_over_the_limit_still_breaches() -> (  # noqa: E501
    None
):
    """`MandateRule.evaluate` (ticket 3.1, unmodified) has no `constraint_tolerance` parameter
    at all -- a weight exactly at a limit is compliant (this module's own documented boundary
    convention), but a weight even `1e-9` beyond it already reports `RuleStatus.BREACH`. This
    is the exact-compliance baseline `verify_solution`'s own `constraint_tolerance` sits on top
    of, never replaces: see this module's docstring, Item 4, and `test_optimizer.py`'s own
    `test_verify_solution_treats_an_excess_within_constraint_tolerance_as_compliant` /
    `test_verify_solution_raises_for_an_excess_just_beyond_constraint_tolerance` for the
    already-established, precise `1e-6` tolerance-boundary proof at `verify_solution`'s own
    level (cited, not duplicated, per this ticket's own scope note).
    """
    rule = MandateRule(id="MAX_X", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="X")
    exactly_at_limit = Weights.for_universe(("X", "Y"), {"X": 0.25, "Y": 0.75})
    tiny_epsilon_over_limit = Weights.for_universe(("X", "Y"), {"X": 0.25 + 1e-9, "Y": 0.75 - 1e-9})

    assert rule.evaluate(exactly_at_limit).status is RuleStatus.PASS

    breach = rule.evaluate(tiny_epsilon_over_limit)
    assert breach.status is RuleStatus.BREACH
    assert breach.affected_tickers == ("X",)


# ============================================================================
# Part 5 -- BUILD_BACKLOG.md ticket 3.7c revision: the specific BLOCKING gap
# a blind review found in this module's first round -- a MandateRule naming
# a ticker absent from `universe` entirely (not merely a ticker that rule
# does not itself constrain) must raise loudly, from every reachable path,
# rather than being silently and completely ignored. See this module's
# docstring, Item 1's own revision note and Item 5, and
# `domain/mandate.py`'s own "BUILD_BACKLOG.md ticket 3.7c -- revision"
# docstring section, for the full defect and fix.
# ============================================================================


def test_merged_position_bounds_raises_rule_ticker_not_in_universe_for_the_exact_reviewer_scenario() -> (  # noqa: E501
    None
):
    """The reviewer's own worked example: `MAX_GOOG` (`applies_to="GOOG"`) against a universe
    of `("AAPL", "MSFT")` -- GOOG is absent from universe entirely, not merely unconstrained
    by this rule. Before this ticket's fix, `bound_contribution` would have silently
    contributed `(None, None)` for AAPL and MSFT and the rule would have vanished with no
    signal; now it raises immediately, before any merge is attempted.
    """
    mandate = MandateSpec(
        mandate_id="stale-config-mandate",
        rules=(
            MandateRule(
                id="MAX_GOOG", type=RuleType.POSITION_UPPER_BOUND, limit=0.05, applies_to="GOOG"
            ),
        ),
    )
    universe = ("AAPL", "MSFT")  # GOOG absent

    with pytest.raises(RuleTickerNotInUniverse, match="GOOG"):
        merged_position_bounds(mandate, universe)


def test_scan_for_contradictions_raises_rule_ticker_not_in_universe_for_the_exact_reviewer_scenario() -> (  # noqa: E501
    None
):
    """Same mandate/universe pairing as the `merged_position_bounds` test above, proven
    directly against `scan_for_contradictions` too -- both public functions route through
    the same shared `_validate_rules_reference_universe` check, so neither one alone reports
    a false "no contradiction found" for a mandate this malformed.
    """
    mandate = MandateSpec(
        mandate_id="stale-config-mandate",
        rules=(
            MandateRule(
                id="MAX_GOOG", type=RuleType.POSITION_UPPER_BOUND, limit=0.05, applies_to="GOOG"
            ),
        ),
    )
    universe = ("AAPL", "MSFT")  # GOOG absent

    with pytest.raises(RuleTickerNotInUniverse, match="GOOG"):
        scan_for_contradictions(mandate, universe)


def test_optimize_portfolio_raises_rule_ticker_not_in_universe_end_to_end_and_never_calls_minimize(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The full reviewer scenario, end-to-end: `optimize_portfolio(..., universe=('AAPL',
    'MSFT'), mandate=mandate)` where `mandate` contains `MandateRule(id='MAX_GOOG',
    type=POSITION_UPPER_BOUND, limit=0.05, applies_to='GOOG')` -- GOOG absent from `universe`.

    Before this ticket's fix, this call would have converged and returned a normal
    `OptimizationResult` with the MAX_GOOG rule entirely and silently ignored -- exactly
    "a mandate rule silently discarded." Now it raises `RuleTickerNotInUniverse` before
    `scipy.optimize.minimize` is ever called: `optimize_portfolio` calls
    `scan_for_contradictions` (ticket 3.7b's own pre-solve wiring) before it later calls
    `merged_position_bounds`, so the fix at the `domain/mandate.py` level alone makes this
    defect unreachable via `optimize_portfolio`'s own call path, with no change needed to
    `domain/optimizer.py` itself -- confirmed directly here, not merely assumed.
    """
    tickers = ("AAPL", "MSFT")
    mandate = MandateSpec(
        mandate_id="stale-config-mandate",
        rules=(
            MandateRule(
                id="MAX_GOOG", type=RuleType.POSITION_UPPER_BOUND, limit=0.05, applies_to="GOOG"
            ),
        ),
    )
    mu, sigma = _mu_sigma_for(tickers)
    minimize_spy = _never_calls_minimize_spy()
    monkeypatch.setattr(optimizer, "minimize", minimize_spy)

    result = None
    with pytest.raises(RuleTickerNotInUniverse, match="GOOG"):
        result = optimize_portfolio(
            mu=mu,
            sigma=sigma,
            objective=Objective.MIN_VOLATILITY,
            risk_free_rate=0.0,
            universe=tickers,
            mandate=mandate,
        )

    assert result is None  # no OptimizationResult was ever assigned
    minimize_spy.assert_not_called()
