"""`GET /health` -- BUILD_BACKLOG.md ticket 6.12.

BUILD_BACKLOG.md ticket 6.12 (read directly this session), verbatim:
"Dockerfile; `debug=False`; **no import-time network I/O**; `/health`" --
acceptance criterion "Container starts clean; no fetch on import."
TECH_SPEC.md §10's own API surface table (read directly this session)
lists `GET /health` -- "Liveness" -- as a Scope A route. TECH_SPEC.md §11
"Deployment" (read directly this session) names it "for the platform's
check."

This file proves the route genuinely exists, returns a successful
liveness response, and -- the "liveness only" half of the ticket brief,
directly quoting TECH_SPEC.md §10's own "Liveness" description -- has no
side effects: it never touches `accepted_submissions`/`_run_records`
(`api/app.py`'s own ephemeral run-result store), and it renders no
template (no fixture read, no `run_full_pipeline` call).

Drives the real, production `api.app.app` `FastAPI` object directly over
the standard ASGI 3 protocol, using only the standard library --
`tests/test_api_boundary.py`'s own established pattern (see that file's
own docstring, "Why not `fastapi.testclient.TestClient`", for why:
`fastapi.testclient.TestClient` raises `RuntimeError` at import time in
this project's actual installed environment, and neither `httpx` nor
`httpx2` is a pinned dependency).
"""

from __future__ import annotations

import asyncio
import json as json_module
from collections.abc import MutableMapping
from typing import Any

from portfolio_decision_engine.api import app as app_module


def _get(path: str) -> tuple[int, bytes, list[tuple[bytes, bytes]]]:
    """Send a GET request to `app_module.app` via raw ASGI 3.

    Mirrors `tests/test_api_boundary.py`'s own `_post_form` driver,
    adapted for a bodyless GET request. Returns `(status_code,
    raw_response_body_bytes, response_headers)`.
    """
    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": b"",
        "root_path": "",
        "headers": [],
        "client": ("testclient", 12345),
        "server": ("testserver", 80),
    }

    request_sent = False

    async def receive() -> MutableMapping[str, Any]:
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": b"", "more_body": False}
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


def test_get_health_returns_200() -> None:
    """`GET /health` responds with HTTP 200 -- a successful liveness response."""
    status_code, _, _ = _get("/health")

    assert status_code == 200


def test_get_health_returns_a_json_body_reporting_ok_status() -> None:
    """The liveness response body is genuinely JSON, not merely a 200 with no content."""
    status_code, body, headers = _get("/health")

    assert status_code == 200
    content_type_values = [value for key, value in headers if key == b"content-type"]
    assert any(b"application/json" in value for value in content_type_values)

    parsed = json_module.loads(body)
    assert parsed == {"status": "ok"}


def test_get_health_has_no_pipeline_side_effects() -> None:
    """Liveness only: no run is executed, no submission is recorded, no result is cached.

    `api/app.py`'s own `accepted_submissions`/`_run_records` module-level
    stores are the only place a real run leaves a trace (see
    `tests/test_api_boundary.py`'s own reset fixture) -- both must remain
    exactly as they were before this request.
    """
    accepted_before = list(app_module.accepted_submissions)
    run_records_before = dict(app_module._run_records)

    status_code, _, _ = _get("/health")

    assert status_code == 200
    assert app_module.accepted_submissions == accepted_before
    assert app_module._run_records == run_records_before


def test_get_health_never_invokes_run_full_pipeline(monkeypatch: Any) -> None:
    """The domain layer is never reached by a liveness check.

    `run_full_pipeline` is monkeypatched to a tripwire that raises if
    called at all -- mirroring `tests/test_api_boundary.py`'s own
    tripwire pattern for a rejected submission.
    """

    def _tripwire(*args: object, **kwargs: object) -> None:
        raise AssertionError("run_full_pipeline must not be invoked by GET /health")

    monkeypatch.setattr(app_module, "run_full_pipeline", _tripwire)

    status_code, _, _ = _get("/health")

    assert status_code == 200
