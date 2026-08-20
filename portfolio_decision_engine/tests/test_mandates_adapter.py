"""Tests for BUILD_BACKLOG.md ticket 3.2 -- `adapters/mandates.py` `load_mandate`.

Acceptance criterion (verbatim): "`balanced-mandate-v1` loads; unknown ids
`FAIL` at INGEST; the digest is stable."

This file covers the file-I/O half of the ticket: reading a real
`config/mandates.yaml`-shaped file from disk. See `test_mandate.py` for
the pure-parser and digest tests, which never touch a real file.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from portfolio_decision_engine.adapters.mandates import (
    DEFAULT_MANDATES_CONFIG_PATH,
    MalformedMandatesConfigFileError,
    UnknownMandateError,
    load_mandate,
)
from portfolio_decision_engine.domain.mandate import (
    WILDCARD_SCOPE,
    RuleType,
    mandate_rule_digest,
)

# =============================================================================
# 1. `balanced-mandate-v1` loads from the real, committed config/mandates.yaml
#    -- the acceptance criterion's own witness.
# =============================================================================


def test_balanced_mandate_v1_loads_from_the_real_committed_config_file() -> None:
    """Loading `balanced-mandate-v1` from the real committed file produces exactly
    the two rules TECH_SPEC.md §3.3's own example shows.
    """
    spec = load_mandate("balanced-mandate-v1")

    assert spec.mandate_id == "balanced-mandate-v1"
    assert len(spec.rules) == 2

    by_id = {rule.id: rule for rule in spec.rules}
    assert set(by_id) == {"MAX_POSITION", "MIN_POSITION"}

    max_rule = by_id["MAX_POSITION"]
    assert max_rule.type is RuleType.POSITION_UPPER_BOUND
    assert max_rule.limit == pytest.approx(0.25)
    assert max_rule.applies_to == WILDCARD_SCOPE

    min_rule = by_id["MIN_POSITION"]
    assert min_rule.type is RuleType.POSITION_LOWER_BOUND
    assert min_rule.limit == pytest.approx(0.00)
    assert min_rule.applies_to == WILDCARD_SCOPE


def test_default_mandates_config_path_points_at_the_committed_file() -> None:
    """`DEFAULT_MANDATES_CONFIG_PATH` resolves to the real, committed `config/mandates.yaml`."""
    assert DEFAULT_MANDATES_CONFIG_PATH.name == "mandates.yaml"
    assert DEFAULT_MANDATES_CONFIG_PATH.parent.name == "config"
    assert DEFAULT_MANDATES_CONFIG_PATH.is_file()


# =============================================================================
# 2. Unknown mandate id raises, never silently returns None/empty
# =============================================================================


def test_load_mandate_raises_unknown_mandate_error_for_unrecognised_id() -> None:
    with pytest.raises(UnknownMandateError, match="not-a-real-mandate-id"):
        load_mandate("not-a-real-mandate-id")


def test_unknown_mandate_error_names_the_requested_id_and_available_ids(tmp_path: Path) -> None:
    """The error message names both the requested id and every id that IS available."""
    config = tmp_path / "mandates.yaml"
    config.write_text(
        "mandates:\n"
        "  balanced-mandate-v1:\n"
        "    rules:\n"
        "      - id: MAX_POSITION\n"
        "        type: position_upper_bound\n"
        "        limit: 0.25\n"
        '        applies_to: "*"\n',
        encoding="utf-8",
    )

    with pytest.raises(UnknownMandateError) as exc_info:
        load_mandate("does-not-exist", config_path=config)

    message = str(exc_info.value)
    assert "does-not-exist" in message
    assert "balanced-mandate-v1" in message


# =============================================================================
# 3. Loading from a tmp_path-written file (real file I/O, separate from the
#    committed config) exercises the adapter's own read/parse path directly.
# =============================================================================


def test_load_mandate_reads_a_tmp_path_written_yaml_file(tmp_path: Path) -> None:
    config = tmp_path / "mandates.yaml"
    config.write_text(
        "mandates:\n"
        "  test-mandate:\n"
        "    rules:\n"
        "      - id: MAX_AAPL\n"
        "        type: position_upper_bound\n"
        "        limit: 0.4\n"
        "        applies_to: AAPL\n",
        encoding="utf-8",
    )

    spec = load_mandate("test-mandate", config_path=config)

    assert spec.mandate_id == "test-mandate"
    assert len(spec.rules) == 1
    rule = spec.rules[0]
    assert rule.id == "MAX_AAPL"
    assert rule.type is RuleType.POSITION_UPPER_BOUND
    assert rule.limit == pytest.approx(0.4)
    assert rule.applies_to == "AAPL"


def test_load_mandate_accepts_a_string_config_path(tmp_path: Path) -> None:
    """`config_path` accepts a plain string, not only a `Path`."""
    config = tmp_path / "mandates.yaml"
    config.write_text(
        "mandates:\n"
        "  test-mandate:\n"
        "    rules:\n"
        "      - id: MIN_POSITION\n"
        "        type: position_lower_bound\n"
        "        limit: 0.0\n"
        '        applies_to: "*"\n',
        encoding="utf-8",
    )

    spec = load_mandate("test-mandate", config_path=str(config))

    assert spec.mandate_id == "test-mandate"


# =============================================================================
# 4. Malformed YAML file / missing top-level shape does not crash uninformatively
# =============================================================================


def test_load_mandate_raises_for_unparseable_yaml(tmp_path: Path) -> None:
    config = tmp_path / "mandates.yaml"
    # Deliberately broken YAML: unmatched flow mapping, unparseable.
    config.write_text("mandates: [unclosed\n", encoding="utf-8")

    with pytest.raises(MalformedMandatesConfigFileError):
        load_mandate("balanced-mandate-v1", config_path=config)


def test_load_mandate_raises_when_top_level_mandates_key_is_missing(tmp_path: Path) -> None:
    config = tmp_path / "mandates.yaml"
    config.write_text("not_mandates:\n  foo: bar\n", encoding="utf-8")

    with pytest.raises(MalformedMandatesConfigFileError, match="mandates"):
        load_mandate("balanced-mandate-v1", config_path=config)


def test_load_mandate_raises_when_config_file_does_not_exist(tmp_path: Path) -> None:
    missing_path = tmp_path / "does-not-exist.yaml"

    with pytest.raises(MalformedMandatesConfigFileError):
        load_mandate("balanced-mandate-v1", config_path=missing_path)


def test_load_mandate_raises_when_mandates_section_is_not_a_mapping(tmp_path: Path) -> None:
    config = tmp_path / "mandates.yaml"
    config.write_text("mandates:\n  - not\n  - a\n  - mapping\n", encoding="utf-8")

    with pytest.raises(MalformedMandatesConfigFileError, match="mapping"):
        load_mandate("balanced-mandate-v1", config_path=config)


# =============================================================================
# 5. Digest stability across a real file load vs. direct construction
#    (see test_mandate.py for the full digest-derivation test suite; this
#    proves the adapter's own load path produces a spec whose digest agrees
#    with directly-constructed, content-identical rules).
# =============================================================================


def test_digest_of_the_real_loaded_balanced_mandate_matches_direct_construction() -> None:
    from portfolio_decision_engine.domain.mandate import MandateRule, MandateSpec

    loaded_spec = load_mandate("balanced-mandate-v1")

    directly_built_spec = MandateSpec(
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

    assert mandate_rule_digest(loaded_spec) == mandate_rule_digest(directly_built_spec)
