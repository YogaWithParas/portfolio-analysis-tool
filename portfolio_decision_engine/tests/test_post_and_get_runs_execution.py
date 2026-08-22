"""Tests for BUILD_BACKLOG.md ticket 6.3 -- `POST /runs` execute-and-render;
`GET /runs/{execution_id}`.

Acceptance criterion, as given for this ticket, verbatim: "Calls the same
`PipelineRunner` the JSON API will call."

See `api/app.py`'s own module docstring, "Ticket 6.3" section, for the full
design. This file proves, concretely, against the real, production
`api.app.app` `FastAPI` object, driven directly over raw ASGI 3 (same
environment-gap workaround `tests/test_api_boundary.py`/`test_start_run_page.py`
already established -- neither `httpx` nor `fastapi.testclient.TestClient`
works in this project's installed `.venv`):

1. A structural proof that `pipeline.stages.run_full_pipeline` is called from
   exactly one call site in `api/app.py` -- no stage logic duplicated
   elsewhere in this module, regardless of submission type.
2. `POST /runs` against each of the three committed fixtures produces the
   IDENTICAL `analysis_fingerprint`/`result_digest` an independent, direct
   call to `run_full_pipeline` (using each fixture's own already-established
   `as_of`/`lookback`, read from its own dedicated test file) produces --
   `analysis_fingerprint`/`result_digest` are deterministic hashes of the
   run's semantic inputs/analytical result (never of `execution_id`, which
   differs between the two independent calls), so an exact match is strong,
   independently-verifiable evidence the route genuinely called the real
   pipeline with the right inputs, not a fabricated or partial one.
3. `GET /runs/{execution_id}` after a `POST /runs` retrieves a view of that
   same run (same identity fields present in the rendered HTML).
4. `GET /runs/{some-unknown-id}` returns HTTP 404, not a crash.
5. The upload/paste path (no `fixture_id`) genuinely uses `YFinanceProvider`
   (`adapters/market_data.py`) -- proven by monkeypatching
   `portfolio_decision_engine.adapters.market_data.yf.Ticker` (ticket 2.3's
   own established monkeypatch point, per that module's own docstring) and
   asserting it was actually called, with the correct tickers and
   `auto_adjust=True`, and that `as_of`/`lookback` default the way
   `api/app.py`'s own docstring documents (`date.today()` / `_DEFAULT_LOOKBACK`)
   -- never touching the real network (TECH_SPEC.md §7, read directly this
   session: "All tests run offline ... No network in CI.").
6. The file-upload path (`csv_file`, `multipart/form-data`) is genuinely
   functional, using one real multipart request built by hand.
"""

from __future__ import annotations

import asyncio
import inspect
import re
from collections.abc import MutableMapping
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock
from urllib.parse import urlencode

import pandas as pd
import pytest

from portfolio_decision_engine.adapters.fixtures import FixtureProvider
from portfolio_decision_engine.api import app as app_module
from portfolio_decision_engine.pipeline.context import build_run_record
from portfolio_decision_engine.pipeline.stages import run_full_pipeline

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"
SAMPLE_BALANCED_PORTFOLIO_CSV_PATH = FIXTURES_DIR / "sample-balanced" / "portfolio.csv"
SAMPLE_BROKEN_DATA_DIR = FIXTURES_DIR / "sample-broken-data"
SAMPLE_BAD_INPUT_PORTFOLIO_CSV_PATH = FIXTURES_DIR / "sample-bad-input" / "portfolio.csv"

# Reused verbatim from each fixture's own already-reviewed dedicated test
# file -- never invented afresh here. See those files
# (`tests/test_sample_balanced_fixture.py`,
# `tests/test_sample_broken_data_fixture.py`) for the same literals.
_SAMPLE_BALANCED_AS_OF = date(2022, 12, 30)
_SAMPLE_BALANCED_LOOKBACK = timedelta(days=365 * 3)
_SAMPLE_BROKEN_DATA_AS_OF = date(2022, 8, 12)
_SAMPLE_BROKEN_DATA_LOOKBACK = timedelta(days=221)


@pytest.fixture(autouse=True)
def _reset_module_level_state() -> None:
    """Each test starts from an empty `accepted_submissions`/`_run_records` store."""
    app_module.accepted_submissions.clear()
    app_module._run_records.clear()


# =============================================================================
# ASGI helpers -- see this module's docstring, "Why not TestClient" (mirrors
# tests/test_api_boundary.py's own already-established pattern).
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


def _post_multipart(
    path: str, fields: dict[str, str], files: dict[str, tuple[str, bytes, str]]
) -> tuple[int, bytes, list[tuple[bytes, bytes]]]:
    """Build and send one real `multipart/form-data` request by hand.

    `files`: `{field_name: (filename, content_bytes, content_type)}`.
    """
    boundary = "----pde6point3testboundary"
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n".encode("utf-8")
        )
    for name, (filename, content, content_type) in files.items():
        parts.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
                f"Content-Type: {content_type}\r\n\r\n"
            ).encode("utf-8")
            + content
            + b"\r\n"
        )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    body = b"".join(parts)

    return _send(
        path,
        method="POST",
        body=body,
        headers=[
            (b"content-type", f"multipart/form-data; boundary={boundary}".encode("utf-8")),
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
    response_headers = next(
        m["headers"] for m in messages if m["type"] == "http.response.start"
    )
    response_body = b"".join(
        m.get("body", b"") for m in messages if m["type"] == "http.response.body"
    )
    return status_code, response_body, response_headers


# =============================================================================
# 1. Structural proof: exactly one call site, regardless of submission type
# =============================================================================


def test_run_full_pipeline_is_called_from_exactly_one_call_site_in_app_py() -> None:
    """No stage logic is reimplemented anywhere else in this module -- there is exactly one
    place `run_full_pipeline(` is ever actually called (the import statement itself has no
    trailing `(`, so it is not counted)."""
    source = Path(inspect.getfile(app_module)).read_text(encoding="utf-8")
    call_sites = re.findall(r"\brun_full_pipeline\(", source)

    assert len(call_sites) == 1


def test_the_single_call_site_lives_inside_execute_run_full_pipeline() -> None:
    """The one call site found above lives in `_execute_run_full_pipeline` -- the same
    function both the fixture path and the upload path route through (proven by the tests
    below), not two separate call sites for two separate submission types."""
    source_lines = inspect.getsource(app_module._execute_run_full_pipeline)
    assert "run_full_pipeline(" in source_lines


# =============================================================================
# 2. Fixture path: real execution, verified against an independent direct call
# =============================================================================


def test_post_runs_sample_balanced_matches_an_independent_direct_run_full_pipeline_call() -> (
    None
):
    """`analysis_fingerprint`/`result_digest` are deterministic hashes of the run's semantic
    inputs / analytical result (TECH_SPEC.md §6.1, read directly this session) -- NOT of
    `execution_id`, which differs between this HTTP call and the independent direct call
    below. An exact match on both is therefore genuine, independently-verifiable proof
    that `POST /runs` called the real pipeline with `sample-balanced`'s own real
    `portfolio.csv`, mandate id, `as_of`/`lookback`, seed and risk-free rate -- not a
    fabricated or partial result.
    """
    status_code, body, headers = _post_form(
        "/runs",
        {
            "fixture_id": "sample-balanced",
            "mandate_id": "balanced-mandate-v1",
            "config_version": "v1",
        },
    )
    assert status_code == 200
    html = body.decode("utf-8")

    reference_result = run_full_pipeline(
        csv_text=SAMPLE_BALANCED_PORTFOLIO_CSV_PATH.read_text(encoding="utf-8"),
        mandate_id="balanced-mandate-v1",
        as_of=_SAMPLE_BALANCED_AS_OF,
        lookback=_SAMPLE_BALANCED_LOOKBACK,
        config_version="v1",
        code_version=app_module._CODE_VERSION_PLACEHOLDER,
        seed=app_module._DEFAULT_SEED,
        provider=FixtureProvider(),
        risk_free_rate=app_module._DEFAULT_RISK_FREE_RATE,
    )
    reference_record = build_run_record(reference_result, reference_result.execution_id)

    assert reference_result.outcome.halted is False
    assert reference_record.identity.analysis_fingerprint is not None
    assert reference_record.identity.result_digest is not None
    assert reference_record.identity.analysis_fingerprint in html
    assert reference_record.identity.result_digest in html

    # CHECK_MANDATE WARN (SYNA breaches MAX_POSITION) is the documented,
    # already-reviewed real outcome for this fixture
    # (tests/test_sample_balanced_fixture.py) -- genuinely present in the
    # rendered stage table, not fabricated.
    assert "CHECK_MANDATE" in html and "WARN" in html


def test_post_runs_sample_broken_data_halts_at_validate_with_no_result_digest() -> None:
    """`sample-broken-data`'s own documented outcome (tests/test_sample_broken_data_fixture.py):
    INGEST PASS -> VALIDATE FAIL -> halted. A halted run carries no `result_digest` --
    TECH_SPEC.md §6.3 (read directly in the session that built `pipeline/context.py`'s
    `RunRecord`; re-verified here structurally via the rendered page's own honest-absence
    text, `run_result.html`'s own template)."""
    status_code, body, _ = _post_form(
        "/runs",
        {
            "fixture_id": "sample-broken-data",
            "mandate_id": "balanced-mandate-v1",
            "config_version": "v1",
        },
    )
    assert status_code == 200
    html = body.decode("utf-8")

    reference_result = run_full_pipeline(
        csv_text=(SAMPLE_BROKEN_DATA_DIR / "portfolio.csv").read_text(encoding="utf-8"),
        mandate_id="balanced-mandate-v1",
        as_of=_SAMPLE_BROKEN_DATA_AS_OF,
        lookback=_SAMPLE_BROKEN_DATA_LOOKBACK,
        config_version="v1",
        code_version=app_module._CODE_VERSION_PLACEHOLDER,
        seed=app_module._DEFAULT_SEED,
        provider=FixtureProvider(panel_path=SAMPLE_BROKEN_DATA_DIR / "prices.csv"),
        risk_free_rate=app_module._DEFAULT_RISK_FREE_RATE,
    )
    reference_record = build_run_record(reference_result, reference_result.execution_id)

    assert reference_result.outcome.halted is True
    assert reference_result.outcome.halted_at is not None
    assert reference_result.outcome.halted_at.value == "VALIDATE"
    assert reference_record.identity.result_digest is None
    assert reference_record.identity.analysis_fingerprint is not None

    assert reference_record.identity.analysis_fingerprint in html
    # BUILD_BACKLOG.md ticket 6.4 -- web/templates/run_result.html's own
    # ad hoc "halted at <stage>"/"none — the run halted; ..." rendering
    # (this file's own previously-committed literals) is replaced by the
    # run strip partial (web/templates/_run_strip.html), which reproduces
    # MVP_SPEC.md §3.1's own literal "HALTED AT <STAGE>" notation instead,
    # and OMITS any result_digest placeholder entirely when absent (never
    # a placeholder -- this ticket's own instruction) rather than stating
    # "none — the run halted". The underlying claims these assertions
    # proved before -- the page honestly names the halting stage, and
    # never fabricates a result digest for a halted run -- still hold;
    # only the literal surrounding text changed.
    assert "HALTED AT VALIDATE" in html
    assert "· result " not in html


def test_post_runs_sample_bad_input_halts_at_ingest_with_no_fingerprint_or_digest() -> None:
    """`sample-bad-input`'s own documented outcome (tests/test_sample_bad_input_fixture.py):
    INGEST FAIL, no `RunContext` ever built -- so `analysis_fingerprint` is honestly `None`
    too, not merely `result_digest`."""
    status_code, body, _ = _post_form(
        "/runs",
        {
            "fixture_id": "sample-bad-input",
            "mandate_id": "balanced-mandate-v1",
            "config_version": "v1",
        },
    )
    assert status_code == 200
    html = body.decode("utf-8")

    # See the sibling VALIDATE-halt test's own comment (above) for why
    # "halted at"/"none — the run halted" (this file's own previous
    # literals) are replaced by ticket 6.4's run strip partial's
    # MVP_SPEC.md §3.1-matching "HALTED AT <STAGE>" text and its own
    # never-a-placeholder result_digest omission.
    assert "HALTED AT INGEST" in html
    assert "none — ingestion failed before any run context could be built" in html
    assert "· result " not in html


# =============================================================================
# 3 & 4. GET /runs/{execution_id} -- retrieval and 404
# =============================================================================


def test_get_runs_execution_id_retrieves_the_same_run_a_prior_post_produced() -> None:
    status_code, post_body, _ = _post_form(
        "/runs",
        {
            "fixture_id": "sample-balanced",
            "mandate_id": "balanced-mandate-v1",
            "config_version": "v1",
        },
    )
    assert status_code == 200
    assert len(app_module._run_records) == 1
    execution_id = next(iter(app_module._run_records))
    assert execution_id in post_body.decode("utf-8")

    get_status, get_body, get_headers = _get(f"/runs/{execution_id}")

    assert get_status == 200
    content_type_values = [value for key, value in get_headers if key == b"content-type"]
    assert any(b"text/html" in value for value in content_type_values)
    assert execution_id in get_body.decode("utf-8")
    # The same underlying RunRecord is rendered by both routes -- byte-identical output.
    assert get_body == post_body


def test_get_runs_unknown_execution_id_returns_404_not_a_crash() -> None:
    status_code, _, _ = _get("/runs/no-such-execution-id-was-ever-produced")

    assert status_code == 404


# =============================================================================
# 5. Upload/paste path: real YFinanceProvider, monkeypatched offline
# =============================================================================


def _fake_history(dates: list[str], closes: list[float]) -> pd.DataFrame:
    """Mirrors tests/test_market_data_yfinance_provider.py's own `_fake_history` helper."""
    index = pd.DatetimeIndex(dates, name="Date")
    return pd.DataFrame({"Close": closes, "Volume": [1_000] * len(closes)}, index=index)


def _install_fake_ticker(
    monkeypatch: pytest.MonkeyPatch, histories: dict[str, pd.DataFrame]
) -> tuple[MagicMock, dict[str, MagicMock]]:
    """Mirrors tests/test_market_data_yfinance_provider.py's own `_install_fake_ticker`
    helper -- the same, already-established monkeypatch point
    (`portfolio_decision_engine.adapters.market_data.yf.Ticker`). Additionally returns the
    per-symbol instance mocks (`yf.Ticker(symbol)` returns a NEW `MagicMock` per call, so
    `.history(...)`'s own call arguments must be inspected per-symbol, not off a single
    shared `.return_value`)."""
    ticker_mock = MagicMock()
    instances: dict[str, MagicMock] = {}

    def _side_effect(symbol: str) -> MagicMock:
        instance = MagicMock()
        instance.history.return_value = histories[symbol]
        instances[symbol] = instance
        return instance

    ticker_mock.side_effect = _side_effect
    monkeypatch.setattr("portfolio_decision_engine.adapters.market_data.yf.Ticker", ticker_mock)
    return ticker_mock, instances


def test_post_runs_with_pasted_csv_uses_yfinance_provider_offline_and_defaults_as_of_to_today(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The upload/paste path (no `fixture_id`) genuinely reaches `YFinanceProvider`, never
    `FixtureProvider` -- proven by the mocked `yf.Ticker` genuinely being called, for
    exactly the two submitted tickers, with `auto_adjust=True` (`adapters/market_data.py`'s
    own documented contract). Deliberately sparse fake histories (5 observations each) --
    this test's job is proving the WIRING (provider selection; `as_of`/`lookback`
    defaulting), not proving a full PASS through every downstream stage; an insufficient-
    history VALIDATE FAIL is still a genuine, honestly-rendered execution. No real network
    call occurs (TECH_SPEC.md §7)."""
    histories = {
        "AAA": _fake_history(
            ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"],
            [100.0, 101.0, 102.0, 101.5, 103.0],
        ),
        "BBB": _fake_history(
            ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"],
            [50.0, 50.5, 50.2, 50.8, 51.0],
        ),
    }
    ticker_mock, instances = _install_fake_ticker(monkeypatch, histories)

    before = date.today()
    status_code, body, _ = _post_form(
        "/runs",
        {
            "csv_text": "ticker,weight\nAAA,0.5\nBBB,0.5\n",
            "mandate_id": "balanced-mandate-v1",
            "config_version": "v1",
        },
    )
    after = date.today()

    assert status_code == 200
    html = body.decode("utf-8")
    assert "Run result" in html

    called_symbols = sorted(call.args[0] for call in ticker_mock.call_args_list)
    assert called_symbols == ["AAA", "BBB"]
    assert set(instances) == {"AAA", "BBB"}

    # as_of defaulted to today (api/app.py's own documented default);
    # lookback defaulted to app_module._DEFAULT_LOOKBACK -- both asserted
    # against each ticker's own mocked `.history(...)` call arguments,
    # tolerant of a midnight rollover between `before`/`after`.
    for symbol, instance in instances.items():
        assert instance.history.call_count == 1
        call = instance.history.call_args
        assert call.kwargs["auto_adjust"] is True
        start = call.kwargs["start"]
        end = call.kwargs["end"]
        assert (before - app_module._DEFAULT_LOOKBACK) <= start <= (
            after - app_module._DEFAULT_LOOKBACK
        )
        assert (before + timedelta(days=1)) <= end <= (after + timedelta(days=1))


# =============================================================================
# 6. File-upload path: one real multipart/form-data request
# =============================================================================


def test_post_runs_with_an_uploaded_csv_file_uses_its_content_via_yfinance_offline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`web/templates/start_run.html`'s `csv_file` input, posted as a real
    `multipart/form-data` request, is genuinely read and used as the portfolio source --
    not merely present and inert. Same offline-monkeypatch discipline as the pasted-text
    test above."""
    histories = {
        "CCC": _fake_history(["2024-01-02", "2024-01-03"], [10.0, 10.5]),
        "DDD": _fake_history(["2024-01-02", "2024-01-03"], [20.0, 19.5]),
    }
    ticker_mock, instances = _install_fake_ticker(monkeypatch, histories)

    csv_bytes = b"ticker,weight\nCCC,0.6\nDDD,0.4\n"
    status_code, body, _ = _post_multipart(
        "/runs",
        fields={"mandate_id": "balanced-mandate-v1", "config_version": "v1"},
        files={"csv_file": ("portfolio.csv", csv_bytes, "text/csv")},
    )

    assert status_code == 200
    assert "Run result" in body.decode("utf-8")

    called_symbols = sorted(call.args[0] for call in ticker_mock.call_args_list)
    assert called_symbols == ["CCC", "DDD"]
    assert set(instances) == {"CCC", "DDD"}
    assert len(app_module.accepted_submissions) == 1
    assert app_module.accepted_submissions[0].csv_text == csv_bytes.decode("utf-8")
    assert app_module.accepted_submissions[0].fixture_id is None


def test_post_runs_with_an_empty_uploaded_csv_file_falls_back_to_the_selected_fixture() -> None:
    """An uploaded `csv_file` with a filename but zero bytes of content (e.g. the user
    opened the file picker but selected nothing, or the browser attached an empty
    placeholder) is treated as "no file supplied" -- the submission falls back to the
    fixture radio group's own selection, rather than a crash or a spuriously-empty
    portfolio."""
    status_code, body, _ = _post_multipart(
        "/runs",
        fields={
            "fixture_id": "sample-balanced",
            "mandate_id": "balanced-mandate-v1",
            "config_version": "v1",
        },
        files={"csv_file": ("empty.csv", b"", "text/csv")},
    )

    assert status_code == 200
    assert len(app_module.accepted_submissions) == 1
    assert app_module.accepted_submissions[0].fixture_id == "sample-balanced"
    assert app_module.accepted_submissions[0].csv_text is None


def test_post_runs_with_a_non_utf8_uploaded_csv_file_is_rejected_with_422_not_a_crash() -> None:
    """A byte sequence that is not valid UTF-8 text is rejected honestly, with a 422,
    rather than crashing `submit_run` or being silently mis-decoded."""
    non_utf8_bytes = b"ticker,weight\n\xff\xfe,0.5\n"
    status_code, body, _ = _post_multipart(
        "/runs",
        fields={"mandate_id": "balanced-mandate-v1", "config_version": "v1"},
        files={"csv_file": ("portfolio.csv", non_utf8_bytes, "text/csv")},
    )

    assert status_code == 422
    assert app_module.accepted_submissions == []


# =============================================================================
# Defensive input handling -- an unknown fixture id never crashes
# =============================================================================


def test_post_runs_with_neither_fixture_id_nor_csv_text_is_rejected_with_422_not_a_crash() -> (
    None
):
    """No portfolio source at all (both `fixture_id` and `csv_text` blank -- e.g. a
    hand-crafted request bypassing `start_run.html`'s own always-pre-checked radio group)
    is rejected by `RunSubmissionRequest`'s own "exactly one of csv_text/fixture_id"
    schema invariant (`api/schemas.py`), surfaced here as a 422, never a crash."""
    status_code, body, _ = _post_form(
        "/runs",
        {"mandate_id": "balanced-mandate-v1", "config_version": "v1"},
    )

    assert status_code == 422
    assert app_module.accepted_submissions == []


def test_post_runs_with_an_unknown_fixture_id_is_rejected_with_422_not_a_crash() -> None:
    """A `fixture_id` naming no real fixture on disk (e.g. a stale or hand-crafted request)
    is rejected honestly with a 422, rather than `_execute_run_full_pipeline` raising an
    uncaught `FileNotFoundError` trying to read a nonexistent `portfolio.csv`."""
    status_code, body, _ = _post_form(
        "/runs",
        {
            "fixture_id": "no-such-fixture-on-disk",
            "mandate_id": "balanced-mandate-v1",
            "config_version": "v1",
        },
    )

    assert status_code == 422
    assert app_module.accepted_submissions == []
