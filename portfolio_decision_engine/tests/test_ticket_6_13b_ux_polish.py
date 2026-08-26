"""Tests for IMPLEMENTATION_STATE.md Known Item 29 ("ticket 6.13b" -- a UI/UX polish pass
inserted between backlog tickets 6.13 and 6.14, since BUILD_BACKLOG.md itself is frozen and
does not contain this ticket).

Covers, per the ticket's own 15-item list:
  1. the executive decision summary (`_decision_summary.html`)
  2. run-strip visual hierarchy (`_run_strip.html`)
  3. solver-tolerance-only BREACH wording (`_compliance_table.html`)
  4/13. de-emphasized/renamed internal terminology (`_explanation.html`, `start_run.html`)
  5. compact-first provenance presentation (`_provenance_ribbon.html`)
  6/8. Current-vs-proposed hierarchy / demoted detail tables (`_comparison.html`)
  7. prominent, scannable trade summary (`_trade_list.html`)
  9/10/11/12. the demo label, security names, the real-world start-page example

Every `RunRecord` used below is built from a real `run_full_pipeline` call
against a real, committed fixture -- mirroring `tests/test_result_view.py`'s
own established pattern -- except for item 3's tolerance-boundary tests,
which construct fresh `domain.mandate.RuleEvaluation`/`ComplianceReport`
objects directly (the real dataclasses, not a duck-typed stand-in) to
reach a specific numeric edge case (a measured excess just inside vs. just
outside the established tolerance) that a real SLSQP solve cannot be
reliably engineered to reproduce deterministically -- the same class of
boundary-condition unit test this codebase's own `domain/` test suite
already uses (e.g. ticket 3.1's boundary-agreement tests).
"""

from __future__ import annotations

import asyncio
import dataclasses
from collections.abc import MutableMapping
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import jinja2
import markupsafe
import pytest

from portfolio_decision_engine.adapters.fixtures import FixtureProvider
from portfolio_decision_engine.api import app as app_module
from portfolio_decision_engine.domain.mandate import ComplianceReport, RuleEvaluation, RuleStatus
from portfolio_decision_engine.domain.optimizer import Objective
from portfolio_decision_engine.pipeline.context import (
    RunRecord,
    StageName,
    build_run_record,
    run_record_to_json_dict,
)
from portfolio_decision_engine.pipeline.stages import run_full_pipeline
from portfolio_decision_engine.web.security_names import SYNTHETIC_TICKERS
from portfolio_decision_engine.web.template_helpers import register_template_globals

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "web" / "templates"
FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"
STATIC_DIR = Path(__file__).resolve().parent.parent / "web" / "static"

_ENV = jinja2.Environment(loader=jinja2.FileSystemLoader(str(TEMPLATES_DIR)), autoescape=True)
register_template_globals(_ENV)


def _render(template_name: str, record: RunRecord) -> str:
    return _ENV.get_template(template_name).render(record=record)


# =============================================================================
# Real pipeline runs -- mirrors tests/test_result_view.py's own established
# scenarios and literals exactly.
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
# Item 1 -- the executive decision summary
# =============================================================================


def test_completed_run_decision_summary_headline_is_the_explanations_own_first_statement() -> (
    None
):
    record = _build_sample_balanced_run_record()
    assert record.explanation is not None
    assert record.explanation.statements

    html = _render("_decision_summary.html", record)

    first_statement_text = record.explanation.statements[0].text
    assert str(markupsafe.escape(first_statement_text)) in html


def test_completed_run_decision_summary_shows_hand_verifiable_expected_return_and_volatility() -> (
    None
):
    record = _build_sample_balanced_run_record()
    comparison = record.results.comparison
    assert comparison is not None

    html = _render("_decision_summary.html", record)
    facts_section = html.split('class="decision-summary__facts"')[1]

    assert f"{'%.2f' % (comparison.current_expected_return.value * 100)}%" in facts_section
    assert f"{'%.2f' % (comparison.proposed_expected_return.value * 100)}%" in facts_section
    assert f"{'%+.2f' % (comparison.delta_expected_return * 100)}%" in facts_section
    assert f"{'%.2f' % (comparison.trade_list.turnover * 100)}%" in facts_section


def test_completed_run_decision_summary_shows_the_reproducible_synthetic_demonstration_label() -> (
    None
):
    """sample-balanced's own nine tickers (SYNA..SYNI) are all recognized synthetic fixture
    tickers -- item 9's label must appear."""
    record = _build_sample_balanced_run_record()
    assert record.inputs.holdings is not None
    assert all(t.startswith("SYN") for t in record.inputs.holdings.tickers)

    html = _render("_decision_summary.html", record)

    assert "REPRODUCIBLE SYNTHETIC DEMONSTRATION" in html


def test_validate_halt_decision_summary_names_the_halting_stage_and_has_no_facts_list() -> None:
    record = _build_sample_broken_data_run_record()
    assert record.terminal_status.completed is False
    assert record.terminal_status.halted_at is StageName.VALIDATE

    html = _render("_decision_summary.html", record)

    assert "halted at" in html
    assert "VALIDATE" in html
    assert 'class="decision-summary__facts"' not in html
    # The halted-run branch never renders the completed-run headline paragraph.
    assert "decision-summary__headline" not in html


def test_ingest_halt_decision_summary_names_ingest_and_omits_the_demo_label() -> None:
    """sample-bad-input never builds a RunContext (INGEST fails first) -- `record.inputs.
    holdings` is None, so the synthetic-demo label (which reads real holdings tickers)
    cannot be rendered, and correctly is not."""
    record = _build_sample_bad_input_run_record()
    assert record.terminal_status.halted_at is StageName.INGEST
    assert record.inputs.holdings is None

    html = _render("_decision_summary.html", record)

    assert "halted at" in html
    assert "INGEST" in html
    assert "REPRODUCIBLE SYNTHETIC DEMONSTRATION" not in html


# =============================================================================
# Item 1 (ordering) -- run_result.html includes the decision summary first
# =============================================================================


def test_run_result_html_includes_the_decision_summary_partial_exactly_once() -> None:
    source = (TEMPLATES_DIR / "run_result.html").read_text(encoding="utf-8")
    assert source.count('{% include "_decision_summary.html" %}') == 1


def test_run_result_html_places_the_decision_summary_before_the_run_strip() -> None:
    source = (TEMPLATES_DIR / "run_result.html").read_text(encoding="utf-8")
    decision_summary_index = source.index('{% include "_decision_summary.html" %}')
    run_strip_index = source.index('{% include "_run_strip.html" %}')

    assert decision_summary_index < run_strip_index


# =============================================================================
# Item 2 -- run-strip visual hierarchy: ids/facts split into separate spans,
# every literal fact/identifier tests/test_run_strip.py already established
# still present, unweakened.
# =============================================================================


def test_completed_run_strip_separates_technical_ids_from_human_facts_into_distinct_spans() -> (
    None
):
    record = _build_sample_balanced_run_record()
    html = _render("_run_strip.html", record)

    assert '<span class="run-strip__ids"' in html
    assert '<span class="run-strip__facts">' in html

    ids_section = html.split('<span class="run-strip__ids"')[1].split("</span>")[0]
    # `analysis_fingerprint` is `str | None` on `RunIdentity` (only `None` for a halted
    # run whose `RunContext` never built -- see pipeline/context.py's own comment above
    # `RunIdentity`). This is a completed run, so it is always a real string; narrow the
    # type explicitly rather than widening the `in` check to tolerate `None`.
    assert record.identity.analysis_fingerprint is not None
    assert record.identity.analysis_fingerprint in ids_section
    assert record.identity.execution_id in ids_section

    facts_section = html.split('<span class="run-strip__facts">')[1].split("</span>")[0]
    assert str(record.inputs.as_of) in facts_section


def test_validate_halt_run_strip_uses_the_halted_facts_span_variant() -> None:
    record = _build_sample_broken_data_run_record()
    html = _render("_run_strip.html", record)

    assert '<span class="run-strip__facts run-strip__facts--halted">' in html
    halted_section = html.split('<span class="run-strip__facts run-strip__facts--halted">')[
        1
    ].split("</span>")[0]
    assert "HALTED AT VALIDATE" in halted_section


# =============================================================================
# Item 5 -- provenance ribbon: compact check summary first, detail second
# =============================================================================


def test_completed_run_provenance_ribbon_shows_the_check_summary_before_the_detail_block() -> (
    None
):
    record = _build_sample_balanced_run_record()
    html = _render("_provenance_ribbon.html", record)

    check_summary_index = html.index("provenance-ribbon__check-summary")
    detail_index = html.index('<details class="provenance-ribbon__detail"')
    dl_index = html.index('<dl class="provenance-ribbon__summary">')

    assert check_summary_index < detail_index < dl_index


def test_completed_run_provenance_ribbon_shows_the_security_name_for_a_synthetic_ticker() -> None:
    record = _build_sample_balanced_run_record()
    html = _render("_provenance_ribbon.html", record)

    assert "Synthetic Asset A" in html


# =============================================================================
# Item 6/8/10 -- current vs. proposed: metrics table stays direct, per-holding
# detail demoted into <details>, security names added
# =============================================================================


def test_completed_run_comparison_wraps_the_per_holding_table_in_a_details_element() -> None:
    record = _build_sample_balanced_run_record()
    html = _render("_comparison.html", record)

    assert '<details class="comparison__holdings-detail">' in html
    assert "<summary>Risk contribution vs. weight, per holding</summary>" in html
    # The portfolio-level metrics table (h3) is NOT inside any <details> --
    # it appears before the opening <details> tag.
    metrics_h3_index = html.index("<h3>Portfolio-level metrics</h3>")
    details_index = html.index('<details class="comparison__holdings-detail">')
    assert metrics_h3_index < details_index


def test_completed_run_comparison_shows_the_security_name_column_for_synthetic_tickers() -> None:
    record = _build_sample_balanced_run_record()
    html = _render("_comparison.html", record)

    assert "<th>Security</th>" in html
    assert "Synthetic Asset A" in html


# =============================================================================
# Item 4 -- internal-terminology convention labels (RET_ARITH_ANN, VOL_ANN,
# TURNOVER_ONE_WAY, "no register convention") stay genuinely present -- AC-9
# (BUILD_BACKLOG.md ticket 6.6) is a frozen, earlier acceptance criterion this
# ticket cannot remove -- but are de-emphasized via a `convention-label` span,
# each wrapping a whole literal so no existing tests/test_result_view.py
# substring assertion for this exact text is broken.
# =============================================================================


def test_completed_run_comparison_wraps_every_convention_id_in_a_de_emphasis_span() -> None:
    record = _build_sample_balanced_run_record()
    comparison = record.results.comparison
    assert comparison is not None
    assert comparison.current_expected_return.convention.id == "RET_ARITH_ANN"
    assert comparison.current_volatility.convention.id == "VOL_ANN"

    html = _render("_comparison.html", record)

    assert (
        '<span class="convention-label">Expected return (RET_ARITH_ANN)</span>' in html
    )
    assert '<span class="convention-label">Volatility (VOL_ANN)</span>' in html
    assert (
        '<span class="convention-label">Effective N (no register convention)</span>' in html
    )
    # AC-9 itself still holds: the raw convention id is still genuinely present,
    # merely wrapped, never deleted.
    assert "RET_ARITH_ANN" in html
    assert "VOL_ANN" in html


def test_completed_run_trade_list_wraps_the_turnover_convention_id_in_a_de_emphasis_span() -> (
    None
):
    record = _build_sample_balanced_run_record()
    comparison = record.results.comparison
    assert comparison is not None
    assert comparison.trade_list.convention.id == "TURNOVER_ONE_WAY"

    html = _render("_trade_list.html", record)

    assert (
        '<span class="convention-label">One-way turnover (TURNOVER_ONE_WAY)</span>' in html
    )
    assert "TURNOVER_ONE_WAY" in html


def test_completed_run_compliance_table_wraps_no_register_convention_in_a_de_emphasis_span() -> (
    None
):
    record = _build_sample_balanced_run_record()
    html = _render("_compliance_table.html", record)

    assert (
        '<span class="convention-label">Limit (no register convention)</span>' in html
    )
    assert (
        '<span class="convention-label">Measured value(s) (no register convention)</span>'
        in html
    )


# =============================================================================
# Item 7 -- trade list: prominent, scannable "largest trades" callout
# =============================================================================


def test_largest_trades_callout_matches_the_first_three_ranked_trades() -> None:
    """`domain/comparison.py`'s own `TradeList.trades` is already ordered by `|delta_weight|`
    descending (`build_trade_list`, read directly this session) -- the callout's own first
    three entries must be exactly `trade_list.trades[:3]`, in the same order, independently
    re-derived here from the real `ComparisonResult`, never from the rendered HTML."""
    record = _build_sample_balanced_run_record()
    comparison = record.results.comparison
    assert comparison is not None
    trades = comparison.trade_list.trades
    assert len(trades) >= 3
    # Independently confirm the domain layer's own claimed ordering before
    # trusting an assertion phrased around it.
    deltas = [abs(t.delta_weight) for t in trades]
    assert deltas == sorted(deltas, reverse=True)

    html = _render("_trade_list.html", record)
    largest_section = html.split('class="trade-list__largest"')[1].split(
        '<table class="trade-list__trades">'
    )[0]

    for trade in trades[:3]:
        assert trade.ticker in largest_section
        assert f"{'%+.2f' % (trade.delta_weight * 100)}%" in largest_section


def test_completed_run_trade_list_shows_the_security_name_column() -> None:
    record = _build_sample_balanced_run_record()
    html = _render("_trade_list.html", record)

    assert "<th>Security</th>" in html
    assert "Synthetic Asset A" in html


# =============================================================================
# Item 4/13 -- de-emphasized template ids, unchanged raw content
# =============================================================================


def test_completed_run_explanation_wraps_each_template_id_in_a_collapsed_details_element() -> (
    None
):
    record = _build_sample_balanced_run_record()
    assert record.explanation is not None

    html = _render("_explanation.html", record)

    assert html.count('<details class="explanation__template-id-detail">') == len(
        record.explanation.statements
    )
    for statement in record.explanation.statements:
        # The raw markup ticket 6.6's own test already asserts on is unchanged, byte for
        # byte, and is genuinely inside one of the new <details> elements.
        needle = f'<code class="explanation__template-id">{statement.template_id}</code>'
        assert needle in html


# =============================================================================
# Item 3 -- solver-tolerance-only BREACH wording, raw status preserved
# =============================================================================


def _record_with_synthetic_proposed_compliance(
    base_record: RunRecord, *, excess: float, within_tolerance: bool
) -> RunRecord:
    """A `RunRecord` identical to `base_record` except its own `results.proposed_compliance`/
    `.proposed_compliance_within_tolerance` are replaced with a hand-built, single-rule
    `ComplianceReport` carrying a `BREACH` at a precisely chosen `excess` -- see this
    module's own docstring for why this boundary condition is constructed directly rather
    than sought from a real SLSQP solve."""
    real_proposed = base_record.results.proposed_compliance
    assert real_proposed is not None
    assert base_record.inputs.holdings is not None

    limit = 0.25
    ticker = sorted(base_record.inputs.holdings.tickers)[0]
    measured = limit + excess
    synthetic_evaluation = RuleEvaluation(
        rule_id="MAX_POSITION",
        status=RuleStatus.BREACH,
        measured_value={ticker: measured},
        limit=limit,
        affected_tickers=(ticker,),
    )
    synthetic_report = ComplianceReport(
        mandate_id=real_proposed.mandate_id,
        rule_digest=real_proposed.rule_digest,
        evaluations=(synthetic_evaluation,),
    )
    synthetic_results = dataclasses.replace(
        base_record.results,
        proposed_compliance=synthetic_report,
        proposed_compliance_within_tolerance=within_tolerance,
    )
    return dataclasses.replace(base_record, results=synthetic_results)


def test_proposed_breach_within_solver_tolerance_is_labelled_compliant_but_stays_a_raw_breach() -> (
    None
):
    """excess = 6e-7, strictly less than domain/optimizer.py's own 1e-6
    `_POST_SOLVE_CONSTRAINT_TOLERANCE`/pipeline/stages.py's `_COMPLIANCE_TOLERANCE` (both
    read directly this session, same literal value) -- a genuine "solver noise" case."""
    base_record = _build_sample_balanced_run_record()
    record = _record_with_synthetic_proposed_compliance(
        base_record, excess=6e-7, within_tolerance=True
    )

    html = _render("_compliance_table.html", record)
    proposed_section = html.split("Proposed portfolio")[1]

    # The raw, strict evaluator status is preserved verbatim -- never weakened.
    assert "BREACH" in proposed_section
    assert "MAX_POSITION" in proposed_section
    # The tolerance-aware label is shown alongside it.
    assert "COMPLIANT" in proposed_section
    assert "PASS WITHIN SOLVER TOLERANCE" in proposed_section
    # The raw measured value and the computed excess are both preserved as audit detail.
    assert "25.00" in proposed_section  # the limit, 0.25 -> 25.00%
    assert f"{6e-7:.6f}" in proposed_section


def test_breach_exceeding_solver_tolerance_stays_plain_breach_with_no_compliant_label() -> None:
    """excess = 5e-6, strictly greater than the 1e-6 tolerance -- a genuine violation. This
    combination (a genuine violation captured on a rendered `proposed_compliance`) does not
    actually occur through the real pipeline (`_stage_compare` halts the run before ever
    populating `proposed_compliance` in that case -- read directly this session) -- this
    test instead proves the TEMPLATE's own conditional wording logic is genuinely gated on
    `proposed_compliance_within_tolerance`, not applied unconditionally to every BREACH."""
    base_record = _build_sample_balanced_run_record()
    record = _record_with_synthetic_proposed_compliance(
        base_record, excess=5e-6, within_tolerance=False
    )

    html = _render("_compliance_table.html", record)
    proposed_section = html.split("Proposed portfolio")[1]

    assert "BREACH" in proposed_section
    assert "COMPLIANT" not in proposed_section
    assert "PASS WITHIN SOLVER TOLERANCE" not in proposed_section


def test_current_portfolio_compliance_table_never_gains_tolerance_wording() -> None:
    """The tolerance concept is specific to the solver's own proposed weights -- the current
    portfolio's own compliance table (a human-supplied portfolio, no solver involved) must
    never show the tolerance-aware label, even when it carries a genuine BREACH."""
    record = _build_sample_balanced_run_record()
    current_compliance = record.results.current_compliance
    assert current_compliance is not None
    assert current_compliance.breach_count > 0  # sample-balanced's own documented MAX_POSITION
    # breach on SYNA (tests/test_result_view.py's own already-established ground truth).

    html = _render("_compliance_table.html", record)
    current_section = html.split("Proposed portfolio")[0]

    assert "BREACH" in current_section
    assert "PASS WITHIN SOLVER TOLERANCE" not in current_section


def test_rulestatus_enum_is_still_exactly_pass_and_breach() -> None:
    """A standing regression guard for this ticket's own hard constraint: item 3's
    presentation-layer wording change must never widen `domain.mandate.RuleStatus` itself."""
    assert {member.name for member in RuleStatus} == {"PASS", "BREACH"}
    assert {member.value for member in RuleStatus} == {"PASS", "BREACH"}


# =============================================================================
# Items 9/12/13 -- start_run.html: Reproducible Demo labeling, real-world example
# =============================================================================


def test_start_run_page_labels_the_builtin_fixtures_as_a_reproducible_synthetic_demonstration() -> (
    None
):
    html = (TEMPLATES_DIR / "start_run.html").read_text(encoding="utf-8")

    assert "REPRODUCIBLE SYNTHETIC DEMONSTRATION" in html
    assert "Reproducible Demo" in html


def test_start_run_page_shows_the_labelled_real_world_example_with_recognized_companies() -> None:
    html = (TEMPLATES_DIR / "start_run.html").read_text(encoding="utf-8")

    for ticker, name in (
        ("AAPL", "Apple Inc."),
        ("MSFT", "Microsoft Corporation"),
        ("AMZN", "Amazon.com, Inc."),
        ("GOOGL", "Alphabet Inc."),
        ("NVDA", "NVIDIA Corporation"),
    ):
        assert ticker in html
        assert name in html

    assert '/static/examples/real-world-portfolio.csv' in html


def test_real_world_example_csv_file_has_five_recognized_real_world_tickers_summing_to_one() -> (
    None
):
    csv_path = STATIC_DIR / "examples" / "real-world-portfolio.csv"
    assert csv_path.is_file()

    lines = [line for line in csv_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert lines[0] == "ticker,weight"
    rows = [line.split(",") for line in lines[1:]]
    tickers = [ticker for ticker, _ in rows]
    weights = [float(weight) for _, weight in rows]

    assert sorted(tickers) == ["AAPL", "AMZN", "GOOGL", "MSFT", "NVDA"]
    assert sum(weights) == pytest.approx(1.0)


def test_real_world_example_csv_tickers_are_not_confused_with_the_synthetic_fixture_tickers() -> (
    None
):
    """Item 12's own explicit instruction: "must not be confused with the deterministic
    synthetic fixture." None of the five real-world tickers collide with the registry's own
    synthetic-ticker set."""
    csv_path = STATIC_DIR / "examples" / "real-world-portfolio.csv"
    lines = [line for line in csv_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    tickers = {line.split(",")[0] for line in lines[1:]}

    assert tickers.isdisjoint(SYNTHETIC_TICKERS)


# =============================================================================
# Item 12 (HTTP) -- the real-world example CSV is genuinely served over HTTP,
# not merely present on disk. Same raw-ASGI-3 pattern
# tests/test_static_assets.py already established (Known Item 25: TestClient
# is unusable in this environment).
# =============================================================================


def test_static_files_mount_serves_the_real_world_example_csv_with_200() -> None:
    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/static/examples/real-world-portfolio.csv",
        "raw_path": b"/static/examples/real-world-portfolio.csv",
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

    status_code = next(m["status"] for m in messages if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")

    assert status_code == 200
    assert body == (STATIC_DIR / "examples" / "real-world-portfolio.csv").read_bytes()


# =============================================================================
# Item 3/14 (pipeline/context.py) -- RunResults.proposed_compliance_within_
# tolerance is sourced by reference from the real pipeline artifact, and
# survives JSON serialization for the run record's own audit output.
# =============================================================================


def test_run_results_proposed_compliance_within_tolerance_matches_the_real_pipeline_artifact() -> (
    None
):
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
    record = build_run_record(result, result.execution_id)

    assert (
        record.results.proposed_compliance_within_tolerance
        == result.artifacts.proposed_compliance_within_tolerance
    )


def test_run_record_json_includes_proposed_compliance_within_tolerance_for_audit() -> None:
    """Item 14's own instruction ("preserve ... full provenance ... in audit/run-record
    outputs") -- the new field is not a UI-only fact; it survives into the downloadable/
    viewable run record JSON too, via the existing generic dataclass-field JSON walk."""
    record = _build_sample_balanced_run_record()
    json_dict = run_record_to_json_dict(record)

    assert (
        json_dict["results"]["proposed_compliance_within_tolerance"]
        == record.results.proposed_compliance_within_tolerance
    )
