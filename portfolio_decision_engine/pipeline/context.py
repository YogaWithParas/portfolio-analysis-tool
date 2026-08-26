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

import dataclasses
import enum
from collections.abc import Mapping as _ABCMapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any, Mapping

from portfolio_decision_engine.domain.comparison import ComparisonResult
from portfolio_decision_engine.domain.conventions import (
    COV_LW_ANN,
    PRICE_ADJ,
    RET_ARITH_ANN,
    RET_CAGR_REALIZED,
    SHARPE,
    TRADING_DAYS,
    TURNOVER_ONE_WAY,
    VOL_ANN,
)
from portfolio_decision_engine.domain.explanation import Explanation
from portfolio_decision_engine.domain.mandate import (
    ComplianceReport,
    MandateSpec,
    mandate_rule_digest,
)
from portfolio_decision_engine.domain.portfolio import Weights
from portfolio_decision_engine.domain.quality import DataQualityReport, TickerCoverage

# `RunRecord` (below) is built FROM `pipeline.stages.FullRunResult`/`RunArtifacts`
# and calls three functions defined in `pipeline.identity`
# (`analysis_fingerprint`/`build_canonical_analytical_result`/`result_digest`).
# Both of those modules already import FROM `pipeline.context` at their own
# module level (`stages.py`: `RunContext`/`StageName`/`StageResult`/
# `StageStatus`; `identity.py`: those same names, plus `RunArtifacts` from
# `stages.py`). A module-level `from portfolio_decision_engine.pipeline.stages
# import ...` (or `.identity import ...`) added here would therefore be a
# genuine circular import: loading `context.py` would trigger loading
# `stages.py`, which immediately tries to import names back out of `context.py`
# while it is still mid-initialisation (its own class bodies not yet
# executed) -- `ImportError: cannot import name 'RunContext' from partially
# initialized module`.
#
# Resolved the standard way: `FullRunResult`/`RunArtifacts`/`RunOutcome` are
# imported ONLY under `TYPE_CHECKING` (never executed at runtime -- `mypy`
# resolves them for static checking; `python` never evaluates this block) for
# use in this module's own annotations, which are themselves inert strings
# throughout this file because of `from __future__ import annotations` at the
# top. The three `pipeline.identity` functions `build_run_record` (below)
# actually calls at runtime are imported locally, inside that one function
# body, rather than at module level -- by the time `build_run_record` is ever
# called, every module in this small import cycle has already finished
# loading (this is not a hypothetical: `identity.py`/`stages.py` are always
# imported by any caller of `build_run_record` well before that call can
# happen, since `build_run_record`'s own first parameter is `stages.py`'s
# `FullRunResult`), so the deferred import always succeeds.
if TYPE_CHECKING:
    from portfolio_decision_engine.pipeline.runner import RunOutcome
    from portfolio_decision_engine.pipeline.stages import FullRunResult, RunArtifacts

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


# =============================================================================
# RunRecord -- TECH_SPEC.md §6.5. BUILD_BACKLOG.md ticket 4.5.
# =============================================================================
#
# Acceptance criterion (verbatim): "Contains identity, provenance (semantic +
# operational, labelled), conventions, all eight stage outcomes, results. A
# halted run carries no `result_digest`."
#
# Per TECH_SPEC.md §3.1's own file-layout table, `RunRecord` belongs in THIS
# module, alongside `RunContext`/`StageResult` (ticket 4.1, both unmodified
# above this point) -- see this module's own top-of-file docstring note
# ("`RunRecord` (ticket 4.5) -- NOT built here ... this ticket deliberately
# leaves `RunRecord` unwritten"), which described ticket 4.1's OWN scope at
# the time it was written and is left untouched, per this ticket's own
# instruction to only append. This section is that later ticket.
#
# --- Scope: what this ticket is, and is not --------------------------------
#
# TECH_SPEC.md §6.5's own "Written as JSON per execution, viewable and
# downloadable" describes a later, separate concern this ticket does NOT
# build: no JSON serialisation, no Jinja template, no API endpoint. `api/`/
# `web/` remain placeholder packages. This section builds the Python data
# structure `RunRecord` and its constructor (`build_run_record`) only --
# the document TECH_SPEC.md §6.5 describes, not (yet) how it is written out.
#
# --- Design: mirrors the document's own top-level shape structurally -------
#
# TECH_SPEC.md §6.5's own block structure -- `identity` / `inputs` /
# `provenance` (itself split into a labelled `semantic` sub-block and a
# labelled `operational` sub-block) / `conventions` / `stages` / `results` /
# `explanation` / `terminal_status` -- is reproduced here as one frozen
# dataclass per named block, each a field on `RunRecord` of the same name, in
# the same order. "The separation is explicit in the document structure" is
# therefore a genuinely structural property, not merely a comment: a reader
# (or a test) can access `record.provenance.semantic` and
# `record.provenance.operational` as two distinct, differently-typed
# sub-objects -- there is no path through `RunRecord`'s own type that mixes
# a semantic and an operational field into one flat mapping.
#
# --- Design: `RunProvenance` does NOT reuse `pipeline.identity`'s
#     `SemanticProvenance` ----------------------------------------------------
#
# `pipeline.identity.SemanticProvenance` (ticket 4.4c) exists specifically to
# STRIP `DataProvenance`'s three operational fields before hashing -- it has
# no operational half at all, by design, because `result_digest` must never
# be sensitive to them. `RunRecord.provenance` has the opposite job: TECH_
# SPEC.md §6.5 requires BOTH halves, "clearly separated" but both present.
# Reusing `SemanticProvenance` here would therefore reuse the wrong-shaped
# type (permanently missing an operational half) rather than genuinely
# satisfying this ticket's own acceptance criterion. Instead, `RunProvenance
# Semantic`/`RunProvenanceOperational` (below) are each built directly,
# field-by-field, from the one real `DataProvenance` object STAGE 2 VALIDATE
# actually produced (`artifacts.price_history.provenance`) -- every field
# read from that single object, none re-derived -- split across the two
# sub-blocks by which TECH_SPEC.md §6.5 line each field is named on:
# "semantic (provider, adjustment convention, as-of, coverage per ticker,
# aligned window)" / "operational (retrieval timestamp, cache hit/miss,
# cache age)". "Coverage per ticker" is `artifacts.coverage_report`
# (`HistoryCoverageReport`/`TickerCoverage`, ticket 2.7) -- an existing type,
# not rebuilt.
#
# --- Design: honest absence, not fabrication --------------------------------
#
# Several fields TECH_SPEC.md §6.5's prose names have no real value anywhere
# in this codebase to report, or are undecided by a genuine, disclosed
# judgment call this ticket had to make (rather than a financial-methodology
# question, which would be escalated instead):
#
#   - `analysis_fingerprint` is `str | None`, `None` ONLY when `context is
#     None` -- i.e. `FullRunResult.context` (ticket 4.3's own "context is
#     `None` only when ingestion itself failed before any `RunContext` could
#     be built" case). TECH_SPEC.md §6.3 states a halted run "has an
#     `analysis_fingerprint` and an `execution_id`," but every halted run
#     that sentence was written about is one where semantic inputs WERE
#     successfully parsed into a `RunContext` before a later stage FAILed;
#     it does not address a run that never got that far at all. Fabricating
#     a fingerprint here would mean hashing inputs that were never actually,
#     successfully parsed -- there is nothing genuine to fingerprint. `None`
#     is the honest representation; not a placeholder string, not a digest
#     of partial/defaulted values.
#   - `inputs.portfolio_source` is always `None`. `domain/ingest.py`'s
#     `PortfolioInput` (STAGE 1's own OUTPUT type, read directly by
#     `RunContext`/`RunArtifacts`) carries `weights`/`raw_weight_sum`/
#     `unit_interpretation`/`normalized`/`normalization_magnitude` -- no
#     field anywhere names a portfolio's source (e.g. "uploaded CSV" vs. a
#     future saved-portfolio store). Nothing in this codebase tracks that
#     today; inventing a value would misrepresent that as tracked when it is
#     not.
#   - `RunStageRecord` carries no `duration_ms` field. No stage-timing
#     infrastructure exists anywhere in this codebase: `StageResult` has no
#     duration field, and no stage wrapper (`build_stage_sequence`'s own
#     `_record`, `pipeline/stages.py`) times anything. TECH_SPEC.md §6.5
#     itself parenthesises `duration_ms` as "(operational)" -- i.e. it is
#     understood as a nice-to-have annotation on top of the reproducible
#     content, not a value this ticket must invent from nothing. Per this
#     module's own established "honest absence, not fabrication" precedent
#     (`pipeline/identity.py`'s "binding constraints"/"cost"/A+ frontier
#     omissions), the field is simply not modelled on `RunStageRecord` at
#     all, rather than added and always set to `None` or `0`.
#   - `RunResults` carries no `cost` field, for the identical reason ticket
#     4.4c already disclosed for the same TECH_SPEC.md §6.2 bullet:
#     transaction-cost estimation is out of MVP A scope per
#     `domain/comparison.py`'s own module docstring.
#
# --- Design: `RunStageRecord.key_outputs`/`.warnings` -----------------------
#
# `StageResult` (ticket 4.1) carries exactly `summary`/`detail`, not
# `key_outputs`/`warnings` by those names. The chosen, disclosed mapping:
# `key_outputs` is `dict(result.detail)` (the stage's own structured extra
# information -- failed check ids, measured values, binding tickers, etc.,
# whatever that stage populated); `warnings` is a one-element
# `(result.summary,)` tuple when `result.status` is `WARN` or `FAIL` (the
# two statuses `StageResult.__post_init__` itself requires a non-empty,
# stage-specific `summary` for -- see `StageResult`'s own docstring above),
# else an empty tuple -- a `PASS`'s optional narration is not "something the
# user must see" the way MVP_SPEC.md §3's own status table describes `WARN`,
# and a `NOT_RUN`'s fixed `NOT_RUN_SUMMARY` sentinel is not stage-specific
# content worth repeating in a "warnings" field either.
#
# --- Design: `conventions` -- which convention ids a given run "used" ------
#
# TECH_SPEC.md §6.5: "conventions: every convention id used". A run that
# halted early used fewer conventions than one that completed -- listing all
# eight unconditionally regardless of how far the run got would overstate
# what actually happened, the same "no silent narrowing, but no silent
# inflation either" discipline this codebase already applies elsewhere
# (e.g. `HistoryCoverageReport`'s "report every ticker, including passing
# ones" -- never omit; but also never claim a check ran that did not).
# `_conventions_used` (below) derives the list from which `RunArtifacts`
# fields are genuinely populated, in this exact, disclosed mapping:
#
#   - `PRICE_ADJ`: once `artifacts.price_history` exists (STAGE 2 VALIDATE
#     retrieved prices under that basis).
#   - `RET_ARITH_ANN`, `TRADING_DAYS`: once `artifacts.mu` exists (STAGE 3
#     TRANSFORM's expected-return estimate is defined by `RET_ARITH_ANN`;
#     its annualisation factor is `TRADING_DAYS.value`, never a bare
#     literal, per `domain/conventions.py`'s own register discipline).
#   - `COV_LW_ANN`: once `artifacts.sigma` exists.
#   - `RET_CAGR_REALIZED`: once `artifacts.realized_cagr` is non-empty (a
#     run can reach TRANSFORM with an empty `realized_cagr` dict -- see
#     `_stage_transform`'s own per-ticker skip-on-`ValueError` -- so `mu`/
#     `sigma` existing does not by itself guarantee this one fired).
#   - `VOL_ANN`, `SHARPE`: once `artifacts.current_volatility` /
#     `.current_sharpe` exist (STAGE 4 ANALYZE).
#   - `TURNOVER_ONE_WAY`: once `artifacts.comparison_result` exists (STAGE 7
#     COMPARE).
#
# --- Design: `terminal_status` ----------------------------------------------
#
# `RunOutcome` (ticket 4.2, unmodified) already carries exactly the two
# facts a terminal-status summary needs: `halted` (`bool`) and `halted_at`
# (`StageName | None`). `RunTerminalStatus` (below) is a thin, explicitly
# named re-statement of those same two facts (`completed` / `halted_at`) --
# not a new independent judgment, and not a re-derivation from `stages` that
# could in principle drift from `RunOutcome`'s own verdict.


@dataclass(frozen=True)
class RunIdentity:
    """TECH_SPEC.md §6.5's `identity:` block -- the three identifiers, TECH_SPEC.md §6.1.

    - `analysis_fingerprint`: `pipeline.identity.analysis_fingerprint(context)`
      -- `None` only when `context is None` (ingestion failed before any
      `RunContext` could be built). See this module's "Design: honest
      absence" section above.
    - `execution_id`: the run's own ULID (`pipeline.identity.execution_id()`),
      generated exactly once per real execution by the caller and passed
      into `build_run_record` -- never re-derived here.
    - `result_digest`: `pipeline.identity.result_digest(...)` of the run's
      `CanonicalAnalyticalResult` -- `None` (never a placeholder digest) iff
      the run halted, per TECH_SPEC.md §6.3: "a halted run carries no
      `result_digest` ... it produced no analytical result to digest."
    """

    analysis_fingerprint: str | None
    execution_id: str
    result_digest: str | None


@dataclass(frozen=True)
class RunInputs:
    """TECH_SPEC.md §6.5's `inputs:` block.

    `portfolio_source` is always `None` -- see this module's "Design:
    honest absence" section above. Every other field is `None` only when
    `context is None` (the pre-`RunContext` INGEST-failure path) -- see
    `_build_run_inputs`.
    """

    portfolio_source: str | None
    holdings: Weights | None
    mandate_id: str | None
    mandate_rule_digest: str | None
    as_of: date | None
    lookback: timedelta | None
    config_version: str | None
    code_version: str | None
    seed: int | None


@dataclass(frozen=True)
class RunProvenanceSemantic:
    """TECH_SPEC.md §6.5's `provenance:` `semantic` sub-block.

    "provider, adjustment convention, as-of, coverage per ticker, aligned
    window" -- every field read directly from the one real `DataProvenance`
    STAGE 2 VALIDATE produced, plus `coverage` from `artifacts.coverage_
    report` (ticket 2.7) -- see this module's "Design: `RunProvenance` does
    NOT reuse ... `SemanticProvenance`" section above for why this is a new,
    locally-defined type rather than a reuse of `pipeline.identity`'s.
    """

    provider_name: str
    adjustment_convention_id: str
    as_of: date
    lookback: timedelta
    coverage: tuple[TickerCoverage, ...]
    aligned_start: date | None
    aligned_end: date | None


@dataclass(frozen=True)
class RunProvenanceOperational:
    """TECH_SPEC.md §6.5's `provenance:` `operational` sub-block.

    "retrieval timestamp, cache hit/miss, cache age" -- the same three
    fields `DataProvenance` names, read directly, never re-derived.
    """

    retrieval_timestamp: datetime | None
    cache_hit: bool | None
    cache_age: timedelta | None


@dataclass(frozen=True)
class RunProvenance:
    """TECH_SPEC.md §6.5's `provenance:` block -- the semantic/operational split, structurally.

    Both `semantic` and `operational` are `None` together only when STAGE 2
    VALIDATE never obtained a price history at all (i.e. the run halted at
    or before VALIDATE, or never built a `RunContext`) -- there is no real
    `DataProvenance` object to report on in that case.
    """

    semantic: RunProvenanceSemantic | None
    operational: RunProvenanceOperational | None


@dataclass(frozen=True)
class RunStageRecord:
    """One stage's own entry in TECH_SPEC.md §6.5's `stages:` list.

    See this module's "Design: `RunStageRecord.key_outputs`/`.warnings`"
    section above for the exact, disclosed `StageResult.summary`/`.detail`
    mapping, and "Design: honest absence" for why there is deliberately no
    `duration_ms` field.
    """

    stage: StageName
    status: StageStatus
    key_outputs: Mapping[str, Any]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class RunResults:
    """TECH_SPEC.md §6.5's `results:` block: analytics, compliance, proposed weights, trades,
    turnover, deltas.

    `comparison` is the real `domain.comparison.ComparisonResult` object
    `artifacts.comparison_result` -- STAGE 7 COMPARE's own output, embedded
    by reference (not copied, not reimplemented): `.current_*`/`.proposed_*`
    fields are "analytics"; `.trade_list.trades`/`.trade_list.turnover` are
    "trades"/"turnover"; `.delta_*` fields are "deltas". `current_compliance`
    / `proposed_compliance` are likewise the real `domain.mandate.
    ComplianceReport` objects STAGE 5/STAGE 7 produced. `proposed_weights`
    is `artifacts.optimization_result.weights` (STAGE 6 OPTIMIZE's own
    output). There is no `cost` field -- see this module's "Design: honest
    absence" section above.

    Every field is `None` independently, whichever upstream stage that
    produced it did not run or did not complete -- not an all-or-nothing
    block, so a run halted partway through STILL reports whatever it
    genuinely produced up to that point (e.g. `current_compliance` may be
    populated by STAGE 5 CHECK_MANDATE even though the run later halted at
    STAGE 6 OPTIMIZE, leaving `proposed_weights`/`comparison` `None`).

    `quality_report` -- BUILD_BACKLOG.md ticket 6.7 -- is the real
    `domain.quality.DataQualityReport` STAGE 2 VALIDATE built
    (`artifacts.quality_report`), embedded by reference, never copied or
    reimplemented: one `CheckResult` per registered check, each carrying
    its own `check_id`/`status`/`measured_value`/`threshold`/
    `affected_tickers`. `_stage_validate` (`pipeline/stages.py`) sets
    `artifacts.quality_report` unconditionally once price retrieval
    itself succeeds -- i.e. it is populated on PASS, WARN, *and* FAIL
    alike (a FAIL is decided FROM this same report, after it is built),
    so this field lets a failure view render every failed/warned check's
    real measured value and threshold, not merely the check-id strings
    `RunStageRecord.key_outputs["failed_checks"]` already carries. It is
    `None` only when STAGE 2 VALIDATE never obtained a price history at
    all (the provider itself raised, or VALIDATE never ran because the
    run halted at INGEST) -- the identical condition
    `_build_run_provenance`'s own `artifacts.price_history is None`
    guard already uses for `RunProvenance`, since a `DataQualityReport`
    cannot exist without a retrieved panel to check.

    `proposed_compliance_within_tolerance` -- IMPLEMENTATION_STATE.md
    Known Item 29 ("ticket 6.13b"), item 3 -- is `pipeline.stages.
    RunArtifacts.proposed_compliance_within_tolerance`, embedded by
    reference, never recomputed with a second, independently-typed
    tolerance value: `pipeline/stages.py`'s `_stage_compare` sets it
    `True` at the exact same point it sets `proposed_compliance_report`
    (immediately after confirming every breach `proposed_compliance`
    carries, if any, has a measured excess within that stage's own
    `_COMPLIANCE_TOLERANCE`) -- so whenever `proposed_compliance` is
    populated at all, this field is a real, already-computed fact about
    it, not a UI-invented one. Presentation layers (e.g.
    `web/templates/_compliance_table.html`) read this field to choose
    different *display wording* for a `BREACH` that is solver noise
    rather than a genuine mandate violation -- the raw `RuleStatus.
    BREACH` value on the affected `RuleEvaluation`(s) is never altered or
    hidden. Unlike `RunArtifacts`' own field, this field carries no
    default -- `_build_run_results` always passes it explicitly, reading
    whatever value `artifacts.proposed_compliance_within_tolerance`
    genuinely holds (its own default is `False`, for a run where COMPARE
    never reached its PASS return -- FAILed or never ran -- which has
    nothing genuine to certify).
    """

    comparison: ComparisonResult | None
    current_compliance: ComplianceReport | None
    proposed_compliance: ComplianceReport | None
    proposed_compliance_within_tolerance: bool
    proposed_weights: Weights | None
    quality_report: DataQualityReport | None


@dataclass(frozen=True)
class RunTerminalStatus:
    """TECH_SPEC.md §6.5's `terminal_status`. A thin, disclosed re-statement of `RunOutcome`.

    `completed`: `True` iff the run's `RunOutcome.halted` was `False` (every
    stage ran to `PASS`/`WARN`, never `FAIL`/`NOT_RUN`). `halted_at`: the
    `StageName` the run halted at, or `None` for a completed run -- always
    `RunOutcome.halted_at`, verbatim, never independently re-derived.
    """

    completed: bool
    halted_at: StageName | None


@dataclass(frozen=True)
class RunRecord:
    """The run record -- TECH_SPEC.md §6.5. See this module's own "RunRecord" section
    docstring above for the full design rationale.

    Mirrors TECH_SPEC.md §6.5's own document structure field-for-field:
    `identity` / `inputs` / `provenance` (itself semantic/operational split)
    / `conventions` / `stages` / `results` / `explanation` / `terminal_status`.
    """

    identity: RunIdentity
    inputs: RunInputs
    provenance: RunProvenance
    conventions: tuple[str, ...]
    stages: tuple[RunStageRecord, ...]
    results: RunResults
    explanation: Explanation | None
    terminal_status: RunTerminalStatus


def _build_run_inputs(context: RunContext | None) -> RunInputs:
    """`RunRecord.inputs` -- every field `None` when `context is None`. See this module's
    "Design: honest absence" section above for `portfolio_source`."""
    if context is None:
        return RunInputs(
            portfolio_source=None,
            holdings=None,
            mandate_id=None,
            mandate_rule_digest=None,
            as_of=None,
            lookback=None,
            config_version=None,
            code_version=None,
            seed=None,
        )
    return RunInputs(
        portfolio_source=None,
        holdings=context.portfolio,
        mandate_id=context.mandate.mandate_id,
        mandate_rule_digest=mandate_rule_digest(context.mandate),
        as_of=context.as_of,
        lookback=context.lookback,
        config_version=context.config_version,
        code_version=context.code_version,
        seed=context.seed,
    )


def _build_run_provenance(artifacts: "RunArtifacts") -> RunProvenance:
    """`RunRecord.provenance` -- both sub-blocks `None` together if STAGE 2 VALIDATE never
    obtained a price history. See this module's "Design: `RunProvenance` does NOT reuse
    ... `SemanticProvenance`" section above."""
    if artifacts.price_history is None or artifacts.coverage_report is None:
        return RunProvenance(semantic=None, operational=None)

    data_provenance = artifacts.price_history.provenance
    coverage = tuple(
        artifacts.coverage_report.for_ticker(ticker)
        for ticker in artifacts.coverage_report.tickers
    )
    semantic = RunProvenanceSemantic(
        provider_name=data_provenance.provider_name,
        adjustment_convention_id=data_provenance.adjustment_convention.id,
        as_of=data_provenance.as_of,
        lookback=data_provenance.lookback,
        coverage=coverage,
        aligned_start=data_provenance.aligned_start,
        aligned_end=data_provenance.aligned_end,
    )
    operational = RunProvenanceOperational(
        retrieval_timestamp=data_provenance.retrieval_timestamp,
        cache_hit=data_provenance.cache_hit,
        cache_age=data_provenance.cache_age,
    )
    return RunProvenance(semantic=semantic, operational=operational)


def _conventions_used(artifacts: "RunArtifacts") -> tuple[str, ...]:
    """`RunRecord.conventions` -- see this module's "Design: `conventions`" section above
    for the exact, disclosed `RunArtifacts`-field-to-convention-id mapping."""
    used: list[str] = []
    if artifacts.price_history is not None:
        used.append(PRICE_ADJ.id)
    if artifacts.mu is not None:
        used.append(RET_ARITH_ANN.id)
        used.append(TRADING_DAYS.id)
    if artifacts.sigma is not None:
        used.append(COV_LW_ANN.id)
    if artifacts.realized_cagr:
        used.append(RET_CAGR_REALIZED.id)
    if artifacts.current_volatility is not None:
        used.append(VOL_ANN.id)
    if artifacts.current_sharpe is not None:
        used.append(SHARPE.id)
    if artifacts.comparison_result is not None:
        used.append(TURNOVER_ONE_WAY.id)
    return tuple(used)


def _stage_records(outcome: "RunOutcome") -> tuple[RunStageRecord, ...]:
    """`RunRecord.stages` -- one `RunStageRecord` per `outcome.results` entry, same order
    (`StageName` order; `RunOutcome.results`' own length always equals the number of
    stages in the sequence -- ticket 4.2). See this module's "Design:
    `RunStageRecord.key_outputs`/`.warnings`" section above for the exact mapping."""
    records = []
    for result in outcome.results:
        warnings: tuple[str, ...] = (
            (result.summary,) if result.status in (StageStatus.WARN, StageStatus.FAIL) else ()
        )
        records.append(
            RunStageRecord(
                stage=result.stage,
                status=result.status,
                key_outputs=dict(result.detail),
                warnings=warnings,
            )
        )
    return tuple(records)


def _build_run_results(artifacts: "RunArtifacts") -> RunResults:
    """`RunRecord.results` -- every field independently `None` if its own upstream stage
    did not complete. See `RunResults`'s own docstring above."""
    return RunResults(
        comparison=artifacts.comparison_result,
        current_compliance=artifacts.compliance_report,
        proposed_compliance=artifacts.proposed_compliance_report,
        proposed_compliance_within_tolerance=artifacts.proposed_compliance_within_tolerance,
        proposed_weights=(
            artifacts.optimization_result.weights
            if artifacts.optimization_result is not None
            else None
        ),
        quality_report=artifacts.quality_report,
    )


def build_run_record(full_run_result: "FullRunResult", execution_id: str) -> RunRecord:
    """Assemble a `RunRecord` from a completed or halted `full_run_result`, plus a
    pre-generated `execution_id`.

    `execution_id` is generated exactly once per real execution by the
    caller (`pipeline.identity.execution_id()`, ticket 4.4b) -- this
    function never calls it itself, since `execution_id()` takes no
    arguments and must not be implicitly re-derived per TECH_SPEC.md §6.1's
    own "Monotonic unique id per execution" contract.

    `identity.result_digest` is genuinely computed (via `pipeline.identity`'s
    `build_canonical_analytical_result`/`result_digest`) when
    `full_run_result.outcome.halted` is `False`, and is `None` --
    never a placeholder -- when it is `True`. See this module's "RunRecord"
    section docstring above for the full design rationale, including the
    deferred-import resolution of the `pipeline.context` <-> `pipeline.
    identity`/`pipeline.stages` import cycle this function's own body
    exists inside of.
    """
    # Deferred import -- see this module's top-of-file "RunRecord (below) is
    # built FROM ..." comment for why this cannot be a module-level import.
    from portfolio_decision_engine.pipeline.identity import (
        analysis_fingerprint,
        build_canonical_analytical_result,
        result_digest,
    )

    outcome = full_run_result.outcome
    artifacts = full_run_result.artifacts
    context = full_run_result.context

    fingerprint = analysis_fingerprint(context) if context is not None else None

    digest: str | None
    if outcome.halted:
        digest = None
    else:
        assert context is not None, (
            "build_run_record: outcome.halted is False but context is None -- "
            "run_full_pipeline never produces this combination (a completed run "
            "always has a RunContext); if this fires, it is a bug upstream of "
            "this function."
        )
        digest = result_digest(build_canonical_analytical_result(context, artifacts))

    identity = RunIdentity(
        analysis_fingerprint=fingerprint,
        execution_id=execution_id,
        result_digest=digest,
    )

    return RunRecord(
        identity=identity,
        inputs=_build_run_inputs(context),
        provenance=_build_run_provenance(artifacts),
        conventions=_conventions_used(artifacts),
        stages=_stage_records(outcome),
        results=_build_run_results(artifacts),
        explanation=artifacts.explanation,
        terminal_status=RunTerminalStatus(
            completed=not outcome.halted, halted_at=outcome.halted_at
        ),
    )


# =============================================================================
# RunRecord JSON serialization -- TECH_SPEC.md §6.5. BUILD_BACKLOG.md ticket 6.8.
# =============================================================================
#
# Acceptance criterion (verbatim): "Downloadable, valid JSON."
#
# --- Scope: what this ticket is, and is not ---------------------------------
#
# `build_run_record` (above, ticket 4.5) builds the Python `RunRecord`
# structure TECH_SPEC.md §6.5 describes; it deliberately does not
# serialize it ("no JSON serialisation ... `api`/`web` remain placeholder
# packages" -- that section's own top-of-block docstring, unmodified
# above). This ticket closes that gap: `run_record_to_json_dict` (below)
# turns a real `RunRecord` into a genuinely JSON-serializable Python
# structure (`dict`/`list`/`str`/`float`/`int`/`bool`/`None`) -- consumed
# by `api/app.py`'s `GET /runs/{execution_id}/record` download route
# (TECH_SPEC.md §10's own API surface table) and by
# `web/templates/_run_record.html`'s "viewable" rendering on the result
# page (MVP_SPEC.md §4 S2 element 10: "Run record -- the manifest,
# viewable and downloadable."). Actually calling `json.dumps` on the
# resulting `dict` is left to each caller (`api/app.py`) -- this module
# stays free of a hardcoded JSON text-formatting choice (indentation,
# separators) that is a presentation decision, not a structural one.
#
# --- Design: a new, independent recursive renderer, not a reuse of
#     `pipeline.identity._canonical_repr` --------------------------------------
#
# `pipeline/identity.py`'s private `_canonical_repr` already solves the
# identical *traversal* shape -- recurse through a frozen-dataclass tree,
# tuples, `Mapping`s, `enum.Enum`, `date`, `timedelta` -- for a different
# job: producing a single, rounded, hash-stable STRING for `result_digest`.
# That module marks `_canonical_repr` private (a leading underscore, no
# re-export) and rounds every float to `_CANONICAL_FLOAT_PRECISION`
# specifically so two runs whose floats differ only in, say, the
# seventeenth decimal digit digest identically -- a property this ticket's
# job does NOT want: the downloadable run record is meant to carry the
# real, full-precision analytical values a reader (or a downstream tool)
# might actually consume, not a digest-stable approximation of them.
# `_run_record_json_value` (below) is therefore a new, independent
# recursive renderer, written for this ticket, producing genuine JSON
# types rather than a hashable string -- mirroring `_canonical_repr`'s
# overall traversal shape without importing or calling that function.
#
# --- Design: per-type rendering choices, disclosed ---------------------------
#
#   - `enum.Enum` members (`StageStatus`, `StageName`, and -- deeper in
#     `RunResults` -- `domain.mandate.RuleStatus`, `domain.quality.
#     CheckStatus`) render as their `.name` (e.g. `"PASS"`, `"VALIDATE"`),
#     never `.value` -- the same choice `pipeline.identity._canonical_
#     repr` already made for the same enum kinds
#     (`f"{type(value).__name__}.{value.name}"`), and a stable,
#     human-readable identifier rather than a raw underlying int
#     (`CheckStatus` is an `IntEnum`).
#   - `date`/`datetime` render as `.isoformat()` -- unambiguous,
#     machine-parseable, matching `pipeline.identity.analysis_
#     fingerprint`'s/`_canonical_repr`'s own choice for `date`.
#   - `timedelta` renders as `.total_seconds()`, a genuine JSON number --
#     matching `pipeline.identity`'s own `total_seconds()` precedent for
#     the same type, but as a number rather than a fixed-precision string,
#     since this is a display/export structure, not a digest input.
#   - `float`/`int`/`str`/`bool`/`None` pass through as their native JSON
#     equivalents, unrounded -- see "Design: a new, independent recursive
#     renderer" above for why this deliberately does not reuse
#     `_canonical_repr`'s rounding.
#   - A dataclass instance renders as a JSON object keyed by declared
#     field name, in declared field order. `dataclasses.fields(value)`
#     skips `ClassVar`-annotated attributes (e.g. `PortfolioExpectedReturn.
#     convention`) by Python's own data model, so those are never emitted
#     here either -- mirroring `_canonical_repr`'s identical, already-
#     reviewed omission of the same `ClassVar` convention fields.
#   - A `Mapping` (e.g. `Weights`/`ComponentRiskContribution` --
#     `domain/portfolio.py`'s `TickerLabelled`; `CheckResult.
#     measured_value`; `RuleEvaluation.measured_value`; `RunStageRecord.
#     key_outputs`) renders as a JSON object, its keys sorted
#     (`sorted(value, key=str)`) for deterministic output regardless of
#     the `Mapping`'s own iteration order -- `TickerLabelled.__iter__`
#     already yields sorted tickers (TECH_SPEC.md §7), so this is a no-op
#     there, but is applied uniformly rather than only where it happens to
#     already hold.
#   - A `tuple`/`list` renders as a JSON array, in the SAME order as the
#     input -- never re-sorted here, since every tuple/list appearing in
#     this tree (`RunRecord.stages`, `RunProvenanceSemantic.coverage`,
#     `Explanation.statements`, `TradeList.trades`, ...) is already
#     constructed in a deliberate, meaningful order (`StageName` order,
#     ticker-sorted order, template-priority order, magnitude-descending
#     order) upstream, per each type's own docstring -- re-sorting here
#     would discard that meaning.
#   - Anything else raises `TypeError` -- TECH_SPEC.md §9: "A crash is
#     preferable to a wrong number." A value type this renderer does not
#     recognise must not be silently stringified or dropped.
#
# --- Design: the top-level structure preserves `RunRecord`'s own field
#     grouping, not flattened ------------------------------------------------
#
# `RunRecord` (above) is itself a dataclass, so `_run_record_json_value
# (record)` returns a JSON object keyed exactly `identity` / `inputs` /
# `provenance` / `conventions` / `stages` / `results` / `explanation` /
# `terminal_status` -- `RunRecord`'s own declared field order, per this
# module's own "RunRecord" section docstring ("Design: mirrors the
# document's own top-level shape structurally") -- and `provenance` in
# turn nests two distinct sub-objects, `semantic` and `operational`,
# because `RunProvenance` is itself a dataclass with exactly those two
# fields. The deterministic/operational separation TECH_SPEC.md §6.5
# requires ("The separation is explicit in the document structure") is
# therefore genuinely present in the JSON output too, not merely in the
# Python type this function was built from.


def _run_record_json_value(value: object) -> Any:
    """Recursively render `value` into a JSON-serializable structure.

    See this module's "RunRecord JSON serialization" section docstring
    (above) for the full, disclosed, per-type contract this implements.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, enum.Enum):
        return value.name
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return value.total_seconds()
    if isinstance(value, (float, int, str)):
        return value
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            f.name: _run_record_json_value(getattr(value, f.name))
            for f in dataclasses.fields(value)
        }
    if isinstance(value, _ABCMapping):
        return {str(key): _run_record_json_value(value[key]) for key in sorted(value, key=str)}
    if isinstance(value, (tuple, list)):
        return [_run_record_json_value(item) for item in value]
    raise TypeError(
        f"run_record_to_json_dict: no JSON representation defined for value of type "
        f"{type(value)!r} ({value!r}) -- add explicit handling to _run_record_json_value "
        "rather than falling back to an ambiguous default"
    )


def run_record_to_json_dict(record: RunRecord) -> dict[str, Any]:
    """Render `record` into a genuinely JSON-serializable `dict`.

    Top-level keyed exactly `identity`/`inputs`/`provenance`/
    `conventions`/`stages`/`results`/`explanation`/`terminal_status` --
    `RunRecord`'s own declared field order, preserved rather than
    flattened, so the deterministic/operational separation TECH_SPEC.md
    §6.5 requires stays "explicit in the document structure" in the JSON
    output too. See this module's "RunRecord JSON serialization" section
    docstring (above) for the full per-type rendering contract.

    The caller (`api/app.py`) is responsible for `json.dumps`-ing the
    returned `dict` -- see this module's "Scope" note above for why that
    presentation choice is left out of this function.
    """
    rendered = _run_record_json_value(record)
    assert isinstance(rendered, dict), (
        "run_record_to_json_dict: RunRecord is itself a dataclass, so "
        "_run_record_json_value(record) always returns a dict -- if this fires, it is a bug "
        "in _run_record_json_value's own dataclass branch."
    )
    return rendered
