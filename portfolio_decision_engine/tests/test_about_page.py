"""BUILD_BACKLOG.md ticket 6.10 -- `GET /about` (`web/templates/about.html`).

Acceptance criterion, verbatim: "Names specific defects with measured
magnitudes."

MVP_SPEC.md §4 screen S5 (read directly this session): "What the first
version got wrong, measured, and how this version makes each failure
impossible. Sourced directly from `V1_AUDIT.md`."

--- Why not `fastapi.testclient.TestClient` -------------------------------

Same environment gap `test_methodology_page.py`/`test_start_run_page.py`
already document (Known Item 25): `starlette.testclient` cannot be
imported in this environment. This file reuses the identical raw-ASGI-3
GET helper those files already established.

--- Why every magnitude below is cross-checked against the real source file,
never typed once into this test and trusted -------------------------------

Per this ticket's own standing instruction (citation integrity, Known
Item 26), every numeric magnitude this file asserts appears on the
rendered page is *also* independently asserted to appear, character for
character, in `research/V1_AUDIT.md`'s own raw text -- read directly by
this test from disk, not paraphrased from a prior session's summary.
`test_every_measured_v1_magnitude_appears_both_on_the_page_and_in_the_real_audit_file`
is the central test doing this; it never asserts a figure typed
independently into this file's own source without first proving that
exact figure is genuinely present in `research/V1_AUDIT.md`.

Every "how V2 prevents this" claim is separately verified against the
real, already-reviewed V2 source object it names (the conventions
register, `sharpe_ratio`'s and `compare_portfolios`'s own signatures,
`domain/optimizer.py`'s and `adapters/fixtures.py`'s own source text) --
mirroring `test_methodology_page.py`'s own `inspect.getsource`
precedent -- never carried forward from this ticket's brief unverified.
"""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import MutableMapping
from pathlib import Path
from typing import Any

import pytest

from portfolio_decision_engine.api import app as app_module
from portfolio_decision_engine.domain import comparison as comparison_module
from portfolio_decision_engine.domain import optimizer as optimizer_module
from portfolio_decision_engine.domain.analytics import sharpe_ratio
from portfolio_decision_engine.domain.conventions import REGISTER as CONVENTIONS_REGISTER

REPO_ROOT = Path(__file__).resolve().parents[2]
V1_AUDIT_TEXT = (REPO_ROOT / "research" / "V1_AUDIT.md").read_text(encoding="utf-8")
TECH_SPEC_TEXT = (REPO_ROOT / "TECH_SPEC.md").read_text(encoding="utf-8")


def _get(path: str) -> tuple[int, str]:
    """Send a GET request to `app_module.app` via raw ASGI 3, returning `(status, body_text)`.

    Mirrors `test_methodology_page.py`'s own `_get` helper exactly -- see
    that file's module docstring, "Why not TestClient", for the full
    rationale.
    """
    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": b"",
        "root_path": "",
        "headers": [],
        "client": ("testclient", 12345),
        "server": ("testserver", 80),
    }

    request_sent = False

    async def receive() -> MutableMapping[str, Any]:
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": b"", "more_body": False}
        return {"type": "http.disconnect"}

    messages: list[MutableMapping[str, Any]] = []

    async def send(message: MutableMapping[str, Any]) -> None:
        messages.append(message)

    asyncio.run(app_module.app(scope, receive, send))

    status_code = next(
        message["status"] for message in messages if message["type"] == "http.response.start"
    )
    body_text = b"".join(
        message.get("body", b"") for message in messages if message["type"] == "http.response.body"
    ).decode("utf-8")
    # Mirrors test_methodology_page.py's own whitespace-normalization
    # rationale: web/templates/about.html's prose is hand-wrapped at a
    # fixed column width in the source file; a browser (and every
    # assertion below) treats that internal whitespace exactly like any
    # other run of HTML whitespace between words.
    normalized_body = " ".join(body_text.split())
    return status_code, normalized_body


def test_get_about_returns_200_with_html_content_type() -> None:
    """`GET /about` returns HTTP 200 and an HTML response, not JSON or an error."""
    status_code, body = _get("/about")

    assert status_code == 200
    assert "<html" in body.lower()


# =============================================================================
# Central citation-integrity test: every measured magnitude this file
# asserts appears on the rendered page is independently proven to appear,
# character for character, in research/V1_AUDIT.md's own raw text --
# read directly from disk by this test, not typed here from memory.
# =============================================================================

# Each entry: (magnitude substring, the V1_AUDIT.md section it was read
# from this session, for a human reviewer's own cross-check).
_MEASURED_MAGNITUDES: tuple[tuple[str, str], ...] = (
    ("4.9897%", "§2.1"),
    ("6.4704%", "§2.1"),
    ("7.5926%", "§2.1"),
    ("2.6029", "§2.1"),
    ("78.3%", "§2.1"),
    ("5.4127%", "§2.1"),
    ("8.7386%", "§2.1"),
    ("0.9922", "§2.1"),
    ("0.9453", "§2.1"),
    ("4.7% of Sharpe forgone", "§2.1"),
    ("2.2% more risk than necessary", "§2.1"),
    ("5.8443%", "§2.1"),
    ("5.9751%", "§2.1"),
    ("0.943", "§2.1"),
    ("0.077", "§2.1"),
    ("[0.068, 0.080, 0.020, 0.832]", "§2.1"),
    ("0.9313", "§2.1"),
    ("[0.015, 0.063, 0.014, 0.909]", "§2.1"),
    ("0.9690", "§2.1"),
    ("[0.40, 0.30, 0.20, 0.10]", "§3.1"),
    ("{'A': 0.500, 'B': 0.375, 'D': 0.125}", "§3.1"),
    ("Open = Close", "§3.7"),
    ("High = Close × 1.01", "§3.7"),
    ("Low = Close × 0.99", "§3.7"),
    ("1,000,000", "§3.7"),
    ("line 688", "§5.1"),
    ("73 lines", "§0 / §5.1"),
    ("22 verified discrepancies", "§6.1"),
    ('"⭐⭐⭐⭐⭐ Expert"', "§0 / §6.2"),
    ("0 tests, 0 classes, 0 type hints, 0 logging statements, and 47", "§0"),
)


@pytest.mark.parametrize(
    "magnitude,section", _MEASURED_MAGNITUDES, ids=[m for m, _ in _MEASURED_MAGNITUDES]
)
def test_every_measured_v1_magnitude_appears_both_on_the_page_and_in_the_real_audit_file(
    magnitude: str, section: str
) -> None:
    """Each figure is proven present in `research/V1_AUDIT.md`'s own raw text, then on the page.

    Failing the first assertion means this test file itself mis-cited the
    audit; failing the second means the rendered page dropped or altered
    a figure the audit actually measured.
    """
    assert magnitude in V1_AUDIT_TEXT, (
        f"{magnitude!r} (claimed to be from V1_AUDIT.md {section}) was not found in the real "
        "research/V1_AUDIT.md text -- this test's own citation is wrong."
    )

    _, body = _get("/about")
    assert magnitude in body, (
        f"{magnitude!r} (verified present in V1_AUDIT.md {section}) does not appear on the "
        "rendered /about page."
    )


def test_692_and_764_the_dead_click_handlers_unreachable_line_range_appear() -> None:
    """The unreachable-code line range (692, 764) from V1_AUDIT.md §5.1 appears on the page."""
    assert "692" in V1_AUDIT_TEXT
    assert "764" in V1_AUDIT_TEXT

    _, body = _get("/about")
    assert "692" in body
    assert "764" in body


def test_none_of_v1_audits_own_flagged_emoji_appear_on_the_about_page() -> None:
    """None of `V1_AUDIT.md` §5.7's own named emoji (V1's "consumer visual register") appear.

    The five-star character used to quote V1's own literal "Expert"
    self-rating (§0/§6.2) is a deliberate citation of V1's claim, not a
    register violation, and is exempted here -- see
    `test_every_measured_v1_magnitude_appears_both_on_the_page_and_in_the_real_audit_file`
    above for that quote's own citation proof.
    """
    flagged_emoji = ("🚀", "📊", "⚡", "🏆", "🛡️", "🎯", "👆", "✅", "❌", "🔸", "🔹", "🧪")
    for emoji in flagged_emoji:
        assert emoji in V1_AUDIT_TEXT, f"{emoji!r} expected in V1_AUDIT.md §5.7's own list"

    _, body = _get("/about")
    for emoji in flagged_emoji:
        assert emoji not in body, f"{emoji!r} (one of V1's own flagged emoji) appears on /about"


def test_page_states_it_deliberately_avoids_v1s_self_assessment_register() -> None:
    """The page states plainly that it avoids the exact register `V1_AUDIT.md` §6.2 flagged."""
    _, body = _get("/about")

    assert (
        '"Expert," "production-ready," "enterprise-ready" or similar self-assessment language'
        in body
    )


def test_page_does_not_claim_the_v1_readme_rewrite_ticket_is_already_done() -> None:
    """Ticket 6.14 (the README rewrite) is honestly disclosed as not yet built."""
    _, body = _get("/about")

    assert "has not been built as of this page" in body
    assert "ticket (6.14)" in body


# =============================================================================
# Live-counted claims -- test_function_count / test_file_count /
# print_call_count are read live from the real source tree by
# api/app.py's own _count_test_suite / _count_runtime_print_calls, never
# a number typed once into the template. These tests call those exact
# functions directly and confirm the identical values are what the
# rendered page actually shows -- so the two can never silently diverge.
# =============================================================================


def test_disclosed_test_suite_counts_match_the_apps_own_live_count_function() -> None:
    """The page's disclosed test-function/test-file counts equal `_count_test_suite()`'s result."""
    real_function_count, real_file_count = app_module._count_test_suite()

    # Guard against a vacuous pass: this codebase's real test suite is
    # certainly larger than V1's own "0 tests" (V1_AUDIT.md §0/§4.6).
    assert real_function_count > 0
    assert real_file_count > 0

    _, body = _get("/about")
    assert f"{real_function_count}</strong> test functions" in body
    assert f"{real_file_count}</strong> dedicated test files" in body


def test_disclosed_print_call_count_matches_the_apps_own_live_count_function_and_is_zero() -> (
    None
):
    """The page's disclosed print()-call count matches `_count_runtime_print_calls()`, and is 0."""
    real_print_count = app_module._count_runtime_print_calls()

    assert real_print_count == 0

    _, body = _get("/about")
    assert f"currently counts <strong>{real_print_count}</strong>" in body


def test_zero_print_calls_is_independently_confirmed_by_the_ticket_4_7_invariant_scanner() -> None:
    """Cross-checks the page's "0 print() calls" claim against ticket 4.7's own, separately
    maintained AST scanner (`tests/test_no_print_statements.py`'s `find_print_calls`), not
    merely against this ticket's own reimplementation of the same idea."""
    from portfolio_decision_engine.tests.test_no_print_statements import (
        SCANNED_ROOTS,
        find_print_calls,
    )

    total_violations = sum(len(find_print_calls(root)) for root in SCANNED_ROOTS)

    assert total_violations == 0
    assert total_violations == app_module._count_runtime_print_calls()


# =============================================================================
# "How V2 prevents this" claims -- each independently verified this
# session against the real V2 source object it names.
# =============================================================================


def test_ret_arith_ann_where_used_quote_is_the_real_conventions_register_string() -> None:
    """The page's quoted `RET_ARITH_ANN.where_used` string is the real, live register value."""
    ret_arith_ann = next(c for c in CONVENTIONS_REGISTER if c.id == "RET_ARITH_ANN")
    assert ret_arith_ann.where_used == (
        "The only convention permitted on the risk/return plane, and the "
        "optimizer's objective."
    )

    _, body = _get("/about")
    assert ret_arith_ann.where_used in body


def test_ret_cagr_realized_where_used_quote_is_the_real_conventions_register_string() -> None:
    """The page's quoted `RET_CAGR_REALIZED.where_used` string is the real, live register value."""
    ret_cagr_realized = next(c for c in CONVENTIONS_REGISTER if c.id == "RET_CAGR_REALIZED")
    assert ret_cagr_realized.where_used == (
        "Backward-looking analytics table only. Never plotted on the plane."
    )

    _, body = _get("/about")
    assert ret_cagr_realized.where_used in body


def test_sharpe_ratio_signature_takes_computed_return_and_volatility_never_raw_mu_sigma() -> (
    None
):
    """`sharpe_ratio`'s real parameters are `(expected_return, volatility, risk_free_rate)`."""
    parameters = list(inspect.signature(sharpe_ratio).parameters)

    assert parameters == ["expected_return", "volatility", "risk_free_rate"]
    assert "mu" not in parameters
    assert "sigma" not in parameters
    assert "weights" not in parameters


def test_compare_portfolios_signature_takes_exactly_one_mu_and_one_sigma_for_both_sides() -> (
    None
):
    """`compare_portfolios` has no `current_mu`/`proposed_mu` pair -- exactly one `mu`/`sigma`."""
    parameters = list(inspect.signature(comparison_module.compare_portfolios).parameters)

    assert parameters == ["current", "proposed", "mu", "sigma", "risk_free_rate"]
    assert "current_mu" not in parameters
    assert "proposed_mu" not in parameters


def test_optimizer_deterministic_starting_point_quote_is_the_real_source_text() -> None:
    """The page's quoted determinism sentence is the real, verbatim text in `domain/optimizer.py`.

    `domain/optimizer.py`'s own docstring hand-wraps this sentence across
    source lines at a different column position than this test's own
    line -- normalizing whitespace (mirroring `_get`'s own rationale
    above) compares the same contiguous words without depending on
    incidental line-wrap position in either file.
    """
    real_source = " ".join(inspect.getsource(optimizer_module).split())

    quote = (
        "SLSQP is deterministic given a fixed starting point; the starting point is derived "
        "from the input, not randomised."
    )
    assert quote in real_source

    _, body = _get("/about")
    assert (
        "SLSQP is deterministic given a fixed starting point; the starting point is derived "
        "from the input, not randomised." in body
    )


def test_optimizer_equal_weight_starting_point_literal_is_the_real_source_text() -> None:
    """`x0 = np.full(n, 1.0 / n, dtype=float)` is the real literal line in `domain/optimizer.py`."""
    real_source = inspect.getsource(optimizer_module)

    assert "x0 = np.full(n, 1.0 / n, dtype=float)" in real_source

    _, body = _get("/about")
    assert "x0 = np.full(n, 1.0 / n, dtype=float)" in body


def test_fixture_provider_synthetic_data_disclosure_quote_is_the_real_source_text() -> None:
    """The page's quoted "entirely SYNTHETIC" disclosure is `adapters/fixtures.py`'s own text."""
    from portfolio_decision_engine.adapters import fixtures as fixtures_module

    # Normalizing whitespace for the same reason as the optimizer.py check
    # above -- this docstring hand-wraps "market" and "prices" across a
    # source line boundary.
    real_source = " ".join(inspect.getsource(fixtures_module).split())

    quote = "entirely SYNTHETIC, clearly-labelled data"
    assert quote in real_source
    assert "NOT real historical market prices for any real security" in real_source

    _, body = _get("/about")
    assert quote in body
    assert "NOT real historical market prices for any real security" in body


def test_yfinance_provider_auto_adjust_true_claim_is_the_real_source_text() -> None:
    """`auto_adjust=True` is genuinely passed in `adapters/market_data.py`'s real source."""
    from portfolio_decision_engine.adapters import market_data as market_data_module

    real_source = inspect.getsource(market_data_module)

    assert "auto_adjust=True" in real_source

    _, body = _get("/about")
    assert "auto_adjust=True" in body


def test_optimizer_module_has_no_random_sampling_call_anywhere() -> None:
    """`domain/optimizer.py` genuinely contains no `np.random`/random-sampling call -- verified
    directly, not merely asserted by the page's own prose."""
    real_source = inspect.getsource(optimizer_module)

    assert "np.random" not in real_source
    assert "random.random" not in real_source


def test_tech_spec_explicitly_excludes_click_to_explore_on_the_frontier() -> None:
    """TECH_SPEC.md §1.1 genuinely excludes click-to-explore -- the page's own paraphrase
    of this real, live constraint is grounded in the actual spec text, not invented."""
    assert "Explicitly excluded:** click-to-explore on the frontier." in TECH_SPEC_TEXT

    _, body = _get("/about")
    assert "explicitly excludes click-to-explore on the frontier" in body


def test_page_links_back_to_start_a_run_and_to_methodology() -> None:
    """The page links back to `/` and to `/methodology`, matching the other static pages."""
    _, body = _get("/about")

    assert 'href="/"' in body
    assert 'href="/methodology"' in body
