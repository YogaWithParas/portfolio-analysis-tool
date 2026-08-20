"""`StageResult`, `RunContext`, and the status vocabulary — TECH_SPEC.md §3.1 / §4 / §6.

BUILD_BACKLOG.md ticket 4.1. Acceptance criterion, verbatim: "`NOT_RUN`
is a distinct value, not a flavour of `FAIL`."

This is the first real code in `pipeline/` (BUILD_BACKLOG.md Phase 4).
`domain/` — `conventions.py`, `portfolio.py`, `mandate.py`,
`analytics.py`, `optimizer.py`, `quality.py`, `market_data.py` — is
complete (Phases 1-3) and is not touched here.

--- Scope: what this ticket is, and is not -------------------------------

This ticket builds the *type vocabulary* two later tickets are built
against, and nothing else:

  - `pipeline/runner.py` — the sequential runner with short-circuit on
    `FAIL` (ticket 4.2) — NOT built here. `RunContext`/`StageResult`
    are the contract it will consume and produce; this ticket does not
    implement iteration over stages.
  - `pipeline/stages.py` — the eight real stages (ticket 4.3) — NOT
    built here. No `INGEST`/`VALIDATE`/... logic exists yet.
  - `pipeline/identity.py` — `analysis_fingerprint`, `execution_id`,
    `result_digest` (tickets 4.4a/4.4b/4.4c) — NOT built here. See
    `RunContext`'s own docstring below for exactly what that means for
    this ticket's scope.
  - `RunRecord` (ticket 4.5) — NOT built here, per TECH_SPEC.md §3.1's
    own file-layout table, which names `context.py` as home to
    `RunContext`, `StageResult` *and* (later) `RunRecord` — this
    ticket deliberately leaves `RunRecord` unwritten rather than
    guessing at its shape ahead of 4.4a-c landing.

--- Design: `StageStatus` is a plain `Enum`, not an `IntEnum` -----------

`domain/quality.py`'s `CheckStatus` (PASS/WARN/FAIL) is an `IntEnum`
specifically so `max(...)` finds "the worst" — a genuine severity
ordering, where FAIL > WARN > PASS is a meaningful claim.

`StageStatus` does NOT reuse that pattern. `NOT_RUN` is not "worse
than FAIL" or "better than FAIL" — MVP_SPEC.md §3's own status table
is explicit that the four values are a *vocabulary*, and that
"`NOT_RUN` is deliberately distinct from `FAIL`... conflating the two
is how systems report misleading diagnostics." Giving `StageStatus` an
integer ordering would invite exactly that conflation (e.g. a future
`max(stage.status for stage in run)` silently treating `NOT_RUN` as a
severity level rather than "this stage was never given the chance to
succeed or fail"). A plain `Enum` has no ordering and no implicit
truthiness relationship between its members, which is the correct
shape for a vocabulary of kinds, not a severity scale.

--- Design: how `NOT_RUN` is made structurally distinct from `FAIL` -----

The acceptance criterion is not satisfied merely by `NOT_RUN` being a
different enum member from `FAIL` (though it is that too — see
`StageStatus` above). TECH_SPEC.md §4's own "`NOT_RUN` propagates to
every stage downstream of a `FAIL`" and §6.2's "Per-stage status ...
not durations" / §6.3's "a halted run carries no `result_digest`...
it produced no analytical result to digest" all point at the same
underlying fact: a `NOT_RUN` stage was never evaluated, so it cannot
truthfully carry a measured value, a threshold, or a stage-specific
narrative the way a real `FAIL` can — there is nothing to report
*about*, only the fact that reporting never happened.

`StageResult` enforces this structurally, not just by convention:

  - `StageResult.not_run(stage)` is the only supported way to
    construct a `NOT_RUN` result, and it accepts no `summary` or
    `detail` argument at all — there is no parameter through which a
    caller could smuggle in a stage-specific reason string.
  - `StageResult.__post_init__` independently re-checks this on
    *every* construction path (including direct `StageResult(...)`
    construction, bypassing the classmethod): a `NOT_RUN` result's
    `summary` must equal the one fixed, non-stage-specific sentinel
    string this module defines, and its `detail` must be empty. Both
    raise `ValueError` if violated.

The result: it is not merely discouraged but actually impossible to
construct a `StageResult(status=NOT_RUN, ...)` that carries a
FAIL-like "measured value / threshold / reason" payload. `NOT_RUN` is
a distinct *kind* of outcome, not a `FAIL` wearing a different label.

--- Design: what `RunContext` holds at this ticket's stage --------------

`RunContext` is "the run context" TECH_SPEC.md §3.4 says the ordered
stage objects share, and §6.1's `analysis_fingerprint` is defined as
`sha256(canonical_json({portfolio_holdings, mandate_id,
mandate_rule_digest, as_of, lookback, config_version, code_version,
seed}))[:12]` — i.e. exactly the semantic inputs a run threads through
every one of its eight stages, before any identifier is derived from
them.

This ticket gives `RunContext` exactly those semantic inputs, using
types that already exist in the reviewed `domain/` layer, and nothing
else:

  - `portfolio: Weights` — the current ticker-labelled holdings
    (`domain/portfolio.py`, ticket 1.2). Corresponds to
    `analysis_fingerprint`'s `portfolio_holdings`.
  - `mandate: MandateSpec` — the resolved rule set (`domain/mandate.py`,
    ticket 3.1/3.2). Corresponds to `analysis_fingerprint`'s
    `mandate_id` + `mandate_rule_digest`; `mandate.mandate_id` and
    `domain.mandate.mandate_rule_digest(mandate)` (already implemented)
    derive both without `RunContext` needing to duplicate either.
  - `as_of: date` — the explicit as-of date. TECH_SPEC.md §6.4: "as-of
    date is an explicit input, never `today()` computed mid-run."
    Matches the type already used for the same concept in
    `domain/market_data.py`'s `PriceProvider.get_price_history`.
  - `lookback: timedelta` — the requested lookback window, matching
    the type already used for the same concept in the same place.
  - `config_version: str` — STAGE 1 INGEST's own INPUT row names
    "config version" as an explicit input to the very first stage, so
    this is not a later-ticket concern being pulled forward.
  - `code_version: str` — part of `analysis_fingerprint`'s semantic
    input list (§6.1) and of STAGE 1's own LOGGED row ("code version
    (git SHA)").
  - `seed: int` — part of `analysis_fingerprint`'s semantic input list
    (§6.1); TECH_SPEC.md §6.4: "Single seed in config, set once at run
    start."

Deliberately NOT included, because these tickets have not landed and
guessing at their shape would be scope creep rather than a
conservative choice:

  - `analysis_fingerprint`, `execution_id`, `result_digest` — tickets
    4.4a/4.4b/4.4c compute these *from* a `RunContext` (plus, for
    `result_digest`, the analytical result); they are outputs of a
    run's identity machinery, not semantic inputs a stage consumes,
    and this ticket does not know yet whether that machinery will
    want a `RunContext` field, a separate parameter, or a wrapping
    type — inventing a field now would be guessing at a decision
    that is explicitly someone else's ticket.
  - `PortfolioInput` / `RunConfig` (STAGE 1's own OUTPUT names) are not
    defined anywhere in this codebase yet; `RunContext` uses `Weights`
    and plain scalar fields directly rather than inventing wrapper
    types ticket 4.3 (which owns `INGEST`) has not yet decided the
    shape of.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Mapping

from portfolio_decision_engine.domain.mandate import MandateSpec
from portfolio_decision_engine.domain.portfolio import Weights

# --- Status vocabulary — MVP_SPEC.md §3 / TECH_SPEC.md §4 -----------------


class StageStatus(enum.Enum):
    """The four-value status vocabulary every pipeline stage reports.

    MVP_SPEC.md §3's status table, verbatim:

    | `PASS`    | Stage completed, no concerns                        | Continue |
    | `WARN`    | Stage completed, but something the user must see    | Continue, surfaced |
    | `FAIL`    | Stage could not produce trustworthy output          | Halt |
    | `NOT_RUN` | Stage never executed because an upstream stage failed | Terminal |

    See this module's own docstring ("Design: `StageStatus` is a plain
    `Enum`, not an `IntEnum`") for why these four values are not given
    a severity ordering.
    """

    PASS = "PASS"
    WARN = "WARN"
    FAIL = "FAIL"
    NOT_RUN = "NOT_RUN"


class StageName(enum.Enum):
    """The eight software stages — MVP_SPEC.md §1.1 / §3, TECH_SPEC.md §4.

    A closed, finite set — deliberately an `Enum` rather than a bare
    `str` field on `StageResult`, mirroring `domain/mandate.py`'s
    `RuleType` and `domain/quality.py`'s `CheckStatus` precedent of "a
    named, typed value rather than a magic literal sprinkled through
    calling code." Values match the identifiers TECH_SPEC.md §4 itself
    uses for each stage (e.g. "Detected in `CHECK_MANDATE`" in STAGE 6).
    """

    INGEST = "INGEST"
    VALIDATE = "VALIDATE"
    TRANSFORM = "TRANSFORM"
    ANALYZE = "ANALYZE"
    CHECK_MANDATE = "CHECK_MANDATE"
    OPTIMIZE = "OPTIMIZE"
    COMPARE = "COMPARE"
    EXPLAIN = "EXPLAIN"


# The one and only `summary` a `NOT_RUN` `StageResult` is permitted to
# carry — fixed and non-stage-specific, by design. See this module's
# docstring ("Design: how `NOT_RUN` is made structurally distinct from
# `FAIL`") for why this exists at all rather than accepting an
# arbitrary caller-supplied string.
NOT_RUN_SUMMARY: str = "Stage not run: an upstream stage failed."


@dataclass(frozen=True)
class StageResult:
    """One stage's outcome — TECH_SPEC.md §6.2's "per-stage status" entry.

    - `stage`: which of the eight stages this result belongs to.
    - `status`: one of the four `StageStatus` values.
    - `summary`: a short, human-readable statement of what happened and
      why — TECH_SPEC.md §9: "A stage catches its own typed exceptions
      and converts them to `StageResult(FAIL, ...)`", which requires a
      `StageResult` to be constructible with enough information to
      convey what failed and why. Required (non-empty) for `WARN` and
      `FAIL`; optional for `PASS` (a passing stage is not obligated to
      narrate itself); fixed to `NOT_RUN_SUMMARY` for `NOT_RUN` — see
      below.
    - `detail`: an optional small mapping of structured extra
      information (e.g. failed check ids, measured values) a later
      ticket's stage implementation may want to attach to a `WARN` or
      `FAIL` outcome. Deliberately untyped beyond `Mapping[str, Any]`
      at this ticket's stage: STAGE-specific detail shapes (data
      quality checks, mandate breaches, solver diagnostics, ...) are
      ticket 4.3's job to define, not this one's to pre-guess. Empty
      by default, and *must* be empty for `NOT_RUN`.

    Construct via the classmethods (`.passed()`, `.warn()`, `.fail()`,
    `.not_run()`) rather than the dataclass constructor directly where
    convenient — but the invariants below are enforced in
    `__post_init__`, so they hold on *any* construction path, including
    calling `StageResult(...)` directly.
    """

    stage: StageName
    status: StageStatus
    summary: str
    detail: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.stage, StageName):
            raise TypeError(
                f"StageResult.stage must be a StageName member, got {self.stage!r}"
            )
        if not isinstance(self.status, StageStatus):
            raise TypeError(
                f"StageResult.status must be a StageStatus member, got {self.status!r}"
            )

        if self.status is StageStatus.NOT_RUN:
            # The acceptance criterion, enforced structurally: a NOT_RUN
            # result cannot carry a stage-specific reason string or any
            # detail payload the way a real FAIL can, because nothing
            # was actually evaluated for a stage that never ran.
            if self.summary != NOT_RUN_SUMMARY:
                raise ValueError(
                    "StageResult with status=NOT_RUN must carry the fixed "
                    f"summary {NOT_RUN_SUMMARY!r}, not a stage-specific reason "
                    f"-- got {self.summary!r}. Construct NOT_RUN results via "
                    "StageResult.not_run(stage)."
                )
            if self.detail:
                raise ValueError(
                    "StageResult with status=NOT_RUN must carry no detail -- "
                    f"nothing was evaluated for a stage that never ran, got {self.detail!r}."
                )
        elif self.status in (StageStatus.WARN, StageStatus.FAIL):
            if not self.summary.strip():
                raise ValueError(
                    f"StageResult({self.stage!r}, {self.status!r}) requires a "
                    "non-empty summary stating what happened and why."
                )

    @classmethod
    def passed(
        cls,
        stage: StageName,
        summary: str = "",
        detail: Mapping[str, Any] | None = None,
    ) -> StageResult:
        """Construct a `PASS` result. `summary`/`detail` are optional narration."""
        return cls(stage=stage, status=StageStatus.PASS, summary=summary, detail=dict(detail or {}))

    @classmethod
    def warn(
        cls,
        stage: StageName,
        summary: str,
        detail: Mapping[str, Any] | None = None,
    ) -> StageResult:
        """Construct a `WARN` result. `summary` states what the user must see."""
        return cls(stage=stage, status=StageStatus.WARN, summary=summary, detail=dict(detail or {}))

    @classmethod
    def fail(
        cls,
        stage: StageName,
        summary: str,
        detail: Mapping[str, Any] | None = None,
    ) -> StageResult:
        """Construct a `FAIL` result. `summary` states what could not be trusted, and why."""
        return cls(stage=stage, status=StageStatus.FAIL, summary=summary, detail=dict(detail or {}))

    @classmethod
    def not_run(cls, stage: StageName) -> StageResult:
        """Construct a `NOT_RUN` result for `stage`.

        Takes no `summary` or `detail` argument -- there is deliberately
        no parameter through which a caller could attach a stage-specific
        reason to a stage that never executed. See this module's
        docstring for why.
        """
        return cls(stage=stage, status=StageStatus.NOT_RUN, summary=NOT_RUN_SUMMARY, detail={})


# --- RunContext -------------------------------------------------------------


@dataclass(frozen=True)
class RunContext:
    """The semantic inputs a single run threads through every one of its eight stages.

    See this module's own docstring ("Design: what `RunContext` holds
    at this ticket's stage") for the field-by-field justification and
    for what is deliberately NOT here yet (`analysis_fingerprint`,
    `execution_id`, `result_digest`, `PortfolioInput`, `RunConfig`).
    """

    portfolio: Weights
    mandate: MandateSpec
    as_of: date
    lookback: timedelta
    config_version: str
    code_version: str
    seed: int

    def __post_init__(self) -> None:
        if not isinstance(self.portfolio, Weights):
            raise TypeError(f"RunContext.portfolio must be a Weights, got {self.portfolio!r}")
        if not isinstance(self.mandate, MandateSpec):
            raise TypeError(f"RunContext.mandate must be a MandateSpec, got {self.mandate!r}")
        if self.lookback <= timedelta(0):
            raise ValueError(f"RunContext.lookback must be positive, got {self.lookback!r}")
        if not self.config_version.strip():
            raise ValueError("RunContext.config_version must be non-empty")
        if not self.code_version.strip():
            raise ValueError("RunContext.code_version must be non-empty")
