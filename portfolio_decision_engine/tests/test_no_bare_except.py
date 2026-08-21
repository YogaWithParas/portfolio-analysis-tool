"""No bare `except Exception` — BUILD_BACKLOG.md ticket 4.8 (TECH_SPEC.md §9).

Acceptance criterion, verbatim: "Lint rule or test enforces it".

TECH_SPEC.md §9: "Domain and pipeline raise typed, specific exceptions
(`DataQualityFailure`, `InsufficientHistory`, `MandateInfeasible`,
`ConventionMismatch`, `UniverseMismatch`). No bare `except Exception`."
And: "Principle: fail loudly, never degrade silently into plausible wrong
output. ... A crash is preferable to a wrong number." An `except Exception:`
(or a bare `except:`) in `domain/` or `pipeline/` is exactly the mechanism
by which a genuine bug could be silently swallowed and converted into a
plausible-looking but wrong result, so both forms are treated as violations
here — as is `except Exception` appearing anywhere inside a multi-type
`except (Exception, ...)` tuple, since that is the same hazard spelled
differently.

This ticket does not require consolidating the codebase's exception
hierarchy down to TECH_SPEC.md §9's five named types (IMPLEMENTATION_STATE.md
Known Item 5 records that question as separately open); it only requires
that every `except` clause name something more specific than "any exception
at all".

Implemented as an AST-based scan, in the same spirit as
`test_import_boundary.py`'s `find_banned_imports`, `test_conventions.py`'s
bare-literal scan, and `test_no_print_statements.py`'s `find_print_calls` —
it inspects `ast.ExceptHandler` nodes directly, so it is not fooled by the
words "except" or "Exception" appearing inside a comment, docstring, or
string literal, and it is proven to actually fire against fabricated
fixtures rather than relying only on the real tree currently having
nothing to find.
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
)


def _names_in_except_type(node: ast.expr) -> list[str]:
    """Return the bare names referenced by an `except` clause's type expression.

    Handles the three shapes an `ExceptHandler.type` can take: a single
    `ast.Name` (`except ValueError:`), a tuple of names
    (`except (ValueError, KeyError):`), and anything else (e.g. a dotted
    attribute like `except some_module.SomeError:`) is reported by its
    rendered attribute name rather than ignored, so it is not silently
    skipped by the scanner.
    """
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, ast.Tuple):
        names: list[str] = []
        for elt in node.elts:
            names.extend(_names_in_except_type(elt))
        return names
    if isinstance(node, ast.Attribute):
        return [node.attr]
    return []


def find_bare_except_clauses(root: Path) -> list[tuple[Path, int, str]]:
    """Return (file, lineno, reason) for every over-broad `except` clause under `root`.

    Flags two shapes, both of which catch "any exception at all" and are
    therefore capable of silently swallowing a genuine bug into a plausible
    wrong result (TECH_SPEC.md §9):

    - a bare `except:` with no type at all (`ExceptHandler.type is None`);
    - `except Exception:` (or `except Exception as exc:`), including when
      `Exception` appears as one member of a multi-type tuple such as
      `except (Exception, ValueError):`.

    Does not flag any other named, specific exception type (typed domain
    exceptions, `ValueError`, `KeyError`, tuples thereof, etc.) — those are
    exactly what TECH_SPEC.md §9 requires instead of a blind catch.
    """
    violations: list[tuple[Path, int, str]] = []
    for py_file in sorted(root.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ExceptHandler):
                continue
            if node.type is None:
                violations.append((py_file, node.lineno, "bare `except:`"))
                continue
            if "Exception" in _names_in_except_type(node.type):
                violations.append((py_file, node.lineno, "`except Exception`"))
    return violations


# --- Genuineness check: the mechanism itself, against fabricated fixtures ---


def test_find_bare_except_clauses_detects_a_bare_except_with_no_type(
    tmp_path: Path,
) -> None:
    """A fabricated file containing a bare `except:` is flagged."""
    offending = tmp_path / "would_be_domain_module.py"
    offending.write_text(
        "def f() -> None:\n    try:\n        risky()\n    except:\n        pass\n",
        encoding="utf-8",
    )

    violations = find_bare_except_clauses(tmp_path)

    assert (offending, 4, "bare `except:`") in violations


def test_find_bare_except_clauses_detects_except_exception(tmp_path: Path) -> None:
    """A fabricated file containing `except Exception as exc:` is flagged."""
    offending = tmp_path / "would_be_pipeline_stage.py"
    offending.write_text(
        "def f() -> None:\n"
        "    try:\n"
        "        risky()\n"
        "    except Exception as exc:\n"
        "        raise RuntimeError(str(exc)) from exc\n",
        encoding="utf-8",
    )

    violations = find_bare_except_clauses(tmp_path)

    assert (offending, 4, "`except Exception`") in violations


def test_find_bare_except_clauses_detects_except_exception_inside_a_tuple(
    tmp_path: Path,
) -> None:
    """`except (Exception, ValueError):` is flagged even though it names one specific type too."""
    offending = tmp_path / "would_be_domain_module.py"
    offending.write_text(
        "def f() -> None:\n"
        "    try:\n"
        "        risky()\n"
        "    except (Exception, ValueError):\n"
        "        pass\n",
        encoding="utf-8",
    )

    violations = find_bare_except_clauses(tmp_path)

    assert (offending, 4, "`except Exception`") in violations


def test_find_bare_except_clauses_detects_a_bare_except_nested_inside_another_function(
    tmp_path: Path,
) -> None:
    """A bare `except:` buried inside a nested function/branch is still caught."""
    offending = tmp_path / "would_be_pipeline_stage.py"
    offending.write_text(
        "def outer() -> None:\n"
        "    def inner(flag: bool) -> None:\n"
        "        if flag:\n"
        "            try:\n"
        "                risky()\n"
        "            except:\n"
        "                pass\n"
        "    inner(True)\n",
        encoding="utf-8",
    )

    violations = find_bare_except_clauses(tmp_path)

    assert (offending, 6, "bare `except:`") in violations


def test_find_bare_except_clauses_does_not_flag_a_specific_typed_exception(
    tmp_path: Path,
) -> None:
    """`except ValueError:` (a specific, named type) is not a violation."""
    clean = tmp_path / "clean_module.py"
    clean.write_text(
        "def f() -> None:\n"
        "    try:\n"
        "        risky()\n"
        "    except ValueError as exc:\n"
        "        raise ValueError('specific') from exc\n",
        encoding="utf-8",
    )

    violations = find_bare_except_clauses(clean.parent)

    assert violations == []


def test_find_bare_except_clauses_does_not_flag_a_tuple_of_specific_typed_exceptions(
    tmp_path: Path,
) -> None:
    """A tuple of specific types, none of them `Exception`, is not a violation."""
    clean = tmp_path / "clean_module.py"
    clean.write_text(
        "def f() -> None:\n"
        "    try:\n"
        "        risky()\n"
        "    except (ValueError, KeyError):\n"
        "        pass\n",
        encoding="utf-8",
    )

    violations = find_bare_except_clauses(clean.parent)

    assert violations == []


def test_find_bare_except_clauses_does_not_flag_a_custom_domain_exception(
    tmp_path: Path,
) -> None:
    """A custom domain exception is not a violation — §9 requires this instead of a blind catch."""
    clean = tmp_path / "clean_module.py"
    clean.write_text(
        "def f() -> None:\n"
        "    try:\n"
        "        risky()\n"
        "    except MandateInfeasible as exc:\n"
        "        raise MandateInfeasible(str(exc)) from exc\n",
        encoding="utf-8",
    )

    violations = find_bare_except_clauses(clean.parent)

    assert violations == []


def test_find_bare_except_clauses_does_not_flag_the_words_except_or_exception_in_prose(
    tmp_path: Path,
) -> None:
    """The words "except"/"Exception" appearing only in prose text are not flagged."""
    clean = tmp_path / "clean_module.py"
    clean.write_text(
        '"""This module must never use a bare except Exception clause."""\n'
        "# do not except: anything here\n"
        'MESSAGE = "no bare except Exception allowed"\n',
        encoding="utf-8",
    )

    violations = find_bare_except_clauses(clean.parent)

    assert violations == []


# --- The actual acceptance-criterion enforcement, against the real trees ---


@pytest.mark.parametrize(
    "package_root",
    SCANNED_ROOTS,
    ids=["domain", "pipeline"],
)
def test_domain_and_pipeline_contain_zero_bare_except_clauses(package_root: Path) -> None:
    """AC (ticket 4.8): no bare `except Exception` (or bare `except:`) in domain or pipeline."""
    assert package_root.is_dir(), f"expected package directory at {package_root}"

    violations = find_bare_except_clauses(package_root)

    assert violations == [], (
        f"over-broad except clause(s) found under {package_root}: "
        f"{[(str(f.relative_to(REPO_ROOT)), lineno, reason) for f, lineno, reason in violations]}"
    )
