"""`analysis_fingerprint` — TECH_SPEC.md §3.1 / §6.1.

BUILD_BACKLOG.md ticket 4.4a. Acceptance criterion, verbatim: "Identical
semantic inputs -> identical fingerprint; changing any one input changes
it".

TECH_SPEC.md §6.1's exact formula:

    analysis_fingerprint = sha256(canonical_json({portfolio_holdings, mandate_id,
    mandate_rule_digest, as_of, lookback, config_version, code_version,
    seed}))[:12]

--- Scope: what this ticket is, and is not -------------------------------

Per TECH_SPEC.md §3.1's file-layout table, `identity.py` is home to three
things: `analysis_fingerprint`, `execution_id`, `result_digest`. This
ticket (4.4a) builds ONLY `analysis_fingerprint`. (`execution_id` was
subsequently added below by ticket 4.4b -- see that function's own
docstring block further down this file for its design rationale.)

Deliberately NOT built here, following `pipeline/context.py`'s own
precedent for "deliberately not included yet, and why":

  - `result_digest` / `CanonicalAnalyticalResult` (ticket 4.4c) --
    TECH_SPEC.md §6.2 defines `result_digest` over the pipeline's
    *analytical result*, not over `RunContext`'s semantic inputs alone.
    `analysis_fingerprint` (this ticket) is computable the moment a
    `RunContext` exists, before any stage has run; `result_digest`
    necessarily is not -- it has nothing to digest until a run actually
    produces a result. This ticket does not build `CanonicalAnalyticalResult`
    or guess at its shape.

--- Design: why `RunContext` is the function's argument ------------------

`pipeline/context.py`'s `RunContext` (ticket 4.1, already reviewed) is a
frozen dataclass carrying exactly the seven semantic inputs TECH_SPEC.md
§6.1 lists for `analysis_fingerprint` -- `portfolio: Weights`,
`mandate: MandateSpec` (from which `mandate_id` and
`domain.mandate.mandate_rule_digest(mandate)` are both derived),
`as_of: date`, `lookback: timedelta`, `config_version: str`,
`code_version: str`, `seed: int` -- built in ticket 4.1 anticipating
exactly this use. `analysis_fingerprint` therefore takes a `RunContext`
directly rather than seven loose positional/keyword parameters, mirroring
`domain/mandate.py`'s `mandate_rule_digest(spec: MandateSpec) -> str`
precedent of "one cohesive object in, one digest string out."

--- Design: canonical serialisation ---------------------------------------

TECH_SPEC.md §6.1 says `sha256(canonical_json(...))[:12]` but does not
spell out the exact JSON/string shape for every field. This module builds
an explicit, disclosed canonical string (not literal `json.dumps` of
arbitrary Python objects, which would depend on how `Weights`/`MandateSpec`
happen to repr) and hashes that, mirroring the two existing precedents in
this codebase for "stable digest of a domain object":

  - `domain/mandate.py`'s `mandate_rule_digest` -- sorted, pipe-delimited
    `"field=value"` reprs, joined with `"\n"`, hashed with
    `hashlib.sha256(raw.encode("utf-8")).hexdigest()`.
  - `adapters/cache.py`'s `_cache_key` -- `"|".join([...])` of an explicit
    field list including `as_of.isoformat()` and
    `f"{lookback.total_seconds():.6f}"`, then the same
    `hashlib.sha256(...).hexdigest()` call.

Field-by-field canonical representation, in this order:

  - `portfolio_holdings`: `Weights.tickers` is already sorted (ticker-
    labelled structures are sorted deterministically per TECH_SPEC.md
    §7), so iterating it in order and rendering each entry as
    `"ticker=weight"` (weight formatted with `!r` on the `float`, i.e.
    Python's shortest round-tripping repr) gives an order-independent
    serialisation: two `Weights` instances built from the same
    ticker -> weight content in a different construction order compare
    equal here, because both are read back out through the same sorted
    `.tickers` property regardless of how each was constructed.
  - `mandate_id`: `RunContext.mandate.mandate_id`, verbatim.
  - `mandate_rule_digest`: `domain.mandate.mandate_rule_digest(RunContext.mandate)`
    -- reused, not reimplemented, per this ticket's own instructions.
    Already itself order-insensitive over the rule list (see that
    function's own docstring), so two `MandateSpec`s with the same rule
    content in different order also produce the same fingerprint.
  - `as_of`: `RunContext.as_of.isoformat()` -- ISO 8601 date, matching
    `adapters/cache.py`'s own `as_of.isoformat()` precedent.
  - `lookback`: `f"{RunContext.lookback.total_seconds():.6f}"` -- total
    seconds to microsecond precision, matching `adapters/cache.py`'s own
    `f"{lookback.total_seconds():.6f}"` precedent exactly.
  - `config_version`: `RunContext.config_version`, verbatim.
  - `code_version`: `RunContext.code_version`, verbatim.
  - `seed`: `str(RunContext.seed)`.

Each of the seven fields is rendered as `"name=value"`, and the seven are
joined with `"\n"` in the fixed order above (not sorted -- unlike the
per-item lists in `portfolio_holdings`/`mandate_rule_digest`'s own inputs,
these seven top-level fields have no order-independence requirement to
satisfy; TECH_SPEC.md's own formula lists them in a fixed order). The
resulting string is hashed with `hashlib.sha256(...).hexdigest()`
(this codebase's one established hashing idiom -- see `adapters/cache.py`
and `domain/mandate.py`'s `mandate_rule_digest`, both cited above), and
the fingerprint is the first 12 hex characters of that digest, per
TECH_SPEC.md §6.1's own `[:12]` truncation.
"""

from __future__ import annotations

import dataclasses
import enum
import hashlib
import os
import time
from collections.abc import Mapping
from datetime import date, timedelta

from portfolio_decision_engine.domain.analytics import (
    ComponentRiskContribution,
    ConcentrationMetrics,
    CovarianceMatrix,
    ExpectedReturns,
    MarginalRiskContribution,
    PortfolioExpectedReturn,
    PortfolioSharpeRatio,
    PortfolioVolatility,
    RealizedCAGR,
)
from portfolio_decision_engine.domain.comparison import TradeList
from portfolio_decision_engine.domain.explanation import Statement
from portfolio_decision_engine.domain.mandate import ComplianceReport, mandate_rule_digest
from portfolio_decision_engine.domain.market_data import DataProvenance
from portfolio_decision_engine.domain.optimizer import SolveDiagnostics
from portfolio_decision_engine.domain.portfolio import Weights
from portfolio_decision_engine.domain.quality import CheckResult, TickerCoverage
from portfolio_decision_engine.pipeline.context import RunContext, StageResult
from portfolio_decision_engine.pipeline.stages import RunArtifacts


def analysis_fingerprint(context: RunContext) -> str:
    """The deterministic hash of `context`'s semantic inputs -- TECH_SPEC.md §6.1.

    `sha256(canonical_json({portfolio_holdings, mandate_id,
    mandate_rule_digest, as_of, lookback, config_version, code_version,
    seed}))[:12]`. See this module's own docstring ("Design: canonical
    serialisation") for the exact, disclosed field-by-field
    representation this implements that formula with.

    Deterministic across repeated calls and across process runs: built
    entirely from `hashlib.sha256` over an explicit, content-derived
    string, never Python's randomized-per-process built-in `hash()`, and
    never any wall-clock or other non-semantic input -- `context` alone
    determines the result.

    Two `RunContext`s with identical semantic content produce identical
    fingerprints even if their `portfolio`/`mandate` were built via
    different construction paths or in different iteration order --
    both are order-insensitive at the source (`Weights.tickers` is
    always sorted; `mandate_rule_digest` sorts its own rule list).
    Changing any one of the seven semantic inputs -- `portfolio`
    holdings, `mandate.mandate_id`, the mandate's rule content, `as_of`,
    `lookback`, `config_version`, `code_version`, or `seed` -- changes
    the fingerprint.
    """
    portfolio_repr = "|".join(
        f"{ticker}={context.portfolio[ticker]!r}" for ticker in context.portfolio.tickers
    )
    fields = [
        f"portfolio_holdings={portfolio_repr}",
        f"mandate_id={context.mandate.mandate_id}",
        f"mandate_rule_digest={mandate_rule_digest(context.mandate)}",
        f"as_of={context.as_of.isoformat()}",
        f"lookback={context.lookback.total_seconds():.6f}",
        f"config_version={context.config_version}",
        f"code_version={context.code_version}",
        f"seed={context.seed}",
    ]
    raw = "\n".join(fields)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


# =============================================================================
# `execution_id` -- TECH_SPEC.md §6.1 / §3.1. BUILD_BACKLOG.md ticket 4.4b.
# =============================================================================
#
# Acceptance criterion, verbatim: "Two executions of the same analysis have
# different execution ids".
#
# TECH_SPEC.md §6.1's "Three identifiers" table: `execution_id` is a
# "Monotonic unique id per execution (ULID)", explicitly "No[t]" [derived]
# "by design" -- unlike `analysis_fingerprint` above, which is a
# deterministic hash of `RunContext`'s semantic content, `execution_id` is
# the run's own unique handle and carries no semantic input at all. That is
# why it takes no arguments, unlike `analysis_fingerprint(context)` above.
#
# --- Design: ULID, implemented directly against the public spec -----------
#
# A ULID (https://github.com/ulid/spec) is a 128-bit value: a 48-bit
# millisecond-precision Unix timestamp (most significant), followed by 80
# bits of cryptographically random data, the whole thing encoded as a
# 26-character string in Crockford's Base32 alphabet
# (`0123456789ABCDEFGHJKMNPQRSTVWXYZ` -- no I, L, O, U, avoiding visual
# ambiguity with 0/1). 48 bits of timestamp encode to exactly 10 Crockford
# characters (10 * 5 = 50 bits, with 2 always-zero leading bits -- a
# millisecond Unix timestamp does not exceed 48 bits until roughly the year
# 10889, so this never overflows in practice); 80 bits of randomness encode
# to exactly 16 characters (16 * 5 = 80 bits exactly). 10 + 16 = 26.
#
# No third-party ULID library is among `pyproject.toml`'s approved
# dependencies (numpy, pandas, scipy, scikit-learn, yfinance, fastapi,
# uvicorn, jinja2, pydantic, python-multipart, pyyaml, structlog), and the
# encoding algorithm above is short and has no tricky edge cases once
# stated -- a stdlib-only implementation (`time`, `os.urandom`, and a
# ~15-line Base32-Crockford encoder) was judged reasonable and preferred
# over adding a new dependency for it, per this ticket's own instructions.
#
# --- Design: sortability gives "monotonic", not strict ordering -----------
#
# Because the Crockford alphabet's characters are listed above in strictly
# increasing Unicode code-point order (`'0'`..`'9'` are 0x30-0x39, `'A'`..
# `'Z'` are 0x41-0x5A -- `'9' < 'A'`), and both the timestamp and randomness
# parts are encoded at a *fixed* character width, plain string comparison
# of two ULIDs agrees with numeric comparison of the 128-bit values they
# encode. Two `execution_id()` calls in different milliseconds therefore
# sort in generation order as plain strings ("Monotonic" per TECH_SPEC.md's
# own table); two calls in the *same* millisecond are ordered by their
# independent 80 bits of randomness, which is not generation order -- ULID
# only promises millisecond-granularity sortability, not causal ordering
# within a millisecond, and this implementation does not claim more than
# that.
#
# --- Design: an injectable, module-private clock -- but no clock parameter
#
# `execution_id()` itself takes no arguments (TECH_SPEC.md's own table: not
# derived from any semantic input). To keep the sortability test in
# `tests/test_identity.py` fast and non-flaky without `time.sleep`, the
# millisecond timestamp is read through the module-private `_now_ms()`
# rather than inlining `time.time()` directly into `execution_id()` --
# mirroring `adapters/cache.py`'s own precedent of an injectable clock for
# exactly this reason, but as a patchable module-level seam rather than a
# constructor parameter, since there is no object here to construct.

_ULID_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _now_ms() -> int:
    """Current Unix time in whole milliseconds. See "an injectable ... clock" above."""
    return int(time.time() * 1000)


def _encode_crockford_base32(value: int, num_chars: int) -> str:
    """Encodes the non-negative integer `value` as `num_chars` Crockford Base32 characters.

    Most-significant digit first (i.e. the result is zero-padded on the
    left, matching a fixed-width big-endian encoding), so that fixed-width
    output preserves numeric ordering under plain string comparison -- see
    "sortability gives 'monotonic'" above.
    """
    digits = []
    remaining = value
    for _ in range(num_chars):
        remaining, digit = divmod(remaining, 32)
        digits.append(_ULID_ALPHABET[digit])
    return "".join(reversed(digits))


def execution_id() -> str:
    """A fresh 26-character ULID -- TECH_SPEC.md §6.1's per-execution identifier.

    Non-deterministic by design: 48 bits of current millisecond timestamp
    (via `_now_ms()`) followed by 80 bits of `os.urandom` randomness,
    encoded as 26 Crockford Base32 characters (10 timestamp characters +
    16 randomness characters). Two calls return different values, whether
    generated in the same millisecond (differ in their 80 random bits) or
    in different milliseconds (differ, and sort, by timestamp) -- see this
    module's own docstring block above for the full design rationale.
    """
    timestamp_part = _encode_crockford_base32(_now_ms(), num_chars=10)
    randomness_part = _encode_crockford_base32(
        int.from_bytes(os.urandom(10), byteorder="big"), num_chars=16
    )
    return timestamp_part + randomness_part


# =============================================================================
# `CanonicalAnalyticalResult` + `result_digest` -- TECH_SPEC.md §6.2 / §3.1.
# BUILD_BACKLOG.md ticket 4.4c.
# =============================================================================
#
# Acceptance criterion, verbatim: "A test enumerates the canonical structure
# and asserts no operational field is present".
#
# --- Scope: what this ticket is, and is not --------------------------------
#
# `result_digest` is a deterministic hash of a run's *analytical result* --
# TECH_SPEC.md §6.2's "Inside"/"Outside" split, restated here rather than
# re-derived ad hoc: semantic content (per-stage status, data-quality
# checks, coverage, provenance minus its operational fields, mu/Sigma
# digested, current/proposed analytics and weights, compliance for both
# portfolios, the trade list, the explanation) is inside; wall-clock
# timestamps, retrieval time, cache hit/miss/age, stage/run durations,
# `execution_id`, and host/process/environment identifiers are outside.
#
# Deliberately NOT decided or built here, per this ticket's own brief:
#
#   - Whether/how `result_digest` is computed for a halted (FAILed) run --
#     TECH_SPEC.md §6.3's "a halted run carries no `result_digest` ... it
#     produced no analytical result to digest" is an orchestration
#     decision, and `RunRecord` (the type that would carry that decision)
#     is itself not built here -- both are ticket 4.5's job, per
#     `pipeline/context.py`'s own "next ticket's job, and why" precedent
#     (its docstring's "Deliberately NOT included yet" section). This
#     module supplies the building block (`build_canonical_analytical_
#     result`); it does not decide when a caller is entitled to call it.
#   - "Binding constraints" -- named in TECH_SPEC.md §6.2's own "compliance"
#     bullet and in STAGE 6's OUTPUT row ("exit status, iterations, binding
#     constraints, verification residuals") -- is not computed anywhere in
#     this codebase (`domain/optimizer.py`'s own docstring already
#     discloses this: `SolveDiagnostics` carries only `converged`/
#     `iterations`/`message`/`objective_value`). Not invented here; simply
#     absent from `CanonicalAnalyticalResult` below, honestly, not silently.
#   - "Cost" -- named in TECH_SPEC.md §6.2's "Trade list, turnover, cost,
#     deltas" bullet -- is explicitly out of MVP A scope per
#     `domain/comparison.py`'s own module docstring (transaction-cost
#     estimation is "not built here"). Not invented here either.
#   - "(A+) Frontier curve points and converged-point counts" -- explicitly
#     A+ scope (this project is MVP A). Not built here.
#
# --- Design: mu/Sigma are digested, not embedded raw ------------------------
#
# TECH_SPEC.md §6.2's own parenthetical: "mu, Sigma (digested)". `mu`
# (`ExpectedReturns`) and `sigma` (`CovarianceMatrix`) are never embedded
# directly in `CanonicalAnalyticalResult` -- instead `_digest_expected_
# returns`/`_digest_covariance_matrix` below build an explicit, rounded,
# ticker-pair-ordered canonical string and hash it with
# `hashlib.sha256(...).hexdigest()`, mirroring `domain/mandate.py`'s
# `mandate_rule_digest` and this module's own `analysis_fingerprint`
# discipline. Their full (untruncated) hex digest is stored as a plain
# `str` field (`mu_digest`/`sigma_digest`) -- untruncated, unlike
# `analysis_fingerprint`'s/`result_digest`'s own `[:12]`, since these are
# internal sub-digests folded into the larger canonical string
# `result_digest` itself hashes over, not the externally-facing identifier.
#
# --- Design: every other domain type used here is already purely semantic,
#     EXCEPT one -- `CheckResult.measured_value`, revision 2 -----------------
#
# `StageResult` (no duration/timestamp field exists anywhere in this
# codebase yet), `TickerCoverage`, `ComplianceReport` (+ `RuleEvaluation`),
# `TradeList` (+ `Trade`), `SolveDiagnostics`, `Statement`,
# `PortfolioExpectedReturn`/`PortfolioVolatility`/`PortfolioSharpeRatio`/
# `ConcentrationMetrics`, and `Weights`/`MarginalRiskContribution`/
# `ComponentRiskContribution` (`domain/portfolio.py`'s `TickerLabelled`,
# a genuine `collections.abc.Mapping`) are all embedded here as-is,
# verified field-by-field to carry no operational field -- no wrapper type
# was needed for any of them.
#
# **Revision 1 made the same claim about `CheckResult` and was wrong.**
# `domain/quality.py`'s `check_cache_not_stale` -- one of the six checks
# `run_registered_checks` always runs, which `pipeline/stages.py`'s
# `_stage_validate` always calls -- reports a single `measured_value`
# entry keyed `"cache_age_seconds"` whenever the run's `PriceProvider`
# reports `cache_hit`/`cache_age` at all. `adapters/cache.py`'s
# `CachingPriceProvider` (ticket 2.4, already built) is a fully valid,
# already-usable `provider=` argument to `run_full_pipeline`/
# `build_stage_sequence` today, not a hypothetical future ticket's
# concern -- wrap it around any `PriceProvider` and every `CheckResult`
# `run_registered_checks` returns carries a real, wall-clock-derived
# `cache_age_seconds` value the moment `cache_hit` is populated (true on
# both a fresh miss, where it is truthfully `0.0`, and a later hit, where
# it is the genuine elapsed age). Embedding that `CheckResult` verbatim
# made `result_digest` sensitive to how much real time had passed between
# two runs of an *otherwise identical* analysis -- a direct violation of
# TECH_SPEC.md §6.2's "Outside" list ("Data retrieval time; cache
# hit/miss; cache age") and of §6.3's golden-determinism guarantee.
#
# **Fix**: `_strip_operational_measured_value_entries` (below) drops any
# `measured_value` entry whose key matches
# `_OPERATIONAL_MEASURED_VALUE_KEY_SUBSTRINGS` (the same six operational
# categories this module's own docstring, and `tests/test_identity_
# canonical_result.py`'s independently-maintained field-name denylist,
# already name) before a `CheckResult` is embedded in `CanonicalAnalytical
# Result.quality_checks`. Applied uniformly to *every* check's
# `measured_value`, not only `check_cache_not_stale`'s specific key -- a
# future check introducing a similarly-shaped operational entry cannot
# reintroduce this defect silently. `check.status`/`.affected_tickers`
# (the genuine PASS/WARN/FAIL verdict) are never touched -- only the raw
# operational number inside `measured_value` is dropped; a genuine
# staleness *verdict* (e.g. one run's cache being stale enough to WARN and
# another's not) remains a real, reportable difference, exactly as
# TECH_SPEC.md §6.2's "Inside" list intends for "Data-quality check ids,
# statuses, measured values and thresholds" in general.
#
# The one domain type that genuinely, unconditionally mixes semantic and
# operational fields at the *type* level (not merely "can, depending on
# which adapter produced the data"), `DataProvenance`
# (`retrieval_timestamp`/`cache_hit`/`cache_age` alongside
# `provider_name`/`adjustment_convention`/`as_of`/`lookback`/
# `aligned_start`/`aligned_end`), is the one place a dedicated stripped-down
# type (`SemanticProvenance`, below) was required instead of a stripping
# function -- its operational fields are always exactly the same three
# named fields, unlike `CheckResult.measured_value`, whose keys vary check
# by check.
#
# --- Design: canonicalisation and rounding ----------------------------------
#
# `_CANONICAL_FLOAT_PRECISION` (below) is a placeholder module constant --
# TECH_SPEC.md §6.2's "All values are rounded to a stated precision before
# canonicalisation and comparison" names a *stated* precision, but no
# `config/`-driven precision setting exists anywhere in this codebase yet
# (`config/` currently only has `mandates.yaml`); a future config-loading
# ticket is expected to supersede this constant, not this one.
#
# `result_digest` builds its canonical string via `_canonical_repr`, a
# single generic recursive renderer (dataclasses depth-first by declared
# field order; tuples/lists in given order -- construction is already
# responsible for ticker-sorting where a collection has no inherent order,
# e.g. `coverage`/`quality_checks`; mappings sorted by key; floats rounded
# to `_CANONICAL_FLOAT_PRECISION` and rendered as fixed-point, not
# scientific, strings; enums by name; `date`/`timedelta` per this module's
# own `analysis_fingerprint` precedent) -- never Python's own `repr()`/
# `hash()` of an arbitrary object, mirroring `analysis_fingerprint`'s own
# "explicit, disclosed canonical string, not literal reprs" discipline.
# An unrecognised value type raises `TypeError` rather than silently
# falling back to `str(value)` -- TECH_SPEC.md §9: a crash here is
# preferable to a `result_digest` that silently ignores part of what it
# claims to hash.


_CANONICAL_FLOAT_PRECISION = 8


def _round_float(value: float) -> float:
    """Round `value` to `_CANONICAL_FLOAT_PRECISION`, normalising `-0.0` to `0.0`.

    The normalisation matters: `round(-1e-12, 8) == -0.0`, and `-0.0`
    formats as `"-0.00000000"` under `f"{...:.8f}"` -- different text from
    `0.0`'s `"0.00000000"` despite `-0.0 == 0.0` -- which would make
    `result_digest` spuriously sensitive to a sign bit on an otherwise
    genuinely-zero value. `rounded == 0.0` is `True` for either sign of
    zero, so this branch catches both.
    """
    rounded = round(float(value), _CANONICAL_FLOAT_PRECISION)
    if rounded == 0.0:
        rounded = 0.0
    return rounded


def _format_rounded(value: float) -> str:
    """`value`, rounded per `_round_float` and rendered as a fixed-point string."""
    return f"{_round_float(value):.{_CANONICAL_FLOAT_PRECISION}f}"


def _canonical_repr(value: object) -> str:
    """The single, generic, explicit canonical renderer `result_digest` hashes over.

    See this module's docstring ("Design: canonicalisation and rounding")
    for the full per-type contract. Recurses through dataclasses (by
    declared field order), tuples/lists (in given order) and `Mapping`s
    (sorted by key); rounds every `float` to `_CANONICAL_FLOAT_PRECISION`;
    renders `enum.Enum` members by name and `date`/`timedelta` the same
    way `analysis_fingerprint` (above) already does. Raises `TypeError`
    for any value type not explicitly handled below.
    """
    if value is None:
        return "None"
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, enum.Enum):
        return f"{type(value).__name__}.{value.name}"
    if isinstance(value, float):
        return _format_rounded(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return repr(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, timedelta):
        return f"{value.total_seconds():.6f}"
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        field_reprs = ", ".join(
            f"{field.name}={_canonical_repr(getattr(value, field.name))}"
            for field in dataclasses.fields(value)
        )
        return f"{type(value).__name__}({field_reprs})"
    if isinstance(value, Mapping):
        entry_reprs = ", ".join(
            f"{key!r}: {_canonical_repr(entry_value)}"
            for key, entry_value in sorted(value.items())
        )
        return "{" + entry_reprs + "}"
    if isinstance(value, (tuple, list)):
        return "[" + ", ".join(_canonical_repr(item) for item in value) + "]"
    raise TypeError(
        f"result_digest: no canonical representation defined for value of type "
        f"{type(value)!r} ({value!r}) -- add explicit handling to _canonical_repr "
        "rather than falling back to an ambiguous default"
    )


def _digest_expected_returns(mu: ExpectedReturns) -> str:
    """A sha256 hex digest of `mu`, rounded and ordered by sorted ticker.

    See this module's docstring ("Design: mu/Sigma are digested, not
    embedded raw"). `mu.tickers` is already sorted (TECH_SPEC.md §7).
    """
    raw = "|".join(f"{ticker}={_format_rounded(mu[ticker])}" for ticker in mu.tickers)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _digest_covariance_matrix(sigma: CovarianceMatrix) -> str:
    """A sha256 hex digest of `sigma`, rounded and ordered by sorted ticker pairs.

    See this module's docstring ("Design: mu/Sigma are digested, not
    embedded raw"). `sigma.tickers` is already sorted (TECH_SPEC.md §7);
    every `(ticker_i, ticker_j)` pair -- the full grid, not only the upper
    triangle -- is rendered, in that sorted-by-both-axes order.
    """
    tickers = sigma.tickers
    raw = "|".join(
        f"{ticker_i},{ticker_j}={_format_rounded(sigma.covariance(ticker_i, ticker_j))}"
        for ticker_i in tickers
        for ticker_j in tickers
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# The same six operational categories this module's own docstring, and
# `tests/test_identity_canonical_result.py`'s independently-maintained
# field-name denylist, both already name -- kept here as this module's own
# copy (not imported from the test) since production code must not depend
# on test code, mirroring the general "define once per consumer, verified
# independently" discipline this ticket's own test suite already applies
# to field *names*; this constant applies the identical substrings to
# `measured_value` *keys* instead. See "Design: every other domain type
# used here is already purely semantic, EXCEPT one" (above) for why this
# exists at all.
_OPERATIONAL_MEASURED_VALUE_KEY_SUBSTRINGS = (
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


def _strip_operational_measured_value_entries(
    measured_value: Mapping[str, float],
) -> dict[str, float]:
    """`measured_value`, minus any entry whose key matches an operational substring.

    Applied to every `CheckResult.measured_value` this module embeds, not
    only `check_cache_not_stale`'s own `"cache_age_seconds"` key -- see
    this module's docstring for the full rationale.
    """
    return {
        key: value
        for key, value in measured_value.items()
        if not any(
            substring in key.lower() for substring in _OPERATIONAL_MEASURED_VALUE_KEY_SUBSTRINGS
        )
    }


def _semantic_check_result(check: CheckResult) -> CheckResult:
    """`check`, with any operational `measured_value` entries stripped -- see above.

    `check.status`/`.affected_tickers`/`.threshold`/`.check_id` are never
    altered -- only `measured_value` is ever narrowed, and only when it
    genuinely contains an operational-looking key. Returns `check`
    unchanged (not a needless copy) when nothing was stripped.
    """
    stripped = _strip_operational_measured_value_entries(check.measured_value)
    if stripped == dict(check.measured_value):
        return check
    return dataclasses.replace(check, measured_value=stripped)


@dataclasses.dataclass(frozen=True)
class SemanticProvenance:
    """The semantic subset of `domain/market_data.py`'s `DataProvenance` -- TECH_SPEC.md §6.2.

    `DataProvenance` mixes semantic fields (`provider_name`,
    `adjustment_convention`, `as_of`, `lookback`, `aligned_start`,
    `aligned_end`) with operational ones (`retrieval_timestamp`,
    `cache_hit`, `cache_age`) TECH_SPEC.md §6.2's own "Outside" list names
    verbatim ("Data retrieval time; cache hit/miss; cache age"). This type
    carries only the first group -- built by `_semantic_provenance`,
    below, which is the one and only place any `DataProvenance` field is
    read for `CanonicalAnalyticalResult`'s sake; the three operational
    fields are never referenced.

    `adjustment_convention_id` is `DataProvenance.adjustment_convention.id`
    -- the convention's identity (`domain/conventions.py`), never a
    re-stated definition string, per TECH_SPEC.md §2.
    """

    provider_name: str
    adjustment_convention_id: str
    as_of: str
    lookback_seconds: float
    aligned_start: str | None
    aligned_end: str | None


def _semantic_provenance(provenance: DataProvenance) -> SemanticProvenance:
    """Build a `SemanticProvenance` from `provenance`, dropping its three operational fields."""
    return SemanticProvenance(
        provider_name=provenance.provider_name,
        adjustment_convention_id=provenance.adjustment_convention.id,
        as_of=provenance.as_of.isoformat(),
        lookback_seconds=provenance.lookback.total_seconds(),
        aligned_start=(
            provenance.aligned_start.isoformat() if provenance.aligned_start is not None else None
        ),
        aligned_end=(
            provenance.aligned_end.isoformat() if provenance.aligned_end is not None else None
        ),
    )


@dataclasses.dataclass(frozen=True)
class CanonicalAnalyticalResult:
    """The semantic analytical result `result_digest` hashes over -- TECH_SPEC.md §6.2.

    Built by `build_canonical_analytical_result` from a `RunContext` plus
    a fully-populated `RunArtifacts` (`pipeline/stages.py`, ticket 4.3).
    See this module's docstring, immediately above, for the full "Inside"/
    "Outside" accounting (including what is honestly absent -- binding
    constraints, cost, frontier points -- and why) and for why no field
    below carries any operational metadata.

    - `stage_results`: every stage's own `StageResult` (status, not
      duration -- `StageResult` has no duration field anywhere in this
      codebase).
    - `quality_checks` / `coverage`: STAGE 2's `DataQualityReport.results`
      / `HistoryCoverageReport.coverage`, the latter ticker-sorted.
      `quality_checks` entries have any operational `measured_value` key
      stripped first (see `_semantic_check_result`) -- `check_cache_not_
      stale`'s own `"cache_age_seconds"` entry is real, populated, and
      wall-clock-derived whenever the run's `PriceProvider` reports
      `cache_hit`/`cache_age` (e.g. `adapters/cache.py`'s
      `CachingPriceProvider`, already usable today).
    - `provenance`: STAGE 2's semantic provenance only (see
      `SemanticProvenance`).
    - `mu_digest` / `sigma_digest`: STAGE 3's mu/Sigma, digested (see this
      module's docstring), never embedded raw.
    - `realized_cagr`: STAGE 3's per-ticker `RealizedCAGR`
      (`{ticker: RealizedCAGR}`) -- a genuine mapping-of-dataclass field.
    - `current_weights` / `proposed_weights`: `context.portfolio` /
      `artifacts.optimization_result.weights` -- both `Weights`.
    - `current_expected_return` / `current_volatility` / `current_sharpe`
      / `current_marginal_risk` / `current_component_risk` /
      `current_concentration` / `top_risk_ticker` / `top_risk_share`:
      STAGE 4 ANALYZE's own output, verbatim.
    - `current_compliance`: STAGE 5 CHECK_MANDATE's `ComplianceReport` for
      `current_weights`.
    - `proposed_expected_return` / `proposed_volatility` /
      `proposed_sharpe` / `proposed_concentration`: STAGE 7 COMPARE's own
      proposed-side analytics (`ComparisonResult`). There is no
      `proposed_marginal_risk`/`proposed_component_risk` -- no stage in
      this codebase computes proposed-portfolio risk contributions; not
      invented here.
    - `proposed_compliance` / `proposed_compliance_within_tolerance`:
      STAGE 7's cross-checked proposed-portfolio `ComplianceReport`, plus
      the tolerance-aware verdict `RunArtifacts.proposed_compliance_
      within_tolerance` already carries (see that field's own docstring
      in `pipeline/stages.py`).
    - `optimization_diagnostics`: STAGE 6's `SolveDiagnostics` (exit
      status, iterations, message, objective value -- not binding
      constraints; see this module's docstring).
    - `trade_list`: STAGE 7's `TradeList` (trades, turnover -- not cost;
      see this module's docstring).
    - `delta_expected_return` / `delta_volatility` / `delta_sharpe` /
      `delta_effective_n`: STAGE 7's own deltas.
    - `explanation_statements`: STAGE 8's ordered `Statement`s, each
      already tagged with its own `template_id`.
    """

    stage_results: tuple[StageResult, ...]
    quality_checks: tuple[CheckResult, ...]
    coverage: tuple[TickerCoverage, ...]
    provenance: SemanticProvenance
    mu_digest: str
    sigma_digest: str
    realized_cagr: Mapping[str, RealizedCAGR]
    current_weights: Weights
    current_expected_return: PortfolioExpectedReturn
    current_volatility: PortfolioVolatility
    current_sharpe: PortfolioSharpeRatio
    current_marginal_risk: MarginalRiskContribution
    current_component_risk: ComponentRiskContribution
    current_concentration: ConcentrationMetrics
    top_risk_ticker: str | None
    top_risk_share: float | None
    current_compliance: ComplianceReport
    proposed_weights: Weights
    proposed_expected_return: PortfolioExpectedReturn
    proposed_volatility: PortfolioVolatility
    proposed_sharpe: PortfolioSharpeRatio
    proposed_concentration: ConcentrationMetrics
    proposed_compliance: ComplianceReport
    proposed_compliance_within_tolerance: bool
    optimization_diagnostics: SolveDiagnostics
    trade_list: TradeList
    delta_expected_return: float
    delta_volatility: float
    delta_sharpe: float
    delta_effective_n: float
    explanation_statements: tuple[Statement, ...]


def build_canonical_analytical_result(
    context: RunContext, artifacts: RunArtifacts
) -> CanonicalAnalyticalResult:
    """Assemble a `CanonicalAnalyticalResult` from a completed run's `context`/`artifacts`.

    Requires every artifact a full eight-stage PASS/WARN run produces to
    already be populated on `artifacts` (asserted below, mirroring
    `pipeline/stages.py`'s own `assert artifacts.<x> is not None, "..."`
    style for "a required upstream artifact is missing" -- a programming
    error, not a runtime condition this function itself decides how to
    handle).

    Does NOT decide whether/how to call this for a halted (FAILed) run --
    see this module's docstring; that is ticket 4.5's job, together with
    `RunRecord` itself.
    """
    assert artifacts.price_history is not None, (
        "build_canonical_analytical_result requires VALIDATE's PriceHistoryResult"
    )
    assert artifacts.coverage_report is not None, (
        "build_canonical_analytical_result requires VALIDATE's HistoryCoverageReport"
    )
    assert artifacts.quality_report is not None, (
        "build_canonical_analytical_result requires VALIDATE's DataQualityReport"
    )
    assert artifacts.mu is not None and artifacts.sigma is not None, (
        "build_canonical_analytical_result requires TRANSFORM's mu/Sigma"
    )
    assert (
        artifacts.current_expected_return is not None
        and artifacts.current_volatility is not None
        and artifacts.current_sharpe is not None
        and artifacts.current_marginal_risk is not None
        and artifacts.current_component_risk is not None
        and artifacts.current_concentration is not None
    ), "build_canonical_analytical_result requires ANALYZE's full output"
    assert artifacts.compliance_report is not None, (
        "build_canonical_analytical_result requires CHECK_MANDATE's ComplianceReport"
    )
    assert artifacts.optimization_result is not None, (
        "build_canonical_analytical_result requires OPTIMIZE's OptimizationResult"
    )
    assert artifacts.comparison_result is not None, (
        "build_canonical_analytical_result requires COMPARE's ComparisonResult"
    )
    assert artifacts.proposed_compliance_report is not None, (
        "build_canonical_analytical_result requires COMPARE's proposed ComplianceReport"
    )
    assert artifacts.explanation is not None, (
        "build_canonical_analytical_result requires EXPLAIN's Explanation"
    )

    coverage = tuple(
        artifacts.coverage_report.coverage[ticker]
        for ticker in sorted(artifacts.coverage_report.coverage)
    )
    comparison = artifacts.comparison_result

    return CanonicalAnalyticalResult(
        stage_results=tuple(artifacts.stage_results),
        quality_checks=tuple(
            _semantic_check_result(check) for check in artifacts.quality_report.results
        ),
        coverage=coverage,
        provenance=_semantic_provenance(artifacts.price_history.provenance),
        mu_digest=_digest_expected_returns(artifacts.mu),
        sigma_digest=_digest_covariance_matrix(artifacts.sigma),
        realized_cagr=dict(artifacts.realized_cagr),
        current_weights=context.portfolio,
        current_expected_return=artifacts.current_expected_return,
        current_volatility=artifacts.current_volatility,
        current_sharpe=artifacts.current_sharpe,
        current_marginal_risk=artifacts.current_marginal_risk,
        current_component_risk=artifacts.current_component_risk,
        current_concentration=artifacts.current_concentration,
        top_risk_ticker=artifacts.top_risk_ticker,
        top_risk_share=artifacts.top_risk_share,
        current_compliance=artifacts.compliance_report,
        proposed_weights=artifacts.optimization_result.weights,
        proposed_expected_return=comparison.proposed_expected_return,
        proposed_volatility=comparison.proposed_volatility,
        proposed_sharpe=comparison.proposed_sharpe,
        proposed_concentration=comparison.proposed_concentration,
        proposed_compliance=artifacts.proposed_compliance_report,
        proposed_compliance_within_tolerance=artifacts.proposed_compliance_within_tolerance,
        optimization_diagnostics=artifacts.optimization_result.diagnostics,
        trade_list=comparison.trade_list,
        delta_expected_return=comparison.delta_expected_return,
        delta_volatility=comparison.delta_volatility,
        delta_sharpe=comparison.delta_sharpe,
        delta_effective_n=comparison.delta_effective_n,
        explanation_statements=artifacts.explanation.statements,
    )


def result_digest(result: CanonicalAnalyticalResult) -> str:
    """The deterministic hash of `result` -- TECH_SPEC.md §6.1/§6.2's `result_digest`.

    Built entirely from `_canonical_repr(result)` (this module's single,
    explicit, generic canonical renderer) hashed with
    `hashlib.sha256(...).hexdigest()`, truncated to the first 12 hex
    characters -- matching `analysis_fingerprint`'s own `[:12]`
    convention (TECH_SPEC.md §6.1 names `result_digest` with the same
    truncation). Deterministic across repeated calls and across process
    runs: no wall-clock, random, or other non-semantic input is read
    anywhere in `_canonical_repr` or its helpers.
    """
    raw = _canonical_repr(result)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]
