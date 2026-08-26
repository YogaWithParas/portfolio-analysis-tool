"""Tests for `web/template_helpers.py`'s `register_template_globals` -- IMPLEMENTATION_STATE.md
Known Item 29 ("ticket 6.13b").
"""

from __future__ import annotations

import jinja2

from portfolio_decision_engine.web.security_names import (
    all_tickers_are_recognized_synthetic,
    is_recognized_synthetic_ticker,
    security_name,
)
from portfolio_decision_engine.web.template_helpers import register_template_globals


def test_register_template_globals_installs_exactly_the_expected_named_globals() -> None:
    env = jinja2.Environment(autoescape=True)
    before = set(env.globals)

    register_template_globals(env)

    installed = set(env.globals) - before
    assert installed == {
        "security_name",
        "is_recognized_synthetic_ticker",
        "all_tickers_are_recognized_synthetic",
    }


def test_register_template_globals_installs_the_real_functions_by_identity() -> None:
    """The registered globals are the exact same function objects `web/security_names.py`
    defines -- never a wrapper or a re-implementation that could drift."""
    env = jinja2.Environment(autoescape=True)
    register_template_globals(env)

    assert env.globals["security_name"] is security_name
    assert env.globals["is_recognized_synthetic_ticker"] is is_recognized_synthetic_ticker
    assert (
        env.globals["all_tickers_are_recognized_synthetic"]
        is all_tickers_are_recognized_synthetic
    )


def test_a_template_can_call_the_registered_security_name_global_directly() -> None:
    env = jinja2.Environment(autoescape=True)
    register_template_globals(env)

    template = env.from_string("{{ security_name('SYNA') }}|{{ security_name('ZZZZ') or '—' }}")
    assert template.render() == "Synthetic Asset A|—"
