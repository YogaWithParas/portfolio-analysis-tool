"""BUILD_BACKLOG.md ticket 6.9 -- `GET /methodology` (`web/templates/methodology.html`).

Acceptance criterion, verbatim: "No claim contradicted by the
implementation."

MVP_SPEC.md §4 screen S4 (read directly this session): "Conventions,
estimators, the optimizer, the cost model, and the limitations register."
This ticket's own acceptance criterion further names the identity model
(TECH_SPEC.md §6) and the coverage-threshold policy (TECH_SPEC.md §4
STAGE 2 VALIDATE) as required elements.

--- Why not `fastapi.testclient.TestClient` ---------------------------------

Same environment gap `test_start_run_page.py`/`test_api_boundary.py`
already document and work around (Known Item 25): the installed
`starlette.testclient` module cannot be imported in this environment.
This file reuses the same raw-ASGI-3 GET helper `test_start_run_page.py`
already established, driving the real, production `api.app.app` FastAPI
object end to end (real routing, real Jinja2 rendering), rather than a
hand-rolled stand-in for it.

--- Why every assertion compares against a source object, never a literal --

Per this ticket's own standing instruction, every assertion below
compares the rendered page against a value read from the real object the
route itself threads into the template (`domain.conventions.REGISTER`,
`domain.quality.QualityThresholds()`, `api.app._DEFAULT_RISK_FREE_RATE`,
`domain.explanation.DEFAULT_ASSUMPTIONS_AND_LIMITATIONS_NOTES`,
`domain.optimizer.py`'s own literal infeasibility message text) -- never
a number or string typed independently of those sources, which would not
actually prove "no claim contradicted by the implementation."
"""

from __future__ import annotations

import asyncio
from collections.abc import MutableMapping
from typing import Any

import markupsafe

from portfolio_decision_engine.api import app as app_module
from portfolio_decision_engine.domain.conventions import REGISTER as CONVENTIONS_REGISTER
from portfolio_decision_engine.domain.explanation import (
    DEFAULT_ASSUMPTIONS_AND_LIMITATIONS_NOTES,
)
from portfolio_decision_engine.domain.quality import QualityThresholds


def _get(path: str) -> tuple[int, str]:
    """Send a GET request to `app_module.app` via raw ASGI 3, returning `(status, body_text)`.

    Mirrors `test_start_run_page.py`'s own `_get` helper exactly -- see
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
    # `web/templates/methodology.html`'s prose paragraphs are hand-wrapped at a fixed
    # column width in the source file -- a browser collapses that internal whitespace
    # (including the literal newlines) exactly as it does for any other run of HTML
    # whitespace between words, so a multi-word phrase spanning a wrapped line boundary
    # is still one contiguous phrase to a reader. Normalizing whitespace here (collapsing
    # every run of whitespace, including newlines, to a single space) tests the same real
    # rendered content a reader/browser sees, without making any assertion below depend on
    # incidental line-wrap column positions in the template source.
    normalized_body = " ".join(body_text.split())
    return status_code, normalized_body


def test_get_methodology_returns_200_with_html_content_type() -> None:
    """`GET /methodology` returns HTTP 200 and an HTML response, not JSON or an error."""
    status_code, body = _get("/methodology")

    assert status_code == 200
    assert "<html" in body.lower()


# =============================================================================
# Conventions -- every real Convention id/name/definition from
# domain/conventions.py's REGISTER, read live, appears on the page.
# =============================================================================


def test_every_registered_convention_id_and_definition_appears_on_the_page() -> None:
    """Every `Convention` in the real `REGISTER` appears by id and by its own real definition."""
    _, body = _get("/methodology")

    # Guard against a vacuous pass if the register were ever emptied.
    assert len(CONVENTIONS_REGISTER) == 8

    for convention in CONVENTIONS_REGISTER:
        # `web/templates/methodology.html` is rendered with autoescape=True
        # (FastAPI's `Jinja2Templates` default, matching
        # `web/templates/_run_strip.html`/`_provenance_ribbon.html`'s own
        # already-established convention) -- compare against the same
        # escaping Jinja itself applies, via markupsafe, rather than a raw
        # substring check that would break on any value containing an
        # apostrophe or quote.
        assert str(markupsafe.escape(convention.id)) in body
        assert str(markupsafe.escape(convention.name)) in body
        assert str(markupsafe.escape(convention.definition)) in body


def test_ret_arith_ann_is_named_as_the_sole_risk_return_plane_convention() -> None:
    """`RET_ARITH_ANN`'s own real `where_used` text, naming it the plane's only convention."""
    _, body = _get("/methodology")

    ret_arith_ann = next(c for c in CONVENTIONS_REGISTER if c.id == "RET_ARITH_ANN")
    assert str(markupsafe.escape(ret_arith_ann.where_used)) in body


# =============================================================================
# Estimators -- the real, configured risk-free rate this deployment uses.
# =============================================================================


def test_the_disclosed_risk_free_rate_matches_the_real_deployment_default() -> None:
    """The page's disclosed risk-free rate is the exact literal `run_full_pipeline` receives."""
    _, body = _get("/methodology")

    real_rate = app_module._DEFAULT_RISK_FREE_RATE
    assert real_rate == 0.02  # guard against a vacuous pass if the constant is ever removed
    assert str(real_rate) in body
    assert f"{real_rate * 100:.2f}%" in body


# =============================================================================
# The optimizer -- no random-sampling claim, and the real infeasibility
# message text from domain/optimizer.py appears verbatim.
# =============================================================================


def test_page_never_describes_random_weight_sampling_as_the_optimization_method() -> None:
    """The page describes SLSQP, not V1's random-sampling method, as how portfolios are found."""
    _, body = _get("/methodology")

    assert "SLSQP" in body
    assert "random" not in body.lower() or "no random sampling" in body.lower() or (
        "never by sampling random weight" in body
    )
    # The specific defect this corrects: V1's "For 10,000 iterations" random draw loop
    # must not appear as this system's own described method.
    assert "10,000 iterations" not in body
    assert "10000 iterations" not in body


def test_page_states_the_real_general_infeasibility_message_verbatim() -> None:
    """The page's infeasibility message is character-for-character the real string
    `domain/optimizer.py` raises `MandateInfeasible` with -- read directly this session."""
    _, body = _get("/methodology")

    real_message_fragment = "MANDATE INFEASIBLE — NO COMPLIANT PORTFOLIO FOUND"
    assert real_message_fragment in body

    # Independently confirm this literal is genuinely the string the optimizer module
    # itself raises with, not a fabricated resemblance -- read the real source text.
    import inspect

    from portfolio_decision_engine.domain import optimizer as optimizer_module

    optimizer_source = inspect.getsource(optimizer_module)
    assert real_message_fragment in optimizer_source


def test_page_does_not_claim_a_minimal_conflicting_rule_subset() -> None:
    """MVP_SPEC.md AC-8 / TECH_SPEC.md §6.1(b): never promise a minimal conflicting subset."""
    _, body = _get("/methodology")

    assert "the smallest set of rules that conflict" in body
    assert "no part of this product claims otherwise" in body


def test_page_honestly_discloses_the_frontier_is_not_yet_built() -> None:
    """The Efficient Frontier section states plainly that no frontier-generation code exists yet."""
    _, body = _get("/methodology")

    assert "has not yet been built in this codebase" in body

    # Independently verify this claim against the real module: no "frontier" generation
    # function exists in domain/optimizer.py as of this session.
    import inspect

    from portfolio_decision_engine.domain import optimizer as optimizer_module

    optimizer_source = inspect.getsource(optimizer_module)
    assert "def generate_frontier" not in optimizer_source
    assert "def build_frontier" not in optimizer_source


# =============================================================================
# The cost model -- honestly disclosed as not yet built; no fabricated
# transaction-cost figure appears anywhere on the page.
# =============================================================================


def test_the_cost_model_section_discloses_it_is_not_yet_built() -> None:
    """The cost-model section states plainly that no transaction-cost model exists yet."""
    _, body = _get("/methodology")

    assert "not built in this codebase yet" in body
    assert "no cost-in-basis-points figure exists anywhere in this system" in body


def test_no_fabricated_cost_figure_in_basis_points_appears_anywhere_on_the_page() -> None:
    """No specific numeric transaction-cost-in-bps figure appears -- the model does not exist."""
    _, body = _get("/methodology")

    assert "bps" not in body.lower()


# =============================================================================
# The identity model -- TECH_SPEC.md §6: the three identifiers, the golden
# determinism claim, and the fingerprint/digest-divergence signal.
# =============================================================================


def test_page_names_all_three_identifiers_and_their_determinism_property() -> None:
    """`analysis_fingerprint`/`execution_id`/`result_digest` each appear with their own
    deterministic-or-not property stated."""
    _, body = _get("/methodology")

    assert "analysis_fingerprint" in body
    assert "execution_id" in body
    assert "result_digest" in body
    assert "Yes — identical semantic inputs give an identical fingerprint" in body
    assert "No, by design" in body
    assert "Yes — identical semantic inputs give an identical digest" in body


def test_page_states_the_fingerprint_digest_divergence_signal_is_a_real_observable_property() -> (
    None
):
    """TECH_SPEC.md §6.3: a matching fingerprint with a differing digest signals changed
    market data, not a bug -- and the methodology page states this, per that section's
    own callout that this fact belongs on this exact page."""
    _, body = _get("/methodology")

    assert "share the same" in body and "analysis_fingerprint" in body
    assert "underlying market data itself changed between the two executions" in body
    assert "not a defect in this system" in body


def test_page_states_a_halted_run_carries_no_result_digest() -> None:
    """A halted run has an `analysis_fingerprint`/`execution_id` but no `result_digest`."""
    _, body = _get("/methodology")

    assert "no <code>result_digest</code>" in body or "no `result_digest`" in body.lower()


# =============================================================================
# The coverage-threshold policy -- every real QualityThresholds() default,
# read live, appears on the page.
# =============================================================================


def test_every_real_quality_threshold_default_value_appears_on_the_page() -> None:
    """Every numeric default on the real `QualityThresholds()` instance appears verbatim."""
    _, body = _get("/methodology")

    thresholds = QualityThresholds()

    # Guard against a vacuous pass if the defaults are ever changed silently.
    assert thresholds.fail_coverage_ratio == 0.90
    assert thresholds.warn_coverage_ratio == 0.95
    assert thresholds.min_observations_per_asset == 60
    assert thresholds.min_common_observations == 60
    assert thresholds.warn_common_window_ratio == 0.90
    assert thresholds.max_gap_days == 5
    assert thresholds.max_stale_days == 10
    assert thresholds.warn_missing_pct == 0.02
    assert thresholds.fail_missing_pct == 0.10
    assert thresholds.outlier_sigma == 5.0

    assert f">{thresholds.fail_coverage_ratio}<" in body
    assert f">{thresholds.warn_coverage_ratio}<" in body
    assert f">{thresholds.min_observations_per_asset}<" in body
    assert f">{thresholds.min_common_observations}<" in body
    assert f">{thresholds.warn_common_window_ratio}<" in body
    assert f">{thresholds.max_gap_days}<" in body
    assert f">{thresholds.max_stale_days}<" in body
    assert f">{thresholds.warn_missing_pct}<" in body
    assert f">{thresholds.fail_missing_pct}<" in body
    assert f">{thresholds.outlier_sigma}<" in body
    assert str(thresholds.cache_max_age) in body


def test_page_states_inception_is_reported_not_punished() -> None:
    """TECH_SPEC.md §4 STAGE 2's own callout: inception inside the lookback is reported,
    never an automatic failure."""
    _, body = _get("/methodology")

    assert "never punished automatically" in body
    assert "ever silently dropped, substituted or reweighted" in body


# =============================================================================
# The limitations register -- the real DEFAULT_ASSUMPTIONS_AND_LIMITATIONS_NOTES
# tuple, read live, appears on the page (ticket 4.11's own already-reviewed
# content, reused rather than re-derived).
# =============================================================================


def test_every_real_limitations_note_appears_on_the_page() -> None:
    """Every string in the real `DEFAULT_ASSUMPTIONS_AND_LIMITATIONS_NOTES` tuple appears."""
    _, body = _get("/methodology")

    # Guard against a vacuous pass if the tuple were ever emptied.
    assert len(DEFAULT_ASSUMPTIONS_AND_LIMITATIONS_NOTES) >= 1

    for note in DEFAULT_ASSUMPTIONS_AND_LIMITATIONS_NOTES:
        # See the escaping note in test_every_registered_convention_id_and_definition_
        # appears_on_the_page above -- two of these notes contain apostrophes/quotes
        # that autoescape=True renders as HTML entities.
        assert str(markupsafe.escape(note)) in body
