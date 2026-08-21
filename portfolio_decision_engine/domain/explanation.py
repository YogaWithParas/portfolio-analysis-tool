"""STAGE 8 EXPLAIN — a genuine, deterministic, first version of the explanation.

BUILD_BACKLOG.md ticket 4.3 — TECH_SPEC.md §4 STAGE 8 EXPLAIN. Per the
ticket brief's explicit scoping: "the full richness of ... STAGE 8
EXPLAIN's ... deterministic template engine [is its] own dedicated,
later backlog ticket (4.10 'Deterministic explanation engine' —
rule-ordered templates, byte-identical determinism) ... Your job here is
to build STAGE ... 8 as [a] genuine, correct, working first version
satisfying THIS ticket's own AC ... not to preemptively build 4.9/4.10's
own deeper acceptance criteria."

This module builds a small, FIXED, deterministic set of statement
templates — not a config-driven, priority-ordered rule engine (that is
ticket 4.10's own job). Every value a statement states is read directly
from an already-computed domain object (`PortfolioExpectedReturn`,
`ComplianceReport`, `ComparisonResult`, ...) — never re-derived or
independently recomputed — so "a statement's asserted value disagrees
with the stage output it cites" (one of STAGE 8's named FAILURE
CONDITIONS) is structurally prevented by construction, the same
discipline `domain/comparison.py`'s AC-7 proof and
`domain/analytics.py`'s `sharpe_ratio` (ticket 1.6) both already
establish for their own "cannot drift apart" guarantees.

`result_digest` computation and `RunRecord` finalisation (STAGE 8's own
remaining PROCESS/OUTPUT items) are explicitly out of this ticket's
scope (tickets 4.4c/4.5) — this module produces `Explanation` only.
"""

from __future__ import annotations

from dataclasses import dataclass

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
    "a run that finds nothing to say indicates upstream failure."
    """


@dataclass(frozen=True)
class Statement:
    """One ordered statement, tagged with the template that produced it.

    TECH_SPEC.md §4 STAGE 8 OUTPUT: "Explanation (ordered statements,
    each tagged with the template id and the values it used)." `values`
    carries exactly the numbers substituted into `text`, named — this
    ticket's own minimal reading of "the values it used"; the
    full priority/firing-order machinery is ticket 4.10's job (see this
    module's docstring).
    """

    template_id: str
    text: str
    values: dict[str, float | str | int]


@dataclass(frozen=True)
class Explanation:
    """The ordered statements this run produced. Never empty — see `build_explanation`."""

    statements: tuple[Statement, ...]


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

    Every value read directly from the already-computed objects passed
    in — see this module's docstring.
    """
    statements = [
        Statement(
            TEMPLATE_CURRENT_METRICS,
            (
                f"The current portfolio has an expected annual return of "
                f"{expected_return.value:.2%}, volatility of {volatility.value:.2%}, a Sharpe "
                f"ratio of {sharpe.value:.2f} (risk-free rate {sharpe.risk_free_rate:.2%}), "
                f"and an effective N of {concentration.effective_n:.2f}."
            ),
            {
                "expected_return": expected_return.value,
                "volatility": volatility.value,
                "sharpe": sharpe.value,
                "risk_free_rate": sharpe.risk_free_rate,
                "effective_n": concentration.effective_n,
            },
        )
    ]

    if compliance.is_compliant:
        statements.append(
            Statement(
                TEMPLATE_CURRENT_COMPLIANCE_CLEAN,
                f"The current portfolio is fully compliant with mandate {compliance.mandate_id!r}.",
                {"mandate_id": compliance.mandate_id},
            )
        )
    else:
        breached = sorted(
            evaluation.rule_id
            for evaluation in compliance.evaluations
            if evaluation.status is RuleStatus.BREACH
        )
        statements.append(
            Statement(
                TEMPLATE_CURRENT_COMPLIANCE_BREACH,
                (
                    f"The current portfolio breaches {compliance.breach_count} mandate rule(s) "
                    f"under {compliance.mandate_id!r}: {', '.join(breached)}."
                ),
                {"mandate_id": compliance.mandate_id, "breach_count": compliance.breach_count},
            )
        )

    if top_risk_ticker is not None and top_risk_share is not None:
        statements.append(
            Statement(
                TEMPLATE_TOP_RISK_CONTRIBUTOR,
                f"{top_risk_ticker} contributes {top_risk_share:.2%} of total portfolio risk.",
                {"ticker": top_risk_ticker, "risk_share": top_risk_share},
            )
        )

    return tuple(statements)


def build_proposed_portfolio_explanation(
    comparison: ComparisonResult,
    proposed_compliance: ComplianceReport,
    compliance_within_tolerance: bool = False,
) -> tuple[Statement, ...]:
    """The proposed-portfolio statements: metrics/deltas, trade summary, and compliance.

    Every value read directly from `comparison`/`proposed_compliance` —
    never re-derived.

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
    active_trades = tuple(
        trade for trade in comparison.trade_list.trades if trade.direction != "HOLD"
    )

    statements = [
        Statement(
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
        ),
        Statement(
            TEMPLATE_TRADE_SUMMARY,
            (
                f"{len(active_trades)} trade(s) are required, for a one-way turnover of "
                f"{comparison.trade_list.turnover:.2%}."
            ),
            {"trade_count": len(active_trades), "turnover": comparison.trade_list.turnover},
        ),
    ]

    if proposed_compliance.is_compliant:
        statements.append(
            Statement(
                TEMPLATE_PROPOSED_COMPLIANCE_CLEAN,
                (
                    f"The proposed portfolio is fully compliant with mandate "
                    f"{proposed_compliance.mandate_id!r}."
                ),
                {"mandate_id": proposed_compliance.mandate_id},
            )
        )
    elif compliance_within_tolerance:
        # STAGE 7 COMPARE already judged this an accepted result: every
        # breach `proposed_compliance` reports is solver floating-point
        # noise at an active mandate bound, not a genuine violation (see
        # this function's own docstring). Named per rule/ticker with its
        # own measured excess, directly from `proposed_compliance`'s own
        # already-reported numbers -- never re-derived -- so this
        # statement cannot itself drift from what STAGE 7 actually saw.
        excesses = sorted(
            (evaluation.rule_id, ticker, abs(evaluation.measured_value[ticker] - evaluation.limit))
            for evaluation in proposed_compliance.evaluations
            if evaluation.status is RuleStatus.BREACH
            for ticker in evaluation.affected_tickers
        )
        rule_ids = sorted({rule_id for rule_id, _, _ in excesses})
        max_excess = max(excess for _, _, excess in excesses)
        statements.append(
            Statement(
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
        )
    else:
        breached = sorted(
            evaluation.rule_id
            for evaluation in proposed_compliance.evaluations
            if evaluation.status is RuleStatus.BREACH
        )
        statements.append(
            Statement(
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
        )

    return tuple(statements)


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
