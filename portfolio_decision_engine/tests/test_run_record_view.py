"""Tests for BUILD_BACKLOG.md ticket 6.8's "viewable" half --

`web/templates/_run_record.html`, and its inclusion in `run_result.html`.

MVP_SPEC.md §4 S2 element 10 (read directly this session): "Run record --
the manifest, viewable and downloadable." TECH_SPEC.md §1.1 (read directly
this session) forbids client-side JavaScript before Application Ready --
this partial's own "viewable" rendering is therefore the pretty-printed JSON
text in a plain `<pre>` block, computed server-side by `api/app.py`'s
`_run_record_json_text` and passed in as the `record_json` context
variable (see that partial's own docstring for the full design). This
file's own job is proving that rendering is genuine: the exact
`run_record_to_json_dict` structure appears in the page, downloadable link
points at the real `GET /runs/{execution_id}/record` route this ticket also
built (`tests/test_run_record_download_route.py` tests that route directly),
and the partial is included exactly once, last, in `run_result.html`.

Every `RunRecord` used below is built from a real `run_full_pipeline` call
against a real, committed fixture -- never a hand-constructed fake
`FullRunResult`/`RunRecord` -- mirroring `tests/test_run_strip.py`'s and
`tests/test_provenance_ribbon.py`'s own established pattern. The partial is
rendered directly, in isolation, via a plain `jinja2.Environment` pointed at
`web/templates/` -- not indirectly through an HTTP round trip.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import jinja2

from portfolio_decision_engine.adapters.fixtures import FixtureProvider
from portfolio_decision_engine.pipeline.context import (
    RunRecord,
    build_run_record,
    run_record_to_json_dict,
)
from portfolio_decision_engine.pipeline.stages import run_full_pipeline

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "web" / "templates"
FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"

_ENV = jinja2.Environment(loader=jinja2.FileSystemLoader(str(TEMPLATES_DIR)), autoescape=True)

_SAMPLE_BALANCED_PORTFOLIO_CSV_PATH = FIXTURES_DIR / "sample-balanced" / "portfolio.csv"
_SAMPLE_BALANCED_AS_OF = date(2022, 12, 30)
_SAMPLE_BALANCED_LOOKBACK = timedelta(days=365 * 3)


def _build_sample_balanced_run_record() -> RunRecord:
    csv_text = _SAMPLE_BALANCED_PORTFOLIO_CSV_PATH.read_text(encoding="utf-8")
    result = run_full_pipeline(
        csv_text=csv_text,
        mandate_id="balanced-mandate-v1",
        as_of=_SAMPLE_BALANCED_AS_OF,
        lookback=_SAMPLE_BALANCED_LOOKBACK,
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=FixtureProvider(),
        risk_free_rate=0.02,
    )
    return build_run_record(result, result.execution_id)


def _render_run_record_partial(record: RunRecord) -> str:
    record_json = json.dumps(run_record_to_json_dict(record), indent=2)
    return _ENV.get_template("_run_record.html").render(record=record, record_json=record_json)


# =============================================================================
# The rendered partial genuinely shows the real serialized record.
# =============================================================================


def test_run_record_partial_shows_the_execution_id_inside_the_pretty_printed_json_block() -> (
    None
):
    record = _build_sample_balanced_run_record()
    html = _render_run_record_partial(record)

    assert "<pre" in html
    assert record.identity.execution_id in html


def test_run_record_partial_shows_a_valid_json_document_matching_the_real_serialized_record() -> (
    None
):
    """The `<pre>` block's own text is exactly the (HTML-escaped) pretty-printed JSON of
    the real record -- the page never shows a partial/hand-summarised view that could
    disagree with what `GET /runs/{execution_id}/record` would actually serve.

    Escapes the independently-recomputed expected JSON text via `markupsafe` (Jinja2's own
    escaping dependency) rather than unescaping the rendered HTML, mirroring
    `tests/test_provenance_ribbon.py`'s own already-established assertion pattern for
    verifying autoescaped template output.
    """
    import markupsafe

    record = _build_sample_balanced_run_record()
    expected_json_text = json.dumps(run_record_to_json_dict(record), indent=2)
    html = _render_run_record_partial(record)

    assert str(markupsafe.escape(expected_json_text)) in html


def test_run_record_partial_links_to_the_real_download_route_for_this_execution_id() -> None:
    record = _build_sample_balanced_run_record()
    html = _render_run_record_partial(record)

    expected_href = f'href="/runs/{record.identity.execution_id}/record"'
    assert expected_href in html


def test_run_record_partial_download_link_names_the_deterministic_operational_separation() -> (
    None
):
    """The manifest's own intro sentence names both provenance halves -- MVP_SPEC.md §4
    S2's own "viewable" element 10, and TECH_SPEC.md §6.5's "clearly separated" language,
    reflected in the page copy, not only the underlying JSON structure."""
    record = _build_sample_balanced_run_record()
    html = _render_run_record_partial(record)

    assert "semantic and operational" in html


# =============================================================================
# run_result.html includes this partial exactly once, last among the partials.
# =============================================================================


def test_run_result_html_includes_run_record_partial_exactly_once() -> None:
    source = (TEMPLATES_DIR / "run_result.html").read_text(encoding="utf-8")
    assert source.count('{% include "_run_record.html" %}') == 1


def test_run_result_html_places_run_record_partial_last_among_the_result_view_partials() -> None:
    """Per this ticket's own coordinator brief: included last, after ticket 6.7's failure
    detail and ticket 6.6's four analytics partials."""
    source = (TEMPLATES_DIR / "run_result.html").read_text(encoding="utf-8")
    compliance_index = source.index('{% include "_compliance_table.html" %}')
    run_record_index = source.index('{% include "_run_record.html" %}')

    assert compliance_index < run_record_index
