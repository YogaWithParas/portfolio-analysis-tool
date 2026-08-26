"""Tests for BUILD_BACKLOG.md ticket 6.5 -- the data & provenance ribbon
(`web/templates/_provenance_ribbon.html`).

Acceptance criterion, verbatim: "Source, adjustment convention, as-of, obs
count, window, coverage, check summary."

MVP_SPEC.md §4 S2's own second element (read directly this session):
"Data & provenance ribbon -- source, adjustment convention, as-of,
observation count, window, per-check status summary, and any flagged asset
named explicitly, with its available history." This is the ribbon element
this ticket adds, immediately below the run strip S2's own element 1.

TECH_SPEC.md §6.5 (read directly this session): `RunRecord.provenance`
splits into `semantic` (provider, adjustment convention, as-of, coverage
per ticker, aligned window) and `operational` (retrieval timestamp, cache
hit/miss, cache age).

Every `RunRecord` used below is built from a real `run_full_pipeline`
call against a real, committed fixture -- never a hand-constructed fake
`FullRunResult`/`RunRecord`:

  - "completed run with real provenance": `sample-balanced`, whose own
    already-reviewed dedicated test file (`tests/test_sample_balanced_
    fixture.py`) establishes `as_of=date(2022, 12, 30)`,
    `lookback=timedelta(days=365 * 3)`, `mandate_id="balanced-mandate-v1"`.
  - "VALIDATE-halt with real provenance": `sample-broken-data`
    (`tests/test_sample_broken_data_fixture.py`'s own already-reviewed
    literals: `as_of=date(2022, 8, 12)`, `lookback=timedelta(days=221)`,
    `mandate_id="balanced-mandate-v1"`; outcome: INGEST PASS -> VALIDATE
    FAIL, three distinct failed check classes, with `BRKNC`/`BRKND` the
    two tickers independently shown there to be responsible).
  - "INGEST-halt, provenance genuinely None": `sample-bad-input`
    (`tests/test_run_strip.py`'s own already-reviewed literals, reused
    here identically: `as_of=date(2022, 8, 12)`,
    `lookback=timedelta(days=221)`, `mandate_id="balanced-mandate-v1"`).

The partial is rendered directly, in isolation, via a plain
`jinja2.Environment` pointed at `web/templates/` -- not indirectly through
an HTTP round trip -- mirroring `tests/test_run_strip.py`'s own established
pattern, so these assertions are proof about the partial's own content,
not merely that some page returned HTTP 200.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import jinja2
import markupsafe
import pytest

from portfolio_decision_engine.adapters.fixtures import FixtureProvider
from portfolio_decision_engine.domain.optimizer import Objective
from portfolio_decision_engine.pipeline.context import RunRecord, StageName, build_run_record
from portfolio_decision_engine.pipeline.stages import run_full_pipeline
from portfolio_decision_engine.web.template_helpers import register_template_globals

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "web" / "templates"
FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"

_ENV = jinja2.Environment(loader=jinja2.FileSystemLoader(str(TEMPLATES_DIR)), autoescape=True)
# IMPLEMENTATION_STATE.md Known Item 29 ("ticket 6.13b") -- _provenance_ribbon.html now calls
# the `security_name` Jinja global directly (see web/template_helpers.py's own module
# docstring for why this exact registration call is duplicated here rather than
# reimplemented).
register_template_globals(_ENV)


def _render_ribbon(record: RunRecord) -> str:
    return _ENV.get_template("_provenance_ribbon.html").render(record=record)


# =============================================================================
# Scenario 1 -- completed run, real provenance: sample-balanced.
# =============================================================================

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
        objective=Objective.MAX_SHARPE,
    )
    return build_run_record(result, result.execution_id)


def test_completed_run_ribbon_shows_source_convention_as_of_window_and_obs_count() -> None:
    record = _build_sample_balanced_run_record()

    # Independently verify, against the real RunRecord (not the rendered
    # HTML), that this scenario genuinely has real provenance before
    # trusting any assertion about how it renders.
    assert record.provenance.semantic is not None
    semantic = record.provenance.semantic

    html = _render_ribbon(record)

    assert f"<dd>{semantic.provider_name}</dd>" in html
    assert f"<dd>{semantic.adjustment_convention_id}</dd>" in html
    assert f"<dd>{semantic.as_of}</dd>" in html
    assert f"{semantic.aligned_start} to {semantic.aligned_end}" in html

    expected_obs_proxy = max(tc.observation_count for tc in semantic.coverage)
    assert f"{expected_obs_proxy} obs" in html

    assert "No price data was ever retrieved" not in html


def test_completed_run_ribbon_names_every_ticker_with_its_own_available_history() -> None:
    record = _build_sample_balanced_run_record()
    semantic = record.provenance.semantic
    assert semantic is not None

    html = _render_ribbon(record)

    # Every ticker in the coverage report appears with its own real
    # first/last observation date and observation count -- independently
    # read off the RunRecord, not copy-pasted.
    for tc in semantic.coverage:
        assert f"<td>{tc.ticker}</td>" in html
        assert f"<td>{tc.first_observation}</td>" in html
        assert f"<td>{tc.last_observation}</td>" in html
        assert f"<td>{tc.observation_count}</td>" in html


def test_completed_run_ribbon_check_summary_reflects_a_real_validate_pass() -> None:
    record = _build_sample_balanced_run_record()
    by_stage = {stage.stage: stage for stage in record.stages}
    validate = by_stage[StageName.VALIDATE]

    # Independently confirm this fixture's own VALIDATE outcome before
    # trusting an assertion phrased around it.
    assert validate.status.value == "PASS"
    assert validate.warnings == ()

    html = _render_ribbon(record)

    assert "VALIDATE: PASS." in html
    assert "All registered data-quality checks passed." in html


# =============================================================================
# Scenario 2 -- VALIDATE-halt, real provenance: sample-broken-data.
# =============================================================================

_SAMPLE_BROKEN_DATA_DIR = FIXTURES_DIR / "sample-broken-data"
_SAMPLE_BROKEN_DATA_AS_OF = date(2022, 8, 12)
_SAMPLE_BROKEN_DATA_LOOKBACK = timedelta(days=221)


def _build_sample_broken_data_run_record() -> RunRecord:
    csv_text = (_SAMPLE_BROKEN_DATA_DIR / "portfolio.csv").read_text(encoding="utf-8")
    result = run_full_pipeline(
        csv_text=csv_text,
        mandate_id="balanced-mandate-v1",
        as_of=_SAMPLE_BROKEN_DATA_AS_OF,
        lookback=_SAMPLE_BROKEN_DATA_LOOKBACK,
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=FixtureProvider(panel_path=_SAMPLE_BROKEN_DATA_DIR / "prices.csv"),
        risk_free_rate=0.02,
    )
    return build_run_record(result, result.execution_id)


def test_validate_halt_ribbon_still_reports_real_provenance_because_prices_were_retrieved() -> (
    None
):
    record = _build_sample_broken_data_run_record()

    assert record.terminal_status.completed is False
    assert record.terminal_status.halted_at is StageName.VALIDATE
    # STAGE 2 VALIDATE retrieves real price history and computes
    # coverage/quality reports BEFORE deciding FAIL -- provenance is
    # genuinely populated for this halt case, unlike an INGEST-halt.
    assert record.provenance.semantic is not None

    html = _render_ribbon(record)

    assert "No price data was ever retrieved" not in html
    assert f"<dd>{record.provenance.semantic.provider_name}</dd>" in html


def test_validate_halt_ribbon_names_the_two_low_coverage_tickers_with_their_history() -> (
    None
):
    record = _build_sample_broken_data_run_record()
    semantic = record.provenance.semantic
    assert semantic is not None
    by_ticker = {tc.ticker: tc for tc in semantic.coverage}

    # Independently derived ground truth for this fixture (also
    # established, by an independent computation, in
    # tests/test_sample_broken_data_fixture.py): BRKNA/BRKNB have full
    # coverage (160 real observations against a 155-observation
    # holiday-aware expectation, clamped to a 1.0 ratio); BRKNC has 40
    # real observations (ratio 40/155); BRKND has 152 (ratio 152/155).
    assert by_ticker["BRKNA"].coverage_ratio == pytest.approx(1.0)
    assert by_ticker["BRKNB"].coverage_ratio == pytest.approx(1.0)
    assert by_ticker["BRKNC"].observation_count == 40
    assert by_ticker["BRKNC"].coverage_ratio == pytest.approx(40 / 155)
    assert by_ticker["BRKND"].observation_count == 152
    assert by_ticker["BRKND"].coverage_ratio == pytest.approx(152 / 155)

    html = _render_ribbon(record)

    notable_segment = html.split("Notable:")[1].split("</p>")[0]
    assert "BRKNC" in notable_segment
    assert "BRKND" in notable_segment
    assert "BRKNA" not in notable_segment
    assert "BRKNB" not in notable_segment

    # The flagged tickers' own real available history appears alongside
    # their name -- not merely their ticker symbol in isolation.
    assert f"{by_ticker['BRKNC'].observation_count} obs" in notable_segment
    assert (
        f"{by_ticker['BRKNC'].first_observation} to {by_ticker['BRKNC'].last_observation}"
        in notable_segment
    )
    assert f"{by_ticker['BRKND'].observation_count} obs" in notable_segment
    assert (
        f"{by_ticker['BRKND'].first_observation} to {by_ticker['BRKND'].last_observation}"
        in notable_segment
    )


def test_validate_halt_ribbon_check_summary_honestly_reflects_the_real_validate_fail() -> None:
    record = _build_sample_broken_data_run_record()
    by_stage = {stage.stage: stage for stage in record.stages}
    validate = by_stage[StageName.VALIDATE]

    assert validate.status.value == "FAIL"
    assert validate.warnings != ()
    expected_summary = validate.warnings[0]

    html = _render_ribbon(record)

    assert "VALIDATE: FAIL." in html
    # The template is rendered with autoescape=True (matching
    # web/templates/_run_strip.html's own established convention), so
    # the raw summary sentence's apostrophes are HTML-escaped in the
    # rendered output -- compare against the same escaping Jinja itself
    # applies, via markupsafe (jinja2's own escaping dependency), rather
    # than weakening this into a partial-substring check.
    assert str(markupsafe.escape(expected_summary)) in html
    # All three failed check ids named in VALIDATE's own real summary
    # sentence, never invented separately by this partial.
    assert "coverage_ratio_meets_threshold" in html
    assert "min_observations_per_asset" in html
    assert "no_excessive_consecutive_gap_run" in html


# =============================================================================
# Scenario 3 -- INGEST-halt, provenance genuinely None: sample-bad-input.
# =============================================================================

_SAMPLE_BAD_INPUT_PORTFOLIO_CSV_PATH = FIXTURES_DIR / "sample-bad-input" / "portfolio.csv"
_SAMPLE_BAD_INPUT_AS_OF = date(2022, 8, 12)
_SAMPLE_BAD_INPUT_LOOKBACK = timedelta(days=221)


def _build_sample_bad_input_run_record() -> RunRecord:
    csv_text = _SAMPLE_BAD_INPUT_PORTFOLIO_CSV_PATH.read_text(encoding="utf-8")
    result = run_full_pipeline(
        csv_text=csv_text,
        mandate_id="balanced-mandate-v1",
        as_of=_SAMPLE_BAD_INPUT_AS_OF,
        lookback=_SAMPLE_BAD_INPUT_LOOKBACK,
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=FixtureProvider(),
        risk_free_rate=0.02,
    )
    return build_run_record(result, result.execution_id)


def test_ingest_halt_ribbon_renders_an_honest_no_data_state_without_crashing_or_fabricating() -> (
    None
):
    record = _build_sample_bad_input_run_record()

    assert record.terminal_status.completed is False
    assert record.terminal_status.halted_at is StageName.INGEST
    # No price history was ever retrieved -- provenance is genuinely
    # absent, not merely sparse.
    assert record.provenance.semantic is None
    assert record.provenance.operational is None

    html = _render_ribbon(record)

    assert "No price data was ever retrieved for this run" in html
    assert "halted at INGEST" in html
    assert "before STAGE 2 VALIDATE could run" in html

    # Never a fabricated source/convention/coverage/check summary.
    assert "<dl class=\"provenance-ribbon__summary\">" not in html
    assert "<table" not in html
    assert "Notable:" not in html
    assert "VALIDATE:" not in html


# =============================================================================
# run_result.html includes the partial exactly once, immediately after the
# run strip.
# =============================================================================


def test_run_result_html_includes_the_provenance_ribbon_partial_exactly_once() -> None:
    source = (TEMPLATES_DIR / "run_result.html").read_text(encoding="utf-8")
    assert source.count('{% include "_provenance_ribbon.html" %}') == 1


def test_run_result_html_includes_the_provenance_ribbon_immediately_after_the_run_strip() -> None:
    source = (TEMPLATES_DIR / "run_result.html").read_text(encoding="utf-8")
    run_strip_index = source.index('{% include "_run_strip.html" %}')
    ribbon_index = source.index('{% include "_provenance_ribbon.html" %}')
    assert run_strip_index < ribbon_index
