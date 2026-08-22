"""Tests for BUILD_BACKLOG.md ticket 4.11 — `AssumptionsAndLimitations` (STAGE 8 EXPLAIN).

Acceptance criterion (verbatim): "Every disclosed value is read from the
same file the code reads."

See `domain/explanation.py`'s own ticket-4.11 design notes for the scope
decision this ticket made explicit: mandate rules are disclosed by
reference to a `MandateSpec` genuinely loaded from `config/mandates.yaml`
(the one category where "the same file" is literal); conventions and
data-quality thresholds are disclosed by direct Python-object reference to
`domain/conventions.py`'s `REGISTER` and the exact `QualityThresholds`
instance a run used — not yet YAML-sourced, and `limitations` says so.

This file's job is to prove the "cannot drift" claim is genuine, not
merely asserted: changing the actual underlying source (the YAML file on
disk, or which `Convention`/`QualityThresholds` object is passed in)
changes what `AssumptionsAndLimitations` discloses.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from portfolio_decision_engine.adapters.mandates import load_mandate
from portfolio_decision_engine.domain.conventions import (
    REGISTER,
    TRADING_DAYS,
    Convention,
)
from portfolio_decision_engine.domain.explanation import (
    DEFAULT_ASSUMPTIONS_AND_LIMITATIONS_NOTES,
    AssumptionsAndLimitations,
    assemble_assumptions_and_limitations,
)
from portfolio_decision_engine.domain.mandate import MandateRule, MandateSpec, RuleType
from portfolio_decision_engine.domain.quality import QualityThresholds

# =============================================================================
# Mandate rules — genuinely read from a real file on disk, via the same
# loader (`adapters.mandates.load_mandate`) production code uses.
# =============================================================================


def _single_rule_mandate(mandate_id: str = "m") -> MandateSpec:
    """A minimal, one-rule `MandateSpec` -- shared by tests below that don't care about the
    mandate's own content, only that `assemble_assumptions_and_limitations` requires one."""
    rule = MandateRule(id="R", type=RuleType.POSITION_UPPER_BOUND, limit=1.0, applies_to="*")
    return MandateSpec(mandate_id=mandate_id, rules=(rule,))


def _write_mandates_yaml(directory: Path, position_upper_bound_limit: float) -> Path:
    config_path = directory / "mandates.yaml"
    config_path.write_text(
        "mandates:\n"
        "  test-mandate-v1:\n"
        "    rules:\n"
        "      - id: MAX_POSITION\n"
        "        type: position_upper_bound\n"
        f"        limit: {position_upper_bound_limit}\n"
        "        applies_to: \"*\"\n",
        encoding="utf-8",
    )
    return config_path


def test_mandate_disclosure_changes_when_the_underlying_yaml_file_on_disk_changes(
    tmp_path: Path,
) -> None:
    """Changing config/mandates.yaml's own limit value changes the disclosed mandate rule.

    This is the literal, file-based half of the AC: `load_mandate` is the
    exact function production code (`RunContext.mandate`, via
    `adapters/mandates.py`) uses to read `config/mandates.yaml` — there is
    no second, independently-maintained disclosure value here.
    """
    config_path = _write_mandates_yaml(tmp_path, position_upper_bound_limit=0.25)
    spec_v1 = load_mandate("test-mandate-v1", config_path)
    disclosure_v1 = assemble_assumptions_and_limitations(
        risk_free_rate=0.02,
        quality_thresholds=QualityThresholds(),
        mandate=spec_v1,
        mandate_rule_digest="digest-v1",
    )
    assert disclosure_v1.mandate.rules[0].limit == 0.25

    config_path = _write_mandates_yaml(tmp_path, position_upper_bound_limit=0.40)
    spec_v2 = load_mandate("test-mandate-v1", config_path)
    disclosure_v2 = assemble_assumptions_and_limitations(
        risk_free_rate=0.02,
        quality_thresholds=QualityThresholds(),
        mandate=spec_v2,
        mandate_rule_digest="digest-v2",
    )
    assert disclosure_v2.mandate.rules[0].limit == 0.40
    assert disclosure_v1.mandate.rules[0].limit == 0.25  # v1's own object is unaffected


def test_mandate_disclosure_is_the_same_object_load_mandate_returned_not_a_copy(
    tmp_path: Path,
) -> None:
    """`AssumptionsAndLimitations.mandate` is the identical `MandateSpec` object `load_mandate`
    produced — proof there is no re-typed/re-serialised intermediate copy that could drift."""
    config_path = _write_mandates_yaml(tmp_path, position_upper_bound_limit=0.30)
    spec = load_mandate("test-mandate-v1", config_path)

    disclosure = assemble_assumptions_and_limitations(
        risk_free_rate=0.02,
        quality_thresholds=QualityThresholds(),
        mandate=spec,
        mandate_rule_digest="digest",
    )

    assert disclosure.mandate is spec


def test_the_real_committed_config_mandates_yaml_loads_and_discloses_balanced_mandate_v1() -> (
    None
):
    """The actual, committed `config/mandates.yaml` (not a fixture) round-trips through
    disclosure."""
    spec = load_mandate("balanced-mandate-v1")

    disclosure = assemble_assumptions_and_limitations(
        risk_free_rate=0.02,
        quality_thresholds=QualityThresholds(),
        mandate=spec,
        mandate_rule_digest="digest",
    )

    assert disclosure.mandate.mandate_id == "balanced-mandate-v1"
    rule_ids = sorted(rule.id for rule in disclosure.mandate.rules)
    assert rule_ids == ["MAX_POSITION", "MIN_POSITION"]
    max_rule = next(rule for rule in disclosure.mandate.rules if rule.id == "MAX_POSITION")
    assert max_rule.type is RuleType.POSITION_UPPER_BOUND
    assert max_rule.limit == 0.25


# =============================================================================
# Conventions — disclosed by direct Python-object reference to
# domain/conventions.py's REGISTER (not yet YAML-sourced; see limitations).
# =============================================================================


def test_convention_disclosure_defaults_to_the_real_register_by_identity() -> None:
    """With no `conventions=` override, the disclosed tuple IS `domain.conventions.REGISTER` —
    the exact same objects every analytics/optimizer module imports, not a copy."""
    disclosure = assemble_assumptions_and_limitations(
        risk_free_rate=0.02,
        quality_thresholds=QualityThresholds(),
        mandate=_single_rule_mandate(),
        mandate_rule_digest="digest",
    )

    assert disclosure.conventions is REGISTER
    assert TRADING_DAYS in disclosure.conventions
    trading_days_disclosed = next(c for c in disclosure.conventions if c.id == "TRADING_DAYS")
    assert trading_days_disclosed.value == 252
    assert trading_days_disclosed is TRADING_DAYS


def test_convention_disclosure_changes_when_a_different_convention_set_is_passed() -> None:
    """Disclosure reads whatever `Convention` objects it is given — proving it is a live
    reference, not a value baked in at import time."""
    substituted_trading_days = Convention(
        id="TRADING_DAYS",
        name="Annualisation factor",
        definition="999",
        where_used="test",
        value=999,
    )
    custom_register = (substituted_trading_days,)

    disclosure = assemble_assumptions_and_limitations(
        risk_free_rate=0.02,
        quality_thresholds=QualityThresholds(),
        mandate=_single_rule_mandate(),
        mandate_rule_digest="digest",
        conventions=custom_register,
    )

    assert disclosure.conventions is custom_register
    assert disclosure.conventions[0].value == 999
    # And the real register's own TRADING_DAYS is untouched by this.
    assert TRADING_DAYS.value == 252


# =============================================================================
# Data-quality thresholds — disclosed by direct object reference to the
# exact QualityThresholds instance a run used (not yet YAML-sourced).
# =============================================================================


def test_threshold_disclosure_is_the_exact_instance_passed_in_not_a_fresh_default() -> None:
    """Two distinct `QualityThresholds` instances produce two distinct disclosed values —
    proof this is read from the run's own instance, not a hardcoded default."""
    strict = QualityThresholds(fail_coverage_ratio=0.77, warn_coverage_ratio=0.88)
    lenient = QualityThresholds(fail_coverage_ratio=0.10, warn_coverage_ratio=0.20)
    mandate = _single_rule_mandate()

    strict_disclosure = assemble_assumptions_and_limitations(
        risk_free_rate=0.02, quality_thresholds=strict, mandate=mandate, mandate_rule_digest="d"
    )
    lenient_disclosure = assemble_assumptions_and_limitations(
        risk_free_rate=0.02, quality_thresholds=lenient, mandate=mandate, mandate_rule_digest="d"
    )

    assert strict_disclosure.quality_thresholds is strict
    assert strict_disclosure.quality_thresholds.fail_coverage_ratio == 0.77
    assert lenient_disclosure.quality_thresholds is lenient
    assert lenient_disclosure.quality_thresholds.fail_coverage_ratio == 0.10


# =============================================================================
# Risk-free rate, mandate_rule_digest — pass-through run-time values
# =============================================================================


def test_risk_free_rate_disclosure_is_exactly_the_value_supplied() -> None:
    mandate = _single_rule_mandate()
    disclosure = assemble_assumptions_and_limitations(
        risk_free_rate=0.0347,
        quality_thresholds=QualityThresholds(),
        mandate=mandate,
        mandate_rule_digest="d",
    )
    assert disclosure.risk_free_rate == 0.0347


def test_mandate_rule_digest_disclosure_is_exactly_the_digest_supplied_not_recomputed() -> None:
    mandate = _single_rule_mandate()
    disclosure = assemble_assumptions_and_limitations(
        risk_free_rate=0.02,
        quality_thresholds=QualityThresholds(),
        mandate=mandate,
        mandate_rule_digest="already-computed-by-check-mandate",
    )
    assert disclosure.mandate_rule_digest == "already-computed-by-check-mandate"


# =============================================================================
# limitations — honest, non-empty, present by default
# =============================================================================


def test_default_limitations_disclose_that_conventions_and_thresholds_yaml_do_not_exist_yet() -> (
    None
):
    mandate = _single_rule_mandate()
    disclosure = assemble_assumptions_and_limitations(
        risk_free_rate=0.02,
        quality_thresholds=QualityThresholds(),
        mandate=mandate,
        mandate_rule_digest="d",
    )

    assert disclosure.limitations == DEFAULT_ASSUMPTIONS_AND_LIMITATIONS_NOTES
    joined = " ".join(disclosure.limitations)
    assert "config/conventions.yaml" in joined
    assert "config/thresholds.yaml" in joined
    assert "does not exist yet" in joined
    assert "config/mandates.yaml" in joined
    assert "load_mandate" in joined


# =============================================================================
# Construction invariants
# =============================================================================


def test_construction_rejects_empty_conventions() -> None:
    with pytest.raises(ValueError, match="conventions"):
        AssumptionsAndLimitations(
            conventions=(),
            risk_free_rate=0.02,
            quality_thresholds=QualityThresholds(),
            mandate=_single_rule_mandate(),
            mandate_rule_digest="d",
            limitations=("something",),
        )


def test_construction_rejects_empty_mandate_rule_digest() -> None:
    with pytest.raises(ValueError, match="mandate_rule_digest"):
        AssumptionsAndLimitations(
            conventions=REGISTER,
            risk_free_rate=0.02,
            quality_thresholds=QualityThresholds(),
            mandate=_single_rule_mandate(),
            mandate_rule_digest="   ",
            limitations=("something",),
        )


def test_construction_rejects_empty_limitations() -> None:
    with pytest.raises(ValueError, match="limitations"):
        AssumptionsAndLimitations(
            conventions=REGISTER,
            risk_free_rate=0.02,
            quality_thresholds=QualityThresholds(),
            mandate=_single_rule_mandate(),
            mandate_rule_digest="d",
            limitations=(),
        )
