"""Tests for BUILD_BACKLOG.md ticket 6.8's JSON serializer --

`pipeline.context.run_record_to_json_dict`.

Acceptance criterion, verbatim: "Downloadable, valid JSON." This file's own
job (see `tests/test_run_record_download_route.py` for the HTTP route's own
tests, and `tests/test_run_record_view.py` for the "viewable" `<pre>`
rendering) is proving, directly against the pure serializer function:

  1. The result of `json.dumps(run_record_to_json_dict(record))` round-trips
     through `json.loads` without error, for a completed run, a
     VALIDATE-halted run and an INGEST-halted run alike.
  2. The deterministic/operational separation TECH_SPEC.md §6.5 (read
     directly this session) requires -- "It contains both the deterministic
     and the operational material, clearly separated ... The separation is
     explicit in the document structure" -- is genuinely present in the
     JSON *structure* itself: `provenance` is a JSON object with two
     distinct sub-objects, `semantic` and `operational`, never merged into
     one flat mapping.
  3. `None` fields (an honestly-absent `result_digest` on a halted run;
     `results.comparison` on a run that never reached COMPARE; ...) survive
     as JSON `null`, never fabricated, never crashing the serializer.
  4. Every one of `RunRecord`'s own eight top-level fields
     (identity/inputs/provenance/conventions/stages/results/explanation/
     terminal_status) is present, keyed by name -- not merely "some JSON
     came back."

Every `RunRecord` below is built from a real `run_full_pipeline` call
against a real, committed fixture -- never a hand-constructed fake
`FullRunResult`/`RunRecord` -- mirroring `tests/test_run_strip.py`'s,
`tests/test_provenance_ribbon.py`'s, `tests/test_result_view.py`'s and
`tests/test_failure_detail.py`'s own established pattern. Literals
(`as_of`/`lookback`/`mandate_id`) are reused verbatim from each fixture's
own already-reviewed dedicated test file, never invented afresh here.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from portfolio_decision_engine.adapters.fixtures import FixtureProvider
from portfolio_decision_engine.pipeline.context import (
    RunRecord,
    build_run_record,
    run_record_to_json_dict,
)
from portfolio_decision_engine.pipeline.stages import run_full_pipeline

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"

_SAMPLE_BALANCED_PORTFOLIO_CSV_PATH = FIXTURES_DIR / "sample-balanced" / "portfolio.csv"
_SAMPLE_BALANCED_AS_OF = date(2022, 12, 30)
_SAMPLE_BALANCED_LOOKBACK = timedelta(days=365 * 3)

_SAMPLE_BROKEN_DATA_DIR = FIXTURES_DIR / "sample-broken-data"
_SAMPLE_BROKEN_DATA_AS_OF = date(2022, 8, 12)
_SAMPLE_BROKEN_DATA_LOOKBACK = timedelta(days=221)

_SAMPLE_BAD_INPUT_PORTFOLIO_CSV_PATH = FIXTURES_DIR / "sample-bad-input" / "portfolio.csv"
_SAMPLE_BAD_INPUT_AS_OF = date(2022, 8, 12)
_SAMPLE_BAD_INPUT_LOOKBACK = timedelta(days=221)


def _build_sample_balanced_run_record() -> RunRecord:
    csv_text = _SAMPLE_BALANCED_PORTFOLIO_CSV_PATH.read_text(encoding="utf-8")
    result = run_full_pipeline(
        csv_text=csv_text,
        mandate_id="balanced-mandate-v1",
        as_of=_SAMPLE_BALANCED_AS_OF,
        lookback=_SAMPLE_BALANCED_LOOKBACK,
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=FixtureProvider(),
        risk_free_rate=0.02,
    )
    return build_run_record(result, result.execution_id)


def _build_sample_broken_data_run_record() -> RunRecord:
    csv_text = (_SAMPLE_BROKEN_DATA_DIR / "portfolio.csv").read_text(encoding="utf-8")
    result = run_full_pipeline(
        csv_text=csv_text,
        mandate_id="balanced-mandate-v1",
        as_of=_SAMPLE_BROKEN_DATA_AS_OF,
        lookback=_SAMPLE_BROKEN_DATA_LOOKBACK,
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=FixtureProvider(panel_path=_SAMPLE_BROKEN_DATA_DIR / "prices.csv"),
        risk_free_rate=0.02,
    )
    return build_run_record(result, result.execution_id)


def _build_sample_bad_input_run_record() -> RunRecord:
    csv_text = _SAMPLE_BAD_INPUT_PORTFOLIO_CSV_PATH.read_text(encoding="utf-8")
    result = run_full_pipeline(
        csv_text=csv_text,
        mandate_id="balanced-mandate-v1",
        as_of=_SAMPLE_BAD_INPUT_AS_OF,
        lookback=_SAMPLE_BAD_INPUT_LOOKBACK,
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=FixtureProvider(),
        risk_free_rate=0.02,
    )
    return build_run_record(result, result.execution_id)


# =============================================================================
# 1. Round-trips through json.loads without error -- all three fixture paths.
# =============================================================================


def test_sample_balanced_completed_run_record_round_trips_through_json_loads() -> None:
    record = _build_sample_balanced_run_record()
    payload = run_record_to_json_dict(record)

    text = json.dumps(payload)
    reparsed = json.loads(text)

    assert reparsed == payload


def test_sample_broken_data_validate_halted_run_record_round_trips_through_json_loads() -> None:
    record = _build_sample_broken_data_run_record()
    payload = run_record_to_json_dict(record)

    text = json.dumps(payload)
    reparsed = json.loads(text)

    assert reparsed == payload


def test_sample_bad_input_ingest_halted_run_record_round_trips_through_json_loads() -> None:
    record = _build_sample_bad_input_run_record()
    payload = run_record_to_json_dict(record)

    text = json.dumps(payload)
    reparsed = json.loads(text)

    assert reparsed == payload


# =============================================================================
# 2. Deterministic/operational separation is genuinely present in the structure.
# =============================================================================


def test_completed_run_record_provenance_is_two_distinct_nested_objects_not_flattened() -> None:
    """TECH_SPEC.md §6.5: "provenance: semantic (...) operational (...)" -- both present as
    their own JSON objects, keyed `semantic`/`operational`, never merged into one mapping
    that mixes reproducible and non-reproducible fields together."""
    record = _build_sample_balanced_run_record()
    payload = run_record_to_json_dict(record)

    provenance = payload["provenance"]
    assert set(provenance.keys()) == {"semantic", "operational"}
    assert isinstance(provenance["semantic"], dict)
    assert isinstance(provenance["operational"], dict)

    # The semantic half never carries an operational field, and vice versa --
    # a genuine structural separation, not merely two keys with overlapping content.
    semantic_keys = set(provenance["semantic"].keys())
    operational_keys = set(provenance["operational"].keys())
    assert semantic_keys == {
        "provider_name",
        "adjustment_convention_id",
        "as_of",
        "lookback",
        "coverage",
        "aligned_start",
        "aligned_end",
    }
    assert operational_keys == {"retrieval_timestamp", "cache_hit", "cache_age"}
    assert semantic_keys.isdisjoint(operational_keys)


def test_validate_halted_run_record_still_separates_provenance_semantic_and_operational() -> (
    None
):
    """`sample-broken-data` halts at VALIDATE having already retrieved a price history --
    both provenance sub-objects are populated (not None), and remain structurally
    separated exactly as the completed-run case above."""
    record = _build_sample_broken_data_run_record()
    payload = run_record_to_json_dict(record)

    provenance = payload["provenance"]
    assert set(provenance.keys()) == {"semantic", "operational"}
    assert provenance["semantic"] is not None
    assert provenance["operational"] is not None
    assert provenance["semantic"]["provider_name"] is not None
    # retrieval_timestamp is the honest operational fact this fixture provider
    # (no caching wrapper) reports -- None, not a fabricated wall-clock value.
    assert "retrieval_timestamp" in provenance["operational"]


def test_ingest_halted_run_record_reports_honestly_absent_provenance_not_fabricated() -> None:
    """`sample-bad-input` never builds a `RunContext` -- there is no real `DataProvenance`
    to report on. Both sub-objects are `null`, never a placeholder/fabricated value, and
    the top-level `provenance` object still carries both keys."""
    record = _build_sample_bad_input_run_record()
    payload = run_record_to_json_dict(record)

    provenance = payload["provenance"]
    assert set(provenance.keys()) == {"semantic", "operational"}
    assert provenance["semantic"] is None
    assert provenance["operational"] is None


# =============================================================================
# 3. None fields survive as JSON null, never fabricated, never a crash.
# =============================================================================


def test_completed_run_result_digest_is_a_non_null_string() -> None:
    record = _build_sample_balanced_run_record()
    payload = run_record_to_json_dict(record)

    assert isinstance(payload["identity"]["result_digest"], str)
    assert len(payload["identity"]["result_digest"]) > 0


def test_validate_halted_run_carries_a_null_result_digest_but_a_real_fingerprint() -> None:
    """TECH_SPEC.md §6.3 (read directly this session): "a halted run carries no
    `result_digest` ... it produced no analytical result to digest." """
    record = _build_sample_broken_data_run_record()
    payload = run_record_to_json_dict(record)

    assert payload["identity"]["result_digest"] is None
    assert isinstance(payload["identity"]["analysis_fingerprint"], str)


def test_ingest_halted_run_carries_null_fingerprint_and_null_digest() -> None:
    """`sample-bad-input` fails before any `RunContext` is built -- honestly `None`, not a
    fabricated fingerprint over unparsed input."""
    record = _build_sample_bad_input_run_record()
    payload = run_record_to_json_dict(record)

    assert payload["identity"]["analysis_fingerprint"] is None
    assert payload["identity"]["result_digest"] is None


def test_halted_run_results_are_null_not_fabricated() -> None:
    """`sample-bad-input` halts at INGEST -- no analytics stage ever ran, so every field of
    `results` is honestly `None`, not a partial/fabricated analytics payload."""
    record = _build_sample_bad_input_run_record()
    payload = run_record_to_json_dict(record)

    results = payload["results"]
    assert results["comparison"] is None
    assert results["current_compliance"] is None
    assert results["proposed_compliance"] is None
    assert results["proposed_weights"] is None
    assert results["quality_report"] is None


# =============================================================================
# 4. Every one of RunRecord's own eight top-level fields is present, by name.
# =============================================================================


def test_completed_run_record_json_dict_has_exactly_run_records_own_eight_top_level_keys() -> (
    None
):
    record = _build_sample_balanced_run_record()
    payload = run_record_to_json_dict(record)

    assert set(payload.keys()) == {
        "identity",
        "inputs",
        "provenance",
        "conventions",
        "stages",
        "results",
        "explanation",
        "terminal_status",
    }


def test_completed_run_record_stages_lists_all_eight_stages_by_name_in_order() -> None:
    record = _build_sample_balanced_run_record()
    payload = run_record_to_json_dict(record)

    stage_names = [entry["stage"] for entry in payload["stages"]]
    assert stage_names == [
        "INGEST",
        "VALIDATE",
        "TRANSFORM",
        "ANALYZE",
        "CHECK_MANDATE",
        "OPTIMIZE",
        "COMPARE",
        "EXPLAIN",
    ]
    # Every stage status is a real StageStatus member name, never a raw int/other value.
    for entry in payload["stages"]:
        assert entry["status"] in {"PASS", "WARN", "FAIL", "NOT_RUN"}


def test_ingest_halted_run_downstream_stages_report_not_run_by_name() -> None:
    record = _build_sample_bad_input_run_record()
    payload = run_record_to_json_dict(record)

    stages_by_name = {entry["stage"]: entry["status"] for entry in payload["stages"]}
    assert stages_by_name["INGEST"] == "FAIL"
    for stage_name in ("VALIDATE", "TRANSFORM", "ANALYZE", "CHECK_MANDATE", "OPTIMIZE",
                       "COMPARE", "EXPLAIN"):
        assert stages_by_name[stage_name] == "NOT_RUN"


# =============================================================================
# Per-type rendering choices, exercised against real values.
# =============================================================================


def test_completed_run_inputs_as_of_and_lookback_render_as_iso_date_and_total_seconds() -> None:
    record = _build_sample_balanced_run_record()
    payload = run_record_to_json_dict(record)

    assert payload["inputs"]["as_of"] == "2022-12-30"
    assert payload["inputs"]["lookback"] == float(365 * 3 * 24 * 60 * 60)


def test_completed_run_holdings_render_as_a_ticker_keyed_json_object() -> None:
    """`Weights` (a `Mapping`, not a dataclass) renders as a plain JSON object keyed by
    ticker -- never as a positional list, mirroring `domain/portfolio.py`'s own
    "never positional" discipline."""
    record = _build_sample_balanced_run_record()
    payload = run_record_to_json_dict(record)

    holdings = payload["inputs"]["holdings"]
    assert isinstance(holdings, dict)
    assert all(isinstance(weight, float) for weight in holdings.values())
    assert list(holdings.keys()) == sorted(holdings.keys())


def test_unrecognised_value_type_raises_type_error_rather_than_silently_stringifying() -> None:
    """TECH_SPEC.md §9: "A crash is preferable to a wrong number." -- an object type this
    renderer has no explicit rule for must not be silently `str()`-ed or dropped."""
    from portfolio_decision_engine.pipeline.context import _run_record_json_value

    class _Unrecognised:
        pass

    try:
        _run_record_json_value(_Unrecognised())
    except TypeError:
        pass
    else:
        raise AssertionError("expected TypeError for an unrecognised value type")
