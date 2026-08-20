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

import dataclasses

import pytest

from portfolio_decision_engine.domain.mandate import (
    WILDCARD_SCOPE,
    MalformedMandateConfigError,
    MandateRule,
    MandateSpec,
    RuleEvaluation,
    RuleStatus,
    RuleTickerNotFound,
    RuleType,
    mandate_rule_digest,
    mandate_spec_from_mapping,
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


# =============================================================================
# BUILD_BACKLOG.md ticket 3.2 -- mandate_spec_from_mapping (pure parser)
#
# All tests in this section pass an already-parsed in-memory dict directly
# to mandate_spec_from_mapping -- no file I/O anywhere here. See
# test_mandates_adapter.py for the file-reading half.
# =============================================================================

# TECH_SPEC.md §3.3's own worked example, as an already-loaded mapping
# (exactly what yaml.safe_load(...)["mandates"]["balanced-mandate-v1"]
# would produce from the real config/mandates.yaml).
_BALANCED_MANDATE_V1_MAPPING = {
    "rules": [
        {"id": "MAX_POSITION", "type": "position_upper_bound", "limit": 0.25, "applies_to": "*"},
        {"id": "MIN_POSITION", "type": "position_lower_bound", "limit": 0.00, "applies_to": "*"},
    ]
}


def test_mandate_spec_from_mapping_parses_the_tech_spec_worked_example() -> None:
    spec = mandate_spec_from_mapping("balanced-mandate-v1", _BALANCED_MANDATE_V1_MAPPING)

    assert spec.mandate_id == "balanced-mandate-v1"
    assert spec.rules == (
        MandateRule(
            id="MAX_POSITION",
            type=RuleType.POSITION_UPPER_BOUND,
            limit=0.25,
            applies_to=WILDCARD_SCOPE,
        ),
        MandateRule(
            id="MIN_POSITION",
            type=RuleType.POSITION_LOWER_BOUND,
            limit=0.00,
            applies_to=WILDCARD_SCOPE,
        ),
    )


def test_mandate_spec_from_mapping_rejects_non_mapping_top_level_value() -> None:
    with pytest.raises(MalformedMandateConfigError, match="mapping"):
        mandate_spec_from_mapping("balanced-mandate-v1", ["not", "a", "mapping"])


def test_mandate_spec_from_mapping_rejects_missing_rules_key() -> None:
    with pytest.raises(MalformedMandateConfigError, match="rules"):
        mandate_spec_from_mapping("balanced-mandate-v1", {})


def test_mandate_spec_from_mapping_rejects_rules_that_is_not_a_sequence() -> None:
    with pytest.raises(MalformedMandateConfigError, match="sequence"):
        mandate_spec_from_mapping("balanced-mandate-v1", {"rules": {"id": "MAX_POSITION"}})


def test_mandate_spec_from_mapping_rejects_a_rule_missing_a_required_key() -> None:
    mapping = {
        "rules": [
            {"id": "MAX_POSITION", "type": "position_upper_bound", "limit": 0.25}
            # missing "applies_to"
        ]
    }
    with pytest.raises(MalformedMandateConfigError, match="applies_to"):
        mandate_spec_from_mapping("balanced-mandate-v1", mapping)


def test_mandate_spec_from_mapping_rejects_an_unrecognised_rule_type_string() -> None:
    mapping = {
        "rules": [
            {
                "id": "WEIRD_RULE",
                "type": "not_a_real_rule_type",
                "limit": 0.25,
                "applies_to": "*",
            }
        ]
    }
    with pytest.raises(MalformedMandateConfigError, match="not_a_real_rule_type"):
        mandate_spec_from_mapping("balanced-mandate-v1", mapping)


def test_mandate_spec_from_mapping_rejects_a_non_string_rule_id() -> None:
    mapping = {
        "rules": [
            {"id": 123, "type": "position_upper_bound", "limit": 0.25, "applies_to": "*"}
        ]
    }
    with pytest.raises(MalformedMandateConfigError, match="id must be a string"):
        mandate_spec_from_mapping("balanced-mandate-v1", mapping)


def test_mandate_spec_from_mapping_rejects_a_non_string_applies_to() -> None:
    mapping = {
        "rules": [
            {"id": "MAX_POSITION", "type": "position_upper_bound", "limit": 0.25, "applies_to": 1}
        ]
    }
    with pytest.raises(MalformedMandateConfigError, match="applies_to must be a string"):
        mandate_spec_from_mapping("balanced-mandate-v1", mapping)


def test_mandate_spec_from_mapping_rejects_a_non_numeric_limit() -> None:
    mapping = {
        "rules": [
            {
                "id": "MAX_POSITION",
                "type": "position_upper_bound",
                "limit": "a quarter",
                "applies_to": "*",
            }
        ]
    }
    with pytest.raises(MalformedMandateConfigError, match="numeric"):
        mandate_spec_from_mapping("balanced-mandate-v1", mapping)


def test_mandate_spec_from_mapping_rejects_a_boolean_limit() -> None:
    """`isinstance(True, int)` is True in Python -- explicitly excluded, a bool is never a limit."""
    mapping = {
        "rules": [
            {"id": "MAX_POSITION", "type": "position_upper_bound", "limit": True, "applies_to": "*"}
        ]
    }
    with pytest.raises(MalformedMandateConfigError, match="numeric"):
        mandate_spec_from_mapping("balanced-mandate-v1", mapping)


def test_mandate_spec_from_mapping_lets_a_single_rules_own_malformed_field_propagate() -> None:
    """A single rule's own internally-contradictory field (ticket 3.1's own
    MandateRule.__post_init__ validation, e.g. a negative position_upper_bound
    limit) is not this ticket's own cross-rule-contradiction job (see this
    module's own scope note) -- it still raises, via MandateRule construction.
    """
    mapping = {
        "rules": [
            {
                "id": "MAX_POSITION",
                "type": "position_upper_bound",
                "limit": -0.01,
                "applies_to": "*",
            }
        ]
    }
    with pytest.raises(ValueError, match="position_upper_bound"):
        mandate_spec_from_mapping("balanced-mandate-v1", mapping)


def test_mandate_spec_from_mapping_rejects_duplicate_rule_ids_via_mandate_spec() -> None:
    """Rule-id uniqueness is delegated to MandateSpec.__post_init__ (ticket 3.1), not
    re-validated by the parser itself.
    """
    mapping = {
        "rules": [
            {
                "id": "MAX_POSITION",
                "type": "position_upper_bound",
                "limit": 0.25,
                "applies_to": "*",
            },
            {
                "id": "MAX_POSITION",
                "type": "position_lower_bound",
                "limit": 0.00,
                "applies_to": "*",
            },
        ]
    }
    with pytest.raises(ValueError, match="unique"):
        mandate_spec_from_mapping("balanced-mandate-v1", mapping)


# =============================================================================
# BUILD_BACKLOG.md ticket 3.2 -- mandate_rule_digest
# =============================================================================


def _balanced_spec() -> MandateSpec:
    return MandateSpec(
        mandate_id="balanced-mandate-v1",
        rules=(
            MandateRule(
                id="MAX_POSITION",
                type=RuleType.POSITION_UPPER_BOUND,
                limit=0.25,
                applies_to=WILDCARD_SCOPE,
            ),
            MandateRule(
                id="MIN_POSITION",
                type=RuleType.POSITION_LOWER_BOUND,
                limit=0.00,
                applies_to=WILDCARD_SCOPE,
            ),
        ),
    )


def test_mandate_rule_digest_is_a_deterministic_sha256_hex_string() -> None:
    digest = mandate_rule_digest(_balanced_spec())

    assert isinstance(digest, str)
    assert len(digest) == 64  # sha256 hexdigest length
    assert all(c in "0123456789abcdef" for c in digest)


def test_mandate_rule_digest_is_identical_for_two_independently_constructed_specs() -> None:
    """Two independently-constructed MandateSpecs with identical rule content produce
    the exact same digest string -- 'stable' per this ticket's own acceptance criterion.
    """
    spec_a = _balanced_spec()
    spec_b = mandate_spec_from_mapping("balanced-mandate-v1", _BALANCED_MANDATE_V1_MAPPING)

    assert spec_a is not spec_b
    assert mandate_rule_digest(spec_a) == mandate_rule_digest(spec_b)


def test_mandate_rule_digest_is_stable_across_repeated_calls() -> None:
    spec = _balanced_spec()

    assert mandate_rule_digest(spec) == mandate_rule_digest(spec)
    assert mandate_rule_digest(spec) == mandate_rule_digest(_balanced_spec())


def test_mandate_rule_digest_is_insensitive_to_rule_order() -> None:
    """Design decision (documented in domain/mandate.py): the digest sorts each rule's
    own representation before hashing, so reordering the same rules never changes it --
    two rules evaluate independently of each other, so order carries no policy meaning.
    """
    forward_order = MandateSpec(
        mandate_id="balanced-mandate-v1",
        rules=(
            MandateRule(
                id="MAX_POSITION",
                type=RuleType.POSITION_UPPER_BOUND,
                limit=0.25,
                applies_to=WILDCARD_SCOPE,
            ),
            MandateRule(
                id="MIN_POSITION",
                type=RuleType.POSITION_LOWER_BOUND,
                limit=0.00,
                applies_to=WILDCARD_SCOPE,
            ),
        ),
    )
    reversed_order = MandateSpec(
        mandate_id="balanced-mandate-v1",
        rules=(
            MandateRule(
                id="MIN_POSITION",
                type=RuleType.POSITION_LOWER_BOUND,
                limit=0.00,
                applies_to=WILDCARD_SCOPE,
            ),
            MandateRule(
                id="MAX_POSITION",
                type=RuleType.POSITION_UPPER_BOUND,
                limit=0.25,
                applies_to=WILDCARD_SCOPE,
            ),
        ),
    )

    assert forward_order.rules != reversed_order.rules  # genuinely different tuple order
    assert mandate_rule_digest(forward_order) == mandate_rule_digest(reversed_order)


def test_mandate_rule_digest_changes_when_rule_id_changes() -> None:
    base = _balanced_spec()
    changed = MandateSpec(
        mandate_id=base.mandate_id,
        rules=(
            dataclasses.replace(base.rules[0], id="DIFFERENT_ID"),
            base.rules[1],
        ),
    )

    assert mandate_rule_digest(base) != mandate_rule_digest(changed)


def test_mandate_rule_digest_changes_when_rule_type_changes() -> None:
    base = _balanced_spec()
    changed = MandateSpec(
        mandate_id=base.mandate_id,
        rules=(
            MandateRule(
                id=base.rules[0].id,
                type=RuleType.POSITION_LOWER_BOUND,
                limit=base.rules[0].limit,
                applies_to=base.rules[0].applies_to,
            ),
            base.rules[1],
        ),
    )

    assert mandate_rule_digest(base) != mandate_rule_digest(changed)


def test_mandate_rule_digest_changes_when_rule_limit_changes() -> None:
    base = _balanced_spec()
    changed = MandateSpec(
        mandate_id=base.mandate_id,
        rules=(
            dataclasses.replace(base.rules[0], limit=0.30),
            base.rules[1],
        ),
    )

    assert mandate_rule_digest(base) != mandate_rule_digest(changed)


def test_mandate_rule_digest_changes_when_rule_applies_to_changes() -> None:
    base = _balanced_spec()
    changed = MandateSpec(
        mandate_id=base.mandate_id,
        rules=(
            dataclasses.replace(base.rules[0], applies_to="AAPL"),
            base.rules[1],
        ),
    )

    assert mandate_rule_digest(base) != mandate_rule_digest(changed)


def test_mandate_rule_digest_changes_when_a_rule_is_added() -> None:
    base = _balanced_spec()
    extra_rule = MandateRule(
        id="MAX_AAPL", type=RuleType.POSITION_UPPER_BOUND, limit=0.40, applies_to="AAPL"
    )
    changed = MandateSpec(mandate_id=base.mandate_id, rules=(*base.rules, extra_rule))

    assert mandate_rule_digest(base) != mandate_rule_digest(changed)


def test_mandate_rule_digest_differs_between_mandates_with_disjoint_rule_content() -> None:
    spec_a = MandateSpec(
        mandate_id="a",
        rules=(
            MandateRule(
                id="MAX_POSITION",
                type=RuleType.POSITION_UPPER_BOUND,
                limit=0.25,
                applies_to=WILDCARD_SCOPE,
            ),
        ),
    )
    spec_b = MandateSpec(
        mandate_id="b",
        rules=(
            MandateRule(
                id="MAX_POSITION",
                type=RuleType.POSITION_UPPER_BOUND,
                limit=0.50,
                applies_to=WILDCARD_SCOPE,
            ),
        ),
    )

    assert mandate_rule_digest(spec_a) != mandate_rule_digest(spec_b)
