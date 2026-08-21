"""Tests for BUILD_BACKLOG.md ticket 4.6 -- the golden determinism test.

Acceptance criterion (verbatim): "Same semantic input -> same
`analysis_fingerprint`, same `result_digest`, same canonical analytical
result; `execution_id`s differ; full run records are *not* asserted
byte-identical (AC-3)".

TECH_SPEC.md §6.3, verbatim:

    Same semantic input -> same `analysis_fingerprint` -> same
    `result_digest` -> same canonical analytical result.

    Nothing stronger is claimed. The test asserts exactly this, and
    additionally asserts that the two `execution_id`s differ -- confirming
    that execution identity is genuinely per-execution rather than
    accidentally deterministic.

    A halted run has an `analysis_fingerprint` and an `execution_id` but no
    `result_digest`: it produced no analytical result to digest. This is
    represented explicitly, never as an empty or zero digest.

This is a TEST-ONLY ticket. Every function exercised below
(`pipeline.identity.analysis_fingerprint`/`execution_id`/
`build_canonical_analytical_result`/`result_digest`, `pipeline.context.
build_run_record`, `pipeline.stages.run_full_pipeline`, `adapters.fixtures.
FixtureProvider`) is already built and already reviewed (tickets 4.4a,
4.4b, 4.4c, 4.5, 4.3, 2.2). Nothing here is a re-implementation of any of
them; every assertion below calls straight through to the real thing.

This module is deliberately standalone and curated (a small number of
sentence-named tests making the golden claim directly), reusing --
but not duplicating -- the `run_full_pipeline`/`FixtureProvider`/
`balanced-mandate-v1` pattern already established in
`tests/test_stages.py`, `tests/test_identity_canonical_result.py` and
`tests/test_run_record.py`. It does not touch any of those files, nor
`tests/test_identity.py` -- their own determinism-adjacent tests
(ticket 4.4a's fingerprint-determinism test, ticket 4.4c's
result_digest-determinism test, ticket 4.5's halted-run `RunRecord`
tests) are untouched and are not re-asserted here; this file's own job is
the curated, named, standalone golden claim TECH_SPEC.md §6.3 and
MVP_SPEC.md's AC-3 call for as their own deliverable.

--- Design: two SEPARATE, INDEPENDENT calls -------------------------------

Every test below calls `run_full_pipeline` (or, for the halted-run
companion test, the same call with an unreasonable threshold) TWICE,
independently -- never once with the result reused for both "run_a" and
"run_b" sides of a comparison. Likewise, every `execution_id()` used below
is its own, separate call -- one per execution, per ticket 4.4b/4.5's own
established "generated exactly once per real execution" discipline; no
single `execution_id()` return value is ever reused across two runs.

--- Design: "full run records are not asserted byte-identical" -----------

Read literally, before writing this test: `adapters/fixtures.py`'s
`FixtureProvider.get_price_history` leaves `DataProvenance`'s three
operational fields (`retrieval_timestamp`, `cache_hit`, `cache_age`) at
their dataclass default of `None` on every call -- this adapter reads a
committed file directly on every call and implements no cache at all (see
that module's own docstring: "Operational provenance fields ... are left
at their `DataProvenance` "not yet cached" defaults"). Unlike
`adapters/cache.py`'s `CachingPriceProvider`, there is therefore no
operational `DataProvenance` field this test could observe genuinely
differing between two `FixtureProvider`-backed runs -- both runs'
`RunProvenanceOperational` sub-blocks are `(None, None, None)`, identically.

Given that, the only field on a `RunRecord` built from two otherwise
identical `FixtureProvider` runs that is actually guaranteed to differ is
`identity.execution_id` itself (asserted directly, below, twice over --
once via bare `execution_id()` calls, once via each run's own
`RunRecord.identity.execution_id`).

This test suite therefore deliberately never asserts `record_a ==
record_b` anywhere, in contrast to the narrower, named claims it does
make (`analysis_fingerprint` equal, `result_digest` equal,
`CanonicalAnalyticalResult` equal, `execution_id` different). The full
`RunRecord` is a superset of the canonical analytical result -- it also
carries operational provenance and the per-run `execution_id` -- and
AC-3's own claim is scoped to "an identical `analysis_fingerprint` ...
identical `result_digest` ... identical canonical analytical results.
Operational metadata is excluded from `result_digest` and may differ."
"May differ" is not "is asserted here to differ": for THIS adapter, on
THIS run of the fixture panel, no genuinely observable operational
difference exists to assert -- and this test does not fabricate one, or
lean on `FixtureProvider`'s specific lack of a cache to claim a stronger,
accidental byte-for-byte-except-execution_id equality AC-3 never claims
either. It asserts only what TECH_SPEC.md §6.3 and AC-3 actually commit
to: the three named equalities, the one named inequality, and no claim at
all about the full record.
"""

from __future__ import annotations

from datetime import date, timedelta

from portfolio_decision_engine.adapters.fixtures import FixtureProvider
from portfolio_decision_engine.domain.optimizer import Objective
from portfolio_decision_engine.pipeline.context import StageName, build_run_record
from portfolio_decision_engine.pipeline.identity import (
    CanonicalAnalyticalResult,
    analysis_fingerprint,
    build_canonical_analytical_result,
    execution_id,
    result_digest,
)
from portfolio_decision_engine.pipeline.stages import (
    FullRunResult,
    TransformThresholds,
    run_full_pipeline,
)

_TICKERS = ("SYNA", "SYNB", "SYNC", "SYND", "SYNE", "SYNF", "SYNG", "SYNH", "SYNI")

# The identical semantic input every "same semantic input" test below uses
# for both of its two independent `run_full_pipeline` calls -- same
# portfolio CSV text, same mandate id, same as_of, same lookback, same
# config_version, same code_version, same seed, same risk_free_rate, same
# objective, and (via `FixtureProvider()`) the same committed
# `sample-balanced` fixture panel. A fresh `FixtureProvider()` instance is
# constructed per call (see `_run_once`, below) rather than shared, so
# neither run can leak provider-side mutable state into the other --
# `FixtureProvider` reads the identical committed CSV either way.
_FIRST_WEIGHT = 0.30


def _csv_text() -> str:
    """A CSV over `_TICKERS`, SYNA overweight -- mirrors `tests/test_run_record.py`'s and
    `tests/test_identity_canonical_result.py`'s own `_csv_text` shape exactly."""
    remaining = (1.0 - _FIRST_WEIGHT) / (len(_TICKERS) - 1)
    rows = [f"{_TICKERS[0]},{_FIRST_WEIGHT}"] + [
        f"{ticker},{remaining}" for ticker in _TICKERS[1:]
    ]
    return "ticker,weight\n" + "\n".join(rows) + "\n"


def _run_once() -> FullRunResult:
    """One real, complete, independent eight-stage run against `FixtureProvider`'s committed
    `sample-balanced` panel. Every one of the seven semantic inputs `analysis_fingerprint`
    is defined over (TECH_SPEC.md §6.1) is a fixed literal here, so two separate calls to
    this function share identical semantic input by construction."""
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
    return run


def _run_halted_once() -> FullRunResult:
    """One real, independent run that builds a `RunContext`, completes INGEST and VALIDATE,
    then genuinely FAILs at TRANSFORM via an unreasonable `min_common_observations` no real
    panel clears -- mirrors `tests/test_run_record.py`'s own `_run_halted_mid_pipeline`
    exactly: `context is not None` but `outcome.halted is True`."""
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
        transform_thresholds=TransformThresholds(min_common_observations=10**9),
    )
    assert run.context is not None, "expected a RunContext to have been built"
    assert run.outcome.halted is True
    assert run.outcome.halted_at is StageName.TRANSFORM
    return run


# =============================================================================
# The golden claim, AC-3, made concrete: same semantic input -> ...
# =============================================================================


def test_two_independent_runs_of_same_semantic_input_produce_same_analysis_fingerprint() -> None:
    run_a = _run_once()
    run_b = _run_once()
    assert run_a.context is not None
    assert run_b.context is not None

    fingerprint_a = analysis_fingerprint(run_a.context)
    fingerprint_b = analysis_fingerprint(run_b.context)

    assert fingerprint_a == fingerprint_b


def test_two_independent_runs_of_the_same_semantic_input_produce_the_same_result_digest() -> None:
    run_a = _run_once()
    run_b = _run_once()
    assert run_a.context is not None
    assert run_b.context is not None

    digest_a = result_digest(build_canonical_analytical_result(run_a.context, run_a.artifacts))
    digest_b = result_digest(build_canonical_analytical_result(run_b.context, run_b.artifacts))

    assert digest_a == digest_b


def test_two_independent_runs_of_same_semantic_input_produce_equal_canonical_result() -> None:
    """A genuine dataclass equality comparison, not merely equal digests -- `CanonicalAnalytical
    Result` (`pipeline/identity.py`) is a frozen dataclass, and every field it embeds (
    `StageResult`, `CheckResult`, `TickerCoverage`, `SemanticProvenance`, `RealizedCAGR`,
    `Weights`/`MarginalRiskContribution`/`ComponentRiskContribution` (`TickerLabelled`, with
    its own explicit `__eq__`), `PortfolioExpectedReturn`/`PortfolioVolatility`/
    `PortfolioSharpeRatio`/`ConcentrationMetrics`, `ComplianceReport` (+ `RuleEvaluation`),
    `SolveDiagnostics`, `TradeList` (+ `Trade`), `Statement`) is itself either a frozen
    dataclass (Python's `@dataclass(frozen=True)` synthesises `__eq__` from declared fields)
    or, for the three `TickerLabelled` subclasses, a type with its own explicit `__eq__`
    comparing underlying content -- so `==` here is a genuine, recursive, content-based
    comparison, not identity comparison and not merely "same digest" (a hash collision would
    be a categorically different, and separately named, claim -- see this module's own
    docstring)."""
    run_a = _run_once()
    run_b = _run_once()
    assert run_a.context is not None
    assert run_b.context is not None

    result_a = build_canonical_analytical_result(run_a.context, run_a.artifacts)
    result_b = build_canonical_analytical_result(run_b.context, run_b.artifacts)

    assert isinstance(result_a, CanonicalAnalyticalResult)
    assert isinstance(result_b, CanonicalAnalyticalResult)
    assert result_a == result_b
    # Not the same object -- two independent runs produced two independent
    # `CanonicalAnalyticalResult` instances that merely compare equal.
    assert result_a is not result_b


# =============================================================================
# ... execution_ids differ
# =============================================================================


def test_two_independently_generated_execution_ids_for_the_same_semantic_input_differ() -> None:
    """One `execution_id()` call per execution, per ticket 4.4b/4.5's own established
    discipline -- never a single call reused for both sides of the comparison."""
    execution_id_a = execution_id()
    execution_id_b = execution_id()

    assert execution_id_a != execution_id_b


# =============================================================================
# ... but full run records are NOT asserted byte-identical
# =============================================================================


def test_run_records_of_two_independent_runs_share_identity_but_never_asserted_equal() -> None:
    """See this module's own docstring, "Design: 'full run records are not asserted
    byte-identical'", for why the weakest-but-faithful reading applies here:
    `FixtureProvider` populates no operational `DataProvenance` field at all (every one of
    `retrieval_timestamp`/`cache_hit`/`cache_age` is always `None`), so there is no
    genuinely observable operational difference between two `FixtureProvider`-backed
    `RunRecord`s for this test to assert. This test therefore asserts exactly the three
    named equalities and the one named inequality AC-3 commits to at the `RunRecord` level
    -- `record_a.identity.analysis_fingerprint == record_b.identity.analysis_fingerprint`,
    `record_a.identity.result_digest == record_b.identity.result_digest`,
    `record_a.identity.execution_id != record_b.identity.execution_id` -- and deliberately
    never writes `record_a == record_b` anywhere in this module: the full record is a
    superset of the canonical analytical result AC-3 does not claim reproducibility over.
    """
    run_a = _run_once()
    run_b = _run_once()
    execution_id_a = execution_id()
    execution_id_b = execution_id()

    record_a = build_run_record(run_a, execution_id_a)
    record_b = build_run_record(run_b, execution_id_b)

    assert record_a.identity.analysis_fingerprint is not None
    assert record_a.identity.analysis_fingerprint == record_b.identity.analysis_fingerprint

    assert record_a.identity.result_digest is not None
    assert record_a.identity.result_digest == record_b.identity.result_digest

    assert record_a.identity.execution_id == execution_id_a
    assert record_b.identity.execution_id == execution_id_b
    assert record_a.identity.execution_id != record_b.identity.execution_id

    # Deliberately absent: `assert record_a == record_b`. See this test's own
    # docstring and this module's top-of-file docstring for why.


# =============================================================================
# The halted-run companion claim, TECH_SPEC.md §6.3: a halted run has a real
# analysis_fingerprint and execution_id, but result_digest is explicitly
# None -- never an empty string or zero-value placeholder.
# =============================================================================


def test_a_halted_run_carries_real_fingerprint_and_execution_id_but_result_digest_is_none() -> (
    None
):
    run = _run_halted_once()
    eid = execution_id()

    record = build_run_record(run, eid)

    assert record.identity.analysis_fingerprint is not None
    assert record.identity.analysis_fingerprint != ""
    assert record.identity.execution_id == eid
    assert record.identity.execution_id != ""

    # TECH_SPEC.md §6.3: "represented explicitly, never as an empty or zero
    # digest" -- None, not "" and not "0"/0.
    assert record.identity.result_digest is None
    assert record.identity.result_digest != ""


def test_two_independent_halted_runs_of_same_semantic_input_still_share_same_fingerprint() -> None:
    """The golden claim's first link ("same semantic input -> same analysis_fingerprint")
    holds even for a halted run -- TRANSFORM's own FAIL does not prevent a `RunContext` from
    having already been built with the identical semantic content both runs share."""
    run_a = _run_halted_once()
    run_b = _run_halted_once()
    assert run_a.context is not None
    assert run_b.context is not None

    fingerprint_a = analysis_fingerprint(run_a.context)
    fingerprint_b = analysis_fingerprint(run_b.context)

    assert fingerprint_a == fingerprint_b
