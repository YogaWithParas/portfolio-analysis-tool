# BUILD_BACKLOG.md — Portfolio Decision Engine

**Version:** 1.1 · **Date:** 2026-08-18 · **Status:** Ready to start, consistency pass applied
**Companions:** `MVP_SPEC.md` (what and why) · `TECH_SPEC.md` (how)

---

## How to read this

- Items are ordered by **dependency, then by risk**. The riskiest correctness work comes early, while there is time to be wrong about it.
- **Effort** is relative: `XS` ≈ under an hour · `S` ≈ 1–3h · `M` ≈ half a day · `L` ≈ a full day. Absolute times are an ASSUMPTION and should be recalibrated after Phase 1.
- **Scope levels:** **MVP A** = Application Ready (Phases 0–6) · **A+** = Efficient Frontier (Phase 7) · **MVP B** = Phase 8. Defined in `MVP_SPEC.md` §2.
- **🚪 APPLICATION READY GATE** sits after Phase 6. Everything above it is required before applying; everything below it happens with applications already in flight.
- Every item has an acceptance criterion. An item without a passing acceptance criterion is not done.
- ⚠️ marks items that directly repair a defect verified in `V1_AUDIT.md`.

**One standing rule for the whole backlog:** *write the test before or alongside the thing it tests.* The test suite is a deliverable — reviewers read test names. V1 had zero tests while claiming four kinds.

---

# PHASE 0 — Repository and honesty · *MVP A*
*Nothing here depends on any decision still open. Do it first.*

| ID | Item | Effort | Acceptance criterion |
|---|---|---|---|
| **0.1** | ⚠️ **Neutralise the V1 README.** Strip the proficiency table, all "Expert / enterprise-ready / production-grade" language, and all 22 false claims. Replace with a plain description, a stated limitations section, and a line pointing at V2. | S | The V1 README contains no claim contradicted by `V1_AUDIT.md` §6.1 |
| **0.2** | New repository scaffold: package layout per `TECH_SPEC.md` §3.1, `pyproject.toml`, pinned dependencies, `.gitignore`, **LICENSE file** (V1 had a badge and no file) | S | `pip install -e .` succeeds; layout matches the spec |
| **0.3** | pytest + coverage configured; one trivial passing test | XS | `pytest` runs clean |
| **0.4** | GitHub Actions: lint → typecheck → test. Badge in README | S | Badge green on `main` |
| **0.5** | ⚠️ **Import-boundary test** — `domain/` and `pipeline/` import no web framework and no market-data library (AC-10) | S | Test fails if `fastapi` or `yfinance` is imported from either package |

> **0.1 is the single highest-return hour in this backlog.** `V1_AUDIT.md` found the V1 README to be the highest-severity item in that repository. Until it is fixed, the public link is actively costing credibility every day.

---

# PHASE 1 — Conventions and the financial core · *MVP A*
*The riskiest correctness work. Do it while you have room to be wrong.*

| ID | Item | Effort | Acceptance criterion |
|---|---|---|---|
| **1.1** | ⚠️ `domain/conventions.py` — the register from `TECH_SPEC.md` §2 as named, referenceable objects | S | Every convention has an id; no annualisation literal appears anywhere else |
| **1.2** | `domain/portfolio.py` — `Weights` as a **ticker-labelled** structure. Never positional | S | Constructing from mismatched labels raises `UniverseMismatch` |
| **1.3** | ⚠️ Returns and μ per `RET_ARITH_ANN` | S | Matches a hand-computed 5-row example to 1e-10 |
| **1.4** | ⚠️ `RET_CAGR_REALIZED` — compounded, daily-rebalanced, calendar-span annualised, **explicitly labelled backward-looking** | S | Matches a hand-computed example; a test asserts it is *not* equal to `Σ wᵢ·CAGRᵢ` — V1's error, pinned as a regression |
| **1.5** | Σ per `COV_LW_ANN` (Ledoit-Wolf), ticker-labelled on both axes, with PSD and condition-number checks | M | Symmetric, PSD; shrinkage intensity exposed and logged |
| **1.6** | Portfolio expected return, volatility, Sharpe | S | All three match hand-computed references; Sharpe numerator and denominator share a basis |
| **1.7** | ⚠️ **Risk contribution** — marginal and component | M | Component contributions **sum to total volatility** within 1e-9 (AC-5) |
| **1.8** | Concentration — HHI and effective N | XS | Matches a hand-computed example; equal-weight N assets → effective N = N |
| **1.9** | ⚠️ **Financial test suite**, test names written as sentences | M | ≥ 8 assertions against hand-computed references; all green (AC-4) |

> **Do not proceed past Phase 1 until 1.9 is green.** Everything downstream inherits these numbers. V1's defining defect was an elaborate interface built on top of arithmetic that was never checked.

---

# PHASE 2 — Data layer and the invariant · *MVP A*

| ID | Item | Effort | Acceptance criterion |
|---|---|---|---|
| **2.1** | `PriceProvider` port declared in `domain/` | XS | Domain declares it; domain does not implement it |
| **2.2** | `FixtureProvider` + **frozen price panels committed to the repo** | M | Full suite runs with no network access |
| **2.3** | `YFinanceProvider` — adjusted prices, provenance captured, no silent behaviour | M | Returns a panel plus a populated `DataProvenance` |
| **2.4** | ⚠️ On-disk cache **with as-of stamping and age reporting** | S | A cache older than `cache_max_age` produces a `WARN`, never silent reuse |
| **2.5** | ⚠️ **Data-quality check registry** — every check from `TECH_SPEC.md` §4 STAGE 2, each returning id, status, measured value, threshold, affected tickers | L | Each check has its own test with a fixture that trips it |
| **2.6** | ⚠️🔴 **THE INVARIANT: no asset is ever silently dropped, substituted or reweighted** | M | Parametrised test across every malformed-input and degraded-data class; a missing observation produces `WARN` or `FAIL` naming the asset — **never** a quietly shrunken universe (AC-2) |
| **2.7** | ⚠️ **`HistoryCoverageReport`** — per ticker: first/last observation, inception-vs-lookback flag, observation count, coverage ratio | S | Reported for every ticker on every run, including passing ones |
| **2.8** | ⚠️ **Coverage-threshold decision logic** — `PASS`/`WARN`/`FAIL` decided by `fail_coverage_ratio`, `warn_coverage_ratio` and `min_observations_per_asset`, **not by inception date alone** | M | A young security with dense adequate history `PASS`es or `WARN`s; one below threshold `FAIL`s; neither is ever dropped (AC-11) |
| **2.9** | Date alignment producing an explicit common window, with coverage reported per ticker | S | Alignment never removes an asset; short common windows `FAIL` or `WARN` per threshold |

> **2.6 is the most important item in this backlog.** V1 returned `dropna(axis=1)`, deleting a 20%-weight asset from a single missing observation and silently renormalising the rest while labelling the output "Your Current Portfolio." This test is the proof that class of failure is now impossible.
>
> **2.8 corrects an earlier over-strict rule.** Inception inside the lookback is *information*, not a verdict. Age is not a defect; sparse history is.

---

# PHASE 3 — Mandate and optimizer · *MVP A*

| ID | Item | Effort | Acceptance criterion |
|---|---|---|---|
| **3.1** | ⚠️ `MandateRule` / `MandateSpec` — **one object, two consumers** (`TECH_SPEC.md` §3.3). Grammar: `position_upper_bound`, `position_lower_bound`, per-ticker or wildcard scope | M | A single rule definition produces both a compliance evaluation and an optimizer constraint |
| **3.2** | `config/mandates.yaml` + loader; rule-digest derivation | S | `balanced-mandate-v1` loads; unknown ids `FAIL` at INGEST; the digest is stable |
| **3.3** | Compliance evaluator — per-rule measured value, limit, PASS/BREACH | S | Rules evaluate correctly against hand-checked weights |
| **3.4** | SLSQP optimizer: max-Sharpe and min-volatility, long-only, fully invested | M | Small analytic case agrees with a closed-form minimum-variance solution |
| **3.5** | ⚠️ **Position constraints** built from the same rule objects | S | Bounds derive from `MandateSpec`; no separate constraint definition exists |
| **3.6** | ⚠️ **Post-solve constraint verification** | S | A solution violating its own constraints raises rather than returning (AC-6) |
| **3.7a** | ⚠️ **Deterministic contradiction detection** over the supported grammar: inverted bounds · Σ(lower bounds) > 1 · Σ(upper bounds) < 1. **Names the contradicting rules.** Runs in `CHECK_MANDATE`, before any solve | M | Each of the three classes is detected and the specific rule ids are named (AC-8) |
| **3.7b** | ⚠️ **General infeasibility reporting** — where the solver reports infeasible and no deterministic contradiction was found, emit `MANDATE INFEASIBLE / NO COMPLIANT PORTFOLIO FOUND` and **list the active rules**. **Do not claim a minimal conflicting subset** | S | The message lists every active rule; nothing in code, copy or docs promises a minimal set |
| **3.7c** | ⚠️🔴 **No silent relaxation** — no code path weakens, discards or reinterprets a mandate rule to obtain a solution | S | Dedicated test: an infeasible mandate never returns a portfolio |
| **3.8** | Optimizer test suite | M | Convergence, boundary behaviour, all three contradiction classes, general infeasibility, post-solve verification |

---

# PHASE 4 — Pipeline, identity, comparison, explanation · *MVP A*

| ID | Item | Effort | Acceptance criterion |
|---|---|---|---|
| **4.1** | `StageResult`, `RunContext`, status vocabulary `PASS`/`WARN`/`FAIL`/`NOT_RUN` | S | `NOT_RUN` is a distinct value, not a flavour of `FAIL` |
| **4.2** | ⚠️ **Sequential runner with short-circuit on `FAIL`.** No workflow infrastructure | M | On `FAIL`, downstream stages report `NOT_RUN`; the run terminates cleanly (AC-1) |
| **4.3** | The eight stages implemented against the `TECH_SPEC.md` §4 contracts | L | Each stage's failure conditions are individually tested |
| **4.4a** | ⚠️ **`analysis_fingerprint`** — deterministic hash of semantic inputs only (portfolio, mandate id + rule digest, as-of, lookback, config version, code version, seed) | S | Identical semantic inputs → identical fingerprint; changing any one input changes it |
| **4.4b** | ⚠️ **`execution_id`** — unique per execution (ULID) | XS | Two executions of the same analysis have different execution ids |
| **4.4c** | ⚠️ **`CanonicalAnalyticalResult` + `result_digest`** — deterministic hash of analytical outputs, **excluding all operational metadata** (timestamps, retrieval time, cache age, durations, execution id, host/process) per `TECH_SPEC.md` §6.2 | M | A test enumerates the canonical structure and asserts no operational field is present |
| **4.5** | ⚠️ **`RunRecord`** per `TECH_SPEC.md` §6.5, with deterministic and operational material **explicitly separated** in the document structure | M | Contains identity, provenance (semantic + operational, labelled), conventions, all eight stage outcomes, results. A halted run carries no `result_digest` |
| **4.6** | ⚠️ **Golden determinism test** | S | Same semantic input → same `analysis_fingerprint`, same `result_digest`, same canonical analytical result; **`execution_id`s differ**; full run records are *not* asserted byte-identical (AC-3) |
| **4.7** | ⚠️ **Structured logging.** Zero `print()` statements | S | Every record carries `execution_id`, `analysis_fingerprint` and `stage`; a grep for `print(` in `domain/`, `pipeline/`, `adapters/` returns nothing |
| **4.8** | ⚠️ Typed exceptions; no bare `except Exception` in domain or pipeline | S | Lint rule or test enforces it |
| **4.9** | ⚠️ **Comparison** — weight diff, trade list, one-way turnover, before/after analytics, proposed compliance | M | Turnover matches a worked example; convention-identity assertion in place (AC-7) |
| **4.10** | ⚠️ **Deterministic explanation engine** — rule-ordered templates, each statement tagged with its template id and substituted values | L | Same run → identical statements, byte for byte |
| **4.11** | Assumptions and limitations assembled **from config**, so they cannot drift from the code | S | Every disclosed value is read from the same file the code reads |

---

# PHASE 5 — Demonstration fixtures · *MVP A*

| ID | Item | Effort | Acceptance criterion |
|---|---|---|---|
| **5.1** | ⚠️ **`sample-balanced`** (happy path) — valid nine-asset portfolio that **breaches its mandate** | S | All eight stages run; `CHECK MANDATE` returns `WARN` with named breaches; the run completes |
| **5.2** | ⚠️🔴 **`sample-broken-data`** (**primary** failure path) — **syntactically valid at `INGEST`**. Contains **no** duplicate tickers, **no** malformed weights, and a plausible weight total. Trips **market/data** checks only: one unresolvable ticker · one with insufficient usable history under the coverage/observation thresholds · one with a gap condition beyond the FAIL threshold | M | `INGEST` `PASS` → `VALIDATE` `FAIL` → six stages `NOT_RUN`; **no analytics produced**; ≥ 2 distinct check classes reported with measured values and thresholds |
| **5.3** | **`sample-bad-input`** (secondary failure path) — duplicate tickers and a weight total outside the acceptable range | S | `INGEST` `FAIL` → seven stages `NOT_RUN` |
| **5.4** | End-to-end tests for all three paths | S | Each asserts terminal status and stage statuses; both failure paths assert the **absence** of analytics |

> **The primary interview demonstration is `sample-broken-data`: *valid request + untrustworthy data → system refuses to calculate.*** That is the harder and more interesting judgment, and it maps to the highest-recurrence market problem. `sample-bad-input` is a useful second click showing that input validation and data validation are distinct concerns handled at distinct stages — but it is not the headline.
>
> All three fixtures are permanent product features reachable in one click, not test artefacts.

---

# PHASE 6 — Web layer, deployment, documentation · *MVP A*
*Ruthlessly minimal. `FEATURE_ROI_MATRIX.md` scored frontend as the worst signal-to-effort item in the matrix. V1 spent 1,153 lines of dashboard on top of incorrect arithmetic — invert that ratio.*

| ID | Item | Effort | Acceptance criterion |
|---|---|---|---|
| **6.1** | FastAPI app; Pydantic schemas at the boundary | M | Malformed payloads rejected by schema, not by the domain |
| **6.2** | `GET /` — start a run | S | Fixture selection (all three), upload, mandate selection |
| **6.3** | `POST /runs` — execute and render; `GET /runs/{execution_id}` | S | Calls the same `PipelineRunner` the JSON API will call |
| **6.4** | ⚠️ **The run strip** — one Jinja partial, eight stage chips, showing `analysis_fingerprint`, `result_digest` (when present) and `execution_id` | S | Renders correctly for happy, warn, `VALIDATE`-halt and `INGEST`-halt paths |
| **6.5** | Data & provenance ribbon, including **per-ticker available history** | S | Source, adjustment convention, as-of, obs count, window, coverage, check summary |
| **6.6** | Result view — explanation **placed high**, comparison, risk contribution vs weight, trade list, turnover, compliance table | L | Every number carries its convention label (AC-9) |
| **6.7** | ⚠️ **Failure view** — failing stage expanded, each failed check with measured value and threshold, no analytics anywhere | M | Renders both `sample-broken-data` and `sample-bad-input` correctly |
| **6.8** | Run record view + JSON download, with deterministic and operational sections visibly separated | S | Downloadable, valid JSON |
| **6.9** | Methodology page — seeded from V1's `EFFICIENT_FRONTIER_EXPLAINED.md`, corrected; includes the identity model (§6) and the coverage-threshold policy | M | No claim contradicted by the implementation |
| **6.10** | ⚠️ **About / V1 → V2** page, sourced from `V1_AUDIT.md` | S | Names specific defects with measured magnitudes |
| **6.11** | CSS, ~200 lines. **No emoji, no animation, no Bootstrap** | M | Register is professional, not consumer |
| **6.12** | Dockerfile; `debug=False`; **no import-time network I/O**; `/health` | M | Container starts clean; no fetch on import |
| **6.13** | Deploy to free-tier PaaS | M | Live URL runs the happy path end to end |
| **6.14** | ⚠️ **Honest README** with stated limitations, screenshots, CI badge, live link | M | No claim contradicted by the code; **no promise of a minimal conflicting-rule set**; no claim of byte-identical run records |

---

# 🚪 APPLICATION READY GATE

**Do not pass without all seven. Do not wait past all seven.**

| # | Criterion | Backlog items |
|---|---|---|
| 1 | Live URL runs the happy path end to end, no manual steps | 5.1, 6.13 |
| 2 | ⚠️ `sample-broken-data` halts at **`VALIDATE`** (having passed `INGEST`), produces no analytics, and names each failed check with measured value and threshold | 5.2, 6.7 |
| 3 | The written explanation states a true, specific finding in plain English | 4.10 |
| 4 | CI green, with ≥ 1 financial assertion against a hand-computed reference **and** the golden determinism test | 0.4, 1.9, 4.6 |
| 5 | ⚠️ Run record viewable and downloadable; two executions of the same semantic input give an identical `analysis_fingerprint` and an identical `result_digest` | 4.4a, 4.4c, 4.5, 4.6, 6.8 |
| 6 | ⚠️ **README claims nothing untrue and has a stated limitations section** | 6.14 |
| 7 | Mandate compliance table renders for both current and proposed | 3.3, 6.6 |

**The Efficient Frontier is deliberately not on this list** — it is scope level A+ (Phase 7).

> Criterion 6 is not a formality. Shipping V2 with an overclaiming README would reproduce the exact failure the project exists to demonstrate learning from. **Until criterion 6 is true, applying is net-negative.**

### ▶ START APPLYING HERE. Everything below happens with applications in flight.

---

# PHASE 7 — Efficient Frontier · *A+ secondary visualization*
*Begins immediately after applications start. In product scope; must not delay the gate.*

| ID | Item | Effort | Acceptance criterion |
|---|---|---|---|
| **7.1** | ⚠️ **Frontier generation by repeated constrained numerical optimization** (`TECH_SPEC.md` §5.1) | M | Every point is an SLSQP solve; **no random sampling anywhere**; variance increases monotonically with target return within tolerance |
| **7.2** | Non-converged grid points **counted and reported**, never silently smoothed | S | The count appears in `SolveDiagnostics` and the run record |
| **7.3** | Second curve — same solver, mandate rules removed | S | ⚠️ **Tolerance-aware comparison over the shared feasible risk range:** sampled at K points with interpolation, `r_mandate(σ) ≤ r_no_mandate(σ) + tol` for all sampled σ ∈ `common_range`. **Not** a literal claim that one curve lies inside the other at every point |
| **7.4** | ⚠️ Plot current and proposed portfolios, **same μ and Σ objects as both curves** | S | Convention-identity assertion covers all four plotted elements (AC-7) |
| **7.5** | ⚠️ **Honest curve labels** — "No mandate constraints (long-only, fully invested)", never "unconstrained" | XS | Label reviewed against `V1_AUDIT.md` §5.8 |
| **7.6** | Plotly.js render from an embedded JSON blob. **Hover only. No click-to-explore.** | M | No callbacks, no client state; **fall back to a static SVG if this exceeds ~3 hours** |
| **7.7** | ⚠️ **The mandate-cost statement, range-bounded.** Computed only for σ inside `common_range`; linear interpolation between adjacent converged points; **no extrapolation**. Three deterministic variants: in-range · out-of-range (states the limitation, optionally reports at the nearest comparable σ **explicitly labelled**) · no-overlap (omits the figure) | M | All three variants render correctly and each names the σ at which the figure was computed (AC-12) |

> **7.7 is probably the highest-value item in this phase.** The chart makes the idea visible; the sentence makes it quotable in an interview. Declining to extrapolate — and saying so — is itself part of the signal.
>
> **Standing instruction:** if Phase 7 is not ready when the gate is met, ship without it. If 7.3 turns out to be non-marginal, ship 7.1 + 7.4 + 7.5 (one curve, both markers) and move on.

---

# PHASE 8 — MVP B capabilities
*Transaction costs · turnover-aware objective · historical stress · full JSON API.*

| ID | Item | Effort | Acceptance criterion |
|---|---|---|---|
| **8.1** | ⚠️ **Transaction-cost model**, parameters in `config/costs.yaml`, **stated as an assumption on screen** | M | Cost in bps appears in the comparison; the model is disclosed |
| **8.2** | ⚠️ **Turnover-aware objective** — the penalty term (same term as 8.1) | M | A high λ demonstrably reduces recommended turnover |
| **8.3** | ⚠️ **One historical stress scenario** — **default: the 2022 rate shock** | M | Current and proposed replayed through the window on the **same** basis |
| **8.4** | Comparable base-vs-stress output | S | Both portfolios, both states, one convention |
| **8.5** | `POST /api/v1/runs` and `GET /api/v1/runs/{execution_id}` — JSON in, JSON out, calling the same runner | M | A thin wrapper; no domain logic in the route |
| **8.6** | `/docs` OpenAPI page | XS | Renders from the Pydantic schemas |

> ⚠️ **Scenario-window constraint (real, from `FEATURE_ROI_MATRIX.md`).** A 5-year lookback from August 2026 spans ~Aug 2021 → Aug 2026. It **includes the 2022 rate shock**; it **excludes COVID and the GFC entirely**. Use 2022: in-window, recent, unusually informative for anything holding bonds, and most candidate projects reach reflexively for COVID.
>
> Extending the lookback to ≥ 7 years to capture COVID will surface securities whose inception falls inside the window. Under item 2.8 that is **not** an automatic failure — it is reported, and the outcome follows the coverage and observation thresholds. That makes it a free, authentic exercise of the coverage logic rather than an obstacle.

---

# DEFERRED — MVP C, not scheduled

Group / asset-class constraints · hard turnover constraint · hypothetical shock scenarios · maximum drawdown · VaR/CVaR (only with method, horizon and confidence stated on the same line as the number) · additional stress windows · `cvxpy` migration · minimal-infeasible-subset extraction (**not promised anywhere until implemented**).

# WILL NOT BUILD

Performance attribution · correlation heatmap · Monte Carlo portfolio sampling · LLM-generated explanations · click-to-explore · production-monitoring dashboard · data-quality dashboard page · scenario-builder UI · Airflow / Kafka / Celery / queues · React or any SPA before Application Ready · real-time data · user accounts · database · multi-tenancy.

---

# Critical path

```
0.1 ──────────────────────────────────────────────────► (independent, do today)

0.2 → 0.3 → 1.1 → 1.3 → 1.5 → 1.6 → 1.7 → 1.9
                                              ↓
      2.1 → 2.2 → 2.5 → 2.6 → 2.8 → 2.9 ──────┤
                                              ↓
                 3.1 → 3.4 → 3.5 → 3.6 → 3.7a/b/c
                                              ↓
       4.1 → 4.2 → 4.3 → 4.4a/b/c → 4.5 → 4.6 → 4.9 → 4.10
                                              ↓
                              5.1 → 5.2 → 6.1 → 6.6 → 6.7 → 6.13 → 6.14
                                                                     ↓
                                                        🚪 APPLICATION READY
                                                                     ↓
                                                        Phase 7 (A+) ‖ Phase 8 (B)
```

**Longest pole:** 1.9 → 2.6 → 3.7 → 4.4c → 4.10. Correctness, the invariant, infeasibility, the canonical result structure, and the explanation engine. Everything else is assembly.

# Sequencing risks

| Risk | Mitigation |
|---|---|
| The web layer absorbs the schedule | Phase 6 is last for a reason. Hard-cap it. Plain and correct beats polished and wrong |
| The explanation engine (4.10) sprawls | Cap at 6–8 templates for the gate. More can be added later |
| `CanonicalAnalyticalResult` (4.4c) leaks operational fields | The enumerating test is written first; adding a field to the record does not add it to the digest |
| Frontier work creeps forward into the gate | It is Phase 7, post-gate, A+ scope, with two documented degradations |
| Infeasibility scope creeps toward minimal-conflict-set | 3.7b's acceptance criterion forbids the claim in code, copy and docs |
| Perfectionism delays the gate | The gate is seven binary criteria. When all seven are true, **apply the same week** |
| Fixture data goes stale | Frozen panels are committed; the as-of date is explicit and displayed |
