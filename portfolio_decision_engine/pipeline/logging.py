"""Structured JSON logging — TECH_SPEC.md §9. BUILD_BACKLOG.md ticket 4.7.

Acceptance criterion, verbatim: "Every record carries `execution_id`,
`analysis_fingerprint` and `stage`; a grep for `print(` in `domain/`,
`pipeline/`, `adapters/` returns nothing."

TECH_SPEC.md §9, the two sentences this module implements:

    Structured logging (`structlog` or stdlib JSON formatter), every
    record carrying `execution_id`, `analysis_fingerprint` and `stage`.
    Zero `print()` statements ...

    Log levels: `INFO` for stage transitions and key outputs, `WARNING`
    for WARN checks, `ERROR` for FAIL, `DEBUG` for solver internals.

--- Design: structlog, routed through the stdlib `logging` module -------

`structlog>=24.1,<26` is already an approved, already-installed
dependency (`pyproject.toml` §1 technology decisions — TECH_SPEC.md §9
offers "`structlog` or stdlib JSON formatter" as an explicit either/or;
since `structlog` is already present and already declared for exactly
this purpose, using it is not "a new dependency" — the more conservative
reading of that choice). It is configured here to render every record as
a single JSON string and hand that string to Python's stdlib `logging`
module (`structlog.stdlib.LoggerFactory`) rather than writing to stdout
directly — this is the "stdlib JSON formatter" half of TECH_SPEC.md §9's
either/or, composed with `structlog`'s processor pipeline rather than
chosen instead of it. Two direct, disclosed benefits of this choice:

  - it is testable with pytest's ordinary `caplog` fixture (which hooks
    the stdlib `logging` machinery), with no extra stdout-capture
    plumbing;
  - it never itself calls `print(...)` — satisfying this ticket's own
    "zero `print()` statements" requirement for the logging mechanism's
    own code, not only for its callers.

This module's own file is named `logging.py`, inside `pipeline/`, and it
does `import logging` (the stdlib module) at module scope. This is safe:
Python 3 import statements are absolute by default (no implicit
same-package shadowing) — `import logging` here resolves to the stdlib
module, never to this file itself. Verified directly by this module's
own tests (`tests/test_logging.py`), not merely asserted here.

--- Design: what "stage" is fixed to -------------------------------------

`stage` is `StageName.value` (a plain string, e.g. `"INGEST"`) — the
`StageName` enum member itself is not JSON-serialisable through
`structlog`'s default `JSONRenderer` (`stdlib json.dumps` has no built-in
`Enum` support), so the string identity is what is actually bound onto
every record, mirroring how every other digest/fingerprint in this
codebase already renders an `Enum` by its own name/value rather than by
Python `repr()` (see `pipeline/identity.py`'s `_canonical_repr`).

--- Design: log-level mapping, and what is deliberately NOT wired here ---

`log_stage_result` maps `StageStatus.PASS -> INFO`, `.WARN -> WARNING`,
`.FAIL -> ERROR`, exactly TECH_SPEC.md §9's table. `StageStatus.NOT_RUN`
emits no record at all — a `NOT_RUN` stage was never actually executed
(see `pipeline/context.py`'s own `NOT_RUN_SUMMARY` discipline: there is
nothing genuine to report about a stage that never ran), and
`pipeline/runner.py`'s short-circuit loop never calls a skipped stage's
closure in the first place, so the per-stage logging hook this module
wires into (`pipeline/stages.py`'s `build_stage_sequence`) is never even
reached for a `NOT_RUN` entry — there is no separate suppression logic
needed here.

`DEBUG` for "solver internals" (TECH_SPEC.md §9's fourth log level) is
deliberately NOT wired into `pipeline/stages.py`'s `_stage_optimize`
by this ticket. Doing so would require threading a per-stage logger
parameter through every one of the eight already-reviewed `_stage_*`
function signatures (today each is a plain `Callable[[RunContext],
StageResult]` closure with no logger parameter at all), which is a
materially larger, broader-reaching change than an "S"-effort ticket
whose brief itself flags this exact trade-off ("use judgment on how
much to wire vs. what would be scope creep into the optimizer's own
file"). The mechanism itself supports `DEBUG` (`get_stage_logger(...)
.debug(...)`, exercised directly by this module's own tests); wiring a
specific solver-internals call site is left to a later ticket. Recorded
under this builder's own `OPEN_QUESTIONS`, not hidden.

Also deliberately NOT built here: an "unexpected exceptions are logged
with the `execution_id` [...] and render an honest error page"
catch-log-reraise wrapper (TECH_SPEC.md §9's second bullet). That
behaviour belongs at the boundary that renders a page — the FastAPI
route handler — and `api/` is still an empty placeholder package (no
ticket has built it yet). `pipeline/runner.py`'s own, already-reviewed
`run_pipeline` deliberately performs NO `try/except` around stage
execution at all (ticket 4.2's own documented rationale: "a crash is
preferable to a wrong number" — the exception must propagate completely
unmodified), and this ticket does not touch that contract. This module
only supplies the per-stage-completion logging TECH_SPEC.md §9's third
bullet actually asks this ticket to wire "at minimum".
"""

from __future__ import annotations

import logging
import sys
from typing import Mapping

import structlog

from portfolio_decision_engine.pipeline.context import StageName, StageResult, StageStatus

_LOGGER_NAME = "portfolio_decision_engine.pipeline"

_LEVEL_METHOD_BY_STATUS: Mapping[StageStatus, str] = {
    StageStatus.PASS: "info",
    StageStatus.WARN: "warning",
    StageStatus.FAIL: "error",
}

_configured = False


def _configure_once() -> None:
    """Configure `structlog` + stdlib `logging` exactly once per process.

    Idempotent — safe to call from every `get_stage_logger()` invocation
    (there is no per-run or per-stage re-configuration; structlog's own
    global configuration is process-wide, matching stdlib `logging`'s
    own model).
    """
    global _configured
    if _configured:
        return

    root = logging.getLogger()
    if not root.handlers:
        handler = logging.StreamHandler(stream=sys.stdout)
        handler.setFormatter(logging.Formatter("%(message)s"))
        root.addHandler(handler)
    root.setLevel(logging.DEBUG)

    structlog.configure(
        processors=[
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.JSONRenderer(),
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )
    _configured = True


def get_stage_logger(
    execution_id: str, analysis_fingerprint: str | None, stage: StageName
) -> structlog.stdlib.BoundLogger:
    """A logger pre-bound with the three fields this ticket's AC requires on every record.

    `execution_id`/`analysis_fingerprint`/`stage` are bound once here so
    every subsequent `.info(...)`/`.warning(...)`/`.error(...)`/
    `.debug(...)` call on the returned logger carries all three
    automatically — a caller cannot forget to attach one.
    """
    _configure_once()
    logger = structlog.get_logger(_LOGGER_NAME)
    return logger.bind(
        execution_id=execution_id,
        analysis_fingerprint=analysis_fingerprint,
        stage=stage.value,
    )


def log_stage_result(logger: structlog.stdlib.BoundLogger, result: StageResult) -> None:
    """Emit one record for `result`, at the level TECH_SPEC.md §9's table assigns its status.

    `PASS -> INFO`, `WARN -> WARNING`, `FAIL -> ERROR`. `NOT_RUN` emits
    nothing — see this module's own docstring ("Design: log-level
    mapping") for why.
    """
    method_name = _LEVEL_METHOD_BY_STATUS.get(result.status)
    if method_name is None:
        return
    method = getattr(logger, method_name)
    method("stage_completed", summary=result.summary, detail=dict(result.detail))
