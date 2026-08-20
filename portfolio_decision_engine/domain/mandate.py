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

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Any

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


# =============================================================================
# BUILD_BACKLOG.md ticket 3.2 — pure parsing + rule-digest derivation
# =============================================================================
#
# Everything below this line is ticket 3.2's addition. Nothing above this
# point (RuleType, RuleStatus, RuleTickerNotFound, RuleEvaluation,
# MandateRule, MandateSpec) is modified by it.
#
# --- Scope: what "malformed rule parameters" means in *this* ticket ------
#
# TECH_SPEC.md §4 STAGE 1 INGEST's own FAILURE CONDITION names two things
# together: "unknown mandate id * malformed rule parameters (e.g. a lower
# bound above an upper bound for the same scope)". The *loader's* half —
# an unknown mandate id — is `adapters/mandates.py`'s `UnknownMandateError`
# (this ticket). The *parenthetical example* the FAILURE CONDITION gives —
# "a lower bound above an upper bound for the same scope" — is a CROSS-RULE
# contradiction between two individually well-formed rules (e.g. MAX with
# limit=0.10 and MIN with limit=0.20 for the same applies_to), which
# `MandateRule.__post_init__` cannot detect by construction (it only
# validates one rule in isolation). BUILD_BACKLOG.md ticket 3.7a is
# explicitly and separately scoped to exactly this: "Deterministic
# contradiction detection over the supported grammar: inverted bounds *
# Sigma(lower bounds) > 1 * Sigma(upper bounds) < 1 ... Runs in
# CHECK_MANDATE, before any solve" (its own acceptance criterion, AC-8,
# names the same "inverted bounds" case verbatim). Detecting it here too
# would duplicate 3.7a's own explicitly-scoped deliverable and pre-empt
# its "runs in CHECK_MANDATE" placement. This ticket's own "malformed rule
# parameters" therefore means the narrower, genuinely-this-ticket's-job
# case: a mapping whose *shape* does not describe a valid rule at all --
# a missing key, an unrecognised `type` string outside the closed
# `RuleType` grammar, a non-numeric `limit`, `rules` not being a sequence,
# etc. Each such structural defect raises `MalformedMandateConfigError`
# below. A single rule's own internally-contradictory field (e.g. a
# negative position_upper_bound limit) is still caught by
# `MandateRule.__post_init__` exactly as ticket 3.1 already built it --
# this parser lets that `ValueError` surface, wrapped with the mandate id
# and offending rule id for context.
#
# --- Design: digest is order-INSENSITIVE ----------------------------------
#
# `mandate_rule_digest` sorts each rule's canonical string representation
# before hashing. Two rules evaluate independently of each other (see this
# module's own "wildcard rules are per-position, not aggregate" design
# note above) -- nothing about this grammar's *effective meaning* depends
# on the order rules happen to be listed in the YAML file. Reordering the
# same rules in `config/mandates.yaml` is therefore treated as the *same*
# mandate policy and produces the *same* digest -- proven directly by
# `test_mandate.py`'s dedicated order-insensitivity test. The digest still
# changes if any rule's own `id`/`type`/`limit`/`applies_to` changes, or if
# a rule is added/removed, since those change the sorted string set itself.


class MalformedMandateConfigError(ValueError):
    """A mandate mapping's shape does not describe a valid `MandateRule`/`MandateSpec`.

    Raised by `mandate_spec_from_mapping` for a structural defect in an
    already-parsed mandate mapping -- a missing required key, a `rules`
    value that is not a sequence, a `type` string outside the closed
    `RuleType` grammar, or a non-numeric `limit`. See this module's own
    "Scope: what 'malformed rule parameters' means in *this* ticket" note
    above for why cross-rule contradictions (e.g. an inverted bound
    between two individually well-formed rules) are deliberately NOT
    raised here -- that is BUILD_BACKLOG.md ticket 3.7a's own,
    separately-scoped deliverable.

    A single rule's own internally-contradictory field (e.g. a negative
    `position_upper_bound` limit) is raised as a plain `ValueError` by
    `MandateRule.__post_init__` itself (ticket 3.1, unmodified) -- this
    parser does not re-wrap that specific case, so callers catching
    `MalformedMandateConfigError` alone will not catch it; TECH_SPEC.md §9
    already treats `ValueError` broadly as this codebase's general
    malformed-configuration signal, and both are subclasses of it.
    """


_RULE_TYPE_BY_VALUE: Mapping[str, RuleType] = {member.value: member for member in RuleType}


def _require_mapping(value: Any, *, what: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise MalformedMandateConfigError(f"{what} must be a mapping, got {type(value).__name__}")
    return value


def _parse_rule(raw_rule: Any, *, mandate_id: str, index: int) -> MandateRule:
    """Parse one already-loaded rule mapping into a `MandateRule`.

    Raises `MalformedMandateConfigError` for a structural defect (missing
    key, wrong shape, unrecognised `type` string, non-numeric `limit`).
    Lets `MandateRule.__post_init__`'s own `ValueError` (a single rule's
    internally-contradictory field, e.g. a negative upper-bound limit)
    propagate as-is -- see this module's docstring section above.
    """
    context = f"MandateSpec({mandate_id!r}) rules[{index}]"
    rule_mapping = _require_mapping(raw_rule, what=context)

    missing = [key for key in ("id", "type", "limit", "applies_to") if key not in rule_mapping]
    if missing:
        raise MalformedMandateConfigError(
            f"{context} is missing required key(s) {sorted(missing)!r}: {rule_mapping!r}"
        )

    raw_id = rule_mapping["id"]
    if not isinstance(raw_id, str):
        raise MalformedMandateConfigError(f"{context}.id must be a string, got {raw_id!r}")

    raw_type = rule_mapping["type"]
    if not isinstance(raw_type, str) or raw_type not in _RULE_TYPE_BY_VALUE:
        raise MalformedMandateConfigError(
            f"{context}.type must be one of {sorted(_RULE_TYPE_BY_VALUE)!r}, got {raw_type!r}"
        )
    rule_type = _RULE_TYPE_BY_VALUE[raw_type]

    raw_limit = rule_mapping["limit"]
    if isinstance(raw_limit, bool) or not isinstance(raw_limit, (int, float)):
        raise MalformedMandateConfigError(
            f"{context}.limit must be numeric, got {raw_limit!r} ({type(raw_limit).__name__})"
        )

    raw_applies_to = rule_mapping["applies_to"]
    if not isinstance(raw_applies_to, str):
        raise MalformedMandateConfigError(
            f"{context}.applies_to must be a string, got {raw_applies_to!r}"
        )

    try:
        return MandateRule(
            id=raw_id, type=rule_type, limit=float(raw_limit), applies_to=raw_applies_to
        )
    except ValueError as exc:
        # A single rule's own internally-contradictory field
        # (MandateRule.__post_init__, ticket 3.1) -- re-raised with the
        # mandate/rule context prepended, not swallowed or reclassified.
        raise ValueError(f"{context}: {exc}") from exc


def mandate_spec_from_mapping(mandate_id: str, mapping: Any) -> MandateSpec:
    """Parse one already-loaded mandate mapping (e.g. `{"rules": [...]}`) into a `MandateSpec`.

    Pure parsing -- no file I/O, no `yaml` import, consistent with
    `domain/`'s layering (TECH_SPEC.md §3.1, enforced by
    `test_import_boundary.py`). `mapping` is exactly the value found
    under `mandates: <mandate_id>:` in the already-`yaml.safe_load`ed
    config structure that `adapters/mandates.py` reads from disk; this
    function never touches a real file and is fully testable against a
    plain in-memory `dict`.

    Raises `MalformedMandateConfigError` if `mapping` is not a mapping, if
    its `rules` key is missing or not a sequence, or if any individual
    rule entry has the wrong shape (see this module's own scope note
    above for exactly what counts as "malformed" here vs. ticket 3.7a's
    separate cross-rule contradiction detection). Lets a single rule's own
    `MandateRule.__post_init__` `ValueError` propagate (wrapped with
    mandate/rule context). Delegates rule-id-uniqueness and mandate-id
    non-emptiness to `MandateSpec.__post_init__` itself (ticket 3.1,
    unmodified) -- not re-validated here.
    """
    mandate_mapping = _require_mapping(mapping, what=f"MandateSpec({mandate_id!r})")

    if "rules" not in mandate_mapping:
        raise MalformedMandateConfigError(
            f"MandateSpec({mandate_id!r}) mapping is missing required key 'rules': "
            f"{mandate_mapping!r}"
        )
    raw_rules = mandate_mapping["rules"]
    if not isinstance(raw_rules, Sequence) or isinstance(raw_rules, (str, bytes)):
        raise MalformedMandateConfigError(
            f"MandateSpec({mandate_id!r}).rules must be a sequence of rule mappings, "
            f"got {type(raw_rules).__name__}"
        )

    rules = tuple(
        _parse_rule(raw_rule, mandate_id=mandate_id, index=index)
        for index, raw_rule in enumerate(raw_rules)
    )
    return MandateSpec(mandate_id=mandate_id, rules=rules)


# =============================================================================
# BUILD_BACKLOG.md ticket 3.3 -- ComplianceReport / evaluate_mandate
# =============================================================================
#
# TECH_SPEC.md §4 STAGE 5 CHECK MANDATE. Acceptance criterion: "Rules
# evaluate correctly against hand-checked weights."
#
# Everything below this line is ticket 3.3's addition. Nothing above this
# point (RuleType, RuleStatus, RuleTickerNotFound, RuleEvaluation,
# MandateRule, MandateSpec, MalformedMandateConfigError,
# mandate_spec_from_mapping, mandate_rule_digest) is modified by it.
#
# --- Scope: what this ticket is, and is not -------------------------------
#
# Ticket 3.1 already built the single-rule outcome (`MandateRule.evaluate`
# -> `RuleEvaluation`). This ticket's own job is narrower than STAGE 5's
# full contract: bundle every rule's own already-working evaluation into
# one whole-mandate report for a given `(MandateSpec, Weights)` pair --
# mirroring this codebase's established "bundle every individual result
# into one report" pattern (`domain/quality.py`'s `CheckResult`/
# `DataQualityReport`, ticket 2.5; `TickerCoverage`/`HistoryCoverageReport`,
# ticket 2.7). It deliberately does NOT build:
#
#   - The deterministic contradiction scan ("inverted bounds *
#     Sigma(lower bounds) > 1 * Sigma(upper bounds) < 1") -- STAGE 6,
#     BUILD_BACKLOG.md ticket 3.7a, explicitly and separately scoped.
#   - A distinct `MandateFeasibilityFlag` concept. BUILD_BACKLOG.md's own
#     later tickets (3.7a "detect rules referencing unknown tickers /
#     contradiction scan", 3.7b "general infeasibility reporting -- where
#     the SOLVER reports infeasible", 3.7c "no silent relaxation") tie
#     "feasibility" specifically to the deterministic contradiction scan
#     and the solver's own outcome (ticket 3.4+), not to plain per-rule
#     compliance evaluation against one already-known `Weights` instance.
#     There is nothing solver- or contradiction-shaped for THIS ticket's
#     own narrow scope to flag: evaluating already-fixed weights against a
#     rule set answers "is this portfolio compliant", never "does a
#     compliant portfolio exist at all" (that second question is what
#     `MandateFeasibilityFlag` is actually for, per STAGE 5's OUTPUT row
#     naming it separately from `ComplianceReport`). No feasibility flag
#     is added here; a future STAGE 5 pipeline ticket that also owns
#     3.7a/3.4 is where that concept genuinely belongs.
#   - The full STAGE 5 pipeline stage (`pipeline/` remains untouched) --
#     no `StageResult`, no stage wiring.
#
# --- Design: RuleTickerNotFound is left to PROPAGATE, not caught here -----
#
# TECH_SPEC.md §4 STAGE 5's own FAILURE CONDITION treats "a rule
# references a ticker or group absent from the universe" as a FAIL for
# the *whole* CHECK_MANDATE stage, not a per-rule BREACH. `evaluate_mandate`
# below does not catch `MandateRule.evaluate`'s own `RuleTickerNotFound`
# (ticket 3.1, unmodified) -- it lets it propagate uncaught. A future
# STAGE 5 pipeline ticket is responsible for catching it and converting it
# into `StageResult(FAIL, ...)`. This is the narrower, more conservative
# of the two reasonable designs (the other being: catch it and represent
# it structurally inside `ComplianceReport` itself, distinct from an
# ordinary BREACH). Reasons for choosing propagation, specifically at
# this ticket's own scope:
#
#   1. This ticket's own acceptance criterion is narrowly "rules evaluate
#      correctly against hand-checked weights" -- not "STAGE 5's full
#      failure taxonomy is implemented". Building a second, novel
#      failure-representation shape inside `ComplianceReport` to carry a
#      FAIL that is not itself a rule outcome would be scope beyond what
#      an "S"-effort ticket's own AC asks for.
#   2. It is consistent with ticket 3.1's own already-reviewed precedent:
#      `RuleTickerNotFound`'s docstring is explicit that a rule which
#      "cannot actually be evaluated against the given weights must fail
#      loudly ... not report a fabricated verdict" -- inventing a
#      structural "this rule silently didn't evaluate" field inside a
#      report that otherwise always carries genuine PASS/BREACH verdicts
#      would itself be a step toward exactly the fabricated-verdict
#      pattern that exception was built to prevent.
#   3. It keeps the STAGE 5 FAIL/WARN distinction where TECH_SPEC.md §4
#      already draws it: FAIL is a whole-stage outcome (a `StageResult`
#      concept that does not exist in `domain/` yet -- `pipeline/` is
#      still an untouched placeholder), whereas everything
#      `ComplianceReport` carries below is a WARN-shaped, per-rule
#      PASS/BREACH outcome. Mixing a stage-level FAIL signal into a
#      report type that has no stage-level vocabulary yet would pre-empt
#      that future ticket's own design, not merely implement it early.
#
# Proven directly by `test_mandate.py`'s
# `test_evaluate_mandate_lets_rule_ticker_not_found_propagate_uncaught`.


@dataclass(frozen=True)
class ComplianceReport:
    """One `MandateSpec`'s worth of `RuleEvaluation`s, for one specific `Weights` -- STAGE 5 OUTPUT.

    Mirrors `domain/quality.py`'s `DataQualityReport`/`HistoryCoverageReport`
    "bundle every individual result into one report" shape.

    - `mandate_id`: the `MandateSpec.mandate_id` this report was produced
      from.
    - `rule_digest`: `mandate_rule_digest(spec)` -- STAGE 5's own LOGGED
      clause names "mandate id and rule digest" together. Computed by
      `evaluate_mandate` via ticket 3.2's `mandate_rule_digest`, never
      re-derived independently here, so it cannot drift from the single
      canonical digest derivation.
    - `evaluations`: one `RuleEvaluation` per rule in the originating
      `MandateSpec.rules`, in the same order -- never omitting a rule,
      mirroring every prior `*Report` type's "never silently drop an
      entry" discipline in this codebase (`DataQualityReport.results`,
      `HistoryCoverageReport.coverage`).
    """

    mandate_id: str
    rule_digest: str
    evaluations: tuple[RuleEvaluation, ...]

    def __post_init__(self) -> None:
        if not self.mandate_id.strip():
            raise ValueError("ComplianceReport.mandate_id must be non-empty")
        if not self.rule_digest.strip():
            raise ValueError("ComplianceReport.rule_digest must be non-empty")
        rule_ids = [evaluation.rule_id for evaluation in self.evaluations]
        if len(set(rule_ids)) != len(rule_ids):
            duplicates = sorted({rid for rid in rule_ids if rule_ids.count(rid) > 1})
            raise ValueError(
                f"ComplianceReport({self.mandate_id!r}): evaluations' rule_ids "
                f"must be unique, found duplicate(s) {duplicates!r} in {rule_ids!r}"
            )

    @property
    def breach_count(self) -> int:
        """How many of `evaluations` are `RuleStatus.BREACH` -- `0` for a fully compliant one."""
        return sum(1 for evaluation in self.evaluations if evaluation.status is RuleStatus.BREACH)

    @property
    def is_compliant(self) -> bool:
        """Whether every rule in this report PASSed -- `breach_count == 0`."""
        return self.breach_count == 0

    def for_rule(self, rule_id: str) -> RuleEvaluation:
        """The single `RuleEvaluation` for `rule_id`. Raises `KeyError` if not present."""
        for evaluation in self.evaluations:
            if evaluation.rule_id == rule_id:
                return evaluation
        raise KeyError(f"no RuleEvaluation for rule_id={rule_id!r} in this ComplianceReport")


def evaluate_mandate(spec: MandateSpec, weights: Weights) -> ComplianceReport:
    """Evaluate every rule in `spec` against `weights` and bundle the results -- STAGE 5 PROCESS.

    Calls `MandateRule.evaluate(weights)` (ticket 3.1, unmodified) on
    every rule in `spec.rules`, in order, and bundles the results into a
    `ComplianceReport`. Never omits a rule: `len(result.evaluations) ==
    len(spec.rules)`, always.

    Does NOT catch `RuleTickerNotFound` -- see this module's own "Design:
    RuleTickerNotFound is left to PROPAGATE" note above for the full
    reasoning. A rule whose `applies_to` names a ticker absent from
    `weights` raises uncaught out of this function; a future STAGE 5
    pipeline ticket is responsible for catching it and converting it into
    `StageResult(FAIL, ...)`.
    """
    evaluations = tuple(rule.evaluate(weights) for rule in spec.rules)
    return ComplianceReport(
        mandate_id=spec.mandate_id,
        rule_digest=mandate_rule_digest(spec),
        evaluations=evaluations,
    )


# =============================================================================
# BUILD_BACKLOG.md ticket 3.5 -- merged per-ticker optimizer bounds
# =============================================================================
#
# TECH_SPEC.md §4 STAGE 6 OPTIMIZE PROCESS: "Translate rules into SLSQP
# bounds and constraints; solve the selected objective." Ticket 3.1's own
# `MandateRule.bound_contribution` produces exactly one rule's own isolated
# `(lower, upper)` contribution per ticker -- its own docstring is explicit
# that merging *multiple* rules' contributions into one final bound per
# ticker is "ticket 3.5's job, not this one's". This section is that job.
#
# Everything above this point (RuleType, RuleStatus, RuleTickerNotFound,
# RuleEvaluation, MandateRule, MandateSpec, MalformedMandateConfigError,
# mandate_spec_from_mapping, ComplianceReport, evaluate_mandate) is
# unmodified by this section.
#
# --- Scope: what this ticket is, and is not -------------------------------
#
# `merged_position_bounds` below is a narrow, mechanical, per-ticker merge:
# for each ticker independently, take the tightest (max) lower contribution
# and the tightest (min) upper contribution across every rule in a
# MandateSpec, defaulting to the implicit long-only box (0.0, 1.0) on
# whichever side no rule constrains. If that per-ticker merge alone
# discovers an inverted result (merged lower > merged upper for one
# ticker), it raises InvertedPositionBoundError immediately, naming that
# ticker and its conflicting values -- a narrow safety net that never
# silently hands scipy a broken bound.
#
# This is deliberately NOT ticket 3.7a's own, later, richer deliverable:
# BUILD_BACKLOG.md's ticket 3.7a row is "Deterministic contradiction
# detection over the supported grammar: inverted bounds * Sigma(lower
# bounds) > 1 * Sigma(upper bounds) < 1 ... Names the contradicting rules
# ... Runs in CHECK_MANDATE, before any solve." Three differences from
# this ticket's own narrower job, mirroring how ticket 3.2 similarly
# deferred a richer cross-rule check to 3.7a while still handling its own
# narrower structural-defect case directly (see this module's own
# "Scope: what 'malformed rule parameters' means in *this* ticket" note
# above):
#
#   1. 3.7a names the SPECIFIC contradicting rule ids (e.g. "MAX_TSLA and
#      MIN_TSLA conflict"). This function's own InvertedPositionBoundError
#      names only the offending ticker and the two merged numeric values it
#      computed -- it does not know, and does not attempt to reconstruct,
#      which individual rule(s) among possibly several contributed each
#      side of the merged bound. Attributing blame to specific rule ids is
#      explicitly 3.7a's own deliverable, not reproduced here.
#   2. 3.7a's other two contradiction classes (Sigma(lower bounds) > 1,
#      Sigma(upper bounds) < 1) are portfolio-wide, summed-across-all-
#      tickers properties -- they cannot even be expressed by a per-ticker
#      merge like this one, which reasons about one ticker in isolation at
#      a time. This function does not attempt them.
#   3. 3.7a's own placement is "runs in CHECK_MANDATE, before any solve" --
#      a dedicated pre-solve scan. This function's own
#      InvertedPositionBoundError is raised only incidentally, as a
#      by-product of computing bounds for the solver at OPTIMIZE time, not
#      as a substitute for 3.7a's dedicated pre-solve scan.
#
# --- Design: no separate constraint definition ----------------------------
#
# `merged_position_bounds` reads bounds exclusively via
# `MandateRule.bound_contribution` (ticket 3.1, unmodified) -- it never
# re-parses config/mandates.yaml, and never duplicates MandateRule's own
# id/type/limit/applies_to fields into a second, parallel
# bounds-configuration type. The MandateRule objects themselves remain the
# single source of truth for both CHECK_MANDATE's compliance evaluation
# (ticket 3.3) and this function's optimizer bounds -- TECH_SPEC.md §3.3's
# "one definition ... cannot drift apart" property, proven one level up
# from ticket 3.1's own single-rule proof.


class InvertedPositionBoundError(ValueError):
    """`merged_position_bounds` discovered `lower > upper` for one ticker after merging.

    Raised immediately when this per-ticker merge produces a broken bound
    for a ticker -- e.g. a MAX_POSITION rule with limit=0.10 and a
    MIN_POSITION rule with limit=0.20 both applying to the same ticker,
    merging to (0.20, 0.10). Names the offending ticker and both merged
    values.

    This is a narrow, mechanical safety net at the merge level only -- it
    never hands scipy a broken bound pretending it is fine -- and is NOT a
    substitute for BUILD_BACKLOG.md ticket 3.7a's own later, richer,
    whole-mandate contradiction scan, which names the *specific
    contradicting rules* and additionally covers the two sum-based
    contradiction classes this per-ticker merge cannot even detect. See
    this module's own "Scope: what this ticket is, and is not" note above
    for the full boundary between the two.
    """


def merged_position_bounds(
    spec: MandateSpec, universe: tuple[str, ...]
) -> Mapping[str, tuple[float, float]]:
    """Merge every rule in `spec.rules`'s own `bound_contribution` into one bound per ticker.

    For every ticker in `universe` (every ticker is guaranteed an entry --
    never silently dropped, mirroring this codebase's "never silently drop
    a ticker" discipline throughout):

      - merged lower = the MAXIMUM of every rule's non-`None` lower
        contribution for that ticker (the tightest/highest floor any rule
        demands), defaulting to `0.0` (the implicit long-only floor) if no
        rule constrains the lower side for that ticker at all.
      - merged upper = the MINIMUM of every rule's non-`None` upper
        contribution for that ticker (the tightest/lowest ceiling any rule
        demands), defaulting to `1.0` (the implicit fully-invested
        ceiling) if no rule constrains the upper side for that ticker at
        all.

    Raises `InvertedPositionBoundError` immediately if the merged result
    for any ticker has `lower > upper` -- see that exception's own
    docstring, and this module's "Scope: what this ticket is, and is not"
    note above, for exactly how narrow this safety net is relative to
    ticket 3.7a's later, richer contradiction scan.

    Reads bounds exclusively via `MandateRule.bound_contribution` (ticket
    3.1, unmodified) -- see this module's "Design: no separate constraint
    definition" note above. `spec.rules == ()` (no rules at all) is a
    legitimate input: every ticker merges to the implicit `(0.0, 1.0)` box.
    """
    merged: dict[str, tuple[float, float]] = {}
    for ticker in universe:
        lower_contributions: list[float] = []
        upper_contributions: list[float] = []
        for rule in spec.rules:
            rule_lower, rule_upper = rule.bound_contribution(universe)[ticker]
            if rule_lower is not None:
                lower_contributions.append(rule_lower)
            if rule_upper is not None:
                upper_contributions.append(rule_upper)

        lower = max(lower_contributions) if lower_contributions else 0.0
        upper = min(upper_contributions) if upper_contributions else 1.0

        if lower > upper:
            raise InvertedPositionBoundError(
                f"merged_position_bounds({spec.mandate_id!r}): ticker {ticker!r} merges to "
                f"an inverted bound (lower={lower!r} > upper={upper!r}) -- at least two "
                "rules in this MandateSpec jointly contradict each other for this ticker. "
                "See InvertedPositionBoundError's own docstring: this is a narrow merge-level "
                "safety net, not ticket 3.7a's richer, rule-naming contradiction scan."
            )

        merged[ticker] = (lower, upper)

    return merged


def mandate_rule_digest(spec: MandateSpec) -> str:
    """A stable SHA-256 hex digest of `spec`'s rules -- TECH_SPEC.md §6.1's `mandate_rule_digest`.

    Deterministic across repeated calls and across process runs: built
    from `hashlib.sha256` over an explicit, content-derived string
    representation of every rule (never Python's randomized-per-process
    built-in `hash()`), mirroring `adapters/cache.py`'s own
    `hashlib.sha256(raw.encode("utf-8")).hexdigest()` precedent.

    Order-INSENSITIVE by design (see this module's own design note above):
    each rule is serialised to `"id=...|type=...|limit=...|applies_to=..."`
    and the resulting strings are sorted before joining and hashing, so
    reordering the same set of rules never changes the digest. The digest
    changes if any one rule's `id`/`type`/`limit`/`applies_to` changes, or
    if a rule is added or removed, and is identical for two independently
    constructed `MandateSpec`s with identical rule content regardless of
    construction order.
    """
    rule_reprs = sorted(
        f"id={rule.id}|type={rule.type.value}|limit={rule.limit!r}|applies_to={rule.applies_to}"
        for rule in spec.rules
    )
    raw = "\n".join(rule_reprs)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
