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


# =============================================================================
# BUILD_BACKLOG.md ticket 3.7c -- revision: reachable-universe validation
# =============================================================================
#
# A blind review of this ticket's first round found a genuine, BLOCKING gap
# neither that round's own audit (this module's "Item 1" docstring section
# in `tests/test_invariant_no_silent_mandate_relaxation.py`, since corrected)
# nor `MandateRule.bound_contribution` itself ever checked: a `MandateRule`
# whose `applies_to` names a specific ticker that is not a member of
# `universe` AT ALL (not merely a ticker `bound_contribution` does not
# constrain for THIS rule -- genuinely absent from `universe` itself)
# contributes `(None, None)` for every ticker `bound_contribution` is asked
# about, silently. Every consumer of `bound_contribution` --
# `_merge_one_ticker`, and transitively `merged_position_bounds`,
# `_scan_inverted_bounds`, `_scan_sum_bounds`, `scan_for_contradictions` --
# then proceeds as if that rule had never been declared at all, with no
# exception and no signal of any kind. Contrast this with
# `MandateRule.evaluate`'s own `RuleTickerNotFound` (this module's
# CHECK_MANDATE-side consumer), which already raises loudly for exactly this
# defect class -- a specific-ticker rule whose ticker is absent, there from
# a `Weights` object, here from a `universe` tuple. No analogous raise
# existed anywhere on the OPTIMIZE side before this revision.
#
# `RuleTickerNotInUniverse` and `_validate_rules_reference_universe` below
# close that gap. They are deliberately NOT a change to
# `MandateRule.bound_contribution` itself (ticket 3.1, already reviewed
# several times over across this session's various tickets touching this
# module) -- that method's own narrow, unmodified contract is "what does
# this rule contribute to each ticker in the *given* universe", which is
# not itself wrong. The missing property, "is every rule's own applies_to
# actually IN that universe at all", is a property of the `(spec,
# universe)` PAIR as a whole, not of `bound_contribution`'s own per-ticker
# logic -- so it is validated once, up front, by a small, separate
# function, called at the top of both `merged_position_bounds` and
# `scan_for_contradictions` (rather than folded into `_merge_one_ticker`
# itself, which is called once PER TICKER by both of those functions and
# would otherwise re-run, and re-raise, the identical whole-spec check once
# per ticker for no benefit). This keeps `_merge_one_ticker`'s own
# per-ticker contract exactly as ticket 3.5/3.7a already built and reviewed
# it, while still guaranteeing both of its public callers are covered by
# one shared check that cannot drift between them.
#
# A new, narrowly-named exception (`RuleTickerNotInUniverse`), not a reuse
# of `RuleTickerNotFound`, is introduced: both describe "a rule names a
# ticker not available in this context", but the contexts are genuinely
# different data shapes -- `RuleTickerNotFound` is raised by
# `MandateRule.evaluate` against a `Weights` object (an already-*measured*
# portfolio, evaluation time), while `RuleTickerNotInUniverse` is raised
# here against a `universe: tuple[str, ...]` (an *investable set of
# tickers*, no weights involved at all, bound-construction time). Reusing
# `RuleTickerNotFound` for both would make a `except RuleTickerNotFound:`
# handler written for one context silently also catch the other, genuinely
# different, failure -- keeping them distinct exception types (both,
# however, `KeyError` subclasses, mirroring `RuleTickerNotFound`'s own
# choice of base class for "a name that should have been a valid key,
# wasn't") preserves the ability to handle either narrowly.
#
# Wildcard rules (`applies_to == "*"`) are never checked here -- a
# wildcard rule is defined over whatever `universe` actually is, by
# construction (see `bound_contribution`'s own `is_wildcard` branch); it
# cannot itself "name a ticker absent from the universe."
#
# Since `optimize_portfolio` already calls `scan_for_contradictions`
# (ticket 3.7b's own pre-solve wiring) before it later calls
# `merged_position_bounds` to build the solver's actual bounds, this fix
# makes the defect unreachable via `optimize_portfolio`'s own call path
# automatically: `scan_for_contradictions`'s own new
# `_validate_rules_reference_universe` call raises before
# `merged_position_bounds` is ever reached for the same `(mandate,
# universe)` pair. No change to `domain/optimizer.py` was needed or made --
# confirmed directly by this revision's own new
# `test_optimize_portfolio_raises_rule_ticker_not_in_universe_end_to_end_and_
# never_calls_minimize` test in `tests/test_invariant_no_silent_mandate_
# relaxation.py`.


class RuleTickerNotInUniverse(KeyError):
    """A `MandateRule.applies_to` names a specific ticker absent from a `universe` tuple.

    Raised by `_validate_rules_reference_universe` -- called once, up
    front, by both `merged_position_bounds` and `scan_for_contradictions`
    -- whenever a non-wildcard rule's `applies_to` is not a member of the
    given `universe`. Never silently ignored: see this module's own
    "BUILD_BACKLOG.md ticket 3.7c -- revision" docstring section above for
    the full defect this closes and why this is a new, distinct exception
    type rather than a reuse of `RuleTickerNotFound` (this module's
    CHECK_MANDATE-side analogue, raised by `MandateRule.evaluate` for the
    structurally similar but data-shape-distinct case of a ticker absent
    from a `Weights` object rather than a `universe` tuple).
    """


def _validate_rules_reference_universe(spec: MandateSpec, universe: tuple[str, ...]) -> None:
    """Raise `RuleTickerNotInUniverse` if any non-wildcard rule in `spec.rules` names a
    ticker absent from `universe`.

    Names EVERY offending rule at once (`rule.id` and `rule.applies_to`),
    never only the first found -- mirroring this codebase's general
    "never silently drop / never report only the worst offender"
    discipline (e.g. `MalformedMandateConfigError`'s own "missing key(s)"
    listing every missing key together, `RuleEvaluation.affected_tickers`
    never collapsing to only one ticker).

    Wildcard rules (`applies_to == "*"`) are never flagged -- see this
    module's own "BUILD_BACKLOG.md ticket 3.7c -- revision" docstring
    section above for why a wildcard rule cannot itself be "absent from
    the universe."

    Called once, at the top of both `merged_position_bounds` and
    `scan_for_contradictions`, before either function's own main
    per-ticker loop -- not folded into `_merge_one_ticker` itself, which
    both of those functions call once PER TICKER and would otherwise
    re-run this identical whole-spec check redundantly. See this module's
    own "BUILD_BACKLOG.md ticket 3.7c -- revision" docstring section above
    for the full placement reasoning.
    """
    universe_set = set(universe)
    offending = sorted(
        (rule.id, rule.applies_to)
        for rule in spec.rules
        if not rule.is_wildcard and rule.applies_to not in universe_set
    )
    if not offending:
        return
    details = ", ".join(
        f"id={rule_id!r} applies_to={applies_to!r}" for rule_id, applies_to in offending
    )
    raise RuleTickerNotInUniverse(
        f"MandateSpec({spec.mandate_id!r}) has {len(offending)} rule(s) whose applies_to "
        f"is absent from universe={universe!r}: {details}. Left unvalidated, "
        "MandateRule.bound_contribution would silently contribute (None, None) for such "
        "a rule at every ticker in universe, with no signal of any kind, and this rule "
        "would be entirely and silently ignored by both merged_position_bounds and "
        "scan_for_contradictions -- raised here instead, before either function's own "
        "main loop, mirroring RuleTickerNotFound's own established CHECK_MANDATE-side "
        "precedent for exactly this defect class (a rule names a ticker not available in "
        "this context)."
    )


# --- Shared per-ticker merge primitive -------------------------------------
#
# `_merge_one_ticker` is the SINGLE implementation of the max/min-with-
# 0.0/1.0-default per-ticker merge arithmetic in this module. It was
# originally written twice -- once inline in `merged_position_bounds`
# (this ticket, 3.5) and once, independently, as ticket 3.7a's own
# `_merge_one_ticker` for its contradiction scan -- until a blind review
# of 3.7a flagged that duplication as the exact "nothing to keep in sync"
# failure mode TECH_SPEC.md §3.3 was written to preclude, one layer down
# from the MandateRule/MandateSpec object model itself. Both
# `merged_position_bounds` below and 3.7a's `_scan_inverted_bounds`/
# `_scan_sum_bounds` (further down this module) now call this one
# function; there is no second copy of the max/min-with-default merge
# arithmetic anywhere in this module.
def _merge_one_ticker(
    spec: MandateSpec, universe: tuple[str, ...], ticker: str
) -> tuple[float, tuple[str, ...], float, tuple[str, ...]]:
    """This ticker's own merged `(lower, upper)` bound, plus which rule(s) won each side.

    For this one ticker: merged lower = the MAXIMUM of every rule's
    non-`None` lower contribution (the tightest/highest floor any rule
    demands), defaulting to `0.0` (the implicit long-only floor) if no
    rule constrains the lower side at all; merged upper = the MINIMUM of
    every rule's non-`None` upper contribution (the tightest/lowest
    ceiling any rule demands), defaulting to `1.0` (the implicit
    fully-invested ceiling) if no rule constrains the upper side at all.
    Also reports which rule id(s) established each winning value
    (tie-handling: every rule tied for the tightest value on a side is
    named, never arbitrarily one), defaulting to `()` on a side no rule
    constrains at all.

    Never raises on an inverted result (`lower > upper`) itself -- callers
    that need fail-fast behaviour (`merged_position_bounds`) or callers
    that must keep scanning past an inversion to find every other finding
    too (3.7a's `_scan_inverted_bounds`/`_scan_sum_bounds`) each decide
    what to do with the returned values.

    Reads bounds exclusively via `MandateRule.bound_contribution` (ticket
    3.1, unmodified) -- see this module's "Design: no separate constraint
    definition" note above.
    """
    lower_contributions: list[tuple[float, str]] = []
    upper_contributions: list[tuple[float, str]] = []
    for rule in spec.rules:
        rule_lower, rule_upper = rule.bound_contribution(universe)[ticker]
        if rule_lower is not None:
            lower_contributions.append((rule_lower, rule.id))
        if rule_upper is not None:
            upper_contributions.append((rule_upper, rule.id))

    if lower_contributions:
        lower_value = max(value for value, _ in lower_contributions)
        lower_winners = tuple(
            sorted({rule_id for value, rule_id in lower_contributions if value == lower_value})
        )
    else:
        lower_value = 0.0
        lower_winners = ()

    if upper_contributions:
        upper_value = min(value for value, _ in upper_contributions)
        upper_winners = tuple(
            sorted({rule_id for value, rule_id in upper_contributions if value == upper_value})
        )
    else:
        upper_value = 1.0
        upper_winners = ()

    return lower_value, lower_winners, upper_value, upper_winners


def merged_position_bounds(
    spec: MandateSpec, universe: tuple[str, ...]
) -> Mapping[str, tuple[float, float]]:
    """Merge every rule in `spec.rules`'s own `bound_contribution` into one bound per ticker.

    For every ticker in `universe` (every ticker is guaranteed an entry --
    never silently dropped, mirroring this codebase's "never silently drop
    a ticker" discipline throughout), delegates the actual per-ticker
    max/min-with-default merge arithmetic to `_merge_one_ticker` (the one
    shared implementation of that arithmetic in this module -- see its own
    docstring), discarding the winning-rule-id bookkeeping that function
    also reports, since this function's own public contract only ever
    returns the numeric `(lower, upper)` pair per ticker.

    Raises `InvertedPositionBoundError` immediately if the merged result
    for any ticker has `lower > upper` -- see that exception's own
    docstring, and this module's "Scope: what this ticket is, and is not"
    note above, for exactly how narrow this safety net is relative to
    ticket 3.7a's later, richer contradiction scan.

    Reads bounds exclusively via `MandateRule.bound_contribution` (ticket
    3.1, unmodified), transitively through `_merge_one_ticker` -- see this
    module's "Design: no separate constraint definition" note above.
    `spec.rules == ()` (no rules at all) is a legitimate input: every
    ticker merges to the implicit `(0.0, 1.0)` box.

    Raises `RuleTickerNotInUniverse` (ticket 3.7c revision) before any
    merge is attempted if any non-wildcard rule in `spec.rules` names a
    ticker absent from `universe` -- see that exception's own docstring
    and this module's "BUILD_BACKLOG.md ticket 3.7c -- revision" docstring
    section above.
    """
    _validate_rules_reference_universe(spec, universe)

    merged: dict[str, tuple[float, float]] = {}
    for ticker in universe:
        lower, _lower_winners, upper, _upper_winners = _merge_one_ticker(spec, universe, ticker)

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


# =============================================================================
# BUILD_BACKLOG.md ticket 3.7a -- deterministic contradiction scan
# =============================================================================
#
# TECH_SPEC.md §4 STAGE 5 CHECK MANDATE PROCESS: "... run the deterministic
# contradiction scan defined in STAGE 6." STAGE 6 §6.1(a): "The MVP A grammar
# (§3.3) is bounded enough that certain contradictions are decidable without
# solving. These are detected and the specific contradicting rules are
# named" -- three classes: inverted bounds, Sigma(lower bounds) > 1,
# Sigma(upper bounds) < 1. This ticket's own acceptance criterion (AC-8,
# first sentence only -- see BUILD_BACKLOG.md ticket 3.7a's own scope note)
# is "each of the three classes is detected and the specific rule ids are
# named."
#
# Everything above this point (RuleType, RuleStatus, RuleTickerNotFound,
# RuleEvaluation, MandateRule, MandateSpec, MalformedMandateConfigError,
# mandate_spec_from_mapping, ComplianceReport, evaluate_mandate,
# InvertedPositionBoundError, merged_position_bounds, mandate_rule_digest)
# is unmodified by this section.
#
# --- Scope: what this ticket is, and is not -------------------------------
#
# This ticket builds only the standalone, independently-callable scan
# function itself (`scan_for_contradictions`) and its result type
# (`ContradictionFinding`/`ContradictionClass`). It deliberately does NOT:
#
#   - Wire the scan into any pipeline stage. `pipeline/` remains untouched;
#     no `StageResult` exists yet. A future STAGE 5 pipeline-wiring ticket
#     is responsible for actually invoking this scan "before any solve" as
#     part of assembling `CHECK_MANDATE`.
#   - Call this scan from `optimize_portfolio` or `evaluate_mandate`
#     automatically.
#   - Report general solver infeasibility (ticket 3.7b) or enforce
#     no-silent-relaxation as its own dedicated concern (ticket 3.7c) --
#     though this scan itself never relaxes/discards/reinterprets a rule;
#     it only reports what it finds.
#
# --- Design: placement in domain/mandate.py, not domain/optimizer.py ------
#
# TECH_SPEC.md places this scan conceptually inside STAGE 6's own
# infeasibility discussion (§6.1), the same territory
# `domain/optimizer.py`'s `merged_position_bounds`/`InvertedPositionBoundError`
# (ticket 3.5) already occupies -- but STAGE 5's own PROCESS row is explicit
# that the scan itself "runs in CHECK_MANDATE, before any solve", i.e. it is
# entirely independent of whether STAGE 6 (a real SLSQP solve) ever actually
# runs. It logically belongs to mandate *validation*, not optimizer
# mechanics, and evaluating it requires nothing beyond `MandateRule`/
# `MandateSpec`/`MandateRule.bound_contribution` -- all already present in
# this module (ticket 3.1), unmodified. Placing it here also avoids a
# dependency cycle: `domain/optimizer.py` already imports from
# `domain/mandate.py`, so a scan placed in `domain/optimizer.py` that
# `domain/mandate.py` needed (e.g. for a future CHECK_MANDATE pipeline
# ticket importing this same scan from `domain/mandate.py`, not
# `domain/optimizer.py`) would risk a cycle; this scan needs nothing from
# `domain/optimizer.py`, so it stays here.
#
# --- Design: a new, separate, richer scan -- NOT a retrofit of ticket 3.5 -
#
# `merged_position_bounds`/`InvertedPositionBoundError` (ticket 3.5, above)
# is a narrow, mechanical, per-ticker merge whose own
# `InvertedPositionBoundError` deliberately names only the offending
# *ticker*, not the specific rules -- its own docstring explicitly defers
# "naming the specific contradicting rules" to this ticket. This section
# does not change `merged_position_bounds`'s own public signature, return
# type, or externally-observable behaviour (including when it raises
# `InvertedPositionBoundError` and that exception's message format); it
# builds a new, separate, richer scan that (a) names the specific rule
# id(s) implicated in an inversion, and (b) additionally covers the two
# portfolio-wide, summed-across-tickers classes that a per-ticker merge
# cannot even express. Both `merged_position_bounds` and this scan do,
# however, now share one underlying per-ticker merge primitive,
# `_merge_one_ticker` (defined in the ticket 3.5 section above) -- a
# subsequent same-scope refactor that consolidated what were originally
# two independent copies of the same max/min-with-default merge
# arithmetic into the single implementation TECH_SPEC.md §3.3's "nothing
# to keep in sync" principle calls for, without altering either
# function's own observable contract.
#
# --- Design: tie-handling -- never arbitrarily pick one winner ------------
#
# For inverted bounds (class 1), if multiple rules tie for the tightest
# value on one side (e.g. two independent MAX_X rules both at limit=0.10),
# ALL tied rules are named on that side -- never arbitrarily one, mirroring
# this codebase's "never silently drop" discipline (`CheckResult
# .affected_tickers`, `RuleEvaluation.affected_tickers`).
#
# --- Design: reporting granularity for the two sum-based classes ----------
#
# For classes 2/3, "the contributing rules" means: for each ticker in
# `universe`, whichever rule(s) established that ticker's own merged
# (tightest) lower/upper bound -- i.e. the rule(s) that actually determine
# the number being summed for that ticker, exactly mirroring class 1's own
# tie-handling. A rule is named ONCE in the finding even if it is the
# winning contributor for many tickers (e.g. a single wildcard rule
# constraining an entire universe is named once, not once per ticker) --
# `rule_ids` is a set of rule ids, not a per-ticker list. A ticker whose
# merged bound on that side is the implicit default (no rule constrains it
# at all: `0.0` for lower, `1.0` for upper) contributes no rule id for that
# ticker's own share of the sum -- only genuinely rule-constrained
# contributions are named, per AC-8's "naming the contradicting rules."
#
# --- Design: never silently stop at the first finding ----------------------
#
# `scan_for_contradictions` reports EVERY finding across all three classes
# in one call -- every inverted-bounds ticker (class 1 can fire more than
# once, once per distinct ticker), plus class 2 (at most once: the universe
# either over-commits its lower bounds in total or it does not), plus
# class 3 (at most once, symmetrically). An empty result tuple means no
# contradiction was found; findings are never suppressed after the first.


class ContradictionClass(Enum):
    """Which of TECH_SPEC.md §6.1(a)'s three deterministic contradiction classes fired.

    A closed, finite grammar (an `enum.Enum`, not a validated string),
    mirroring this module's own `RuleType`/`RuleStatus` precedent.
    """

    INVERTED_BOUNDS = "inverted_bounds"
    SUM_OF_LOWER_BOUNDS_EXCEEDS_ONE = "sum_of_lower_bounds_exceeds_one"
    SUM_OF_UPPER_BOUNDS_BELOW_ONE = "sum_of_upper_bounds_below_one"


@dataclass(frozen=True)
class ContradictionFinding:
    """One deterministic contradiction `scan_for_contradictions` found -- AC-8's own output shape.

    - `contradiction_class`: which of the three classes this finding is.
    - `description`: a human-readable explanation, naming the class and the
      specific numbers involved -- never merely "something's wrong".
    - `rule_ids`: the sorted, deduplicated tuple of every `MandateRule.id`
      implicated in this finding. Never empty (a finding with no named
      rule would contradict AC-8's own "naming the contradicting rules").
      For class 1 (`INVERTED_BOUNDS`): the union of every rule that
      contributed the winning (tightest) lower value for `ticker`, and
      every rule that contributed the winning (tightest) upper value for
      `ticker` -- see this module's "Design: tie-handling" note above.
      For classes 2/3: every rule that is the winning contributor to any
      ticker's own merged bound on the over/under-committed side -- see
      this module's "Design: reporting granularity" note above.
    - `ticker`: the single ticker this finding concerns. Set only for
      `INVERTED_BOUNDS` (a per-ticker finding); `None` for the two
      portfolio-wide sum classes.
    - `computed_sum`: the actual Sigma(lower bounds)/Sigma(upper bounds)
      this finding reports. Set only for the two sum classes; `None` for
      `INVERTED_BOUNDS` (which has no portfolio-wide sum of its own).
    """

    contradiction_class: ContradictionClass
    description: str
    rule_ids: tuple[str, ...]
    ticker: str | None = None
    computed_sum: float | None = None

    def __post_init__(self) -> None:
        if not self.description.strip():
            raise ValueError("ContradictionFinding.description must be non-empty")
        if not self.rule_ids:
            raise ValueError(
                f"ContradictionFinding({self.contradiction_class!r}).rule_ids must not be "
                "empty -- AC-8 requires every finding to name the contradicting rule(s)"
            )
        if len(set(self.rule_ids)) != len(self.rule_ids):
            raise ValueError(
                f"ContradictionFinding({self.contradiction_class!r}).rule_ids contains a "
                f"duplicate: {self.rule_ids!r}"
            )
        if tuple(sorted(self.rule_ids)) != tuple(self.rule_ids):
            raise ValueError(
                f"ContradictionFinding({self.contradiction_class!r}).rule_ids must be sorted "
                f"(TECH_SPEC.md §7 determinism convention), got {self.rule_ids!r}"
            )
        if self.contradiction_class is ContradictionClass.INVERTED_BOUNDS:
            if self.ticker is None:
                raise ValueError("INVERTED_BOUNDS finding must name a ticker")
            if self.computed_sum is not None:
                raise ValueError("INVERTED_BOUNDS finding must not carry a computed_sum")
        else:
            if self.ticker is not None:
                raise ValueError(
                    f"{self.contradiction_class!r} finding is portfolio-wide and must not "
                    "name a single ticker"
                )
            if self.computed_sum is None:
                raise ValueError(f"{self.contradiction_class!r} finding must carry a computed_sum")


def _scan_inverted_bounds(
    spec: MandateSpec, universe: tuple[str, ...]
) -> tuple[ContradictionFinding, ...]:
    """Class 1: `merged lower > merged upper` for any ticker, naming the winning rule(s) per side.
    """
    findings: list[ContradictionFinding] = []
    for ticker in universe:
        lower_value, lower_winners, upper_value, upper_winners = _merge_one_ticker(
            spec, universe, ticker
        )
        if lower_value <= upper_value:
            continue
        rule_ids = tuple(sorted(set(lower_winners) | set(upper_winners)))
        findings.append(
            ContradictionFinding(
                contradiction_class=ContradictionClass.INVERTED_BOUNDS,
                description=(
                    f"ticker {ticker!r}: merged lower bound {lower_value!r} (from rule(s) "
                    f"{lower_winners!r}) exceeds merged upper bound {upper_value!r} (from "
                    f"rule(s) {upper_winners!r})"
                ),
                rule_ids=rule_ids,
                ticker=ticker,
            )
        )
    return tuple(findings)


def _scan_sum_bounds(
    spec: MandateSpec, universe: tuple[str, ...]
) -> tuple[ContradictionFinding, ...]:
    """Classes 2/3: Sigma(effective lower bounds) > 1, or Sigma(effective upper bounds) < 1."""
    if not universe:
        return ()

    lower_sum = 0.0
    lower_rule_ids: set[str] = set()
    upper_sum = 0.0
    upper_rule_ids: set[str] = set()
    for ticker in universe:
        lower_value, lower_winners, upper_value, upper_winners = _merge_one_ticker(
            spec, universe, ticker
        )
        lower_sum += lower_value
        lower_rule_ids.update(lower_winners)
        upper_sum += upper_value
        upper_rule_ids.update(upper_winners)

    findings: list[ContradictionFinding] = []
    if lower_sum > 1.0:
        findings.append(
            ContradictionFinding(
                contradiction_class=ContradictionClass.SUM_OF_LOWER_BOUNDS_EXCEEDS_ONE,
                description=(
                    f"Sigma(effective lower bounds) over universe={universe!r} is "
                    f"{lower_sum!r}, exceeding 1.0 (from rule(s) "
                    f"{tuple(sorted(lower_rule_ids))!r}) -- even holding every ticker at "
                    "its minimum floor already over-allocates the portfolio"
                ),
                rule_ids=tuple(sorted(lower_rule_ids)),
                computed_sum=lower_sum,
            )
        )
    if upper_sum < 1.0:
        findings.append(
            ContradictionFinding(
                contradiction_class=ContradictionClass.SUM_OF_UPPER_BOUNDS_BELOW_ONE,
                description=(
                    f"Sigma(effective upper bounds) over universe={universe!r} is "
                    f"{upper_sum!r}, below 1.0 (from rule(s) "
                    f"{tuple(sorted(upper_rule_ids))!r}) -- even holding every ticker at "
                    "its maximum ceiling still cannot reach full investment"
                ),
                rule_ids=tuple(sorted(upper_rule_ids)),
                computed_sum=upper_sum,
            )
        )
    return tuple(findings)


def scan_for_contradictions(
    spec: MandateSpec, universe: tuple[str, ...]
) -> tuple[ContradictionFinding, ...]:
    """The deterministic contradiction scan -- TECH_SPEC.md §6.1(a), this ticket's own AC-8.

    Runs all three decidable-without-solving contradiction classes over
    `spec`'s rules, merged per `universe`, and returns every finding across
    all three -- never stopping at the first (see this module's "Design:
    never silently stop at the first finding" note above):

      1. `ContradictionClass.INVERTED_BOUNDS` -- once per ticker whose
         merged lower bound exceeds its merged upper bound.
      2. `ContradictionClass.SUM_OF_LOWER_BOUNDS_EXCEEDS_ONE` -- at most
         once, if Sigma(every ticker's own merged lower bound) > 1.0.
      3. `ContradictionClass.SUM_OF_UPPER_BOUNDS_BELOW_ONE` -- at most
         once, if Sigma(every ticker's own merged upper bound) < 1.0.

    Returns `()` (empty tuple) if none of the three classes fire for any
    ticker -- a well-formed mandate produces no findings. Never raises for
    a contradictory `MandateSpec`; reports every finding as data instead
    (this is a pure, read-only diagnostic scan, not a fail-fast guard like
    `merged_position_bounds`'s own `InvertedPositionBoundError`) -- except
    for `RuleTickerNotInUniverse` below, which is not a *contradiction*
    between rules at all, but a malformed `(spec, universe)` pairing that
    makes the scan itself meaningless to run.

    Reads bounds exclusively via `MandateRule.bound_contribution` (ticket
    3.1, unmodified) -- no second, parallel bounds representation, mirroring
    `merged_position_bounds`'s own "Design: no separate constraint
    definition" precedent.

    Raises `RuleTickerNotInUniverse` (ticket 3.7c revision) before any
    scan is attempted if any non-wildcard rule in `spec.rules` names a
    ticker absent from `universe` -- see that exception's own docstring
    and this module's "BUILD_BACKLOG.md ticket 3.7c -- revision" docstring
    section above. This is the only case in which this function raises
    rather than reports a finding as data; it happens before either scan
    below even begins, since a rule this defective cannot be meaningfully
    merged/summed at all.
    """
    _validate_rules_reference_universe(spec, universe)

    findings: list[ContradictionFinding] = []
    findings.extend(_scan_inverted_bounds(spec, universe))
    findings.extend(_scan_sum_bounds(spec, universe))
    return tuple(findings)
