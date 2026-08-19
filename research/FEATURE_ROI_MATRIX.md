# FEATURE_ROI_MATRIX.md — Capability Scoring and MVP Options

**Project:** Portfolio Decision Engine
**Date:** 2026-08-18
**Inputs:** `research/TARGET_ROLES.md` · `research/TARGET_PROBLEMS.md` · `research/V1_AUDIT.md`
**Overriding objective:** MAXIMUM HIRING SIGNAL / MINIMUM TIME TO APPLICATION.

**Purpose.** Find the smallest set of capabilities that creates the strongest evidence of six things: understanding an investment problem, translating it into software, implementing correct financial logic, handling imperfect data, testing and validating the system, and producing output a decision-maker understands.

**Out of scope:** architecture, code, further job-market research.

---

## 0. Scoring definitions

Nine dimensions, each 1–5. **Direction matters and is not uniform** — A–F are *benefits* (higher is better), G–I are *costs* (higher is worse).

| Dim | Meaning | 1 | 5 |
|---|---|---|---|
| **A** | Target-market relevance (recurrence in `TARGET_PROBLEMS.md`) | named by ~1 org | named by 7–8 independent orgs |
| **B** | Software-engineering signal (judgment beyond coding) | any competent coder does this | reveals real systems judgment |
| **C** | Finance / domain signal | no domain content | proves investment-workflow understanding |
| **D** | 60-second demo value | invisible | understood at a glance |
| **E** | Differentiation — **inverted from the prompt's phrasing** | ubiquitous in candidate projects | rare; few candidates have it |
| **F** | Reuse advantage from V1 | nothing reusable | V1 materially reduces the work |
| **G** | Implementation effort ⚠️cost | trivial | substantial |
| **H** | Correctness / model-risk complexity ⚠️cost | hard to get wrong | easy to implement misleadingly |
| **I** | Dependency cost ⚠️cost | standalone | needs significant scaffolding first |

**Composites shown for orientation only.**
`SIGNAL = A+B+C+D+E` (max 25) · `COST = G+H+I` (max 15).

> **The VERDICT column is professional judgment, not arithmetic.** Section 3 lists every case where I deliberately overrode the composite, and why. Two capabilities score highly and are still cut; two score modestly and are still recommended.

**Persona weighting applied throughout** (per your override): 40% investment-technology/SWE · 30% quant research/portfolio analytics · 20% PM/decision-maker · 10% recruiter/executive.

---

## 1. THE MATRIX

Capabilities marked ★ were **added by me** because `TARGET_PROBLEMS.md` or `V1_AUDIT.md` supplies direct evidence for them; the rest are from your list.

### 1.1 Data / Reliability

| # | Capability | A | B | C | D | E | F | G | H | I | SIG | COST | VERDICT |
|---|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|---|
| 1 | Data provenance / as-of information | 5 | 4 | 4 | 4 | 5 | 2 | 2 | 2 | 1 | **22** | 5 | **QUICK WIN** |
| 2 | Missing-data validation (explicit + reported) | 5 | 5 | 4 | 4 | 5 | 1 | 2 | 2 | 1 | **23** | 5 | **QUICK WIN** |
| 3 | Invalid / duplicate ticker handling | 3 | 3 | 2 | 2 | 4 | 1 | 1 | 1 | 1 | 14 | 3 | QUICK WIN *(bundle with #2)* |
| 4 | Data-quality status / gate | 5 | 5 | 4 | 5 | 5 | 1 | 2 | 2 | 2 | **24** | 6 | **HERO** |
| 5 | Reproducible run (seed + pinned as-of) | 5 | 5 | 4 | 3 | 5 | 1 | 2 | 2 | 2 | **22** | 6 | **FOUNDATIONAL★** |
| 6 | Structured logging | 4 | 4 | 1 | 1 | 3 | 1 | 1 | 1 | 1 | 13 | 3 | FOUNDATIONAL *(invisible)* |
| 7 | Run manifest | 4 | 5 | 3 | 4 | 5 | 1 | 2 | 1 | 3 | **21** | 6 | FOUNDATIONAL → QUICK WIN |
| 8 | Automated financial tests | 5 | 5 | 5 | 2 | 5 | 3 | 2 | 1 | 1 | **22** | 4 | **HERO** *(as artifact)* |
| 9 | CI | 3 | 4 | 1 | 3 | 4 | 1 | 1 | 1 | 2 | 15 | 4 | QUICK WIN *(after #8)* |
| ★10 | Golden-file determinism test | 5 | 5 | 3 | 2 | 5 | 2 | 1 | 1 | 1 | **20** | 3 | **QUICK WIN** |

### 1.2 Portfolio analysis

| # | Capability | A | B | C | D | E | F | G | H | I | SIG | COST | VERDICT |
|---|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|---|
| 11 | Allocation analysis | 2 | 1 | 1 | 3 | 1 | 4 | 1 | 1 | 1 | 8 | 3 | FOUNDATIONAL *(minimal)* |
| 12 | Concentration analysis (HHI / effective N) | 3 | 2 | 4 | 4 | 4 | 2 | 1 | 2 | 1 | 17 | 4 | **QUICK WIN** |
| 13 | Risk contribution / decomposition | 5 | 4 | 5 | 5 | 5 | 3 | 2 | 3 | 2 | **24** | 7 | **HERO** |
| 14 | Maximum drawdown | 3 | 1 | 3 | 4 | 2 | 2 | 1 | 2 | 1 | 13 | 4 | QUICK WIN *(low priority)* |
| 15 | VaR / CVaR | 3 | 2 | 3 | 3 | 2 | 1 | 1 | **4** | 1 | 13 | 6 | **DEFER** |
| 16 | Correlation matrix / heatmap | 2 | 1 | 2 | 3 | **1** | 3 | 1 | 1 | 1 | 9 | 3 | **DO NOT BUILD** |

### 1.3 Portfolio construction

| # | Capability | A | B | C | D | E | F | G | H | I | SIG | COST | VERDICT |
|---|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|---|
| 17 | Real numerical optimizer (SLSQP/cvxpy) | 4 | 4 | 4 | 2 | 3 | 3 | 2 | 3 | 1 | 17 | 6 | **FOUNDATIONAL** *(enabler)* |
| 18 | Maximum-Sharpe objective | 3 | 1 | 2 | 3 | **1** | 4 | 1 | 3 | 2 | 10 | 6 | FOUNDATIONAL *(never headline)* |
| 19 | Minimum-volatility objective | 3 | 1 | 2 | 3 | **1** | 4 | 1 | 2 | 2 | 10 | 5 | FOUNDATIONAL *(never headline)* |
| 20 | Position constraints (min/max per holding) | 5 | 4 | 5 | 5 | 5 | 1 | 2 | 2 | 3 | **24** | 7 | **HERO** |
| 21 | Group / asset-class constraints | 4 | 4 | 5 | 4 | 5 | 1 | 2 | 3 | 4 | **22** | 9 | STRONG → **MVP C** |
| 22 | Transaction costs | 5 | 4 | 5 | 4 | 5 | 1 | 2 | 3 | 3 | **23** | 8 | **HERO** |
| 23 | Turnover calculation | 5 | 2 | 5 | 5 | 5 | 1 | **1** | 2 | 2 | **22** | 5 | **HERO / QUICK WIN** |
| 24 | Turnover penalty (in objective) | 4 | 5 | 5 | 4 | 5 | 1 | 1 | 3 | 3 | **23** | 7 | **QUICK WIN** *(after #22)* |
| 25 | Turnover hard constraint | 4 | 5 | 5 | 3 | 5 | 1 | 2 | 4 | 4 | 22 | 10 | DEFER → **MVP C** |
| 26 | Investment-guideline monitoring | 5 | 4 | 5 | 5 | 5 | 1 | 2 | 2 | 3 | **24** | 7 | **HERO** |
| ★27 | Covariance shrinkage (Ledoit-Wolf) | 3 | 3 | 4 | 1 | 4 | 3 | 1 | 3 | 2 | 15 | 6 | QUICK WIN *(invisible)* |

### 1.4 Decision communication

| # | Capability | A | B | C | D | E | F | G | H | I | SIG | COST | VERDICT |
|---|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|---|
| 28 | Current-vs-proposed comparison | 5 | 3 | 5 | 5 | 4 | 1 | 2 | 2 | 2 | **22** | 6 | **HERO** |
| 29 | Weight-difference / trade-list view | 5 | 2 | 5 | 5 | 5 | 1 | **1** | 1 | 2 | **22** | 4 | **HERO / QUICK WIN** |
| 30 | Deterministic written explanation | 5 | 4 | 5 | 5 | 5 | 2 | 3 | 3 | 4 | **24** | 10 | **HERO** |
| 31 | Assumptions / limitations | 5 | 3 | 5 | 4 | 5 | 2 | **1** | 1 | 1 | **22** | 3 | **QUICK WIN** ⭐ |
| 32 | Methodology documentation | 4 | 2 | 5 | 3 | 4 | **4** | 2 | 1 | 1 | 18 | 4 | **QUICK WIN** |
| 33 | Performance attribution | 5 | 3 | 5 | 3 | 4 | 1 | **5** | **5** | **5** | 20 | **15** | **DO NOT BUILD** |
| ★34 | "V1 → V2: what I got wrong" writeup | 4 | 4 | 5 | 5 | 5 | **5** | **1** | 1 | 1 | **23** | 3 | **QUICK WIN** ⭐⭐ |

### 1.5 Scenarios

| # | Capability | A | B | C | D | E | F | G | H | I | SIG | COST | VERDICT |
|---|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|---|
| 35 | Historical stress scenario | 5 | 3 | 5 | 5 | 4 | 2 | 2 | 3 | 2 | **22** | 7 | **HERO** *(MVP B)* |
| 36 | Hypothetical shock scenario | 4 | 3 | 4 | 4 | 4 | 1 | 2 | **4** | 3 | 19 | 9 | DEFER → **MVP C** |
| 37 | Comparable base-vs-stress output | 5 | 3 | 4 | 5 | 4 | 1 | **1** | 2 | 3 | **21** | 6 | QUICK WIN *(after #35)* |

### 1.6 Software engineering

| # | Capability | A | B | C | D | E | F | G | H | I | SIG | COST | VERDICT |
|---|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|---|
| 38 | Domain logic separated from UI | 5 | 5 | 2 | 2 | 4 | 2 | 2 | 1 | 1 | 18 | 4 | **FOUNDATIONAL** *(non-negotiable)* |
| 39 | API boundary | 3 | 5 | 1 | 3 | 4 | 1 | 3 | 1 | 3 | 16 | 7 | STRONG → **MVP B** |
| 40 | Typed request/response schemas | 4 | 5 | 3 | 3 | 4 | 1 | **1** | 1 | 2 | 19 | 4 | **QUICK WIN** *(after #39)* |
| 41 | Configuration | 3 | 3 | 2 | 2 | 3 | 1 | 1 | 1 | 1 | 13 | 3 | FOUNDATIONAL |
| 42 | Controlled error handling | 4 | 5 | 3 | 3 | 4 | 1 | 2 | 1 | 2 | 19 | 5 | **FOUNDATIONAL** |
| 43 | Deployment (live URL) | 3 | 3 | 1 | **5** | 3 | 1 | 2 | 1 | 3 | 15 | 6 | **QUICK WIN** |
| 44 | Frontend UI | 3 | 3 | 1 | **5** | **1** | 2 | **4** | 2 | 3 | 13 | 9 | NECESSARY — **ruthlessly minimal** |

---

## 2. Cheapest credible implementation of each market signal

Your discipline note is the most important constraint in this document: *do not add a visible feature merely because the market mentions the underlying problem.* Below, for each market problem, the cheapest thing that genuinely satisfies it — and the expensive trap it invites.

| Market problem (orgs) | ❌ The trap | ✅ Cheapest credible implementation |
|---|---|---|
| **P1 — research-to-production reliability** (7) | A production-monitoring dashboard. Airflow. Alerting. A "system health" page. | **A seeded, as-of-pinned run + a one-line run manifest + one golden-file test asserting identical inputs give identical output + a green CI badge.** Nothing user-facing beyond one line of text. |
| **P2 — data quality / defensibility** (8) | A data-quality dashboard page. Great Expectations. A lineage graph UI. | **A small check registry returning PASS/WARN/FAIL, rendered as one status ribbon, that BLOCKS on FAIL.** The judgment is in blocking, not in visualising. |
| **P3 — constrained, cost-aware construction** (6) | A full factor risk model. Multi-period optimization. A constraint-builder UI. | **SLSQP with position bounds + a linear transaction-cost/turnover term + constraints declared in a small config file.** |
| **P4 — attribution / explaining what changed** (7) | Brinson multi-period performance attribution with benchmark ingestion. | **Risk contribution + weight diff + a deterministic template explanation.** Delivers most of the "decompose a number and say what it means" signal at ~15% of the cost. |
| **P5 — scenario / stress** (7) | A scenario-builder UI. A factor shock engine. Monte Carlo VaR. | **One hardcoded, well-chosen historical window replayed over current *and* proposed weights, side by side.** |
| **Cross-cutting — translation** (8) | An architecture diagram in the README. | **One constraint-rule object consumed by both the optimizer and the compliance check.** A reviewer who notices this learns more than any diagram conveys. |

**The single best structural idea in this matrix:** capabilities #20 (position constraints) and #26 (guideline monitoring) should share one rule definition. The same object that bounds the optimizer also evaluates PASS/BREACH against the current portfolio. That is one artifact proving business-rule modelling, optimization, and compliance monitoring simultaneously — and it is the cheapest available demonstration of the cross-cutting translation thesis.

---

## 3. Where I overrode the arithmetic

Per your instruction not to trust a formula mechanically. Six deliberate overrides:

**① Performance attribution (#33) — SIGNAL 20, and I am cutting it.**
A=5, C=5. On signal alone it belongs in the MVP. But it is the only capability scoring **G=5, H=5 and I=5 simultaneously**. It needs benchmark data, a group taxonomy, holdings history, and multi-period linking — and multi-period linking is where attribution implementations are most often subtly wrong. **For this audience, a wrong attribution is worse than no attribution**, because attribution is exactly what CC&L, BCI, PSP and Nicola would check. Risk decomposition (#13) delivers the same class of signal — "here is what this number is made of" — at roughly a sixth of the cost and a fraction of the model risk. **DO NOT BUILD.**

**② Correlation heatmap (#16) — cheap, pretty, and I am cutting it.**
G=1, D=3. But E=1: the correlation heatmap is *the* visual cliché of this project category. Including it signals membership in the group of candidates you are trying to differentiate from. Correlation is already inside the covariance matrix and is expressed more usefully by risk decomposition, which says something a heatmap cannot: *this 8% position is contributing 31% of your risk.* **DO NOT BUILD.**

**③ Max-Sharpe and min-volatility (#18, #19) — SIGNAL 10, and I am keeping them.**
E=1 (every project has them). Their value is not differentiation; it is **absence-cost**. A portfolio tool without them looks incomplete, and G=1 with F=4 means V1 makes them nearly free. Keep them as two objectives among several. **Never headline them, and never call the sampled cloud an "efficient frontier"** — V1's mislabel.

**④ VaR / CVaR (#15) — cheap to compute, and I am deferring it.**
G=1. But H=4: horizon, confidence level, historical-vs-parametric, and scaling conventions are all easy to state misleadingly, and V1's README already claimed VaR that did not exist. Shipping a VaR figure without a rigorously stated method would repeat the exact credibility failure the audit identified. **DEFER to MVP C, and only with the method and its limits stated on screen.**

**⑤ "V1 → V2 writeup" (#34) — not on your candidate list, and I am promoting it to a top-tier quick win.**
F=5 (it is `V1_AUDIT.md`, already written), G=1, D=5, E=5. It costs about an hour and it is the most direct available evidence of the calibration this audience screens for. The audit found that V1's self-assessed "⭐⭐⭐⭐⭐ Expert" claims were the highest-severity item in the repository; a public, specific "here is what I got wrong and how V2 prevents it" is the exact inverse signal. **This is arguably the highest signal-per-hour item in the entire matrix.**

**⑥ Frontend UI (#44) — SIGNAL 13, and it is still mandatory.**
E=1, G=4 — the worst ratio in the matrix. But D=5 and without it nothing else is visible. The override is on *scope, not inclusion*: V1 spent 1,153 lines of UI over incorrect arithmetic. **Invert that ratio.** Budget the UI at a small fraction of total effort and accept that it will look plain. Plain and correct beats animated and wrong for all four personas.

---

## 4. Classification

### QUICK WINS — high signal, low effort
*Do these regardless of which MVP is chosen.*

1. **#34 Assumptions/limitations + the V1→V2 writeup** — ~1–2 hours, reuses existing work, directly repairs the audit's highest-severity finding.
2. **#23 Turnover calculation** — one line (`½Σ|w_new − w_old|`), and "this recommendation requires trading 62% of the portfolio" is the most sobering single number you can put in front of a PM.
3. **#29 Weight-difference / trade list** — near-free once comparison exists; converts an analysis into a decision.
4. **#12 Concentration (effective N)** — one line; *"effective number of holdings: 3.2 of 9"* is a professional's metric, not a hobbyist's.
5. **#1 + #2 + #3 Provenance and missing-data reporting** — the direct repair of V1's worst bug.
6. **#10 Golden-file determinism test** — ~30 lines; a promise no notebook can make.
7. **#31 + #32 Limitations and methodology docs** — writing, not code; #32 reuses `EFFICIENT_FRONTIER_EXPLAINED.md`, the best asset in V1.
8. **#9 CI badge** — one YAML file; read in two seconds.
9. **#40 Typed schemas** — nearly free with FastAPI; the direct antidote to V1 claiming type hints while having zero.
10. **#27 Covariance shrinkage** — a one-line swap; lets the methodology doc say *"sample covariance is noisy at this sample size, so I use Ledoit-Wolf shrinkage"*, which is a strong domain tell for almost no effort.
11. **#24 Turnover penalty** — nearly free once transaction costs exist; they are the same term.

### FOUNDATIONAL — not flashy, required for credibility
- **#38 Domain logic separated from UI** — non-negotiable. This is the single structural difference between V2 and V1's global-state dashboard.
- **#5 Reproducible run** — same input, same advice. V1's most on-point defect.
- **#8 Automated financial tests** — V1 had zero and claimed four kinds.
- **#42 Controlled error handling** — fail loudly, never degrade silently into plausible wrong output.
- **#17 Real optimizer** — invisible itself, but the enabler for every construction hero.
- **#6 Logging**, **#41 Configuration**, **#11 Allocation analysis**, **#18/#19 Max-Sharpe & min-vol**, **#7 Run manifest**.

### HERO FEATURES — what the demo should be remembered for
Three, deliberately:

**H1 — "Your mandate changes the answer."**
*(#20 position constraints + #26 guideline monitoring + #17 optimizer, sharing one rule object)*
The unconstrained optimum puts 84% in one holding. The mandate caps any position at 25%. Here is what changes, here is which constraint binds, here is the compliance table. **This is the clearest possible demonstration that you know the difference between a textbook and a mandate** — and it is nearly free once the optimizer exists.

**H2 — "Here is what to do, what it costs, and why."**
*(#28 comparison + #29 trade list + #23 turnover + #22 transaction costs + #13 risk decomposition + #30 written explanation)*
Current vs proposed, side by side: weights, risk contribution, the trades required, turnover, estimated cost — and a written paragraph stating what changed and why. **This is the only capability cluster all four target personas care about**, and #13 carries the sharpest single insight available: *weight is not risk.*

**H3 — "And here is how it behaves when things go wrong."**
*(#35 historical stress + #37 comparable base-vs-stress + #4 data-quality gate)*
Two halves of the same idea: the portfolio under a real historical stress window, and the *system* under bad input. Feeding it a broken file and watching it refuse to produce a number is a stronger engineering moment than any chart.

### DEFER — useful, not required before applying
- **#21 Group/asset-class constraints** — strong, but marginal signal over #20 is smaller than marginal cost (I=4).
- **#25 Turnover hard constraint** — the penalty (#24) captures most of the signal.
- **#36 Hypothetical shock scenarios** — historical is cheaper and more defensible.
- **#15 VaR/CVaR** — only with method stated (see override ④).
- **#14 Maximum drawdown** — cheap garnish; add when convenient.
- **#39 API boundary** — high B for the 40% persona, but MVP A survives without it.

### DO NOT BUILD
- **#33 Performance attribution** — see override ①. The single most important cut in this document.
- **#16 Correlation heatmap** — see override ②.
- **Monte Carlo portfolio simulation** — V1's approach; strictly dominated by a real optimizer, and its main output was an unseeded recommendation.
- **A production-monitoring dashboard** — the trap P1 invites. Determinism and tests are the real answer.
- **A data-quality dashboard page** — the trap P2 invites. A ribbon and a gate are the real answer.
- **A scenario-builder UI** — the trap P5 invites. One well-chosen hardcoded window is the real answer.
- **Real-time / streaming data** — V1 claimed it; no target posting asks for it in this context.
- **User accounts, database, multi-tenancy** — pure cost, zero signal for this purpose.
- **LLM-generated explanations** — ⚠️ *Explicitly rejected.* An LLM explanation cannot be tested, cannot be reproduced, and cannot be defended in an interview. **Determinism is the signal here**; #30 must be a rule-driven template. Choosing determinism *over* an LLM, and being able to say why, is itself a strong judgment signal in 2026.

---

## 5. THREE MVP OPTIONS

Effort is expressed in **relative units where MVP A = 1.00**. An absolute-hours band is given as an **ASSUMPTION** — it depends entirely on your velocity and is not evidence.

---

### MVP A — ULTRA-FAST
**The smallest version you could credibly attach to an application.**

**User-visible capabilities**
1. Portfolio in (CSV upload or a stored example), with a **provenance + data-quality ribbon**: source, as-of date, observation count, assets excluded and why, PASS/WARN/FAIL — and it **refuses to produce numbers on FAIL**.
2. **Current portfolio analysis**: weights, concentration/effective-N, and **risk contribution vs weight**.
3. **Constrained optimization under a named mandate** — position bounds, with a panel showing which constraints bind and a PASS/BREACH guideline table.
4. **Current vs proposed, side by side** — weights, risk contribution, **turnover**, and a **trade list**.
5. **A written explanation** of what changed and why, generated deterministically.
6. **An assumptions & limitations panel**, visible in the app, not buried in a doc.
7. **A live deployed URL.**

**Underlying engineering capabilities**
Domain logic fully separated from UI · seeded, as-of-pinned deterministic runs · run manifest line · missing-data and invalid/duplicate-ticker handling that *reports* · structured logging · configuration file that doubles as the assumptions register · financial test suite with hand-verified reference values · golden-file determinism test · CI with a green badge · controlled error handling · covariance shrinkage · honest README + the V1→V2 writeup.

**What it proves**
All six target competencies, at minimum credible depth. Specifically: it understands a mandate (constraints), translates it to software (one rule object, two consumers), implements correct financial logic (tested against hand-computed references), handles imperfect data (reports and gates rather than silently dropping), validates itself (tests + determinism + CI), and produces output a PM can act on (trade list + turnover + written explanation).

**Estimated relative effort: 1.00** *(ASSUMPTION: ~25–35 focused hours)*

**Deliberately missing**
Transaction costs · scenarios/stress · API boundary · attribution · VaR/drawdown · group constraints · hypothetical shocks · any efficient-frontier chart.

**60-second story**
> *"You give it your portfolio. It tells you the data it used and refuses to proceed if that data is bad. It shows you that your 8% gold position is contributing 31% of your risk. It proposes a portfolio that respects your mandate's 25% position cap, tells you exactly which trades that requires and that it means turning over 41% of the book — and writes you a paragraph explaining why. Every run is reproducible and every number is tested."*

---

### MVP B — RECOMMENDED ⭐
**Best hiring-signal / effort balance. This is the recommendation.**

**Everything in A, plus:**

**User-visible**
8. **Transaction costs** — proposed portfolios carry an estimated cost of implementation, and the cost is stated as an assumption with its model.
9. **Turnover penalty in the objective** — the optimizer now trades off improvement against the cost of getting there, which is the actual professional problem.
10. **One historical stress scenario** — current and proposed portfolios replayed through a named real window, side by side, on the same basis.
11. **API documentation page** — auto-generated from typed schemas.

**Underlying**
FastAPI service boundary · Pydantic request/response schemas · the shared constraint-rule object formalised · scenario definitions in configuration rather than code.

**What it proves, beyond A**
Two things A cannot. First, **cost-awareness** — the single strongest domain tell in the construction block, named explicitly in CC&L's and BCI's postings. Second, that the analysis is a **service, not a screen**, which is what the 40%-weighted investment-technology persona is actually hiring for; the auto-generated API docs deliver that in five seconds of a reviewer's attention.

**Estimated relative effort: ~1.6×** *(ASSUMPTION: A + ~15–20 hours)*

**Deliberately missing**
Attribution · group/asset-class constraints · hypothetical shocks · hard turnover constraint · VaR/CVaR · drawdown · multiple scenario windows.

**⚠️ Scenario-window constraint (a real limitation, not a preference).**
A 5-year lookback from August 2026 spans roughly August 2021 → August 2026. That **includes the 2022 rate shock** and the August 2024 volatility episode, but **excludes COVID (Feb–Mar 2020) and the GFC entirely**. Two consequences: **(a)** the 2022 rate shock is the correct default scenario — it is in-window, recent, and unusually informative for any portfolio holding bonds, while most candidate projects reach reflexively for COVID; **(b)** if you want COVID you must extend the lookback to ≥7 years, which then makes **ETF inception dates a live data-quality problem** — several tickers in V1's sample portfolio will have partial history. That is not an obstacle; it is a free, authentic demonstration of capability #2, and worth using deliberately.

**60-second story**
> *"Same as A — and now it knows that getting there costs money. It won't recommend a 60% turnover trade for a 20 bps improvement, because transaction costs are in the objective. It shows you both portfolios through the 2022 rate shock. And all of it runs behind a documented API, because the analysis is a service, not a screen."*

---

### MVP C — STRONGER
**Only capabilities with clearly worthwhile marginal signal.**

**Everything in B, plus:**

**User-visible**
12. **Group / asset-class constraints** — "equities ≤ 60%", "no more than 30% in commodities". Where real mandates actually live.
13. **Hard turnover constraint** — "rebalance, but trade no more than 20% of the book."
14. **A hypothetical shock scenario** — "rates +200bp", "equities −20%", with the transmission assumption stated on screen.
15. **Maximum drawdown**, and **VaR/CVaR with method, horizon and confidence stated on the same line as the number.**
16. **A second historical window**, for comparability across regimes.

**Underlying**
A richer rule grammar (individual, group, and turnover rules in one schema) · scenario definitions extensible without code changes · feasibility handling when constraints conflict — *"your mandate as written admits no solution; here is the binding pair"* is a genuinely sophisticated moment.

**What it proves, beyond B**
That the constraint system is **general**, not hardcoded for a demo — the difference between a feature and a model. Infeasibility handling in particular is something almost no candidate project attempts and every real optimization system must do.

**Estimated relative effort: ~2.4×** *(ASSUMPTION: B + ~20–30 hours)*

**Deliberately missing**
Performance attribution (permanently — see override ①) · factor risk models · multi-period optimization · real-time data · anything with a database.

**60-second story**
> *"It takes a written mandate — position limits, asset-class ranges, a turnover budget — and finds the best portfolio that satisfies all of it. If the mandate is impossible it tells you which two rules conflict. Then it shows you how the result behaves in the 2022 rate shock and under a 200bp rate rise, with the assumptions stated. Every figure is tested, every run reproducible."*

---

## 6. ANSWERS

### 1. Which MVP if SPEED TO APPLICATION is the overriding constraint?

**Build toward MVP B. Start applying at the MVP A milestone.**

These are not in conflict, and treating them as one decision is the mistake to avoid. MVP A is a genuine shipping checkpoint, not a throwaway stage: deploy it, write the honest README, and **begin applying that week**. Then continue to B while applications are already in flight.

Do not choose A as your final target — it omits transaction costs, which is the strongest single domain tell available, and the API boundary, which is what the 40%-weighted persona is hiring for. Do not wait for B before applying — B's marginal capabilities improve an already-credible artifact, and every week held back is a week of applications not sent. **The deployed A milestone is worth more in your hand than B is on your laptop.**

### 2. At what exact milestone should you BEGIN APPLYING?

**When all five of these are simultaneously true — not four:**

1. **A live URL works end-to-end on one worked example**, from portfolio in to written explanation out, with no manual steps.
2. **A deliberately broken input is visibly refused** — the data-quality gate returns FAIL and no numbers are produced.
3. **The written explanation states a true, specific finding** about the example portfolio in plain English.
4. **CI is green**, and the suite contains at least one assertion of a financial figure against a hand-computed reference, plus the golden-file determinism test.
5. **The README claims nothing that is not true**, and contains a stated limitations section.

Item 5 is not a formality. `V1_AUDIT.md` established that V1's README was the highest-severity item in the repository; shipping V2 with an overclaiming README would reproduce the exact failure. **Until item 5 is true, applying is net-negative — the link costs you more than it gains.**

Note that none of the five requires a single additional *feature*. They require the features you have to be honest, tested, deployed, and legible.

### 3. If allowed only THREE user-visible capabilities

1. **Current vs proposed under a named mandate**, on one screen: weights, risk contribution, turnover, the trade list, and which constraints bind. *(#28+#29+#23+#13+#20+#26)* — This is the entire product in one view, and the only cluster all four personas share.
2. **The data-quality and provenance ribbon with a blocking gate.** *(#4+#1+#2)* — A ribbon, not a page. It costs almost no screen real estate and it is the fastest way to signal that you have thought about where numbers come from.
3. **The written explanation plus the limitations panel.** *(#30+#31)* — It states the finding, which is what the 60-second test actually measures, and stating limits alongside it is the professional-maturity signal that separates this from a student project.

### 4. If allowed only THREE invisible engineering capabilities

1. **A financial test suite with hand-verified reference values**, including the golden-file determinism test. *(#8+#10)* — The highest combined engineering-and-domain signal available. Testing financial logic proves you know what "correct" *means*, not just that the code runs.
2. **Reproducible runs — seed, pinned as-of date, run manifest.** *(#5+#7)* — Same input, same advice. Directly repairs V1's most on-point defect and directly answers the highest-recurrence market problem.
3. **Domain logic fully separated from UI, behind typed schemas.** *(#38+#40)* — The structural difference between V2 and V1's 1,153-line global-state dashboard, and the precondition for everything else being testable.

*(CI is the cheap wrapper that makes #1 visible; treat it as part of #1 rather than a fourth item.)*

### 5. What looks impressive but should be cut?

**Performance attribution.** It is the most tempting item on your candidate list: A=5, C=5, named by five independent organizations. And it is the only capability scoring maximum cost on all three cost dimensions — G=5, H=5, I=5. It needs benchmark ingestion, a group taxonomy, holdings history, and multi-period linking, and multi-period linking is precisely where attribution implementations go subtly wrong.

The decisive argument is asymmetric risk: **this is the one capability your target reviewers are most qualified to check.** CC&L, BCI, PSP and Nicola all name attribution explicitly. A wrong attribution in front of that audience is worse than no attribution, and worse than any other single mistake you could make. Risk decomposition (#13) delivers the same class of signal — *here is what this number is made of* — at roughly a sixth of the cost.

**Runners-up:** the correlation heatmap (the visual cliché of this project category — including it signals membership in the group you are differentiating from), Monte Carlo simulation (V1's approach, strictly dominated), and any LLM-generated explanation (untestable and irreproducible, which inverts the signal you are trying to send).

### 6. Cheapest capability that makes a reviewer think *"this person understands the difference between a notebook and a system"*

**The run manifest line, backed by the golden-file determinism test.**

One line of text under the result:

> `Prices: Yahoo Finance, split/dividend adjusted · as-of 2026-08-15 · 1,258 obs · 2021-08-16 → 2026-08-15 · 2 tickers excluded (see log) · seed 42 · config v3 · run 8f3c1a`

And one test asserting that the same portfolio with the same as-of date produces byte-identical output.

Together these cost perhaps two hours. They work because **a notebook cannot make that promise.** A notebook's output depends on when you ran it, which cells you re-ran, and what the RNG did. That line says: this is a *run*, it is identified, its inputs are pinned, its exclusions are disclosed, and it can be reproduced. An experienced reviewer reads it in three seconds and updates hard — and it is the precise inverse of V1, where two identical runs produced different recommendations and the "Last updated" indicator reported the application's start time rather than the data's as-of date.

**Runner-up, and nearly as cheap:** the data-quality gate refusing to produce numbers on bad input. Notebooks always produce output. Systems decline.

### 7. Which capabilities best repair V1's weaknesses *while* mapping to employer demands?

The strongest capabilities are the ones sitting in both columns at once. Ranked by the strength of that overlap:

| V1 defect (verified) | Capability that repairs it | Market problem (orgs) | Priority |
|---|---|---|---|
| `dropna(axis=1)` silently deleted a 20%-weight asset and renormalised the rest | #2 missing-data validation + #4 data-quality gate + #1 provenance | **P2 (8)** | **Highest** |
| No RNG seed — two identical runs gave different "optimal" portfolios | #5 reproducible run + #10 golden-file test + #7 manifest | **P1 (7)** | **Highest** |
| Two return definitions plotted on one axis; star displaced 78% of the y-range | #28 comparison built on a single stated basis + #8 tests asserting basis consistency | **P2 / P4** | **Highest** |
| `Σ wᵢ·CAGRᵢ` — wrong portfolio return, off 1.48pp | #8 financial tests vs hand-computed references | **P1 / P2** | **Highest** |
| Random sampling passed off as optimization; 4.7% of Sharpe forgone | #17 real optimizer + #20 position constraints + #22 transaction costs | **P3 (6)** | High |
| Zero tests, while the README claimed four kinds of testing | #8 tests + #9 CI badge | **P1 (7)** | High |
| Global mutable `app_state`; business logic inside Dash callbacks | #38 domain/UI separation + #39 API + #40 typed schemas | **Cross-cutting (8)** | High |
| Explained widgets, never findings; failed the 60-second test on 4 of 5 | #30 written explanation + #29 trade list + #13 risk decomposition | **P4 (7, all 4 personas)** | High |
| Fabricated OHLCV (`High = Close × 1.01`, `Volume = 1000000`) | #1 provenance + a standing rule that no derived series ships without a stated source | **P2 (8)** | High |
| README: 22 false claims and self-assessed "⭐⭐⭐⭐⭐ Expert" | #31 limitations + #32 methodology + #34 V1→V2 writeup | **Cross-cutting (8)** | **Highest / cheapest** |
| Advertised click handler with 73 unreachable lines | #42 controlled error handling + #44 minimal UI + #8 tests | **P1 (7)** | Medium |

**The pattern worth noticing.** Every one of V1's serious defects is a concrete instance of market Problem 1 or Problem 2 — the two problems named by the *most* independent organizations, and the two the original product hypothesis was silent about. The audit did not merely find bugs; **it independently rediscovered the market's top two problems from the inside.**

That gives V2 an argument no clean-slate project can make: *"Here is the first version. Here is what it got wrong, measured. Here is how the second version makes each of those failures impossible."* Every fix in the table above is simultaneously a repair and a market-aligned capability. **That convergence — not any individual feature — is the strongest asset this project has.**

---

## 7. What this document deliberately does not do

- **No architecture.** Module boundaries, framework choices, and data models are the next stage.
- **No code.**
- **No further market research.** Signal saturated at Step 1.
- **No absolute schedule.** Relative effort is judgment; the hour bands are flagged ASSUMPTION and should be replaced with your own estimate once you have built the first component.

**Next decision:** choose A / B / C, then design the architecture for the chosen scope.
