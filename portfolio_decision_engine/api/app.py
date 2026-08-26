"""The FastAPI application instance — BUILD_BACKLOG.md tickets 6.1, 6.2 and 6.3.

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

--- Ticket 6.3 (`POST /runs` — execute and render; `GET /runs/{execution_id}`) -----

Acceptance criterion, as given for this ticket: "Calls the same
`PipelineRunner` the JSON API will call." TECH_SPEC.md §10's own API
surface table (read directly this session) lists `POST /runs` as
"Executes a run; renders the result or failure view" and
`GET /runs/{execution_id}` as "Cached run result view", and states
directly beneath that table: "The HTML routes and the JSON routes call
the same `PipelineRunner`. The JSON endpoints are approximately a thin
wrapper." The not-yet-built `POST /api/v1/runs` (ticket 8.5) will call
`portfolio_decision_engine.pipeline.stages.run_full_pipeline` directly;
this route calls the exact same function, at exactly one call site
(`_execute_run_full_pipeline`, below) — never re-implementing any stage
logic in this module.

--- Reconciling ticket 6.1's JSON-body route with ticket 6.2's HTML form ----

`submit_run`'s signature (below) is REPLACED in this ticket: it no
longer accepts a JSON body typed as `RunSubmissionRequest` (ticket
6.1's own docstring already flagged this as a provisional stub, to be
replaced by "ticket 6.3 ... a real call to `run_full_pipeline` ...").
The browser page `web/templates/start_run.html` (ticket 6.2) posts a
plain HTML form (now `multipart/form-data`, see below), not JSON — so
`submit_run` now accepts `Form(...)`/`File(...)` parameters and
constructs/validates a `RunSubmissionRequest` server-side
(`_resolve_run_submission_request`), instead of letting FastAPI
validate a JSON body directly against that schema. This is a
coordinator-granted latitude for this ticket, not a requirement stated
by TECH_SPEC.md/MVP_SPEC.md/BUILD_BACKLOG.md. `tests/test_api_boundary.py`
(ticket 6.1's own boundary test) is updated accordingly — see that
file's own module docstring for what changed and why.

`start_run.html`'s `<form>` gained `enctype="multipart/form-data"` in
this ticket (ticket 6.2's own review flagged the missing attribute
despite the form having a file input) so the `csv_file` upload input is
genuinely functional, not merely present.

--- Fixture path vs. upload path -----------------------------------------

- Fixture path (`fixture_id` selected, and no CSV pasted/uploaded that
  would take precedence — see `_resolve_run_submission_request`'s own
  docstring for the exact precedence rule): `csv_text` is read from that
  fixture's own committed `portfolio.csv`; `provider` is a
  `FixtureProvider` pointed at that fixture's own `prices.csv` (when
  present — `sample-bad-input` has none, since its own dedicated test
  file, `tests/test_sample_bad_input_fixture.py`, never reaches
  VALIDATE); `as_of`/`lookback` are the exact literals each fixture's
  own dedicated test file already established (`_FIXTURE_AS_OF`/
  `_FIXTURE_LOOKBACK`, below) — never invented afresh here.
- Upload path (`csv_text` pasted or `csv_file` uploaded): `provider` is
  `YFinanceProvider` (the real, non-fixture adapter, ticket 2.3);
  `as_of` defaults to `date.today()` when the optional form field is
  blank; `lookback` defaults to `_DEFAULT_LOOKBACK` (below) — a
  disclosed judgment call, not a spec-mandated literal, chosen to match
  the three fixture tests' own three-year convention.

`code_version`/`seed`/`risk_free_rate` (below, `_CODE_VERSION_PLACEHOLDER`/
`_DEFAULT_SEED`/`_DEFAULT_RISK_FREE_RATE`) are likewise disclosed,
non-magic defaults: no ticket has built real git-SHA capture yet (a
known, honestly-disclosed gap — `_CODE_VERSION_PLACEHOLDER` says so in
its own value), and `seed`/`risk_free_rate` match the three fixture
tests' own already-reviewed literals (`1`/`0.02`).

--- Rendering, and the ephemeral run-result store --------------------------

`submit_run` builds a `pipeline.context.RunRecord` from
`run_full_pipeline`'s own `FullRunResult` via the ALREADY-BUILT, PURE
`pipeline.context.build_run_record` (ticket 4.5) — never re-deriving
`analysis_fingerprint`/`result_digest`/stage-status logic in this
module. `web/templates/run_result.html` renders that `RunRecord`: the
real `execution_id`, `analysis_fingerprint` (when present),
`result_digest` (when present), `terminal_status`, and the eight stage
statuses in `StageName` order. It deliberately does NOT build ticket
6.4's run strip, 6.5's provenance ribbon, 6.6's full result view, or
6.7's failure view — those are separate, later tickets; this is a
minimal, honest rendering sufficient to prove "execute and render."

`_run_records` (below) is a plain, module-level, in-process `dict`
keyed by `execution_id` — an intentionally ephemeral cache (lost on
process restart). `GET /runs/{execution_id}` (below) looks a run up in
this same dict and renders the identical template; an unknown
`execution_id` raises `fastapi.HTTPException(404)`, never a crash or a
fabricated result.

--- Ticket 6.8 (run record view + JSON download) ----------------------------

TECH_SPEC.md §10's own API surface table (read directly this session)
names `GET /runs/{execution_id}/record` — "Run record JSON (download)" —
as the route this ticket's own predecessor comment (this module's ticket
6.3 section, above) already flagged as deliberately not built there.
`get_run_record`, below, is that route: it reuses the SAME `_run_records`
ephemeral store `get_run_result` already reads (no second store), renders
the real `pipeline.context.RunRecord` via `pipeline.context.
run_record_to_json_dict` (never re-derived or partially rebuilt in this
module), and returns it as a `Content-Disposition: attachment` JSON
download — `fastapi.responses.Response` with a hand-built body via
`json.dumps`, rather than `JSONResponse`, so this route controls both the
attachment header and the indentation (`indent=2`) the "viewable"
rendering below also uses, so the two never disagree. An unknown
`execution_id` raises the identical `fastapi.HTTPException(404)`
`get_run_result` raises for the same condition.

`_run_record_json_text` (below) is the one place `json.dumps(
run_record_to_json_dict(record), indent=2)` is called — both `submit_run`
and `get_run_result` (rendering `run_result.html`, whose
`web/templates/_run_record.html` partial shows this same text in a
`<pre>` block, MVP_SPEC.md §4 S2 element 10's "viewable" half) and
`get_run_record` (the download route, S2 element 10's "downloadable"
half) call this one function, so the page's "viewable" rendering and the
downloaded file are always byte-identical in content — never two
independently-formatted renderings of the same record that could drift
apart. TECH_SPEC.md §1.1's zero-JavaScript constraint rules out an
interactive/collapsible JSON viewer before Application Ready; the
honest, zero-JS-consistent choice is showing the reader the exact
document they would also download, pretty-printed for readability.

--- Ticket 6.9 (`GET /methodology`) -----------------------------------------

TECH_SPEC.md §10's own API surface table (read directly this session)
names `GET /methodology` — "Methodology and limitations" — as a Scope A
route. MVP_SPEC.md §4 screen S4 (read directly this session), "Static
content; seeded from V1's `EFFICIENT_FRONTIER_EXPLAINED.md`, corrected,"
listing its required elements as conventions, estimators, the optimizer,
the cost model and the limitations register. BUILD_BACKLOG.md ticket
6.9's own acceptance criterion adds two more elements by name: the
identity model (TECH_SPEC.md §6) and the coverage-threshold policy
(TECH_SPEC.md §4 STAGE 2 VALIDATE).

`methodology_page`, below, is a static page requiring no run context —
unlike every other route in this module, it never calls
`run_full_pipeline`. TECH_SPEC.md §8 (read directly this session)
requires the values this page discloses to be read from the same source
the code itself uses, "so they cannot drift apart." This route therefore
threads four real, already-reviewed objects into the template context,
by reference, rather than re-stating any of their values as page prose:

  - `domain/conventions.py`'s `REGISTER` — the actual, importable
    `Convention` tuple every other module in this codebase references by
    identity (ticket 1.1).
  - `domain/quality.py`'s `QualityThresholds()` — the actual dataclass
    default instance STAGE 2 VALIDATE evaluates every run's data-quality
    checks against when no other instance is supplied (ticket 2.5/2.7/2.8).
  - `_DEFAULT_RISK_FREE_RATE` (this module's own already-established
    constant, immediately above, threaded into every real
    `run_full_pipeline` call this module makes) — so the disclosed
    risk-free rate is the exact same literal every real run actually
    uses, not a second, independently-typed figure.
  - `domain/explanation.py`'s `DEFAULT_ASSUMPTIONS_AND_LIMITATIONS_NOTES`
    — ticket 4.11's own already-reviewed, already-honest limitations
    prose (the same notes `assemble_assumptions_and_limitations` attaches
    to a real run's `AssumptionsAndLimitations`), reused verbatim rather
    than re-derived.

`domain/explanation.py`'s `AssumptionsAndLimitations` dataclass itself
(the *object*, not its `DEFAULT_ASSUMPTIONS_AND_LIMITATIONS_NOTES`
constant) is deliberately NOT constructed here: every other field on that
type (`mandate`, `mandate_rule_digest`) is inherently per-run — there is
no run on this page to read them from, and inventing a placeholder
`MandateSpec` purely to satisfy that constructor would itself be exactly
the kind of fabricated-for-display value this project's "fail loudly,
never degrade silently into plausible wrong output" principle (TECH_SPEC.md
§9) warns against. `web/templates/methodology.html` instead documents the
conventions/thresholds/risk-free-rate/limitations categories directly
from the four objects above, plus static prose (grounded in this
session's own direct reading of `domain/optimizer.py`, `pipeline/identity.py`
and TECH_SPEC.md §§5-6) for the optimizer, the cost model and the
identity model — categories with no single existing runtime object to
thread through unmodified.

--- Ticket 6.10 (`GET /about`) -----------------------------------------------

TECH_SPEC.md §10's own API surface table (read directly this session)
names `GET /about` — "V1 → V2 writeup" — as a Scope A route. MVP_SPEC.md
§4 screen S5 (read directly this session): "What the first version got
wrong, measured, and how this version makes each failure impossible.
Sourced directly from `V1_AUDIT.md`." BUILD_BACKLOG.md ticket 6.10's own
acceptance criterion, verbatim: "Names specific defects with measured
magnitudes."

`about_page`, below, is a static page requiring no run context — like
`methodology_page` immediately above it, it never calls
`run_full_pipeline`. `web/templates/about.html` names a curated set of
V1's own defects (drawn from `research/V1_AUDIT.md`, read in full this
session), each carrying the exact magnitude that file measured, and for
each states the real, already-built, already-reviewed V2 mechanism that
makes the same failure mode structurally impossible — never an
aspirational claim about something not yet built.

Two of `V1_AUDIT.md`'s own findings are genuinely live, checkable facts
about *this* codebase rather than fixed prose (the "0 tests" and "47
print() calls" findings, §0/§4.5/§4.6/§6.1) — `_count_test_suite` and
`_count_runtime_print_calls`, below, read `tests/`, `domain/`,
`pipeline/` and `adapters/` directly, via the same AST-based approach
`tests/test_no_print_statements.py`'s own `find_print_calls` already
uses as ticket 4.7's standing invariant (reimplemented narrowly here,
rather than importing from the `tests/` package into production code,
which no route in this module does anywhere else), so the counts this
page discloses are read live from the real source tree on every request
and cannot silently drift from what `pytest`/the invariant test would
actually find.

--- Ticket 6.11 (stylesheet mount) -------------------------------------------

BUILD_BACKLOG.md ticket 6.11's own line ("CSS, ~200 lines. No emoji, no
animation, no Bootstrap") and TECH_SPEC.md §1's "Styling" row (both read
directly this session) call for one hand-written stylesheet, no
framework. `web/static/style.css` is that stylesheet; `STATIC_DIR`/the
`app.mount("/static", ...)` call below (immediately after `templates`)
is the only change this ticket makes to this module -- serving that one
file at `/static/style.css`, which every full-page template's `<head>`
(`start_run.html`, `run_result.html`, `methodology.html`, `about.html`)
now links to. No route logic, schema, or domain call site in this
module is touched by this ticket.

--- Ticket 6.12 (Dockerfile; `debug=False`; no import-time network I/O; `/health`) ---

BUILD_BACKLOG.md ticket 6.12's own line (read directly this session):
"Dockerfile; `debug=False`; **no import-time network I/O**; `/health`" --
acceptance criterion "Container starts clean; no fetch on import."
TECH_SPEC.md §11 "Deployment" (read directly this session) states the
same three requirements this module's own share of the ticket touches:
"Uvicorn behind the platform's proxy. `debug=False`. No import-time
network I/O -- V1 called `load_initial_data()` at module import, outside
any `__main__` guard, causing a double fetch on every start under the
Dash reloader." and "`/health` for the platform's check." TECH_SPEC.md
§10's own API surface table (read directly this session) lists
`GET /health` -- "Liveness" -- as a Scope A route.

Two changes, both in this module:

1. `app = FastAPI(...)` (below) now passes `debug=False` explicitly --
   already FastAPI's own default in the pinned version, but TECH_SPEC.md
   §11 names it as a standing requirement, not merely a default to be
   silently relied upon; stating it here means a future change to
   FastAPI's own default can never silently flip this application's
   error-page verbosity in production.
2. `health_check`, at the bottom of this module, is `GET /health`: a
   liveness probe that returns a trivial `{"status": "ok"}` JSON body
   and touches nothing else -- no fixture read, no mandate lookup, no
   call into `run_full_pipeline` or any adapter, so it carries no
   pipeline side effects and cannot itself become a source of the
   "double fetch" defect this ticket repairs.

The ticket's own core acceptance criterion -- "no fetch on import" -- is
a property of this module's IMPORT-TIME (module-level) code, not of any
one route body. Every module-level statement in this file (the `FastAPI`/
`Jinja2Templates`/`StaticFiles` construction, the `app.mount(...)` call,
every `_FIXTURE_LABELS`/`_FIXTURE_AS_OF`/`_FIXTURE_LOOKBACK` literal, and
every `@app.get`/`@app.post` decorator, all of which execute merely by
importing this module) constructs objects and registers routes only --
none of it calls `run_full_pipeline`, `YFinanceProvider`, `FixtureProvider`,
or `load_mandate`. `adapters/market_data.py`'s own module docstring
(read directly this session) already documents `_fetch_single_ticker_history`
as "the *only* place in this module that calls out to `yfinance`", and
that function is called only from inside `YFinanceProvider.get_price_history`
-- a method body, never executed by merely importing the module. Verified
here by `tests/test_no_import_time_network_io.py`, both a dynamic check
(a fresh import of this module, with `yfinance.Ticker` monkeypatched to a
tripwire that raises if called at all, imported after clearing this
module and `adapters/market_data.py` from `sys.modules`) and a static,
AST-based closed-allowlist check of this module's own module-level
`ast.Call` nodes -- the same AST-scanning style `test_import_boundary.py`'s
`find_banned_imports` and `test_no_print_statements.py`'s `find_print_calls`
already established as this codebase's precedent for this kind of
standing invariant.

`Dockerfile` (repository root, not this module) is this ticket's other
deliverable -- a multi-stage build, non-root user, no `--reload`, `PORT`
read from the environment with a sane default -- see that file's own
comments for the full design; nothing in this module changes to support
it beyond the two points above.

--- Ticket 6.13b (UI/UX polish pass) -----------------------------------------

IMPLEMENTATION_STATE.md Known Item 29: a UI/UX polish pass inserted
between backlog tickets 6.13 and 6.14, since BUILD_BACKLOG.md itself is
frozen and does not contain this ticket. This module's only change is
route/view-model wiring: `register_template_globals(templates.env)`
(below, immediately after `templates` is constructed) registers a small
set of presentation-only Jinja globals (`web/template_helpers.py`) every
touched partial calls directly -- a ticker-to-security-name lookup
(`web/security_names.py`, a local, hand-maintained `dict`, no network
call) and a helper that tests whether every ticker in a run's holdings is
one of this codebase's own committed synthetic fixture tickers. No route
body, schema, or domain/pipeline call site in this module changes.
"""

from __future__ import annotations

import ast
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]  # PyYAML ships no inline type stubs
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError

from portfolio_decision_engine.adapters.fixtures import FixtureProvider
from portfolio_decision_engine.adapters.mandates import DEFAULT_MANDATES_CONFIG_PATH
from portfolio_decision_engine.adapters.market_data import YFinanceProvider
from portfolio_decision_engine.api.schemas import RunSubmissionRequest
from portfolio_decision_engine.domain.conventions import REGISTER as CONVENTIONS_REGISTER
from portfolio_decision_engine.domain.explanation import (
    DEFAULT_ASSUMPTIONS_AND_LIMITATIONS_NOTES,
)
from portfolio_decision_engine.domain.market_data import PriceProvider
from portfolio_decision_engine.domain.optimizer import Objective
from portfolio_decision_engine.domain.quality import QualityThresholds
from portfolio_decision_engine.pipeline.context import (
    RunRecord,
    build_run_record,
    run_record_to_json_dict,
)
from portfolio_decision_engine.pipeline.stages import FullRunResult, run_full_pipeline
from portfolio_decision_engine.web.template_helpers import register_template_globals

app = FastAPI(title="Portfolio Decision Engine", debug=False)

# `Path(__file__).resolve().parent.parent` from
# `portfolio_decision_engine/api/app.py` is `portfolio_decision_engine/`,
# matching `adapters/mandates.py`'s own `DEFAULT_MANDATES_CONFIG_PATH`
# derivation for the sibling `fixtures/` directory.
FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"
TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "web" / "templates"
STATIC_DIR = Path(__file__).resolve().parent.parent / "web" / "static"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# IMPLEMENTATION_STATE.md Known Item 29 ("ticket 6.13b") -- the Jinja
# globals `_provenance_ribbon.html`/`_comparison.html`/`_trade_list.html`/
# `_decision_summary.html` call directly (`security_name`,
# `all_tickers_are_recognized_synthetic`) -- see `web/template_helpers.py`'s
# own module docstring for why this same registration call is duplicated
# (never re-implemented) in each of those partials' own dedicated test
# files.
register_template_globals(templates.env)

# BUILD_BACKLOG.md ticket 6.11 -- the one hand-written stylesheet
# (`web/static/style.css`) every full-page template links to as
# `/static/style.css`. TECH_SPEC.md §1's own "Styling" row (read
# directly this session) names hand-written CSS with no framework as
# the decision; this mount is the only wiring that decision needs on
# the FastAPI side -- no new dependency (`fastapi.staticfiles` ships
# with the already-pinned `fastapi` package, re-exporting
# `starlette.staticfiles.StaticFiles`).
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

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


# Every payload `submit_run` (below) genuinely validated (via
# `_resolve_run_submission_request`) into a `RunSubmissionRequest` --
# i.e. every submission that passed schema validation and reached the
# point of being handed to `_execute_run_full_pipeline`. Tests read this
# list directly to prove a rejected (malformed) submission never
# reached that point, as opposed to merely never reaching the domain
# layer beyond it. See this module's docstring, ticket 6.1's original
# comment on this same list (still true under ticket 6.3's own,
# Form-based submission path).
accepted_submissions: list[RunSubmissionRequest] = []

# `GET /runs/{execution_id}` (below) own ephemeral, in-process cache --
# see this module's docstring, "Rendering, and the ephemeral run-result
# store".
_run_records: dict[str, RunRecord] = {}


def _run_record_json_text(record: RunRecord) -> str:
    """The one place `RunRecord` is rendered to pretty-printed JSON text -- ticket 6.8.

    See this module's docstring, "Ticket 6.8", for why both the
    "viewable" `<pre>` block (`web/templates/_run_record.html`) and the
    `GET /runs/{execution_id}/record` download route call this same
    function rather than formatting the JSON independently.
    """
    return json.dumps(run_record_to_json_dict(record), indent=2)

# Ticket 6.3's own disclosed, non-magic defaults -- see this module's
# docstring for the reasoning behind each.
_CODE_VERSION_PLACEHOLDER = "unknown-no-git-sha-capture-yet"
_DEFAULT_SEED = 1
_DEFAULT_RISK_FREE_RATE = 0.02
# Matches the three fixture tests' own three-year lookback convention
# (`tests/test_sample_balanced_fixture.py`'s `timedelta(days=365 * 3)`)
# -- used only for the upload path, where no fixture-specific value
# exists to reuse.
_DEFAULT_LOOKBACK = timedelta(days=365 * 3)

# Reused verbatim from each fixture's own dedicated, already-reviewed
# test file (`tests/test_sample_balanced_fixture.py`,
# `tests/test_sample_broken_data_fixture.py`,
# `tests/test_sample_bad_input_fixture.py`) -- never invented afresh
# here. `sample-bad-input`'s own values are themselves documented, in
# that file, as "arbitrary, unused" (INGEST fails before they are ever
# consulted) -- reused here anyway, for the same reason: consistency
# with the one already-agreed source of truth, not a fresh guess.
_FIXTURE_AS_OF: dict[str, date] = {
    "sample-balanced": date(2022, 12, 30),
    "sample-broken-data": date(2022, 8, 12),
    "sample-bad-input": date(2022, 8, 12),
}
_FIXTURE_LOOKBACK: dict[str, timedelta] = {
    "sample-balanced": timedelta(days=365 * 3),
    "sample-broken-data": timedelta(days=221),
    "sample-bad-input": timedelta(days=221),
}


def _fixture_price_provider(fixture_id: str) -> FixtureProvider:
    """A `FixtureProvider` pointed at `fixture_id`'s own `prices.csv`, when one exists.

    `sample-bad-input` has no `prices.csv` at all (its own dedicated
    test file never reaches VALIDATE, so no price panel was ever
    needed) -- `FixtureProvider.__init__` reads its panel eagerly at
    construction time, so pointing it at a nonexistent path would raise
    before `run_full_pipeline` even starts. Falls back to
    `FixtureProvider()`'s own default (`sample-balanced`'s panel) in
    that case, mirroring `tests/test_sample_bad_input_fixture.py`'s own
    `provider=FixtureProvider()` call -- unused by that fixture's own
    run either way, since INGEST fails first.
    """
    prices_path = FIXTURES_DIR / fixture_id / "prices.csv"
    if prices_path.is_file():
        return FixtureProvider(panel_path=prices_path)
    return FixtureProvider()


class RunSubmissionFormError(Exception):
    """Raised by `_resolve_run_submission_request` for a genuinely malformed submission.

    Carries a list of error dicts shaped like FastAPI's own automatic
    `RequestValidationError` body (`{"loc": [...], "msg": ..., "type":
    ...}`, each `loc` prefixed with `"body"`) so `submit_run`'s own
    `422` response looks the same regardless of whether FastAPI's
    automatic `Form(...)` validation or this module's own manual
    `RunSubmissionRequest` validation caught the problem -- both are
    still "rejected by schema, not by the domain" (ticket 6.1's own
    acceptance criterion), just at two different points given this
    ticket's Form-based submission shape.
    """

    def __init__(self, errors: list[dict[str, Any]]) -> None:
        self.errors = errors
        super().__init__(errors)


def _parse_as_of_form_field(raw: str | None) -> date | None:
    """Parse the `as_of` form field's raw string into a `date`, or `None` if blank.

    A raw, un-typed `str | None = Form(None)` parameter (not
    `date | None = Form(None)`) is used for this field deliberately:
    `web/templates/start_run.html`'s `<input type="date">` sends an
    EMPTY STRING (not an absent field) when left blank, which FastAPI's
    own automatic `date`-typed `Form` parsing would reject as malformed
    -- exactly the common, valid "no as_of supplied" case. Parsed here
    instead, by hand, so blank truly means "omitted" (`None`), not
    "invalid".
    """
    if raw is None or raw.strip() == "":
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise RunSubmissionFormError(
            [
                {
                    "loc": ["body", "as_of"],
                    "msg": f"value is not a valid ISO-8601 date: {raw!r}",
                    "type": "value_error",
                }
            ]
        ) from None


def _resolve_run_submission_request(
    *,
    fixture_id: str | None,
    csv_text: str | None,
    uploaded_csv_text: str | None,
    mandate_id: str,
    as_of_raw: str | None,
    config_version: str,
) -> RunSubmissionRequest:
    """Build and validate a `RunSubmissionRequest` from the raw `Form`/`File` fields `submit_run`
    received.

    --- Precedence: explicit CSV content beats a fixture selection -----------

    `web/templates/start_run.html`'s fixture radio group always has one
    option pre-checked (`{% if loop.first %}checked{% endif %}`) --
    plain HTML radio buttons cannot be "unchecked" by the user without
    JavaScript (this project has none, per TECH_SPEC.md §1.1). A
    payload that pastes/uploads a CSV therefore ALSO always carries a
    non-empty `fixture_id` from that pre-checked radio -- which would
    otherwise always trip `RunSubmissionRequest`'s own "exactly one of
    csv_text/fixture_id" invariant. Resolved here, as a disclosed
    judgment call: explicit CSV content (uploaded file, else pasted
    text) always takes precedence over the radio's own default
    selection; the fixture id is only passed through to the schema when
    no CSV content was actually supplied.
    """
    as_of = _parse_as_of_form_field(as_of_raw)

    resolved_csv_text = uploaded_csv_text if uploaded_csv_text else (csv_text or None)
    resolved_fixture_id: str | None = None
    if resolved_csv_text is None:
        candidate_fixture_id = fixture_id or None
        if candidate_fixture_id is not None:
            known_fixture_ids = {entry["id"] for entry in _discover_fixtures()}
            if candidate_fixture_id not in known_fixture_ids:
                raise RunSubmissionFormError(
                    [
                        {
                            "loc": ["body", "fixture_id"],
                            "msg": f"unknown fixture id: {candidate_fixture_id!r}",
                            "type": "value_error",
                        }
                    ]
                )
        resolved_fixture_id = candidate_fixture_id

    try:
        return RunSubmissionRequest.model_validate(
            {
                "csv_text": resolved_csv_text,
                "fixture_id": resolved_fixture_id,
                "mandate_id": mandate_id,
                "as_of": as_of,
                "config_version": config_version,
            }
        )
    except ValidationError as exc:
        raise RunSubmissionFormError(
            [
                {"loc": ["body", *error["loc"]], "msg": error["msg"], "type": error["type"]}
                for error in exc.errors()
            ]
        ) from exc


def _execute_run_full_pipeline(submission: RunSubmissionRequest) -> FullRunResult:
    """The single call site into `pipeline.stages.run_full_pipeline` -- see this module's
    docstring, "Fixture path vs. upload path", for the full reasoning behind every value
    threaded through below. No stage logic is reimplemented here; this function only
    resolves which `csv_text`/`provider`/`as_of`/`lookback` to hand to the real pipeline.
    """
    provider: PriceProvider
    if submission.fixture_id is not None:
        fixture_id = submission.fixture_id
        fixture_dir = FIXTURES_DIR / fixture_id
        csv_text = (fixture_dir / "portfolio.csv").read_text(encoding="utf-8")
        as_of = _FIXTURE_AS_OF.get(fixture_id, date.today())
        lookback = _FIXTURE_LOOKBACK.get(fixture_id, _DEFAULT_LOOKBACK)
        provider = _fixture_price_provider(fixture_id)
    else:
        assert submission.csv_text is not None, (
            "RunSubmissionRequest's own model_validator guarantees exactly one of "
            "csv_text/fixture_id is set; fixture_id is None here, so csv_text must not be"
        )
        csv_text = submission.csv_text
        as_of = submission.as_of if submission.as_of is not None else date.today()
        lookback = _DEFAULT_LOOKBACK
        provider = YFinanceProvider()

    return run_full_pipeline(
        csv_text=csv_text,
        mandate_id=submission.mandate_id,
        as_of=as_of,
        lookback=lookback,
        config_version=submission.config_version,
        code_version=_CODE_VERSION_PLACEHOLDER,
        seed=_DEFAULT_SEED,
        provider=provider,
        risk_free_rate=_DEFAULT_RISK_FREE_RATE,
        objective=Objective.MAX_SHARPE,
    )


@app.post("/runs")
async def submit_run(
    request: Request,
    fixture_id: str | None = Form(None),
    csv_text: str | None = Form(None),
    csv_file: UploadFile | None = File(None),
    mandate_id: str = Form(...),
    as_of: str | None = Form(None),
    config_version: str = Form(...),
) -> Any:
    """`POST /runs` -- BUILD_BACKLOG.md ticket 6.3. See this module's docstring for the
    full design. Genuinely executes `run_full_pipeline` (at the single call site
    `_execute_run_full_pipeline`) for a schema-valid submission, and renders the real
    result via `web/templates/run_result.html`. A malformed submission is rejected with
    HTTP 422 before `run_full_pipeline` is ever called -- either by FastAPI's own
    automatic `Form(...)` validation (missing `mandate_id`/`config_version`), or by
    `_resolve_run_submission_request`'s own manual `RunSubmissionRequest` validation
    (caught here as `RunSubmissionFormError`).
    """
    uploaded_csv_text: str | None = None
    if csv_file is not None and csv_file.filename:
        raw_bytes = await csv_file.read()
        if raw_bytes:
            try:
                uploaded_csv_text = raw_bytes.decode("utf-8")
            except UnicodeDecodeError:
                return JSONResponse(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    content={
                        "detail": [
                            {
                                "loc": ["body", "csv_file"],
                                "msg": "uploaded file is not valid UTF-8 text",
                                "type": "value_error",
                            }
                        ]
                    },
                )

    try:
        submission = _resolve_run_submission_request(
            fixture_id=fixture_id,
            csv_text=csv_text,
            uploaded_csv_text=uploaded_csv_text,
            mandate_id=mandate_id,
            as_of_raw=as_of,
            config_version=config_version,
        )
    except RunSubmissionFormError as exc:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, content={"detail": exc.errors}
        )

    accepted_submissions.append(submission)

    full_run_result = _execute_run_full_pipeline(submission)
    record = build_run_record(full_run_result, full_run_result.execution_id)
    _run_records[full_run_result.execution_id] = record

    return templates.TemplateResponse(
        request,
        "run_result.html",
        {"record": record, "record_json": _run_record_json_text(record)},
    )


@app.get("/runs/{execution_id}")
def get_run_result(request: Request, execution_id: str) -> Any:
    """`GET /runs/{execution_id}` -- BUILD_BACKLOG.md ticket 6.3, "Cached run result view"
    (TECH_SPEC.md §10's own API surface table, read directly this session).

    Looks `execution_id` up in `_run_records` (this module's own
    ephemeral, in-process store -- see this module's docstring) and
    renders the identical `run_result.html` template `POST /runs`
    itself renders. An unknown `execution_id` -- never seen by this
    process, or from a previous process that has since restarted --
    raises `fastapi.HTTPException(404)`, never a crash or a fabricated
    result.
    """
    record = _run_records.get(execution_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"no run found for execution_id={execution_id!r}",
        )
    return templates.TemplateResponse(
        request,
        "run_result.html",
        {"record": record, "record_json": _run_record_json_text(record)},
    )


@app.get("/runs/{execution_id}/record")
def get_run_record(execution_id: str) -> Response:
    """`GET /runs/{execution_id}/record` -- BUILD_BACKLOG.md ticket 6.8, "Run record JSON
    (download)" (TECH_SPEC.md §10's own API surface table, read directly this session).
    Acceptance criterion, verbatim: "Downloadable, valid JSON."

    See this module's docstring, "Ticket 6.8", for the full design. Reuses
    the SAME `_run_records` ephemeral store `get_run_result` (above)
    reads -- no second store. An unknown `execution_id` raises the
    identical `fastapi.HTTPException(404)` `get_run_result` raises for the
    same condition, never a crash or a fabricated record.
    """
    record = _run_records.get(execution_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"no run found for execution_id={execution_id!r}",
        )
    body = _run_record_json_text(record).encode("utf-8")
    return Response(
        content=body,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="run-record-{execution_id}.json"'},
    )


@app.get("/methodology")
def methodology_page(request: Request) -> Any:
    """`GET /methodology` -- MVP_SPEC.md §4 screen S4, "Methodology" (BUILD_BACKLOG.md
    ticket 6.9). Acceptance criterion, verbatim: "No claim contradicted by the
    implementation."

    See this module's docstring, "Ticket 6.9", for the full design and for why each
    context value below is threaded through by reference to a real, already-reviewed
    object rather than re-typed as page prose. Static content -- no `run_full_pipeline`
    call, no fixture, no mandate selection; unlike every other route in this module,
    this page's content does not depend on any particular execution.
    """
    return templates.TemplateResponse(
        request,
        "methodology.html",
        {
            "conventions": CONVENTIONS_REGISTER,
            "quality_thresholds": QualityThresholds(),
            "risk_free_rate": _DEFAULT_RISK_FREE_RATE,
            "limitations": DEFAULT_ASSUMPTIONS_AND_LIMITATIONS_NOTES,
        },
    )


# --- Ticket 6.10 (`GET /about`) helpers -- see this module's docstring, ---
# "Ticket 6.10", for why these read the real source tree live rather than
# threading a hand-typed number into the template.

_ABOUT_TESTS_DIR = Path(__file__).resolve().parent.parent / "tests"
_ABOUT_PRINT_SCAN_ROOTS = (
    Path(__file__).resolve().parent.parent / "domain",
    Path(__file__).resolve().parent.parent / "pipeline",
    Path(__file__).resolve().parent.parent / "adapters",
)


def _count_test_suite() -> tuple[int, int]:
    """Return `(test_function_count, test_file_count)`, read live from `tests/`.

    Walks every `test_*.py` file directly under `tests/` (mirroring
    `pyproject.toml`'s own `[tool.pytest.ini_options]` `python_files =
    ["test_*.py"]` pattern) and counts `ast.FunctionDef` nodes whose name
    starts with `test_` -- an AST scan, not a substring/regex count, so a
    function named inside a string literal or comment is never
    miscounted. This directly contrasts, on the rendered page, with
    `research/V1_AUDIT.md` §0's measured "0 tests" for V1.
    """
    if not _ABOUT_TESTS_DIR.is_dir():
        return 0, 0
    function_count = 0
    file_count = 0
    for py_file in sorted(_ABOUT_TESTS_DIR.glob("test_*.py")):
        file_count += 1
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                function_count += 1
    return function_count, file_count


def _count_runtime_print_calls() -> int:
    """Count real `print(...)` calls under `domain/`, `pipeline/`, `adapters/`, read live.

    The same AST-based mechanism `tests/test_no_print_statements.py`'s
    `find_print_calls` already enforces as ticket 4.7's standing
    invariant ("a grep for `print(` in `domain/`, `pipeline/`,
    `adapters/` returns nothing") -- reimplemented narrowly here rather
    than importing a `tests/`-package symbol into production code, which
    no other route in this module does. Directly contrasts, on the
    rendered page, with `research/V1_AUDIT.md` §4.5's measured 47
    `print()` calls in V1.
    """
    count = 0
    for root in _ABOUT_PRINT_SCAN_ROOTS:
        if not root.is_dir():
            continue
        for py_file in sorted(root.rglob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "print"
                ):
                    count += 1
    return count


@app.get("/about")
def about_page(request: Request) -> Any:
    """`GET /about` -- MVP_SPEC.md §4 screen S5, "About / V1 -> V2" (BUILD_BACKLOG.md
    ticket 6.10). Acceptance criterion, verbatim: "Names specific defects with
    measured magnitudes."

    See this module's docstring, "Ticket 6.10", for the full design. Static
    page, no run context -- like `methodology_page` above, this route never
    calls `run_full_pipeline`. `test_function_count`/`test_file_count` and
    `print_call_count` are read live from the real source tree via
    `_count_test_suite`/`_count_runtime_print_calls` (above) on every
    request, rather than a number typed once into the template that could
    later drift from what the codebase actually contains.
    """
    test_function_count, test_file_count = _count_test_suite()
    return templates.TemplateResponse(
        request,
        "about.html",
        {
            "test_function_count": test_function_count,
            "test_file_count": test_file_count,
            "print_call_count": _count_runtime_print_calls(),
        },
    )


@app.get("/health")
def health_check() -> dict[str, str]:
    """`GET /health` -- BUILD_BACKLOG.md ticket 6.12. TECH_SPEC.md §10's own API surface
    table (read directly this session) lists this route as "Liveness"; TECH_SPEC.md §11
    "Deployment" (read directly this session) names it "for the platform's check."

    Liveness only, per this module's own docstring, "Ticket 6.12": no
    fixture read, no mandate lookup, no call into `run_full_pipeline` or
    any adapter -- just confirmation that this process is up and able to
    handle a request. Returns a plain dict; FastAPI serializes it as a
    trivial `{"status": "ok"}` JSON body with a `200` status.
    """
    return {"status": "ok"}
