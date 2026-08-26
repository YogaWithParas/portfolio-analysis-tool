"""Jinja global-function wiring shared by `api/app.py` and this package's own dedicated test
files.

IMPLEMENTATION_STATE.md Known Item 29 ("ticket 6.13b" -- a UI/UX polish
pass inserted between backlog tickets 6.13 and 6.14, since
BUILD_BACKLOG.md itself is frozen and does not contain this ticket).

`register_template_globals` is called once by `api/app.py`, on the real
`Jinja2Templates` environment every route renders through, and once by
each dedicated test file that renders one of this ticket's touched
partials (`_provenance_ribbon.html`, `_comparison.html`,
`_trade_list.html`, `_decision_summary.html`) via its own standalone
`jinja2.Environment` -- so the production app and the test suite's own
isolated partial-rendering harness always share the identical set of
Jinja globals, never two independently-typed registrations that could
drift apart.

Every function registered here is presentation-only (ticker display
names) -- none is imported by `domain/`, `pipeline/`, or `adapters/`, and
none performs any network I/O or financial calculation of its own.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from portfolio_decision_engine.web.security_names import (
    all_tickers_are_recognized_synthetic,
    is_recognized_synthetic_ticker,
    security_name,
)

if TYPE_CHECKING:
    import jinja2


def register_template_globals(env: "jinja2.Environment") -> None:
    """Register every Jinja global this ticket's partials call directly, by name.

    See this module's own docstring for why this single function is the
    one place both `api/app.py` and this ticket's own test files perform
    this registration.
    """
    env.globals["security_name"] = security_name
    env.globals["is_recognized_synthetic_ticker"] = is_recognized_synthetic_ticker
    env.globals["all_tickers_are_recognized_synthetic"] = all_tickers_are_recognized_synthetic
