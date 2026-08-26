"""Tests for BUILD_BACKLOG.md ticket 6.6 -- the result view's own elements 3-6
(`web/templates/_explanation.html`, `_comparison.html`, `_trade_list.html`,
`_compliance_table.html`).

Acceptance criterion, verbatim: "Every number carries its convention label
(AC-9)." This ticket is also cited by the Application Ready gate's own
criterion 7 (BUILD_BACKLOG.md, read directly this session): "Mandate
compliance table renders for both current and proposed."

MVP_SPEC.md §4 S2's own top-to-bottom element list (read directly this
session): element 3 is the written explanation ("placed high ... it is
what the 60-second test measures"), element 4 is current-vs-proposed
(weights, expected return, volatility, Sharpe, effective N, risk
contribution vs weight per holding), element 5 is the trade list and
turnover, element 6 is mandate compliance for both current and proposed.
Elements 1-2 (run strip, provenance ribbon) are tickets 6.4/6.5's own
scope, already built and tested elsewhere; elements 7-10 are later
tickets' scope and are not touched here.

Every `RunRecord` used below is built from a real `run_full_pipeline` call
against a real, committed fixture -- never a hand-constructed fake
`FullRunResult`/`RunRecord` -- mirroring `tests/test_run_strip.py`'s and
`tests/test_provenance_ribbon.py`'s own established pattern:

  - "completed run with real comparison/trade-list/compliance data":
    `sample-balanced`, whose own already-reviewed dedicated test file
    (`tests/test_sample_balanced_fixture.py`) establishes
    `as_of=date(2022, 12, 30)`, `lookback=timedelta(days=365 * 3)`,
    `mandate_id="balanced-mandate-v1"`, `objective=Objective.MAX_SHARPE`,
    and a genuine current-portfolio MAX_POSITION breach on SYNA (measured
    0.30, limit 0.25) that CHECK_MANDATE WARNs on without halting the run.
  - "VALIDATE-halt": `sample-broken-data` (`tests/test_provenance_ribbon.py`'s
    own already-reviewed literals: `as_of=date(2022, 8, 12)`,
    `lookback=timedelta(days=221)`, `mandate_id="balanced-mandate-v1"`).
  - "INGEST-halt": `sample-bad-input` (`tests/test_run_strip.py`'s own
    already-reviewed literals, reused identically).

Each partial is rendered directly, in isolation, via a plain
`jinja2.Environment` pointed at `web/templates/` -- not indirectly through
an HTTP round trip -- mirroring `tests/test_run_strip.py`'s and
`tests/test_provenance_ribbon.py`'s own established pattern, so these
assertions are proof about each partial's own content, not merely that
some page returned HTTP 200.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import jinja2
import markupsafe
import pytest

from portfolio_decision_engine.adapters.fixtures import FixtureProvider
from portfolio_decision_engine.domain.mandate import RuleStatus
from portfolio_decision_engine.domain.optimizer import Objective
from portfolio_decision_engine.pipeline.context import RunRecord, StageName, build_run_record
from portfolio_decision_engine.pipeline.stages import run_full_pipeline
from portfolio_decision_engine.web.template_helpers import register_template_globals

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "web" / "templates"
FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"

_ENV = jinja2.Environment(loader=jinja2.FileSystemLoader(str(TEMPLATES_DIR)), autoescape=True)
# IMPLEMENTATION_STATE.md Known Item 29 ("ticket 6.13b") -- _comparison.html/_trade_list.html
# now call the `security_name` Jinja global directly (see web/template_helpers.py's own
# module docstring for why this exact registration call is duplicated here rather than
# reimplemented).
register_template_globals(_ENV)


def _render(template_name: str, record: RunRecord) -> str:
    return _ENV.get_template(template_name).render(record=record)


# =============================================================================
# Scenario 1 -- completed run, real comparison/trade-list/compliance data:
# sample-balanced.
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


# --- _explanation.html -------------------------------------------------------


def test_completed_run_explanation_shows_every_statement_with_its_template_id() -> None:
    record = _build_sample_balanced_run_record()
    assert record.explanation is not None

    html = _render("_explanation.html", record)

    assert "No explanation was produced" not in html
    for statement in record.explanation.statements:
        # Rendered with autoescape=True (matching every other partial in this
        # codebase, e.g. _provenance_ribbon.html) -- compare against the same
        # escaping Jinja itself applies, via markupsafe, rather than a raw
        # substring check that would break on any statement containing an
        # apostrophe (e.g. the breach statement's own quoted mandate id).
        assert str(markupsafe.escape(statement.text)) in html
        assert f"<code class=\"explanation__template-id\">{statement.template_id}</code>" in html


def test_validate_halt_explanation_renders_honest_absence_naming_the_halting_stage() -> None:
    record = _build_sample_broken_data_run_record()
    assert record.explanation is None
    assert record.terminal_status.halted_at is StageName.VALIDATE

    html = _render("_explanation.html", record)

    assert "No explanation was produced" in html
    assert "halted at VALIDATE" in html
    assert "<ol" not in html


def test_ingest_halt_explanation_renders_honest_absence_naming_the_halting_stage() -> None:
    record = _build_sample_bad_input_run_record()
    assert record.explanation is None
    assert record.terminal_status.halted_at is StageName.INGEST

    html = _render("_explanation.html", record)

    assert "No explanation was produced" in html
    assert "halted at INGEST" in html
    assert "<ol" not in html


# --- _comparison.html ---------------------------------------------------------


def test_completed_run_comparison_labels_every_metric_with_its_convention_id() -> None:
    record = _build_sample_balanced_run_record()
    comparison = record.results.comparison
    assert comparison is not None

    html = _render("_comparison.html", record)

    assert "No comparison was produced" not in html
    assert f"({comparison.current_expected_return.convention.id})" in html
    assert f"({comparison.current_volatility.convention.id})" in html
    assert f"({comparison.current_sharpe.convention.id}" in html
    assert "Effective N (no register convention)" in html

    assert f"{comparison.current_expected_return.convention.id}" == "RET_ARITH_ANN"
    assert f"{comparison.current_volatility.convention.id}" == "VOL_ANN"
    assert f"{comparison.current_sharpe.convention.id}" == "SHARPE"


def test_completed_run_comparison_shows_every_holding_with_weight_and_risk_share() -> None:
    record = _build_sample_balanced_run_record()
    comparison = record.results.comparison
    assert comparison is not None

    html = _render("_comparison.html", record)

    holdings_section = html.split("Risk contribution vs. weight")[1]
    for trade in comparison.trade_list.trades:
        assert trade.ticker in holdings_section
        assert f"{'%.2f' % (trade.current_weight * 100)}%" in holdings_section
        assert f"{'%.2f' % (trade.proposed_weight * 100)}%" in holdings_section

        # Independently recompute the risk-share ratio this partial renders
        # (component risk contribution / that side's own total volatility --
        # the identical formula pipeline/stages.py's _stage_analyze already
        # uses for its own top_risk_share), off the real ComparisonResult,
        # never off the rendered HTML.
        expected_current_share = (
            comparison.current_risk_contribution[trade.ticker] / comparison.current_volatility.value
        )
        expected_proposed_share = (
            comparison.proposed_risk_contribution[trade.ticker]
            / comparison.proposed_volatility.value
        )
        assert f"{'%.2f' % (expected_current_share * 100)}%" in holdings_section
        assert f"{'%.2f' % (expected_proposed_share * 100)}%" in holdings_section

    assert "no register convention" in holdings_section.lower()


def test_validate_halt_comparison_renders_honest_absence_naming_the_halting_stage() -> None:
    record = _build_sample_broken_data_run_record()
    assert record.results.comparison is None
    assert record.terminal_status.halted_at is StageName.VALIDATE

    html = _render("_comparison.html", record)

    assert "No comparison was produced" in html
    assert "halted at VALIDATE" in html
    assert "<table" not in html


# --- _trade_list.html ---------------------------------------------------------


def test_completed_run_trade_list_shows_turnover_with_its_convention_and_every_trade() -> None:
    record = _build_sample_balanced_run_record()
    comparison = record.results.comparison
    assert comparison is not None
    trade_list = comparison.trade_list

    html = _render("_trade_list.html", record)

    assert "No trade list was produced" not in html
    assert f"({trade_list.convention.id})" in html
    assert trade_list.convention.id == "TURNOVER_ONE_WAY"
    assert f"{'%.2f' % (trade_list.turnover * 100)}%" in html
    assert "MVP B scope" in html

    for trade in trade_list.trades:
        assert trade.ticker in html
        assert trade.direction in html


def test_ingest_halt_trade_list_renders_honest_absence_naming_the_halting_stage() -> None:
    record = _build_sample_bad_input_run_record()
    assert record.results.comparison is None
    assert record.terminal_status.halted_at is StageName.INGEST

    html = _render("_trade_list.html", record)

    assert "No trade list was produced" in html
    assert "halted at INGEST" in html
    assert "<table" not in html


# --- _compliance_table.html ---------------------------------------------------


def test_completed_run_compliance_table_renders_for_both_current_and_proposed() -> None:
    """Application Ready gate criterion 7 (BUILD_BACKLOG.md, read directly this session):
    "Mandate compliance table renders for both current and proposed."."""
    record = _build_sample_balanced_run_record()
    current_compliance = record.results.current_compliance
    proposed_compliance = record.results.proposed_compliance
    assert current_compliance is not None
    assert proposed_compliance is not None

    html = _render("_compliance_table.html", record)

    assert "No current-portfolio compliance report was produced" not in html
    assert "No proposed-portfolio compliance report was produced" not in html

    # The current portfolio's own genuine MAX_POSITION breach on SYNA
    # (measured 0.30, limit 0.25) -- independently established in
    # tests/test_sample_balanced_fixture.py -- is named, with its measured
    # value and PASS/BREACH status, not merely a generic "non-compliant" flag.
    current_section = html.split("Proposed portfolio")[0]
    max_position = current_compliance.for_rule("MAX_POSITION")
    assert max_position.status is RuleStatus.BREACH
    assert "MAX_POSITION" in current_section
    assert "BREACH" in current_section
    assert "SYNA: 30.00%" in current_section
    assert "(no register convention)" in current_section.lower()

    proposed_section = html.split("Proposed portfolio")[1]
    for evaluation in proposed_compliance.evaluations:
        assert evaluation.rule_id in proposed_section
        assert evaluation.status.value in proposed_section


def test_validate_halt_compliance_table_renders_honest_absence_for_both_halves() -> None:
    record = _build_sample_broken_data_run_record()
    assert record.results.current_compliance is None
    assert record.results.proposed_compliance is None
    assert record.terminal_status.halted_at is StageName.VALIDATE

    html = _render("_compliance_table.html", record)

    assert "No current-portfolio compliance report was produced" in html
    assert "halted at VALIDATE" in html
    assert "No proposed-portfolio compliance report was produced" in html
    assert "<table" not in html


# =============================================================================
# Scenario 2 -- VALIDATE-halt, real provenance but no analytics:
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


# =============================================================================
# Scenario 3 -- INGEST-halt, no run context ever built: sample-bad-input.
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


# =============================================================================
# run_result.html includes each partial exactly once, in S2's own
# top-to-bottom order, immediately after the provenance ribbon.
# =============================================================================


@pytest.mark.parametrize(
    "template_name",
    [
        "_explanation.html",
        "_comparison.html",
        "_trade_list.html",
        "_compliance_table.html",
    ],
)
def test_run_result_html_includes_each_ticket_6_6_partial_exactly_once(template_name: str) -> None:
    source = (TEMPLATES_DIR / "run_result.html").read_text(encoding="utf-8")
    assert source.count(f'{{% include "{template_name}" %}}') == 1


def test_run_result_html_orders_ticket_6_6_partials_per_mvp_spec_s2() -> None:
    """MVP_SPEC.md §4 S2's own literal ordering (read directly this session): provenance
    ribbon (element 2), explanation (element 3), comparison (element 4), trade list
    (element 5), compliance table (element 6)."""
    source = (TEMPLATES_DIR / "run_result.html").read_text(encoding="utf-8")
    ribbon_index = source.index('{% include "_provenance_ribbon.html" %}')
    explanation_index = source.index('{% include "_explanation.html" %}')
    comparison_index = source.index('{% include "_comparison.html" %}')
    trade_list_index = source.index('{% include "_trade_list.html" %}')
    compliance_index = source.index('{% include "_compliance_table.html" %}')

    assert ribbon_index < explanation_index < comparison_index < trade_list_index < (
        compliance_index
    )
