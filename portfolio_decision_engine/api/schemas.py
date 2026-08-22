"""Pydantic v2 schemas at the API boundary — BUILD_BACKLOG.md ticket 6.1.

TECH_SPEC.md §3.1 names `api/` as: "FastAPI. Routes, Pydantic schemas,
template rendering." This module holds the schemas half of that list.

--- What this schema models, and why -----------------------------------

TECH_SPEC.md §4 STAGE 1 INGEST's own INPUT row (read directly from
`TECH_SPEC.md` in this session, quoted verbatim) is:

    "Uploaded CSV **or** stored fixture id; mandate id; optional as-of
    date; config version"

`RunSubmissionRequest` below models exactly that shape: a portfolio
source (either raw CSV text or a stored fixture id — mutually
exclusive, exactly one required), a mandate id, an optional as-of date,
and a config version.

It deliberately does NOT also model `pipeline.stages.run_full_pipeline`'s
other keyword parameters (`lookback`, `code_version`, `seed`, `provider`,
`risk_free_rate`, `objective`, `quality_thresholds`/`transform_thresholds`/
`analyze_thresholds`/`optimize_thresholds`) — those are server-side
run configuration (injected dependencies, thresholds, code version),
not part of what a caller submits over the API boundary per STAGE 1
INGEST's own documented INPUT. Wiring `RunSubmissionRequest` into an
actual call to `run_full_pipeline` is ticket 6.3's job, not this one's.

--- Why `csv_text`/`fixture_id` are on ONE schema, not two -----------------

STAGE 1's INPUT row phrases the portfolio source as a single either/or
("Uploaded CSV **or** stored fixture id"), not two independent request
shapes. Modelling it as two optional fields on one schema, with a
`model_validator` enforcing "exactly one of the two is present", keeps
that either/or an enforced *schema* invariant — the same "malformed
payloads rejected by schema, not by the domain" contract this ticket's
own acceptance criterion states, applied to this specific field.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict, Field, model_validator


class RunSubmissionRequest(BaseModel):
    """The run-submission request shape STAGE 1 INGEST's own INPUT row describes.

    - `csv_text`: raw portfolio CSV content, when the caller is
      uploading their own portfolio.
    - `fixture_id`: a stored fixture id (e.g. `"sample-balanced"`),
      when the caller is selecting one of the committed demo fixtures
      instead of uploading a CSV. Exactly one of `csv_text`/`fixture_id`
      must be supplied — never both, never neither.
    - `mandate_id`: required, non-empty.
    - `as_of`: optional; when omitted, the caller is asking for "today"
      (resolved by whichever later ticket wires this schema to
      `run_full_pipeline`, not by this schema itself).
    - `config_version`: required, non-empty — STAGE 1's own INPUT row
      names this as part of the ingest request shape.
    """

    # `extra="forbid"` (not the stripping variant of `ConfigDict`) --
    # `csv_text` is raw file content passed through verbatim; stripping
    # whitespace model-wide would silently alter a caller's uploaded CSV
    # bytes, which is exactly the kind of silent input-rewriting
    # CLAUDE.md's standing rule and TECH_SPEC.md §4 STAGE 1's own "V1
    # repair" note (guessing/rewriting user input silently) warn against.
    model_config = ConfigDict(extra="forbid")

    csv_text: str | None = None
    fixture_id: str | None = None
    mandate_id: str = Field(min_length=1)
    as_of: date | None = None
    config_version: str = Field(min_length=1)

    @model_validator(mode="after")
    def _exactly_one_portfolio_source(self) -> "RunSubmissionRequest":
        """Reject a payload naming both `csv_text` and `fixture_id`, or neither.

        STAGE 1 INGEST's own INPUT row phrases the portfolio source as
        a single either/or ("Uploaded CSV **or** stored fixture id") —
        this enforces that as a schema-level invariant, raising
        `pydantic.ValidationError` (surfaced by FastAPI as an HTTP 422)
        before any handler or domain code runs.
        """
        has_csv = self.csv_text is not None and self.csv_text != ""
        has_fixture = self.fixture_id is not None and self.fixture_id != ""
        if has_csv == has_fixture:
            raise ValueError(
                "exactly one of 'csv_text' or 'fixture_id' must be supplied "
                f"(got csv_text={self.csv_text!r}, fixture_id={self.fixture_id!r})"
            )
        return self
