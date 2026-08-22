"""Tests for BUILD_BACKLOG.md ticket 6.4 -- the run strip
(`web/templates/_run_strip.html`).

Acceptance criterion, verbatim: "Renders correctly for happy, warn,
`VALIDATE`-halt and `INGEST`-halt paths."

TECH_SPEC.md §6.6 (read directly this session): "One Jinja partial,
rendered on every result view, driven directly by the eight
`StageResult` objects, displaying `analysis_fingerprint`, `result_digest`
(when present) and `execution_id`." MVP_SPEC.md §3.1 (read directly this
session) gives the run strip's own literal chip-status vocabulary
(`✓`/`⚠`/`✗`/`·` for PASS/WARN/FAIL/NOT_RUN) and the two worked summary-
line shapes (a completed run's `analysis ... · result ... · exec ... ·
as-of ... · N obs · M assets`; a halted run's `analysis ... · exec ... ·
HALTED AT <STAGE> · N checks failed · no analytics produced`, with no
`result_digest` at all).

Every `RunRecord` used below is built from a real `run_full_pipeline`
call (never a hand-constructed fake `FullRunResult`/`RunRecord`), per
this ticket's own instructions:

  - "happy" (all eight stages PASS, zero WARN, `result_digest` present)
    has no existing committed fixture -- built here from a hand-crafted,
    inline four-ticker synthetic price panel (mirroring
    `tests/test_stages.py`'s own `_synthetic_panel`/`_StubPriceProvider`
    pattern) and a deliberately loose, test-local mandate loaded via
    `run_full_pipeline`'s own `mandates_config_path` parameter -- never
    written to the real, committed `config/mandates.yaml`.
  - "warn" reuses the `sample-balanced` fixture, whose own already-
    reviewed dedicated test file (`tests/test_stages.py`'s flagship
    end-to-end test) documents CHECK_MANDATE WARN as its real outcome.
  - "VALIDATE-halt" reuses the `sample-broken-data` fixture
    (`tests/test_sample_broken_data_fixture.py`'s own already-reviewed
    literals and outcome: INGEST PASS -> VALIDATE FAIL, three distinct
    failed check classes).
  - "INGEST-halt" reuses the `sample-bad-input` fixture
    (`tests/test_sample_bad_input_fixture.py`'s own already-reviewed
    literals and outcome: INGEST FAIL, no RunContext ever built).

The partial is rendered directly, in isolation, via a plain
`jinja2.Environment` pointed at `web/templates/` -- not indirectly
through an HTTP round trip -- so these assertions are proof about the
partial's own content, not merely that some page returned HTTP 200.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from pathlib import Path

import jinja2
import numpy as np
import pandas as pd

from portfolio_decision_engine.adapters.fixtures import FixtureProvider
from portfolio_decision_engine.domain.conventions import PRICE_ADJ
from portfolio_decision_engine.domain.market_data import (
    DataProvenance,
    PriceHistoryResult,
    PriceProvider,
)
from portfolio_decision_engine.domain.optimizer import Objective
from portfolio_decision_engine.pipeline.context import RunRecord, StageName, build_run_record
from portfolio_decision_engine.pipeline.stages import run_full_pipeline

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "web" / "templates"
FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"

# =============================================================================
# Rendering helper -- the partial in isolation, no HTTP round trip
# =============================================================================

_ENV = jinja2.Environment(loader=jinja2.FileSystemLoader(str(TEMPLATES_DIR)), autoescape=True)


def _render_run_strip(record: RunRecord) -> str:
    return _ENV.get_template("_run_strip.html").render(record=record)


# =============================================================================
# Scenario 1 -- "happy": all eight stages PASS, zero WARN anywhere.
#
# No committed fixture is all-PASS (sample-balanced always WARNs at
# CHECK_MANDATE) -- built here from a hand-crafted four-ticker synthetic
# panel and a deliberately loose, test-local mandate (60% cap, well above
# any of the four near-identical assets' natural weight), mirroring
# tests/test_stages.py's own `_synthetic_panel`/`_StubPriceProvider`.
# =============================================================================

_HAPPY_TICKERS = ("HAPA", "HAPB", "HAPC", "HAPD")
_HAPPY_AS_OF = date(2022, 10, 3)
_HAPPY_LOOKBACK = timedelta(days=700)


def _happy_synthetic_panel() -> pd.DataFrame:
    """Four tickers drawn from the identical return distribution (differing only by the
    RNG's own sequential draws) -- deliberately homogeneous, so neither ANALYZE's
    concentration check nor OPTIMIZE's binding-constraint check has cause to WARN."""
    dates = pd.bdate_range(start="2020-01-02", periods=750)
    rng = np.random.default_rng(7)
    data = {}
    for ticker in _HAPPY_TICKERS:
        daily_returns = rng.normal(loc=0.0004, scale=0.01, size=750)
        data[ticker] = 100.0 * np.cumprod(1.0 + daily_returns)
    return pd.DataFrame(data, index=dates)


class _HappyStubPriceProvider(PriceProvider):
    """A hand-controlled `PriceProvider` for the happy-path scenario -- mirrors
    tests/test_stages.py's own `_StubPriceProvider`, not reused directly (that class is
    module-private to that file), never touching the network."""

    def __init__(self, panel: pd.DataFrame) -> None:
        self._panel = panel

    def get_price_history(
        self, tickers: Iterable[str], as_of: date, lookback: timedelta
    ) -> PriceHistoryResult:
        requested = list(tickers)
        as_of_ts = pd.Timestamp(as_of)
        start_ts = pd.Timestamp(as_of - lookback)
        mask = (self._panel.index >= start_ts) & (self._panel.index <= as_of_ts)
        windowed = self._panel.loc[mask, requested].copy()
        aligned_start = windowed.index.min().date() if len(windowed) else None
        aligned_end = windowed.index.max().date() if len(windowed) else None
        provenance = DataProvenance(
            provider_name="HappyStubPriceProvider",
            adjustment_convention=PRICE_ADJ,
            as_of=as_of,
            lookback=lookback,
            aligned_start=aligned_start,
            aligned_end=aligned_end,
        )
        return PriceHistoryResult(panel=windowed, provenance=provenance)


def _build_happy_run_record(tmp_path: Path) -> RunRecord:
    mandates_yaml = tmp_path / "mandates.yaml"
    mandates_yaml.write_text(
        "mandates:\n"
        "  happy-path-test-mandate:\n"
        "    rules:\n"
        "      - id: MAX_POSITION\n"
        "        type: position_upper_bound\n"
        "        limit: 0.60\n"
        '        applies_to: "*"\n'
        "      - id: MIN_POSITION\n"
        "        type: position_lower_bound\n"
        "        limit: 0.00\n"
        '        applies_to: "*"\n',
        encoding="utf-8",
    )
    csv_text = "ticker,weight\n" + "\n".join(f"{t},0.25" for t in _HAPPY_TICKERS) + "\n"

    result = run_full_pipeline(
        csv_text=csv_text,
        mandate_id="happy-path-test-mandate",
        as_of=_HAPPY_AS_OF,
        lookback=_HAPPY_LOOKBACK,
        config_version="v1",
        code_version="abc1234",
        seed=1,
        provider=_HappyStubPriceProvider(_happy_synthetic_panel()),
        risk_free_rate=0.02,
        objective=Objective.MAX_SHARPE,
        mandates_config_path=mandates_yaml,
    )
    return build_run_record(result, result.execution_id)


def test_happy_path_run_strip_shows_all_eight_pass_chips_and_a_result_digest(
    tmp_path: Path,
) -> None:
    record = _build_happy_run_record(tmp_path)

    # Independently verify, against the real RunRecord (not the rendered
    # HTML), that this scenario genuinely is "happy" before trusting any
    # assertion about how it renders.
    assert record.terminal_status.completed is True
    assert all(stage.status.value == "PASS" for stage in record.stages)
    assert record.identity.analysis_fingerprint is not None
    assert record.identity.result_digest is not None

    html = _render_run_strip(record)

    for stage_name in StageName:
        assert f'title="PASS">{stage_name.value} ✓' in html
    assert "⚠" not in html  # no WARN symbol anywhere
    assert "✗" not in html  # no FAIL symbol anywhere
    assert "·" not in html.split("run-strip__summary")[0]  # no NOT_RUN chip

    assert f"analysis {record.identity.analysis_fingerprint}" in html
    assert f"result {record.identity.result_digest}" in html
    assert f"exec {record.identity.execution_id}" in html

    assert f"as-of {record.inputs.as_of}" in html
    assert record.provenance.semantic is not None
    expected_obs = max(tc.observation_count for tc in record.provenance.semantic.coverage)
    assert f"{expected_obs} obs" in html
    assert record.inputs.holdings is not None
    expected_assets = len(record.inputs.holdings.tickers)
    assert expected_assets == 4
    assert f"{expected_assets} assets" in html

    assert "HALTED AT" not in html
    assert "no analytics produced" not in html


# =============================================================================
# Scenario 2 -- "warn": sample-balanced, CHECK_MANDATE WARN, run completes.
# =============================================================================

_SAMPLE_BALANCED_PORTFOLIO_CSV_PATH = FIXTURES_DIR / "sample-balanced" / "portfolio.csv"
_SAMPLE_BALANCED_AS_OF = date(2022, 12, 30)
_SAMPLE_BALANCED_LOOKBACK = timedelta(days=365 * 3)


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
        objective=Objective.MAX_SHARPE,
    )
    return build_run_record(result, result.execution_id)


def test_warn_path_run_strip_shows_check_mandate_warn_chip_and_a_result_digest() -> None:
    record = _build_sample_balanced_run_record()

    assert record.terminal_status.completed is True
    by_stage = {stage.stage: stage for stage in record.stages}
    assert by_stage[StageName.CHECK_MANDATE].status.value == "WARN"
    assert record.identity.result_digest is not None

    html = _render_run_strip(record)

    assert 'title="WARN">CHECK_MANDATE ⚠' in html
    # Every stage's own chip matches its own real status -- read directly
    # off the record (this fixture's default Objective.MAX_SHARPE also
    # genuinely WARNs OPTIMIZE, a binding-mandate-bound WARN distinct
    # from CHECK_MANDATE's own breach WARN; both are real, not assumed
    # away), never hardcoded as an assumed-PASS.
    _SYMBOL_BY_STATUS = {"PASS": "✓", "WARN": "⚠", "FAIL": "✗", "NOT_RUN": "·"}
    for stage in record.stages:
        symbol = _SYMBOL_BY_STATUS[stage.status.value]
        assert f'title="{stage.status.value}">{stage.stage.value} {symbol}' in html

    assert f"analysis {record.identity.analysis_fingerprint}" in html
    assert f"result {record.identity.result_digest}" in html
    assert f"exec {record.identity.execution_id}" in html
    assert "HALTED AT" not in html


# =============================================================================
# Scenario 3 -- "VALIDATE-halt": sample-broken-data.
# =============================================================================

_SAMPLE_BROKEN_DATA_DIR = FIXTURES_DIR / "sample-broken-data"
_SAMPLE_BROKEN_DATA_AS_OF = date(2022, 8, 12)
_SAMPLE_BROKEN_DATA_LOOKBACK = timedelta(days=221)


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


def test_validate_halt_run_strip_shows_validate_fail_chip_no_digest_and_checks_failed_count() -> (
    None
):
    record = _build_sample_broken_data_run_record()

    assert record.terminal_status.completed is False
    assert record.terminal_status.halted_at is StageName.VALIDATE
    assert record.identity.analysis_fingerprint is not None
    assert record.identity.result_digest is None
    by_stage = {stage.stage: stage for stage in record.stages}
    failed_checks = by_stage[StageName.VALIDATE].key_outputs["failed_checks"]
    assert len(failed_checks) == 3

    html = _render_run_strip(record)

    assert f'title="PASS">{StageName.INGEST.value} ✓' in html
    assert f'title="FAIL">{StageName.VALIDATE.value} ✗' in html
    for stage_name in (
        StageName.TRANSFORM,
        StageName.ANALYZE,
        StageName.CHECK_MANDATE,
        StageName.OPTIMIZE,
        StageName.COMPARE,
        StageName.EXPLAIN,
    ):
        assert f'title="NOT_RUN">{stage_name.value} ·' in html

    assert f"analysis {record.identity.analysis_fingerprint}" in html
    # Never a result_digest placeholder for a halted run.
    assert "· result " not in html
    assert f"exec {record.identity.execution_id}" in html
    assert "HALTED AT VALIDATE" in html
    assert "3 checks failed" in html
    assert "no analytics produced" in html


# =============================================================================
# Scenario 4 -- "INGEST-halt": sample-bad-input.
# =============================================================================

_SAMPLE_BAD_INPUT_PORTFOLIO_CSV_PATH = FIXTURES_DIR / "sample-bad-input" / "portfolio.csv"
_SAMPLE_BAD_INPUT_AS_OF = date(2022, 8, 12)
_SAMPLE_BAD_INPUT_LOOKBACK = timedelta(days=221)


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


def test_ingest_halt_run_strip_shows_no_fingerprint_no_digest_and_no_fabricated_check_count() -> (
    None
):
    record = _build_sample_bad_input_run_record()

    assert record.terminal_status.completed is False
    assert record.terminal_status.halted_at is StageName.INGEST
    assert record.identity.analysis_fingerprint is None
    assert record.identity.result_digest is None
    by_stage = {stage.stage: stage for stage in record.stages}
    assert by_stage[StageName.INGEST].key_outputs == {}

    html = _render_run_strip(record)

    assert f'title="FAIL">{StageName.INGEST.value} ✗' in html
    for stage_name in StageName:
        if stage_name is not StageName.INGEST:
            assert f'title="NOT_RUN">{stage_name.value} ·' in html

    assert "analysis none — ingestion failed before any run context could be built" in html
    assert "· result " not in html
    assert f"exec {record.identity.execution_id}" in html
    assert "HALTED AT INGEST" in html
    # INGEST's own FAIL detail carries no failed_checks -- no fabricated count.
    assert "checks failed" not in html
    assert "no analytics produced" in html


# =============================================================================
# run_result.html includes the partial exactly once, never re-implementing it
# =============================================================================


def test_run_result_html_includes_the_run_strip_partial_exactly_once() -> None:
    source = (TEMPLATES_DIR / "run_result.html").read_text(encoding="utf-8")
    assert source.count('{% include "_run_strip.html" %}') == 1
