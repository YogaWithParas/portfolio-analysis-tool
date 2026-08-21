"""Zero `print()` statements — BUILD_BACKLOG.md ticket 4.7 (TECH_SPEC.md §9).

Acceptance criterion, verbatim (the second half): "a grep for `print(`
in `domain/`, `pipeline/`, `adapters/` returns nothing."

TECH_SPEC.md §9: "Zero `print()` statements — V1 had 47 while claiming
production-ready logging."

Implemented as an AST-based scan, in the same spirit as
`test_import_boundary.py`'s `find_banned_imports` and
`test_conventions.py`'s bare-`252`-literal scan — it inspects
`ast.Call` nodes whose callee is the bare name `print`, so it is not
fooled by `print` appearing inside a comment, a docstring, or a string
literal (e.g. `"please don't print("`), and it is proven to actually
fire against a fabricated fixture rather than relying only on the real
tree currently having nothing to find.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = REPO_ROOT / "portfolio_decision_engine"
SCANNED_ROOTS = (
    PACKAGE_ROOT / "domain",
    PACKAGE_ROOT / "pipeline",
    PACKAGE_ROOT / "adapters",
)


def find_print_calls(root: Path) -> list[tuple[Path, int]]:
    """Return (file, lineno) for every bare `print(...)` call under `root`.

    Parses each `*.py` file under `root` as an AST and inspects every
    `ast.Call` node whose `func` is the plain name `print` (i.e. a
    direct call to the builtin, not `logging.print` or similar — there
    is no such thing as the latter; the builtin is always referenced by
    its bare name). Does not rely on substring-matching source text.
    """
    violations: list[tuple[Path, int]] = []
    for py_file in sorted(root.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "print"
            ):
                violations.append((py_file, node.lineno))
    return violations


# --- Genuineness check: the mechanism itself, against a fabricated fixture ---


def test_find_print_calls_detects_a_direct_print_statement(tmp_path: Path) -> None:
    """A fabricated file containing a bare `print(...)` call is flagged."""
    offending = tmp_path / "would_be_domain_module.py"
    offending.write_text('def f() -> None:\n    print("debug")\n', encoding="utf-8")

    violations = find_print_calls(tmp_path)

    assert (offending, 2) in violations


def test_find_print_calls_detects_a_print_call_nested_inside_another_function(
    tmp_path: Path,
) -> None:
    """A `print(...)` call buried inside a nested function/branch is still caught."""
    offending = tmp_path / "would_be_pipeline_stage.py"
    offending.write_text(
        "def outer() -> None:\n"
        "    def inner(flag: bool) -> None:\n"
        "        if flag:\n"
        '            print("nested")\n'
        "    inner(True)\n",
        encoding="utf-8",
    )

    violations = find_print_calls(tmp_path)

    assert (offending, 4) in violations


def test_find_print_calls_does_not_flag_the_word_print_in_a_comment_or_string(
    tmp_path: Path,
) -> None:
    """`print` appearing only in a comment/docstring/string literal is not flagged."""
    clean = tmp_path / "clean_module.py"
    clean.write_text(
        '"""This module must never print(...) to stdout."""\n'
        "# do not print( anything here\n"
        'MESSAGE = "please do not print(this)"\n',
        encoding="utf-8",
    )

    violations = find_print_calls(clean.parent)

    assert violations == []


def test_find_print_calls_does_not_flag_a_call_to_a_similarly_named_function(
    tmp_path: Path,
) -> None:
    """A call to e.g. `pprint(...)` or `self.print_report(...)` is not `print(...)` itself."""
    clean = tmp_path / "clean_module.py"
    clean.write_text(
        "from pprint import pprint\n\n"
        "def f() -> None:\n"
        "    pprint({'a': 1})\n\n"
        "class Reporter:\n"
        "    def print_report(self) -> None:\n"
        "        pass\n",
        encoding="utf-8",
    )

    violations = find_print_calls(clean.parent)

    assert violations == []


# --- The actual acceptance-criterion enforcement, against the real trees ---


@pytest.mark.parametrize(
    "package_root",
    SCANNED_ROOTS,
    ids=["domain", "pipeline", "adapters"],
)
def test_domain_pipeline_and_adapters_contain_zero_print_statements(package_root: Path) -> None:
    """AC (ticket 4.7): a grep for `print(` in `domain/`, `pipeline/`, `adapters/` finds nothing."""
    assert package_root.is_dir(), f"expected package directory at {package_root}"

    violations = find_print_calls(package_root)

    assert violations == [], (
        f"print() call(s) found under {package_root}: "
        f"{[(str(f.relative_to(REPO_ROOT)), lineno) for f, lineno in violations]}"
    )
