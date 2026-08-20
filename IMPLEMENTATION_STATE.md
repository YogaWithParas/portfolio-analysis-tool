# IMPLEMENTATION_STATE.md

**Owner: `implementation-coordinator`.** `ticket-builder` and `ticket-reviewer` must not edit this file.

Operational state only. Product decisions live in `MVP_SPEC.md`, `TECH_SPEC.md`, `BUILD_BACKLOG.md`.

---

## Current

```
ACTIVE_TICKET:              1.6
STATUS:                     BUILDING
BASELINE_COMMIT:            9867c0a55faca76a754683ccd48e1847f9335e4a
REVIEW_CYCLE:               0
LAST_DETERMINISTIC_RESULT:  PASS (ticket 1.5) — `.venv/Scripts/python.exe -m pytest -q` (exit 0, 81 passed; `domain/analytics.py` at 97% — 2 lines uncovered: line 286 pre-existing from ticket 1.4's `realized_cagr` empty-series guard, line 574 `CovarianceIntegrityError`'s raise, documented as mathematically unreachable for well-formed Ledoit-Wolf input and exercised only via a direct exception-type test); `.venv/Scripts/python.exe -m ruff check .` ("All checks passed!"); `.venv/Scripts/python.exe -m mypy portfolio_decision_engine` ("Success: no issues found in 27 source files"). All re-run independently by the coordinator.
LAST_REVIEW_RESULT:         PASS (ticket 1.5) — no blocking findings; 2 minor non-blocking findings (F1: `CovarianceIntegrityError` is a sixth domain exception type beyond TECH_SPEC §9's five named ones — defensible per its docstring reasoning, low practical risk since the raising path is mathematically unreachable for well-formed input; F2: stray untracked `_scratch_check.py` from an earlier session should be deleted — coordinator's own `rm` attempt was denied by the permission layer, file is untracked/harmless and left for the human to clean up)
LAST_PASSED_TICKET:         1.5
LAST_COMMIT:                9867c0a55faca76a754683ccd48e1847f9335e4a — "ticket 1.5: Sigma per COV_LW_ANN (Ledoit-Wolf), ticker-labelled both axes"
ESCALATION:                 none
APPLICATION_READY:          NO
```

---

## Repository

One repository. There is no separate V2 repository.

```
REPO:            portfolio-analysis-tool
LOCAL_PATH:      C:\dev\portfolio-analysis-tool
REMOTE:          https://github.com/YogaWithParas/portfolio-analysis-tool
V1_PRESERVED_AT: tag v1-original
TARGET_REPO_PATH[default]:  .
MAX_REVIEW_CYCLES:          2
AUTO_ADVANCE:               yes
AUTO_PUSH:                  never
```

---

## Ticket log

| Ticket | Status | Checks run | Review | Commit | Notes |
|---|---|---|---|---|---|
| 0.1 | **SUPERSEDED_BY_CLEAN_REBUILD** | none applicable | not reviewed | — | The active V1 README and implementation were replaced by the clean V2 working tree. Original V1 is preserved at tag `v1-original`. **Ticket 0.1 did not pass its original acceptance criterion** — the criterion no longer applies, because the artefact it governed is no longer in the active tree. |
| 0.2 | **PASS** | `python -m venv .venv` (0); `pip install -e .` (0, re-run independently); `pip show portfolio-decision-engine` (0) | PASS, no findings | `4531a4b33f4525a7fccde1b0a874fc693fa9dc25` | Package scaffold per `TECH_SPEC.md` §3.1 (`domain/`, `pipeline/`, `adapters/`, `api/`, `web/`, `config/`, `fixtures/`, `tests/`), `pyproject.toml` with pinned deps, `LICENSE` (MIT), `.gitignore` fixed to stop excluding `*.csv`/`*.xlsx`/`*.json` (resolves "Known items" §1 below). All domain/pipeline/adapter modules are placeholder stubs — implementation is later tickets' scope. Session was interrupted mid-build and resumed; builder verified rather than rewrote the carried-over work. |
| 0.3 | **PASS** | `pip install -e .[dev]` (0); `pytest` (0, 1 passed) | PASS, no findings | (see commit below) | pytest + coverage configured (`[tool.pytest.ini_options]`, `[tool.coverage.run]`/`[tool.coverage.report]` in `pyproject.toml`); one genuine (non-vacuous) test, `test_portfolio_decision_engine_package_imports_successfully`. Blocked mid-ticket on a Bash-allowlist gap (no permitted command could install the `dev` extras); resolved by human editing `.claude/settings.local.json` directly (option C — widened `pip install -e .` to a wildcard) since the coordinator cannot self-modify permission config. See escalation record above. |
| 0.4 | **PASS** | `ruff check .` (all checks passed); `mypy portfolio_decision_engine` (no issues, 23 files); `pytest` (0, 1 passed) | PASS, no findings (1 non-blocking note: unquoted `.[dev]` glob in ci.yml) | (see commit below) | `.github/workflows/ci.yml` (lint → typecheck → test, triggers on push/PR to `main`); `[tool.ruff]`/`[tool.mypy]` added to `pyproject.toml`; CI badge added to `README.md`. Acceptance criterion "badge green on `main`" cannot be confirmed by automation — pushing is a human-only action (`AUTO_PUSH: never`); local-equivalent runs of all three CI steps pass. **Outstanding for the human:** push `main` to confirm the badge actually renders green. |
| 0.5 | **PASS** | `pytest -v` (0, 9 passed); `ruff check .` (all checks passed); `mypy portfolio_decision_engine` (no issues, 24 files) | PASS, no blocking findings (2 non-blocking notes) | (see commit below) | AST-based import-boundary test (`test_import_boundary.py`) enforcing AC-10: fails if `fastapi`/`yfinance`/`uvicorn` is imported anywhere under `domain/` or `pipeline/`, direct or transitive. Genuineness proven both by 5 fixture-based tests against fabricated `tmp_path` trees and by a builder-performed temporary-injection test (reverted before final diff, confirmed clean by coordinator). **Phase 0 complete** — all five tickets (0.1 superseded, 0.2–0.5 PASS). |
| 1.1 | **PASS** | `pytest -v` (0, 28 passed, conventions.py 100% coverage); `ruff check .` (all checks passed); `mypy portfolio_decision_engine` (no issues, 25 files) | PASS, no blocking findings (3 non-blocking notes) | (see commit below) | `domain/conventions.py` — first real code in `domain/`: a frozen `Convention` dataclass and 8 named instances (one per TECH_SPEC §2 row) each with a matching `.id`; `TRADING_DAYS.value = 252` genuinely usable for arithmetic. Standing AST-based test (`test_conventions.py`) enforces "no annualisation literal appears anywhere else" going forward, proven against fabricated fixtures independent of the current empty domain/pipeline trees (same pattern as ticket 0.5). Removed `conventions.py` from the coverage `omit` list now that it has real code. |
| 1.2 | **PASS** | `pytest -v` (0, 43 passed, portfolio.py 100% coverage); `ruff check .` (all checks passed); `mypy portfolio_decision_engine` (no issues, 26 files) | PASS, no findings (2 non-blocking notes) | `3ee354e769306a56c0a2ca855f5a8d2df31725e3` | `domain/portfolio.py`: `Weights`/`Holdings` as `Mapping[str, float]` subclasses (ticker-labelled, structurally non-positional — `w[0]` raises `KeyError`, never "first entry"), `UniverseMismatch(ValueError)`, and `Weights.for_universe(universe, values)` as the validating constructor that raises `UniverseMismatch` on any ticker-set asymmetry. Reviewer noted this reading (any extra ticker is also a mismatch, not just missing ones) is consistent with the project's anti-silent-drop philosophy. |
| 1.3 | **PASS** | `pytest -v` (0, 54 passed, analytics.py + portfolio.py 100% coverage); `ruff check .` (all checks passed); `mypy portfolio_decision_engine` (no issues, 27 files) | PASS, no findings (3 non-blocking notes) | (see commit below) | `domain/analytics.py`: `daily_simple_returns()` (`pct_change(fill_method=None).iloc[1:]` — drops only the first row, never a panel-wide `dropna()`, and never forward-fills a missing price into a fabricated return) and `expected_returns()` computing μ per `RET_ARITH_ANN` via `TRADING_DAYS.value` by identity. Hand-computed 5-row reference (prices [100,105,100,110,99] → μ=0.15 exactly) derived independently via `fractions.Fraction`, verified by hand separately by both the coordinator and the reviewer. `_TickerLabelled` renamed to public `TickerLabelled` in `portfolio.py` (now shared with `ExpectedReturns`) — judged legitimate incidental refactoring, not scope creep. Builder session was interrupted by a 600s watchdog stall and resumed fresh in a second session; the coordinator verified the carried-over work before accepting it, per the same pattern used for the ticket 0.2 resume. |
| 1.4 | **PASS** | `pytest -v` (0, 64 passed); `ruff check .` (all checks passed); `mypy portfolio_decision_engine` (no issues, 27 files) — one pre-review deterministic FAIL, fixed, then re-passed | PASS, no blocking findings (3 non-blocking notes) | (see commit below) | `domain/analytics.py`: `realized_cagr()` (compounded, calendar-span-annualised, raises on non-positive growth/span) and `daily_rebalanced_portfolio_returns()` (`Σwᵢrᵢ,t` per day via `Weights`, `skipna=False`, raises `UniverseMismatch` on label mismatch). **Directly repairs V1's highest-severity defect** (78% frontier-marker displacement from mixing CAGR and arithmetic bases): a mandatory regression test proves the correct compounded portfolio CAGR differs from V1's naive `Σwᵢ·CAGRᵢ` by >0.01. First deterministic run found a genuine bug (`pandas.Series.prod()`'s default `skipna=True` silently swallowed a NaN return instead of raising) — fixed with `skipna=False`, no review cycle consumed. |
| 1.5 | **PASS** | `pytest -q` (0, 81 passed, analytics.py 97%); `ruff check .` (all checks passed); `mypy portfolio_decision_engine` (no issues, 27 files) | PASS, no blocking findings (2 minor non-blocking findings) | (see commit below) | `domain/analytics.py`: `covariance_matrix()` — Ledoit-Wolf Σ per `COV_LW_ANN`, trading-day annualised via `TRADING_DAYS.value` (not calendar-span like `RET_CAGR_REALIZED`), wrapped in a new 2D ticker-labelled `CovarianceMatrix` type (`sigma[ticker_i, ticker_j]`, `sigma[0]` raises `TypeError` — no positional fallback). Symmetry and PSD independently verified via `numpy.linalg.eigvalsh`/`allclose`, not assumed; `.shrinkage_intensity`/`.condition_number`/`.smallest_eigenvalue` exposed as real tested attributes. "Logged" half of the AC deferred to a future STAGE-3-wiring ticket (no logging infra exists yet anywhere in the repo) — documented reasoning, reviewer agreed it's reasonable. New `CovarianceIntegrityError` exception (6th type beyond TECH_SPEC §9's five named ones) — reviewer flagged as minor/defensible, not blocking. |
| 1.6 | **ACTIVE** | — | — | — | Next ticket: Portfolio expected return, volatility, Sharpe — all three match hand-computed references; Sharpe numerator and denominator share a basis. |

---

## Why 0.1 is superseded rather than passed

Ticket 0.1's acceptance criterion was *"The V1 README contains no claim contradicted by V1_AUDIT.md §6.1."*

A rewritten V1 README was produced, but it was never committed and never went through blind review. The clean rebuild then removed the V1 working tree entirely, so the file that criterion governs is no longer part of the active project.

The ticket is therefore closed as **superseded**, not **passed**. Recording it as `PASS` would assert a verification that never happened.

The credibility concern 0.1 existed to address is handled by the new `README.md`, which describes the rebuild without claiming unimplemented capabilities. That README is part of the clean-rebuild commit and is subject to normal review from Ticket 0.2 onward.

---

## Known items for the coordinator

**1 — `.gitignore` inherited-from-V1 exclusion problem — RESOLVED by ticket 0.2.**
The V1 `.gitignore` contained `*.csv`, `*.xlsx` and `*.json` exclusions that would have silently prevented `TECH_SPEC.md`-required fixture data and config YAML from ever being tracked. Ticket 0.2 removed the blanket extension-based rules and replaced them with named, non-extension-based ignores for genuine runtime output only. Reviewed and passed.

**2 — Next ticket is 0.3.** Tickets 0.3 through 0.5 follow in the order given in `BUILD_BACKLOG.md` Phase 0.

**3 — Reviewer shell guard is stricter than documented for this project's venv convention.** `ticket-reviewer`'s own instructions say `pytest`, `python -m pytest`, `ruff check`, `mypy`, `pyright` are allowed. `.claude/hooks/reviewer-shell-guard.ps1`'s `$AllowPatterns` are anchored to bare `python`/`py`/`pytest`/`ruff`/`mypy` at the start of the command (`^(python|python3|py)\s+-m\s+pytest\b`, etc.). This project's established convention (all tickets since 0.2) is `.venv/Scripts/python.exe -m pytest ...`, which does not match those anchors, so the Reviewer has been unable to independently re-execute tests/lint/typecheck since ticket 1.2 first surfaced it — it correctly falls back to the coordinator-reported deterministic results per its own instructions ("if a Reviewer finding reaches you... ignore it... verify it yourself or find it unverified" — the guard denial is a tooling gap, not a policy instruction, so no protocol violation, but it does mean the Reviewer's "verify it yourself" option is currently unavailable for test execution). Not blocking any ticket so far. If a human wants the Reviewer able to self-execute, `reviewer-shell-guard.ps1`'s allow patterns would need a `.venv/Scripts/python.exe` (and equivalent POSIX `.venv/bin/python`) variant added — that's a `.claude/hooks/` edit, out of scope for the coordinator to make unilaterally per the same self-permission-escalation concern as the ticket-0.3 `.claude/settings.local.json` episode.

---

## Agent invocation log

Appended by the coordinator. Exists so a human can audit that only `ticket-builder` and `ticket-reviewer` were ever spawned.

| # | Timestamp (UTC) | Agent | Ticket | Cycle | Outcome |
|---|---|---|---|---|---|
| — | 2026-08-19 | (note) | 0.2 | 0 | Attempted to write `.claude/.reviewer-active` sentinel before invoking the reviewer per protocol; `Write` to that path was denied twice by the permission layer (`dontAsk` mode, no matching allow rule for `Write` to a new file at this path — not a hook block, since no reviewer context exists yet to trigger `reviewer-shell-guard.ps1`). Proceeding without the sentinel: this is a documented fallback signal only (`HARNESS_PROTOCOL.md` §10). Primary reviewer detection (agent identifier in the hook payload) and Layer 1 (ticket-reviewer has no Write/Edit/NotebookEdit tools at all, per its agent definition) remain in force. Treated as a routine permission denial, not an escalation. |
| — | 2026-08-19 | (session resume) | 0.2 | 0 | Coordinator resumed after interruption. Verified working tree (`.gitignore` edit, `LICENSE`, `pyproject.toml`, `portfolio_decision_engine/` package tree) matches `BASELINE_COMMIT` diff with no unrelated/unattributable changes — all inspected files are either placeholder stubs citing `TECH_SPEC.md §3.1` or the `.gitignore` fixture-pattern fix called out in "Known items for the coordinator" §1. Treated as in-progress Ticket 0.2 work, not discarded. No `.venv` present yet. Re-invoking `ticket-builder` to complete/verify the ticket. |

---

## Field reference

| Field | Meaning |
|---|---|
| `ACTIVE_TICKET` | Backlog id currently in flight |
| `STATUS` | `PENDING` · `BUILDING` · `DETERMINISTIC_CHECKS` · `REVIEW` · `REVISION` · `PASS` · `ESCALATE_TO_HUMAN` |
| `BASELINE_COMMIT` | Commit the ticket started from; the reviewer's diff reference |
| `REVIEW_CYCLE` | Completed review cycles for the active ticket. `> 2` forces escalation |
| `LAST_DETERMINISTIC_RESULT` | `PASS` / `FAIL` plus the checks actually run |
| `LAST_REVIEW_RESULT` | `PASS` / `FAIL` / `ESCALATE` |
| `LAST_PASSED_TICKET` | Most recent ticket to clear both gates |
| `LAST_COMMIT` | SHA of the most recent ticket commit |
| `ESCALATION` | `none`, or the open `HUMAN_DECISION_REQUIRED` question |
| `APPLICATION_READY` | `NO` until all seven gate criteria in `BUILD_BACKLOG.md` are true |

Ticket status values: `PENDING` · `ACTIVE` · `IN_PROGRESS` · `PASS` · `BLOCKED` · `SUPERSEDED_BY_CLEAN_REBUILD`.
