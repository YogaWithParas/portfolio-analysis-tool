"""The FastAPI application instance — BUILD_BACKLOG.md tickets 6.1 and 6.2.

TECH_SPEC.md §3.1 names `api/` as: "FastAPI. Routes, Pydantic schemas,
template rendering." This module holds the `FastAPI()` app instance and
routes; `api/schemas.py` holds the Pydantic schema `POST /runs`
validates against.

--- Ticket 6.1 (`POST /runs` stub) ------------------------------------------

TECH_SPEC.md §10's own API surface table lists `GET /` (start-a-run
page) and `POST /runs` (executes a run; renders the result) as Scope A
routes. Ticket 6.1's own acceptance criterion was "Malformed payloads
rejected by schema, not by the domain" — proving that requires an
endpoint that actually accepts `RunSubmissionRequest` over HTTP, so a
test can send it a real request and observe FastAPI's own automatic
request-validation behaviour (see `tests/test_api_boundary.py` for why
that test drives this app directly over raw ASGI rather than via
`fastapi.testclient.TestClient` — an environment dependency gap, not a
design choice). `submit_run`, below, is that endpoint:
a deliberately minimal, provisional stub that validates the payload
against `RunSubmissionRequest` and returns a trivial acknowledgment.
It does NOT execute the pipeline, select a fixture, parse an uploaded
CSV, or render a template — ticket 6.3 replaces this function's body
with the real call to `pipeline.stages.run_full_pipeline` plus result
rendering; ticket 6.1 only needed the boundary (schema validation)
demonstrated, and this ticket (6.2) does not touch `submit_run`'s body.

`run_full_pipeline` is imported below and referenced only in this
docstring/comment context (never called) so that a test can monkeypatch
this exact module attribute and assert it is never invoked, proving the
domain layer is never reached by a request FastAPI's own validation has
already rejected.

--- Ticket 6.2 (`GET /` — start a run) --------------------------------------

MVP_SPEC.md §4, screen S1 ("Start a run", read directly this session):
the screen lets the user choose a stored example portfolio or upload a
CSV, choose a mandate, optionally set an as-of date, then submit — and
states of this screen, "Deliberately: no wizard, no settings panel, no
account." `start_run_page`, below, is that screen's route: a
server-rendered (Jinja2, no JavaScript per TECH_SPEC.md §1.1) HTML page
offering fixture selection (all three fixtures actually present under
`fixtures/`, discovered from the real directory listing rather than
hardcoded — see `_discover_fixtures`), a CSV upload/paste option, and a
mandate selector populated from the mandate ids actually loaded from
`config/mandates.yaml` (see `_discover_mandate_ids`) — never a set of
ids invented independently of that file. The rendered form's own
`action="/runs"`/`method="post"` targets the existing `POST /runs`
route above; ticket 6.3 owns wiring that submission all the way through
to `run_full_pipeline` and result rendering, so this ticket does not
require the browser's form-encoded body to already match
`RunSubmissionRequest`'s JSON shape.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]  # PyYAML ships no inline type stubs
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from fastapi.templating import Jinja2Templates

from portfolio_decision_engine.adapters.mandates import DEFAULT_MANDATES_CONFIG_PATH
from portfolio_decision_engine.api.schemas import RunSubmissionRequest
from portfolio_decision_engine.pipeline.stages import run_full_pipeline  # noqa: F401

app = FastAPI(title="Portfolio Decision Engine")

# `Path(__file__).resolve().parent.parent` from
# `portfolio_decision_engine/api/app.py` is `portfolio_decision_engine/`,
# matching `adapters/mandates.py`'s own `DEFAULT_MANDATES_CONFIG_PATH`
# derivation for the sibling `fixtures/` directory.
FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"
TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "web" / "templates"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# Human-readable labels for the three demonstration fixtures, reproduced
# from MVP_SPEC.md §6's own subsection headings (read directly this
# session): 6.1 "HAPPY PATH" (`sample-balanced`), 6.2 "PRIMARY FAILURE
# PATH" (`sample-broken-data`), 6.3 "SECONDARY FAILURE PATH"
# (`sample-bad-input`). Presentation only -- `_discover_fixtures` below
# still lists ids from the real directory, and a fixture id with no
# entry here is still shown (labelled with its own id), never hidden.
_FIXTURE_LABELS: dict[str, str] = {
    "sample-balanced": "HAPPY PATH — a valid portfolio that breaches its mandate",
    "sample-broken-data": "PRIMARY FAILURE PATH — halts at VALIDATE; data cannot be trusted",
    "sample-bad-input": "SECONDARY FAILURE PATH — malformed input rejected at INGEST",
}


def _discover_fixtures() -> list[dict[str, str]]:
    """List the stored demonstration fixtures actually present under `fixtures/`.

    Discovers ids from the real directory listing rather than a
    hardcoded assumption, so `GET /` never advertises a fixture that
    does not exist on disk and never silently omits one that does.
    Non-fixture entries (`__pycache__`, dotfiles) are excluded.
    """
    if not FIXTURES_DIR.is_dir():
        return []
    fixture_ids = sorted(
        entry.name
        for entry in FIXTURES_DIR.iterdir()
        if entry.is_dir() and not entry.name.startswith("__") and not entry.name.startswith(".")
    )
    return [{"id": fid, "label": _FIXTURE_LABELS.get(fid, fid)} for fid in fixture_ids]


def _discover_mandate_ids() -> list[str]:
    """List the mandate ids currently defined in `config/mandates.yaml`.

    Reads the same file `adapters/mandates.py`'s `load_mandate` reads --
    this function imports that module's `DEFAULT_MANDATES_CONFIG_PATH`
    constant rather than duplicating the path, so the two never drift --
    but performs its own minimal `yaml.safe_load` here rather than
    calling into `adapters/mandates.py`'s private, single-mandate-lookup
    helper, since this ticket's own scope (see this module's docstring)
    does not touch `adapters/`. Never invents a mandate id independently
    of this file; returns an empty list (not a fabricated fallback) if
    the file is missing or malformed.
    """
    try:
        raw_text = DEFAULT_MANDATES_CONFIG_PATH.read_text(encoding="utf-8")
        parsed = yaml.safe_load(raw_text)
    except (OSError, yaml.YAMLError):
        return []
    if not isinstance(parsed, dict):
        return []
    mandates_section = parsed.get("mandates")
    if not isinstance(mandates_section, dict):
        return []
    return sorted(mandates_section)


@app.get("/")
def start_run_page(request: Request) -> Any:
    """`GET /` — MVP_SPEC.md §4 screen S1, "Start a run" (BUILD_BACKLOG.md ticket 6.2).

    Renders `web/templates/start_run.html` with the fixtures actually on
    disk (`_discover_fixtures`) and the mandate ids actually configured
    (`_discover_mandate_ids`) as its own context -- see this module's
    docstring for the full rationale.
    """
    return templates.TemplateResponse(
        request,
        "start_run.html",
        {"fixtures": _discover_fixtures(), "mandate_ids": _discover_mandate_ids()},
    )


# Every payload `submit_run` (below) was actually invoked with — i.e.
# every payload that passed `RunSubmissionRequest`'s own validation and
# reached this module's handler body. Tests read this list directly to
# prove a rejected (malformed) payload never reached the handler at
# all, as opposed to merely never reaching the domain layer beyond it.
accepted_submissions: list[RunSubmissionRequest] = []


@app.post("/runs", status_code=status.HTTP_202_ACCEPTED)
def submit_run(payload: RunSubmissionRequest) -> JSONResponse:
    """PROVISIONAL stub — see this module's docstring.

    FastAPI resolves `payload: RunSubmissionRequest` by validating the
    request body against that schema *before* this function body ever
    executes. A malformed body never reaches this line; FastAPI itself
    returns its own automatic `422 Unprocessable Entity` response
    instead. This function's body therefore only ever runs for an
    already-schema-valid payload, and — being a provisional stub — it
    does nothing with that payload beyond recording it and
    acknowledging receipt. Ticket 6.3 replaces this body with a real
    call to `run_full_pipeline` (imported above) and template
    rendering of the result.
    """
    accepted_submissions.append(payload)
    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content={"accepted": True, "mandate_id": payload.mandate_id},
    )
