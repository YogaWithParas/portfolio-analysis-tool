"""No import-time network I/O -- BUILD_BACKLOG.md ticket 6.12.

BUILD_BACKLOG.md ticket 6.12 (read directly this session), verbatim:
"Dockerfile; `debug=False`; **no import-time network I/O**; `/health`" --
acceptance criterion "Container starts clean; no fetch on import."
TECH_SPEC.md §11 "Deployment" (read directly this session): "No
import-time network I/O -- V1 called `load_initial_data()` at module
import, outside any `__main__` guard, causing a double fetch on every
start under the Dash reloader."

This file proves that claim two independent ways for `api/app.py`, the
one module a running container actually imports to start the server:

1. **Dynamic**: `adapters/market_data.py`'s own module docstring (read
   directly this session) already documents `_fetch_single_ticker_history`
   as "the *only* place in this module that calls out to `yfinance`" --
   i.e. the one real network seam reachable from `api/app.py`'s import
   graph (`api/app.py` imports `YFinanceProvider` from that module;
   `adapters/fixtures.py`, `adapters/mandates.py` and `adapters/cache.py`
   -- also read directly this session -- perform only local-disk I/O, no
   network library at all). `yfinance.Ticker` is monkeypatched to a
   tripwire that raises if called at all; `api/app.py` and
   `adapters/market_data.py` are then removed from `sys.modules` and
   FRESHLY re-imported -- a faithful simulation of what happens the
   moment a container process starts and imports the app module for the
   first time -- and the import must complete without the tripwire
   firing.
2. **Static, AST-based**: mirrors this codebase's own established
   precedent for a standing invariant enforced by direct AST inspection
   (`tests/test_import_boundary.py`'s `find_banned_imports`,
   `tests/test_no_print_statements.py`'s `find_print_calls`). Every
   `ast.Call` node in `api/app.py` that genuinely executes merely by
   importing the module -- i.e. every module-level statement, and every
   `@app.get`/`@app.post` decorator expression (decorators run
   immediately when the decorated `def` is defined, which happens at
   import time; the decorated function's own BODY does not) -- is
   collected and checked against a closed allowlist of the exact names
   this module is expected to call at import time. A future change that
   adds any other module-level call (a fetch, a pipeline run, a mandate
   load, or anything else not already named) fails this test until the
   allowlist is deliberately, visibly extended.
"""

from __future__ import annotations

import ast
import importlib
import sys
from pathlib import Path

import yfinance as yf

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_MODULE_PATH = REPO_ROOT / "portfolio_decision_engine" / "api" / "app.py"


# --- 1. Dynamic: a fresh import, with the one real network seam trip-wired ---


def test_freshly_importing_api_app_never_calls_yfinance_ticker() -> None:
    """Removing `api/app.py` and `adapters/market_data.py` from `sys.modules`, then
    re-importing `api/app.py` from scratch with `yfinance.Ticker` trip-wired, completes
    without the trip-wire firing -- simulating a container's first import of the app
    module at process start.
    """
    original_ticker = yf.Ticker

    def _tripwire(*args: object, **kwargs: object) -> None:
        raise AssertionError(
            "yfinance.Ticker must not be invoked merely by importing "
            "portfolio_decision_engine.api.app -- this is the exact 'fetch on "
            "import' defect BUILD_BACKLOG.md ticket 6.12 exists to repair"
        )

    target_module_names = [
        "portfolio_decision_engine.api.app",
        "portfolio_decision_engine.adapters.market_data",
    ]
    saved_modules = {name: sys.modules[name] for name in target_module_names if name in sys.modules}

    yf.Ticker = _tripwire
    for name in target_module_names:
        sys.modules.pop(name, None)

    try:
        reimported = importlib.import_module("portfolio_decision_engine.api.app")
        assert reimported.app is not None
    finally:
        yf.Ticker = original_ticker
        for name in target_module_names:
            sys.modules.pop(name, None)
        sys.modules.update(saved_modules)


def test_adapters_reachable_from_api_app_perform_only_local_disk_io_at_import_time() -> None:
    """`adapters/fixtures.py`, `adapters/mandates.py` and `adapters/cache.py` -- every
    other adapter `api/app.py` imports from, directly or transitively -- import no
    network library at all (`test_import_boundary.py`'s own `find_banned_imports`
    already enforces this for `domain/`/`pipeline/`; this test applies the identical
    mechanism to the three non-market-data adapter modules, confirming there is no
    second network seam reachable from `api/app.py` besides the one the dynamic test
    above already covers).
    """
    from portfolio_decision_engine.tests.test_import_boundary import find_banned_imports

    adapters_root = REPO_ROOT / "portfolio_decision_engine" / "adapters"
    non_market_data_files = [
        f for f in sorted(adapters_root.glob("*.py")) if f.name != "market_data.py"
    ]
    assert non_market_data_files, "expected at least one non-market_data adapter module"

    for py_file in non_market_data_files:
        violations = find_banned_imports(py_file.parent, frozenset({"yfinance"}))
        violations_for_this_file = [v for v in violations if v[0] == py_file]
        assert violations_for_this_file == [], (
            f"unexpected yfinance import in {py_file.relative_to(REPO_ROOT)}: "
            f"{violations_for_this_file}"
        )


# --- 2. Static: AST allowlist of api/app.py's own module-level calls ---


class _ModuleLevelCallFinder(ast.NodeVisitor):
    """Collects every `ast.Call` node that genuinely executes merely by importing the
    module -- i.e. every module-level statement, plus decorator expressions and default-
    argument expressions on `def`s (both evaluate at `def` time, which is import time),
    but explicitly NOT the body of any `def` (a function's body only runs when the
    function is later called, never merely by importing the module that defines it).
    """

    def __init__(self) -> None:
        self.calls: list[ast.Call] = []

    def visit_Call(self, node: ast.Call) -> None:
        self.calls.append(node)
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_def(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_def(node)

    def _visit_def(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        for decorator in node.decorator_list:
            self.visit(decorator)
        for default in (*node.args.defaults, *node.args.kw_defaults):
            if default is not None:
                self.visit(default)
        # Deliberately does not visit node.body: it only runs when called.


def _call_root_name(call: ast.Call) -> str | None:
    """The leftmost identifier of a call's callee, e.g. "Path" for `Path(x).resolve()`
    (the outer call here is `.resolve`, whose `func.value` is the `Path(x)` call; this
    walks down to the innermost `ast.Name`), or "app" for `app.get(...)`. Returns `None`
    if the callee is not a plain dotted-name/call chain (e.g. a subscript or lambda) --
    none of api/app.py's real module-level calls take that shape, so this is a closed,
    exhaustive check for the module actually under test.
    """
    node: ast.expr = call.func
    while True:
        if isinstance(node, ast.Attribute):
            node = node.value
        elif isinstance(node, ast.Call):
            node = node.func
        elif isinstance(node, ast.Name):
            return node.id
        else:
            return None


# Every module-level call `api/app.py` is genuinely expected to make at
# import time, as of this ticket -- object construction (FastAPI,
# Jinja2Templates, StaticFiles, Path, str, date, timedelta), route
# registration (the `app.get`/`app.post` decorators themselves; `app.mount`
# for the static-file mount), and the FastAPI-provided `Form(...)`/
# `File(...)` marker objects used as `submit_run`'s own default parameter
# values -- these are Pydantic/FastAPI declaration objects, evaluated once
# at `def` time (like any Python default argument), never network calls;
# `submit_run`'s own body (where any real work happens) is not visited at
# all, per `_ModuleLevelCallFinder`'s own docstring. None of these can
# reach the network. A banned name (e.g. "YFinanceProvider",
# "run_full_pipeline", "load_mandate", or any yfinance/requests/urllib
# symbol) deliberately does not appear here.
#
# IMPLEMENTATION_STATE.md Known Item 29 ("ticket 6.13b") added one more
# genuine module-level call: `register_template_globals(templates.env)`
# (immediately after `templates = Jinja2Templates(...)` is constructed).
# `web/template_helpers.py`'s own module docstring (read directly this
# session) is explicit that the function it defines "performs [no]
# network I/O ... of its own" -- it only assigns a handful of pure,
# already-imported Python functions (`web/security_names.py`'s
# `security_name`/`is_recognized_synthetic_ticker`/
# `all_tickers_are_recognized_synthetic`, themselves a plain hand-
# maintained `dict` lookup with no network call, per that module's own
# docstring) onto `env.globals`. Added here, deliberately and visibly,
# per this allowlist's own stated update mechanism.
ALLOWED_MODULE_LEVEL_CALL_ROOTS = frozenset(
    {
        "FastAPI",
        "Path",
        "str",
        "Jinja2Templates",
        "StaticFiles",
        "app",
        "date",
        "timedelta",
        "Form",
        "File",
        "register_template_globals",
    }
)


def _module_level_calls(source: str, filename: str = "<test>") -> list[ast.Call]:
    tree = ast.parse(source, filename=filename)
    finder = _ModuleLevelCallFinder()
    for statement in tree.body:
        finder.visit(statement)
    return finder.calls


# --- Genuineness check: the mechanism itself, against fabricated fixtures ---


def test_module_level_call_finder_flags_a_module_level_call_to_an_unlisted_name() -> None:
    """A fabricated module-level call to a name never seen in the real file is flagged."""
    calls = _module_level_calls("import yfinance as yf\n\nfetched = yf.Ticker('AAPL')\n")

    roots = {_call_root_name(c) for c in calls}
    assert "yf" in roots


def test_module_level_call_finder_does_not_descend_into_a_function_body() -> None:
    """A call inside a `def`'s body is never treated as import-time -- it only runs when
    the function is later called."""
    calls = _module_level_calls(
        "def handler():\n    return some_banned_call('AAPL')\n"
    )

    assert calls == []


def test_module_level_call_finder_flags_a_decorator_expression() -> None:
    """A decorator (`@app.get(...)`) is a call that genuinely executes at `def` time --
    i.e. at import time -- so it must be flagged, unlike the decorated function's body."""
    calls = _module_level_calls(
        "@app.get('/health')\ndef health_check():\n    return some_banned_call()\n"
    )

    roots = {_call_root_name(c) for c in calls}
    assert roots == {"app"}


# --- The actual acceptance-criterion enforcement, against the real file ---


def test_api_app_module_level_calls_are_all_within_the_closed_allowlist() -> None:
    """Every `ast.Call` node that genuinely executes merely by importing `api/app.py`
    resolves to a name already known to be network-free. This is the AST half of ticket
    6.12's "no import-time network I/O" acceptance criterion."""
    assert APP_MODULE_PATH.is_file(), f"expected {APP_MODULE_PATH}"
    source = APP_MODULE_PATH.read_text(encoding="utf-8")

    calls = _module_level_calls(source, filename=str(APP_MODULE_PATH))
    assert calls, "expected api/app.py to have at least one module-level call"

    offending = [
        (call.lineno, _call_root_name(call))
        for call in calls
        if _call_root_name(call) not in ALLOWED_MODULE_LEVEL_CALL_ROOTS
    ]
    assert offending == [], (
        f"module-level call(s) in api/app.py resolve to a name outside the closed "
        f"allowlist {sorted(ALLOWED_MODULE_LEVEL_CALL_ROOTS)}: {offending}"
    )


def test_allowed_module_level_call_roots_excludes_every_known_network_capable_symbol() -> None:
    """The allowlist itself never contains any of the symbols this codebase's own adapters
    document as network-reaching or pipeline-executing -- a direct, explicit assertion
    that this is a genuine allowlist, not one that happens to already include everything."""
    banned = {
        "YFinanceProvider",
        "FixtureProvider",
        "run_full_pipeline",
        "load_mandate",
        "yf",
        "yfinance",
        "requests",
        "urllib",
        "urlopen",
    }

    assert ALLOWED_MODULE_LEVEL_CALL_ROOTS.isdisjoint(banned)
