"""Tests for BUILD_BACKLOG.md ticket 3.1 — `MandateRule`/`MandateSpec`.

Acceptance criterion (verbatim): "A single rule definition produces both
a compliance evaluation and an optimizer constraint."

TECH_SPEC.md §3.3: "The same objects are consumed by two stages ...
One definition. A compliance report and an optimization constraint set
that cannot drift apart, because there is nothing to keep in sync."

The most important test in this file is the pair of
`test_*_bound_and_evaluation_agree_at_the_exact_boundary` tests below —
they demonstrate the structural non-drift property directly, not merely
that `.evaluate(...)` and `.bound_contribution(...)` each independently
work. See "THE INVARIANT" comment ahead of them.
"""

from __future__ import annotations

import pytest

from portfolio_decision_engine.domain.mandate import (
    WILDCARD_SCOPE,
    MandateRule,
    MandateSpec,
    RuleEvaluation,
    RuleStatus,
    RuleTickerNotFound,
    RuleType,
)
from portfolio_decision_engine.domain.portfolio import Weights

# =============================================================================
# THE INVARIANT — one rule instance, two consumer outputs, provably
# consistent with each other. This is the acceptance criterion itself,
# not a proxy for it: it constructs weights exactly AT, just INSIDE, and
# just OUTSIDE the bound `.bound_contribution(...)` reports for a given
# ticker, and confirms `.evaluate(...)`'s PASS/BREACH verdict for that
# same ticker agrees exactly with whether that weight falls inside the
# reported bound. A future refactor that let the two methods diverge
# (e.g. one using `>` and the other `>=`, or reading a different field)
# would break this test, not merely a test of either method alone.
# =============================================================================


def test_specific_ticker_upper_bound_and_evaluation_agree_at_the_exact_boundary() -> None:
    """A specific-ticker `position_upper_bound` rule: bound_contribution's upper edge
    is exactly where evaluate's PASS/BREACH verdict flips, for the same rule instance.
    """
    rule = MandateRule(
        id="MAX_AAPL", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="AAPL"
    )
    universe = ("AAPL", "MSFT")

    contribution = rule.bound_contribution(universe)
    lower, upper = contribution["AAPL"]
    assert lower is None
    assert upper is not None
    assert upper == pytest.approx(0.25)

    # Exactly at the reported upper bound -> PASS (upper bound is inclusive).
    at_bound = Weights({"AAPL": upper, "MSFT": 1.0 - upper})
    assert rule.evaluate(at_bound).status is RuleStatus.PASS

    # Just inside the reported upper bound -> PASS.
    just_inside = Weights({"AAPL": upper - 0.01, "MSFT": 1.0 - (upper - 0.01)})
    assert rule.evaluate(just_inside).status is RuleStatus.PASS

    # Just outside the reported upper bound -> BREACH.
    just_outside = Weights({"AAPL": upper + 0.01, "MSFT": 1.0 - (upper + 0.01)})
    result = rule.evaluate(just_outside)
    assert result.status is RuleStatus.BREACH
    assert result.affected_tickers == ("AAPL",)


def test_specific_ticker_lower_bound_and_evaluation_agree_at_the_exact_boundary() -> None:
    """A specific-ticker `position_lower_bound` rule: bound_contribution's lower edge
    is exactly where evaluate's PASS/BREACH verdict flips, for the same rule instance.
    """
    rule = MandateRule(
        id="MIN_AAPL", type=RuleType.POSITION_LOWER_BOUND, limit=0.10, applies_to="AAPL"
    )
    universe = ("AAPL", "MSFT")

    contribution = rule.bound_contribution(universe)
    lower, upper = contribution["AAPL"]
    assert lower is not None
    assert lower == pytest.approx(0.10)
    assert upper is None

    at_bound = Weights({"AAPL": lower, "MSFT": 1.0 - lower})
    assert rule.evaluate(at_bound).status is RuleStatus.PASS

    just_inside = Weights({"AAPL": lower + 0.01, "MSFT": 1.0 - (lower + 0.01)})
    assert rule.evaluate(just_inside).status is RuleStatus.PASS

    just_outside = Weights({"AAPL": lower - 0.01, "MSFT": 1.0 - (lower - 0.01)})
    result = rule.evaluate(just_outside)
    assert result.status is RuleStatus.BREACH
    assert result.affected_tickers == ("AAPL",)


def test_wildcard_upper_bound_and_evaluation_agree_at_boundary_for_every_ticker() -> None:
    """A wildcard `position_upper_bound` rule: every ticker's own weight is checked
    against the same bound_contribution edge, for the same rule instance.
    """
    rule = MandateRule(
        id="MAX_POSITION",
        type=RuleType.POSITION_UPPER_BOUND,
        limit=0.25,
        applies_to=WILDCARD_SCOPE,
    )
    universe = ("AAPL", "MSFT", "GOOG")

    contribution = rule.bound_contribution(universe)
    for ticker in universe:
        assert contribution[ticker] == (None, 0.25)

    # AAPL at the bound, MSFT just inside, GOOG just outside.
    weights = Weights({"AAPL": 0.25, "MSFT": 0.24, "GOOG": 0.26})
    # Renormalise is unnecessary for this structural test — evaluate()
    # checks each position independently, not the sum.
    result = rule.evaluate(weights)

    assert result.status is RuleStatus.BREACH
    assert result.affected_tickers == ("GOOG",)
    assert "AAPL" not in result.affected_tickers
    assert "MSFT" not in result.affected_tickers


def test_wildcard_lower_bound_and_evaluation_agree_at_boundary_for_every_ticker() -> None:
    """A wildcard `position_lower_bound` rule (TECH_SPEC's own MIN_POSITION example,
    limit=0.00): every ticker's own weight is checked against the same
    bound_contribution edge, for the same rule instance.
    """
    rule = MandateRule(
        id="MIN_POSITION",
        type=RuleType.POSITION_LOWER_BOUND,
        limit=0.00,
        applies_to=WILDCARD_SCOPE,
    )
    universe = ("AAPL", "MSFT")

    contribution = rule.bound_contribution(universe)
    for ticker in universe:
        assert contribution[ticker] == (0.00, None)

    at_bound = Weights({"AAPL": 0.00, "MSFT": 1.00})
    assert rule.evaluate(at_bound).status is RuleStatus.PASS

    breaching = Weights({"AAPL": -0.01, "MSFT": 1.01})
    result = rule.evaluate(breaching)
    assert result.status is RuleStatus.BREACH
    assert result.affected_tickers == ("AAPL",)


# =============================================================================
# Consumer 1: .evaluate(...) — specific-ticker position_upper_bound
# =============================================================================


def test_specific_ticker_upper_bound_passes_when_at_the_limit() -> None:
    rule = MandateRule(
        id="MAX_AAPL", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="AAPL"
    )
    weights = Weights({"AAPL": 0.25, "MSFT": 0.75})

    result = rule.evaluate(weights)

    assert result.status is RuleStatus.PASS
    assert result.affected_tickers == ()
    assert result.measured_value == {"AAPL": 0.25}
    assert result.limit == pytest.approx(0.25)


def test_specific_ticker_upper_bound_passes_when_under_the_limit() -> None:
    rule = MandateRule(
        id="MAX_AAPL", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="AAPL"
    )
    weights = Weights({"AAPL": 0.10, "MSFT": 0.90})

    result = rule.evaluate(weights)

    assert result.status is RuleStatus.PASS
    assert result.affected_tickers == ()


def test_specific_ticker_upper_bound_breaches_when_over_the_limit() -> None:
    rule = MandateRule(
        id="MAX_AAPL", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="AAPL"
    )
    weights = Weights({"AAPL": 0.30, "MSFT": 0.70})

    result = rule.evaluate(weights)

    assert result.status is RuleStatus.BREACH
    assert result.affected_tickers == ("AAPL",)
    assert result.measured_value == {"AAPL": 0.30}


# =============================================================================
# Consumer 1: .evaluate(...) — specific-ticker position_lower_bound
# =============================================================================


def test_specific_ticker_lower_bound_passes_when_at_the_limit() -> None:
    rule = MandateRule(
        id="MIN_AAPL", type=RuleType.POSITION_LOWER_BOUND, limit=0.05, applies_to="AAPL"
    )
    weights = Weights({"AAPL": 0.05, "MSFT": 0.95})

    result = rule.evaluate(weights)

    assert result.status is RuleStatus.PASS
    assert result.affected_tickers == ()


def test_specific_ticker_lower_bound_passes_when_above_the_limit() -> None:
    rule = MandateRule(
        id="MIN_AAPL", type=RuleType.POSITION_LOWER_BOUND, limit=0.05, applies_to="AAPL"
    )
    weights = Weights({"AAPL": 0.20, "MSFT": 0.80})

    result = rule.evaluate(weights)

    assert result.status is RuleStatus.PASS


def test_specific_ticker_lower_bound_breaches_when_below_the_limit() -> None:
    rule = MandateRule(
        id="MIN_AAPL", type=RuleType.POSITION_LOWER_BOUND, limit=0.05, applies_to="AAPL"
    )
    weights = Weights({"AAPL": 0.01, "MSFT": 0.99})

    result = rule.evaluate(weights)

    assert result.status is RuleStatus.BREACH
    assert result.affected_tickers == ("AAPL",)
    assert result.measured_value == {"AAPL": 0.01}


# =============================================================================
# Consumer 1: .evaluate(...) — wildcard rule, multiple simultaneous breaches
# =============================================================================


def test_wildcard_rule_names_every_breaching_ticker_not_only_the_worst() -> None:
    """A wildcard MAX_POSITION rule breached by two tickers reports both, not just one."""
    rule = MandateRule(
        id="MAX_POSITION",
        type=RuleType.POSITION_UPPER_BOUND,
        limit=0.25,
        applies_to=WILDCARD_SCOPE,
    )
    weights = Weights({"AAPL": 0.40, "MSFT": 0.35, "GOOG": 0.25})

    result = rule.evaluate(weights)

    assert result.status is RuleStatus.BREACH
    assert result.affected_tickers == ("AAPL", "MSFT")
    assert "GOOG" not in result.affected_tickers
    # Every evaluated ticker's weight is recorded, not only offenders.
    assert result.measured_value == {"AAPL": 0.40, "MSFT": 0.35, "GOOG": 0.25}


# =============================================================================
# Consumer 1: .evaluate(...) — absent ticker raises, never silently PASS/BREACH
# =============================================================================


def test_evaluate_raises_when_specific_ticker_rule_names_absent_ticker() -> None:
    rule = MandateRule(
        id="MAX_TSLA", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="TSLA"
    )
    weights = Weights({"AAPL": 0.5, "MSFT": 0.5})

    with pytest.raises(RuleTickerNotFound):
        rule.evaluate(weights)


# =============================================================================
# Consumer 2: .bound_contribution(...)
# =============================================================================


def test_bound_contribution_for_specific_ticker_rule_only_populates_that_ticker() -> None:
    """A ticker in `universe` the rule does not constrain gets (None, None)."""
    rule = MandateRule(
        id="MAX_AAPL", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="AAPL"
    )
    universe = ("AAPL", "MSFT", "GOOG")

    contribution = rule.bound_contribution(universe)

    assert contribution["AAPL"] == (None, 0.25)
    assert contribution["MSFT"] == (None, None)
    assert contribution["GOOG"] == (None, None)
    assert set(contribution.keys()) == set(universe)


def test_bound_contribution_for_wildcard_rule_populates_every_ticker_identically() -> None:
    rule = MandateRule(
        id="MIN_POSITION",
        type=RuleType.POSITION_LOWER_BOUND,
        limit=0.00,
        applies_to=WILDCARD_SCOPE,
    )
    universe = ("AAPL", "MSFT", "GOOG")

    contribution = rule.bound_contribution(universe)

    assert contribution == {
        "AAPL": (0.00, None),
        "MSFT": (0.00, None),
        "GOOG": (0.00, None),
    }


# =============================================================================
# MandateSpec — the shared bundle
# =============================================================================


def test_mandate_spec_rejects_duplicate_rule_ids() -> None:
    rule_a = MandateRule(
        id="MAX_POSITION",
        type=RuleType.POSITION_UPPER_BOUND,
        limit=0.25,
        applies_to=WILDCARD_SCOPE,
    )
    rule_b = MandateRule(
        id="MAX_POSITION",
        type=RuleType.POSITION_LOWER_BOUND,
        limit=0.00,
        applies_to=WILDCARD_SCOPE,
    )

    with pytest.raises(ValueError, match="unique"):
        MandateSpec(mandate_id="balanced-mandate-v1", rules=(rule_a, rule_b))


def test_mandate_spec_accepts_distinct_rule_ids() -> None:
    rule_a = MandateRule(
        id="MAX_POSITION",
        type=RuleType.POSITION_UPPER_BOUND,
        limit=0.25,
        applies_to=WILDCARD_SCOPE,
    )
    rule_b = MandateRule(
        id="MIN_POSITION",
        type=RuleType.POSITION_LOWER_BOUND,
        limit=0.00,
        applies_to=WILDCARD_SCOPE,
    )

    spec = MandateSpec(mandate_id="balanced-mandate-v1", rules=(rule_a, rule_b))

    assert spec.rules == (rule_a, rule_b)
    assert spec.mandate_id == "balanced-mandate-v1"


def test_mandate_spec_rejects_empty_mandate_id() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        MandateSpec(mandate_id="", rules=())


# =============================================================================
# Construction validation — MandateRule
# =============================================================================


def test_mandate_rule_rejects_empty_id() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        MandateRule(id="", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="AAPL")


def test_mandate_rule_rejects_empty_applies_to() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        MandateRule(id="MAX_AAPL", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="")


def test_mandate_rule_rejects_negative_upper_bound_limit() -> None:
    """A negative position_upper_bound limit breaches every long-only weight
    unconditionally -- malformed configuration, rejected at construction.
    """
    with pytest.raises(ValueError, match="position_upper_bound"):
        MandateRule(
            id="MAX_AAPL", type=RuleType.POSITION_UPPER_BOUND, limit=-0.01, applies_to="AAPL"
        )


def test_mandate_rule_rejects_lower_bound_limit_above_one() -> None:
    """A position_lower_bound limit above 1.0 breaches every fully-invested weight
    unconditionally -- malformed configuration, rejected at construction.
    """
    with pytest.raises(ValueError, match="position_lower_bound"):
        MandateRule(
            id="MIN_AAPL", type=RuleType.POSITION_LOWER_BOUND, limit=1.01, applies_to="AAPL"
        )


def test_mandate_rule_accepts_upper_bound_limit_above_one() -> None:
    """A position_upper_bound limit above 1.0 ("no effective cap") is permissive."""
    rule = MandateRule(
        id="MAX_AAPL", type=RuleType.POSITION_UPPER_BOUND, limit=1.5, applies_to="AAPL"
    )
    assert rule.limit == pytest.approx(1.5)


def test_mandate_rule_is_wildcard_property() -> None:
    wildcard_rule = MandateRule(
        id="MAX_POSITION", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="*"
    )
    specific_rule = MandateRule(
        id="MAX_AAPL", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="AAPL"
    )

    assert wildcard_rule.is_wildcard is True
    assert specific_rule.is_wildcard is False


def test_rule_evaluation_rejects_pass_status_with_nonempty_affected_tickers() -> None:
    """Mirrors `domain/quality.py`'s `CheckResult` invariant: a PASS never carries
    an affected ticker.
    """
    with pytest.raises(ValueError, match="PASS"):
        RuleEvaluation(
            rule_id="MAX_AAPL",
            status=RuleStatus.PASS,
            measured_value={"AAPL": 0.30},
            limit=0.25,
            affected_tickers=("AAPL",),
        )


def test_rule_evaluation_rejects_breach_status_with_empty_affected_tickers() -> None:
    with pytest.raises(ValueError, match="BREACH"):
        RuleEvaluation(
            rule_id="MAX_AAPL",
            status=RuleStatus.BREACH,
            measured_value={"AAPL": 0.10},
            limit=0.25,
            affected_tickers=(),
        )


def test_rule_evaluation_rejects_duplicate_affected_tickers() -> None:
    with pytest.raises(ValueError, match="duplicate"):
        RuleEvaluation(
            rule_id="MAX_POSITION",
            status=RuleStatus.BREACH,
            measured_value={"AAPL": 0.40},
            limit=0.25,
            affected_tickers=("AAPL", "AAPL"),
        )


def test_rule_evaluation_rejects_unsorted_affected_tickers() -> None:
    """Mirrors `domain/quality.py`'s CheckResult sortedness invariant (TECH_SPEC.md §7)."""
    with pytest.raises(ValueError, match="sorted"):
        RuleEvaluation(
            rule_id="MAX_POSITION",
            status=RuleStatus.BREACH,
            measured_value={"AAPL": 0.40, "MSFT": 0.35},
            limit=0.25,
            affected_tickers=("MSFT", "AAPL"),
        )
