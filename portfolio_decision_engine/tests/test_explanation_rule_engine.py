"""Tests for BUILD_BACKLOG.md ticket 4.10 -- the deterministic, rule-ordered
explanation engine (`domain/explanation.py`'s `Rule`/`evaluate_rules`, and the
`CURRENT_PORTFOLIO_RULES`/`PROPOSED_PORTFOLIO_RULES` fixed priority orderings
built from it).

Acceptance criterion (verbatim): "Same run -> identical statements, byte for
byte."

TECH_SPEC.md §4 STAGE 8, PROCESS (relevant clause): "Evaluate deterministic
template rules in fixed priority order; emit an ordered list of statements."
LOGGED: "Template ids fired and their order ... values substituted per
statement." FAILURE CONDITION: "a fired template references a value absent
from the run."

This module is split into two parts:

1. Mechanism-level tests against the generic `Rule`/`evaluate_rules`
   machinery itself, using small synthetic rule sets -- these are the
   tests this ticket's own brief calls for directly: (i) firing order is
   driven by `priority`, not by a rule tuple's declaration order (a test
   that would catch a real "evaluated out of sequence" bug), (ii) a rule
   whose condition does not hold genuinely does not fire, (iii) a fired
   rule's `render` disagreeing with its own declared `template_id` is a
   detected error, not a silently accepted mismatch.

2. A standing, real, non-vacuous byte-for-byte determinism proof: two
   SEPARATE, INDEPENDENT `run_full_pipeline` calls against the real,
   committed `sample-balanced` fixture panel (mirroring
   `tests/test_golden_determinism.py`'s ticket-4.6 "two independent
   calls, never one reused" discipline and `tests/test_stages.py`'s own
   flagship happy-path fixture scenario), asserting every rendered
   `Statement`'s `template_id`, `text` and `values` agree, in the same
   order, between the two runs.

`domain/explanation.py`'s own `CURRENT_PORTFOLIO_RULES`/
`PROPOSED_PORTFOLIO_RULES` and the `build_current_portfolio_explanation`/
`build_proposed_portfolio_explanation` functions built from them are
already exercised by `tests/test_explanation.py` (ticket 4.3, unmodified
by this ticket) -- this module does not re-test their individual
template/condition/rendering behaviour, only the rule-ORDERING mechanism
itself and the end-to-end determinism claim.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import pytest

from portfolio_decision_engine.adapters.fixtures import FixtureProvider
from portfolio_decision_engine.domain.explanation import (
    CURRENT_PORTFOLIO_RULES,
    PROPOSED_PORTFOLIO_RULES,
    ExplanationInputError,
    Rule,
    Statement,
    evaluate_rules,
)
from portfolio_decision_engine.domain.optimizer import Objective
from portfolio_decision_engine.pipeline.stages import FullRunResult, run_full_pipeline

# =============================================================================
# Part 1 -- the generic Rule/evaluate_rules mechanism, synthetic rule sets
# =============================================================================


@dataclass(frozen=True)
class _DummyInputs:
    """A minimal stand-in for `CurrentPortfolioExplanationInputs`/`ProposedPortfolio
    ExplanationInputs` -- the mechanism tests below do not need a real domain object,
    only something `Rule.condition`/`Rule.render` can be called with."""

    flag: bool = True


def test_evaluate_rules_fires_in_ascending_priority_order_not_declaration_order() -> None:
    """A rule TUPLE declared out of priority order (c, then a, then b) still fires in
    ascending-priority order (a, b, c) -- proves firing order is driven by each rule's
    own `priority`, not by its position in the tuple. A version of `evaluate_rules`
    that iterated `rules` as given (never sorting) would produce ["c", "a", "b"] here
    and fail this test."""
    fired_order: list[str] = []

    def _make_render(name: str):
        def _render(inputs: _DummyInputs) -> Statement:
            fired_order.append(name)
            return Statement(name, f"statement {name}", {})

        return _render

    rules = (
        Rule(30, "c", lambda inputs: True, _make_render("c")),
        Rule(10, "a", lambda inputs: True, _make_render("a")),
        Rule(20, "b", lambda inputs: True, _make_render("b")),
    )

    result = evaluate_rules(rules, _DummyInputs())

    assert [statement.template_id for statement in result] == ["a", "b", "c"]
    assert fired_order == ["a", "b", "c"]


def test_a_rule_whose_condition_does_not_hold_genuinely_does_not_fire() -> None:
    """The middle rule's condition is `False` -- its `template_id` must be entirely
    absent from the result, not merely reordered or empty-rendered."""

    def _render_a(inputs: _DummyInputs) -> Statement:
        return Statement("a", "statement a", {})

    def _render_b(inputs: _DummyInputs) -> Statement:
        return Statement("b", "statement b", {})

    def _render_c(inputs: _DummyInputs) -> Statement:
        return Statement("c", "statement c", {})

    rules = (
        Rule(10, "a", lambda inputs: True, _render_a),
        Rule(20, "b", lambda inputs: False, _render_b),
        Rule(30, "c", lambda inputs: True, _render_c),
    )

    result = evaluate_rules(rules, _DummyInputs())

    template_ids = [statement.template_id for statement in result]
    assert template_ids == ["a", "c"]
    assert "b" not in template_ids


def test_evaluate_rules_with_no_firing_condition_produces_no_statements() -> None:
    rules: tuple[Rule[_DummyInputs], ...] = (
        Rule(10, "a", lambda inputs: False, lambda inputs: Statement("a", "a", {})),
    )

    result = evaluate_rules(rules, _DummyInputs())

    assert result == ()


def test_evaluate_rules_raises_when_a_fired_rules_render_disagrees_with_its_own_declared_id() -> (
    None
):
    """STAGE 8's own tagging contract ("each tagged with the template id ... it used")
    requires a fired rule's rendered `Statement.template_id` to match that rule's own
    declared `template_id`. A rule whose `render` returns a different tag is an
    internal wiring bug, and `evaluate_rules` must raise `ExplanationInputError`, not
    silently accept the mismatch."""

    def _render_wrong_id(inputs: _DummyInputs) -> Statement:
        return Statement("wrong_id", "some text", {})

    rules = (Rule(10, "declared_id", lambda inputs: True, _render_wrong_id),)

    with pytest.raises(ExplanationInputError):
        evaluate_rules(rules, _DummyInputs())


# =============================================================================
# Part 1b -- the real, production CURRENT_PORTFOLIO_RULES/PROPOSED_PORTFOLIO_RULES
# fixed priority orderings are themselves well-formed (no accidental duplicate or
# out-of-order priority that would make "fixed priority order" ambiguous)
# =============================================================================


def test_current_portfolio_rules_priorities_are_strictly_increasing_in_declaration_order() -> None:
    priorities = [rule.priority for rule in CURRENT_PORTFOLIO_RULES]
    assert priorities == sorted(priorities)
    assert len(set(priorities)) == len(priorities), "no two rules may share a priority"


def test_proposed_portfolio_rules_priorities_are_strictly_increasing_in_declaration_order() -> (
    None
):
    priorities = [rule.priority for rule in PROPOSED_PORTFOLIO_RULES]
    assert priorities == sorted(priorities)
    assert len(set(priorities)) == len(priorities), "no two rules may share a priority"


# =============================================================================
# Part 2 -- the standing byte-for-byte determinism proof, real pipeline
# =============================================================================

_TICKERS = ("SYNA", "SYNB", "SYNC", "SYND", "SYNE", "SYNF", "SYNG", "SYNH", "SYNI")


def _csv_text() -> str:
    """SYNA overweight at 30% -- mirrors `tests/test_stages.py`'s own flagship
    `test_run_full_pipeline_end_to_end_happy_path_against_the_real_fixture_panel`
    scenario exactly, so this determinism proof exercises a rich explanation (a
    genuine current-portfolio MAX_POSITION breach statement, a trade summary, and a
    within-solver-tolerance proposed-compliance statement), not merely the minimal
    single-statement case."""
    rows = [f"{_TICKERS[0]},0.30"] + [f"{ticker},0.0875" for ticker in _TICKERS[1:]]
    return "ticker,weight\n" + "\n".join(rows) + "\n"


def _run_once() -> FullRunResult:
    """One real, complete, independent eight-stage run against `FixtureProvider`'s
    committed `sample-balanced` panel. A fresh `FixtureProvider()` instance is
    constructed per call so neither run can leak provider-side state into the other."""
    run = run_full_pipeline(
        csv_text=_csv_text(),
        mandate_id="balanced-mandate-v1",
        as_of=date(2022, 12, 30),
        lookback=timedelta(days=365 * 3),
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=FixtureProvider(),
        risk_free_rate=0.02,
        objective=Objective.MAX_SHARPE,
    )
    assert run.context is not None, "the fixture run unexpectedly halted at INGEST"
    assert run.outcome.halted is False, "the fixture run unexpectedly halted"
    assert run.artifacts.explanation is not None
    return run


def test_two_independent_runs_of_same_input_produce_byte_identical_explanation_statements() -> (
    None
):
    """Ticket 4.10's own AC, verbatim: "Same run -> identical statements, byte for
    byte."

    Two SEPARATE, INDEPENDENT `run_full_pipeline` calls -- never one result reused
    for both sides of the comparison, per `tests/test_golden_determinism.py`'s own
    established discipline -- against the identical, committed `sample-balanced`
    fixture panel and identical semantic input (same CSV text, mandate id, as_of,
    lookback, config_version, code_version, seed, risk_free_rate, objective).

    Every statement's `template_id`, `text` (an exact string comparison -- a
    difference anywhere in a rendered sentence, e.g. a single digit of a formatted
    percentage or a different rounding, fails this test) and `values` dict must
    agree, in the same order, between the two runs, or this test fails.
    """
    run_a = _run_once()
    run_b = _run_once()
    assert run_a.artifacts.explanation is not None
    assert run_b.artifacts.explanation is not None

    statements_a = run_a.artifacts.explanation.statements
    statements_b = run_b.artifacts.explanation.statements

    # A real, rich explanation -- not the degenerate one-statement case --
    # so this proof is genuinely exercising multiple template ids/rule
    # branches, not merely the trivial always-fires metrics statement.
    assert len(statements_a) >= 5

    assert len(statements_a) == len(statements_b)
    for statement_a, statement_b in zip(statements_a, statements_b, strict=True):
        assert statement_a.template_id == statement_b.template_id
        assert statement_a.text == statement_b.text
        assert statement_a.values == statement_b.values

    # The stronger, single claim over the whole ordered tuple: `Statement` is a
    # frozen dataclass with a synthesised, content-based `__eq__`, so this is a
    # genuine recursive equality check, not identity comparison -- and it is
    # deliberately made in addition to, not instead of, the per-statement loop
    # above (which pinpoints exactly which field would differ, if any did).
    assert statements_a == statements_b
    assert statements_a is not statements_b


def test_two_independent_runs_produce_the_same_fired_template_id_sequence() -> None:
    """The STAGE 8 LOGGED bullet's own claim, isolated: "template ids fired and their
    order" is itself deterministic across two independent runs of the same semantic
    input -- independently of the fuller per-statement text/values check above."""
    run_a = _run_once()
    run_b = _run_once()
    assert run_a.artifacts.explanation is not None
    assert run_b.artifacts.explanation is not None

    template_ids_a = tuple(s.template_id for s in run_a.artifacts.explanation.statements)
    template_ids_b = tuple(s.template_id for s in run_b.artifacts.explanation.statements)

    assert template_ids_a == template_ids_b

    # Pins the concrete, intended production ordering itself -- not merely that
    # the two runs agree with each other (which "priorities sorted ascending,
    # whatever they currently are" would already guarantee) but that the fired
    # sequence is the one this scenario is actually supposed to produce: the
    # always-firing current-portfolio metrics statement, then the MAX_POSITION
    # breach this fixture is built to trigger, then the top risk contributor,
    # then the proposed-portfolio metrics, the trade summary, and finally the
    # within-solver-tolerance compliance statement. A priority edit that
    # silently reordered `CURRENT_PORTFOLIO_RULES`/`PROPOSED_PORTFOLIO_RULES`
    # (e.g. swapping two priorities) would still leave `template_ids_a ==
    # template_ids_b` true but would fail this exact-tuple assertion.
    assert template_ids_a == (
        "current_portfolio_metrics",
        "current_portfolio_breach",
        "top_risk_contributor",
        "proposed_portfolio_metrics",
        "trade_summary",
        "proposed_portfolio_compliant_within_tolerance",
    )
