"""Tests for BUILD_BACKLOG.md ticket 1.1 — the conventions register.

Acceptance criterion: "Every convention has an id; no annualisation
literal appears anywhere else."

TECH_SPEC.md §2: "Every convention is defined once, in one module, and
referenced by identity everywhere." This module tests both halves of
the acceptance criterion:

1. Every ``Convention`` instance in the register exposes an ``id``
   matching its TECH_SPEC.md §2 table ID.
2. No other file under ``portfolio_decision_engine/`` (excluding
   ``conventions.py`` itself and the ``tests/`` directory) contains the
   annualisation literal ``252`` as a bare numeric literal in code. The
   detection mechanism is an AST-based scan, in the same spirit as
   ``test_import_boundary.py``'s ``find_banned_imports`` — it inspects
   ``ast.Constant`` nodes, so it is not fooled by ``252`` appearing in a
   comment, a docstring, or as part of a larger number/string (e.g.
   ``2520`` or ``"252 trading days"``), and it is proven to actually
   fire against a fabricated fixture rather than relying only on the
   real tree currently having nothing to find.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from portfolio_decision_engine.domain import conventions
from portfolio_decision_engine.domain.conventions import (
    COV_LW_ANN,
    PRICE_ADJ,
    REGISTER,
    RET_ARITH_ANN,
    RET_CAGR_REALIZED,
    SHARPE,
    TRADING_DAYS,
    TURNOVER_ONE_WAY,
    VOL_ANN,
    Convention,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = REPO_ROOT / "portfolio_decision_engine"
CONVENTIONS_FILE = PACKAGE_ROOT / "domain" / "conventions.py"
TESTS_ROOT = PACKAGE_ROOT / "tests"

ANNUALISATION_LITERAL = 252


# --- Clause 1: every convention has an id --------------------------------


@pytest.mark.parametrize(
    ("convention", "expected_id"),
    [
        (RET_ARITH_ANN, "RET_ARITH_ANN"),
        (RET_CAGR_REALIZED, "RET_CAGR_REALIZED"),
        (VOL_ANN, "VOL_ANN"),
        (COV_LW_ANN, "COV_LW_ANN"),
        (SHARPE, "SHARPE"),
        (TURNOVER_ONE_WAY, "TURNOVER_ONE_WAY"),
        (TRADING_DAYS, "TRADING_DAYS"),
        (PRICE_ADJ, "PRICE_ADJ"),
    ],
    ids=[
        "RET_ARITH_ANN",
        "RET_CAGR_REALIZED",
        "VOL_ANN",
        "COV_LW_ANN",
        "SHARPE",
        "TURNOVER_ONE_WAY",
        "TRADING_DAYS",
        "PRICE_ADJ",
    ],
)
def test_each_tech_spec_convention_has_matching_id(
    convention: Convention, expected_id: str
) -> None:
    """Every TECH_SPEC.md §2 convention object's ``id`` matches its table ID."""
    assert convention.id == expected_id


def test_register_contains_exactly_the_eight_tech_spec_conventions() -> None:
    """The exported REGISTER tuple enumerates all eight §2 conventions, no more, no fewer."""
    expected_ids = {
        "RET_ARITH_ANN",
        "RET_CAGR_REALIZED",
        "VOL_ANN",
        "COV_LW_ANN",
        "SHARPE",
        "TURNOVER_ONE_WAY",
        "TRADING_DAYS",
        "PRICE_ADJ",
    }
    assert {c.id for c in REGISTER} == expected_ids
    assert len(REGISTER) == len(expected_ids)


def test_trading_days_value_is_the_genuinely_usable_integer_252() -> None:
    """TRADING_DAYS.value is the real annualisation factor, not just a description string.

    TECH_SPEC.md §2 states TRADING_DAYS as "Config value, not a
    literal" — later tickets (1.3+) must be able to compute with this
    value, e.g. ``mean_daily_returns * TRADING_DAYS.value``.
    """
    assert TRADING_DAYS.value == 252
    assert isinstance(TRADING_DAYS.value, int)
    # Confirm it is arithmetically usable, not merely present.
    assert 0.001 * TRADING_DAYS.value == pytest.approx(0.252)


# --- Clause 2: no annualisation literal appears anywhere else ------------


def find_bare_numeric_literal(
    root: Path, literal: int, exclude: set[Path]
) -> list[tuple[Path, int]]:
    """Return (file, lineno) for every occurrence of ``literal`` as a bare AST numeric constant.

    Walks every ``*.py`` file under ``root`` except files in ``exclude``,
    parses each as an AST, and inspects every ``ast.Constant`` node
    whose value is an ``int`` or ``float`` equal to ``literal``. This
    only matches genuine numeric-literal occurrences in code — not text
    inside comments, docstrings, or unrelated numbers.
    """
    violations: list[tuple[Path, int]] = []
    for py_file in sorted(root.rglob("*.py")):
        if py_file.resolve() in exclude:
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                if not isinstance(node.value, bool) and node.value == literal:
                    violations.append((py_file, node.lineno))
    return violations


# --- Genuineness check: the mechanism itself, against a fabricated fixture ---
# These tests do not touch the real package tree at all. They prove that
# find_bare_numeric_literal() actually detects a bare 252 literal when
# one is present, and does not flag unrelated numbers or non-code text.


def test_find_bare_numeric_literal_detects_a_direct_multiplication(tmp_path: Path) -> None:
    """A fabricated file computing `mean_return * 252` is flagged as a violation."""
    offending = tmp_path / "would_be_analytics_module.py"
    offending.write_text(
        "def annualise(mean_daily_return: float) -> float:\n"
        "    return mean_daily_return * 252\n",
        encoding="utf-8",
    )

    violations = find_bare_numeric_literal(tmp_path, ANNUALISATION_LITERAL, exclude=set())

    assert (offending, 2) in violations


def test_find_bare_numeric_literal_detects_the_literal_used_as_a_divisor(tmp_path: Path) -> None:
    """A fabricated file dividing by a bare `252` is flagged."""
    offending = tmp_path / "would_be_optimizer_module.py"
    offending.write_text(
        "def de_annualise(annual_return: float) -> float:\n"
        "    return annual_return / 252\n",
        encoding="utf-8",
    )

    violations = find_bare_numeric_literal(tmp_path, ANNUALISATION_LITERAL, exclude=set())

    assert (offending, 2) in violations


def test_find_bare_numeric_literal_ignores_the_literal_inside_a_comment(tmp_path: Path) -> None:
    """`252` mentioned only in a comment is not flagged (no numeric AST node exists)."""
    clean = tmp_path / "commented_module.py"
    clean.write_text(
        "# trading days per year is 252, per TRADING_DAYS\n"
        "def annualise(mean_daily_return: float, factor: int) -> float:\n"
        "    return mean_daily_return * factor\n",
        encoding="utf-8",
    )

    violations = find_bare_numeric_literal(clean.parent, ANNUALISATION_LITERAL, exclude=set())

    assert violations == []


def test_find_bare_numeric_literal_ignores_the_literal_inside_a_docstring(tmp_path: Path) -> None:
    """`252` mentioned only in a docstring is not flagged (it is a string constant, not int)."""
    clean = tmp_path / "docstring_module.py"
    clean.write_text(
        '"""Uses 252 trading days per year, via TRADING_DAYS.value."""\n\n'
        "def annualise(mean_daily_return: float, factor: int) -> float:\n"
        "    return mean_daily_return * factor\n",
        encoding="utf-8",
    )

    violations = find_bare_numeric_literal(clean.parent, ANNUALISATION_LITERAL, exclude=set())

    assert violations == []


def test_find_bare_numeric_literal_does_not_flag_an_unrelated_number(tmp_path: Path) -> None:
    """A file using an unrelated numeric literal (e.g. 2520 or 100) is not flagged."""
    clean = tmp_path / "unrelated_module.py"
    clean.write_text(
        "def scale(x: float) -> float:\n    return x * 2520 / 100\n", encoding="utf-8"
    )

    violations = find_bare_numeric_literal(clean.parent, ANNUALISATION_LITERAL, exclude=set())

    assert violations == []


def test_find_bare_numeric_literal_respects_the_exclude_set(tmp_path: Path) -> None:
    """A file listed in ``exclude`` is not scanned, even if it contains the literal."""
    excluded = tmp_path / "conventions.py"
    excluded.write_text("TRADING_DAYS_VALUE = 252\n", encoding="utf-8")

    violations = find_bare_numeric_literal(
        tmp_path, ANNUALISATION_LITERAL, exclude={excluded.resolve()}
    )

    assert violations == []


# --- The actual AC-1.1 enforcement, against the real package tree --------


def test_conventions_module_itself_defines_the_annualisation_literal_once() -> None:
    """Sanity check: conventions.py does contain the literal 252 (as TRADING_DAYS.value).

    This is the one permitted occurrence in the whole tree — it is
    excluded from the standing scan below precisely because this is
    the single source of truth the literal is defined in.
    """
    violations = find_bare_numeric_literal(
        CONVENTIONS_FILE.parent, ANNUALISATION_LITERAL, exclude=set()
    )
    assert any(f == CONVENTIONS_FILE for f, _ in violations)


def test_no_annualisation_literal_appears_anywhere_outside_conventions_py() -> None:
    """AC (ticket 1.1): "no annualisation literal appears anywhere else."

    Scans the whole ``portfolio_decision_engine/`` source tree, excluding
    ``conventions.py`` (the single permitted definition site) and the
    ``tests/`` directory (test fixtures/parametrize IDs are not
    production code and are exempt), for a bare ``252`` numeric literal.
    """
    exclude = {CONVENTIONS_FILE.resolve()}
    violations = [
        (f, lineno)
        for f, lineno in find_bare_numeric_literal(PACKAGE_ROOT, ANNUALISATION_LITERAL, exclude)
        if TESTS_ROOT.resolve() not in f.resolve().parents
    ]

    assert violations == [], (
        f"bare annualisation literal 252 found outside conventions.py: "
        f"{[(str(f.relative_to(REPO_ROOT)), ln) for f, ln in violations]}"
    )


def test_conventions_module_has_no_module_level_docstring_reference_confusion() -> None:
    """The conventions module is importable and exposes the expected public names."""
    assert conventions.TRADING_DAYS.value == 252
    assert conventions.RET_ARITH_ANN.id == "RET_ARITH_ANN"
