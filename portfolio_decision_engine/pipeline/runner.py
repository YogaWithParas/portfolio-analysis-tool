"""Sequential runner, short-circuit on FAIL — TECH_SPEC.md §3.1 / §3.4 / §4.

BUILD_BACKLOG.md ticket 4.2. Acceptance criterion, verbatim: "On `FAIL`,
downstream stages report `NOT_RUN`; the run terminates cleanly (AC-1)."

MVP_SPEC.md AC-1: "Every stage reports PASS/WARN/FAIL; every stage
downstream of a FAIL reports NOT_RUN." TECH_SPEC.md §4: "`NOT_RUN`
propagates to every stage downstream of a `FAIL`."

--- Scope: what this ticket is, and is not --------------------------------

This ticket builds the sequencing mechanism only:

  - `pipeline/stages.py` — the eight real stages (ticket 4.3) — NOT
    built here. This module is exercised in its own tests against
    fabricated fake stages, exactly as ticket 0.5's import-boundary
    test and ticket 1.1's conventions test were exercised against
    fabricated fixtures rather than the not-yet-built real thing.
  - `pipeline/identity.py` — `analysis_fingerprint`, `execution_id`,
    `result_digest` (tickets 4.4a/4.4b/4.4c) — NOT referenced here.
    `RunOutcome` below carries only what this ticket owns: the ordered
    per-stage results and whether/where the run halted. It does not
    invent an `execution_id` or `result_digest` field.
  - `RunRecord` (ticket 4.5) — NOT built here.

--- Design: the minimal stage contract ------------------------------------

TECH_SPEC.md §3.4: "a single-process sequential runner... Every
property the pipeline needs to demonstrate — defined stage contracts,
gating, short-circuit, per-stage logging, a run record, reproducibility
— is achievable in domain code." This ticket's job is exactly "gating"
and "short-circuit": execute stages in order against a shared
`RunContext`, and the instant one reports `FAIL`, stop executing and
record every remaining stage as `NOT_RUN` without calling it.

That last requirement — recording a not-yet-executed stage as
`NOT_RUN` — is what shapes the stage contract. `StageResult.not_run(stage)`
(ticket 4.1) requires the stage's `StageName` *before* the stage is
ever invoked, because a `NOT_RUN` stage is by definition one that was
never given the chance to run. A bare `Callable[[RunContext], StageResult]`
cannot supply its own name without being called first, so `PipelineStage`
below pairs a `StageName` with the callable explicitly. This is the
smallest addition that makes short-circuit constructible at all; it is
not a guess at ticket 4.3's stage *output* shape.

How a later stage obtains state produced by an earlier one (e.g.
TRANSFORM's μ/Σ for ANALYZE, per TECH_SPEC.md §4 STAGE 3's "computed
once ... and passed by reference to every downstream stage") is
deliberately not decided here. `PipelineStage.run` takes exactly a
`RunContext` and returns exactly a `StageResult` — the minimal contract
ticket 4.3's real stages must satisfy. Whether ticket 4.3 threads
inter-stage state via closures over shared mutable state, or some
other mechanism, is that ticket's own design question; inventing an
answer now would be scope creep on a ticket that owns sequencing only.

--- Design: does the runner need its own exception handling? --------------

TECH_SPEC.md §9, verbatim: "A stage catches its own typed exceptions
and converts them to `StageResult(FAIL, ...)`. Unexpected exceptions
propagate, are logged with the `execution_id`, and render an honest
error page. **A crash is preferable to a wrong number.**"

Read literally, this assigns exception handling to the stage, not to
whatever calls it. A stage that encounters a condition it recognises
(e.g. `InsufficientHistory`) is already obligated to catch it itself
and return `StageResult.fail(...)` — by the time the runner receives a
result at all, that case has already been converted to data. The
runner would only ever *see* a raised exception in the case §9 calls
"unexpected" — and §9 is explicit that those must propagate rather
than be caught, logged-and-swallowed, or converted into a synthetic
`FAIL` result on the stage's behalf. A runner-level `try/except` around
`stage.run(context)` that turned an unanticipated exception into a
`StageResult.fail(...)` would silently manufacture a plausible-looking
`FAIL` for a condition nobody validated — exactly the "wrong number"
§9 says a crash is preferable to.

Conclusion: `run_pipeline` below does **not** wrap stage execution in
any `try/except`. It calls `stage.run(context)` directly. If a stage
raises an exception the *stage* did not itself catch and convert, that
exception propagates unmodified out of `run_pipeline` to its caller,
unchanged and with its original traceback — consistent with "a crash
is preferable to a wrong number." "The run terminates cleanly" (this
ticket's acceptance criterion) describes the well-defined `RunOutcome`
returned for the PASS/WARN/FAIL/NOT_RUN cases the stage contract
itself defines; it is not a claim that every conceivable failure mode
is caught and converted into that return value; §9's crash-over-wrong-
number principle is deliberately the exception to "terminates cleanly."
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Sequence

from portfolio_decision_engine.pipeline.context import (
    RunContext,
    StageName,
    StageResult,
    StageStatus,
)

# --- The minimal stage contract --------------------------------------------


@dataclass(frozen=True)
class PipelineStage:
    """One stage runnable by the sequential runner.

    See this module's own docstring ("Design: the minimal stage
    contract") for why `name` is carried alongside `run` rather than
    `run` alone: on short-circuit, `StageResult.not_run(name)` must be
    constructible for a stage that is never actually called, and that
    requires knowing its `StageName` up front.

    `run` is a callable taking exactly the shared `RunContext` and
    returning exactly a `StageResult` for `name`. The runner does not
    inspect or rely on `run`'s internals beyond that contract.
    """

    name: StageName
    run: Callable[[RunContext], StageResult]


# --- The runner's own result ------------------------------------------------


@dataclass(frozen=True)
class RunOutcome:
    """What `run_pipeline` returns: the ordered per-stage results and halt state.

    Deliberately minimal, per this ticket's scope boundaries: no
    `execution_id`, `analysis_fingerprint` or `result_digest` field —
    those belong to tickets 4.4a/4.4b/4.4c and are not guessed at here.

    - `results`: every stage's `StageResult`, in execution order, one
      per stage in the sequence passed to `run_pipeline` — including
      `NOT_RUN` entries for stages downstream of a `FAIL`. Its length
      always equals the number of stages the runner was given.
    - `halted`: `True` iff some stage reported `FAIL` and short-circuit
      occurred.
    - `halted_at`: the `StageName` of the stage that reported `FAIL`,
      or `None` if the run completed without any `FAIL`.
    """

    results: tuple[StageResult, ...]
    halted: bool
    halted_at: StageName | None

    def __post_init__(self) -> None:
        if self.halted and self.halted_at is None:
            raise ValueError("RunOutcome.halted_at must be set when halted is True")
        if not self.halted and self.halted_at is not None:
            raise ValueError("RunOutcome.halted_at must be None when halted is False")


# --- The runner --------------------------------------------------------------


def run_pipeline(context: RunContext, stages: Sequence[PipelineStage]) -> RunOutcome:
    """Execute `stages` in order against `context`, short-circuiting on `FAIL`.

    MVP_SPEC.md AC-1 / TECH_SPEC.md §4: "`NOT_RUN` propagates to every
    stage downstream of a `FAIL`." Each stage in `stages` is executed
    in the given order by calling `stage.run(context)`. The instant a
    stage's `StageResult.status` is `StageStatus.FAIL`, execution stops:
    every remaining stage in `stages` is recorded with
    `StageResult.not_run(stage.name)` and is never actually called.
    `PASS` and `WARN` both continue to the next stage, matching
    MVP_SPEC.md §3's status table ("Continue" for both).

    No stage exception handling is performed here — see this module's
    own docstring ("Design: does the runner need its own exception
    handling?") for the reasoning. An exception raised by `stage.run`
    propagates directly out of this function.
    """
    results: list[StageResult] = []
    halted_at: StageName | None = None

    for stage in stages:
        if halted_at is not None:
            results.append(StageResult.not_run(stage.name))
            continue

        result = stage.run(context)
        results.append(result)

        if result.status is StageStatus.FAIL:
            halted_at = stage.name

    return RunOutcome(
        results=tuple(results),
        halted=halted_at is not None,
        halted_at=halted_at,
    )
