"""`load_mandate` — reads `config/mandates.yaml`, the file-I/O half of ticket 3.2.

BUILD_BACKLOG.md ticket 3.2 — "`config/mandates.yaml` + loader; rule-digest
derivation". Acceptance criterion: "`balanced-mandate-v1` loads; unknown
ids `FAIL` at INGEST; the digest is stable."

--- The domain/adapters boundary this module respects -----------------------

Reading a YAML file from disk is I/O, which belongs in `adapters/`
(mirroring `adapters/fixtures.py`'s own "reads a committed file from disk"
pattern) -- `domain/` must remain pure per TECH_SPEC.md §3.1's layering
principle, enforced by `test_import_boundary.py`. This module's own job is
narrow: read `config/mandates.yaml` with `yaml.safe_load` (never the
unsafe `yaml.load`), look up the requested mandate id, and hand the
already-parsed mapping to `domain/mandate.py`'s pure
`mandate_spec_from_mapping` -- all actual parsing/validation logic lives
there, not here, so it is testable without ever touching a real file (see
`test_mandate.py`'s dedicated pure-parser tests).

--- Scope: "FAIL at INGEST" for this ticket ----------------------------------

TECH_SPEC.md §4 STAGE 1 INGEST's own FAILURE CONDITION names "unknown
mandate id" as one of its FAIL cases. The full STAGE 1 pipeline stage
(`pipeline/`, still an untouched placeholder) is a later ticket's job --
this ticket's own scope is: the loader raises a clear, typed exception
(`UnknownMandateError`) for an unknown mandate id, which a future STAGE 1
ticket will catch and convert into `StageResult(FAIL, ...)`. This module
does not itself construct or return a `StageResult`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]  # PyYAML ships no inline type stubs

from portfolio_decision_engine.domain.mandate import MandateSpec, mandate_spec_from_mapping

# `Path(__file__).resolve().parent.parent` from
# `portfolio_decision_engine/adapters/mandates.py` is `portfolio_decision_engine/`,
# so this resolves to `portfolio_decision_engine/config/mandates.yaml` --
# the first real file in `config/`, committed to the repository per this
# ticket's acceptance criterion.
DEFAULT_MANDATES_CONFIG_PATH = (
    Path(__file__).resolve().parent.parent / "config" / "mandates.yaml"
)


class UnknownMandateError(ValueError):
    """Raised when `load_mandate` is asked for a mandate id not present in the config.

    Mirrors this codebase's established pattern of a new, narrowly-scoped
    exception per new failure mode rather than a bare `KeyError`
    (`adapters/fixtures.py`'s `UnknownFixtureTickerError`,
    `adapters/market_data.py`'s `UnresolvableTickerError`). Never silently
    returns `None` or an empty `MandateSpec` -- this is the loader's own
    half of TECH_SPEC.md §4 STAGE 1 INGEST's "unknown mandate id" FAILURE
    CONDITION (see this module's docstring for exactly what "FAIL at
    INGEST" means for this ticket's own scope).
    """


class MalformedMandatesConfigFileError(ValueError):
    """Raised when `config/mandates.yaml` itself cannot be parsed as the expected shape.

    Covers both genuinely unparseable YAML (`yaml.safe_load` itself
    raising) and a parsed structure missing the required top-level
    `mandates:` mapping -- never silently treated as "zero mandates
    available" or swallowed into a confusing `KeyError`/`AttributeError`
    from deep inside this module.
    """


def _load_raw_config(config_path: Path) -> dict[str, Any]:
    """Read and `yaml.safe_load` `config_path`, validating its top-level shape.

    Returns the parsed `{"mandates": {...}}` structure's own value type
    (a plain `dict` from `yaml.safe_load`). Raises
    `MalformedMandatesConfigFileError` if the file cannot be parsed as
    YAML at all, or if the parsed structure has no top-level `mandates`
    mapping.
    """
    try:
        raw_text = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise MalformedMandatesConfigFileError(
            f"could not read mandates config file at {config_path}: {exc}"
        ) from exc

    try:
        parsed = yaml.safe_load(raw_text)
    except yaml.YAMLError as exc:
        raise MalformedMandatesConfigFileError(
            f"mandates config file at {config_path} is not valid YAML: {exc}"
        ) from exc

    if not isinstance(parsed, dict) or "mandates" not in parsed:
        raise MalformedMandatesConfigFileError(
            f"mandates config file at {config_path} must have a top-level "
            f"'mandates' mapping, got {parsed!r}"
        )
    mandates_section = parsed["mandates"]
    if not isinstance(mandates_section, dict):
        raise MalformedMandatesConfigFileError(
            f"mandates config file at {config_path}: 'mandates' must be a mapping, "
            f"got {type(mandates_section).__name__}"
        )
    return mandates_section


def load_mandate(mandate_id: str, config_path: Path | str | None = None) -> MandateSpec:
    """Load `mandate_id` from `config_path` (default `config/mandates.yaml`) as a `MandateSpec`.

    Reads and `yaml.safe_load`s the config file (the only I/O in this
    function), then delegates parsing of the requested mandate's own
    mapping to `domain/mandate.py`'s pure `mandate_spec_from_mapping`.

    Raises `UnknownMandateError` if `mandate_id` is not present in the
    config -- naming the requested id and every id that *is* available,
    never silently returning `None` or an empty `MandateSpec`.
    Raises `MalformedMandatesConfigFileError` if the file itself cannot be
    read/parsed as the expected top-level shape.
    Raises `MalformedMandateConfigError` (from `domain/mandate.py`) if the
    requested mandate's own mapping has the wrong shape, and a plain
    `ValueError` if an individual rule is internally malformed (see
    `mandate_spec_from_mapping`'s own docstring for exactly which is
    which).
    """
    resolved_path = Path(config_path) if config_path is not None else DEFAULT_MANDATES_CONFIG_PATH
    mandates_section = _load_raw_config(resolved_path)

    if mandate_id not in mandates_section:
        raise UnknownMandateError(
            f"unknown mandate id {mandate_id!r} -- not present in "
            f"{resolved_path} (available: {sorted(mandates_section)!r})"
        )

    return mandate_spec_from_mapping(mandate_id, mandates_section[mandate_id])
