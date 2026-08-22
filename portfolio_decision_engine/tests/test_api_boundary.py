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
3. The domain layer is never reached for the malformed case: FastAPI's
   own validation runs *before* `api/app.py`'s handler body executes,
   so a malformed request never appends to `accepted_submissions` and
   never touches `run_full_pipeline` (monkeypatched here to raise if
   called at all, as a hard tripwire).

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
further than the bare fallback: `_post_json`, below, drives the actual,
real, production `api.app.app` `FastAPI` object through the standard
ASGI 3 protocol directly — precisely what `TestClient`/`uvicorn`
themselves do underneath — using nothing beyond the Python standard
library (`asyncio`, `json`). So the HTTP-boundary tests below still
exercise FastAPI's real routing and Pydantic-validation machinery
end-to-end, not a hand-rolled stand-in for it, without adding any
dependency.
"""

from __future__ import annotations

import asyncio
import json as json_module
from collections.abc import Iterator, MutableMapping
from datetime import date
from typing import Any

import pytest
from pydantic import ValidationError

from portfolio_decision_engine.api import app as app_module
from portfolio_decision_engine.api.schemas import RunSubmissionRequest


def _post_json(path: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """Send a POST request with a JSON body to `api_module.app` via raw ASGI 3.

    See this module's docstring, "Why not TestClient", for why this
    exists instead of `fastapi.testclient.TestClient`. Returns
    `(status_code, parsed_json_body)`.
    """
    body = json_module.dumps(payload).encode("utf-8")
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
            (b"content-type", b"application/json"),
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
    response_body = b"".join(
        message.get("body", b"") for message in messages if message["type"] == "http.response.body"
    )
    parsed = json_module.loads(response_body) if response_body else {}
    return status_code, parsed


@pytest.fixture(autouse=True)
def _reset_accepted_submissions() -> Iterator[None]:
    """Each test starts from an empty `accepted_submissions` list, and leaves it empty after."""
    app_module.accepted_submissions.clear()
    yield
    app_module.accepted_submissions.clear()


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


# --- 2 & 3. HTTP round trip: FastAPI's own 422, and the domain never reached ---


def test_a_well_formed_payload_posted_to_runs_is_accepted_with_202() -> None:
    """A schema-valid payload reaches the stub handler and is acknowledged."""
    status_code, body = _post_json(
        "/runs",
        {
            "fixture_id": "sample-balanced",
            "mandate_id": "balanced-mandate-v1",
            "config_version": "v1",
        },
    )

    assert status_code == 202
    assert body == {"accepted": True, "mandate_id": "balanced-mandate-v1"}
    assert len(app_module.accepted_submissions) == 1


def test_a_malformed_payload_missing_mandate_id_posted_to_runs_gets_422() -> None:
    """A payload missing the required mandate_id field is rejected with HTTP 422, not 500 or 200."""
    status_code, body = _post_json(
        "/runs", {"fixture_id": "sample-balanced", "config_version": "v1"}
    )

    assert status_code == 422
    assert any(error["loc"] == ["body", "mandate_id"] for error in body["detail"])


def test_a_malformed_payload_with_non_date_as_of_posted_to_runs_gets_422() -> None:
    """A payload whose as_of is not a valid date shape is rejected with HTTP 422."""
    status_code, body = _post_json(
        "/runs",
        {
            "fixture_id": "sample-balanced",
            "mandate_id": "balanced-mandate-v1",
            "config_version": "v1",
            "as_of": "not-a-date",
        },
    )

    assert status_code == 422
    assert any(error["loc"] == ["body", "as_of"] for error in body["detail"])


def test_a_malformed_payload_never_reaches_the_handler_body() -> None:
    """A rejected payload never appends to accepted_submissions -- the handler body never ran."""
    status_code, _ = _post_json(
        "/runs", {"fixture_id": "sample-balanced", "config_version": "v1"}
    )

    assert status_code == 422
    assert app_module.accepted_submissions == []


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

    status_code, _ = _post_json(
        "/runs", {"fixture_id": "sample-balanced", "config_version": "v1"}
    )

    assert status_code == 422


def test_a_well_formed_payload_also_does_not_invoke_run_full_pipeline_via_this_stub(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """This ticket's stub route never calls run_full_pipeline even for a valid payload.

    Documents the ticket's own boundary: wiring the real domain call is
    ticket 6.3's job, not this one's. A tripwire proves the stub
    genuinely does not call it yet.
    """

    def _tripwire(*args: object, **kwargs: object) -> None:
        raise AssertionError("this ticket's stub must not invoke run_full_pipeline")

    monkeypatch.setattr(app_module, "run_full_pipeline", _tripwire)

    status_code, _ = _post_json(
        "/runs",
        {
            "fixture_id": "sample-balanced",
            "mandate_id": "balanced-mandate-v1",
            "config_version": "v1",
        },
    )

    assert status_code == 202
