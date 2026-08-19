# TECH_SPEC.md — Portfolio Decision Engine

**Version:** 1.1 · **Date:** 2026-08-18 · **Status:** Design frozen, consistency pass applied, implementation not started
**Companion documents:** `MVP_SPEC.md` (what and why) · `BUILD_BACKLOG.md` (order of work)

This document specifies structure, contracts and conventions. It is not code and does not prescribe every class.

**Scope levels used throughout:** **MVP A** (Application Ready) · **A+** (Efficient Frontier, secondary visualization) · **MVP B** (transaction costs, turnover-aware objective, historical stress, full JSON API). Defined in `MVP_SPEC.md` §2.

---

## 1. Technology decisions

| Concern | Decision | Rationale |
|---|---|---|
| Language | Python 3.12 | Domain fit; matches target-employer stacks |
| Domain core | **Pure Python + NumPy/pandas/SciPy only** | Framework-independent by construction; see §3.1 |
| Optimizer | **SciPy SLSQP** | Deterministic, adequate for ≤50 assets, no heavy dependency. `cvxpy` deferred to MVP C |
| Covariance | `sklearn.covariance.LedoitWolf` | Sample covariance is noisy at this sample size |
| Market data | `yfinance`, adjusted prices, behind a port | Same source as V1; now isolated behind an interface |
| Web | **FastAPI + Jinja2 server-rendered HTML** | One service; API boundary and typed schemas nearly free |
| Browser JS | **Plotly.js (CDN) for the A+ Efficient Frontier chart only** | The one place a chart genuinely benefits |
| Styling | Hand-written CSS, ~200 lines | No framework; V1's Bootstrap + emoji register was wrong for the audience |
| Validation | Pydantic v2 at the boundary | Direct repair of V1 claiming type hints while having zero |
| Tests | pytest | — |
| CI | GitHub Actions | The badge is read in two seconds |
| Deployment | Single container, free-tier PaaS | A live URL is worth more than a feature |
| Persistence | **None.** Run records written to disk as JSON | A database is pure cost at this scale |

### 1.1 Browser JavaScript policy

Standing constraint from the frozen scope:

- **Permitted:** Plotly.js from CDN, rendering the A+ Efficient Frontier from a JSON blob embedded in the template. Hover tooltips only.
- **Not permitted before Application Ready:** React, any SPA framework, client-side routing, client-side state management, build tooling (npm, bundlers, transpilers).
- **Explicitly excluded:** click-to-explore on the frontier.
- **Escape hatch:** if the Plotly integration costs more than a few hours, render the frontier server-side as a static SVG via matplotlib. **Zero JavaScript is an acceptable outcome.** The chart is A+ scope; the message it carries survives being static.

---

## 2. Conventions register

Every convention is defined once, in one module, and referenced by identity everywhere. **A convention mismatch across two call sites was V1's most visible defect** — the portfolio marker was displaced by 78% of the plotted y-range because two modules disagreed about what "return" meant.

| ID | Convention | Definition | Where it may be used |
|---|---|---|---|
| `RET_ARITH_ANN` | **Expected return** | mean(daily simple returns) × 252 | **The only convention permitted on the risk/return plane, and the optimizer's objective** |
| `RET_CAGR_REALIZED` | Realized CAGR | Compounded daily-rebalanced portfolio return series, annualised by calendar span | Backward-looking analytics table **only**. Never plotted on the plane |
| `VOL_ANN` | Volatility | √(wᵀΣw), Σ annualised × 252 | Everywhere |
| `COV_LW_ANN` | Covariance | Ledoit-Wolf shrunk sample covariance of daily simple returns × 252 | Everywhere |
| `SHARPE` | Sharpe ratio | (`RET_ARITH_ANN` − rf) / `VOL_ANN` | Everywhere; **numerator and denominator must share a basis** |
| `TURNOVER_ONE_WAY` | Turnover | ½ · Σ\|w_new − w_old\| | Everywhere; convention printed beside the number |
| `TRADING_DAYS` | Annualisation factor | 252 | Config value, not a literal |
| `PRICE_ADJ` | Price basis | Split- and dividend-adjusted close | Recorded in provenance |

**Enforcement.** μ and Σ are computed exactly once per run, in `TRANSFORM`, and passed by reference. `ANALYZE`, `OPTIMIZE`, `COMPARE` and the A+ frontier all receive the *same objects*. An identity assertion in `COMPARE` (AC-7) verifies that both sides of every comparison derive from the same μ and Σ. This makes V1's defect structurally impossible rather than merely avoided.

**Why arithmetic on the plane.** μₚ = wᵀμ holds exactly for arithmetic returns, so every plotted point is computed by the same operation. Geometric returns are not linear in weights — the reason `Σ wᵢ·CAGRᵢ` was wrong by 1.48 pp in `V1_AUDIT.md` §2.1. `RET_CAGR_REALIZED` is retained, correctly computed and clearly labelled, because reporting it properly demonstrates the distinction is understood rather than dodged.

---

## 3. Structure

### 3.1 Layering

```
portfolio_decision_engine/
├── domain/          PURE. No I/O, no framework, no network. Fully unit-testable.
│   ├── conventions.py      §2 register; the single source of truth
│   ├── portfolio.py        Holdings, Weights (ticker-labelled, never positional)
│   ├── mandate.py          MandateRule, MandateSpec  ← ONE object, TWO consumers
│   ├── analytics.py        Expected return, vol, Sharpe, risk contribution, HHI
│   ├── optimizer.py        SLSQP objectives, constraint construction, frontier (A+)
│   ├── comparison.py       Weight diff, trade list, turnover, cost
│   ├── explanation.py      Deterministic rule-ordered templates
│   └── quality.py          Data-quality check registry
├── pipeline/        PURE. Stage contracts, runner, run context, run record, identity.
│   ├── stages.py           The eight stages
│   ├── runner.py           Sequential runner, short-circuit on FAIL
│   ├── context.py          RunContext, StageResult, RunRecord
│   └── identity.py         analysis_fingerprint, execution_id, result_digest
├── adapters/        IMPURE. Implements ports the domain declares.
│   ├── market_data.py      yfinance provider
│   ├── fixtures.py         Frozen-panel provider for tests and demos
│   ├── cache.py            On-disk cache with as-of stamping
│   └── clock.py            Injectable clock
├── api/             FastAPI. Routes, Pydantic schemas, template rendering.
├── web/             Jinja templates, CSS, minimal JS.
├── config/          YAML: mandates, scenarios, thresholds, conventions, cost model.
├── fixtures/        sample-balanced, sample-broken-data, sample-bad-input, frozen panels.
└── tests/
```

**The rule that makes the rest work:** `domain/` and `pipeline/` import **no** web framework and **no** market-data library. Enforced by an automated import-boundary test (AC-10), not by discipline.

This is what makes the frozen-scope instruction — *"structure the backend so JSON API endpoints and/or a React client can be added later without rewriting domain logic"* — true by construction rather than by intention. The domain engine does not know a web server exists.

### 3.2 Ports and adapters

The domain declares what it needs; adapters supply it.

```
PriceProvider (port, declared in domain)
    ├── YFinanceProvider   (production)
    └── FixtureProvider    (tests, demos, CI)
```

Because the price provider is injected, **the entire test suite and all three demo paths run with zero network access**, against frozen price panels committed to the repository. This is what makes the golden determinism test possible and CI reliable.

### 3.3 The one rule object, two consumers

The highest-value structural idea in this design, carried from `FEATURE_ROI_MATRIX.md` §2.

A `MandateRule` is declared once in configuration:

```yaml
mandates:
  balanced-mandate-v1:
    rules:
      - id: MAX_POSITION
        type: position_upper_bound
        limit: 0.25
        applies_to: "*"
      - id: MIN_POSITION
        type: position_lower_bound
        limit: 0.00
        applies_to: "*"
```

The **same objects** are consumed by two stages:

- `CHECK_MANDATE` → evaluates each rule against the current weights → PASS/BREACH with measured value.
- `OPTIMIZE` → translates each rule into an optimizer bound or constraint.

One definition. A compliance report and an optimization constraint set that **cannot drift apart**, because there is nothing to keep in sync. A reviewer who notices this learns more about the author's design judgment than any architecture diagram would convey — which is why the mechanism is described here rather than illustrated with one.

**Supported rule grammar for MVP A:** `position_upper_bound`, `position_lower_bound`, each with a per-ticker or wildcard scope, alongside the implicit fully-invested constraint (Σw = 1) and long-only (w ≥ 0). This bounded grammar is what makes the deterministic contradiction detection in §4 STAGE 6 exact rather than aspirational.

### 3.4 Orchestration — deliberate absence of infrastructure

**Decision: a single-process sequential runner. No Airflow, Kafka, Celery, queues, schedulers or brokers.**

Rationale, recorded so the absence reads as judgment:

- The workload is one bounded run of eight ordered stages, typically well under a second, with no fan-out, no retries across process boundaries, no cross-run dependencies and no scheduling requirement.
- Every property the pipeline needs to demonstrate — defined stage contracts, gating, short-circuit, per-stage logging, a run record, reproducibility — is achievable in domain code and is *more* legible there.
- Infrastructure added to demonstrate orchestration demonstrates the opposite: an inability to match tooling to requirement. The target audience is explicitly hiring for that judgment.

**Revisit if, and only if:** runs exceed single-request latency budgets, or genuinely require distribution, scheduling, or cross-process retry.

---

## 4. PIPELINE STAGE CONTRACTS

**Eight software stages.** The ten business activities of `MVP_SPEC.md` §1 map onto them per `MVP_SPEC.md` §1.1; this system is never described as a "ten-step pipeline."

`NOT_RUN` propagates to every stage downstream of a `FAIL`.

---

### STAGE 1 — INGEST

| | |
|---|---|
| **INPUT** | Uploaded CSV **or** stored fixture id; mandate id; optional as-of date; config version |
| **PROCESS** | Parse CSV; normalise headers against a known-alias list; coerce weight types; detect duplicate tickers; determine weight units **explicitly**; construct ticker-labelled `Weights`; resolve `MandateSpec` from config; validate the mandate's own well-formedness; derive `analysis_fingerprint` and `execution_id` |
| **OUTPUT** | `PortfolioInput` (ticker-labelled weights), `MandateSpec`, `RunConfig`, `analysis_fingerprint`, `execution_id` |
| **FAILURE CONDITION** | **FAIL:** file unreadable or not CSV · no ticker column identifiable · no weight column identifiable · **column mapping ambiguous** (two columns match the same role) · zero data rows · non-numeric weights · **duplicate tickers** · any weight ≤ 0 (long-only) · raw weight sum outside [0.5, 1.5] after unit interpretation · unknown mandate id · malformed rule parameters (e.g. a lower bound above an upper bound for the same scope).<br>**WARN:** raw weight sum outside [0.99, 1.01] but inside [0.5, 1.5] → normalise **and report the adjustment** · weights interpreted as percentages rather than decimals → **report the interpretation** |
| **LOGGED** | `analysis_fingerprint`, `execution_id`, as-of, config version, code version (git SHA), source (filename or fixture id), row count, tickers ingested, column mapping chosen and the alias that matched, raw weight sum, unit interpretation and how it was decided, normalisation applied and its magnitude, duplicates detected, mandate id and rule digest, stage status, duration |

> **Fixture note.** `sample-bad-input` fails here (duplicate tickers, implausible weight total). `sample-broken-data` **passes** here by construction, so that the primary demonstration reaches `VALIDATE`.

> **V1 repair.** V1 guessed percent-vs-decimal with `if max > 1: /= 100` and silently rewrote user input; it also used `if/elif` column detection where a column named `ticker_weight` was captured as the ticker and never as the weight, with no ambiguity reported. Here, every interpretation is reported, and ambiguity is a `FAIL` rather than a silent guess.

---

### STAGE 2 — VALIDATE

*(Covers business activities 2 and 3: retrieval and verification, bound into one stage so that "fetched but ungated" is unrepresentable.)*

| | |
|---|---|
| **INPUT** | `PortfolioInput`, as-of date, lookback window, `PriceProvider` port, check thresholds from config |
| **PROCESS** | Retrieve adjusted price history per ticker; capture provenance; **record each security's first available observation, inception relative to the requested lookback, observation count and coverage ratio**; run every registered data-quality check; align to the common date index; compute the aggregate gate status |
| **OUTPUT** | `PriceSet` (aligned panel), `DataQualityReport` (one `CheckResult` per check: id, status, measured value, threshold, affected tickers), `HistoryCoverageReport` (per ticker: first/last observation, inception-vs-lookback flag, observations available, coverage ratio), `DataProvenance` |
| **FAILURE CONDITION** | **FAIL:** any ticker unresolvable with the provider · any ticker whose **coverage ratio** falls below `fail_coverage_ratio` · any ticker whose **observation count** falls below `min_observations_per_asset` · aligned common window shorter than `min_common_observations` · any non-positive price · any consecutive-gap run longer than `max_gap_days` · any stale-price run longer than `max_stale_days`.<br>**WARN:** coverage ratio between `warn_coverage_ratio` and `fail_coverage_ratio` · **a security whose inception date falls inside the requested lookback window but which still meets the coverage and observation thresholds** · missing observations between `warn_missing_pct` and `fail_missing_pct` · daily return magnitude beyond `outlier_sigma` · aligned window materially shorter than the requested lookback · cache served older than `cache_max_age` |
| **LOGGED** | Provider name, adjustment convention, retrieval timestamp *(operational)*, as-of date, requested lookback, **per-ticker first/last observation, inception-vs-lookback flag, observation count and coverage ratio**, per-check id + status + **measured value + threshold** + affected tickers, aligned common window and observation count, cache hit/miss and cache age *(operational)*, aggregate gate status, stage status, duration *(operational)* |

> **⚠️ Inception is reported, not punished.** A security whose inception falls inside the requested lookback is **not** an automatic `FAIL`. Its inception and available history are reported, and the outcome is decided by the explicit coverage and minimum-observation thresholds above. A young ETF with dense, clean history over a shorter window may legitimately `PASS` or `WARN`; a security with sparse history fails on coverage, not on age. **Either way it is never silently dropped** (AC-11).

> **⚠️ The invariant.** **Under no condition does this stage drop, substitute or reweight an asset.** It either returns a panel containing every requested asset, or it returns `FAIL` naming the offending asset and the check that rejected it. V1 returned `all_data.dropna(axis=1)`, which deleted a 20%-weight asset from one missing observation and silently renormalised the rest. This is the single most important behavioural difference between V1 and V2, and it is asserted by a dedicated test.

---

### STAGE 3 — TRANSFORM

| | |
|---|---|
| **INPUT** | `PriceSet`, `RunConfig` (annualisation factor, covariance estimator) |
| **PROCESS** | Compute daily simple returns; drop the first row only; estimate μ per `RET_ARITH_ANN`; estimate Σ per `COV_LW_ANN`; compute `RET_CAGR_REALIZED` per asset as a labelled backward-looking statistic; verify Σ is symmetric positive semi-definite |
| **OUTPUT** | `ReturnSet`, `ExpectedReturns` μ (ticker-labelled), `CovarianceMatrix` Σ (ticker-labelled both axes), `RealizedStats`, `ConventionStamp` |
| **FAILURE CONDITION** | **FAIL:** common observations below `min_common_observations` · any NaN or infinity in μ or Σ · Σ not symmetric within tolerance · Σ has a negative eigenvalue beyond tolerance (not PSD) · Σ condition number above `max_condition_number` · ticker labels of μ and Σ do not match the portfolio universe exactly.<br>**WARN:** condition number above `warn_condition_number` · shrinkage intensity above `warn_shrinkage` (indicating a very noisy sample covariance) |
| **LOGGED** | Observation count, common window start/end, annualisation factor, covariance estimator and **shrinkage intensity**, condition number, PSD check result and smallest eigenvalue, μ and Σ convention ids, universe label set, stage status, duration *(operational)* |

> **Design note.** μ and Σ are computed **once** here and passed by reference to every downstream stage. No stage recomputes either. This is the structural mechanism that prevents V1's convention mismatch.

---

### STAGE 4 — ANALYZE

| | |
|---|---|
| **INPUT** | Current `Weights`, μ, Σ, risk-free rate |
| **PROCESS** | Align weights to μ/Σ **by ticker label**; compute expected return wᵀμ, volatility √(wᵀΣw), Sharpe; marginal risk contribution (Σw)/σ and component contribution w ⊙ MCR; HHI and effective N; rank holdings by risk contribution; compute the weight-versus-risk divergence |
| **OUTPUT** | `PortfolioAnalytics` (metrics, per-holding risk contribution, concentration) |
| **FAILURE CONDITION** | **FAIL:** weight labels do not match μ/Σ labels exactly · portfolio volatility is zero or non-finite · **component risk contributions do not sum to total volatility within tolerance** · any metric non-finite.<br>**WARN:** effective N below `warn_effective_n` · a single holding contributes more than `warn_risk_concentration` of total risk |
| **LOGGED** | Every metric with its convention id, per-holding weight and risk contribution, HHI, effective N, **risk-contribution reconciliation residual**, top risk contributor and its weight-vs-risk gap, stage status, duration *(operational)* |

> **Design note.** The reconciliation assertion — that component contributions sum to total volatility — is a genuine internal consistency check, costs one line, and is exactly the kind of self-verification that distinguishes a system from a script. V1 aligned weights positionally against a dict built from `data.columns`, with no assertion; label-based alignment plus this check makes that class of error impossible.

---

### STAGE 5 — CHECK MANDATE

| | |
|---|---|
| **INPUT** | Current `Weights`, `MandateSpec` (the rule objects) |
| **PROCESS** | Evaluate each `MandateRule` against current weights; record measured value, limit and PASS/BREACH per rule; detect rules referencing unknown tickers; run the deterministic contradiction scan defined in STAGE 6 |
| **OUTPUT** | `ComplianceReport` for the **current** portfolio; `MandateFeasibilityFlag` |
| **FAILURE CONDITION** | **FAIL:** a rule references a ticker or group absent from the universe · a rule type is unrecognised · **the rule set is contradictory under the deterministic scan** (see STAGE 6 — detected here because it is decidable without solving).<br>**WARN:** one or more rules **breached** |
| **LOGGED** | Mandate id and rule digest, per-rule id + type + limit + measured value + status + affected tickers, breach count, contradiction-scan result, aggregate compliance status, stage status, duration *(operational)* |

> **⚠️ Domain judgment, stated explicitly.** **A mandate breach is a `WARN`, never a `FAIL`.** A breaching current portfolio is the interesting case — it is the reason the run exists. `FAIL` means "this stage could not produce trustworthy output," not "the analysis found something bad." Conflating "the portfolio has a problem" with "the analysis has a problem" is a common design error and this system does not make it.

---

### STAGE 6 — OPTIMIZE

| | |
|---|---|
| **INPUT** | μ, Σ, `MandateSpec` (**the same rule objects** consumed by `CHECK_MANDATE`), current weights, objective selection, risk-free rate, *(MVP B)* transaction-cost model and turnover-penalty λ |
| **PROCESS** | Translate rules into SLSQP bounds and constraints; solve the selected objective; *(MVP B)* include the transaction-cost / turnover penalty term; **verify the solution against its own constraints after solving**; *(A+)* generate the two frontier curves per §5 |
| **OUTPUT** | `ProposedPortfolio` (ticker-labelled weights), *(A+)* `FrontierSet`, `SolveDiagnostics` (exit status, iterations, binding constraints, verification residuals) |
| **FAILURE CONDITION** | **FAIL:** solver reports non-convergence · **constraint set is infeasible** (see below) · post-solve verification finds any constraint violated beyond `constraint_tolerance` · weights do not sum to 1 within tolerance · any weight non-finite.<br>**WARN:** *(A+)* frontier grid points that failed to converge — reported with a count; each curve is drawn from converged points only and the omission is **stated**, never silently smoothed over · solution is on the boundary of many constraints simultaneously |
| **LOGGED** | Objective, solver and settings, seed, iteration count, exit status and message, **binding constraints**, post-solve verification residual per rule, transaction-cost parameters and turnover penalty λ, *(A+)* frontier grid size, target-return range and converged/attempted point counts for **each** curve, stage status, duration *(operational)* |

#### 6.1 Infeasibility — scoped honestly

Two distinct capabilities, with different promises.

**(a) Deterministic contradiction detection — MVP A, exact within the supported rule grammar.**

The MVP A grammar (§3.3) is bounded enough that certain contradictions are decidable without solving. These are detected and the **specific contradicting rules are named**:

| Contradiction | Condition | Reported as |
|---|---|---|
| Inverted bounds | `lower_bound > upper_bound` for the same scope | Names both rules |
| Lower bounds over-commit | Σ(effective lower bounds) > 1 | Names the contributing rules and the sum |
| Upper bounds under-commit | Σ(effective upper bounds) < 1 | Names the contributing rules and the sum |

Detected in `CHECK_MANDATE` because it requires no solve.

**(b) General solver infeasibility — reported honestly, without over-claiming.**

Where the solver reports infeasibility and the deterministic scan found no contradiction, the system reports:

```
MANDATE INFEASIBLE
NO COMPLIANT PORTFOLIO FOUND
Active rules: <full list of rules in force, with ids, types, scopes and limits>
```

**The system does not claim to identify the mathematically minimal conflicting subset of rules.** Minimal-infeasible-subset extraction is not implemented and is not promised anywhere in the product, the documentation or the UI. Listing the active rules is honest and useful; claiming a minimal set that was never computed would be exactly the class of overclaim `V1_AUDIT.md` catalogued.

**(c) The absolute rule, common to both.**

> **No mandate rule is ever silently relaxed, discarded or reinterpreted to obtain a solution.**

An infeasible mandate produces an infeasible result. It never produces a portfolio derived from a quietly weakened rule set.

> **V1 repair.** V1 generated 10,000 random weight vectors and reported the best sample as "optimal," leaving 4.7% of Sharpe on the table, unseeded, with a different answer every run — and labelled the resulting cloud "Efficient Frontier." Here every point is a constrained numerical solve, every solve is verified against its own constraints, and every omission is reported.

---

### STAGE 7 — COMPARE

*(Covers business activities 8 and 9: the trade list is the comparison expressed as actions.)*

| | |
|---|---|
| **INPUT** | Current weights, proposed weights, μ, Σ (**the same objects used in `ANALYZE`**), *(MVP B)* transaction-cost model, `MandateSpec` |
| **PROCESS** | Assert convention identity across both sides; compute per-ticker weight deltas; build the trade list (direction, magnitude, ordered by absolute size); compute one-way turnover; *(MVP B)* estimate transaction cost; compute both portfolios' analytics; evaluate compliance for the proposed portfolio; compute deltas |
| **OUTPUT** | `ComparisonResult` (before/after metrics and deltas, per-holding weight and risk-contribution changes), `TradeList`, proposed `ComplianceReport` |
| **FAILURE CONDITION** | **FAIL:** the two sides do not derive from the same μ/Σ object identity · universes differ between current and proposed · turnover outside [0, 1] · proposed compliance evaluation contradicts the optimizer's post-solve verification (an internal inconsistency, and a genuine bug signal) |
| **LOGGED** | Convention ids used for both sides and the identity-assertion result, per-ticker deltas, trade count, gross buys, gross sells, **one-way turnover with its convention**, estimated cost in bps, Δ expected return, Δ volatility, Δ Sharpe, Δ effective N, breaches resolved and any introduced, stage status, duration *(operational)* |

> **V1 repair.** This stage is where V1's defining defect lived: the current portfolio's return came from one module's convention and the comparison set came from another's, displacing the marker by 78% of the plotted y-range. The identity assertion here makes that failure a hard error rather than a plausible-looking chart.

---

### STAGE 8 — EXPLAIN

| | |
|---|---|
| **INPUT** | All prior stage outputs; explanation thresholds from config; the assumptions and limitations register |
| **PROCESS** | Evaluate deterministic template rules in fixed priority order; emit an ordered list of statements; assemble assumptions and limitations from config; *(A+)* generate the mandate-cost sentence per §5.3, **including the not-comparable variant where required**; compute `result_digest`; finalise the `RunRecord` |
| **OUTPUT** | `Explanation` (ordered statements, each tagged with the template id and the values it used), `AssumptionsAndLimitations`, `result_digest`, `RunRecord` |
| **FAILURE CONDITION** | **FAIL:** a fired template references a value absent from the run · zero statements produced (a run that finds nothing to say indicates upstream failure) · the run record cannot be serialised · a statement's asserted value disagrees with the stage output it cites · `result_digest` computation encounters a non-canonicalisable value |
| **LOGGED** | Template ids fired and their order, thresholds applied, values substituted per statement, statement count, unacknowledged upstream `WARN` count, `result_digest`, total run duration *(operational)*, terminal run status |

> **Design decision — determinism over LLM.** The explanation is a rule-ordered template system, not a language model. It is testable (a fixed input produces a fixed explanation), reproducible (part of the `result_digest`) and defensible in an interview (you can state exactly why each sentence appeared). An LLM explanation would satisfy none of those and would invert the signal the project exists to send. **Recorded here as a deliberate choice, not an omission.**

---

## 5. Efficient Frontier — generation method *(A+)*

**Scope level A+.** Must not delay Application Ready.

### 5.1 Method

For each curve, given μ, Σ and a constraint set:

1. Solve the global minimum-variance portfolio → gives `r_min` and `σ_min`.
2. Solve the maximum-expected-return portfolio under the same constraints → gives `r_max` and `σ_max`.
3. Build a grid of `N` target returns across `[r_min, r_max]` (config; default N = 40).
4. For each target `r*`, solve: **minimise wᵀΣw subject to wᵀμ = r*, Σw = 1, plus the constraint set.**
5. Retain converged points; **count and report any that did not converge.**

Two curves, same procedure, different constraint sets:

| Curve | Constraint set | Label rendered to the user |
|---|---|---|
| Upper | Σw = 1, 0 ≤ wᵢ ≤ 1 | **"No mandate constraints (long-only, fully invested)"** |
| Lower | Σw = 1, 0 ≤ wᵢ ≤ 1, **plus every mandate rule** | **"Under mandate: balanced-mandate-v1"** |

> **Label precision is a requirement, not a preference.** The upper curve is **not** labelled "unconstrained" — it is constrained to long-only and fully invested. `V1_AUDIT.md` catalogued eight misleading UI labels; this specification does not add a ninth.

### 5.2 Hard requirements

- **Numerical optimization only.** No random weight sampling. No Monte Carlo cloud. Every point is an SLSQP solve.
- **Single convention.** Both curves, the current portfolio and the proposed portfolio use the **same μ and Σ objects** produced in `TRANSFORM` — verified by the same identity assertion used in `COMPARE`.
- **Both portfolios plotted.** Current as a distinct marker; proposed as a distinct marker lying on the constrained curve.
- **No click-to-explore.** Hover tooltips only.
- **Deterministic.** Same semantic inputs → identical curves, contributing to `result_digest`.

### 5.3 Mandate cost — comparability rule

**Define the common feasible risk range of the two curves:**

```
σ_lo = max(σ_min_no_mandate, σ_min_mandate)
σ_hi = min(σ_max_no_mandate, σ_max_mandate)
common_range = [σ_lo, σ_hi]          # empty if σ_lo > σ_hi
```

**The mandate cost is computed only for σ ∈ `common_range`:**

```
mandate_cost_bps(σ) = ( r_no_mandate(σ) − r_mandate(σ) ) × 10_000
```

where `r_curve(σ)` is obtained by **linear interpolation between adjacent converged points on that curve**.

**Rules, in force without exception:**

1. **No extrapolation.** `r_curve(σ)` is never evaluated outside that curve's own solved σ range. Not for a nicer chart, not for a nicer sentence.
2. **If `σ_current ∈ common_range`** → report the mandate cost at `σ_current`.
3. **If `σ_current ∉ common_range`** → **state that plainly.** Optionally also report the cost at the nearest σ inside `common_range`, **explicitly labelled as a different risk level**. Never present it as though it were the cost at the current portfolio's risk.
4. **If `common_range` is empty** → report that the two opportunity sets share no comparable risk range, and omit the mandate-cost sentence entirely.
5. Every emitted sentence names the σ at which the figure was computed.

**Rendered variants** (deterministic templates, per `MVP_SPEC.md` §5.3):
- In range → *"At your current risk level of 11.4%, the mandate's 25% position cap costs 34 bps of expected annual return…"*
- Out of range → *"Your current portfolio's risk level (6.2%) lies below the range where both opportunity sets can be compared (8.1%–19.4%), so no mandate cost is reported at that risk level. At 8.1%, the lowest comparable level, the mandate costs 21 bps."*
- No overlap → *"The two opportunity sets share no comparable risk range under this mandate, so no mandate cost is reported."*

### 5.4 Cost control

The second curve is the same solver with a different constraint set — genuinely marginal. **If it proves otherwise, ship the constrained curve plus both markers and move on.** If Plotly integration proves costly, render server-side as a static SVG. Neither degradation harms the message.

---

## 6. Identity, determinism and the run record

### 6.1 Three identifiers

A run record necessarily contains operational metadata — wall-clock timestamps, retrieval times, cache age, stage durations — which is **inherently non-reproducible**. The system therefore does **not** claim byte-identical run records across executions. It makes a narrower, truthful claim through three identifiers with three different jobs.

| Identifier | Derived from | Deterministic? |
|---|---|---|
| **`analysis_fingerprint`** | `sha256(canonical_json({portfolio_holdings, mandate_id, mandate_rule_digest, as_of, lookback, config_version, code_version, seed}))[:12]` | **Yes** |
| **`execution_id`** | Monotonic unique id per execution (ULID) | **No, by design** |
| **`result_digest`** | `sha256(canonical_json(CanonicalAnalyticalResult))[:12]` | **Yes** |

### 6.2 What is inside, and outside, `result_digest`

**Inside — the `CanonicalAnalyticalResult`** (semantic; deterministic given semantic inputs):

- Per-stage **status** (`PASS`/`WARN`/`FAIL`/`NOT_RUN`) — not durations
- Data-quality check ids, statuses, **measured values** and thresholds
- History coverage per ticker: first/last observation, observation count, coverage ratio, inception flag
- Semantic provenance: provider name, adjustment convention, as-of, requested lookback, aligned window
- μ, Σ (digested), realized statistics
- Current and proposed weights; all analytics; risk contributions
- Compliance results for both portfolios; binding constraints
- Trade list, turnover, cost, deltas
- *(A+)* Frontier curve points and converged-point counts
- Explanation statements, with the template ids that fired

**Outside — operational metadata** (expected to differ between executions):

- Wall-clock timestamps of any kind
- Data retrieval time; cache hit/miss; cache age
- Stage durations and total run duration
- `execution_id`
- Host, process and environment identifiers

All values are rounded to a stated precision before canonicalisation and comparison.

### 6.3 The golden determinism claim

> **Same semantic input → same `analysis_fingerprint` → same `result_digest` → same canonical analytical result.**

Nothing stronger is claimed. The test asserts exactly this, and additionally asserts that the two `execution_id`s **differ** — confirming that execution identity is genuinely per-execution rather than accidentally deterministic.

A **halted** run has an `analysis_fingerprint` and an `execution_id` but **no `result_digest`**: it produced no analytical result to digest. This is represented explicitly, never as an empty or zero digest.

**A property that falls out at no extra cost.** Two executions sharing an `analysis_fingerprint` but differing in `result_digest` mean the underlying market data changed between them — an upstream revision, a corrected price, a changed adjustment factor. That is a real and desirable signal. The system does not act on it, but the two hashes make it observable, and the methodology page says so. Against `FixtureProvider` this cannot happen, which is why the golden test is stable in CI.

### 6.4 Sources of non-determinism, and their control

| Source | Control |
|---|---|
| RNG | Single seed in config, set once at run start. *(No RNG is required by the current design — the seed exists so that any future stochastic component is captured by the same guarantee.)* |
| Wall-clock time | Injectable clock; **as-of date is an explicit input, never `today()` computed mid-run**; all timestamps excluded from `result_digest` |
| Market data drift | As-of pinning; frozen fixture panels for tests and demos; observable via matching fingerprint with differing digest (§6.3) |
| Dict/set iteration order | Sorted keys in canonical JSON; ticker-labelled structures sorted deterministically |
| Solver | SLSQP is deterministic given a fixed starting point; the starting point is derived from the input, not randomised |
| Floating point | Outputs rounded to a stated precision before canonicalisation |

> **V1 repair.** V1 had no seed anywhere. Two consecutive identical runs produced different "optimal" portfolios, a 7.7 pp maximum weight difference. Its "Last updated" indicator displayed the application's start time rather than the data's as-of date.

### 6.5 The run record

Written as JSON per execution, viewable and downloadable. It contains **both** the deterministic and the operational material, clearly separated:

```
identity:    analysis_fingerprint · execution_id · result_digest (absent if halted)
inputs:      portfolio source, holdings, mandate id + rule digest, as_of, lookback,
             config_version, code_version, seed
provenance:  semantic (provider, adjustment convention, as-of, coverage per ticker, aligned window)
             operational (retrieval timestamp, cache hit/miss, cache age)
conventions: every convention id used
stages:      [ { stage, status, key_outputs, warnings, duration_ms (operational) } × 8 ]
results:     analytics, compliance, proposed weights, trades, turnover, cost, deltas
explanation: template ids fired, statements
terminal_status
```

The record itself is a superset of the digested content. The **separation is explicit in the document structure**, so a reader can see which parts are reproducible and which are not.

### 6.6 The run strip

One Jinja partial, rendered on every result view, driven directly by the eight `StageResult` objects, displaying `analysis_fingerprint`, `result_digest` (when present) and `execution_id`. This is the entire user-facing cost of making the pipeline visible.

---

## 7. Testing strategy

The suite is a deliverable, not scaffolding. Test names are read by reviewers; they are written as sentences.

| Layer | What it asserts |
|---|---|
| **Financial correctness** | Portfolio expected return, volatility and Sharpe against **hand-computed references**; risk contributions sum to total volatility; turnover matches a worked example |
| **Invariant** | **No asset is ever silently dropped, substituted or reweighted** — parametrised across every malformed-input and degraded-data class |
| **History coverage** | A security with inception inside the lookback but adequate coverage `PASS`es or `WARN`s per thresholds; one below `fail_coverage_ratio` or `min_observations_per_asset` `FAIL`s; neither is ever dropped (AC-11) |
| **Determinism** | Same semantic input → same `analysis_fingerprint`, same `result_digest`, same canonical analytical result; `execution_id`s **differ**; operational metadata is absent from the digested structure |
| **Pipeline** | Every stage returns a valid status; `FAIL` short-circuits; downstream stages report `NOT_RUN`, not `FAIL`; a halted run carries no `result_digest` |
| **Convention identity** | Every point on the risk/return plane derives from the same μ and Σ objects |
| **Optimizer** | Post-solve constraint verification; SLSQP agrees with a closed-form minimum-variance solution on a small analytic case |
| **Infeasibility** | Each deterministic contradiction class is detected and **names the contradicting rules**; a non-decidable infeasibility reports `MANDATE INFEASIBLE — NO COMPLIANT PORTFOLIO FOUND` and lists active rules; **no run ever returns a portfolio derived from a relaxed rule set** |
| **Frontier *(A+)*** | Over the **shared feasible risk range**, sampled at K points with interpolation, `r_mandate(σ) ≤ r_no_mandate(σ) + tol` — a tolerance-aware comparison, **not** a point-by-point claim that one curve lies inside the other everywhere; variance increases monotonically with target return within tolerance; the mandate-cost sentence is emitted only inside `common_range`, and the out-of-range and no-overlap variants render correctly |
| **Boundary** | Pydantic schemas reject malformed payloads |
| **Import boundary** | `domain/` and `pipeline/` import no web framework and no market-data library (AC-10) |
| **Failure paths** | End-to-end: `sample-broken-data` passes `INGEST` and halts at `VALIDATE` with no analytics; `sample-bad-input` halts at `INGEST` |

**All tests run offline** against frozen fixture panels via `FixtureProvider`. No network in CI.

---

## 8. Configuration

YAML, versioned, and **doubling as the assumptions register** — the values the methodology page discloses are read from the same files the code uses, so they cannot drift apart.

```
config/
├── conventions.yaml   trading days, risk-free rate, estimator, rounding precision
├── thresholds.yaml    coverage ratios, minimum observations, gap/stale limits, every
│                      data-quality WARN/FAIL threshold, explanation trigger levels
├── mandates.yaml      named rule sets
├── costs.yaml         (MVP B) transaction-cost model parameters
└── scenarios.yaml     (MVP B) named historical windows
```

**No magic numbers in code.** `V1_AUDIT.md` found hardcoded values at nine or more sites, including an unexplained `0.9 × 5 × 252` coverage rule and a `threshold = 0.001` duplicated across two modules.

---

## 9. Error handling and logging

**Principle: fail loudly, never degrade silently into plausible wrong output.** V1's central sin was producing believable numbers from broken inputs.

- Domain and pipeline raise **typed, specific exceptions** (`DataQualityFailure`, `InsufficientHistory`, `MandateInfeasible`, `ConventionMismatch`, `UniverseMismatch`). No bare `except Exception`.
- A stage catches its own typed exceptions and converts them to `StageResult(FAIL, ...)`. Unexpected exceptions propagate, are logged with the `execution_id`, and render an honest error page. **A crash is preferable to a wrong number.**
- Structured logging (`structlog` or stdlib JSON formatter), every record carrying `execution_id`, `analysis_fingerprint` and `stage`. **Zero `print()` statements** — V1 had 47 while claiming production-ready logging.
- Log levels: `INFO` for stage transitions and key outputs, `WARNING` for WARN checks, `ERROR` for FAIL, `DEBUG` for solver internals.

---

## 10. API surface

FastAPI. Server-rendered HTML now; JSON endpoints are additive because the domain is framework-independent.

| Method | Path | Returns | Scope |
|---|---|---|---|
| `GET` | `/` | Start-a-run page | A |
| `POST` | `/runs` | Executes a run; renders the result or failure view | A |
| `GET` | `/runs/{execution_id}` | Cached run result view | A |
| `GET` | `/runs/{execution_id}/record` | Run record JSON (download) | A |
| `GET` | `/methodology` | Methodology and limitations | A |
| `GET` | `/about` | V1 → V2 writeup | A |
| `GET` | `/health` | Liveness | A |
| `POST` | `/api/v1/runs` | **JSON in, JSON out** — the same domain call | B |
| `GET` | `/api/v1/runs/{execution_id}` | Run record JSON | B |
| `GET` | `/docs` | Auto-generated OpenAPI | B |

Runs are addressed by `execution_id` because a URL identifies one particular execution. The `analysis_fingerprint` and `result_digest` are properties *of* that execution, displayed in the result and present in the record.

The HTML routes and the JSON routes call the **same** `PipelineRunner`. The JSON endpoints are approximately a thin wrapper — which is the point, and is the evidence that the layering is real.

---

## 11. Deployment

Single container. Free-tier PaaS. No database, no queue, no worker.

- `Dockerfile`, multi-stage, non-root user.
- Uvicorn behind the platform's proxy. **`debug=False`.** No import-time network I/O — V1 called `load_initial_data()` at module import, outside any `__main__` guard, causing a double fetch on every start under the Dash reloader.
- Configuration via environment variables with sane defaults; secrets none required.
- Run records to a mounted volume or ephemeral disk; loss is acceptable and stated.
- `/health` for the platform's check.
- GitHub Actions: lint → typecheck → test → build. Badge in the README.

---

## 12. Decisions recorded for interview defence

Each of these is a question worth being able to answer crisply.

| Decision | Rationale |
|---|---|
| Eight software stages, ten business activities | Different levels of description; the mapping is explicit in `MVP_SPEC.md` §1.1 |
| No workflow infrastructure | One bounded sequential run; orchestration in domain code is more legible and matches the requirement (§3.4) |
| Arithmetic expected return on the plane | μₚ = wᵀμ is exactly linear in weights; geometric returns are not (§2) |
| Realized CAGR reported but never plotted | Demonstrates the distinction rather than avoiding it |
| Three identifiers, not one | A run record contains non-reproducible operational metadata; claiming byte-identical records would be false. Fingerprint, execution id and result digest each carry one honest guarantee (§6) |
| Inception reported, coverage decides | Age is not a defect; sparse history is. The threshold is explicit and configurable (§4 STAGE 2) |
| Contradiction detection scoped to the rule grammar | Exact where it is decidable; honest reporting elsewhere. No minimal-conflict-set claim without an implementation (§4 STAGE 6) |
| Ledoit-Wolf shrinkage | Sample covariance is noisy at this sample size |
| SLSQP over cvxpy | Adequate for the problem size; fewer dependencies; deferred, not rejected |
| Deterministic templates over LLM | Testable, reproducible, defensible — an LLM would invert the signal |
| No database | Zero signal, real cost, at this scale |
| Server-rendered HTML | The API boundary comes free; logic cannot leak into the view as it did in V1 |
| Mandate breach is WARN, not FAIL | "The portfolio has a problem" ≠ "the analysis has a problem" |
| Assets never silently dropped; rules never silently relaxed | The two defining behavioural commitments |
| Frontier comparison is range-bounded | Extrapolating past a curve's solved range to produce a nicer number is exactly the class of error this project exists to demonstrate not making (§5.3) |
