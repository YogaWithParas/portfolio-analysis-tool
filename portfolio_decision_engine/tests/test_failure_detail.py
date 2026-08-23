"""Tests for BUILD_BACKLOG.md ticket 6.7 -- the failure view

(`web/templates/_failure_detail.html`), plus the `RunResults.quality_report`
exposure this ticket adds to `pipeline/context.py`.

Ticket 6.7 (verbatim): "Failure view -- failing stage expanded, each failed
check with measured value and threshold, no analytics anywhere | M | Renders
both `sample-broken-data` and `sample-bad-input` correctly." This ticket is
also cited by the Application Ready gate's own criterion 2 (BUILD_BACKLOG.md,
read directly this session): "sample-broken-data halts at VALIDATE (having
passed INGEST), produces no analytics, and names each failed check with
measured value and threshold."

MVP_SPEC.md §4 S3 (read directly this session), verbatim: "The run strip
halted, the failing stage expanded, each failed check with its measured
value and threshold, and a plain-English statement of what is required to
proceed. No analytics, no charts, no partial numbers."

Every `RunRecord` used below is built from a real `run_full_pipeline` call
against a real, committed fixture -- never a hand-constructed fake
`FullRunResult`/`RunRecord` -- mirroring `tests/test_run_strip.py`'s,
`tests/test_provenance_ribbon.py`'s and `tests/test_result_view.py`'s own
established pattern:

  - "VALIDATE-halt": `sample-broken-data`, whose real per-check measured
    values/thresholds are cross-checked against
    `tests/test_sample_broken_data_fixture.py`'s own already-established
    ground truth (`test_sample_broken_data_fixture_reports_distinct_
    fail_check_classes_with_measured_values`), not re-derived independently.
  - "INGEST-halt": `sample-bad-input`, whose real FAIL summary is
    cross-checked against `tests/test_sample_bad_input_fixture.py`'s own
    already-established ground truth (`test_sample_bad_input_fixture_
    ingest_fails_citing_duplicate_tickers`).
  - "completed run": `sample-balanced` (`tests/test_sample_balanced_
    fixture.py`'s own literals, reused identically), to prove this
    partial's own honest-absence branch for a run that never halted.

Each partial is rendered directly, in isolation, via a plain
`jinja2.Environment` pointed at `web/templates/` -- not indirectly through
an HTTP round trip (see BUILD_BACKLOG.md's own Known Item 25: `TestClient`
is unusable in this environment).
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import jinja2

from portfolio_decision_engine.adapters.fixtures import FixtureProvider
from portfolio_decision_engine.domain.optimizer import Objective
from portfolio_decision_engine.domain.quality import (
    CHECK_COVERAGE_RATIO_MEETS_THRESHOLD,
    CHECK_MIN_OBSERVATIONS_PER_ASSET,
    CHECK_NO_EXCESSIVE_GAP_RUN,
)
from portfolio_decision_engine.pipeline.context import RunRecord, StageName, build_run_record
from portfolio_decision_engine.pipeline.stages import run_full_pipeline

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "web" / "templates"
FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"

_ENV = jinja2.Environment(loader=jinja2.FileSystemLoader(str(TEMPLATES_DIR)), autoescape=True)


def _render(template_name: str, record: RunRecord) -> str:
    return _ENV.get_template(template_name).render(record=record)


# =============================================================================
# Scenario 1 -- VALIDATE-halt, real per-check measured values/thresholds:
# sample-broken-data.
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


def test_sample_broken_data_run_record_exposes_the_real_data_quality_report() -> None:
    """This ticket's own mechanical gap-closing: `RunResults.quality_report` now carries
    the real `DataQualityReport` STAGE 2 VALIDATE built, not merely failed-check-id
    strings."""
    record = _build_sample_broken_data_run_record()
    assert record.terminal_status.halted_at is StageName.VALIDATE
    assert record.results.quality_report is not None
    assert record.results.quality_report.has_failed is True


def test_sample_broken_data_failure_detail_names_halting_stage_and_omits_analytics() -> None:
    record = _build_sample_broken_data_run_record()

    html = _render("_failure_detail.html", record)

    assert "This run completed" not in html
    assert "Halted at" in html
    assert "VALIDATE" in html
    # No analytics artefact anywhere on this partial.
    assert "Sharpe" not in html
    assert "turnover" not in html.lower()


def test_sample_broken_data_failure_detail_renders_gap_run_check_measured_value_and_threshold() -> (
    None
):
    """Cross-checked against tests/test_sample_broken_data_fixture.py's own established
    ground truth: CHECK_NO_EXCESSIVE_GAP_RUN FAILs on BRKND, measured 8.0, threshold 5.0."""
    record = _build_sample_broken_data_run_record()
    html = _render("_failure_detail.html", record)

    assert CHECK_NO_EXCESSIVE_GAP_RUN in html
    assert "FAIL" in html
    assert f"BRKND: {8.0:.4f}" in html
    assert f"{5.0:.4f}" in html
    # BRKND is named as the affected ticker for this specific check.
    checks_section = html.split("Failed and warned checks")[1]
    gap_run_row = [
        row for row in checks_section.split("<tr>") if CHECK_NO_EXCESSIVE_GAP_RUN in row
    ][0]
    assert "BRKND" in gap_run_row


def test_sample_broken_data_failure_detail_renders_coverage_ratio_measured_and_threshold() -> None:
    """Cross-checked against tests/test_sample_broken_data_fixture.py's own established
    ground truth: CHECK_COVERAGE_RATIO_MEETS_THRESHOLD FAILs on BRKNC, measured
    40/155, threshold 0.90."""
    record = _build_sample_broken_data_run_record()
    html = _render("_failure_detail.html", record)

    assert CHECK_COVERAGE_RATIO_MEETS_THRESHOLD in html
    assert f"BRKNC: {40 / 155:.4f}" in html
    assert f"{0.90:.4f}" in html


def test_sample_broken_data_failure_detail_renders_min_observations_measured_and_threshold() -> (
    None
):
    """Cross-checked against tests/test_sample_broken_data_fixture.py's own established
    ground truth: CHECK_MIN_OBSERVATIONS_PER_ASSET FAILs on BRKNC, measured 40.0,
    threshold 60.0."""
    record = _build_sample_broken_data_run_record()
    html = _render("_failure_detail.html", record)

    assert CHECK_MIN_OBSERVATIONS_PER_ASSET in html
    assert f"BRKNC: {40.0:.4f}" in html
    assert f"{60.0:.4f}" in html


def test_sample_broken_data_failure_detail_states_what_is_required_to_proceed() -> None:
    record = _build_sample_broken_data_run_record()
    html = _render("_failure_detail.html", record)

    assert "To proceed" in html
    assert "resubmit the run" in html


# =============================================================================
# Scenario 2 -- INGEST-halt, no per-check registry: sample-bad-input.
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


def test_sample_bad_input_run_record_has_no_quality_report() -> None:
    """No per-check registry exists at STAGE 1 INGEST (TECH_SPEC.md §4 STAGE 1's own
    FAILURE CONDITION row, read directly this session, names a single condition, not a
    check-by-check registry) -- `record.results.quality_report` is honestly `None`."""
    record = _build_sample_bad_input_run_record()
    assert record.terminal_status.halted_at is StageName.INGEST
    assert record.results.quality_report is None


def test_sample_bad_input_failure_detail_names_ingest_and_the_real_fail_summary() -> None:
    """Cross-checked against tests/test_sample_bad_input_fixture.py's own established
    ground truth: the real INGEST FAIL summary names the duplicate-ticker condition and
    cites 'AAA' explicitly."""
    record = _build_sample_bad_input_run_record()
    html = _render("_failure_detail.html", record)

    assert "This run completed" not in html
    assert "Halted at" in html
    assert "INGEST" in html
    assert "duplicate" in html.lower()
    assert "AAA" in html


def test_sample_bad_input_failure_detail_renders_no_per_check_table() -> None:
    """No per-check registry exists at STAGE 1 -- this partial must not fabricate one."""
    record = _build_sample_bad_input_run_record()
    html = _render("_failure_detail.html", record)

    assert "<table" not in html
    assert "Failed and warned checks" not in html


def test_sample_bad_input_failure_detail_states_what_is_required_to_proceed() -> None:
    record = _build_sample_bad_input_run_record()
    html = _render("_failure_detail.html", record)

    assert "To proceed" in html
    assert "portfolio input file" in html


# =============================================================================
# Scenario 3 -- completed run: sample-balanced. Honest absence, the reverse direction.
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


def test_completed_run_failure_detail_renders_honest_absence_not_a_fabricated_failure() -> None:
    record = _build_sample_balanced_run_record()
    assert record.terminal_status.completed is True

    html = _render("_failure_detail.html", record)

    assert "This run completed" in html
    assert "nothing to expand" in html
    assert "Halted at" not in html
    assert "<table" not in html


def test_completed_run_run_record_still_exposes_the_real_data_quality_report() -> None:
    """The new `quality_report` field is populated for a completed run too (STAGE 2
    VALIDATE ran and produced one) -- this ticket exposes an already-computed object, it
    does not gate its presence on the run having failed."""
    record = _build_sample_balanced_run_record()
    assert record.results.quality_report is not None
    assert record.results.quality_report.has_failed is False


# =============================================================================
# run_result.html includes this partial exactly once, immediately after the run strip.
# =============================================================================


def test_run_result_html_includes_failure_detail_partial_exactly_once() -> None:
    source = (TEMPLATES_DIR / "run_result.html").read_text(encoding="utf-8")
    assert source.count('{% include "_failure_detail.html" %}') == 1


def test_run_result_html_places_failure_detail_immediately_after_the_run_strip() -> None:
    """MVP_SPEC.md §4 S3's own ordering (read directly this session): run strip halted,
    then the failing stage expanded -- this partial sits between the run strip and the
    provenance ribbon, the closest this codebase's single-template architecture can get
    to S3's own literal element order."""
    source = (TEMPLATES_DIR / "run_result.html").read_text(encoding="utf-8")
    run_strip_index = source.index('{% include "_run_strip.html" %}')
    failure_detail_index = source.index('{% include "_failure_detail.html" %}')
    provenance_index = source.index('{% include "_provenance_ribbon.html" %}')

    assert run_strip_index < failure_detail_index < provenance_index
