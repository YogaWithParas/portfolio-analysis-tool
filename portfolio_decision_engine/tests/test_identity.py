"""Tests for BUILD_BACKLOG.md ticket 4.4a -- `analysis_fingerprint`.

Acceptance criterion (verbatim): "Identical semantic inputs -> identical
fingerprint; changing any one input changes it".

TECH_SPEC.md §6.1's seven semantic inputs are `portfolio_holdings`,
`mandate_id`, `mandate_rule_digest`, `as_of`, `lookback`, `config_version`,
`code_version`, `seed`. The two clauses of the acceptance criterion are
tested separately below:

  - "Identical semantic inputs -> identical fingerprint" --
    `test_identical_semantic_inputs_produce_identical_fingerprint*`.
  - "changing any one input changes it" -- one dedicated test per one of
    the seven semantic inputs, under "EACH OF THE SEVEN INPUTS CHANGES
    THE FINGERPRINT" below.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from portfolio_decision_engine.domain.mandate import MandateRule, MandateSpec, RuleType
from portfolio_decision_engine.domain.portfolio import Weights
from portfolio_decision_engine.pipeline import identity as identity_module
from portfolio_decision_engine.pipeline.context import RunContext
from portfolio_decision_engine.pipeline.identity import analysis_fingerprint, execution_id


def _rule() -> MandateRule:
    return MandateRule(
        id="MAX_AAPL", type=RuleType.POSITION_UPPER_BOUND, limit=0.5, applies_to="AAPL"
    )


def _mandate(
    rule: MandateRule | None = None, mandate_id: str = "balanced-mandate-v1"
) -> MandateSpec:
    return MandateSpec(mandate_id=mandate_id, rules=(rule or _rule(),))


def _weights(values: dict[str, float] | None = None) -> Weights:
    return Weights(values or {"AAPL": 0.4, "MSFT": 0.6})


def _context(
    *,
    portfolio: Weights | None = None,
    mandate: MandateSpec | None = None,
    as_of: date = date(2024, 1, 15),
    lookback: timedelta = timedelta(days=365),
    config_version: str = "config-v1",
    code_version: str = "abc123",
    seed: int = 42,
) -> RunContext:
    return RunContext(
        portfolio=portfolio if portfolio is not None else _weights(),
        mandate=mandate if mandate is not None else _mandate(),
        as_of=as_of,
        lookback=lookback,
        config_version=config_version,
        code_version=code_version,
        seed=seed,
    )


# =============================================================================
# BASIC SHAPE
# =============================================================================


def test_analysis_fingerprint_is_a_12_character_hex_string() -> None:
    """TECH_SPEC.md §6.1's own `[:12]` truncation of a sha256 hex digest."""
    fingerprint = analysis_fingerprint(_context())

    assert len(fingerprint) == 12
    assert all(c in "0123456789abcdef" for c in fingerprint)


def test_analysis_fingerprint_is_deterministic_across_repeated_calls() -> None:
    """Calling twice on the same `RunContext` gives the same fingerprint."""
    context = _context()

    assert analysis_fingerprint(context) == analysis_fingerprint(context)


# =============================================================================
# CLAUSE 1 OF THE ACCEPTANCE CRITERION -- identical inputs -> identical fingerprint
# =============================================================================


def test_identical_semantic_inputs_produce_identical_fingerprint() -> None:
    """Two independently-built `RunContext`s with the same content produce the same fingerprint."""
    context_a = _context()
    context_b = _context()

    assert analysis_fingerprint(context_a) == analysis_fingerprint(context_b)


def test_identical_fingerprint_survives_different_weights_construction_order() -> None:
    """`Weights` built from the same content in different dict-literal order still matches.

    `Weights.tickers` is always sorted regardless of construction order
    (TECH_SPEC.md §7), so this proves the fingerprint's own portfolio
    serialisation is genuinely order-independent, not merely "usually
    matches because dict order happened to agree."
    """
    weights_a = Weights({"AAPL": 0.4, "MSFT": 0.6})
    weights_b = Weights({"MSFT": 0.6, "AAPL": 0.4})

    fingerprint_a = analysis_fingerprint(_context(portfolio=weights_a))
    fingerprint_b = analysis_fingerprint(_context(portfolio=weights_b))

    assert fingerprint_a == fingerprint_b


def test_identical_fingerprint_survives_different_mandate_rules_construction_order() -> None:
    """A `MandateSpec` with the same rules in a different tuple order still matches.

    `mandate_rule_digest` (reused, not reimplemented, by
    `analysis_fingerprint`) sorts its own rule representations, per its
    own docstring -- this proves that order-insensitivity actually reaches
    the fingerprint.
    """
    rule_a = MandateRule(
        id="MAX_AAPL", type=RuleType.POSITION_UPPER_BOUND, limit=0.5, applies_to="AAPL"
    )
    rule_b = MandateRule(
        id="MIN_MSFT", type=RuleType.POSITION_LOWER_BOUND, limit=0.1, applies_to="MSFT"
    )

    mandate_a = MandateSpec(mandate_id="balanced-mandate-v1", rules=(rule_a, rule_b))
    mandate_b = MandateSpec(mandate_id="balanced-mandate-v1", rules=(rule_b, rule_a))

    fingerprint_a = analysis_fingerprint(_context(mandate=mandate_a))
    fingerprint_b = analysis_fingerprint(_context(mandate=mandate_b))

    assert fingerprint_a == fingerprint_b


# =============================================================================
# CLAUSE 2 OF THE ACCEPTANCE CRITERION -- changing any one input changes it
# =============================================================================


def test_changing_portfolio_holdings_changes_the_fingerprint() -> None:
    baseline = analysis_fingerprint(_context())
    changed = analysis_fingerprint(_context(portfolio=_weights({"AAPL": 0.5, "MSFT": 0.5})))

    assert baseline != changed


def test_changing_mandate_id_changes_the_fingerprint() -> None:
    baseline = analysis_fingerprint(_context())
    changed = analysis_fingerprint(_context(mandate=_mandate(mandate_id="growth-mandate-v1")))

    assert baseline != changed


def test_changing_mandate_rule_content_changes_the_fingerprint() -> None:
    """`mandate_id` held fixed; only a rule's `limit` (hence `mandate_rule_digest`) changes."""
    baseline = analysis_fingerprint(_context())
    changed_rule = MandateRule(
        id="MAX_AAPL", type=RuleType.POSITION_UPPER_BOUND, limit=0.9, applies_to="AAPL"
    )
    changed = analysis_fingerprint(_context(mandate=_mandate(rule=changed_rule)))

    assert baseline != changed


def test_changing_as_of_changes_the_fingerprint() -> None:
    baseline = analysis_fingerprint(_context())
    changed = analysis_fingerprint(_context(as_of=date(2024, 2, 15)))

    assert baseline != changed


def test_changing_lookback_changes_the_fingerprint() -> None:
    baseline = analysis_fingerprint(_context())
    changed = analysis_fingerprint(_context(lookback=timedelta(days=180)))

    assert baseline != changed


def test_changing_config_version_changes_the_fingerprint() -> None:
    baseline = analysis_fingerprint(_context())
    changed = analysis_fingerprint(_context(config_version="config-v2"))

    assert baseline != changed


def test_changing_code_version_changes_the_fingerprint() -> None:
    baseline = analysis_fingerprint(_context())
    changed = analysis_fingerprint(_context(code_version="def456"))

    assert baseline != changed


def test_changing_seed_changes_the_fingerprint() -> None:
    baseline = analysis_fingerprint(_context())
    changed = analysis_fingerprint(_context(seed=43))

    assert baseline != changed


# =============================================================================
# BUILD_BACKLOG.md ticket 4.4b -- `execution_id`
# =============================================================================
#
# Acceptance criterion (verbatim): "Two executions of the same analysis have
# different execution ids".

_ULID_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def test_two_calls_to_execution_id_return_different_values() -> None:
    """The acceptance criterion's own literal claim."""
    first = execution_id()
    second = execution_id()

    assert first != second


def test_execution_id_is_a_26_character_crockford_base32_string() -> None:
    identifier = execution_id()

    assert len(identifier) == 26
    assert all(c in _ULID_ALPHABET for c in identifier)


def test_1000_execution_ids_generated_in_a_tight_loop_contain_no_duplicates() -> None:
    """Practical collision-resistance sanity check, not a formal proof."""
    identifiers = [execution_id() for _ in range(1000)]

    assert len(set(identifiers)) == 1000


def test_execution_ids_sort_lexicographically_by_generation_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ULIDs are lexicographically sortable by generation time (ULID spec).

    The millisecond clock is patched via the module-private `_now_ms` seam
    (see `pipeline/identity.py`'s own docstring, "an injectable, module-
    private clock") rather than `time.sleep`, so this is fast and
    deterministic rather than depending on real elapsed wall-clock time.
    """
    monkeypatch.setattr(identity_module, "_now_ms", lambda: 1_000_000)
    earlier = execution_id()

    monkeypatch.setattr(identity_module, "_now_ms", lambda: 2_000_000)
    later = execution_id()

    assert earlier < later


def test_execution_ids_from_the_same_millisecond_still_differ(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Same-millisecond calls are distinguished by their 80 bits of randomness."""
    monkeypatch.setattr(identity_module, "_now_ms", lambda: 1_000_000)

    first = execution_id()
    second = execution_id()

    assert first != second
    assert first[:10] == second[:10]  # same timestamp part
    assert first[10:] != second[10:]  # different randomness part
