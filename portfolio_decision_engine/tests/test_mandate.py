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

from portfolio_decision_engine.adapters.mandates import load_mandate
from portfolio_decision_engine.domain.mandate import (
    WILDCARD_SCOPE,
    ComplianceReport,
    ContradictionClass,
    ContradictionFinding,
    InvertedPositionBoundError,
    MalformedMandateConfigError,
    MandateRule,
    MandateSpec,
    RuleEvaluation,
    RuleStatus,
    RuleTickerNotFound,
    RuleTickerNotInUniverse,
    RuleType,
    _merge_one_ticker,
    evaluate_mandate,
    mandate_rule_digest,
    mandate_spec_from_mapping,
    merged_position_bounds,
    scan_for_contradictions,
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


# =============================================================================
# BUILD_BACKLOG.md ticket 3.3 -- ComplianceReport / evaluate_mandate
#
# Acceptance criterion (verbatim): "Rules evaluate correctly against
# hand-checked weights." balanced-mandate-v1's own two rules (MAX_POSITION
# = position_upper_bound/0.25/"*", MIN_POSITION = position_lower_bound/
# 0.00/"*") are reused throughout, matching TECH_SPEC.md §3.3's own worked
# example and the real committed config/mandates.yaml.
# =============================================================================


def _balanced_mandate_v1_spec() -> MandateSpec:
    """TECH_SPEC.md §3.3's own worked example, constructed directly (not loaded)."""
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


def test_evaluate_mandate_reports_all_pass_when_every_rule_passes() -> None:
    """Hand-check: every weight is exactly 0.25 -- at MAX_POSITION's upper edge (inclusive
    PASS) and comfortably above MIN_POSITION's 0.00 floor. breach_count == 0.
    """
    spec = _balanced_mandate_v1_spec()
    weights = Weights({"AAPL": 0.25, "MSFT": 0.25, "GOOG": 0.25, "TSLA": 0.25})

    report = evaluate_mandate(spec, weights)

    assert report.mandate_id == "balanced-mandate-v1"
    assert len(report.evaluations) == 2
    assert report.for_rule("MAX_POSITION").status is RuleStatus.PASS
    assert report.for_rule("MIN_POSITION").status is RuleStatus.PASS
    assert report.breach_count == 0
    assert report.is_compliant is True


def test_evaluate_mandate_isolates_a_single_breaching_rule_without_affecting_the_other() -> None:
    """Hand-check: AAPL=0.40, MSFT=0.30, GOOG=0.30 (sums to 1.00). Every weight is
    positive, so MIN_POSITION (>= 0.00) passes for all three. Every weight exceeds
    0.25, so MAX_POSITION breaches for all three, naming exactly {AAPL, MSFT, GOOG}.
    """
    spec = _balanced_mandate_v1_spec()
    weights = Weights({"AAPL": 0.40, "MSFT": 0.30, "GOOG": 0.30})

    report = evaluate_mandate(spec, weights)

    max_evaluation = report.for_rule("MAX_POSITION")
    assert max_evaluation.status is RuleStatus.BREACH
    assert max_evaluation.affected_tickers == ("AAPL", "GOOG", "MSFT")

    min_evaluation = report.for_rule("MIN_POSITION")
    assert min_evaluation.status is RuleStatus.PASS
    assert min_evaluation.affected_tickers == ()

    assert report.breach_count == 1
    assert report.is_compliant is False


def test_evaluate_mandate_reports_multiple_simultaneous_breaches_naming_distinct_tickers() -> None:
    """Hand-check: AAPL=-0.05, MSFT=0.80, GOOG=0.25 (sums to 1.00).
    MAX_POSITION (weight > 0.25): AAPL=-0.05 no, MSFT=0.80 yes, GOOG=0.25 no (at the
    inclusive edge) -- breaches, affected=("MSFT",).
    MIN_POSITION (weight < 0.00): AAPL=-0.05 yes, MSFT=0.80 no, GOOG=0.25 no --
    breaches, affected=("AAPL",).
    Both rules breach simultaneously, each naming its own distinct offending ticker --
    neither is dropped or merged into the other.
    """
    spec = _balanced_mandate_v1_spec()
    weights = Weights({"AAPL": -0.05, "MSFT": 0.80, "GOOG": 0.25})

    report = evaluate_mandate(spec, weights)

    assert len(report.evaluations) == 2  # both rules present, none silently dropped
    max_evaluation = report.for_rule("MAX_POSITION")
    assert max_evaluation.status is RuleStatus.BREACH
    assert max_evaluation.affected_tickers == ("MSFT",)

    min_evaluation = report.for_rule("MIN_POSITION")
    assert min_evaluation.status is RuleStatus.BREACH
    assert min_evaluation.affected_tickers == ("AAPL",)

    assert report.breach_count == 2
    assert report.is_compliant is False


def test_evaluate_mandate_never_omits_a_rule_in_every_scenario_above() -> None:
    """Every rule in the MandateSpec has a corresponding RuleEvaluation, in every
    scenario -- proven directly across all-pass, single-breach and double-breach
    weight sets, in the same order as spec.rules.
    """
    spec = _balanced_mandate_v1_spec()
    weight_sets = (
        Weights({"AAPL": 0.25, "MSFT": 0.25, "GOOG": 0.25, "TSLA": 0.25}),
        Weights({"AAPL": 0.40, "MSFT": 0.30, "GOOG": 0.30}),
        Weights({"AAPL": -0.05, "MSFT": 0.80, "GOOG": 0.25}),
    )

    for weights in weight_sets:
        report = evaluate_mandate(spec, weights)
        assert [evaluation.rule_id for evaluation in report.evaluations] == [
            rule.id for rule in spec.rules
        ]
        assert tuple(evaluation.rule_id for evaluation in report.evaluations) == (
            "MAX_POSITION",
            "MIN_POSITION",
        )


def test_evaluate_mandate_rule_digest_matches_independently_computed_mandate_rule_digest() -> None:
    """rule_digest is genuinely derived from mandate_rule_digest(spec), not a separately
    hardcoded/duplicated value -- proven by comparing against an independent call.
    """
    spec = _balanced_mandate_v1_spec()
    weights = Weights({"AAPL": 0.25, "MSFT": 0.75})

    report = evaluate_mandate(spec, weights)

    assert report.rule_digest == mandate_rule_digest(spec)


def test_evaluate_mandate_lets_rule_ticker_not_found_propagate_uncaught() -> None:
    """Design decision (documented in domain/mandate.py): a specific-ticker rule
    naming a ticker absent from the given Weights is NOT caught/converted into a
    structural field on ComplianceReport -- it propagates uncaught out of
    evaluate_mandate, exactly as MandateRule.evaluate itself already raises it
    (ticket 3.1, unmodified). A future STAGE 5 pipeline ticket converts this into
    StageResult(FAIL, ...).
    """
    spec = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(
                id="MAX_TSLA", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="TSLA"
            ),
        ),
    )
    weights = Weights({"AAPL": 0.5, "MSFT": 0.5})  # TSLA absent

    with pytest.raises(RuleTickerNotFound):
        evaluate_mandate(spec, weights)


def test_evaluate_mandate_composes_end_to_end_with_the_real_loaded_balanced_mandate_v1() -> None:
    """Loads the real, committed config/mandates.yaml via adapters/mandates.py's
    load_mandate (ticket 3.2) and evaluates it against hand-checked weights (ticket
    3.1's evaluate(), bundled by this ticket's evaluate_mandate) -- proving the full
    3.1 -> 3.2 -> 3.3 composition works end-to-end, not merely against directly
    hand-constructed MandateSpec objects.

    Hand-check: AAPL=0.30, MSFT=0.35, GOOG=0.35 (sums to 1.00). Every weight exceeds
    MAX_POSITION's 0.25 ceiling -> BREACH naming all three. Every weight is positive,
    comfortably above MIN_POSITION's 0.00 floor -> PASS.
    """
    from portfolio_decision_engine.adapters.mandates import load_mandate

    spec = load_mandate("balanced-mandate-v1")
    weights = Weights({"AAPL": 0.30, "MSFT": 0.35, "GOOG": 0.35})

    report = evaluate_mandate(spec, weights)

    assert report.mandate_id == "balanced-mandate-v1"
    assert report.rule_digest == mandate_rule_digest(spec)
    assert len(report.evaluations) == 2

    max_evaluation = report.for_rule("MAX_POSITION")
    assert max_evaluation.status is RuleStatus.BREACH
    assert max_evaluation.affected_tickers == ("AAPL", "GOOG", "MSFT")

    min_evaluation = report.for_rule("MIN_POSITION")
    assert min_evaluation.status is RuleStatus.PASS


# --- ComplianceReport: convenience accessors and construction invariants ----


def test_compliance_report_for_rule_raises_key_error_for_unknown_rule_id() -> None:
    spec = _balanced_mandate_v1_spec()
    weights = Weights({"AAPL": 0.25, "MSFT": 0.75})

    report = evaluate_mandate(spec, weights)

    with pytest.raises(KeyError):
        report.for_rule("NOT_A_REAL_RULE_ID")


def test_compliance_report_rejects_empty_mandate_id() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        ComplianceReport(mandate_id="", rule_digest="abc123", evaluations=())


def test_compliance_report_rejects_empty_rule_digest() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        ComplianceReport(mandate_id="test-mandate", rule_digest="", evaluations=())


def test_compliance_report_rejects_duplicate_rule_ids_across_evaluations() -> None:
    duplicate_evaluation = RuleEvaluation(
        rule_id="MAX_POSITION",
        status=RuleStatus.PASS,
        measured_value={"AAPL": 0.10},
        limit=0.25,
        affected_tickers=(),
    )
    with pytest.raises(ValueError, match="unique"):
        ComplianceReport(
            mandate_id="test-mandate",
            rule_digest="abc123",
            evaluations=(duplicate_evaluation, duplicate_evaluation),
        )


def test_compliance_report_is_compliant_true_and_breach_count_zero_when_no_evaluations() -> None:
    """An empty evaluations tuple is vacuously compliant -- 0 breaches out of 0 rules."""
    report = ComplianceReport(mandate_id="test-mandate", rule_digest="abc123", evaluations=())

    assert report.breach_count == 0
    assert report.is_compliant is True


# =============================================================================
# BUILD_BACKLOG.md ticket 3.5 -- merged_position_bounds
# =============================================================================
#
# Acceptance criterion (verbatim): "Bounds derive from MandateSpec; no
# separate constraint definition exists."


def test_merged_bounds_for_wildcard_max_and_min_position_match_balanced_mandate_v1_hand_check() -> (
    None
):
    """TECH_SPEC.md's own balanced-mandate-v1 example: wildcard MAX_POSITION=0.25,
    wildcard MIN_POSITION=0.00. Hand check: every ticker in a 3-ticker universe merges
    to exactly (0.00, 0.25), since each rule contributes the same bound to every ticker
    and there is only one rule contributing to each side.
    """
    spec = _balanced_mandate_v1_spec()
    universe = ("AAPL", "MSFT", "GOOG")

    bounds = merged_position_bounds(spec, universe)

    assert bounds == {
        "AAPL": (0.00, 0.25),
        "MSFT": (0.00, 0.25),
        "GOOG": (0.00, 0.25),
    }


def test_merged_bounds_specific_ticker_rule_tightens_one_tickers_upper_bound_further() -> None:
    """A wildcard MAX_POSITION=0.25 plus a specific-ticker MAX_POSITION=0.10 for AAPL.

    Hand check: AAPL's two upper contributions are 0.25 (wildcard) and 0.10 (specific) --
    the merged upper is min(0.25, 0.10) == 0.10, the tighter of the two. MSFT/GOOG only
    ever receive the wildcard's own 0.25 contribution, so their merged upper stays 0.25.
    No MIN_POSITION rule exists at all here, so every ticker's merged lower defaults to
    the implicit long-only floor 0.0.
    """
    spec = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(
                id="MAX_POSITION", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="*"
            ),
            MandateRule(
                id="MAX_AAPL_TIGHTER",
                type=RuleType.POSITION_UPPER_BOUND,
                limit=0.10,
                applies_to="AAPL",
            ),
        ),
    )
    universe = ("AAPL", "MSFT", "GOOG")

    bounds = merged_position_bounds(spec, universe)

    assert bounds["AAPL"] == (0.0, 0.10)
    assert bounds["MSFT"] == (0.0, 0.25)
    assert bounds["GOOG"] == (0.0, 0.25)


def test_merged_bounds_default_to_implicit_box_on_the_side_no_rule_constrains() -> None:
    """A ticker with no rule constraining one side defaults to the implicit 0.0/1.0 on that side.

    Only a specific-ticker MAX_POSITION=0.20 rule for AAPL exists here -- MSFT is named
    by no rule at all (neither side), and AAPL itself has no rule constraining its lower
    side. Hand check: AAPL merges to (0.0, 0.20) (upper constrained, lower defaults);
    MSFT merges to (0.0, 1.0) (neither side constrained at all).
    """
    spec = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(
                id="MAX_AAPL", type=RuleType.POSITION_UPPER_BOUND, limit=0.20, applies_to="AAPL"
            ),
        ),
    )
    universe = ("AAPL", "MSFT")

    bounds = merged_position_bounds(spec, universe)

    assert bounds["AAPL"] == (0.0, 0.20)
    assert bounds["MSFT"] == (0.0, 1.0)


def test_merged_bounds_raises_inverted_position_bound_error_naming_the_offending_ticker() -> None:
    """Two rules jointly produce lower > upper for one ticker -- the merge-level safety net.

    MAX_TSLA (position_upper_bound, limit=0.10) and MIN_TSLA (position_lower_bound,
    limit=0.20) both apply to TSLA: merged upper = 0.10, merged lower = 0.20, so
    lower > upper -- an inverted bound. This is exactly ticket 3.7a's own AC-8
    "inverted bounds" example, but this test exercises only this ticket's narrower,
    merge-level safety net (see InvertedPositionBoundError's own docstring for the
    scope boundary), not 3.7a's richer rule-naming diagnostic.
    """
    spec = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(
                id="MAX_TSLA", type=RuleType.POSITION_UPPER_BOUND, limit=0.10, applies_to="TSLA"
            ),
            MandateRule(
                id="MIN_TSLA", type=RuleType.POSITION_LOWER_BOUND, limit=0.20, applies_to="TSLA"
            ),
        ),
    )
    universe = ("AAPL", "TSLA")

    with pytest.raises(InvertedPositionBoundError, match="TSLA"):
        merged_position_bounds(spec, universe)


def test_merged_bounds_never_drops_a_ticker_from_the_result_even_with_multiple_rules() -> None:
    """Every ticker in `universe` has an entry in the merged mapping -- never silently dropped.

    Reuses the multi-rule (wildcard + specific-ticker) scenario above and confirms the
    merged mapping's key set is exactly `universe`, not a subset of it.
    """
    spec = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(
                id="MAX_POSITION", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="*"
            ),
            MandateRule(
                id="MAX_AAPL_TIGHTER",
                type=RuleType.POSITION_UPPER_BOUND,
                limit=0.10,
                applies_to="AAPL",
            ),
        ),
    )
    universe = ("AAPL", "MSFT", "GOOG")

    bounds = merged_position_bounds(spec, universe)

    assert set(bounds.keys()) == set(universe)


def test_merged_bounds_with_no_rules_at_all_defaults_every_ticker_to_the_implicit_box() -> None:
    """An empty MandateSpec.rules merges every ticker to the implicit (0.0, 1.0) box."""
    spec = MandateSpec(mandate_id="test-mandate", rules=())
    universe = ("AAPL", "MSFT")

    bounds = merged_position_bounds(spec, universe)

    assert bounds == {"AAPL": (0.0, 1.0), "MSFT": (0.0, 1.0)}


def test_merged_bounds_derives_exclusively_from_bound_contribution_no_second_representation() -> (
    None
):
    """`merged_position_bounds` reads only `MandateRule.bound_contribution` -- proven by
    constructing a MandateSpec directly (never touching config/mandates.yaml or any
    parallel bounds-configuration type) and confirming the merged result agrees exactly
    with manually calling `bound_contribution` on each rule and merging by hand.
    """
    rule_max = MandateRule(
        id="MAX_POSITION", type=RuleType.POSITION_UPPER_BOUND, limit=0.30, applies_to="*"
    )
    rule_min = MandateRule(
        id="MIN_POSITION", type=RuleType.POSITION_LOWER_BOUND, limit=0.05, applies_to="*"
    )
    spec = MandateSpec(mandate_id="test-mandate", rules=(rule_max, rule_min))
    universe = ("AAPL", "MSFT")

    hand_merged = {
        ticker: (
            rule_min.bound_contribution(universe)[ticker][0],
            rule_max.bound_contribution(universe)[ticker][1],
        )
        for ticker in universe
    }

    assert merged_position_bounds(spec, universe) == hand_merged
    assert hand_merged == {"AAPL": (0.05, 0.30), "MSFT": (0.05, 0.30)}


# =============================================================================
# BUILD_BACKLOG.md ticket 3.7c revision -- RuleTickerNotInUniverse
# =============================================================================
#
# Mirrors test_evaluate_raises_when_specific_ticker_rule_names_absent_ticker's
# own placement/style (this module's "Consumer 1" section above), one level
# up: a rule naming a ticker absent from the given `universe` tuple entirely
# (not merely a ticker this particular rule does not constrain) must raise
# loudly here too, rather than being silently ignored by every ticker in the
# merge/scan below (see RuleTickerNotInUniverse's own docstring for the full
# defect this closes -- BUILD_BACKLOG.md ticket 3.7c's own revision, found by
# a blind review of this ticket's first round).


def test_merged_position_bounds_raises_when_a_rule_names_a_ticker_absent_from_universe() -> None:
    rule = MandateRule(
        id="MAX_TSLA", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="TSLA"
    )
    spec = MandateSpec(mandate_id="test-mandate", rules=(rule,))
    universe = ("AAPL", "MSFT")  # TSLA absent

    with pytest.raises(RuleTickerNotInUniverse, match="TSLA"):
        merged_position_bounds(spec, universe)


# =============================================================================
# BUILD_BACKLOG.md ticket 3.7a -- scan_for_contradictions
# =============================================================================
#
# Acceptance criterion (verbatim, first sentence of AC-8 only -- ticket
# 3.7a's own scope): "A mandate that is contradictory within the supported
# rule grammar is reported as infeasible naming the contradicting rules."
# This ticket's own row: "Each of the three classes is detected and the
# specific rule ids are named."


def test_scan_detects_inverted_bounds_and_names_both_contradicting_rules() -> None:
    """MAX_X=0.10 and MIN_X=0.20, both applies_to="X" -- merged (lower=0.20 > upper=0.10).

    Hand check: X's only lower contribution is MIN_X's 0.20; X's only upper contribution
    is MAX_X's 0.10. 0.20 > 0.10, so this is an inverted bound naming exactly {MAX_X, MIN_X}.
    Ticker Y is named by no rule at all, so it merges to the implicit (0.0, 1.0) box and
    produces no finding.
    """
    spec = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(id="MAX_X", type=RuleType.POSITION_UPPER_BOUND, limit=0.10, applies_to="X"),
            MandateRule(id="MIN_X", type=RuleType.POSITION_LOWER_BOUND, limit=0.20, applies_to="X"),
        ),
    )

    findings = scan_for_contradictions(spec, ("X", "Y"))

    assert len(findings) == 1
    finding = findings[0]
    assert finding.contradiction_class is ContradictionClass.INVERTED_BOUNDS
    assert finding.ticker == "X"
    assert finding.rule_ids == ("MAX_X", "MIN_X")
    assert finding.computed_sum is None


def test_scan_inverted_bounds_names_every_tied_rule_never_arbitrarily_one() -> None:
    """Two independent MAX_X rules both tie at limit=0.10, contradicted by MIN_X=0.20.

    Hand check: X's upper contributions are (MAX_X_A, 0.10) and (MAX_X_B, 0.10) -- both tie
    for the tightest (minimum) upper value, so BOTH must be named, never just one. X's only
    lower contribution is MIN_X's 0.20. 0.20 > 0.10, so rule_ids is the union of all three:
    {MAX_X_A, MAX_X_B, MIN_X}, sorted. Ticker Y is named by no rule, so it merges to the
    implicit (0.0, 1.0) box -- included so Sigma(upper) = 0.10 + 1.0 = 1.10 does not itself
    fall below 1.0 and trigger an unrelated second finding; this test isolates class 1 alone.
    """
    spec = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(
                id="MAX_X_A", type=RuleType.POSITION_UPPER_BOUND, limit=0.10, applies_to="X"
            ),
            MandateRule(
                id="MAX_X_B", type=RuleType.POSITION_UPPER_BOUND, limit=0.10, applies_to="X"
            ),
            MandateRule(id="MIN_X", type=RuleType.POSITION_LOWER_BOUND, limit=0.20, applies_to="X"),
        ),
    )

    findings = scan_for_contradictions(spec, ("X", "Y"))

    assert len(findings) == 1
    finding = findings[0]
    assert finding.contradiction_class is ContradictionClass.INVERTED_BOUNDS
    # Explicit, unmistakable: every tied rule is present, none silently dropped.
    assert "MAX_X_A" in finding.rule_ids
    assert "MAX_X_B" in finding.rule_ids
    assert "MIN_X" in finding.rule_ids
    assert finding.rule_ids == ("MAX_X_A", "MAX_X_B", "MIN_X")


def test_scan_detects_sum_of_lower_bounds_exceeding_one() -> None:
    """A wildcard MIN_POSITION=0.30 over a 4-ticker universe: 4 * 0.30 = 1.20 > 1.0.

    Hand check: every ticker's merged lower bound is 0.30 (the only rule constraining
    lower), summing to 1.20 across 4 tickers -- even holding every ticker at its floor
    over-allocates the portfolio by 0.20. No MAX rule exists, so every ticker's merged
    upper defaults to 1.0 (sum 4.0, not < 1.0) -- and 0.30 <= 1.0 for every ticker, so no
    inverted-bounds finding fires either. Only the SUM_OF_LOWER_BOUNDS_EXCEEDS_ONE class
    fires, naming the single contributing rule.
    """
    spec = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(
                id="MIN_POSITION", type=RuleType.POSITION_LOWER_BOUND, limit=0.30, applies_to="*"
            ),
        ),
    )
    universe = ("A", "B", "C", "D")

    findings = scan_for_contradictions(spec, universe)

    assert len(findings) == 1
    finding = findings[0]
    assert finding.contradiction_class is ContradictionClass.SUM_OF_LOWER_BOUNDS_EXCEEDS_ONE
    assert finding.rule_ids == ("MIN_POSITION",)
    assert finding.ticker is None
    assert finding.computed_sum == pytest.approx(1.20)
    # AC-8 requires the description itself to name the contradicting rule id(s), mirroring
    # `_scan_inverted_bounds`'s own "from rule(s) (...)" phrasing -- not merely the class
    # and the computed sum.
    assert "MIN_POSITION" in finding.description


def test_scan_detects_sum_of_upper_bounds_below_one() -> None:
    """A wildcard MAX_POSITION=0.20 over a 4-ticker universe: 4 * 0.20 = 0.80 < 1.0.

    Hand check: every ticker's merged upper bound is 0.20 (the only rule constraining
    upper), summing to 0.80 across 4 tickers -- even holding every ticker at its ceiling
    cannot reach full investment. No MIN rule exists, so every ticker's merged lower
    defaults to 0.0 (sum 0.0, not > 1.0), and 0.0 <= 0.20 for every ticker, so no
    inverted-bounds finding fires either. Only the SUM_OF_UPPER_BOUNDS_BELOW_ONE class
    fires, naming the single contributing rule.
    """
    spec = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(
                id="MAX_POSITION", type=RuleType.POSITION_UPPER_BOUND, limit=0.20, applies_to="*"
            ),
        ),
    )
    universe = ("A", "B", "C", "D")

    findings = scan_for_contradictions(spec, universe)

    assert len(findings) == 1
    finding = findings[0]
    assert finding.contradiction_class is ContradictionClass.SUM_OF_UPPER_BOUNDS_BELOW_ONE
    assert finding.rule_ids == ("MAX_POSITION",)
    assert finding.ticker is None
    assert finding.computed_sum == pytest.approx(0.80)
    # AC-8 requires the description itself to name the contradicting rule id(s), mirroring
    # `_scan_inverted_bounds`'s own "from rule(s) (...)" phrasing -- not merely the class
    # and the computed sum.
    assert "MAX_POSITION" in finding.description


def test_scan_finds_nothing_for_the_real_balanced_mandate_v1_over_a_four_ticker_universe() -> None:
    """The real, committed `config/mandates.yaml` `balanced-mandate-v1`, loaded via
    `adapters/mandates.py`'s `load_mandate` -- not reconstructed by hand -- produces zero
    findings over a 4-ticker universe.

    Hand check: MAX_POSITION=0.25 wildcard, MIN_POSITION=0.00 wildcard. Every ticker
    merges to (0.00, 0.25) -- never inverted. Sigma(lower) = 4 * 0.00 = 0.00, not > 1.0.
    Sigma(upper) = 4 * 0.25 = 1.00, which is NOT < 1.0 (the boundary itself is not a
    contradiction -- holding every ticker at exactly its 25% ceiling reaches exactly full
    investment). This proves the scan does not false-positive on a legitimate mandate.
    """
    spec = load_mandate("balanced-mandate-v1")
    universe = ("AAPL", "GOOG", "MSFT", "TSLA")

    findings = scan_for_contradictions(spec, universe)

    assert findings == ()


def test_scan_reports_every_simultaneous_finding_never_dropping_any() -> None:
    """A MandateSpec that trips BOTH class 1 (for one ticker) and class 2 (portfolio-wide)
    at once -- confirms every finding is reported, none silently dropped in favour of another.

    Hand check, universe ("A", "B", "C", "D"): wildcard MIN_POSITION=0.30 applies to every
    ticker; MAX_D=0.10 applies only to D.
      - Ticker D: lower=0.30 (MIN_POSITION), upper=0.10 (MAX_D) -> 0.30 > 0.10, an inverted
        bound naming {MAX_D, MIN_POSITION}.
      - Sigma(lower) = 0.30 * 4 = 1.20 > 1.0, naming {MIN_POSITION} (the only rule that ever
        wins the lower side, for every ticker including D).
      - Sigma(upper) = 1.0 + 1.0 + 1.0 (A, B, C default) + 0.10 (D) = 3.10, not < 1.0 -- no
        third finding.
    Exactly two findings, both present, in this order (class 1 before the sum classes).
    """
    spec = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(
                id="MIN_POSITION", type=RuleType.POSITION_LOWER_BOUND, limit=0.30, applies_to="*"
            ),
            MandateRule(id="MAX_D", type=RuleType.POSITION_UPPER_BOUND, limit=0.10, applies_to="D"),
        ),
    )
    universe = ("A", "B", "C", "D")

    findings = scan_for_contradictions(spec, universe)

    assert len(findings) == 2

    inverted = [f for f in findings if f.contradiction_class is ContradictionClass.INVERTED_BOUNDS]
    assert len(inverted) == 1
    assert inverted[0].ticker == "D"
    assert inverted[0].rule_ids == ("MAX_D", "MIN_POSITION")

    lower_sum = [
        f
        for f in findings
        if f.contradiction_class is ContradictionClass.SUM_OF_LOWER_BOUNDS_EXCEEDS_ONE
    ]
    assert len(lower_sum) == 1
    assert lower_sum[0].rule_ids == ("MIN_POSITION",)
    assert lower_sum[0].computed_sum == pytest.approx(1.20)

    upper_sum = [
        f
        for f in findings
        if f.contradiction_class is ContradictionClass.SUM_OF_UPPER_BOUNDS_BELOW_ONE
    ]
    assert upper_sum == []


def test_scan_over_an_empty_universe_finds_nothing() -> None:
    """An empty universe has no ticker to sum over -- vacuously zero findings, not a false
    Sigma(upper bounds) < 1.0 positive from summing across nothing."""
    spec = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(
                id="MAX_POSITION", type=RuleType.POSITION_UPPER_BOUND, limit=0.20, applies_to="*"
            ),
        ),
    )

    assert scan_for_contradictions(spec, ()) == ()


def test_contradiction_finding_rejects_empty_rule_ids() -> None:
    """AC-8 requires every finding to name the contradicting rule(s) -- a finding with no
    rule id at all is rejected at construction, never silently accepted."""
    with pytest.raises(ValueError, match="rule_ids must not be"):
        ContradictionFinding(
            contradiction_class=ContradictionClass.INVERTED_BOUNDS,
            description="test",
            rule_ids=(),
            ticker="X",
        )


def test_contradiction_finding_rejects_duplicate_rule_ids() -> None:
    with pytest.raises(ValueError, match="duplicate"):
        ContradictionFinding(
            contradiction_class=ContradictionClass.INVERTED_BOUNDS,
            description="test",
            rule_ids=("A", "A"),
            ticker="X",
        )


def test_contradiction_finding_rejects_unsorted_rule_ids() -> None:
    with pytest.raises(ValueError, match="must be sorted"):
        ContradictionFinding(
            contradiction_class=ContradictionClass.INVERTED_BOUNDS,
            description="test",
            rule_ids=("B", "A"),
            ticker="X",
        )


def test_contradiction_finding_rejects_empty_description() -> None:
    with pytest.raises(ValueError, match="description must be non-empty"):
        ContradictionFinding(
            contradiction_class=ContradictionClass.INVERTED_BOUNDS,
            description="   ",
            rule_ids=("A",),
            ticker="X",
        )


def test_contradiction_finding_inverted_bounds_requires_a_ticker() -> None:
    with pytest.raises(ValueError, match="must name a ticker"):
        ContradictionFinding(
            contradiction_class=ContradictionClass.INVERTED_BOUNDS,
            description="test",
            rule_ids=("A",),
            ticker=None,
        )


def test_contradiction_finding_inverted_bounds_rejects_a_computed_sum() -> None:
    with pytest.raises(ValueError, match="must not carry a computed_sum"):
        ContradictionFinding(
            contradiction_class=ContradictionClass.INVERTED_BOUNDS,
            description="test",
            rule_ids=("A",),
            ticker="X",
            computed_sum=1.5,
        )


def test_contradiction_finding_sum_class_rejects_a_ticker() -> None:
    with pytest.raises(ValueError, match="must not name a single ticker"):
        ContradictionFinding(
            contradiction_class=ContradictionClass.SUM_OF_LOWER_BOUNDS_EXCEEDS_ONE,
            description="test",
            rule_ids=("A",),
            ticker="X",
            computed_sum=1.5,
        )


def test_contradiction_finding_sum_class_requires_a_computed_sum() -> None:
    with pytest.raises(ValueError, match="must carry a computed_sum"):
        ContradictionFinding(
            contradiction_class=ContradictionClass.SUM_OF_UPPER_BOUNDS_BELOW_ONE,
            description="test",
            rule_ids=("A",),
        )


# =============================================================================
# BUILD_BACKLOG.md ticket 3.7c revision -- RuleTickerNotInUniverse
# =============================================================================
#
# Same defect class as this module's earlier
# test_merged_position_bounds_raises_when_a_rule_names_a_ticker_absent_from_
# universe, proven directly against scan_for_contradictions too -- both
# public functions route through the same shared
# _validate_rules_reference_universe check.


def test_scan_for_contradictions_raises_when_a_rule_names_a_ticker_absent_from_universe() -> None:
    rule = MandateRule(
        id="MAX_TSLA", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="TSLA"
    )
    spec = MandateSpec(mandate_id="test-mandate", rules=(rule,))
    universe = ("AAPL", "MSFT")  # TSLA absent

    with pytest.raises(RuleTickerNotInUniverse, match="TSLA"):
        scan_for_contradictions(spec, universe)


# =============================================================================
# Regression guard: merged_position_bounds and the scan's own internal
# per-ticker merge must agree -- reviewer finding F1/F2 on this ticket's
# first round.
# =============================================================================
#
# `merged_position_bounds` (ticket 3.5) and `scan_for_contradictions`'s
# internal `_scan_inverted_bounds`/`_scan_sum_bounds` (this ticket, 3.7a)
# now both delegate their per-ticker max/min-with-default merge arithmetic
# to the single shared `_merge_one_ticker` primitive -- there is exactly
# one implementation of that arithmetic left in domain/mandate.py. This
# test is the permanent, concrete proof that the two public-facing
# call sites genuinely agree for a representative, non-trivial spec (a
# wildcard rule plus a specific-ticker rule that tightens one ticker
# further -- mirroring
# test_merged_bounds_specific_ticker_rule_tightens_one_tickers_upper_bound_further
# above), not merely an unstated assumption that "it must agree because
# it's the same code."


def test_merged_position_bounds_agrees_with_the_scans_own_internal_merge_per_ticker() -> None:
    """`merged_position_bounds` and `_merge_one_ticker` compute the identical `(lower, upper)`
    for every ticker under a wildcard-plus-specific-ticker-tightening MandateSpec.

    Hand check (same scenario as
    test_merged_bounds_specific_ticker_rule_tightens_one_tickers_upper_bound_further):
    wildcard MAX_POSITION=0.25 applies to every ticker; MAX_AAPL_TIGHTER=0.10 further
    tightens AAPL alone. No lower-bound rule exists, so every ticker's lower defaults to
    0.0. Expected per-ticker merge: AAPL -> (0.0, 0.10), MSFT -> (0.0, 0.25),
    GOOG -> (0.0, 0.25).
    """
    spec = MandateSpec(
        mandate_id="test-mandate",
        rules=(
            MandateRule(
                id="MAX_POSITION", type=RuleType.POSITION_UPPER_BOUND, limit=0.25, applies_to="*"
            ),
            MandateRule(
                id="MAX_AAPL_TIGHTER",
                type=RuleType.POSITION_UPPER_BOUND,
                limit=0.10,
                applies_to="AAPL",
            ),
        ),
    )
    universe = ("AAPL", "MSFT", "GOOG")
    expected = {
        "AAPL": (0.0, 0.10),
        "MSFT": (0.0, 0.25),
        "GOOG": (0.0, 0.25),
    }

    public_bounds = merged_position_bounds(spec, universe)

    for ticker in universe:
        scan_lower, _lower_winners, scan_upper, _upper_winners = _merge_one_ticker(
            spec, universe, ticker
        )
        scan_bound = (scan_lower, scan_upper)

        assert scan_bound == expected[ticker]
        assert public_bounds[ticker] == expected[ticker]
        assert public_bounds[ticker] == scan_bound
