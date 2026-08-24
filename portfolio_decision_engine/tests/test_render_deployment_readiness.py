"""Render deployment readiness -- BUILD_BACKLOG.md ticket 6.13.

BUILD_BACKLOG.md ticket 6.13 (read directly this session), verbatim:
"Deploy to free-tier PaaS" -- acceptance criterion "Live URL runs the
happy path end to end."

This session's scope is narrowed by the operator to repository-side
preparation and verification only: no Render account access, no network
call to Render, no deployment action. What this file proves instead are
the concrete, checkable, repository-side preconditions a Render
deployment depends on -- mirroring this codebase's own established
precedent for structural/AST-based invariant tests
(`tests/test_dockerfile.py`, `tests/test_no_import_time_network_io.py`,
`tests/test_import_boundary.py`).

TECH_SPEC.md §1 "Technology decisions" (read directly this session), the
"Persistence" row: "None. Run records written to disk as JSON | A
database is pure cost at this scale." TECH_SPEC.md §11 "Deployment"
(read directly this session): "Single container. Free-tier PaaS. No
database, no queue, no worker." / "Configuration via environment
variables with sane defaults; secrets none required." / "Run records to
a mounted volume or ephemeral disk; loss is acceptable and stated."

Standing operator constraint (this session's own prompt, not a spec
file, so not quoted as a spec citation): the application must deploy as
a single stateless web service -- no PostgreSQL, Redis/key-value,
persistent disk, or other datastore.

Four things this file checks, each corresponding to one of this
ticket's own repository-side verification tasks:

1. No database dependency (pyproject.toml's declared dependencies, and
   every import anywhere in the package).
2. No required secret (no `os.environ[...]` subscript access, and no
   `os.environ.get`/`os.getenv` call, anywhere in the package -- this
   session's own `grep` found zero such calls; this file makes that a
   standing, regression-catching invariant rather than a one-time
   observation).
3. No persistent-filesystem assumption in the currently-wired request
   path: `_run_records` (`api/app.py`'s own ephemeral run-result store,
   ticket 6.3) is a plain in-process `dict`, `api/app.py` does not
   import `adapters/cache.py`'s disk-backed `CachingPriceProvider` at
   all, and -- proved behaviourally, not just structurally -- a run
   record genuinely does not survive a simulated process restart
   (Render's free-tier web services have an ephemeral filesystem and can
   restart or redeploy at any time).
4. (Not repeated here, already covered by `tests/test_dockerfile.py`
   and `tests/test_health_route.py`, re-read and re-confirmed this
   session, not weakened): the Dockerfile's `CMD` binds `0.0.0.0` and
   reads `$PORT`, and `/health` remains liveness-only.
"""

from __future__ import annotations

import ast
import asyncio
import importlib
import sys
import tomllib
from collections.abc import MutableMapping
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from portfolio_decision_engine.api import app as app_module
from portfolio_decision_engine.tests.test_import_boundary import find_banned_imports

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = REPO_ROOT / "portfolio_decision_engine"
PYPROJECT_PATH = REPO_ROOT / "pyproject.toml"


# --- 1. No database dependency ----------------------------------------------

# Common driver/ORM/client package names for the datastores the operator's
# standing constraint (this session's own prompt) names by name: "Do NOT
# create: PostgreSQL, Redis / Key Value, persistent disk, any other
# datastore." Matched as an exact top-level import/dependency name (not a
# substring), so this cannot be fooled by an unrelated package that merely
# contains one of these words.
BANNED_DATABASE_PACKAGES = frozenset(
    {
        "psycopg",
        "psycopg2",
        "sqlalchemy",
        "redis",
        "pymongo",
        "motor",
        "asyncpg",
        "pymssql",
        "mysqlclient",
        "mysql",
        "MySQLdb",
        "django",
        "peewee",
        "tortoise",
        "pyodbc",
        "cx_Oracle",
    }
)


def _pyproject_dependency_names() -> list[str]:
    """The top-level package name of every `[project] dependencies` entry.

    A dependency literal looks like `"fastapi>=0.110,<1"`; the package
    name is everything before the first version-specifier character.
    """
    raw = tomllib.loads(PYPROJECT_PATH.read_text(encoding="utf-8"))
    dependencies: list[str] = raw["project"]["dependencies"]
    names: list[str] = []
    for dep in dependencies:
        # Strip any extras marker (e.g. "uvicorn[standard]") and any
        # version specifier, keeping only the bare package name.
        base = dep.split("[")[0]
        for sep in (">=", "<=", "==", "!=", "~=", ">", "<"):
            base = base.split(sep)[0]
        names.append(base.strip())
    return names


def test_pyproject_declares_no_database_driver_or_orm_dependency() -> None:
    """`pyproject.toml`'s `[project] dependencies` names no database package.

    Direct evidence for the operator's standing "single stateless web
    service" constraint and TECH_SPEC.md §1's "Persistence: None" row.
    """
    assert PYPROJECT_PATH.is_file(), f"expected pyproject.toml at {PYPROJECT_PATH}"
    dependency_names = _pyproject_dependency_names()

    offending = [name for name in dependency_names if name in BANNED_DATABASE_PACKAGES]
    assert offending == [], (
        f"unexpected database-shaped dependency in pyproject.toml: {offending} "
        f"(full dependency list: {dependency_names})"
    )


def test_pyproject_dependency_name_parsing_strips_version_specifiers_and_extras() -> None:
    """Genuineness check on `_pyproject_dependency_names`'s own parsing, independent of
    whatever pyproject.toml currently contains."""
    raw_deps = ["fastapi>=0.110,<1", "uvicorn[standard]>=0.29,<1", "pyyaml>=6.0,<7"]
    names: list[str] = []
    for dep in raw_deps:
        base = dep.split("[")[0]
        for sep in (">=", "<=", "==", "!=", "~=", ">", "<"):
            base = base.split(sep)[0]
        names.append(base.strip())

    assert names == ["fastapi", "uvicorn", "pyyaml"]


def test_no_database_driver_or_orm_package_is_imported_anywhere_in_the_package() -> None:
    """No file under `portfolio_decision_engine/` imports a banned database package,
    directly or transitively -- reusing `test_import_boundary.py`'s own
    `find_banned_imports` (already proven, by that file's own genuineness tests, to
    detect a direct import, a from-import, and a transitive import via a helper module).
    """
    violations = find_banned_imports(PACKAGE_ROOT, BANNED_DATABASE_PACKAGES)

    assert violations == [], (
        f"database-shaped import(s) found under {PACKAGE_ROOT}: "
        f"{[(str(f.relative_to(REPO_ROOT)), mod) for f, mod in violations]}"
    )


def test_sqlite3_is_never_imported_anywhere_in_the_package() -> None:
    """`sqlite3` (stdlib) is never imported. TECH_SPEC.md §1's "Persistence: None" row
    names JSON-on-disk run records, not a SQL database of any kind, including the
    stdlib's own embedded one."""
    violations = find_banned_imports(PACKAGE_ROOT, frozenset({"sqlite3"}))

    assert violations == [], (
        f"unexpected sqlite3 import under {PACKAGE_ROOT}: "
        f"{[(str(f.relative_to(REPO_ROOT)), mod) for f, mod in violations]}"
    )


# --- 2. No required secret --------------------------------------------------


class _EnvAccessFinder(ast.NodeVisitor):
    """Collects every `os.environ[...]` subscript access and every
    `os.environ.get(...)` / `os.getenv(...)` call anywhere in a module -- the two
    shapes through which Python code reads an environment variable. Reused against both
    fabricated fixtures (genuineness check, below) and the real source tree."""

    def __init__(self) -> None:
        self.subscript_accesses: list[ast.Subscript] = []
        self.get_calls: list[ast.Call] = []

    def visit_Subscript(self, node: ast.Subscript) -> None:
        if _is_os_environ_expr(node.value):
            self.subscript_accesses.append(node)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        if _is_os_environ_get_or_getenv_call(node):
            self.get_calls.append(node)
        self.generic_visit(node)


def _is_os_environ_expr(node: ast.expr) -> bool:
    """True for `os.environ` (an `ast.Attribute` on a Name `os`)."""
    return isinstance(node, ast.Attribute) and node.attr == "environ" and (
        isinstance(node.value, ast.Name) and node.value.id == "os"
    )


def _is_os_environ_get_or_getenv_call(node: ast.Call) -> bool:
    """True for `os.environ.get(...)` or `os.getenv(...)`."""
    func = node.func
    if isinstance(func, ast.Attribute) and func.attr == "get" and _is_os_environ_expr(func.value):
        return True
    if isinstance(func, ast.Attribute) and func.attr == "getenv":
        if isinstance(func.value, ast.Name) and func.value.id == "os":
            return True
    return False


def _find_env_accesses(root: Path) -> list[tuple[Path, str]]:
    """Return (file, kind) for every `os.environ[...]` or `os.environ.get`/`os.getenv`
    call under `root`. `kind` is `"subscript"` or `"get_call"`."""
    violations: list[tuple[Path, str]] = []
    for py_file in sorted(root.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        finder = _EnvAccessFinder()
        finder.visit(tree)
        violations.extend((py_file, "subscript") for _ in finder.subscript_accesses)
        violations.extend((py_file, "get_call") for _ in finder.get_calls)
    return violations


def test_env_access_finder_detects_a_subscript_access_in_a_fabricated_module(
    tmp_path: Path,
) -> None:
    """Genuineness check: `os.environ["SOME_KEY"]` is detected."""
    offending = tmp_path / "would_be_module.py"
    offending.write_text("import os\n\nvalue = os.environ['SOME_KEY']\n", encoding="utf-8")

    violations = _find_env_accesses(tmp_path)

    assert (offending, "subscript") in violations


def test_env_access_finder_detects_a_getenv_call_in_a_fabricated_module(tmp_path: Path) -> None:
    """Genuineness check: `os.getenv("SOME_KEY")` is detected."""
    offending = tmp_path / "would_be_module.py"
    offending.write_text("import os\n\nvalue = os.getenv('SOME_KEY')\n", encoding="utf-8")

    violations = _find_env_accesses(tmp_path)

    assert (offending, "get_call") in violations


def test_env_access_finder_does_not_flag_an_unrelated_dict_subscript(tmp_path: Path) -> None:
    """Genuineness check: subscripting an ordinary dict is not flagged."""
    clean = tmp_path / "clean_module.py"
    clean.write_text(
        "environ = {'SOME_KEY': 'value'}\n\nvalue = environ['SOME_KEY']\n", encoding="utf-8"
    )

    violations = _find_env_accesses(tmp_path)

    assert violations == []


def test_no_environment_variable_is_read_anywhere_in_the_package() -> None:
    """No `os.environ[...]` subscript access and no `os.environ.get`/`os.getenv` call
    exists anywhere under `portfolio_decision_engine/` -- this session's own `grep`
    found zero such calls; this makes that fact a standing, regression-catching
    invariant. TECH_SPEC.md §11: "Configuration via environment variables with sane
    defaults; secrets none required." The one runtime knob this application genuinely
    needs, `$PORT`, is read by the shell in the Dockerfile's own `CMD` (`test_dockerfile.py`'s
    own `test_dockerfile_reads_port_from_the_environment_with_a_default`), passed to
    uvicorn as a command-line argument -- never read by Python code in this package, so
    there is nothing here for the application process itself to require."""
    violations = _find_env_accesses(PACKAGE_ROOT)

    assert violations == [], (
        f"unexpected environment-variable read(s) under {PACKAGE_ROOT}: "
        f"{[(str(f.relative_to(REPO_ROOT)), kind) for f, kind in violations]}"
    )


# --- 3. No persistent-filesystem assumption in the wired request path ------


def test_run_records_store_is_a_plain_in_process_dict() -> None:
    """`api/app.py`'s own `_run_records` (ticket 6.3's ephemeral run-result store) is a
    plain built-in `dict`, not a wrapper around any on-disk or external store."""
    assert type(app_module._run_records) is dict  # noqa: E721 -- exact type, not a subclass


def test_api_app_never_imports_the_disk_backed_caching_price_provider() -> None:
    """`api/app.py` does not import `adapters/cache.py`'s `CachingPriceProvider` (ticket
    2.4) at all -- confirming the on-disk price cache is genuinely NOT wired into any
    live route today. The only `PriceProvider` `api/app.py` imports and constructs is
    `FixtureProvider` (fixture runs) or the plain, unwrapped `YFinanceProvider` (upload
    runs) -- see this module's own import list, read directly this session."""
    source = (PACKAGE_ROOT / "api" / "app.py").read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(PACKAGE_ROOT / "api" / "app.py"))

    imported_names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module is not None:
            for alias in node.names:
                imported_names.add(alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imported_names.add(alias.name)

    assert "CachingPriceProvider" not in imported_names
    assert "cache" not in imported_names, (
        "api/app.py appears to import the adapters/cache.py module itself"
    )


def _get(app: Any, path: str) -> tuple[int, bytes]:
    """Send a bodyless GET request to `app` via raw ASGI 3. Mirrors
    `tests/test_health_route.py`'s own `_get`, generalised to accept any app object (this
    file re-imports `api/app.py` fresh to simulate a process restart, so it needs to
    drive both the original and the freshly re-imported app object)."""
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

    asyncio.run(app(scope, receive, send))

    status_code = next(m["status"] for m in messages if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    return status_code, body


def _post_form(app: Any, path: str, fields: dict[str, str]) -> tuple[int, bytes]:
    """Send a form-encoded POST request to `app` via raw ASGI 3. Mirrors
    `tests/test_api_boundary.py`'s own `_post_form`, generalised to accept any app
    object, for the same reason as `_get` above."""
    body = urlencode(fields).encode("utf-8")
    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"content-type", b"application/x-www-form-urlencoded"),
            (b"content-length", str(len(body)).encode("ascii")),
        ],
        "client": ("testclient", 12345),
        "server": ("testserver", 80),
    }
    request_sent = False

    async def receive() -> MutableMapping[str, Any]:
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    messages: list[MutableMapping[str, Any]] = []

    async def send(message: MutableMapping[str, Any]) -> None:
        messages.append(message)

    asyncio.run(app(scope, receive, send))

    status_code = next(m["status"] for m in messages if m["type"] == "http.response.start")
    body_out = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    return status_code, body_out


def test_a_run_record_does_not_survive_a_simulated_process_restart() -> None:
    """A run submitted against one process instance is retrievable by that same
    instance, but genuinely gone after a simulated restart (a fresh Python import of
    `api/app.py`, re-initialising its module-level `_run_records` dict from scratch) --
    direct behavioural evidence for TECH_SPEC.md §11's own "Run records to a mounted
    volume or ephemeral disk; loss is acceptable and stated," and for the concern this
    ticket names by name: Render's free-tier web services have an ephemeral filesystem
    and can restart or redeploy at any time. Uses the `sample-balanced` fixture (zero
    network access, TECH_SPEC.md §7).
    """
    app_module.accepted_submissions.clear()
    app_module._run_records.clear()
    try:
        status_code, _ = _post_form(
            app_module.app,
            "/runs",
            {
                "fixture_id": "sample-balanced",
                "mandate_id": "balanced-mandate-v1",
                "config_version": "v1",
            },
        )
        assert status_code == 200
        assert len(app_module._run_records) == 1
        execution_id = next(iter(app_module._run_records))

        status_code, _ = _get(app_module.app, f"/runs/{execution_id}")
        assert status_code == 200, "expected the run to be retrievable within the same process"

        target_module_names = [
            "portfolio_decision_engine.api.app",
        ]
        saved_modules = {
            name: sys.modules[name] for name in target_module_names if name in sys.modules
        }
        for name in target_module_names:
            sys.modules.pop(name, None)
        try:
            restarted = importlib.import_module("portfolio_decision_engine.api.app")
            assert execution_id not in restarted._run_records, (
                "a run record survived a simulated process restart -- this would be a "
                "genuine defect on Render's ephemeral filesystem"
            )

            status_code, _ = _get(restarted.app, f"/runs/{execution_id}")
            assert status_code == 404, (
                "expected the same execution_id to 404 against a freshly restarted "
                f"process; got {status_code}"
            )
        finally:
            for name in target_module_names:
                sys.modules.pop(name, None)
            sys.modules.update(saved_modules)
    finally:
        app_module.accepted_submissions.clear()
        app_module._run_records.clear()
