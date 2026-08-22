"""BUILD_BACKLOG.md ticket 6.2 — `GET /` — start a run.

Acceptance criterion (`BUILD_BACKLOG.md`, read directly this session,
quoted verbatim): "Fixture selection (all three), upload, mandate
selection."

This file proves, concretely, against a real HTTP GET to the actual,
production `api.app.app` `FastAPI` object:

1. `GET /` returns 200 with an HTML body.
2. The rendered HTML offers all three fixtures actually present on disk
   under `portfolio_decision_engine/fixtures/` (`sample-balanced`,
   `sample-broken-data`, `sample-bad-input`) as selectable options --
   the test discovers these itself from the real directory listing
   rather than hardcoding the assumption, so it fails honestly if a
   fixture is ever added or removed without the page being updated.
3. The rendered HTML offers an upload/paste input for a CSV portfolio.
4. The rendered HTML offers every mandate id actually loaded from
   `portfolio_decision_engine/config/mandates.yaml` (the test loads
   that file itself, independently of `api/app.py`'s own loader, so a
   passing test cannot be explained by both sides sharing one mistaken
   assumption) as a selectable option.
5. The rendered form's submit target is `action="/runs"` `method="post"`,
   matching the existing `POST /runs` route.

--- Why not `fastapi.testclient.TestClient` ---------------------------------

Same environment gap ticket 6.1's `test_api_boundary.py` documents and
worked around: the installed `starlette.testclient` module raises
`RuntimeError` at import time because neither `httpx` nor `httpx2` is
installed in this project's `.venv`, and neither is a pinned dependency
in `pyproject.toml`. This file reuses that same file's proven approach:
drive the real `api.app.app` `FastAPI` object directly over the
standard ASGI 3 protocol (`asyncio` + a hand-rolled `receive`/`send`
pair), using nothing beyond the Python standard library -- so the test
below still exercises FastAPI's real routing and Jinja2 rendering
machinery end-to-end, not a hand-rolled stand-in for it.
"""

from __future__ import annotations

import asyncio
from collections.abc import MutableMapping
from pathlib import Path
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]  # PyYAML ships no inline type stubs

from portfolio_decision_engine.api import app as app_module

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"
MANDATES_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "mandates.yaml"


def _get(path: str) -> tuple[int, str]:
    """Send a GET request to `app_module.app` via raw ASGI 3, returning `(status, body_text)`.

    See this module's docstring, "Why not TestClient", for why this
    exists. Mirrors `test_api_boundary.py`'s `_post_json` helper, minus
    the JSON request body (a GET carries none here).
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
    body_text = b"".join(
        message.get("body", b"") for message in messages if message["type"] == "http.response.body"
    ).decode("utf-8")
    return status_code, body_text


def _fixture_ids_on_disk() -> list[str]:
    """The fixture ids genuinely present under `fixtures/`, discovered independently of app.py."""
    return sorted(
        entry.name
        for entry in FIXTURES_DIR.iterdir()
        if entry.is_dir() and not entry.name.startswith("__") and not entry.name.startswith(".")
    )


def _mandate_ids_in_config() -> list[str]:
    """The mandate ids genuinely present in `config/mandates.yaml`, loaded independently of app.py."""  # noqa: E501
    parsed = yaml.safe_load(MANDATES_CONFIG_PATH.read_text(encoding="utf-8"))
    return sorted(parsed["mandates"])


def test_get_root_returns_200_with_html_content_type() -> None:
    """`GET /` returns HTTP 200 and an HTML response, not JSON or an error."""
    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/",
        "raw_path": b"/",
        "query_string": b"",
        "root_path": "",
        "headers": [],
        "client": ("testclient", 12345),
        "server": ("testserver", 80),
    }
    messages: list[MutableMapping[str, Any]] = []
    request_sent = False

    async def receive() -> MutableMapping[str, Any]:
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": b"", "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message: MutableMapping[str, Any]) -> None:
        messages.append(message)

    asyncio.run(app_module.app(scope, receive, send))

    start_message = next(m for m in messages if m["type"] == "http.response.start")
    assert start_message["status"] == 200
    content_type_values = [
        value for key, value in start_message["headers"] if key == b"content-type"
    ]
    assert any(b"text/html" in value for value in content_type_values)


def test_the_three_fixtures_on_disk_are_all_present_as_selectable_options() -> None:
    """Every fixture id genuinely present under fixtures/ appears as a form option on the page."""
    fixture_ids = _fixture_ids_on_disk()

    # This test is only a genuine proof of "all three" if there really
    # are three fixtures on disk to find -- guard against a vacuously
    # passing empty-list comparison if fixtures/ were ever emptied out.
    assert len(fixture_ids) == 3
    assert fixture_ids == ["sample-bad-input", "sample-balanced", "sample-broken-data"]

    status_code, body = _get("/")

    assert status_code == 200
    for fixture_id in fixture_ids:
        assert f'value="{fixture_id}"' in body
        assert fixture_id in body


def test_the_page_offers_a_csv_upload_or_paste_input() -> None:
    """The page offers some way to supply an uploaded/pasted CSV portfolio, not fixtures only."""
    _, body = _get("/")

    has_file_input = 'type="file"' in body and "csv" in body.lower()
    has_textarea = "<textarea" in body and 'name="csv_text"' in body
    assert has_file_input or has_textarea


def test_every_mandate_id_from_the_config_file_is_a_selectable_option() -> None:
    """Every mandate id genuinely loaded from config/mandates.yaml appears as a form option."""
    mandate_ids = _mandate_ids_in_config()

    # Guard against a vacuous pass if the config file were ever emptied.
    assert mandate_ids == ["balanced-mandate-v1"]

    status_code, body = _get("/")

    assert status_code == 200
    for mandate_id in mandate_ids:
        assert f'value="{mandate_id}"' in body


def test_the_form_submits_to_the_existing_post_runs_route() -> None:
    """The rendered form's action/method target the real POST /runs route, not a dead end."""
    _, body = _get("/")

    assert 'action="/runs"' in body
    assert 'method="post"' in body


def test_discover_fixtures_matches_the_real_directory_listing() -> None:
    """`_discover_fixtures` returns exactly the fixture ids genuinely present on disk."""
    discovered = app_module._discover_fixtures()
    discovered_ids = sorted(entry["id"] for entry in discovered)

    assert discovered_ids == _fixture_ids_on_disk()


def test_discover_mandate_ids_matches_the_real_config_file() -> None:
    """`_discover_mandate_ids` returns exactly the mandate ids genuinely present in the config file."""  # noqa: E501
    assert app_module._discover_mandate_ids() == _mandate_ids_in_config()


def test_discover_fixtures_returns_empty_list_when_fixtures_directory_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`_discover_fixtures` degrades to an empty list, never a crash, if fixtures/ does not exist."""  # noqa: E501
    monkeypatch.setattr(app_module, "FIXTURES_DIR", Path("/no/such/directory/at/all"))

    assert app_module._discover_fixtures() == []


def test_discover_mandate_ids_returns_empty_list_when_config_file_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`_discover_mandate_ids` degrades to [] (not a crash) if the config file is absent."""
    monkeypatch.setattr(app_module, "DEFAULT_MANDATES_CONFIG_PATH", Path("/no/such/file.yaml"))

    assert app_module._discover_mandate_ids() == []


def test_discover_mandate_ids_returns_empty_list_when_config_file_is_not_valid_yaml(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`_discover_mandate_ids` degrades to an empty list, never a crash, on unparseable YAML."""
    malformed_config = tmp_path / "malformed.yaml"
    malformed_config.write_text("mandates: [unterminated\n", encoding="utf-8")
    monkeypatch.setattr(app_module, "DEFAULT_MANDATES_CONFIG_PATH", malformed_config)

    assert app_module._discover_mandate_ids() == []


def test_discover_mandate_ids_returns_empty_list_when_config_file_parses_to_a_non_mapping(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`_discover_mandate_ids` degrades to [] if the file is valid YAML but not a mapping."""
    non_mapping_config = tmp_path / "list_not_mapping.yaml"
    non_mapping_config.write_text("- just\n- a\n- list\n", encoding="utf-8")
    monkeypatch.setattr(app_module, "DEFAULT_MANDATES_CONFIG_PATH", non_mapping_config)

    assert app_module._discover_mandate_ids() == []


def test_discover_mandate_ids_returns_empty_list_when_no_mandates_key_present(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`_discover_mandate_ids` degrades to [] if the top-level `mandates:` key is absent."""
    config_without_mandates_key = tmp_path / "no_mandates_key.yaml"
    config_without_mandates_key.write_text("something_else: true\n", encoding="utf-8")
    monkeypatch.setattr(app_module, "DEFAULT_MANDATES_CONFIG_PATH", config_without_mandates_key)

    assert app_module._discover_mandate_ids() == []
