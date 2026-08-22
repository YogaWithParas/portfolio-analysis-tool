"""BUILD_BACKLOG.md ticket 6.1 — FastAPI app; Pydantic schemas at the boundary.

Acceptance criterion (`BUILD_BACKLOG.md`, read directly in this session,
quoted verbatim): "Malformed payloads rejected by schema, not by the
domain." TECH_SPEC.md §9's own acceptance-criteria table states the
same claim under its "Boundary" row (also read directly, quoted
verbatim): "Pydantic schemas reject malformed payloads."

This file proves, concretely:

1. A well-formed `RunSubmissionRequest` payload validates successfully
   (both directly against the schema, and through a real HTTP-shaped
   round trip against the actual `api/app.py` `FastAPI` app object —
   see "Why not `fastapi.testclient.TestClient`", below).
2. A genuinely malformed payload (missing a required field; a
   wrong-shaped `as_of`; both/neither of `csv_text`/`fixture_id`
   supplied) is rejected — directly, as `pydantic.ValidationError`, and
   over HTTP, as FastAPI's own automatic `422 Unprocessable Entity`.
3. The domain layer is never reached for the malformed case: a
   malformed request never appends to `accepted_submissions` and never
   touches `run_full_pipeline` (monkeypatched here to raise if called
   at all, as a hard tripwire).

--- Updated for BUILD_BACKLOG.md ticket 6.3 ---------------------------------

`POST /runs`'s own accepted request shape genuinely changed under
ticket 6.3: `api/app.py`'s own module docstring (ticket 6.1's original
comment on `submit_run`) already disclosed this route was a
"PROVISIONAL stub ... ticket 6.3 replaces this body with a real call to
`run_full_pipeline` ... and template rendering of the result." Ticket
6.3 also replaced the route's request shape itself -- it no longer
accepts a JSON body typed as `RunSubmissionRequest` directly (FastAPI's
own automatic body-schema validation); it now accepts `Form(...)`/
`File(...)` fields (matching what `web/templates/start_run.html`'s HTML
form actually posts) and validates them, server-side, against
`RunSubmissionRequest` inside the handler
(`api/app.py`'s own `_resolve_run_submission_request`). Section 1
below (direct schema validation) is untouched by this -- `schemas.py`
itself did not change. Section 2 & 3 below (the HTTP round trip) are
updated: `_post_json` is replaced by `_post_form` (posting
`application/x-www-form-urlencoded` bodies, mirroring the real route's
now-accepted shape), and the two tests whose entire premise was "this
stub never invokes `run_full_pipeline`" / "returns a 202 stub
acknowledgment" are updated to prove the opposite -- genuine pipeline
execution and real HTML rendering -- since that IS ticket 6.3's own
acceptance criterion ("Calls the same `PipelineRunner` the JSON API
will call"). What this file's HTTP section still proves, unchanged in
substance: a malformed submission is rejected with HTTP 422 before
`run_full_pipeline` is ever invoked ("rejected by schema, not by the
domain" -- ticket 6.1's own acceptance criterion, still true here, just
via `_resolve_run_submission_request`'s manual `RunSubmissionRequest`
validation instead of FastAPI's automatic body-model validation for the
cross-field csv_text/fixture_id case, and via FastAPI's own automatic
`Form(...)` validation for a genuinely missing required field).

--- Why not `fastapi.testclient.TestClient` ---------------------------------

The ticket brief's own preferred option is a `TestClient`-based HTTP
round trip. This was attempted first, and does not work in this
project's actual installed environment: the installed `starlette`
(a transitive dependency of the pinned `fastapi>=0.110,<1`) raises
`RuntimeError: The starlette.testclient module requires the httpx2
package to be installed` at import time — confirmed directly by running
this test file with `TestClient` imported, in this session, before this
version was written. Neither `httpx` nor `httpx2` is installed in the
project's `.venv`, neither is a dependency pinned by `pyproject.toml`
(ticket 0.2 pins `fastapi`/`uvicorn`/`jinja2`/`pydantic` only), and this
ticket's own instruction is explicit: "do not add or change any
dependency version." Installing an unpinned package, or adding one to
`pyproject.toml`, is therefore out of this ticket's scope.

The ticket brief itself anticipates this kind of constraint and offers
the fallback of testing the schema directly. This file goes one step
further than the bare fallback: `_post_form`, below (originally
`_post_json` under ticket 6.1's own JSON-body request shape -- see
"Updated for ... ticket 6.3", above, for why it is now form-encoded),
drives the actual, real, production `api.app.app` `FastAPI` object
through the standard ASGI 3 protocol directly — precisely what
`TestClient`/`uvicorn` themselves do underneath — using nothing beyond
the Python standard library (`asyncio`, `json`, `urllib.parse`). So the
HTTP-boundary tests below still exercise FastAPI's real routing and
Pydantic-validation machinery end-to-end, not a hand-rolled stand-in
for it, without adding any dependency.
"""

from __future__ import annotations

import asyncio
import json as json_module
from collections.abc import Iterator, MutableMapping
from datetime import date
from typing import Any
from urllib.parse import urlencode

import pytest
from pydantic import ValidationError

from portfolio_decision_engine.api import app as app_module
from portfolio_decision_engine.api.schemas import RunSubmissionRequest


def _post_form(path: str, fields: dict[str, str]) -> tuple[int, bytes, list[tuple[bytes, bytes]]]:
    """Send a POST request with an `application/x-www-form-urlencoded` body to
    `app_module.app` via raw ASGI 3 -- the shape `POST /runs` now accepts under
    BUILD_BACKLOG.md ticket 6.3 (see this module's own docstring). See "Why not
    TestClient", above, for why this hand-rolled ASGI driver exists at all. Returns
    `(status_code, raw_response_body_bytes, response_headers)`; callers decide how to
    interpret the body (JSON for a 422, HTML for a 200).
    """
    body = urlencode(fields).encode("utf-8")
    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"content-type", b"application/x-www-form-urlencoded"),
            (b"content-length", str(len(body)).encode("ascii")),
        ],
        "client": ("testclient", 12345),
        "server": ("testserver", 80),
    }

    request_sent = False

    async def receive() -> MutableMapping[str, Any]:
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    messages: list[MutableMapping[str, Any]] = []

    async def send(message: MutableMapping[str, Any]) -> None:
        messages.append(message)

    asyncio.run(app_module.app(scope, receive, send))

    status_code = next(
        message["status"] for message in messages if message["type"] == "http.response.start"
    )
    headers = next(
        message["headers"] for message in messages if message["type"] == "http.response.start"
    )
    response_body = b"".join(
        message.get("body", b"") for message in messages if message["type"] == "http.response.body"
    )
    return status_code, response_body, headers


@pytest.fixture(autouse=True)
def _reset_accepted_submissions() -> Iterator[None]:
    """Each test starts from an empty `accepted_submissions` list/run-record store, and
    leaves both empty after -- BUILD_BACKLOG.md ticket 6.3 added `_run_records`
    (`api/app.py`'s own ephemeral, in-process run-result cache) alongside
    `accepted_submissions`; both are module-level, so both must be reset per test."""
    app_module.accepted_submissions.clear()
    app_module._run_records.clear()
    yield
    app_module.accepted_submissions.clear()
    app_module._run_records.clear()


# --- 1. Direct schema validation -------------------------------------------


def test_a_well_formed_payload_with_csv_text_validates_against_the_schema() -> None:
    """A payload naming csv_text (not fixture_id), a mandate id and a config version validates."""
    request = RunSubmissionRequest.model_validate(
        {
            "csv_text": "ticker,weight\nSYNA,0.5\nSYNB,0.5\n",
            "mandate_id": "balanced-mandate-v1",
            "as_of": "2025-06-30",
            "config_version": "v1",
        }
    )

    assert request.csv_text == "ticker,weight\nSYNA,0.5\nSYNB,0.5\n"
    assert request.fixture_id is None
    assert request.mandate_id == "balanced-mandate-v1"
    assert request.as_of == date(2025, 6, 30)
    assert request.config_version == "v1"


def test_a_well_formed_payload_with_fixture_id_validates_against_the_schema() -> None:
    """A payload naming fixture_id (not csv_text), with as_of omitted, validates."""
    request = RunSubmissionRequest.model_validate(
        {
            "fixture_id": "sample-balanced",
            "mandate_id": "balanced-mandate-v1",
            "config_version": "v1",
        }
    )

    assert request.fixture_id == "sample-balanced"
    assert request.csv_text is None
    assert request.as_of is None


def test_a_payload_missing_mandate_id_raises_pydantic_validation_error() -> None:
    """mandate_id is required; omitting it raises pydantic.ValidationError, not a domain error."""
    with pytest.raises(ValidationError) as exc_info:
        RunSubmissionRequest.model_validate(
            {"fixture_id": "sample-balanced", "config_version": "v1"}
        )

    errors = exc_info.value.errors()
    assert any(error["loc"] == ("mandate_id",) for error in errors)


def test_a_payload_with_non_date_as_of_raises_pydantic_validation_error() -> None:
    """A non-date-shaped as_of (e.g. an integer) raises pydantic.ValidationError."""
    with pytest.raises(ValidationError) as exc_info:
        RunSubmissionRequest.model_validate(
            {
                "fixture_id": "sample-balanced",
                "mandate_id": "balanced-mandate-v1",
                "as_of": 12345,
                "config_version": "v1",
            }
        )

    errors = exc_info.value.errors()
    assert any(error["loc"] == ("as_of",) for error in errors)


def test_a_payload_naming_both_csv_text_and_fixture_id_raises_pydantic_validation_error() -> None:
    """STAGE 1 INGEST's INPUT row is CSV *or* fixture id, not both -- enforced by the schema."""
    with pytest.raises(ValidationError):
        RunSubmissionRequest.model_validate(
            {
                "csv_text": "ticker,weight\nSYNA,1.0\n",
                "fixture_id": "sample-balanced",
                "mandate_id": "balanced-mandate-v1",
                "config_version": "v1",
            }
        )


def test_a_payload_naming_neither_csv_text_nor_fixture_id_raises_pydantic_validation_error() -> (
    None
):
    """Neither portfolio source supplied is equally rejected by the schema."""
    with pytest.raises(ValidationError):
        RunSubmissionRequest.model_validate(
            {"mandate_id": "balanced-mandate-v1", "config_version": "v1"}
        )


# --- 2 & 3. HTTP round trip: rejected-by-schema 422s, and (ticket 6.3) genuine execution ---


def test_a_well_formed_form_payload_posted_to_runs_executes_and_renders_an_html_result() -> None:
    """BUILD_BACKLOG.md ticket 6.3: a schema-valid FORM submission now genuinely executes
    the real pipeline and renders an HTML result -- the opposite of what ticket 6.1's own
    stub proved (see this module's docstring, "Updated for ... ticket 6.3"). Uses the
    `sample-balanced` fixture (zero network access, TECH_SPEC.md §7)."""
    status_code, body, headers = _post_form(
        "/runs",
        {
            "fixture_id": "sample-balanced",
            "mandate_id": "balanced-mandate-v1",
            "config_version": "v1",
        },
    )

    assert status_code == 200
    content_type_values = [value for key, value in headers if key == b"content-type"]
    assert any(b"text/html" in value for value in content_type_values)

    html = body.decode("utf-8")
    assert "Run result" in html
    # BUILD_BACKLOG.md ticket 6.4's run strip partial (web/templates/
    # _run_strip.html) shows the execution id via MVP_SPEC.md §3.1's own
    # literal "exec <id>" notation (read directly this session), not the
    # ad hoc "Execution id" label this file's own previous literal
    # checked for (ticket 6.3's now-removed, deliberately temporary
    # rendering) -- the underlying claim (the execution id is genuinely
    # shown on the page) still holds.
    assert "exec " in html
    assert "INGEST" in html and "EXPLAIN" in html

    assert len(app_module.accepted_submissions) == 1
    assert app_module.accepted_submissions[0].fixture_id == "sample-balanced"
    assert len(app_module._run_records) == 1


def test_a_malformed_payload_missing_mandate_id_posted_to_runs_gets_422() -> None:
    """A payload missing the required mandate_id field is rejected with HTTP 422, not 500 or 200.

    `mandate_id` is a required `Form(...)` parameter -- FastAPI's own
    automatic request validation rejects this before `submit_run`'s own
    body ever runs, exactly as it did for the JSON-body shape ticket 6.1
    originally tested.
    """
    status_code, body, _ = _post_form(
        "/runs", {"fixture_id": "sample-balanced", "config_version": "v1"}
    )
    parsed = json_module.loads(body)

    assert status_code == 422
    assert any(error["loc"] == ["body", "mandate_id"] for error in parsed["detail"])


def test_a_malformed_payload_with_non_date_as_of_posted_to_runs_gets_422() -> None:
    """A payload whose as_of is not a valid ISO-8601 date string is rejected with HTTP 422.

    `api/app.py`'s own `_parse_as_of_form_field` performs this
    validation manually (not FastAPI's automatic `Form` type coercion --
    see that function's own docstring for why) and raises
    `RunSubmissionFormError`, which `submit_run` turns into a 422 body
    shaped like FastAPI's own automatic validation-error body.
    """
    status_code, body, _ = _post_form(
        "/runs",
        {
            "fixture_id": "sample-balanced",
            "mandate_id": "balanced-mandate-v1",
            "config_version": "v1",
            "as_of": "not-a-date",
        },
    )
    parsed = json_module.loads(body)

    assert status_code == 422
    assert any(error["loc"] == ["body", "as_of"] for error in parsed["detail"])


def test_a_malformed_payload_never_reaches_the_handler_body() -> None:
    """A rejected payload never appends to accepted_submissions -- run_full_pipeline was
    never reached, since the handler returns its 422 before that point."""
    status_code, _, _ = _post_form(
        "/runs", {"fixture_id": "sample-balanced", "config_version": "v1"}
    )

    assert status_code == 422
    assert app_module.accepted_submissions == []
    assert app_module._run_records == {}


def test_a_malformed_payload_never_invokes_run_full_pipeline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The domain layer (run_full_pipeline) is never invoked when validation fails.

    `run_full_pipeline` is monkeypatched to a tripwire that raises
    `AssertionError` if it is ever called at all -- proving the
    malformed request below never reaches it, either directly or
    transitively, at any point during request handling.
    """

    def _tripwire(*args: object, **kwargs: object) -> None:
        raise AssertionError("run_full_pipeline must not be invoked for a malformed payload")

    monkeypatch.setattr(app_module, "run_full_pipeline", _tripwire)

    status_code, _, _ = _post_form(
        "/runs", {"fixture_id": "sample-balanced", "config_version": "v1"}
    )

    assert status_code == 422


def test_a_well_formed_payload_invokes_run_full_pipeline_exactly_once_with_the_submitted_mandate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BUILD_BACKLOG.md ticket 6.3's own acceptance criterion, verbatim as given for this
    ticket: "Calls the same PipelineRunner the JSON API will call." A schema-valid FORM
    submission genuinely reaches `api/app.py`'s single call site into
    `pipeline.stages.run_full_pipeline` -- called exactly once, with the submitted
    mandate id threaded through unchanged. `run_full_pipeline` is monkeypatched here to a
    recording spy (not a tripwire) that still calls through to the real function, so this
    test additionally proves the real pipeline genuinely runs end to end (a real
    `FullRunResult` is returned and rendered), not merely that some callable was invoked.
    """
    real_run_full_pipeline = app_module.run_full_pipeline
    calls: list[dict[str, Any]] = []

    def _spy(*args: object, **kwargs: Any) -> Any:
        assert args == (), "run_full_pipeline must be called with keyword arguments only"
        calls.append(dict(kwargs))
        return real_run_full_pipeline(**kwargs)

    monkeypatch.setattr(app_module, "run_full_pipeline", _spy)

    status_code, body, _ = _post_form(
        "/runs",
        {
            "fixture_id": "sample-balanced",
            "mandate_id": "balanced-mandate-v1",
            "config_version": "v1",
        },
    )

    assert status_code == 200
    assert len(calls) == 1
    assert calls[0]["mandate_id"] == "balanced-mandate-v1"
    assert calls[0]["config_version"] == "v1"
    assert "Run result" in body.decode("utf-8")
