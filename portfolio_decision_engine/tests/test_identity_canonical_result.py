"""Tests for BUILD_BACKLOG.md ticket 4.4c -- `CanonicalAnalyticalResult` + `result_digest`.

Acceptance criterion (verbatim): "A test enumerates the canonical structure
and asserts no operational field is present".

Additive-only, per this ticket's own instructions: does not touch
`tests/test_identity.py`'s existing `analysis_fingerprint`/`execution_id`
tests. Every `CanonicalAnalyticalResult` used below is built from a real,
complete `run_full_pipeline` run against `FixtureProvider`'s committed
`sample-balanced` panel and `balanced-mandate-v1` -- the same fixture and
composition-root call `tests/test_stages.py`'s own flagship end-to-end test
uses -- rather than a hand-constructed fake, per this ticket's own
instructions.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from pathlib import Path

from portfolio_decision_engine.adapters.cache import CachingPriceProvider
from portfolio_decision_engine.adapters.fixtures import FixtureProvider
from portfolio_decision_engine.domain.analytics import CovarianceMatrix, ExpectedReturns
from portfolio_decision_engine.domain.market_data import PriceProvider
from portfolio_decision_engine.domain.optimizer import Objective
from portfolio_decision_engine.domain.quality import CHECK_CACHE_NOT_STALE, CheckStatus
from portfolio_decision_engine.pipeline import identity as identity_module
from portfolio_decision_engine.pipeline.identity import (
    CanonicalAnalyticalResult,
    build_canonical_analytical_result,
    result_digest,
)
from portfolio_decision_engine.pipeline.stages import FullRunResult, run_full_pipeline

_TICKERS = ("SYNA", "SYNB", "SYNC", "SYND", "SYNE", "SYNF", "SYNG", "SYNH", "SYNI")


def _csv_text(first_weight: float) -> str:
    """A CSV over `_TICKERS` with `first_weight` on SYNA, the remainder split evenly.

    `first_weight=0.30` reproduces `tests/test_stages.py`'s own flagship
    happy-path weights exactly (SYNA overweight, breaching balanced-
    mandate-v1's 25% MAX_POSITION cap, current-portfolio side only).
    `first_weight=0.20` is a second, fully mandate-compliant portfolio
    (every ticker <= 25%) used for the "changing a semantic input changes
    result_digest" test below -- still a real, complete eight-stage run,
    just over different (also real) portfolio weights.
    """
    remaining = (1.0 - first_weight) / (len(_TICKERS) - 1)
    rows = [f"{_TICKERS[0]},{first_weight}"] + [
        f"{ticker},{remaining}" for ticker in _TICKERS[1:]
    ]
    return "ticker,weight\n" + "\n".join(rows) + "\n"


def _run_with_provider(provider: PriceProvider, first_weight: float = 0.30) -> FullRunResult:
    """Run the real pipeline end-to-end against an arbitrary `PriceProvider`.

    `provider` is deliberately a parameter, not hardcoded to
    `FixtureProvider()` -- `_build_result` (below) always passes a bare
    `FixtureProvider()`, but `adapters/cache.py`'s `CachingPriceProvider`
    (ticket 2.4, already built) is an equally valid `PriceProvider` this
    same composition root already accepts today, and the F1 revision's own
    cache-age tests below need to inject it.
    """
    run = run_full_pipeline(
        csv_text=_csv_text(first_weight),
        mandate_id="balanced-mandate-v1",
        as_of=date(2022, 12, 30),
        lookback=timedelta(days=365 * 3),
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=provider,
        risk_free_rate=0.02,
        objective=Objective.MAX_SHARPE,
    )
    assert run.context is not None, "the fixture run unexpectedly halted at INGEST"
    assert run.outcome.halted is False, "the fixture run unexpectedly halted"
    return run


def _build_result(first_weight: float = 0.30) -> CanonicalAnalyticalResult:
    """Run the real pipeline end-to-end (against a bare `FixtureProvider`) and assemble
    its `CanonicalAnalyticalResult`."""
    run = _run_with_provider(FixtureProvider(), first_weight)
    assert run.context is not None
    return build_canonical_analytical_result(run.context, run.artifacts)


# =============================================================================
# THE ACCEPTANCE CRITERION, LITERALLY
# =============================================================================

# The six operational categories TECH_SPEC.md §6.2's own "Outside" list
# names verbatim: "Wall-clock timestamps of any kind"; "Data retrieval
# time; cache hit/miss; cache age"; "Stage durations and total run
# duration"; "execution_id"; "Host, process and environment identifiers".
_OPERATIONAL_FIELD_NAME_SUBSTRINGS = (
    "timestamp",
    "retrieval",
    "cache_hit",
    "cache_age",
    "duration",
    "execution_id",
    "host",
    "process",
    "environment",
)


def _walk_field_names(value: object, seen: set[int] | None = None) -> set[str]:
    """Recursively collect every dataclass field name AND every string `Mapping` key
    reachable from `value`.

    Recurses through nested dataclasses, tuples/lists of dataclasses, and
    `Mapping`s whose values are dataclasses -- "every nested dataclass,
    tuple-of-dataclass, and mapping-of-dataclass field", per this ticket's
    own test brief. `seen` (by `id()`) guards against revisiting the exact
    same object twice.

    **Revision 2**: also collects every `Mapping`'s own string keys (e.g.
    `CheckResult.measured_value`'s keys) into the same name set, not only
    the field names of dataclasses reached *through* a mapping's values.
    Revision 1 only inspected `Mapping.values()`, so an operational-
    looking dict key that is not itself a dataclass field name --
    `domain/quality.py`'s `check_cache_not_stale` keys its single
    `measured_value` entry `"cache_age_seconds"`, a plain `str` key, never
    a `dataclasses.Field` -- slipped past this walk entirely. See
    `pipeline/identity.py`'s own "Design: every other domain type used
    here is already purely semantic, EXCEPT one" docstring section for the
    full incident writeup and the production-side fix
    (`_strip_operational_measured_value_entries`).

    Deliberately walks a real, already-constructed object's *runtime*
    values (`dataclasses.fields()` + `getattr`), not static type
    annotations -- `identity.py`'s `from __future__ import annotations`
    means annotations are unevaluated strings at import time, so a
    type-annotation-based walk would not reliably work here; a
    value-based walk does not depend on that at all.
    """
    if seen is None:
        seen = set()
    names: set[str] = set()

    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        if id(value) in seen:
            return names
        seen.add(id(value))
        for field in dataclasses.fields(value):
            names.add(field.name)
            names |= _walk_field_names(getattr(value, field.name), seen)
    elif isinstance(value, Mapping):
        for key, entry in value.items():
            if isinstance(key, str):
                names.add(key)
            names |= _walk_field_names(entry, seen)
    elif isinstance(value, (tuple, list)):
        for item in value:
            names |= _walk_field_names(item, seen)

    return names


def test_canonical_analytical_result_carries_no_operational_field_name() -> None:
    """The acceptance criterion's own literal claim.

    Walks every dataclass field name reachable from a real
    `CanonicalAnalyticalResult` and asserts none of them contains any of
    the six named operational categories.
    """
    result = _build_result()

    field_names = _walk_field_names(result)

    for field_name in field_names:
        for forbidden_substring in _OPERATIONAL_FIELD_NAME_SUBSTRINGS:
            assert forbidden_substring not in field_name.lower(), (
                f"field {field_name!r} looks operational (matches "
                f"{forbidden_substring!r}) and must not appear anywhere in "
                "CanonicalAnalyticalResult's structure"
            )


def test_canonical_analytical_result_field_walk_is_genuinely_exhaustive() -> None:
    """Proves the walk above is not vacuous -- it reaches deeply-nested field names.

    Not just `CanonicalAnalyticalResult`'s own top-level field names, but
    field names nested two and three levels down, inside tuple-of-dataclass
    and dataclass-of-dataclass structures.
    """
    result = _build_result()

    field_names = _walk_field_names(result)

    assert "stage_results" in field_names  # CanonicalAnalyticalResult's own field
    assert "detail" in field_names  # StageResult.detail, one level down
    assert "direction" in field_names  # Trade.direction, nested inside TradeList.trades
    assert "rule_id" in field_names  # RuleEvaluation.rule_id, nested inside ComplianceReport
    assert "affected_tickers" in field_names  # CheckResult/RuleEvaluation.affected_tickers
    assert "coverage_ratio" in field_names  # TickerCoverage.coverage_ratio


def test_walk_field_names_also_catches_an_operational_looking_mapping_key() -> None:
    """Direct proof that `_walk_field_names` (revision 2) inspects `Mapping` keys too.

    Revision 1 of this walk only recursed into `Mapping.values()`, so a
    plain `str` dict key that is itself operational-looking (never a
    `dataclasses.Field`) would not have been caught by
    `test_canonical_analytical_result_carries_no_operational_field_name`
    above. This is a minimal, hand-built proof the walker itself now
    catches that shape, independent of whatever production data happens
    to be present in any one `CanonicalAnalyticalResult`.
    """
    names = _walk_field_names({"cache_age_seconds": 123.0})

    assert "cache_age_seconds" in names


# =============================================================================
# F1 (reviewer finding, ticket 4.4c revision): a real `CachingPriceProvider`
# must not leak `cache_age`/`cache_hit` into `result_digest`.
# =============================================================================
#
# `domain/quality.py`'s `check_cache_not_stale` -- one of the six checks
# `run_registered_checks` always runs -- reports a real, wall-clock-derived
# `measured_value["cache_age_seconds"]` whenever the run's `PriceProvider`
# populates `DataProvenance.cache_hit`/`.cache_age` at all.
# `adapters/cache.py`'s `CachingPriceProvider` (ticket 2.4, already built)
# is a fully valid `provider=` argument to `run_full_pipeline` today, not a
# hypothetical future case -- these tests wire a real one through the real
# composition root, per `tests/test_cache.py`'s own established
# `CachingPriceProvider(wrapped, cache_dir=tmp_path, clock=...)` pattern.


def test_result_digest_is_insensitive_to_real_cache_age_via_caching_price_provider(
    tmp_path: Path,
) -> None:
    """A cold cache miss and a later warm cache hit of the identical semantic request
    must produce the same `result_digest`, even though their real, wall-clock-derived
    `cache_age` genuinely differs."""
    cold_provider = CachingPriceProvider(
        FixtureProvider(), cache_dir=tmp_path, clock=lambda: datetime(2024, 1, 1, 12, 0, 0)
    )
    cold_run = _run_with_provider(cold_provider)
    assert cold_run.context is not None

    warm_provider = CachingPriceProvider(
        FixtureProvider(), cache_dir=tmp_path, clock=lambda: datetime(2024, 1, 1, 13, 0, 0)
    )
    warm_run = _run_with_provider(warm_provider)
    assert warm_run.context is not None

    # Sanity check: the two runs' STAGE 2 inputs genuinely, operationally
    # differ -- this is not a vacuous comparison of two identical runs.
    assert cold_run.artifacts.price_history is not None
    assert warm_run.artifacts.price_history is not None
    cold_provenance = cold_run.artifacts.price_history.provenance
    warm_provenance = warm_run.artifacts.price_history.provenance
    assert cold_provenance.cache_hit is False
    assert cold_provenance.cache_age == timedelta(0)
    assert warm_provenance.cache_hit is True
    assert warm_provenance.cache_age == timedelta(hours=1)
    assert warm_provenance.cache_age != cold_provenance.cache_age

    # Sanity check: both runs' cache-staleness verdict is genuinely
    # identical (well under the default 24h cache_max_age) -- this test
    # isolates "the raw operational number differs" from "the check's own
    # PASS/WARN verdict differs" (the latter would be a genuine semantic
    # difference, not an operational leak, and is deliberately not what
    # this test is about).
    assert cold_run.artifacts.quality_report is not None
    assert warm_run.artifacts.quality_report is not None
    cold_check = cold_run.artifacts.quality_report.for_check(CHECK_CACHE_NOT_STALE)
    warm_check = warm_run.artifacts.quality_report.for_check(CHECK_CACHE_NOT_STALE)
    assert cold_check.status is CheckStatus.PASS
    assert warm_check.status is CheckStatus.PASS
    assert cold_check.measured_value != warm_check.measured_value  # raw values genuinely differ

    cold_result = build_canonical_analytical_result(cold_run.context, cold_run.artifacts)
    warm_result = build_canonical_analytical_result(warm_run.context, warm_run.artifacts)

    # The structural proof: neither embedded CheckResult carries the raw
    # operational key at all, for either run.
    for result in (cold_result, warm_result):
        for check in result.quality_checks:
            assert "cache_age_seconds" not in check.measured_value

    # The end-to-end proof: the digest itself is insensitive to it.
    assert result_digest(cold_result) == result_digest(warm_result)


def test_canonical_result_field_and_key_walk_finds_nothing_operational_with_a_caching_provider(
    tmp_path: Path,
) -> None:
    """The acceptance-criterion walk itself (field names AND `Mapping` keys, revision 2),
    run against a real `CachingPriceProvider`-backed result -- not only the plain
    `FixtureProvider`-backed one the original test used."""
    provider = CachingPriceProvider(
        FixtureProvider(), cache_dir=tmp_path, clock=lambda: datetime(2024, 1, 1, 12, 0, 0)
    )
    run = _run_with_provider(provider)
    assert run.context is not None
    result = build_canonical_analytical_result(run.context, run.artifacts)

    names = _walk_field_names(result)

    for name in names:
        for forbidden_substring in _OPERATIONAL_FIELD_NAME_SUBSTRINGS:
            assert forbidden_substring not in name.lower(), (
                f"{name!r} looks operational (matches {forbidden_substring!r}) in a "
                "CachingPriceProvider-backed CanonicalAnalyticalResult"
            )


# =============================================================================
# result_digest DETERMINISM
# =============================================================================


def test_result_digest_is_a_12_character_hex_string() -> None:
    """Matches `analysis_fingerprint`'s own `[:12]` sha256-hexdigest convention."""
    digest = result_digest(_build_result())

    assert len(digest) == 12
    assert all(c in "0123456789abcdef" for c in digest)


def test_result_digest_is_deterministic_across_two_independent_runs_of_the_same_inputs() -> None:
    """Two independent full runs of the same semantic inputs against `FixtureProvider`'s
    deterministic fixture data produce the same `result_digest`."""
    result_a = _build_result(first_weight=0.30)
    result_b = _build_result(first_weight=0.30)

    assert result_digest(result_a) == result_digest(result_b)


# =============================================================================
# result_digest SENSITIVITY
# =============================================================================


def test_result_digest_changes_when_the_portfolio_weights_genuinely_change() -> None:
    """A different (still real, still fully-run) portfolio produces a different digest."""
    baseline = _build_result(first_weight=0.30)
    changed = _build_result(first_weight=0.20)

    assert result_digest(baseline) != result_digest(changed)


# =============================================================================
# mu/Sigma ARE DIGESTED, NOT EMBEDDED RAW
# =============================================================================


def test_mu_and_sigma_digests_are_non_empty_hex_strings() -> None:
    result = _build_result()

    assert isinstance(result.mu_digest, str) and result.mu_digest
    assert isinstance(result.sigma_digest, str) and result.sigma_digest
    assert all(c in "0123456789abcdef" for c in result.mu_digest)
    assert all(c in "0123456789abcdef" for c in result.sigma_digest)


def test_canonical_result_never_carries_a_raw_expected_returns_or_covariance_matrix() -> None:
    """`ExpectedReturns`/`CovarianceMatrix` never appear as a value anywhere in the structure.

    Walks the same tree `_walk_field_names` walks, but checks runtime
    *values* rather than field names -- proving mu/Sigma were digested
    (see `result.mu_digest`/`.sigma_digest`, both plain `str`) rather than
    embedded as the raw domain objects themselves.
    """
    result = _build_result()

    def _assert_no_raw_matrix(value: object, seen: set[int]) -> None:
        assert not isinstance(value, (ExpectedReturns, CovarianceMatrix)), (
            f"found a raw {type(value).__name__} embedded in CanonicalAnalyticalResult -- "
            "mu/Sigma must be digested (see mu_digest/sigma_digest), never embedded raw"
        )
        if dataclasses.is_dataclass(value) and not isinstance(value, type):
            if id(value) in seen:
                return
            seen.add(id(value))
            for field in dataclasses.fields(value):
                _assert_no_raw_matrix(getattr(value, field.name), seen)
        elif isinstance(value, Mapping):
            for entry in value.values():
                _assert_no_raw_matrix(entry, seen)
        elif isinstance(value, (tuple, list)):
            for item in value:
                _assert_no_raw_matrix(item, seen)

    _assert_no_raw_matrix(result, set())


# =============================================================================
# ROUNDING IS GENUINELY APPLIED AT A STATED PRECISION
# =============================================================================
#
# Two approaches, both used: (1) a direct unit test of the private
# rounding/canonicalisation helpers (`_round_float`/`_format_rounded`) --
# the ticket's own documented fallback, used here because constructing two
# full pipeline runs whose *only* difference is a sub-1e-8 float anywhere
# in a real analytical result is not practical to engineer through actual
# domain computation (every value in CanonicalAnalyticalResult is derived,
# not directly injectable); and (2) a `result_digest`-level test that takes
# one real, fully-built `CanonicalAnalyticalResult` and nudges a single
# already-computed float field via `dataclasses.replace` -- a real result,
# minimally perturbed, not a hand-built fake.


def test_round_float_rounds_away_a_difference_finer_than_the_stated_precision() -> None:
    precision = identity_module._CANONICAL_FLOAT_PRECISION
    baseline = identity_module._round_float(1.0)
    nudged = identity_module._round_float(1.0 + 10 ** -(precision + 3))

    assert nudged == baseline == 1.0


def test_round_float_preserves_a_difference_at_the_stated_precision() -> None:
    precision = identity_module._CANONICAL_FLOAT_PRECISION
    baseline = identity_module._round_float(1.0)
    nudged = identity_module._round_float(1.0 + 10 ** -(precision - 2))

    assert nudged != baseline


def test_round_float_normalises_negative_zero_to_positive_zero() -> None:
    rounded = identity_module._round_float(-1e-12)

    assert rounded == 0.0
    assert str(rounded) == "0.0"  # not "-0.0" -- see _round_float's own docstring


def test_format_rounded_is_identical_for_two_values_differing_only_beyond_the_precision() -> None:
    precision = identity_module._CANONICAL_FLOAT_PRECISION
    tiny_difference = 10 ** -(precision + 2)

    assert identity_module._format_rounded(1.0) == identity_module._format_rounded(
        1.0 + tiny_difference
    )


def test_format_rounded_differs_for_two_values_differing_at_the_precision() -> None:
    precision = identity_module._CANONICAL_FLOAT_PRECISION
    visible_difference = 10 ** -(precision - 2)

    assert identity_module._format_rounded(1.0) != identity_module._format_rounded(
        1.0 + visible_difference
    )


def test_result_digest_is_insensitive_to_a_sub_precision_float_difference() -> None:
    """A real result, nudged by a difference finer than `_CANONICAL_FLOAT_PRECISION`."""
    result = _build_result()
    precision = identity_module._CANONICAL_FLOAT_PRECISION
    tiny_difference = 10 ** -(precision + 2)
    nudged = dataclasses.replace(
        result, delta_expected_return=result.delta_expected_return + tiny_difference
    )

    assert result_digest(result) == result_digest(nudged)


def test_result_digest_is_sensitive_to_a_float_difference_at_the_canonical_precision() -> None:
    """The same real result, nudged by a difference visible at `_CANONICAL_FLOAT_PRECISION`."""
    result = _build_result()
    precision = identity_module._CANONICAL_FLOAT_PRECISION
    visible_difference = 10 ** -(precision - 2)
    nudged = dataclasses.replace(
        result, delta_expected_return=result.delta_expected_return + visible_difference
    )

    assert result_digest(result) != result_digest(nudged)
