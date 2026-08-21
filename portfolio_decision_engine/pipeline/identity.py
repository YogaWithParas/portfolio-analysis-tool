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

import hashlib
import os
import time

from portfolio_decision_engine.domain.mandate import mandate_rule_digest
from portfolio_decision_engine.pipeline.context import RunContext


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
# BUILD_BACKLOG.md ticket 4.4c -- NOT built here
# =============================================================================
#
# `result_digest` / `CanonicalAnalyticalResult` belong in this module per
# TECH_SPEC.md §3.1's file-layout table, but neither is defined yet.
# TECH_SPEC.md §6.2 defines `result_digest` over the pipeline's *analytical
# result*, not over `RunContext`'s semantic inputs alone (unlike
# `analysis_fingerprint` above) or over no input at all (unlike
# `execution_id` above) -- it necessarily cannot exist until a run actually
# produces a result to digest. This module does not build
# `CanonicalAnalyticalResult` or guess at its shape.
