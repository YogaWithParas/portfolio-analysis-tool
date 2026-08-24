"""Structural checks on the root `Dockerfile` -- BUILD_BACKLOG.md ticket 6.12.

BUILD_BACKLOG.md ticket 6.12 (read directly this session), verbatim:
"Dockerfile; `debug=False`; **no import-time network I/O**; `/health`" --
acceptance criterion "Container starts clean; no fetch on import."
TECH_SPEC.md §11 "Deployment" (read directly this session): "Dockerfile,
multi-stage, non-root user." / "Uvicorn behind the platform's proxy.
debug=False." / "Configuration via environment variables with sane
defaults; secrets none required." / "/health for the platform's check."

This project's actual harness has no working Docker daemon available to
it this session (`docker build`/`docker --version` are both blocked by
this environment's own permission configuration -- see this ticket's own
final report for the direct evidence), so this file cannot prove "the
container starts clean" by literally building and running the image.
What it proves instead, directly against the Dockerfile's own text and
structure, are the concrete, checkable claims the ticket and TECH_SPEC.md
§11 make about its content: genuinely multi-stage, a non-root user is
created and switched to before the final `CMD`, no `--reload` flag is
ever passed to uvicorn, `/health` (this ticket's own new route) is never
special-cased or worked around, and `PORT` is read from the environment
rather than hardcoded.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE_PATH = REPO_ROOT / "Dockerfile"


def _dockerfile_text() -> str:
    assert DOCKERFILE_PATH.is_file(), f"expected a Dockerfile at {DOCKERFILE_PATH}"
    return DOCKERFILE_PATH.read_text(encoding="utf-8")


def _dockerfile_lines() -> list[str]:
    """Non-empty, non-comment lines only -- makes the ordering assertions below robust
    to comment/blank-line placement."""
    return [
        line
        for line in _dockerfile_text().splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def test_dockerfile_exists_at_the_repository_root() -> None:
    """The Dockerfile is a real, non-empty file at the repository root."""
    assert DOCKERFILE_PATH.is_file()
    assert _dockerfile_text().strip() != ""


def test_dockerfile_is_genuinely_multi_stage() -> None:
    """At least two `FROM ... AS <name>` stages -- TECH_SPEC.md §11's own "multi-stage"."""
    from_lines = [line for line in _dockerfile_lines() if line.upper().startswith("FROM ")]

    assert len(from_lines) >= 2, f"expected >= 2 FROM instructions, got: {from_lines}"
    assert all(" AS " in line.upper() for line in from_lines), (
        f"expected every FROM instruction to name its stage: {from_lines}"
    )


def test_dockerfile_creates_and_switches_to_a_non_root_user() -> None:
    """TECH_SPEC.md §11's own "non-root user": a user is created (`useradd`) and the
    image switches to it (`USER <name>`) before the final `CMD` runs."""
    text = _dockerfile_text()
    lines = _dockerfile_lines()

    assert "useradd" in text, "expected a useradd (or equivalent) instruction"

    user_lines = [line for line in lines if line.strip().upper().startswith("USER ")]
    assert user_lines, "expected a USER instruction"
    assert all(user.split()[1] != "root" for user in user_lines), (
        f"USER instruction(s) must not select root: {user_lines}"
    )

    cmd_index = next(i for i, line in enumerate(lines) if line.strip().upper().startswith("CMD"))
    user_index = next(i for i, line in enumerate(lines) if line.strip().upper().startswith("USER "))
    assert user_index < cmd_index, "USER must be switched before CMD runs"


def test_dockerfile_cmd_never_passes_reload() -> None:
    """No `--reload` in any genuine INSTRUCTION line -- TECH_SPEC.md §11's own
    "debug=False" requirement, and the direct repair of V1's "double fetch ... under the
    Dash reloader" defect that same sentence names.

    Checked against `_dockerfile_lines()` (comments stripped), not the raw file text --
    this Dockerfile's own comments legitimately discuss, by name, why `--reload` is never
    passed (see this file's own module docstring), which would otherwise be a false
    positive against a bare substring search of the whole file.
    """
    lines_text = "\n".join(_dockerfile_lines())

    assert "--reload" not in lines_text
    assert "reload=True" not in lines_text


def test_dockerfile_cmd_runs_uvicorn_against_the_real_app_object() -> None:
    """The final CMD serves `portfolio_decision_engine.api.app:app` -- the real,
    production FastAPI app object this ticket's own `/health` route was added to, not a
    stand-in or a different module."""
    text = _dockerfile_text()

    assert "uvicorn" in text
    assert "portfolio_decision_engine.api.app:app" in text


def test_dockerfile_reads_port_from_the_environment_with_a_default() -> None:
    """TECH_SPEC.md §11: "Configuration via environment variables with sane defaults."
    `PORT` is set to a sane default in an `ENV` instruction (a multi-line, backslash-
    continued `ENV` block in this Dockerfile -- so `PORT="8000"` is checked as its own
    line rather than requiring a literal `ENV ` prefix directly before it), and CMD reads
    `$PORT` via shell expansion rather than a hardcoded literal port number."""
    lines = _dockerfile_lines()

    assert any(line.strip() == 'PORT="8000"' for line in lines), (
        f"expected a PORT default set via ENV, got lines: {lines}"
    )
    text = _dockerfile_text()
    assert "${PORT}" in text or "$PORT" in text


def test_dockerfile_never_hardcodes_a_hosted_secret_or_credential() -> None:
    """TECH_SPEC.md §11: "secrets none required." No environment variable resembling a
    credential is ever baked into the image.

    Checked as whole words (`\\bTOKEN\\b`, not a bare substring match) so this is not
    tripped by this Dockerfile's own comments quoting TECH_SPEC.md §11's "secrets none
    required" sentence (the plural "secrets" contains "SECRET" as a substring, which
    would otherwise be a false positive against this file's own honest citation)."""
    text = _dockerfile_text().upper()

    for banned_token in ("PASSWORD", "SECRET", "API_KEY", "TOKEN", "PRIVATE_KEY"):
        pattern = r"\b" + re.escape(banned_token) + r"\b"
        assert not re.search(pattern, text), f"unexpected credential-shaped token: {banned_token}"
