"""Trivial smoke test for BUILD_BACKLOG.md ticket 0.3.

Confirms pytest is wired up correctly against the package scaffold
established by ticket 0.2, before any domain/pipeline logic exists.
"""

import portfolio_decision_engine


def test_portfolio_decision_engine_package_imports_successfully() -> None:
    """The top-level package installed in ticket 0.2 can be imported."""
    assert portfolio_decision_engine is not None
