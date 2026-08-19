# MVP_SPEC.md — Portfolio Decision Engine

**Version:** 1.1 · **Date:** 2026-08-18 · **Status:** Scope frozen, consistency pass applied
**Upstream evidence:** `research/TARGET_ROLES.md` · `research/TARGET_PROBLEMS.md` · `research/V1_AUDIT.md` · `research/FEATURE_ROI_MATRIX.md`

---

## 1. Business case — the Portfolio Rebalance Decision Run

> A quantitative investment team needs a **repeatable workflow** that receives portfolio holdings, retrieves market data, validates data quality, transforms prices into portfolio analytics inputs, diagnoses portfolio risk, checks the portfolio against an investment mandate, constructs a proposed portfolio under the same mandate, compares current versus proposed holdings, calculates required trades and turnover, and produces a deterministic explanation and run record.

This framing is the product. Everything in scope exists to serve it, and anything that does not serve it is out.

**Why this framing and not "a portfolio analysis tool".** The market evidence found five recurring problems across 20 independent organizations. A collection of independent calculations addresses at most two of them. A *run* — with stages, gates, provenance and a record — addresses all five, because the two highest-recurrence problems (production reliability, 7 orgs; data quality and defensibility, 8 orgs) are properties of a **workflow**, not of any calculation.

**The unit of work is a run, not a page.** A run has an identity, an as-of date, an ordered set of stages, a terminal status, and a record. This must be visible in the product, not merely true of the code.

### 1.1 Ten business activities → eight software stages

The business case above describes **ten business activities**. The software implements **eight stages**. These are different levels of description and the mapping is many-to-one.

**This system has eight software stages. It is never described as a "ten-step pipeline."**

| # | Business activity | Software stage |
|---:|---|---|
| 1 | Receives portfolio holdings | `INGEST` |
| 2 | Retrieves market data | `VALIDATE` |
| 3 | Validates data quality | `VALIDATE` |
| 4 | Transforms prices into portfolio analytics inputs | `TRANSFORM` |
| 5 | Diagnoses portfolio risk | `ANALYZE` |
| 6 | Checks the portfolio against an investment mandate | `CHECK MANDATE` |
| 7 | Constructs a proposed portfolio under the same mandate | `OPTIMIZE` |
| 8 | Compares current versus proposed holdings | `COMPARE` |
| 9 | Calculates required trades and turnover | `COMPARE` |
| 10 | Produces a deterministic explanation and run record | `EXPLAIN` |

**Why activities 2 and 3 are one stage.** Retrieval and verification are inseparable: you cannot report on data you have not fetched, and fetching data without immediately gating it is precisely how V1 failed — it retrieved, silently discarded assets it could not align, and proceeded. Binding them into one stage makes "fetched but ungated" an unrepresentable state.

**Why activities 8 and 9 are one stage.** The trade list *is* the comparison expressed as actions. Computing them separately would risk the two drifting apart.

### 1.2 The one-sentence positioning

> *This is not a calculator that produces a number. It is a decision run that either produces a defensible recommendation with its full provenance, or refuses and tells you exactly which stage stopped it and why.*

---

## 2. Frozen scope

Three named scope levels. **The Efficient Frontier is in product scope but is not required for Application Ready.**

| Level | Contents | Gate relationship |
|---|---|---|
| **MVP A — APPLICATION READY** | The full eight-stage run: data-quality gate and provenance, risk decomposition, mandate check, constrained optimization, comparison, trade list, turnover, deterministic explanation, limitations, run record | **The gate.** Ship and begin applying here |
| **A+ — SECONDARY VISUALIZATION** | Efficient Frontier (two curves, both portfolios plotted, mandate-cost statement) | Begins **immediately after applications start**. Must not delay the gate |
| **MVP B** | Transaction costs · turnover-aware objective · historical stress scenario · full JSON API | After A+ |

**Standing instruction:** MVP A is a releasable product, not a staging post. Deploy it, write the honest README, apply the same week, then continue to A+ and B with applications already in flight.

**Nothing else is added.** Capabilities cut in `FEATURE_ROI_MATRIX.md` stay cut: performance attribution, correlation heatmap, Monte Carlo portfolio sampling, LLM-generated explanations, monitoring dashboards, scenario-builder UI, user accounts, database, real-time data.

---

## 3. The run-stage model

**Eight stages.** Each has a defined input, output and failure condition (full contract in `TECH_SPEC.md` §4).

```
INGEST → VALIDATE → TRANSFORM → ANALYZE → CHECK MANDATE → OPTIMIZE → COMPARE → EXPLAIN
```

**Stage status vocabulary — four values, and the distinctions matter:**

| Status | Meaning | Effect on the run |
|---|---|---|
| `PASS` | Stage completed, no concerns | Continue |
| `WARN` | Stage completed, but something the user must see | Continue, surfaced prominently, recorded in the run record |
| `FAIL` | Stage could not produce trustworthy output | **Halt.** Downstream stages are marked `NOT_RUN` |
| `NOT_RUN` | Stage never executed because an upstream stage failed | Terminal for this run |

`NOT_RUN` is deliberately distinct from `FAIL`. A downstream stage that never executed did not fail — it was never given the chance. Conflating the two is how systems report misleading diagnostics, and the distinction is cheap to model and immediately legible to an engineer.

**Orchestration is domain design, not infrastructure.** The runner is an ordered sequence of stage objects sharing a run context, with short-circuit on `FAIL`. **No Airflow, Kafka, Celery, queues, schedulers or brokers.** A single-process sequential runner is the correct engineering answer at this scale; introducing orchestration infrastructure to *demonstrate* orchestration would be the exact over-engineering the audience screens against. `TECH_SPEC.md` §3.4 records this as a deliberate decision with its rationale, so that the absence reads as judgment rather than ignorance.

### 3.1 Making the pipeline visible

The product must *show* that this is a workflow. One persistent element does the work:

**The run strip** — a horizontal band of eight stage chips at the top of every result view:

```
 INGEST ✓   VALIDATE ✓   TRANSFORM ✓   ANALYZE ✓   MANDATE ⚠   OPTIMIZE ✓   COMPARE ✓   EXPLAIN ✓
 analysis 8f3c1a · result d41e77 · exec 01J9XQ… · as-of 2026-08-14 · 1,258 obs · 9 assets
```

On the failure path the same strip renders:

```
 INGEST ✓   VALIDATE ✗   TRANSFORM ·   ANALYZE ·   MANDATE ·   OPTIMIZE ·   COMPARE ·   EXPLAIN ·
 analysis c02e91 · exec 01J9XR… · HALTED AT VALIDATE · 2 checks failed · no analytics produced
```

Note that a halted run has an `analysis_fingerprint` and an `execution_id` but **no `result_digest`** — there is no analytical result to digest. See §7.

This single element is the cheapest credible demonstration that the system is a pipeline. It costs one template partial and it is understood in about three seconds.

---

## 4. User-visible capabilities

Five screens. No more.

### S1 — Start a run
Choose a stored example portfolio or upload a CSV; choose a mandate (a small set of named, human-readable rule sets); optionally set the as-of date. Submit.

*Deliberately: no wizard, no settings panel, no account.*

### S2 — Run result *(the primary screen)*
Top to bottom:
1. **Run strip** (§3.1).
2. **Data & provenance ribbon** — source, adjustment convention, as-of, observation count, window, per-check status summary, and any flagged asset **named explicitly**, with its available history.
3. **Written explanation** — the deterministic, ordered statements of what the run found and what it recommends. *Placed high on the page deliberately: it is what the 60-second test measures.*
4. **Current vs proposed** — side-by-side weights, expected return, volatility, Sharpe, effective N, and **risk contribution vs weight** for each holding.
5. **Trade list and turnover** — the trades required, one-way turnover, and (MVP B) estimated transaction cost.
6. **Mandate compliance** — every rule, its limit, the measured value, and PASS/BREACH, for both current and proposed.
7. **Efficient Frontier** *(A+)* — secondary explanatory visual (§5).
8. *(MVP B)* **Historical stress** — current and proposed through one named window, on the same basis.
9. **Assumptions & limitations** — visible on the page, not buried in a document.
10. **Run record** — the manifest, viewable and downloadable.

### S3 — Failure result
The run strip halted, the failing stage expanded, each failed check with its measured value and threshold, and a plain-English statement of what is required to proceed. **No analytics, no charts, no partial numbers.**

### S4 — Methodology
Conventions, estimators, the optimizer, the cost model, and the limitations register. Static content; seeded from V1's `EFFICIENT_FRONTIER_EXPLAINED.md`, corrected.

### S5 — About / V1 → V2
What the first version got wrong, measured, and how this version makes each failure impossible. Sourced directly from `V1_AUDIT.md`.

---

## 5. Efficient Frontier — A+ secondary explanatory visualization

**Scope level: A+. Not required for Application Ready.** If it is not ready when the gate criteria are met, **ship without it and begin it immediately after applications go out.** This is a standing instruction, not a fallback.

### 5.1 What it must show

| Element | Requirement |
|---|---|
| **Mandate-constrained opportunity set** | A curve produced by repeated numerical optimization under the mandate's constraints |
| **Opportunity set without mandate rules** | The same, with mandate rules removed (long-only and fully-invested retained) |
| **Current portfolio** | Plotted as a distinct marker |
| **Proposed portfolio** | Plotted as a distinct marker, on the constrained curve |

### 5.2 Hard requirements

1. **Numerical optimization only.** Each frontier point is a constrained minimum-variance solve at a target return. **No random portfolio sampling. No Monte Carlo cloud.** This is a direct repair of `V1_AUDIT.md` §2.1, where random sampling was labelled "Efficient Frontier" and left 4.7% of Sharpe on the table.
2. **One return convention, everywhere.** Every plotted point — both curves, current, proposed — uses the identical expected-return definition and the identical covariance matrix object. See §7. This is the direct repair of the defect that displaced V1's portfolio marker by 78% of the plotted y-range.
3. **Honest labels.** The upper curve is labelled *"No mandate constraints (long-only, fully invested)"* — **not** "unconstrained", which would be false. `V1_AUDIT.md` catalogued eight misleading UI labels; this specification does not add a ninth.
4. **No click-to-explore.** Explicitly excluded. Hover tooltips only. V1's advertised click handler was 73 lines of unreachable code.

### 5.3 What the chart exists to say

> **Mathematically optimal and practically investable are not necessarily the same thing.**

The two curves make this visible without a caption: **over the risk range where both curves exist, the mandate-constrained curve sits at or below the no-mandate curve, and the vertical gap between them is the cost of the mandate.**

*(Note the wording: "no-mandate", never "unconstrained" — both curves are constrained to long-only and fully invested. The same precision applies to the chart labels in §5.2 and to the test in `TECH_SPEC.md` §7, which is a tolerance-aware comparison over the shared feasible range rather than a point-by-point claim.)*

That gap is quantified in one deterministic sentence beneath the chart — **subject to a strict comparability rule.**

**Comparability rule.** The mandate cost is computed only at a risk level σ lying inside the **common feasible risk range of both curves**. No extrapolation beyond either curve's solved range, ever. Full definition in `TECH_SPEC.md` §5.3.

- **When σ_current is inside the common range:**
  > *"At your current risk level of 11.4%, the mandate's 25% position cap costs 34 bps of expected annual return. The proposed portfolio captures 89% of the improvement available without the cap, while remaining fully compliant."*
- **When σ_current is outside the common range**, the system says so plainly rather than extrapolating:
  > *"Your current portfolio's risk level (6.2%) lies below the range where both opportunity sets can be compared (8.1%–19.4%), so no mandate cost is reported at that risk level. At 8.1%, the lowest comparable level, the mandate costs 21 bps."*

**INFERENCE:** this sentence is probably the highest-value output of the entire secondary feature. The chart makes the idea visible; the sentence makes it quotable in an interview. Declining to extrapolate — and saying so — is itself part of the signal.

### 5.4 Effort control

The second curve is the same solver called with a different constraint set — genuinely marginal effort. **If it turns out not to be marginal, ship one curve (constrained) plus the two portfolio markers and move on.** A single constrained frontier with current and proposed plotted on it still carries most of the message.

---

## 6. The demonstration paths

Three fixtures, each a **first-class, permanently available demo route**, reachable in one click from S1.

### 6.1 HAPPY PATH — `sample-balanced`

A valid nine-asset portfolio that **breaches its mandate**, so there is a genuine reason to rebalance.

Sequence: all eight stages execute → `CHECK MANDATE` returns `WARN` with named breaches → `OPTIMIZE` produces a compliant portfolio → `COMPARE` quantifies the change → `EXPLAIN` states it.

**A mandate breach is not a pipeline failure.** A breaching current portfolio is the *interesting* case — it is why the run exists. The system distinguishes "the analysis found a problem with the portfolio" from "the analysis could not be trusted." Conflating them is a common design error and the distinction is worth being explicit about.

### 6.2 PRIMARY FAILURE PATH — `sample-broken-data`

**This is the primary interview demonstration: *valid request + untrustworthy data → system refuses to calculate.***

The file must be **syntactically valid at `INGEST`** so that the run reaches `VALIDATE` and fails there. It therefore contains **no** duplicate tickers, **no** malformed weights, and a plausible weight total — those are `INGEST` failures and belong to a different fixture (§6.3).

Sequence: `INGEST` `PASS` → `VALIDATE` `FAIL` → the remaining six stages `NOT_RUN` → S3 renders.

The fixture trips **more than one class of market-data check** so the failure report is substantive:

| Condition | Check class |
|---|---|
| One ticker that does not resolve with the price provider | Unresolved security |
| One ticker with insufficient usable history relative to the minimum-observation threshold | Insufficient history |
| One ticker with a missing-observation / gap condition beyond the FAIL threshold | Unacceptable data gap |

**All three are market/data failures reachable only after a successful ingest.** Note that "insufficient history" is decided by the coverage and minimum-observation thresholds (§`TECH_SPEC.md` §4 STAGE 2), not by inception date alone — see §6.4.

### 6.3 SECONDARY FAILURE PATH — `sample-bad-input`

A malformed file that fails at the first stage, demonstrating that input validation and data validation are distinct concerns handled at distinct stages.

Sequence: `INGEST` `FAIL` → all seven downstream stages `NOT_RUN`.

Contains: duplicate tickers, and a weight total outside the acceptable range.

**Secondary, not primary.** It is a useful second click, but the interview demonstration is `sample-broken-data`: a well-formed request that the system nonetheless refuses because the *data* cannot be trusted. That is the harder and more interesting judgment, and it is the one that maps to the highest-recurrence market problem.

### 6.4 What the failure paths prove, and why they are in scope

`V1_AUDIT.md` established that V1's data layer deleted a 20%-weight asset from a single missing observation, silently renormalised the remaining weights, and displayed the result labelled *"Your Current Portfolio."*

The failure paths demonstrate that this class of failure is now structurally impossible: **the system either analyses the portfolio it was given, or it refuses and says why.** It never silently analyses a different portfolio.

This is the cheapest available demonstration of engineering judgment in the entire product, and it maps to the highest-recurrence market problem (data quality and defensibility, 8 independent organizations).

### 6.5 The non-negotiable invariant

> **No asset is ever silently dropped, substituted, or reweighted.**
> Every adjustment to the input is either surfaced as a `WARN` naming the asset and the reason, or is a `FAIL`.

This invariant is asserted by test, stated in the methodology, and visible in the run record. It is the single most important behavioural commitment in this specification.

**Corollary on history coverage.** A security whose inception date falls inside the requested lookback window does **not** automatically fail. The system reports its inception and available history, and the `PASS`/`WARN`/`FAIL` decision is made against explicit coverage and minimum-observation thresholds. Whatever the outcome, the security is never silently dropped.

---

## 7. Identity, determinism and conventions

### 7.1 Three identifiers, three different jobs

A run record contains operational metadata — wall-clock timestamps, retrieval times, cache age, stage durations — which is **inherently non-reproducible**. The system therefore does not claim that two executions produce byte-identical run records. It makes a narrower and truthful claim, expressed through three distinct identifiers:

| Identifier | Derived from | Deterministic? |
|---|---|---|
| **`analysis_fingerprint`** | Semantic inputs only: portfolio, mandate (id + rule digest), as-of date, lookback, config version, code version, seed | **Yes** — identical semantic inputs give an identical fingerprint |
| **`execution_id`** | Unique per actual execution | **No, by design** — two runs of the same analysis are two distinct executions |
| **`result_digest`** | Canonical analytical outputs only, **excluding** all operational metadata | **Yes** — identical semantic inputs give an identical digest |

**The golden determinism claim, stated precisely:**

> Same semantic input → same `analysis_fingerprint` → same `result_digest` → same canonical analytical result.
> Operational metadata (timestamps, retrieval time, cache age, durations) is excluded from `result_digest` and is expected to differ between executions.

A halted run has an `analysis_fingerprint` and an `execution_id` but **no `result_digest`**, because it produced no analytical result.

**A useful property that falls out of this design at no extra cost.** Two executions sharing an `analysis_fingerprint` but differing in `result_digest` mean the underlying market data changed between them — an upstream revision, a corrected price, a changed adjustment. That is a real and desirable signal, not a bug. The system does not act on it, but the two hashes make it observable, and the methodology page says so.

### 7.2 Conventions

Stated here because a convention mismatch was V1's most visible defect. Full register in `TECH_SPEC.md` §2.

| Convention | Decision |
|---|---|
| **Expected return** (everything on the risk/return plane, and the optimizer's objective) | **Arithmetic annualised** — mean of daily simple returns × 252 |
| **Realized CAGR** | Computed and displayed as a **backward-looking statistic only**, clearly labelled, **never plotted on the frontier axes** |
| Risk | Annualised volatility, √(wᵀΣw) with Σ annualised by 252 |
| Covariance estimator | Ledoit-Wolf shrinkage, annualised |
| Rebalancing convention | Stated explicitly wherever a return is compounded |
| Risk-free rate | Configuration value, displayed with the Sharpe ratio |
| Turnover | One-way, ½·Σ\|Δw\|, with the convention stated next to the number |

**Why arithmetic expected return is the plane's convention.** Portfolio arithmetic return is exactly linear in weights (μₚ = wᵀμ), so the current portfolio, the proposed portfolio and every frontier point are computed identically and are genuinely comparable. Geometric/CAGR returns are *not* linear in weights — which is precisely why V1's `Σ wᵢ·CAGRᵢ` was wrong. Reporting realized CAGR separately, correctly labelled, demonstrates that the distinction is understood rather than avoided.

---

## 8. APPLICATION READY — the gate

Ship and begin applying when **all seven** are true. Not six.

1. A live URL runs the happy path end-to-end with no manual steps.
2. `sample-broken-data` visibly halts at `VALIDATE`, produces no analytics, and names each failed check with its measured value and threshold.
3. The written explanation states a true, specific finding about the example portfolio in plain English.
4. CI is green, containing at least one financial assertion against a hand-computed reference **and** the golden determinism test.
5. The run record is viewable and downloadable, and two executions of the same semantic input produce an identical `analysis_fingerprint` and an identical `result_digest`.
6. The README claims nothing untrue and contains a stated limitations section.
7. The mandate compliance table renders for both current and proposed portfolios.

**The Efficient Frontier is not on this list** — it is scope level A+ (§2).

Criterion 6 is not a formality. `V1_AUDIT.md` found the previous README to be the highest-severity item in that repository; shipping with an overclaiming README would reproduce the exact failure the project is meant to demonstrate learning from. **Until criterion 6 is true, applying is net-negative.**

---

## 9. Acceptance criteria

| # | Criterion | Verified by |
|---|---|---|
| AC-1 | Every stage reports `PASS`/`WARN`/`FAIL`; every stage downstream of a `FAIL` reports `NOT_RUN` | Failure-path test |
| AC-2 | No asset is silently dropped, substituted or reweighted under any input | Dedicated invariant test |
| AC-3 | Two executions of the same semantic input produce an identical `analysis_fingerprint` and an identical `result_digest`, and identical canonical analytical results. Operational metadata is excluded from `result_digest` and may differ | Golden determinism test |
| AC-4 | Portfolio expected return, volatility and Sharpe match hand-computed references | Unit tests |
| AC-5 | Risk contributions sum to total portfolio volatility within tolerance | Internal-consistency test |
| AC-6 | The proposed portfolio satisfies every mandate rule, verified after solving | Post-solve verification |
| AC-7 | Every point on the risk/return plane derives from the same μ and Σ objects | Convention-identity test |
| AC-8 | A mandate that is contradictory within the supported rule grammar is reported as infeasible **naming the contradicting rules**. Any other solver infeasibility is reported as `MANDATE INFEASIBLE — NO COMPLIANT PORTFOLIO FOUND` with the active rules listed. **No mandate rule is ever silently relaxed or discarded** | Infeasibility tests |
| AC-9 | Every number displayed carries its convention label | Template review |
| AC-10 | Domain package imports no web framework and no market-data library | Import-boundary test |
| AC-11 | A security whose inception falls inside the lookback is reported with its available history, and its `PASS`/`WARN`/`FAIL` outcome follows the configured coverage and minimum-observation thresholds — never an automatic failure and never a silent drop | Coverage-threshold tests |
| AC-12 *(A+)* | The mandate cost is computed only where both frontier curves are feasible; outside that range the system states the limitation instead of extrapolating | Frontier comparability test |

AC-10 is enforced by test, not by convention. It is what keeps the domain engine framework-independent and makes future JSON endpoints or a React client additive rather than a rewrite.

---

## 10. Explicitly out of scope

**Cut in `FEATURE_ROI_MATRIX.md`, and staying cut:** performance attribution · correlation heatmap · Monte Carlo portfolio sampling · LLM-generated explanations · production-monitoring dashboard · data-quality dashboard page · scenario-builder UI · real-time data · user accounts · database · multi-tenancy.

**Excluded by the refinements:** click-to-explore on the frontier · Monte Carlo portfolio cloud · Airflow / Kafka / Celery / queues / brokers.

**Not promised:** identification of the mathematically minimal conflicting subset of mandate rules. Deterministic contradiction detection is provided only where the supported rule grammar makes it exact; beyond that the system reports infeasibility honestly and lists the active rules.

**Deferred to MVP C:** group and asset-class constraints · hard turnover constraint · hypothetical shock scenarios · maximum drawdown · VaR/CVaR · additional stress windows.

**Frontend restraint (standing instruction).** No React, no SPA, no client-side state management before Application Ready. Server-rendered HTML; browser JavaScript only where genuinely required — in practice, the A+ Efficient Frontier chart. `FEATURE_ROI_MATRIX.md` scored frontend as the worst signal-to-effort item in the entire matrix, and V1 spent 1,153 lines of dashboard on top of incorrect arithmetic. **Invert that ratio.**

---

## 11. The 60-second story

> *"Give it a portfolio and a mandate. It runs eight stages and shows you every one. It retrieves and validates the market data before computing anything, and refuses to proceed if that data can't be trusted — watch: this file is perfectly well-formed, but one ticker doesn't resolve and another doesn't have enough history, so the run stops at VALIDATE and tells you exactly which checks failed and by how much. On a good file, it finds your 8% gold position is contributing 31% of your risk and your 34% equity position breaches the 25% cap. It proposes a compliant portfolio, tells you the eleven trades required, that it means turning over 41% of the book — and writes you a paragraph explaining why. Every run has a fingerprint: the same inputs give the same answer, and you can prove it."*

**Against the five-part comprehension test:** the problem is rebalancing under a mandate ①; the input is holdings plus a mandate ②; the finding is the risk concentration and the breach ③; the decision is the trade list ④; and it is more than a dashboard because it is a gated, reproducible run that refuses untrustworthy data and shows its work ⑤.
