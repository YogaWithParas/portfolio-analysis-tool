"""`MandateRule`, `MandateSpec` — ONE object, TWO consumers — TECH_SPEC.md §3.1 / §3.3.

BUILD_BACKLOG.md ticket 3.1. TECH_SPEC.md §3.3, verbatim: "The
highest-value structural idea in this design." A `MandateRule` is
declared once, and the **same object** is consumed by two stages:

  - `CHECK_MANDATE` -> evaluates each rule against the current weights
    -> PASS/BREACH with measured value.
  - `OPTIMIZE` -> translates each rule into an optimizer bound or
    constraint.

"One definition. A compliance report and an optimization constraint
set that cannot drift apart, because there is nothing to keep in
sync." This module builds exactly that shared object model, and both
consumer-facing methods on it — nothing more.

--- Scope: what this ticket is, and is not -----------------------------

This ticket builds only the shared `MandateRule`/`MandateSpec` object
model and proves, at the single-rule level, that one rule genuinely
produces both consumer-facing outputs. It deliberately does NOT build:

  - A YAML loader for `config/mandates.yaml`, or rule-digest derivation
    (ticket 3.2).
  - The full `CHECK_MANDATE` stage: aggregating multiple rules into one
    `ComplianceReport`, detecting rules referencing tickers absent from
    the universe, or the deterministic contradiction scan (ticket 3.3,
    and STAGE 6's own 3.7a/3.7b/3.7c).
  - The actual SLSQP optimizer / `scipy.optimize` wiring (ticket 3.4) —
    this module has no dependency on `scipy` at all.
  - Merging **multiple** rules' bound contributions into one final
    `(lower, upper)` bound per ticker for a real solver call (ticket
    3.5). `MandateRule.bound_contribution` below produces exactly one
    rule's own isolated contribution — combining several rules'
    contributions into a single per-ticker bound array is explicitly
    ticket 3.5's job, not this one's.
  - Post-solve verification (ticket 3.6).

--- Supported rule grammar for MVP A (TECH_SPEC.md §3.3) ----------------

    mandates:
      balanced-mandate-v1:
        rules:
          - id: MAX_POSITION
            type: position_upper_bound
            limit: 0.25
            applies_to: "*"
          - id: MIN_POSITION
            type: position_lower_bound
            limit: 0.00
            applies_to: "*"

Exactly two rule types (`position_upper_bound`, `position_lower_bound`),
each with a per-ticker or wildcard (`"*"`) scope. TECH_SPEC.md §3.3:
"This bounded grammar is what makes the deterministic contradiction
detection in §4 STAGE 6 exact rather than aspirational." — a closed,
finite grammar, hence `RuleType` is an `enum.Enum`, not a validated
string, mirroring `domain/quality.py`'s `CheckStatus` precedent for
"a named, typed value rather than a magic literal sprinkled through
calling code."

--- Design: `limit` is left permissive, not constrained to [0.0, 1.0] --

A position bound conceptually lives in `[0.0, 1.0]` for a long-only
single-asset weight in the ordinary case. But this dataclass does not
enforce that range: `position_lower_bound` with `limit=0.0` (TECH_SPEC's
own `MIN_POSITION` example) is exactly the long-only floor, and a
future mandate might reasonably express a `position_upper_bound` with
`limit > 1.0` to mean "no effective cap" for a specific ticker, or a
`position_lower_bound` with a negative `limit` if this grammar is ever
extended to short positions — neither is this MVP's concern to
pre-judge. What *is* validated is that a bound cannot be self-defeating
in a way no legitimate configuration could ever intend:  a negative
`position_upper_bound` limit would make every conceivable long-only
weight (which is always `>= 0`) breach it unconditionally, and a
`position_lower_bound` limit above `1.0` would make every conceivable
fully-invested single weight (which is always `<= 1.0`) breach it
unconditionally. Both are rejected in `__post_init__` as malformed
configuration, not merely "a strict rule" — see the exact bounds below.

--- Design: `RuleType` naming -------------------------------------------

`RuleStatus` (PASS/BREACH) is a new, distinct enum from
`domain/quality.py`'s `CheckStatus` (PASS/WARN/FAIL) — TECH_SPEC.md
§3.3 states mandate rules resolve to "PASS/BREACH", a strictly binary
outcome unlike STAGE 2's three-valued severity ordering. They belong to
different stages/subsystems and are not interchangeable, so this module
does not reuse `CheckStatus` for a concept it was not built to express.

--- Design: boundary convention (`<`/`<=`) -------------------------------

`position_upper_bound`: breaches strictly ABOVE the limit
(`weight > limit`) — a weight sitting exactly *at* the limit is
compliant ("no more than 25%" permits exactly 25%).
`position_lower_bound`: breaches strictly BELOW the limit
(`weight < limit`) — a weight sitting exactly *at* the limit is
compliant ("no less than 0%" permits exactly 0%, matching TECH_SPEC's
own `MIN_POSITION`/`limit: 0.00` example, which must not itself always
breach at the long-only floor). Both conventions treat "at the limit"
as compliant — the limit is the edge of the allowed region, not the
first disallowed value, mirroring `domain/quality.py`'s own documented
`>`/`>=` convention discipline (each check function states, precisely,
which side of its own threshold is compliant).

--- Design: wildcard rules are per-position, not aggregate --------------

TECH_SPEC.md's own `MAX_POSITION`/`MIN_POSITION` example
(`limit: 0.25`/`limit: 0.00` applied to `"*"`) reads "no single position
exceeds 25%" / "no position is negative" — a per-position cap/floor
applied uniformly to every ticker independently, never a portfolio-wide
summed constraint. `.evaluate(...)` for a wildcard rule therefore checks
every ticker currently in the given `Weights` individually against the
same bound, and reports every breaching ticker — never only the worst
one — mirroring `domain/quality.py`'s `affected_tickers` convention.

--- Design: absent ticker raises, never silently PASS/BREACH -----------

`.evaluate(...)` for a specific-ticker rule whose `applies_to` names a
ticker absent from the given `Weights` raises `RuleTickerNotFound` —
never silently treated as PASS or as BREACH by default. This mirrors
`domain/portfolio.py`'s `Weights.for_universe`/`UniverseMismatch`
pattern: a rule that cannot actually be evaluated against the given
weights must fail loudly (TECH_SPEC.md §9), not report a fabricated
verdict. `UniverseMismatch` itself is not reused here — it specifically
describes a *construction*-time universe/label mismatch on `Weights`
itself, a different situation from "this rule's own single named ticker
happens to be absent from an already-valid `Weights` object being
evaluated" — so a new, distinctly-named exception is introduced instead
of overloading `UniverseMismatch`'s existing, narrower meaning.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum

from portfolio_decision_engine.domain.portfolio import Weights

WILDCARD_SCOPE = "*"


class RuleType(Enum):
    """The MVP-A rule grammar — TECH_SPEC.md §3.3's "bounded grammar".

    Exactly two members, matching the YAML `type:` values verbatim.
    Deliberately closed/finite (not open to arbitrary strings) — this is
    what TECH_SPEC.md §3.3 means by "this bounded grammar is what makes
    the deterministic contradiction detection in §4 STAGE 6 exact rather
    than aspirational."
    """

    POSITION_UPPER_BOUND = "position_upper_bound"
    POSITION_LOWER_BOUND = "position_lower_bound"


class RuleStatus(Enum):
    """A single `MandateRule` evaluation's binary outcome — TECH_SPEC.md §3.3.

    Distinct from `domain/quality.py`'s three-valued `CheckStatus`
    (PASS/WARN/FAIL) — mandate rules are strictly binary per TECH_SPEC's
    own "PASS/BREACH" wording. Not reused/conflated with `CheckStatus`;
    they belong to different stages/subsystems.
    """

    PASS = "PASS"
    BREACH = "BREACH"


class RuleTickerNotFound(KeyError):
    """A specific-ticker `MandateRule` was evaluated against `Weights` lacking that ticker.

    Raised by `MandateRule.evaluate(weights)` when `applies_to` names a
    single ticker (not the `"*"` wildcard) that is not present in
    `weights`. Never silently treated as PASS or BREACH — a rule that
    cannot actually be evaluated against the given weights must fail
    loudly (TECH_SPEC.md §9), mirroring
    `domain/portfolio.py`'s `Weights.for_universe`/`UniverseMismatch`
    construction-time pattern, applied here to evaluation time instead.
    """


@dataclass(frozen=True)
class RuleEvaluation:
    """One `MandateRule.evaluate(...)` outcome — the `CHECK_MANDATE` consumer's output shape.

    - `rule_id`: the `MandateRule.id` this evaluation belongs to.
    - `status`: `RuleStatus.PASS` if no ticker this rule evaluated
      breached its bound, else `RuleStatus.BREACH`.
    - `measured_value`: `{ticker: measured weight}` for **every** ticker
      this rule actually evaluated — a single entry for a specific-ticker
      rule, one entry per ticker in `weights` for a wildcard rule. Never
      omits a ticker the rule actually evaluated, mirroring
      `domain/quality.py`'s `CheckResult.measured_value` "never silently
      drop a ticker" discipline.
    - `limit`: the bound this evaluation was decided against (a plain
      float, not a re-derivable reference, mirroring
      `CheckResult.threshold`).
    - `affected_tickers`: the sorted, deduplicated tuple of every ticker
      whose measured weight breached `limit` — empty for a PASS, and
      never collapsed to only the worst offender.
    """

    rule_id: str
    status: RuleStatus
    measured_value: Mapping[str, float]
    limit: float
    affected_tickers: tuple[str, ...]

    def __post_init__(self) -> None:
        if len(set(self.affected_tickers)) != len(self.affected_tickers):
            raise ValueError(
                f"RuleEvaluation({self.rule_id!r}).affected_tickers contains a "
                f"duplicate: {self.affected_tickers!r}"
            )
        if tuple(sorted(self.affected_tickers)) != tuple(self.affected_tickers):
            raise ValueError(
                f"RuleEvaluation({self.rule_id!r}).affected_tickers must be sorted "
                f"(TECH_SPEC.md §7 determinism convention), got "
                f"{self.affected_tickers!r}"
            )
        if bool(self.affected_tickers) and self.status is RuleStatus.PASS:
            raise ValueError(
                f"RuleEvaluation({self.rule_id!r}) is PASS but names "
                f"affected_tickers={self.affected_tickers!r} -- a PASS must "
                "never carry an affected ticker"
            )
        if not self.affected_tickers and self.status is RuleStatus.BREACH:
            raise ValueError(
                f"RuleEvaluation({self.rule_id!r}) is BREACH but names no "
                "affected_tickers -- a BREACH must name at least one"
            )


@dataclass(frozen=True)
class MandateRule:
    """One mandate rule — declared once, consumed by both `CHECK_MANDATE` and `OPTIMIZE`.

    TECH_SPEC.md §3.3: "The same objects are consumed by two stages ...
    One definition. A compliance report and an optimization constraint
    set that cannot drift apart, because there is nothing to keep in
    sync." `.evaluate(...)` and `.bound_contribution(...)` are both
    methods on this one instance, reading the same `type`/`limit`/
    `applies_to` fields — there is no second, independently-maintained
    representation for either consumer to drift from.

    - `id`: a non-empty, unique-within-its-`MandateSpec` identifier
      (e.g. `"MAX_POSITION"`).
    - `type`: `RuleType.POSITION_UPPER_BOUND` or
      `RuleType.POSITION_LOWER_BOUND`.
    - `limit`: the bound value. See this module's docstring for why this
      is not constrained to `[0.0, 1.0]`, and what narrower malformed-
      configuration cases are still rejected below.
    - `applies_to`: either a specific ticker symbol, or the literal
      wildcard string `"*"` (`WILDCARD_SCOPE`).
    """

    id: str
    type: RuleType
    limit: float
    applies_to: str

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("MandateRule.id must be non-empty")
        if not self.applies_to.strip():
            raise ValueError(
                f"MandateRule({self.id!r}).applies_to must be non-empty "
                f'(use {WILDCARD_SCOPE!r} for the wildcard scope)'
            )
        # A negative position_upper_bound limit would make every
        # conceivable long-only weight (always >= 0) breach it
        # unconditionally — malformed configuration, not merely strict.
        if self.type is RuleType.POSITION_UPPER_BOUND and self.limit < 0.0:
            raise ValueError(
                f"MandateRule({self.id!r}): position_upper_bound limit must be "
                f">= 0.0 (a negative upper bound breaches every long-only "
                f"weight unconditionally), got {self.limit!r}"
            )
        # A position_lower_bound limit above 1.0 would make every
        # conceivable fully-invested single weight (always <= 1.0)
        # breach it unconditionally — likewise malformed, not merely
        # strict.
        if self.type is RuleType.POSITION_LOWER_BOUND and self.limit > 1.0:
            raise ValueError(
                f"MandateRule({self.id!r}): position_lower_bound limit must be "
                f"<= 1.0 (a lower bound above 1.0 breaches every "
                f"fully-invested weight unconditionally), got {self.limit!r}"
            )

    @property
    def is_wildcard(self) -> bool:
        """Whether this rule applies to every ticker (`applies_to == "*"`)."""
        return self.applies_to == WILDCARD_SCOPE

    # --- Consumer 1: CHECK_MANDATE -------------------------------------

    def evaluate(self, weights: Weights) -> RuleEvaluation:
        """Evaluate this rule against `weights` — the `CHECK_MANDATE` consumer.

        Specific-ticker rule (`applies_to` names one ticker): checks that
        one ticker's weight against `limit`. Raises `RuleTickerNotFound`
        if the named ticker is not present in `weights` — never silently
        PASS or BREACH by default (see this module's docstring).

        Wildcard rule (`applies_to == "*"`): checks **every** ticker
        currently in `weights` individually against the same bound (a
        per-position cap/floor, not an aggregate constraint — see this
        module's docstring). Reports every breaching ticker.

        Boundary convention (see this module's docstring for the full
        reasoning): `position_upper_bound` breaches on `weight > limit`;
        `position_lower_bound` breaches on `weight < limit`. A weight
        exactly at the limit is always compliant.
        """
        if self.is_wildcard:
            tickers = weights.tickers
        else:
            if self.applies_to not in weights:
                raise RuleTickerNotFound(
                    f"MandateRule({self.id!r}) applies_to={self.applies_to!r}, "
                    f"which is not present in the given Weights "
                    f"(tickers={weights.tickers!r})"
                )
            tickers = (self.applies_to,)

        measured: dict[str, float] = {}
        affected: list[str] = []
        for ticker in tickers:
            weight = weights[ticker]
            measured[ticker] = weight
            if self._breaches(weight):
                affected.append(ticker)

        status = RuleStatus.BREACH if affected else RuleStatus.PASS
        return RuleEvaluation(
            rule_id=self.id,
            status=status,
            measured_value=measured,
            limit=self.limit,
            affected_tickers=tuple(sorted(affected)),
        )

    def _breaches(self, weight: float) -> bool:
        """Whether `weight` breaches this rule's bound, per this module's boundary convention."""
        if self.type is RuleType.POSITION_UPPER_BOUND:
            return weight > self.limit
        return weight < self.limit  # RuleType.POSITION_LOWER_BOUND

    # --- Consumer 2: OPTIMIZE -------------------------------------------

    def bound_contribution(
        self, universe: tuple[str, ...]
    ) -> Mapping[str, tuple[float | None, float | None]]:
        """This one rule's own `(lower, upper)` bound contribution — the `OPTIMIZE` consumer.

        For every ticker in `universe`, states the `(lower, upper)` bound
        this rule alone contributes: `None` for the side this rule's
        `type` does not constrain, and `(None, None)` for any ticker
        `applies_to` does not cover. A specific-ticker rule contributes a
        real bound only for its own ticker; a wildcard rule contributes
        the same bound to every ticker in `universe`.

        **Deliberately not done here**: merging **multiple** rules'
        contributions into one final bound per ticker (e.g. an
        upper-bound rule and a lower-bound rule both applying to the same
        ticker) is ticket 3.5's job. This method produces one rule's own
        isolated contribution only — it does not know about, and does not
        merge with, any other `MandateRule`.
        """
        lower = self.limit if self.type is RuleType.POSITION_LOWER_BOUND else None
        upper = self.limit if self.type is RuleType.POSITION_UPPER_BOUND else None
        constrained_bound = (lower, upper)
        empty_bound: tuple[float | None, float | None] = (None, None)

        if self.is_wildcard:
            return {ticker: constrained_bound for ticker in universe}
        return {
            ticker: (constrained_bound if ticker == self.applies_to else empty_bound)
            for ticker in universe
        }


@dataclass(frozen=True)
class MandateSpec:
    """A named bundle of `MandateRule`s — "the one object" TECH_SPEC.md §3.3 celebrates.

    - `mandate_id`: the mandate's own identifier (e.g. `"balanced-mandate-v1"`).
    - `rules`: the rules making up this mandate. Rule `id`s must be
      unique within one `MandateSpec` — never two rules silently sharing
      an id, mirroring this codebase's general anti-silent-ambiguity
      discipline (e.g. `CheckResult.affected_tickers`'s own
      no-duplicate invariant).
    """

    mandate_id: str
    rules: tuple[MandateRule, ...]

    def __post_init__(self) -> None:
        if not self.mandate_id.strip():
            raise ValueError("MandateSpec.mandate_id must be non-empty")
        ids = [rule.id for rule in self.rules]
        if len(set(ids)) != len(ids):
            duplicates = sorted({rule_id for rule_id in ids if ids.count(rule_id) > 1})
            raise ValueError(
                f"MandateSpec({self.mandate_id!r}): rule ids must be unique, "
                f"found duplicate(s) {duplicates!r} in {ids!r}"
            )
