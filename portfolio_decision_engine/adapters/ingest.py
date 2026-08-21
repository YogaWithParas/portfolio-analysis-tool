"""`ingest_portfolio_from_csv_*` — the file-I/O half of STAGE 1 INGEST.

BUILD_BACKLOG.md ticket 4.3 — TECH_SPEC.md §4 STAGE 1 INGEST. Mirrors
`adapters/mandates.py`'s own split: reading text from disk and splitting
raw CSV text into rows is I/O-adjacent plumbing and belongs here; every
actual parsing/validation decision (column mapping, unit interpretation,
duplicate detection, weight-sum validation) is delegated to
`domain/ingest.py`'s pure functions, never re-implemented here.

`ingest_portfolio_from_csv_text`/`_file` additionally resolve the run's
mandate (`adapters/mandates.py`'s `load_mandate`, ticket 3.2, unmodified)
in the same call, mirroring TECH_SPEC.md §4 STAGE 1 PROCESS's own
bundling of both concerns: "construct ticker-labelled `Weights`; resolve
`MandateSpec` from config; validate the mandate's own well-formedness."
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

from portfolio_decision_engine.adapters.mandates import load_mandate
from portfolio_decision_engine.domain.ingest import (
    MalformedPortfolioCsvError,
    PortfolioInput,
    build_portfolio_input,
)
from portfolio_decision_engine.domain.mandate import MandateSpec


class PortfolioFileUnreadableError(ValueError):
    """Raised when a portfolio CSV file cannot be read from disk.

    Mirrors `adapters/mandates.py`'s `MalformedMandatesConfigFileError`'s
    own "wrap the underlying OSError with the offending path" pattern —
    TECH_SPEC.md §4 STAGE 1's own "file unreadable or not CSV" FAIL
    condition, the file-unreadable half specifically.
    """


def read_portfolio_csv_file(path: Path | str) -> str:
    """Read the raw text of a portfolio CSV file from disk.

    Raises `PortfolioFileUnreadableError` (wrapping the underlying
    `OSError`) if the file cannot be read — a missing file, a directory
    given instead of a file, or a permissions error.
    """
    resolved = Path(path)
    try:
        return resolved.read_text(encoding="utf-8")
    except OSError as exc:
        raise PortfolioFileUnreadableError(
            f"could not read portfolio CSV file at {resolved}: {exc}"
        ) from exc


def parse_portfolio_csv_text(csv_text: str) -> tuple[list[str], list[list[str]]]:
    """Split raw CSV text into a header row and a list of data rows.

    Uses the stdlib `csv` module (never `pandas` — this is plain
    row-splitting, not a domain-shaped operation). Raises
    `MalformedPortfolioCsvError` — TECH_SPEC.md §4 STAGE 1's "not CSV"
    FAIL condition — if the text contains no rows at all (no header),
    which is the one case `csv.reader` itself cannot detect. Blank
    trailing lines (a row of only-whitespace cells) are dropped from the
    returned data rows without affecting genuine, non-blank rows.
    """
    reader = csv.reader(io.StringIO(csv_text))
    rows = list(reader)
    if not rows:
        raise MalformedPortfolioCsvError("portfolio CSV text is empty — no header row found")

    header, *data_rows = rows
    non_blank_rows = [row for row in data_rows if any(cell.strip() for cell in row)]
    return header, non_blank_rows


def ingest_portfolio_from_csv_text(
    csv_text: str,
    mandate_id: str,
    mandates_config_path: Path | str | None = None,
) -> tuple[PortfolioInput, MandateSpec]:
    """Parse `csv_text` into a `PortfolioInput` and resolve `mandate_id` — STAGE 1 INGEST, in full.

    Raises `domain/ingest.py`'s typed exceptions for any CSV-shape
    defect, and `adapters/mandates.py`'s `UnknownMandateError` /
    `MalformedMandatesConfigFileError` (or `domain/mandate.py`'s
    `MalformedMandateConfigError` / a plain `ValueError` for a single
    malformed rule) for a mandate-resolution defect — see those modules'
    own docstrings for exactly which is raised when. Every one of these
    is a `ValueError` subclass, this codebase's established "malformed
    configuration" signal (mirrors `adapters/mandates.py`'s own
    `load_mandate` docstring, which documents the identical multi-type
    exception surface for the mandate half alone).
    """
    header, rows = parse_portfolio_csv_text(csv_text)
    portfolio_input = build_portfolio_input(header, rows)
    mandate = load_mandate(mandate_id, mandates_config_path)
    return portfolio_input, mandate


def ingest_portfolio_from_csv_file(
    csv_path: Path | str,
    mandate_id: str,
    mandates_config_path: Path | str | None = None,
) -> tuple[PortfolioInput, MandateSpec]:
    """Read `csv_path` from disk, then delegate to `ingest_portfolio_from_csv_text`.

    Raises `PortfolioFileUnreadableError` if the file cannot be read, in
    addition to every exception `ingest_portfolio_from_csv_text` itself
    may raise.
    """
    csv_text = read_portfolio_csv_file(csv_path)
    return ingest_portfolio_from_csv_text(csv_text, mandate_id, mandates_config_path)
