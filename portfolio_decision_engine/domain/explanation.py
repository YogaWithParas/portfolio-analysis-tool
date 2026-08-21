"""STAGE 8 EXPLAIN — the deterministic, rule-ordered template engine.

BUILD_BACKLOG.md ticket 4.10 — TECH_SPEC.md §4 STAGE 8 EXPLAIN. Ticket 4.3
built a genuine, correct, deterministic FIRST version of this stage: a
small, fixed set of statement templates, evaluated in a hardcoded
if/elif Python control-flow order, each value read directly from an
already-computed domain object. That module's own docstring named
exactly what it deliberately deferred: "not a config-driven,
priority-ordered rule engine (that is ticket 4.10's own job)".

This ticket does that job: it refactors the SAME templates (unchanged
template ids, unchanged rendered text, unchanged substituted values,
unchanged firing conditions, unchanged final statement order) into an
explicit `Rule` structure — each rule a `priority` (its fixed evaluation
order), a `template_id`, a `condition` (does this rule fire for the
given, already-computed inputs?) and a `render` (the `Statement` it
produces when it does). `evaluate_rules` evaluates a rule set in
ascending `priority` order and returns exactly the ordered tuple of
`Statement`s whose condition held — this is TECH_SPEC.md §4 STAGE 8's
own PROCESS bullet, "evaluate deterministic template rules in fixed
priority order", and its own LOGGED bullet, "template ids fired and
their order", made into a directly inspectable, directly testable
structure rather than something merely implicit in Python source order.

This is a strictly behaviour-preserving refactor of the MECHANISM only.
`build_current_portfolio_explanation` and `build_proposed_portfolio_
explanation` keep their original public signatures and continue to
return the identical statements, in the identical order, for identical
input, that ticket 4.3's if/elif version did — every test ticket 4.3
wrote against them (`tests/test_explanation.py`) is unmodified and still
passes unchanged.

Every rule's `render` function reads its values directly from the
already-computed domain objects carried on its input dataclass
(`CurrentPortfolioExplanationInputs` / `ProposedPortfolioExplanationInputs`)
— never re-derived, never independently recomputed, and never reaching
outside the inputs it was given — so "a fired template references a
value absent from the run" (one of STAGE 8's own named FAILURE
CONDITIONS) remains structurally prevented by construction, the same
discipline ticket 4.3 established. `evaluate_rules` additionally asserts
that a fired rule's rendered `Statement` is tagged with that same rule's
own `template_id`, catching a copy-paste/wiring mistake between a rule's
declared identity and what it actually renders.

`result_digest` computation, `RunRecord` finalisation (tickets 4.4c/4.5),
`AssumptionsAndLimitations` assembly from config (ticket 4.11), and the
`(A+)` mandate-cost sentence (out of MVP A) remain explicitly out of this
module's scope, unchanged from ticket 4.3.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Generic, TypeVar

from portfolio_decision_engine.domain.analytics import (
    ConcentrationMetrics,
    PortfolioExpectedReturn,
    PortfolioSharpeRatio,
    PortfolioVolatility,
)
from portfolio_decision_engine.domain.comparison import ComparisonResult
from portfolio_decision_engine.domain.mandate import ComplianceReport, RuleStatus

TEMPLATE_CURRENT_METRICS = "current_portfolio_metrics"
TEMPLATE_CURRENT_COMPLIANCE_CLEAN = "current_portfolio_compliant"
TEMPLATE_CURRENT_COMPLIANCE_BREACH = "current_portfolio_breach"
TEMPLATE_TOP_RISK_CONTRIBUTOR = "top_risk_contributor"
TEMPLATE_PROPOSED_METRICS = "proposed_portfolio_metrics"
TEMPLATE_TRADE_SUMMARY = "trade_summary"
TEMPLATE_PROPOSED_COMPLIANCE_CLEAN = "proposed_portfolio_compliant"
TEMPLATE_PROPOSED_COMPLIANCE_BREACH = "proposed_portfolio_breach"
TEMPLATE_PROPOSED_COMPLIANCE_WITHIN_TOLERANCE = "proposed_portfolio_compliant_within_tolerance"


class ExplanationInputError(ValueError):
    """STAGE 8 FAILURE CONDITION: "a fired template references a value absent from the run".

    Also raised for "zero statements produced" — TECH_SPEC.md §4 STAGE 8:
    "a run that finds nothing to say indicates upstream failure." Also
    raised by `evaluate_rules` if a fired rule's rendered `Statement`
    disagrees with that rule's own declared `template_id` — an internal
    wiring bug, not a legitimate run outcome.
    """


@dataclass(frozen=True)
class Statement:
    """One ordered statement, tagged with the template that produced it.

    TECH_SPEC.md §4 STAGE 8 OUTPUT: "Explanation (ordered statements,
    each tagged with the template id and the values it used)." `values`
    carries exactly the numbers substituted into `text`, named.
    """

    template_id: str
    text: str
    values: dict[str, float | str | int]


@dataclass(frozen=True)
class Explanation:
    """The ordered statements this run produced. Never empty — see `build_explanation`."""

    statements: tuple[Statement, ...]


# =============================================================================
# The rule engine mechanism — TECH_SPEC.md §4 STAGE 8 PROCESS: "Evaluate
# deterministic template rules in fixed priority order".
# =============================================================================

_InputsT = TypeVar("_InputsT")


@dataclass(frozen=True)
class Rule(Generic[_InputsT]):
    """One deterministic template rule.

    `priority`: this rule's fixed evaluation order — lower fires first.
    Priorities need not be contiguous (gaps are left deliberately, so a
    new rule can be inserted between two existing ones without
    renumbering them); ties are broken by each rule's position in the
    rule tuple it was declared in (`evaluate_rules` uses a stable sort).

    `template_id`: this rule's identity — must match the `template_id`
    the rendered `Statement` itself carries (`evaluate_rules` checks
    this).

    `condition`: given the already-computed inputs for this section,
    does this rule fire? Must not mutate or re-derive anything.

    `render`: given the same inputs, produce this rule's `Statement`.
    Must read every substituted value directly from `inputs` — never
    re-derive or independently recompute a value already computed by an
    earlier stage. This is what keeps "a fired template references a
    value absent from the run" structurally impossible: there is no
    mechanism here by which a rule could reach for a value nobody
    computed.
    """

    priority: int
    template_id: str
    condition: Callable[[_InputsT], bool]
    render: Callable[[_InputsT], Statement]


def evaluate_rules(rules: Sequence[Rule[_InputsT]], inputs: _InputsT) -> tuple[Statement, ...]:
    """Evaluate `rules` in ascending `priority` order; return the ordered `Statement`s of
    every rule whose `condition(inputs)` held.

    This is TECH_SPEC.md §4 STAGE 8's own PROCESS bullet made literal and
    testable: "template ids fired and their order" (STAGE 8's own LOGGED
    bullet) is exactly `tuple(s.template_id for s in result)`, and that
    order is driven by `priority`, not by `rules`' declaration order --
    a rule tuple built out of priority order still fires in priority
    order (see `tests/test_explanation_rule_engine.py`'s
    `test_evaluate_rules_fires_in_ascending_priority_order_not_declaration_order`).
    """
    ordered = sorted(rules, key=lambda rule: rule.priority)
    statements: list[Statement] = []
    for rule in ordered:
        if not rule.condition(inputs):
            continue
        statement = rule.render(inputs)
        if statement.template_id != rule.template_id:
            raise ExplanationInputError(
                f"rule declared template_id {rule.template_id!r} but its render "
                f"produced a Statement tagged {statement.template_id!r} -- STAGE 8's "
                "own tagging contract requires these to agree"
            )
        statements.append(statement)
    return tuple(statements)


# =============================================================================
# Current-portfolio rules
# =============================================================================


@dataclass(frozen=True)
class CurrentPortfolioExplanationInputs:
    """Every already-computed value the current-portfolio rules may read from. Nothing here
    is re-derived by any rule below -- each value is exactly what the caller (ultimately
    `pipeline/stages.py`'s `_stage_explain`) already computed in an earlier stage."""

    expected_return: PortfolioExpectedReturn
    volatility: PortfolioVolatility
    sharpe: PortfolioSharpeRatio
    concentration: ConcentrationMetrics
    compliance: ComplianceReport
    top_risk_ticker: str | None
    top_risk_share: float | None


def _render_current_metrics(inputs: CurrentPortfolioExplanationInputs) -> Statement:
    return Statement(
        TEMPLATE_CURRENT_METRICS,
        (
            f"The current portfolio has an expected annual return of "
            f"{inputs.expected_return.value:.2%}, volatility of {inputs.volatility.value:.2%}, "
            f"a Sharpe ratio of {inputs.sharpe.value:.2f} "
            f"(risk-free rate {inputs.sharpe.risk_free_rate:.2%}), "
            f"and an effective N of {inputs.concentration.effective_n:.2f}."
        ),
        {
            "expected_return": inputs.expected_return.value,
            "volatility": inputs.volatility.value,
            "sharpe": inputs.sharpe.value,
            "risk_free_rate": inputs.sharpe.risk_free_rate,
            "effective_n": inputs.concentration.effective_n,
        },
    )


def _current_compliance_clean_condition(inputs: CurrentPortfolioExplanationInputs) -> bool:
    return inputs.compliance.is_compliant


def _render_current_compliance_clean(inputs: CurrentPortfolioExplanationInputs) -> Statement:
    return Statement(
        TEMPLATE_CURRENT_COMPLIANCE_CLEAN,
        f"The current portfolio is fully compliant with mandate {inputs.compliance.mandate_id!r}.",
        {"mandate_id": inputs.compliance.mandate_id},
    )


def _current_compliance_breach_condition(inputs: CurrentPortfolioExplanationInputs) -> bool:
    return not inputs.compliance.is_compliant


def _render_current_compliance_breach(inputs: CurrentPortfolioExplanationInputs) -> Statement:
    breached = sorted(
        evaluation.rule_id
        for evaluation in inputs.compliance.evaluations
        if evaluation.status is RuleStatus.BREACH
    )
    return Statement(
        TEMPLATE_CURRENT_COMPLIANCE_BREACH,
        (
            f"The current portfolio breaches {inputs.compliance.breach_count} mandate rule(s) "
            f"under {inputs.compliance.mandate_id!r}: {', '.join(breached)}."
        ),
        {
            "mandate_id": inputs.compliance.mandate_id,
            "breach_count": inputs.compliance.breach_count,
        },
    )


def _top_risk_condition(inputs: CurrentPortfolioExplanationInputs) -> bool:
    return inputs.top_risk_ticker is not None and inputs.top_risk_share is not None


def _render_top_risk(inputs: CurrentPortfolioExplanationInputs) -> Statement:
    assert inputs.top_risk_ticker is not None
    assert inputs.top_risk_share is not None
    return Statement(
        TEMPLATE_TOP_RISK_CONTRIBUTOR,
        (
            f"{inputs.top_risk_ticker} contributes {inputs.top_risk_share:.2%} of total "
            "portfolio risk."
        ),
        {"ticker": inputs.top_risk_ticker, "risk_share": inputs.top_risk_share},
    )


# Fixed priority order -- TECH_SPEC.md §4 STAGE 8 PROCESS. Gaps between
# values are deliberate (see `Rule`'s own docstring).
CURRENT_PORTFOLIO_RULES: tuple[Rule[CurrentPortfolioExplanationInputs], ...] = (
    Rule(10, TEMPLATE_CURRENT_METRICS, lambda inputs: True, _render_current_metrics),
    Rule(
        20,
        TEMPLATE_CURRENT_COMPLIANCE_CLEAN,
        _current_compliance_clean_condition,
        _render_current_compliance_clean,
    ),
    Rule(
        21,
        TEMPLATE_CURRENT_COMPLIANCE_BREACH,
        _current_compliance_breach_condition,
        _render_current_compliance_breach,
    ),
    Rule(30, TEMPLATE_TOP_RISK_CONTRIBUTOR, _top_risk_condition, _render_top_risk),
)


def build_current_portfolio_explanation(
    expected_return: PortfolioExpectedReturn,
    volatility: PortfolioVolatility,
    sharpe: PortfolioSharpeRatio,
    concentration: ConcentrationMetrics,
    compliance: ComplianceReport,
    top_risk_ticker: str | None,
    top_risk_share: float | None,
) -> tuple[Statement, ...]:
    """The current-portfolio statements: metrics, compliance, and (if given) top risk contributor.

    Evaluates `CURRENT_PORTFOLIO_RULES` in fixed priority order via
    `evaluate_rules`. Every value read directly from the already-computed
    objects passed in — see this module's docstring.
    """
    inputs = CurrentPortfolioExplanationInputs(
        expected_return=expected_return,
        volatility=volatility,
        sharpe=sharpe,
        concentration=concentration,
        compliance=compliance,
        top_risk_ticker=top_risk_ticker,
        top_risk_share=top_risk_share,
    )
    return evaluate_rules(CURRENT_PORTFOLIO_RULES, inputs)


# =============================================================================
# Proposed-portfolio rules
# =============================================================================


@dataclass(frozen=True)
class ProposedPortfolioExplanationInputs:
    """Every already-computed value the proposed-portfolio rules may read from.

    `compliance_within_tolerance`: STAGE 7 COMPARE's own tolerance-aware
    judgment (`pipeline/stages.py`'s `_COMPLIANCE_TOLERANCE`;
    `RunArtifacts.proposed_compliance_within_tolerance`) about
    `proposed_compliance` — never independently recomputed here, only
    consumed as given, per this module's own "never re-derive" discipline.
    `proposed_compliance` itself is never mutated to reflect it — the
    raw, exact, zero-tolerance `evaluate_mandate` output stays honest.
    Consulted only when `proposed_compliance.is_compliant` is `False`:
    `True` selects a qualified "compliant within solver tolerance"
    statement instead of the unqualified breach one, so this module can
    never render a statement that contradicts STAGE 7's own accepted
    verdict for the same run. Defaults to `False` — the original,
    tolerance-unaware "compliant vs genuine breach" behaviour — for
    callers with no STAGE 7 judgment to pass (e.g. this module's own
    direct tests).
    """

    comparison: ComparisonResult
    proposed_compliance: ComplianceReport
    compliance_within_tolerance: bool = False


def _render_proposed_metrics(inputs: ProposedPortfolioExplanationInputs) -> Statement:
    comparison = inputs.comparison
    return Statement(
        TEMPLATE_PROPOSED_METRICS,
        (
            f"The proposed portfolio has an expected annual return of "
            f"{comparison.proposed_expected_return.value:.2%} "
            f"({comparison.delta_expected_return:+.2%}), volatility of "
            f"{comparison.proposed_volatility.value:.2%} "
            f"({comparison.delta_volatility:+.2%}), and a Sharpe ratio of "
            f"{comparison.proposed_sharpe.value:.2f} ({comparison.delta_sharpe:+.2f})."
        ),
        {
            "proposed_expected_return": comparison.proposed_expected_return.value,
            "delta_expected_return": comparison.delta_expected_return,
            "proposed_volatility": comparison.proposed_volatility.value,
            "delta_volatility": comparison.delta_volatility,
            "proposed_sharpe": comparison.proposed_sharpe.value,
            "delta_sharpe": comparison.delta_sharpe,
        },
    )


def _render_trade_summary(inputs: ProposedPortfolioExplanationInputs) -> Statement:
    comparison = inputs.comparison
    active_trades = tuple(
        trade for trade in comparison.trade_list.trades if trade.direction != "HOLD"
    )
    return Statement(
        TEMPLATE_TRADE_SUMMARY,
        (
            f"{len(active_trades)} trade(s) are required, for a one-way turnover of "
            f"{comparison.trade_list.turnover:.2%}."
        ),
        {"trade_count": len(active_trades), "turnover": comparison.trade_list.turnover},
    )


def _proposed_compliance_clean_condition(inputs: ProposedPortfolioExplanationInputs) -> bool:
    return inputs.proposed_compliance.is_compliant


def _render_proposed_compliance_clean(inputs: ProposedPortfolioExplanationInputs) -> Statement:
    return Statement(
        TEMPLATE_PROPOSED_COMPLIANCE_CLEAN,
        (
            f"The proposed portfolio is fully compliant with mandate "
            f"{inputs.proposed_compliance.mandate_id!r}."
        ),
        {"mandate_id": inputs.proposed_compliance.mandate_id},
    )


def _proposed_compliance_within_tolerance_condition(
    inputs: ProposedPortfolioExplanationInputs,
) -> bool:
    return not inputs.proposed_compliance.is_compliant and inputs.compliance_within_tolerance


def _render_proposed_compliance_within_tolerance(
    inputs: ProposedPortfolioExplanationInputs,
) -> Statement:
    # STAGE 7 COMPARE already judged this an accepted result: every
    # breach `proposed_compliance` reports is solver floating-point
    # noise at an active mandate bound, not a genuine violation (see
    # `ProposedPortfolioExplanationInputs`'s own docstring). Named per
    # rule/ticker with its own measured excess, directly from
    # `proposed_compliance`'s own already-reported numbers -- never
    # re-derived -- so this statement cannot itself drift from what
    # STAGE 7 actually saw.
    proposed_compliance = inputs.proposed_compliance
    excesses = sorted(
        (evaluation.rule_id, ticker, abs(evaluation.measured_value[ticker] - evaluation.limit))
        for evaluation in proposed_compliance.evaluations
        if evaluation.status is RuleStatus.BREACH
        for ticker in evaluation.affected_tickers
    )
    rule_ids = sorted({rule_id for rule_id, _, _ in excesses})
    max_excess = max(excess for _, _, excess in excesses)
    return Statement(
        TEMPLATE_PROPOSED_COMPLIANCE_WITHIN_TOLERANCE,
        (
            f"The proposed portfolio is compliant with mandate "
            f"{proposed_compliance.mandate_id!r} within solver tolerance: "
            f"{', '.join(rule_ids)} measured at most {max_excess!r} beyond its "
            "bound, consistent with solver floating-point precision at an "
            "active constraint, not a genuine violation."
        ),
        {
            "mandate_id": proposed_compliance.mandate_id,
            "breach_count": proposed_compliance.breach_count,
            "max_excess": max_excess,
        },
    )


def _proposed_compliance_breach_condition(inputs: ProposedPortfolioExplanationInputs) -> bool:
    return not inputs.proposed_compliance.is_compliant and not inputs.compliance_within_tolerance


def _render_proposed_compliance_breach(inputs: ProposedPortfolioExplanationInputs) -> Statement:
    proposed_compliance = inputs.proposed_compliance
    breached = sorted(
        evaluation.rule_id
        for evaluation in proposed_compliance.evaluations
        if evaluation.status is RuleStatus.BREACH
    )
    return Statement(
        TEMPLATE_PROPOSED_COMPLIANCE_BREACH,
        (
            f"The proposed portfolio breaches {proposed_compliance.breach_count} "
            f"mandate rule(s): {', '.join(breached)}."
        ),
        {
            "mandate_id": proposed_compliance.mandate_id,
            "breach_count": proposed_compliance.breach_count,
        },
    )


# Fixed priority order -- TECH_SPEC.md §4 STAGE 8 PROCESS. The three
# compliance rules (30/31/32) are mutually exclusive by construction (see
# each `condition`) -- at most one of them ever fires for a given run.
PROPOSED_PORTFOLIO_RULES: tuple[Rule[ProposedPortfolioExplanationInputs], ...] = (
    Rule(10, TEMPLATE_PROPOSED_METRICS, lambda inputs: True, _render_proposed_metrics),
    Rule(20, TEMPLATE_TRADE_SUMMARY, lambda inputs: True, _render_trade_summary),
    Rule(
        30,
        TEMPLATE_PROPOSED_COMPLIANCE_CLEAN,
        _proposed_compliance_clean_condition,
        _render_proposed_compliance_clean,
    ),
    Rule(
        31,
        TEMPLATE_PROPOSED_COMPLIANCE_WITHIN_TOLERANCE,
        _proposed_compliance_within_tolerance_condition,
        _render_proposed_compliance_within_tolerance,
    ),
    Rule(
        32,
        TEMPLATE_PROPOSED_COMPLIANCE_BREACH,
        _proposed_compliance_breach_condition,
        _render_proposed_compliance_breach,
    ),
)


def build_proposed_portfolio_explanation(
    comparison: ComparisonResult,
    proposed_compliance: ComplianceReport,
    compliance_within_tolerance: bool = False,
) -> tuple[Statement, ...]:
    """The proposed-portfolio statements: metrics/deltas, trade summary, and compliance.

    Evaluates `PROPOSED_PORTFOLIO_RULES` in fixed priority order via
    `evaluate_rules`. Every value read directly from
    `comparison`/`proposed_compliance` — never re-derived. See
    `ProposedPortfolioExplanationInputs`'s own docstring for
    `compliance_within_tolerance`.
    """
    inputs = ProposedPortfolioExplanationInputs(
        comparison=comparison,
        proposed_compliance=proposed_compliance,
        compliance_within_tolerance=compliance_within_tolerance,
    )
    return evaluate_rules(PROPOSED_PORTFOLIO_RULES, inputs)


def build_explanation(
    current_portfolio_statements: tuple[Statement, ...],
    proposed_portfolio_statements: tuple[Statement, ...] = (),
) -> Explanation:
    """Assemble the final, ordered `Explanation`.

    Raises `ExplanationInputError` if the combined statement tuple is
    empty — TECH_SPEC.md §4 STAGE 8 FAILURE CONDITION: "zero statements
    produced (a run that finds nothing to say indicates upstream
    failure)."
    """
    statements = current_portfolio_statements + proposed_portfolio_statements
    if not statements:
        raise ExplanationInputError(
            "build_explanation produced zero statements -- indicates upstream failure "
            "(TECH_SPEC.md §4 STAGE 8 FAILURE CONDITION)"
        )
    return Explanation(statements=statements)
