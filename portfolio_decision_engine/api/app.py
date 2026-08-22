"""The FastAPI application instance — BUILD_BACKLOG.md ticket 6.1.

TECH_SPEC.md §3.1 names `api/` as: "FastAPI. Routes, Pydantic schemas,
template rendering." This module holds the `FastAPI()` app instance and
routes; `api/schemas.py` holds the Pydantic schema this module's stub
route validates against.

--- Scope of this ticket, stated explicitly --------------------------------

TECH_SPEC.md §10's own API surface table lists `GET /` (start-a-run
page) and `POST /runs` (executes a run; renders the result) as Scope A
routes — BUILD_BACKLOG.md tickets 6.2 and 6.3 respectively build their
real behaviour (fixture/upload/mandate selection; the actual
`run_full_pipeline` call and result rendering). Neither is built here.

This ticket's own acceptance criterion is "Malformed payloads rejected
by schema, not by the domain" — proving that requires an endpoint that
actually accepts `RunSubmissionRequest` over HTTP, so a test can send it
a real request and observe FastAPI's own automatic request-validation
behaviour (see `tests/test_api_boundary.py` for why that test drives
this app directly over raw ASGI rather than via
`fastapi.testclient.TestClient` — an environment dependency gap, not a
design choice). `submit_run`, below, is that endpoint:
a deliberately minimal, provisional stub that validates the payload
against `RunSubmissionRequest` and returns a trivial acknowledgment.
It does NOT execute the pipeline, select a fixture, parse an uploaded
CSV, or render a template — ticket 6.3 replaces this function's body
with the real call to `pipeline.stages.run_full_pipeline` plus result
rendering; this ticket only needs the boundary (schema validation)
demonstrated.

`run_full_pipeline` is imported below and referenced only in this
docstring/comment context (never called) so that a test can monkeypatch
this exact module attribute and assert it is never invoked, proving the
domain layer is never reached by a request FastAPI's own validation has
already rejected.
"""

from __future__ import annotations

from fastapi import FastAPI, status
from fastapi.responses import JSONResponse

from portfolio_decision_engine.api.schemas import RunSubmissionRequest
from portfolio_decision_engine.pipeline.stages import run_full_pipeline  # noqa: F401

app = FastAPI(title="Portfolio Decision Engine")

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
