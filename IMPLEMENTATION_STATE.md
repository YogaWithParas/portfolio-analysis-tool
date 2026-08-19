# IMPLEMENTATION_STATE.md

**Owner: `implementation-coordinator`.** `ticket-builder` and `ticket-reviewer` must not edit this file.

Operational state only. Product decisions live in `MVP_SPEC.md`, `TECH_SPEC.md`, `BUILD_BACKLOG.md`.

---

## Current

```
ACTIVE_TICKET:              1.2
STATUS:                     BUILDING
BASELINE_COMMIT:            1a6c777f8fe5a219095313d025de92348618b281
REVIEW_CYCLE:               0
LAST_DETERMINISTIC_RESULT:  PASS (ticket 1.1) — `.venv/Scripts/python.exe -m pytest -v` (exit 0, 28 passed; `domain/conventions.py` at 100% line/branch coverage); `.venv/Scripts/python.exe -m ruff check .` ("All checks passed!"); `.venv/Scripts/python.exe -m mypy portfolio_decision_engine` ("Success: no issues found in 25 source files"). All re-run independently by the coordinator.
LAST_REVIEW_RESULT:         PASS (ticket 1.1) — no blocking findings; 3 non-blocking notes (tests/ directory excluded from the bare-252 scan; reviewer couldn't self-execute pytest in its sandbox, relied on coordinator's run + static reading; ASCII approximations of ×/Σ notation in definition strings, cosmetic)
LAST_PASSED_TICKET:         1.1
LAST_COMMIT:                1a6c777f8fe5a219095313d025de92348618b281 — "ticket 1.1: domain/conventions.py -- the register from TECH_SPEC.md §2"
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
| 1.2 | **ACTIVE** | — | — | — | Next ticket: `domain/portfolio.py` — `Weights` as a ticker-labelled structure, never positional. |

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
