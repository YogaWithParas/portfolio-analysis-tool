"""Tests for BUILD_BACKLOG.md ticket 6.8's "downloadable" half --

`GET /runs/{execution_id}/record` (`api/app.py`'s `get_run_record`).

Acceptance criterion, verbatim: "Downloadable, valid JSON." TECH_SPEC.md
§10's own API surface table (read directly this session) names this route
"Run record JSON (download)".

This file drives the real, production `api.app.app` `FastAPI` object
directly over raw ASGI 3 -- the same environment-gap workaround
`tests/test_api_boundary.py`/`tests/test_post_and_get_runs_execution.py`
already established (BUILD_BACKLOG.md's own Known Item 25: neither `httpx`
nor `fastapi.testclient.TestClient` works in this project's installed
`.venv`).

Proves, concretely:

  1. A `POST /runs` run's record is downloadable at
     `GET /runs/{execution_id}/record`: HTTP 200, `Content-Disposition:
     attachment` header naming the execution id, `Content-Type:
     application/json`, and a body that parses via `json.loads` without
     error.
  2. The downloaded JSON is the SAME structure `pipeline.context.
     run_record_to_json_dict` produces from the real, stored `RunRecord`
     for that execution -- not a re-derived or partial rendering.
  3. The deterministic/operational separation is present in the downloaded
     bytes themselves, not merely in the in-process Python structure.
  4. An unknown `execution_id` returns HTTP 404, never a crash, mirroring
     `GET /runs/{execution_id}`'s own established behaviour
     (`tests/test_post_and_get_runs_execution.py`).
  5. A halted run (`sample-broken-data`) is still downloadable, valid JSON,
     with its honestly-`None` `result_digest` present as JSON `null`.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import MutableMapping
from typing import Any
from urllib.parse import urlencode

import pytest

from portfolio_decision_engine.api import app as app_module
from portfolio_decision_engine.pipeline.context import run_record_to_json_dict


@pytest.fixture(autouse=True)
def _reset_module_level_state() -> None:
    """Each test starts from an empty `accepted_submissions`/`_run_records` store --
    mirrors `tests/test_post_and_get_runs_execution.py`'s own established fixture."""
    app_module.accepted_submissions.clear()
    app_module._run_records.clear()


# =============================================================================
# ASGI helpers -- copied verbatim (same shape) from
# tests/test_post_and_get_runs_execution.py's own already-established pattern.
# =============================================================================


def _post_form(path: str, fields: dict[str, str]) -> tuple[int, bytes, list[tuple[bytes, bytes]]]:
    body = urlencode(fields).encode("utf-8")
    return _send(
        path,
        method="POST",
        body=body,
        headers=[
            (b"content-type", b"application/x-www-form-urlencoded"),
            (b"content-length", str(len(body)).encode("ascii")),
        ],
    )


def _get(path: str) -> tuple[int, bytes, list[tuple[bytes, bytes]]]:
    return _send(path, method="GET", body=b"", headers=[])


def _send(
    path: str, *, method: str, body: bytes, headers: list[tuple[bytes, bytes]]
) -> tuple[int, bytes, list[tuple[bytes, bytes]]]:
    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": b"",
        "root_path": "",
        "headers": headers,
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

    status_code = next(m["status"] for m in messages if m["type"] == "http.response.start")
    response_headers = next(m["headers"] for m in messages if m["type"] == "http.response.start")
    response_body = b"".join(
        m.get("body", b"") for m in messages if m["type"] == "http.response.body"
    )
    return status_code, response_body, response_headers


def _header_values(headers: list[tuple[bytes, bytes]], name: bytes) -> list[bytes]:
    return [value for key, value in headers if key.lower() == name.lower()]


# =============================================================================
# 1-3. Completed run: downloadable, valid, matches the real serialized record,
# deterministic/operational separation genuinely present in the bytes.
# =============================================================================

_SAMPLE_BALANCED_FORM = {
    "fixture_id": "sample-balanced",
    "mandate_id": "balanced-mandate-v1",
    "config_version": "v1",
}


def test_get_runs_execution_id_record_downloads_valid_json_matching_the_real_record() -> None:
    post_status, _, _ = _post_form("/runs", _SAMPLE_BALANCED_FORM)
    assert post_status == 200
    assert len(app_module._run_records) == 1
    execution_id = next(iter(app_module._run_records))
    stored_record = app_module._run_records[execution_id]

    status_code, body, headers = _get(f"/runs/{execution_id}/record")

    assert status_code == 200

    content_type_values = _header_values(headers, b"content-type")
    assert any(b"application/json" in value for value in content_type_values)

    disposition_values = _header_values(headers, b"content-disposition")
    assert len(disposition_values) == 1
    disposition = disposition_values[0].decode("utf-8")
    assert "attachment" in disposition
    assert f"run-record-{execution_id}.json" in disposition

    parsed = json.loads(body.decode("utf-8"))
    assert parsed == run_record_to_json_dict(stored_record)
    assert parsed["identity"]["execution_id"] == execution_id


def test_downloaded_record_json_separates_provenance_semantic_from_operational() -> None:
    """The deterministic/operational separation TECH_SPEC.md §6.5 (read directly this
    session) requires is present in the DOWNLOADED BYTES themselves, not merely in the
    in-process `RunRecord`/dict."""
    _post_form("/runs", _SAMPLE_BALANCED_FORM)
    execution_id = next(iter(app_module._run_records))

    _, body, _ = _get(f"/runs/{execution_id}/record")
    parsed = json.loads(body.decode("utf-8"))

    provenance = parsed["provenance"]
    assert set(provenance.keys()) == {"semantic", "operational"}
    assert set(provenance["semantic"].keys()).isdisjoint(provenance["operational"].keys())


# =============================================================================
# 4. Unknown execution_id -- 404, never a crash.
# =============================================================================


def test_get_runs_unknown_execution_id_record_returns_404_not_a_crash() -> None:
    status_code, _, _ = _get("/runs/no-such-execution-id-was-ever-produced/record")

    assert status_code == 404


# =============================================================================
# 5. Halted run is still downloadable, valid JSON, honest null result_digest.
# =============================================================================

_SAMPLE_BROKEN_DATA_FORM = {
    "fixture_id": "sample-broken-data",
    "mandate_id": "balanced-mandate-v1",
    "config_version": "v1",
}


def test_validate_halted_run_record_is_still_downloadable_valid_json_with_null_digest() -> None:
    post_status, _, _ = _post_form("/runs", _SAMPLE_BROKEN_DATA_FORM)
    assert post_status == 200
    execution_id = next(iter(app_module._run_records))

    status_code, body, _ = _get(f"/runs/{execution_id}/record")

    assert status_code == 200
    parsed = json.loads(body.decode("utf-8"))
    assert parsed["identity"]["result_digest"] is None
    assert parsed["identity"]["analysis_fingerprint"] is not None
    assert parsed["terminal_status"]["completed"] is False
    assert parsed["terminal_status"]["halted_at"] == "VALIDATE"


# =============================================================================
# Reuses the same ephemeral store GET /runs/{execution_id} already reads --
# no second store.
# =============================================================================


def test_get_run_record_reads_the_same_run_records_store_get_run_result_reads() -> None:
    _post_form("/runs", _SAMPLE_BALANCED_FORM)
    execution_id = next(iter(app_module._run_records))

    # Removing the entry from the one store both routes read makes the
    # download route 404 too -- proof there is no separate, independent
    # store the download route could still be serving from.
    del app_module._run_records[execution_id]

    status_code, _, _ = _get(f"/runs/{execution_id}/record")
    assert status_code == 404
