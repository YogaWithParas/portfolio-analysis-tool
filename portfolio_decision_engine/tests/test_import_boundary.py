"""Import-boundary test for BUILD_BACKLOG.md ticket 0.5 (AC-10).

MVP_SPEC.md AC-10: "Domain package imports no web framework and no
market-data library" — enforced by test, not by convention.

TECH_SPEC.md §3.1: "domain/ and pipeline/ import no web framework and
no market-data library. Enforced by an automated import-boundary test
(AC-10), not by discipline."

The check works by parsing the AST of every ``.py`` file under a given
package root and inspecting every ``import ...`` / ``from ... import
...`` statement's target module. This catches a banned import wherever
it appears in the tree — including a banned import introduced in a
file other than the one under direct scrutiny (i.e. "transitively",
through another module within the same package that a caller in
``domain/`` or ``pipeline/`` might import) — because every file in the
tree is scanned, not just package `__init__.py` entry points. It does
not rely on substring-matching source text, so it will not be fooled
by e.g. a banned name appearing only in a comment or a string, and it
will not miss a banned name split across import continuation lines.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

# Per BUILD_BACKLOG.md ticket 0.5 acceptance criterion: "Test fails if
# fastapi or yfinance is imported from either package." These two are
# the mandatory minimum; TECH_SPEC.md §3.1 frames the rule more broadly
# as "no web framework and no market-data library", so uvicorn (the
# ASGI server paired with fastapi in pyproject.toml) is included too as
# a reasonable extension of the same rule, but fastapi/yfinance remain
# the criterion-mandated cases and are asserted individually below.
BANNED_MODULES = frozenset({"fastapi", "yfinance", "uvicorn"})

REPO_ROOT = Path(__file__).resolve().parents[2]
DOMAIN_ROOT = REPO_ROOT / "portfolio_decision_engine" / "domain"
PIPELINE_ROOT = REPO_ROOT / "portfolio_decision_engine" / "pipeline"


def find_banned_imports(root: Path, banned: frozenset[str]) -> list[tuple[Path, str]]:
    """Return (file, banned_module) for every banned top-level import under root.

    Parses each ``*.py`` file under ``root`` as an AST and inspects
    every ``Import`` and ``ImportFrom`` node. The *top-level* module
    name (the first dotted component, e.g. ``fastapi`` out of
    ``fastapi.routing``) is compared against ``banned``. Relative
    imports (``from . import x``, level > 0) are always within-package
    and are never banned-module candidates, so they are skipped.
    """
    violations: list[tuple[Path, str]] = []
    for py_file in sorted(root.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top_level = alias.name.split(".")[0]
                    if top_level in banned:
                        violations.append((py_file, top_level))
            elif isinstance(node, ast.ImportFrom):
                if node.level and node.level > 0:
                    # relative import, e.g. "from . import x" — necessarily
                    # intra-package, not a third-party module.
                    continue
                if node.module is None:
                    continue
                top_level = node.module.split(".")[0]
                if top_level in banned:
                    violations.append((py_file, top_level))
    return violations


# --- Genuineness check: the mechanism itself, against a fabricated fixture ---
# These tests do not touch domain/ or pipeline/ at all. They prove that
# find_banned_imports() actually detects a banned import when one is
# present, and does not flag an allowed import — independent of
# whatever domain/pipeline currently contain.


def test_find_banned_imports_detects_a_direct_import_statement(tmp_path: Path) -> None:
    """A fabricated file containing `import fastapi` is flagged as a violation."""
    offending = tmp_path / "would_be_domain_module.py"
    offending.write_text("import fastapi\n\ndef handler() -> None:\n    pass\n", encoding="utf-8")

    violations = find_banned_imports(tmp_path, BANNED_MODULES)

    assert (offending, "fastapi") in violations


def test_find_banned_imports_detects_a_from_import_statement(tmp_path: Path) -> None:
    """A fabricated file containing `from yfinance import download` is flagged."""
    offending = tmp_path / "would_be_pipeline_stage.py"
    offending.write_text(
        "from yfinance import download\n\nprices = download('AAPL')\n", encoding="utf-8"
    )

    violations = find_banned_imports(tmp_path, BANNED_MODULES)

    assert (offending, "yfinance") in violations


def test_find_banned_imports_detects_a_transitive_import_via_another_module(
    tmp_path: Path,
) -> None:
    """A banned import in a helper module elsewhere in the tree is still caught.

    Simulates the "transitive via another import" case: `entry.py` never
    mentions fastapi itself, but `helper.py` (also under the scanned
    root) does — the scan covers the whole tree, so it is caught
    regardless of which file within the package introduced it.
    """
    (tmp_path / "entry.py").write_text(
        "from .helper import build_app\n\ndef run() -> None:\n    build_app()\n",
        encoding="utf-8",
    )
    helper = tmp_path / "helper.py"
    helper.write_text(
        "import fastapi\n\ndef build_app() -> None:\n    fastapi.FastAPI()\n", encoding="utf-8"
    )

    violations = find_banned_imports(tmp_path, BANNED_MODULES)

    assert (helper, "fastapi") in violations


def test_find_banned_imports_does_not_flag_an_allowed_import(tmp_path: Path) -> None:
    """A file importing an allowed library (e.g. numpy) is not flagged."""
    clean = tmp_path / "clean_module.py"
    clean.write_text("import numpy as np\n\narr = np.array([1, 2, 3])\n", encoding="utf-8")

    violations = find_banned_imports(tmp_path, BANNED_MODULES)

    assert violations == []


def test_find_banned_imports_does_not_flag_a_relative_import(tmp_path: Path) -> None:
    """A same-package relative import is never treated as a banned module."""
    (tmp_path / "__init__.py").write_text("", encoding="utf-8")
    module = tmp_path / "module.py"
    module.write_text("from . import sibling\n", encoding="utf-8")

    violations = find_banned_imports(tmp_path, BANNED_MODULES)

    assert violations == []


# --- The actual AC-10 enforcement, against the real domain/ and pipeline/ trees ---


@pytest.mark.parametrize(
    "package_root",
    [DOMAIN_ROOT, PIPELINE_ROOT],
    ids=["domain", "pipeline"],
)
def test_domain_and_pipeline_import_no_web_framework_or_market_data_library(
    package_root: Path,
) -> None:
    """AC-10: domain/ and pipeline/ import no web framework and no market-data library.

    MVP_SPEC.md AC-10 / TECH_SPEC.md §3.1: this is what keeps the
    domain engine framework-independent. Fails if fastapi, yfinance,
    or uvicorn is imported anywhere in the given package tree, directly
    or via another module within that same tree.
    """
    assert package_root.is_dir(), f"expected package directory at {package_root}"

    violations = find_banned_imports(package_root, BANNED_MODULES)

    assert violations == [], (
        f"banned import(s) found under {package_root}: "
        f"{[(str(f.relative_to(REPO_ROOT)), mod) for f, mod in violations]}"
    )


def test_banned_modules_include_the_two_named_in_the_acceptance_criterion() -> None:
    """The acceptance criterion names fastapi and yfinance explicitly; both are enforced."""
    assert "fastapi" in BANNED_MODULES
    assert "yfinance" in BANNED_MODULES
