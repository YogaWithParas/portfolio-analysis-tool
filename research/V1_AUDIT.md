# V1_AUDIT.md — Audit of the Existing Portfolio Analysis Tool

**Repository audited:** https://github.com/YogaWithParas/portfolio-analysis-tool
**Commit:** `aa558ec` (HEAD of `main` at time of audit) · 15 commits total
**Audit date:** 2026-08-18
**Method:** repository cloned read-only to a scratch directory; every Python file read in full; financial logic independently re-implemented and numerically compared; dashboard control flow verified by AST analysis. **The existing application was not modified.**

**Question this audit answers:** *What can we reuse to reach an application-ready MVP fastest?*

**Out of scope, deliberately:** no V2 implementation, no architecture, no MVP feature selection. Feature ROI is the next stage.

---

## 0. Executive summary

The repository is **1,153 lines of dashboard + 558 lines of scripts + 983 lines of notebooks**, with **0 tests, 0 classes, 0 type hints, 0 logging statements, and 47 `print()` calls**.

Three findings dominate everything else:

1. **The application's headline interaction does not work.** The chart title says *"🎯 Interactive Efficient Frontier - Click Any Point!"* and a banner says *"Click on any point in the efficient frontier to analyze that portfolio allocation!"*. AST analysis proves the click handler contains an **unconditional `return` at line 688, leaving 73 lines of click-handling code (lines 692–764) unreachable**. Clicking the frontier always re-renders the current portfolio. Max Sharpe and Min Volatility click branches are also dead.

2. **The red "Your Portfolio" star is not comparable to the cloud it is plotted against.** `portfolio_metrics.py` returns a CAGR-basis return; `efficient_frontier.py` uses arithmetic mean × 252. Both are plotted on the same y-axis. On a controlled test portfolio the star is displaced by **2.60 percentage points of annual return — 78% of the entire plotted y-range**. Every visual comparison the app invites the user to make is invalid.

3. **The README claims capabilities that do not exist in the code**, including unit testing, logging, asynchronous programming, OOP, type hints, VaR, CVaR, maximum drawdown, beta/alpha, Sortino, Calmar, performance attribution, constraint-based optimization, quadratic programming, stress testing, rebalancing, and a REST API — alongside a self-assessed **"⭐⭐⭐⭐⭐ Expert"** rating in Finance, Data Science and Programming. Section 6 enumerates 22 specific false or unsupported claims.

**INFERENCE, stated plainly:** for the audience identified in `TARGET_PROBLEMS.md` — CC&L's Investment Process Management group, BCI's Financial Engineering branch, PSP's Risk Analytics team — this repository in its current state is a **net negative signal**. A reviewer who reads "Production-ready exception management" and then finds 47 print statements, or reads "Expert" and then finds a dead click handler behind a banner advertising it, learns something specific and unfavourable. Finding #3 is more damaging than findings #1 and #2 combined, and is also the cheapest to fix.

**The good news:** the *conceptual* scaffolding is sound enough to build on, and the failure modes are individually a curriculum. Everything wrong here maps onto Problems 1 and 2 from the market research — the two problems named by the most independent organizations and the two the current product hypothesis was silent about. That is a useful coincidence, addressed in §14.

---

## 1. Repository inventory

| File | Lines | Role | Verdict headline |
|---|---:|---|---|
| `enhanced_dashboard.py` | 1153 | Dash web app, all UI + all state + some logic | **REMOVE** (rebuild) |
| `scripts/efficient_frontier.py` | 191 | Monte-Carlo frontier, max-Sharpe, min-vol | **REWRITE** |
| `scripts/asset_info.py` | 124 | Ticker → display-name map | **REUSE** (with corrections) |
| `scripts/input_handling.py` | 111 | CSV input, sample portfolio | **REWRITE** (mostly REMOVE) |
| `scripts/data_fetcher.py` | 104 | yfinance download + Excel cache | **REWRITE** |
| `scripts/visualization.py` | 92 | matplotlib charts | **REMOVE** |
| `scripts/portfolio_metrics.py` | 46 | CAGR, vol, Sharpe | **REWRITE** (methodology error) |
| `test_simple_dashboard.py` | 39 | *Not a test.* Hello-world Dash app | **REMOVE** |
| `notebooks/portfolio_analysis_demo.ipynb` | 545 | Demo of the scripts | **REMOVE** |
| `notebooks/portfolio_analysis.ipynb.ipynb` | 438 | Colab notebook using **PyPortfolioOpt** | **REUSE as reference only** |
| `README.md` | 302 | Claims | **REMOVE / rewrite from zero** |
| `PROJECT_GUIDE.md` | 213 | Describes files that don't exist | **REMOVE** |
| `EFFICIENT_FRONTIER_EXPLAINED.md` | 144 | Methodology explainer | **REUSE as raw material** |
| `data/README.md` | 63 | Describes CSVs that aren't in the repo | **REMOVE** |

**Structural notes.**
- `PROJECT_GUIDE.md` documents `main.py` and `interactive_dashboard.py`. **Neither file exists.**
- `README.md`'s architecture diagram shows `data/sample_portfolios/`. **It does not exist.**
- `data/README.md` documents three sample CSVs and gives a usage path of `C:\Users\prate\OneDrive\Desktop\...`. **`.gitignore` excludes `*.csv`, so none of the sample portfolios are in the repository.** A cloner cannot run the documented workflow.
- The double-extension filename `portfolio_analysis.ipynb.ipynb` is a small but visible sloppiness signal.
- **No `LICENSE` file**, despite an MIT licence badge in the README.

---

## 2. FINANCIAL LOGIC

### 2.1 Verified numerically

All numbers below come from an independent re-implementation run against a deterministic 5-year, 4-asset synthetic price series (seeded, correlated, differing drifts/vols). Synthetic data was used deliberately so the discrepancies are attributable to **methodology**, not to market noise. The verification script is reproducible on request.

---

#### ❌ Portfolio return — **conceptually wrong**. `portfolio_metrics.py:33`

```python
portfolio_return = np.dot(normalized_weights, list(cagr.values()))  # Use CAGR for return
```

This computes **Σ wᵢ · CAGRᵢ** — the weighted average of individual assets' *geometric* returns. Geometric returns are not linear in weights, so this equals the CAGR of no actual portfolio.

| Measure | Value | Error vs V1 |
|---|---:|---:|
| **V1 reports** | **4.9897%** | — |
| True CAGR, daily-rebalanced portfolio | 6.4704% | V1 is **1.48 pp too low** |
| True CAGR, buy-and-hold portfolio | 5.3332% | V1 is **0.34 pp too low** |
| Arithmetic annualised return | 7.5926% | V1 is **2.60 pp too low** |

V1's figure matches **neither** rebalancing convention. There is also no statement anywhere of which convention is intended — a portfolio's return is undefined until you say whether it rebalances.

**Classification: REWRITE.** The fix is small (compound the weighted daily portfolio return series, or state the buy-and-hold convention explicitly) but it must be a deliberate, documented choice.

---

#### ❌ Sharpe ratio — **internally inconsistent**. `portfolio_metrics.py:39`

```python
sharpe_ratio = (portfolio_return - risk_free_rate) / portfolio_std_dev
```

The numerator is on a geometric (CAGR) basis; the denominator comes from the arithmetic-return covariance matrix. Mixing bases in one ratio produces a number that is not a Sharpe ratio under either convention. The risk-free rate is also a hardcoded default of `0.03` with no source, no date, and no term matching.

**Classification: REWRITE.** **Flagged for independent mathematical verification before any reuse.**

---

#### ❌ Frontier vs. portfolio comparability — **the most visible defect**

`efficient_frontier.py:89` uses `returns.mean() * 252` (arithmetic). `portfolio_metrics.py:33` uses weighted CAGR (geometric). `enhanced_dashboard.py:272–308` plots both **on the same axes**.

```
Star plotted at y  = 4.9897%   (CAGR basis)
Same portfolio, cloud basis   = 7.5926%   (arithmetic basis)
Vertical displacement          = 2.6029 pp
Frontier cloud y-range         = 5.4127% .. 8.7386%
Displacement as % of y-range   = 78.3%
```

The star lands **below the entire sampled cloud** purely because of the basis mismatch. A user is shown "your portfolio is worse than every alternative" as an artefact of inconsistent arithmetic. The same bug is duplicated in `visualization.py:40–49`, which labels the y-axis `"Return (CAGR)"` while plotting arithmetic returns.

**Classification: REWRITE (both call sites). Highest-severity financial defect.**

---

#### ⚠️ Efficient frontier — **it is not an efficient frontier**. `efficient_frontier.py:100–116`

```python
weights = np.random.random(num_assets)
weights /= np.sum(weights)
```

Two problems.

**(a) The sampling is biased toward the centre of the simplex.** Uniform-then-normalise is not uniform on the simplex; draws concentrate near equal weight. Measured over 4,000 draws on 4 assets:

```
max single-asset weight ever sampled : 0.943   (a corner solution needs ~1.0)
mean within-draw weight std-dev      : 0.128
```

With more assets this degrades sharply. The plotted cloud is the **interior of the weight simplex**, not the efficient frontier. The trace is nonetheless named `"Efficient Frontier"` in the legend (`enhanced_dashboard.py:293`) and `label="Efficient Frontier"` in matplotlib (`visualization.py:35`). **This is a mislabel, not a stylistic choice.**

**(b) "Optimal" portfolios are the best of a random sample, not optima.** Against SLSQP with the identical inputs:

| | True optimum (SLSQP) | V1 (best of 4,000 draws) | Gap |
|---|---|---|---|
| Max Sharpe | 0.9922 · w = [0.013, 0.147, 0.000, 0.841] | 0.9453 · w = [0.033, 0.211, 0.019, 0.736] | **4.7% of Sharpe forgone** |
| Min volatility | 5.8443% · w = [0.019, 0.148, 0.000, 0.833] | 5.9751% · w = [0.018, 0.069, 0.054, 0.859] | **2.2% more risk than necessary** |

**Classification: REWRITE.** The concept is right; random search is the wrong instrument. A real optimizer (SLSQP / cvxpy) is fewer lines than the current loop *and* is the only route to constraints, which the market evidence says is the actual differentiator (`TARGET_PROBLEMS.md`, Problem 3).

---

#### ❌ Reproducibility — **no RNG seed anywhere in the repository**

Two consecutive identical runs:

```
Run 1 'optimal' weights: [0.068, 0.080, 0.020, 0.832]  Sharpe 0.9313
Run 2 'optimal' weights: [0.015, 0.063, 0.014, 0.909]  Sharpe 0.9690
Max weight difference between identical runs: 0.077  (7.7 pp)
```

**The recommended portfolio changes every time the app starts.** Two users given the same portfolio on the same day receive different advice. Against `TARGET_PROBLEMS.md` Problem 1 (7 organizations) and Problem 2 (8 organizations), this is the single most on-point defect in the repository — and one of the cheapest to fix.

**Classification: REWRITE. Flagged as a reproducibility failure, not a cosmetic one.**

---

#### ⚠️ `suggest_optimal_weights()` — misnamed and scale-dependent. `efficient_frontier.py:119–151`

Selects all portfolios within an **absolute** `threshold = 0.001` of minimum risk and calls them *"the efficient frontier's left-most edge."* They are near-minimum-variance portfolios only; an absolute 0.1%-volatility threshold is arbitrary and breaks at different volatility scales. The function also `print()`s from inside library code.

**Classification: REMOVE.** Superseded once a real optimizer exists.

---

#### ⚠️ CAGR time base — approximate. `portfolio_metrics.py:18`

```python
years = len(data) / 252
```

Uses observation count, not calendar time. If any asset has holidays, halts, or gaps, the denominator silently drifts. There is also an off-byin-one: *n* rows span *n−1* return periods.

**Classification: REWRITE (low effort).** Use actual calendar span.

---

#### ⚠️ Weight/column alignment — unguarded. `portfolio_metrics.py:20–33`

`cagr` is built as a dict comprehension over `data.columns`; `normalized_weights` is a positional list. Correctness depends entirely on the caller preserving column order. There is no assertion, no named alignment, and no length check. Combined with the silent column-drop in §3.1, this is a live misalignment hazard.

**Classification: REWRITE.** Weights should be a labelled `Series`, aligned by ticker, with an explicit check.

---

#### ⚠️ Dead computations. `portfolio_metrics.py:26–27`

`annual_returns` and `annualized_risk` are computed and never used.

**Classification: REMOVE.**

---

### 2.2 What is actually correct

Credit where due — these are the pieces worth carrying forward conceptually:

- ✅ **Covariance annualisation**: `returns.cov() * 252` — correct for daily data.
- ✅ **Portfolio variance**: `wᵀ Σ w` at `portfolio_metrics.py:35` and `efficient_frontier.py:107` — correct quadratic form.
- ✅ **Volatility annualisation**: `√252` scaling — correct.
- ✅ **Adjusted prices**: `auto_adjust=True` is passed to yfinance, so returns are total-return (dividend-adjusted). This is right, and many amateur projects get it wrong. *(Caveat: with `auto_adjust=True`, yfinance drops the `Adj Close` column, so the `'Adj Close'` branches at `data_fetcher.py:64–72` are dead code. The correct outcome is reached, but by accident rather than by design.)*

### 2.3 Financial-logic scoreboard

| Capability | Present? | Correct? | Class | Reuse effort | Value to MVP |
|---|---|---|---|---|---|
| Historical returns | ✅ | ✅ | REUSE | Low | Medium |
| Covariance matrix | ✅ | ✅ | REUSE | Low | High |
| Portfolio volatility | ✅ | ✅ | REUSE | Low | High |
| Portfolio return | ✅ | ❌ **wrong** | REWRITE | Low | High |
| Sharpe ratio | ✅ | ❌ inconsistent | REWRITE | Low | Medium |
| Efficient frontier | ✅ | ⚠️ sampled, not optimised | REWRITE | Medium | Medium |
| Monte Carlo simulation | ✅ | ⚠️ biased sampler, unseeded | REWRITE | Medium | Low |
| Max-Sharpe logic | ✅ | ⚠️ approximate | REWRITE | Low | Medium |
| Minimum-volatility logic | ✅ | ⚠️ approximate | REWRITE | Low | Medium |
| **Optimization constraints** | ❌ | — | **MISSING** | Medium | **High** |
| **Risk contribution / decomposition** | ❌ | — | **MISSING** | Medium | **High** |
| **Concentration analysis** | ❌ | — | **MISSING** | Low | Medium |
| **Transaction costs** | ❌ | — | **MISSING** | Low | **High** |
| **Turnover / rebalancing** | ❌ | — | **MISSING** | Low | **High** |
| **Maximum drawdown** | ❌ | — | **MISSING** | Low | Medium |
| **VaR / CVaR** | ❌ | — | **MISSING** | Low | Medium |
| **Scenario / stress analysis** | ❌ | — | **MISSING** | Medium | **High** |
| **Attribution** | ❌ | — | **MISSING** | Medium | **High** |

**VERIFIED:** a grep across the entire codebase for `cvar|drawdown|sortino|calmar|attribution|turnover|transaction|rebalanc|stress|scenario|concentration|herfindahl|risk.?contribution` returns **zero matches**. All eight capabilities above marked MISSING are claimed in the README (see §6).

---

## 3. DATA

### 3.1 ❌ Silent asset deletion — the most dangerous data defect

`data_fetcher.py:104` — `return all_data.dropna(axis=1)`

`axis=1` drops **columns**, i.e. entire assets. Assets are assembled with `all_data[asset] = data`, which aligns on the date index, so any date one asset doesn't share becomes `NaN` — and that asset is then deleted wholesale.

Demonstrated: one missing price on one day, in a 1,260-row series:

```
Assets requested : ['A','B','C','D']   weights [0.40, 0.30, 0.20, 0.10]
Assets surviving : ['A','B','D']
Weights silently become: {'A': 0.500, 'B': 0.375, 'D': 0.125}
```

**20% of the portfolio vanished and every remaining weight changed**, from a single missing observation. `enhanced_dashboard.py:203–206` then renormalises the survivors without comment, and the UI displays results for this substituted portfolio labelled *"Your Current Portfolio."*

This is exactly the failure mode CC&L's Reliability Engineering posting describes owning — *"Assess and evaluate data quality of production processes"* — and it is present, unguarded, in the current tool.

**Classification: REWRITE. Highest-severity data defect.**

### 3.2 ❌ Cache with no staleness or provenance. `data_fetcher.py:15–45`

The cache is an Excel file at `data/fetched_data.xlsx`. Validation checks that requested columns exist, the index is datetime, and there are no nulls. It **does not check the date range, the as-of date, the source, or the fetch timestamp.** A cache written months ago is silently reused and the dashboard's "Last updated" indicator reports *when the app started*, not when the data was retrieved — actively misleading.

The path is also relative, so behaviour depends on the working directory. `.gitignore` excludes `*.xlsx`, so the cache is invisible in version control.

**Classification: REWRITE.** A cache without an as-of stamp is not a cache, it is an undated assertion.

### 3.3 ⚠️ Missing observations, invalid and duplicate tickers

- **Missing observations:** not imputed, not forward-filled, not reported — see §3.1.
- **Invalid tickers:** `print(f"No data received for {asset}")` and `continue`. The caller receives no signal. `data_fetcher.py:60–61`.
- **Insufficient history:** assets with `< 0.9 × 5 × 252` observations are dropped, again by `print`. The 0.9 threshold is unexplained. `data_fetcher.py:92–95`.
- **Duplicate tickers:** **no handling anywhere.** `all_data[asset] = data` silently overwrites, producing fewer columns than weights, feeding the misalignment hazard of §2.1.

**Classification: REWRITE / MISSING.**

### 3.4 ❌ Data provenance — absent

Nothing records: source, retrieval timestamp, adjustment convention, currency, date range actually used, which assets were dropped and why, or which rows were imputed. **MISSING**, and directly opposite to `TARGET_PROBLEMS.md` Problem 2 (8 organizations, including CPP's *"centrally governed data products"* and data lineage).

### 3.5 ❌ Data-quality checks — absent as a concept

There is defensive `try/except` around fetching, but no *checks*: no stale-price detection, no zero/negative price guard, no return-outlier flagging, no calendar-completeness check, no cross-source agreement. Note `(final/initial) ** (1/years)` at `portfolio_metrics.py:21` produces complex numbers for a negative price ratio, with no guard.

**Classification: MISSING. Value to MVP: High.**

### 3.6 ❌ Reconciliation — absent

No concept of reconciliation anywhere. **MISSING.**

### 3.7 🔴 SYNTHETIC / FABRICATED FINANCIAL DATA — explicit finding

**`enhanced_dashboard.py:214–229`:**

```python
asset_data = pd.DataFrame({
    'Close': asset_price_series,
    'Open':  asset_price_series,        # Use close as approximation for simplicity
    'High':  asset_price_series * 1.01, # Approximate high as 1% above close
    'Low':   asset_price_series * 0.99, # Approximate low as 1% below close
    'Volume': 1000000                   # Placeholder volume
})
```

Fabricated: **Open = Close**, **High = Close × 1.01**, **Low = Close × 0.99**, **Volume = 1,000,000 constant** for every asset on every day. This is stored in application state as `app_state['price_data'][asset]`.

**Precise scope, stated honestly:** at present only the `Close` column is rendered (the price line chart at `enhanced_dashboard.py:917` and the price table at `:966`), and `Close` holds **real adjusted prices**. So the fabricated OHLV values are **constructed and held in state but not currently displayed**. This is a latent hazard rather than an active deception — but it is one candlestick chart away from becoming one, and the comment *"Approximate high as 1% above close"* is a sentence no investment professional should ever read in a portfolio tool.

**Classification: REMOVE immediately. Non-negotiable.**

**Second synthetic-data finding — `scripts/asset_info.py`:** the hardcoded ticker map contains factual errors presented to users as asset identities:

- `'TIPS': 'iShares TIPS Bond ETF (Inflation-Protected)'` — the iShares TIPS Bond ETF is **TIP**, not TIPS.
- `'REI': 'Real Estate Investment Trust ETF'` — **REI is not a REIT ETF.** The generic label is invented.
- `'RSX': 'VanEck Russia ETF'` — delisted/liquidated following 2022 sanctions; stale.

The map is also duplicated, in a different and inconsistent form, at `enhanced_dashboard.py:166–176` (`asset_names_map`), and it is `asset_names_map` — the shorter, undocumented copy — that the UI actually uses. `asset_info.py` is **imported nowhere**.

### 3.8 Data-layer scoreboard

| Capability | Class | Reuse effort | Value to MVP |
|---|---|---|---|
| Market-data ingestion (yfinance, adjusted) | REWRITE | Low | High |
| Caching | REWRITE | Medium | Medium |
| Date alignment | REWRITE | Medium | High |
| Missing observations | REWRITE | Medium | High |
| Invalid tickers | REWRITE | Low | Medium |
| Duplicate tickers | MISSING | Low | Medium |
| Data provenance | MISSING | Medium | **High** |
| Data-quality checks | MISSING | Medium | **High** |
| Reconciliation | MISSING | Medium | High |
| Fabricated OHLCV | **REMOVE** | Low (deletion) | — |
| Incorrect ticker map entries | REWRITE | Low | Low |

---

## 4. SOFTWARE ENGINEERING

### 4.1 Module boundaries and business-logic separation — ⚠️ partially good

The `scripts/` split (data / metrics / frontier / input / visualization) is a **reasonable decomposition and the best structural idea in the repository.** It is genuinely reusable as a shape.

But the boundary leaks in both directions:
- Library code performs I/O: `input_handling.py:17` calls `input()`; `efficient_frontier.py:144–149` and `data_fetcher.py` `print()` from inside library functions.
- The dashboard holds business logic: weight renormalisation (`:203–206`), price-series construction (`:214–229`), return calculation for uploaded files (`:882–893`).

**Classification: REUSE the decomposition idea; REWRITE the implementations.**

### 4.2 ❌ State management — single mutable global. `enhanced_dashboard.py:152–163`

```python
app_state = {'portfolio_data': None, 'efficient_frontier_results': None, ...}
```

One module-level dict, mutated by callbacks via `global`. Dash serves all browser sessions from one process, so **two concurrent users share and overwrite each other's portfolio, selected assets, and results.** `app_state['selected_assets']` is a shared `set()`; one user's asset selection appears in another's chart.

**Classification: REMOVE.** Not repairable in place — the fix is architectural.

### 4.3 ❌ Input validation — thin and in the wrong places

- `input_handling.py:55` — `if not all(w > 0 ...)` rejects zero weights *and* all short positions. Long-only is enforced but never documented.
- `input_handling.py:60` — `if total_weight != 1.0` is a float equality test; it is almost always `True`, so weights are renormalised on essentially every run.
- `input_handling.py:28–33` — the `if/elif` column detection means a column named `ticker_weight` is captured as the ticker column and never as weight. Last match wins; ambiguity is not reported.
- `enhanced_dashboard.py:868–878` — falls back to "first two columns" when header names don't match, so a malformed CSV is silently interpreted rather than rejected.
- `enhanced_dashboard.py:884` — `if df[weight_col].max() > 1: df[weight_col] /= 100` guesses percent-vs-decimal. A legitimate 100%-single-asset portfolio entered as `1.0` is treated as decimal while `100` becomes 1.0 — the heuristic is undocumented and silently changes user input.
- No ticker-format validation, no duplicate check, no maximum-asset-count guard.

**Classification: REWRITE.**

### 4.4 ❌ Error handling — defensive but not diagnostic

Nine `try/except` blocks, almost all catching broad `Exception` and either printing or returning a generic UI message. `input_handling.py:89–97` **recurses on every error** (`return get_portfolio_input()`), so a persistent bad path is an unbounded recursion.

Failures degrade to plausible-looking wrong output rather than to a stated failure — see §3.1.

**Classification: REWRITE.**

### 4.5 ❌ Logging — does not exist

**VERIFIED:** `import logging` appears **zero** times. There are **47 `print()` calls**, including debug output left inside a render path:

```python
print(f"[{current_time}] Debug - {asset}: Latest=${latest_price:.2f}, ...")   # :972
```

The README claims *"Error Handling & Logging - Production-ready exception management"* and *"Error Handling with comprehensive logging."*

**Classification: MISSING.**

### 4.6 ❌ Tests — do not exist

**VERIFIED:** zero `def test_`, zero `import pytest`, zero `unittest`. The only file named like a test, `test_simple_dashboard.py`, is a **hello-world Dash app** that prints *"🧪 Starting Test Dashboard"* and serves a chart of `[10, 11, 12, 13]`. Under pytest it collects **zero tests while appearing to be a test suite** — worse than an empty directory, because it creates a false impression at a glance.

**Test quality: not applicable — there are no tests.** The README claims unit, integration, data-validation and performance testing.

**Classification: `test_simple_dashboard.py` → REMOVE. Test suite → MISSING, Value to MVP: High.**

### 4.7 ❌ Reproducibility — absent

No RNG seed (§2.1), no dependency lockfile beyond pinned `requirements.txt` (which is at least pinned — a genuine positive), no recorded data as-of date, no run manifest. Identical inputs produce different recommendations.

**Classification: MISSING. Value to MVP: High** — this is Problem 1 in the market evidence.

### 4.8 ❌ Configuration — hardcoded throughout

| Value | Location |
|---|---|
| `risk_free_rate=0.03` | `portfolio_metrics.py:10`, `efficient_frontier.py:73` |
| 5-year lookback | `data_fetcher.py:54` |
| `desired_frequency = '1d'` | `data_fetcher.py:17` |
| `252` trading days | 5 sites |
| `num_portfolios` | 1000 in the app, 10000 default, 5000 in the notebook |
| `threshold = 0.001` | `efficient_frontier.py:132`, `visualization.py:65` |
| `0.9 * (5*252)` coverage rule | `data_fetcher.py:92` |
| Host/port `127.0.0.1:8054` | `enhanced_dashboard.py:1153` |
| Cache path `data/fetched_data.xlsx` | `data_fetcher.py:15` |

**Classification: MISSING (a config layer). Effort: Low.**

### 4.9 ❌ API layer — does not exist

No FastAPI/Flask routes, no service boundary, no schema. All logic is reachable only through Dash callbacks. README claims *"RESTful Architecture - Backend API design patterns."*

**Classification: MISSING.**

### 4.10 ❌ Deployment assumptions — development-only

`app.run(debug=True, host='127.0.0.1', port=8054)` — debug mode hardcoded, localhost only, no WSGI server, no Dockerfile, no CI, no health check, no environment separation.

Worse: **`load_initial_data()` is called at module import time** (`:1146`), outside any `__main__` guard. Importing the module triggers network I/O; with `debug=True` the Dash reloader imports twice, so **every start performs the full data fetch twice**. README claims *"Deployment - Production-ready application deployment."*

**Classification: REMOVE.**

### 4.11 ❌ OOP / type hints / async — claimed, absent

**VERIFIED by grep across all Python files:** `0` classes, `0` return-type annotations, `0` annotated parameters, `0` uses of `async`/`await`.

### 4.12 Engineering scoreboard

| Capability | Class | Reuse effort | Value to MVP |
|---|---|---|---|
| Module decomposition (concept) | REUSE | Low | Medium |
| Module implementations | REWRITE | High | Low |
| Business-logic separation | REWRITE | Medium | High |
| State management | REMOVE | — | — |
| Input validation | REWRITE | Medium | High |
| Error handling | REWRITE | Medium | High |
| Logging | MISSING | Low | High |
| Tests | MISSING | Medium | **High** |
| Reproducibility | MISSING | Low | **High** |
| Configuration | MISSING | Low | Medium |
| API layer | MISSING | Medium | Medium |
| Deployment | REMOVE / MISSING | Medium | Medium |
| Pinned `requirements.txt` | REUSE | Low | Low |

---

## 5. UI / COMMUNICATION

### 5.1 ❌ The advertised primary interaction is dead — verified by AST

```
Function 'update_portfolio_display': 14 top-level statements
First UNCONDITIONAL top-level `return` at statement index 6 (line 688)
Statements after it (UNREACHABLE): 7, spanning lines 692–764
Dead lines of code: ~73
```

Unreachable: click-point extraction, the frontier-click branch, the Max Sharpe branch (`curve_number == 2`), the Min Volatility branch (`curve_number == 3`), and the fallback. `handle_optimal_portfolio()` is consequently never called.

Meanwhile the UI advertises the feature in three places — the chart title *"🎯 Interactive Efficient Frontier - Click Any Point!"*, a persistent info banner, and a *"Selected Point Details"* card. Every hover tooltip ends with *"👆 Click to see portfolio!"*.

**A reviewer will click. It will not work.** For a proof-of-work artifact aimed at engineering managers, this is the worst possible first interaction.

**Classification: the click UX concept → REUSE. The implementation → REMOVE.**

### 5.2 ❌ File upload — broken, and reports success anyway

`enhanced_dashboard.py:1046` calls `fetch_data(symbol)` with a **string**, while `fetch_data(assets)` iterates its argument as a list. For `"AAPL"` it downloads tickers `A`, `A`, `P`, `L`. The uploaded portfolio is stored at `app_state['uploaded_portfolio']` and **never used** to recompute metrics or the frontier.

The success alert — *"✅ Successfully uploaded portfolio with N assets"* — fires regardless.

The in-app legend states *"Upload Your Data File — Upload your portfolio CSV to start analysis."* **Uploading does not start any analysis.**

**Classification: REMOVE (implementation). The capability is MISSING.**

### 5.3 Current portfolio representation — ⚠️ adequate, mislabelled

A pie chart, a three-metric list, and a weight table. Reasonable choices. But the metrics list renders `metrics['Expected Return (CAGR)']` under the label **"Expected Return"** for frontier-derived portfolios where the value is arithmetic, not CAGR (`:794`, and in the dead branches at `:733` and `:770`). The label is wrong wherever it is not the current portfolio.

**Classification: REWRITE.**

### 5.4 ❌ Comparison workflows — do not exist

There is no current-vs-proposed comparison, no diff of weights, no before/after metric table, no turnover or trade-list view. The pie chart is *replaced*, never shown side-by-side. Given that "compare current vs proposed" is central to the working hypothesis and Problem 4 recurs at 7 independent organizations, this is the most consequential UI gap.

**Classification: MISSING. Value to MVP: High.**

### 5.5 ❌ Explanations — decorative, not analytical

The app explains *what the widgets are* ("Portfolio Breakdown Pie Chart — See how your portfolio is split among assets") but never *what the analysis found*. There is no sentence anywhere stating a conclusion about the user's portfolio. Nothing says why one portfolio beats another, what drives the risk, or what would change if the user acted.

**Classification: MISSING. Value to MVP: High.**

### 5.6 ❌ The 60-second comprehension test — **fails on 4 of 5**

Applying the fixed test from the amended research plan:

| # | Question | Verdict |
|---|---|---|
| 1 | Can the viewer explain **the problem**? | ⚠️ Partial — "portfolio analysis" is implied but never stated |
| 2 | Can they explain **the input**? | ❌ No — the sample portfolio is hardcoded and unlabelled; upload appears optional and is broken |
| 3 | Can they explain **what the system discovered**? | ❌ No — no finding is ever stated in words |
| 4 | Can they explain **what decision it helped make**? | ❌ No — no recommendation, no comparison, no action |
| 5 | Can they explain **why this is more than a basic dashboard**? | ❌ No — it presents as, and currently is, a basic dashboard |

### 5.7 ⚠️ Visual clutter

Emoji in production UI (🚀 📊 ⚡ 🏆 🛡️ 🎯 👆 ✅ ❌ 🔸 🔹 🧪), `font=dict(size=18, family="Arial Black")`, pulse and click animations, a `--danger-color` CSS variable that is only used for a status dot, an eight-item explanatory legend above the fold pushing the actual analysis down, and Sharpe values badged green/blue/grey against undocumented cutoffs (`> 1`, `> 0.5`) that read as authoritative thresholds. The visual register is consumer-app, not investment-professional — a mismatch with all four target personas.

**Classification: REMOVE.**

### 5.8 Misleading claims and labels in the UI itself

| Label | Reality |
|---|---|
| `"Efficient Frontier"` (legend, `:293`; `visualization.py:35`) | The random-weight cloud, not the frontier |
| `"Click Any Point!"` (title, `:337`) | Dead code |
| `"Click on any point ... to analyze that portfolio allocation!"` (banner) | Dead code |
| `"Expected Return (CAGR)"` on frontier points (`:733`, `:770`) | Arithmetic mean × 252 |
| `"✅ Successfully uploaded portfolio"` (`:1054`) | Fetch was broken; nothing recomputed |
| `"Last updated: <time>"` (`:424`) | App start time, not data as-of date |
| `"Your Current Portfolio"` | May be a silently substituted portfolio (§3.1) |
| `"🏆 Max Sharpe"` / `"🛡️ Min Risk"` | Best of an unseeded random sample; changes each run |

---

## 6. DOCUMENTATION

### 6.1 README claims vs. actual implementation — **22 verified discrepancies**

| # | README claim | Verified reality |
|---:|---|---|
| 1 | "Asynchronous Programming - Non-blocking data fetching" | 0 `async`/`await`. Sequential `yf.download` in a `for` loop. |
| 2 | "Error Handling & Logging - Production-ready exception management" | 0 `import logging`. 47 `print()`. |
| 3 | "Testing & Debugging - Unit tests and debugging utilities" | 0 tests. |
| 4 | "Unit Testing for core financial calculations" | None. |
| 5 | "Integration Testing for web components" | None. |
| 6 | "Performance Testing for optimization algorithms" | None. |
| 7 | "Object-Oriented Programming - Modular, scalable architecture" | **0 classes.** |
| 8 | "Type Hints for better code documentation" | **0 annotations.** |
| 9 | "RESTful Architecture - Backend API design patterns" | No API layer. |
| 10 | "Value at Risk (VaR) concepts" | Not implemented. |
| 11 | "Conditional Value at Risk (CVaR)" | Not implemented. |
| 12 | "Maximum Drawdown analysis" | Not implemented. |
| 13 | "Beta and Alpha calculations" | Not implemented. |
| 14 | "Information Ratio and tracking error" | Not implemented. |
| 15 | "Sortino Ratio", "Calmar Ratio" | Not implemented. |
| 16 | "Performance Attribution - CAGR, alpha, beta, and risk-adjusted returns" | No attribution of any kind. |
| 17 | "Asset Allocation Optimization - Constraint-based portfolio optimization" | **No constraints. No optimizer.** Random sampling. |
| 18 | "quadratic programming for constraint handling" (code block) | **The function shown, `optimize_portfolio()`, does not exist in the repository.** |
| 19 | "Monte Carlo Simulation for portfolio stress testing" | MC is used for frontier sampling. No stress testing. |
| 20 | "Dynamic Portfolio Rebalancing with instant feedback" | No rebalancing anywhere. |
| 21 | "Real-Time Data Visualization" / "Real-time market data integration" | 5-year daily history from a cached Excel file. |
| 22 | "Deployment - Production-ready application deployment" | `debug=True`, hardcoded localhost, no WSGI/Docker/CI. |

**Additional unsupported claims:** "Sub-second optimization calculations" (a 10,000-iteration Python loop is not sub-second); "100% responsive web interface" (unmeasurable); MIT License badge (**no LICENSE file**); "9 asset classes supported" (9 *tickers* in one sample portfolio, not 9 asset classes); architecture diagram showing `data/sample_portfolios/` (does not exist).

### 6.2 🔴 Exaggerated proficiency claims

The README contains a self-assessed proficiency table:

| Domain | Claimed |
|---|---|
| Programming — Python, OOP, Design Patterns | ⭐⭐⭐⭐⭐ **Expert** |
| Data Science — Pandas, NumPy, Statistical Analysis | ⭐⭐⭐⭐⭐ **Expert** |
| **Finance — Portfolio Theory, Risk Management** | ⭐⭐⭐⭐⭐ **Expert** |
| Visualization — Plotly, Interactive Charts | ⭐⭐⭐⭐⭐ **Expert** |
| Web Development | ⭐⭐⭐⭐ Advanced |
| DevOps | ⭐⭐⭐⭐ Advanced |

Plus: *"Professional-Grade"*, *"enterprise-ready"*, *"production-level software engineering"*, *"Enterprise-Level Architecture"*, *"Production Quality — Professional-grade code and documentation"*, *"Financial Expertise — Deep understanding of quantitative finance"*.

**This is the highest-severity item in the entire audit.**

Two of the four ⭐⭐⭐⭐⭐ Expert claims are contradicted by a grep (0 classes for "OOP, Design Patterns"; wrong portfolio-return methodology for "Portfolio Theory"). A CC&L hiring reviewer reads a cover letter, a resume **and a transcript** by hand (`TARGET_ROLES.md` §3) — this is an audience that reads carefully. Self-certifying "Expert" in Finance next to a Sharpe ratio that mixes arithmetic and geometric bases does more damage than having no portfolio project at all, because it demonstrates a **calibration failure**, and calibration is precisely what an investment employer is screening for.

**Classification: REMOVE. Non-negotiable, and the single fastest credibility gain available in this repository.**

### 6.3 Methodology documentation — ⚠️ the one genuine documentation asset

`EFFICIENT_FRONTIER_EXPLAINED.md` (144 lines) and the module docstring at `efficient_frontier.py:1–67` explain the frontier clearly: the simulation approach, the return and risk formulas, the Sharpe ratio, and why diversification works. The writing is clear and pitched well for a non-quant reader.

Its problem is that it documents the *intent* accurately and the *implementation* inaccurately — it describes identifying "the upper-left boundary curve" as "mathematically optimal," which the code does not do.

**Classification: REUSE as raw material. Reuse effort: Low. Value to MVP: Medium.** This is the strongest evidence in the repository that the author can explain finance to a non-specialist — which `TARGET_PROBLEMS.md` Problem 4 says is the one capability all four personas care about.

### 6.4 Assumptions and limitations — ❌ not documented anywhere

Undocumented assumptions actually embedded in the code: long-only; fully invested; 252 trading days; 3% risk-free rate; 5-year lookback; daily frequency; USD implied; no transaction costs; no taxes; historical returns as forward-looking expectations; unstated rebalancing convention.

**There is no limitations section in any document.** For the target audience this is a larger gap than any single missing feature — stating limits is how professionals signal they understand their own model. `TARGET_ROLES.md` R11 (PSP) explicitly requires *"documentation of methodological decisions."*

**Classification: MISSING. Effort: Low. Value to MVP: High.**

### 6.5 `PROJECT_GUIDE.md` and `data/README.md`

`PROJECT_GUIDE.md` opens: *"You started with one Jupyter notebook... I transformed it into a professional, modular project."* — first-person voice of an assistant, left in a public repository. It documents `main.py`, `interactive_dashboard.py`, and three sample CSVs, **none of which exist**. It describes the click-to-explore feature as working.

`data/README.md` documents three portfolios that are gitignored, and gives an absolute Windows path from the author's own machine.

**Classification: REMOVE both.**

---

## 7. Cross-cutting: what the notebooks reveal

`notebooks/portfolio_analysis.ipynb.ipynb` (the Colab notebook) imports:

```python
from pypfopt.efficient_frontier import EfficientFrontier
from pypfopt.risk_models import CovarianceShrinkage
```

**This is significant.** The earlier notebook used **PyPortfolioOpt with a real optimizer and Ledoit-Wolf covariance shrinkage** — a materially more sophisticated approach than the random sampling that ended up in the application. The conceptual awareness existed and was *lost* on the way into the app.

**INFERENCE:** the gap here is not financial knowledge. It is the discipline of carrying a correct method through into a running system — which is, verbatim, Problem 1 from the market research (*"Convert research code into streamlined, deployable production code"* — OMERS). The repository is itself an artifact of the exact failure mode the target employers are hiring against.

---

## 8. WHAT WE SHOULD DEFINITELY KEEP

Ranked by value per unit of effort.

1. **The methodology-explainer writing** — `EFFICIENT_FRONTIER_EXPLAINED.md` + the `efficient_frontier.py` header docstring. Clear, correct-in-concept, non-condescending explanation of the frontier for a non-quant reader. This is the best asset in the repository and it is prose, not code. *Effort: Low · Value: Medium–High.*
2. **The module decomposition as a shape** — data / metrics / optimization / input / presentation. Sound instinct, worth preserving even though every implementation gets rewritten. *Effort: Low · Value: Medium.*
3. **Correct covariance and portfolio-variance mathematics** — `returns.cov() * 252` and `wᵀΣw`. Genuinely right; port them. *Effort: Low · Value: High.*
4. **The adjusted-price decision** — `auto_adjust=True` gives total return. Right call; make it explicit and documented rather than accidental. *Effort: Low · Value: High.*
5. **Ticker → display-name mapping as a concept** — users need "AAPL — Apple Inc." not "AAPL". Keep the idea; correct the errors (TIPS, REI, RSX) and remove the duplicate map. *Effort: Low · Value: Low–Medium.*
6. **CSV-upload-as-entry-point as a concept** — the right input model for the target audience. Keep the intent; the implementation is broken. *Effort: Low · Value: Medium.*
7. **Pinned dependency versions** — `requirements.txt` pins exact versions. A small genuine positive. *Effort: Low · Value: Low.*
8. **The demo video link** — a working YouTube demo exists. Whatever V2 becomes, the instinct to show rather than describe is right and worth keeping. *Effort: Low · Value: Medium.*

---

## 9. WHAT WE SHOULD DEFINITELY NOT CARRY INTO V2

In severity order.

1. 🔴 **The README's proficiency claims and every "Expert / enterprise-ready / production-grade" assertion.** Highest-severity item in this audit (§6.2). Delete without replacement; let the artifact speak.
2. 🔴 **All fabricated market data** — `Open = Close`, `High = Close × 1.01`, `Low = Close × 0.99`, `Volume = 1,000,000` (§3.7). Non-negotiable.
3. 🔴 **The weighted-average-of-CAGRs portfolio return** (§2.1). Financially wrong; must not survive in any form.
4. 🔴 **Two different return definitions plotted on one axis** (§2.1). Invalidates every comparison the app invites.
5. 🔴 **`dropna(axis=1)` silent asset deletion** (§3.1). A tool that silently changes the user's portfolio is disqualifying for this audience.
6. 🔴 **Unseeded randomness driving a recommendation** (§2.1). Same input, different advice, every run.
7. **The global mutable `app_state` dict** (§4.2). Architectural, not repairable in place.
8. **All 1,153 lines of `enhanced_dashboard.py`.** Dead click handler, broken upload, business logic in the view, debug prints, `debug=True`, import-time network I/O.
9. **`test_simple_dashboard.py`.** A hello-world app wearing a test filename.
10. **`PROJECT_GUIDE.md` and `data/README.md`.** Document non-existent files; `PROJECT_GUIDE.md` is written in an assistant's first-person voice.
11. **Random-sampling as an optimizer** (§2.1). Slower, less accurate, and structurally incapable of supporting constraints.
12. **Emoji-heavy consumer visual register** (§5.7). Wrong for all four target personas.
13. **`input()` calls and recursive error retries in library code** (§4.1, §4.4).
14. **Both notebooks as deliverables.** Keep notebook 1 as a private reference for the PyPortfolioOpt approach; neither belongs in a portfolio repository.
15. **`suggest_optimal_weights()` and `visualization.py`** in their entirety.

---

## 10. MISSING CAPABILITIES RELATIVE TO THE MARKET RESEARCH

Mapped to the five recurring problems from `TARGET_PROBLEMS.md`, with the number of independent organizations that named each.

### Against Problem 1 — research-to-production reliability *(7 organizations)*
| Missing | Effort | Value |
|---|---|---|
| Deterministic, seeded, reproducible runs | Low | **High** |
| Any test suite at all | Medium | **High** |
| Structured logging | Low | High |
| A dated, re-runnable "run" concept with a manifest | Medium | **High** |
| Run health / failure reporting to the user | Medium | High |
| Configuration layer | Low | Medium |
| CI | Low | Medium |

### Against Problem 2 — data quality, reconciliation, defensibility *(8 organizations)*
| Missing | Effort | Value |
|---|---|---|
| Data-quality checks (stale, gap, outlier, negative price) | Medium | **High** |
| Data provenance: source, as-of, adjustment convention, currency | Medium | **High** |
| Explicit, *reported* handling of missing observations | Medium | **High** |
| Duplicate/invalid ticker handling that reaches the user | Low | Medium |
| Reconciliation of a figure computed two ways | Medium | High |
| Documented methodology and limitations | Low | **High** |

### Against Problem 3 — constrained, risk-aware, cost-aware construction *(6 organizations)*
| Missing | Effort | Value |
|---|---|---|
| A real optimizer (SLSQP / cvxpy) | Low | **High** |
| Constraints: position bounds, group/sector caps, mandate rules | Medium | **High** |
| Transaction-cost term in the objective | Low | **High** |
| Turnover measurement and control | Low | **High** |
| Ongoing guideline-compliance monitoring | Medium | High |
| A risk model beyond a raw sample covariance (shrinkage/factor) | Medium | Medium |

### Against Problem 4 — attribution, decomposition, explaining what changed *(7 organizations)*
| Missing | Effort | Value |
|---|---|---|
| Current-vs-proposed side-by-side comparison | Low | **High** |
| Weight-diff / trade list | Low | **High** |
| Risk contribution by holding (marginal + component) | Medium | **High** |
| Performance attribution | Medium–High | High |
| A written, generated explanation of what changed and why | Medium | **High** |
| Concentration analysis (HHI, top-N) | Low | Medium |

### Against Problem 5 — scenario, stress, what-if *(7 organizations)*
| Missing | Effort | Value |
|---|---|---|
| Named historical scenarios (GFC, COVID, 2022 rates) | Medium | **High** |
| Hypothetical shock definitions | Medium | High |
| Comparable base-case-vs-scenario output | Medium | **High** |
| Drawdown analysis | Low | Medium |
| VaR / CVaR | Low | Medium |

### Against the cross-cutting positioning requirement *(8 organizations)*
| Missing | Effort | Value |
|---|---|---|
| Any statement of a **finding** in words, not just charts | Low | **High** |
| Assumptions and limitations, stated plainly | Low | **High** |
| Evidence of translating an investment requirement into a design decision | Low | **High** |

**Note:** the two problems with the *highest* recurrence (1 and 2) are the two where V1 has **zero** existing capability — and, per `TARGET_PROBLEMS.md` Finding A, the two the original product hypothesis was also silent on.

---

## 11. FASTEST PATH FROM THIS REPOSITORY TO A CREDIBLE MVP

**This is a salvage and sequencing strategy, not a feature selection.** Which capabilities the MVP ships is the next stage's decision.

**RECOMMENDATION — treat V1 as a reference, not a foundation.** Start a clean repository and port the four correct pieces (§8 items 1, 3, 4, 5) rather than refactoring 1,153 lines of dashboard around a dead click handler and a global state dict. Rationale: the reusable code is roughly 40 lines of correct mathematics and a decomposition idea. Carrying the rest costs more to untangle than to rewrite, and every hour spent refactoring `enhanced_dashboard.py` is an hour not spent on capabilities that address Problems 1–5.

**Sequence, ordered by credibility-gained per hour:**

1. **Neutralise the existing repository's downside — today, ~1 hour.** The current README is actively costing credibility every time someone follows the link. Strip the proficiency table and all "Expert / enterprise-ready / production-grade" language; replace with a plain, accurate description and a stated limitations section; add a line noting V2 is in progress. This is the single highest-return hour available and it does not require deciding anything about the MVP. *(This is an edit to documentation, not to the application — consistent with "do not modify the existing application.")*
2. **Port the correct mathematics** — covariance annualisation, `wᵀΣw`, adjusted-price convention. Roughly 40 lines. Write the tests **first**, since "tests exist" is itself a market signal (Problem 1).
3. **Fix the return methodology deliberately and document the choice** — pick a rebalancing convention, state it, test it against a hand-computed reference.
4. **Replace random sampling with a real optimizer.** SLSQP or cvxpy is *fewer* lines than the current loop, is deterministic, and is the only route to constraints (Problem 3, 6 organizations).
5. **Build the data layer as the first-class component it should be** — provenance, as-of stamping, explicit missing-data handling that *reports* rather than deletes. This is Problem 2, the highest-recurrence problem, and V1 has nothing.
6. **Reuse the explainer prose** as the seed for the methodology and limitations documentation.
7. **Defer the UI until the analysis is right.** V1's core mistake was an elaborate interface over incorrect arithmetic. The 60-second test (§5.6) is passed by *stating a finding*, not by adding widgets.

**One structural warning.** Everything V1 gets wrong — silent data deletion, unseeded recommendations, research-not-production, unstated assumptions — is a concrete instance of Problems 1 and 2. That makes V1 an unusually good source of *material* for V2: "here is what my first version did, here is why it was wrong, here is how the new one prevents it" is a demonstration of professional judgment that a clean-slate project cannot offer. **Do not delete this repository.** Whether to make that arc explicit is a positioning decision for the next stage, not this one.

---

## 12. REUSE ESTIMATE

### FINANCIAL / CONCEPTUAL FOUNDATION REUSABLE: **≈ 25%**

**Method:** proportion of the financial understanding needed for an MVP that already exists and is correct.

| Component | Weight | Reusable | Contribution |
|---|---:|---:|---:|
| Covariance estimation & annualisation | 10% | 100% | 10.0% |
| Portfolio variance / volatility (`wᵀΣw`) | 10% | 100% | 10.0% |
| Return calculation from prices | 8% | 60% *(mechanics right, aggregation wrong)* | 4.8% |
| Adjusted-price / total-return convention | 5% | 100% | 5.0% |
| Sharpe ratio | 5% | 40% *(formula right, bases inconsistent)* | 2.0% |
| Efficient frontier concept | 10% | 50% *(concept yes, method no)* | 5.0% |
| Max-Sharpe / min-vol concept | 7% | 50% | 3.5% |
| Methodology-explanation ability | 10% | 80% | 8.0% |
| Constraints, costs, turnover | 12% | 0% | 0.0% |
| Risk decomposition / attribution | 12% | 0% | 0.0% |
| Scenario / stress / drawdown / VaR | 11% | 0% | 0.0% |
| **Total** | **100%** | | **≈ 48%** of *what is present*, **≈ 25%** of *what is needed* |

**Reading:** of the ~9 financial capabilities V1 attempts, roughly half are conceptually sound. But V1 attempts only about half of the ~17 capabilities the market evidence points to. **Two of the three financial capabilities the market weights most heavily — constraints/costs and attribution/decomposition — are entirely absent.**

### APPLICATION / SOFTWARE IMPLEMENTATION REUSABLE: **≈ 8%**

| Component | Lines | Reusable | Contribution |
|---|---:|---:|---:|
| `enhanced_dashboard.py` | 1153 | ~0% | ~0% |
| `efficient_frontier.py` | 191 | ~15% *(the `wᵀΣw` block)* | 1.6% |
| `asset_info.py` | 124 | ~70% *(data, minus errors)* | 5.1% |
| `input_handling.py` | 111 | ~5% | 0.3% |
| `data_fetcher.py` | 104 | ~10% *(yfinance call shape)* | 0.6% |
| `visualization.py` | 92 | ~0% | 0% |
| `portfolio_metrics.py` | 46 | ~30% *(cov + variance)* | 0.8% |
| `test_simple_dashboard.py` | 39 | 0% | 0% |
| **Total** | **1860** | | **≈ 8%** |

Zero of the required engineering foundations exist: no tests, no logging, no configuration, no reproducibility, no data-quality layer, no API boundary, no deployment story, no CI.

**The honest summary:** the *thinking* is roughly a quarter reusable; the *code* is roughly a twelfth. The decomposition idea and about 40 lines of correct linear algebra are what carries forward. **Rebuild, port selectively, and mine V1 for narrative.**

---

## 13. CAPABILITY TABLE

| CAPABILITY | MARKET SIGNAL | CURRENT STATE | CLASS | EFFORT | NOTES |
|---|---|---|---|---|---|
| **FINANCIAL LOGIC** | | | | | |
| Historical returns | Medium — universal input | `pct_change()`, correct | REUSE | Low | Simple returns; log-return option undocumented |
| Covariance matrix | High — CC&L, BCI name risk models | `cov() * 252`, correct | REUSE | Low | Sample covariance only; no shrinkage/factor model |
| Portfolio return | High | **Σ wᵢ·CAGRᵢ — wrong** | REWRITE | Low | Off by 1.48 pp vs true rebalanced CAGR. **Verify independently** |
| Portfolio volatility | High | `wᵀΣw`, correct | REUSE | Low | Port as-is |
| Sharpe ratio | Medium | Geometric ÷ arithmetic — inconsistent | REWRITE | Low | Hardcoded rf = 3%. **Verify independently** |
| Efficient frontier | Medium — commoditised by libraries | Random cloud mislabelled "frontier" | REWRITE | Medium | Sampler biased to simplex centre |
| Monte Carlo simulation | Low — differentiates little | Unseeded, biased | REWRITE | Medium | Keep only if MC serves a purpose an optimizer can't |
| Max-Sharpe logic | Medium | Best-of-sample; 4.7% Sharpe forgone | REWRITE | Low | SLSQP is fewer lines and exact |
| Min-volatility logic | Medium | Best-of-sample; 2.2% excess risk | REWRITE | Low | As above |
| **Optimization constraints** | **High — CC&L, BCI, PSP** | **None** | **MISSING** | Medium | Requires a real optimizer first |
| **Risk contribution / decomposition** | **High — PSP "decompositions", BCI, CC&L** | **None** | **MISSING** | Medium | Marginal + component contribution |
| Concentration analysis | Medium — BCI concentration risk | None | MISSING | Low | HHI / top-N / effective N |
| **Transaction costs** | **High — CC&L ×2, BCI** | **None** | **MISSING** | Low | Named explicitly in postings |
| **Turnover / rebalancing** | **High — BCI, Nicola ×2, Croesus** | **None** | **MISSING** | Low | Cheap; high signal |
| Maximum drawdown | Medium | None (claimed in README) | MISSING | Low | Easy win |
| VaR / CVaR | Medium — Clearwater names VaR/PFE/XVA | None (claimed in README) | MISSING | Low | Historical VaR is a few lines |
| **Scenario / stress analysis** | **High — OTPP SWIFT, PSP, BCI, BlackRock** | **None** | **MISSING** | Medium | Named platform category institutionally |
| **Attribution** | **High — CC&L, BCI, PSP, Nicola, d1g1t** | **None** | **MISSING** | Medium–High | Only capability all 4 personas share |
| **DATA** | | | | | |
| Market-data ingestion | High | yfinance, adjusted; sequential | REWRITE | Low | Keep `auto_adjust=True`; make it explicit |
| Caching | Medium | Excel cache, **no staleness check** | REWRITE | Medium | Undated cache silently reused |
| Date alignment | High | Implicit pandas join | REWRITE | Medium | Feeds the silent-drop bug |
| Missing observations | **High** | **`dropna(axis=1)` deletes the asset** | REWRITE | Medium | 1 missing price ⇒ 20% of portfolio gone |
| Invalid tickers | Medium | `print` + `continue` | REWRITE | Low | Caller never learns |
| Duplicate tickers | Medium | **No handling** | MISSING | Low | Silent overwrite ⇒ weight misalignment |
| **Data provenance** | **High — CPP lineage, BCI, Central 1** | **None** | **MISSING** | Medium | No source/as-of/currency/convention |
| **Data-quality checks** | **High — 8 orgs** | **None** | **MISSING** | Medium | Highest-recurrence market problem |
| Reconciliation | High — Nicola, PSP, BCI, HOOPP, FNZ | None | MISSING | Medium | Not present as a concept |
| **Synthetic OHLCV data** | 🔴 Disqualifying | **Fabricated O/H/L/V in state** | **REMOVE** | Low | `High = Close × 1.01` etc. |
| Ticker name map | Low | 3 factual errors; duplicated map | REWRITE | Low | TIPS→TIP, REI wrong, RSX delisted |
| **SOFTWARE ENGINEERING** | | | | | |
| Module boundaries | Medium | Reasonable split, leaky | REUSE (concept) | Low | Best structural idea present |
| Business-logic separation | High | Logic in view; I/O in library | REWRITE | Medium | `input()`/`print()` inside modules |
| State management | High | **Single global mutable dict** | REMOVE | — | Users share state across sessions |
| Input validation | High | Thin, guessy, silent coercion | REWRITE | Medium | Percent-vs-decimal guessing |
| Error handling | High | Broad excepts; recursive retry | REWRITE | Medium | Degrades to wrong output, not to failure |
| **Logging** | **High** | **Zero. 47 `print()`** | **MISSING** | Low | README claims "production-ready logging" |
| **Tests** | **High — 6+ orgs** | **Zero. Fake test file** | **MISSING** | Medium | `test_simple_dashboard.py` is hello-world |
| Test quality | High | N/A — none exist | MISSING | Medium | — |
| **Reproducibility** | **High — Problem 1** | **No seed; advice varies per run** | **MISSING** | Low | 7.7 pp weight swing between runs |
| Configuration | Medium | Hardcoded in ≥9 places | MISSING | Low | rf, lookback, 252, ports, paths |
| API layer | Medium | None (claimed in README) | MISSING | Medium | No service boundary |
| Deployment | Medium | `debug=True`, localhost, import-time I/O | REMOVE | Medium | Double-fetches on every start |
| Pinned dependencies | Low | Exact pins present | REUSE | Low | Genuine positive |
| **UI / COMMUNICATION** | | | | | |
| Current portfolio representation | Medium | Pie + 3 metrics + table | REWRITE | Low | Metric label wrong off the current portfolio |
| **Comparison workflows** | **High — Problem 4** | **None** | **MISSING** | Low | No before/after, no weight diff, no trades |
| **Explanations** | **High — all 4 personas** | Explains widgets, not findings | **MISSING** | Medium | No conclusion is ever stated |
| Interactive click-to-explore | Medium | **Advertised; 73 lines unreachable** | REMOVE impl / REUSE concept | Medium | Verified by AST at line 688 |
| File upload | Medium | **Broken; reports success** | REMOVE impl / MISSING | Low | `fetch_data("AAPL")` iterates characters |
| 60-second comprehension | **High** | **Fails 4 of 5 criteria** | MISSING | Medium | See §5.6 |
| Visual clutter | Medium | Emoji-heavy, consumer register | REMOVE | Low | Wrong register for all 4 personas |
| Misleading labels | 🔴 High | 8 identified | REMOVE | Low | See §5.8 |
| **DOCUMENTATION** | | | | | |
| **README claims vs reality** | 🔴 **Critical** | **22 verified discrepancies** | **REMOVE** | Low | See §6.1 |
| **Proficiency claims** | 🔴 **Critical** | **⭐⭐⭐⭐⭐ "Expert" ×4** | **REMOVE** | Low | Highest-severity finding |
| Methodology documentation | High — PSP requires it | `EFFICIENT_FRONTIER_EXPLAINED.md` is good | **REUSE** | Low | Best asset in the repo |
| Assumptions | High | None stated | MISSING | Low | ≥10 undocumented assumptions in code |
| Limitations | **High** | **None stated** | **MISSING** | Low | Stating limits is a professional signal |
| `PROJECT_GUIDE.md` | — | Documents non-existent files | REMOVE | Low | Assistant's first-person voice, public |
| `data/README.md` | — | Documents gitignored CSVs | REMOVE | Low | Contains author's local Windows path |
| LICENSE | Low | Badge present, **file absent** | MISSING | Low | Trivial fix |

---

## 14. Flagged for independent mathematical verification before reuse

Per the audit brief, these require a second, independent check before any line is carried into V2:

1. **Sharpe ratio** (`portfolio_metrics.py:39`) — confirm the intended return basis and that numerator and denominator agree; confirm risk-free rate convention (annual, matched to the horizon, de-annualised where needed).
2. **Portfolio return** (`portfolio_metrics.py:33`) — confirm the intended rebalancing convention and that the implementation matches it. Both candidate conventions were computed in §2.1; neither matches the current output.
3. **CAGR time base** (`portfolio_metrics.py:18`) — confirm calendar-time vs observation-count and the *n* vs *n−1* period convention.
4. **Annualisation factor 252** — confirm it is correct for the data frequency actually returned, given the code supports `1wk` and `1mo` via `desired_frequency` but hardcodes 252 everywhere.
5. **Any future risk-decomposition or attribution work** — these are the capabilities most often implemented subtly wrong, and the ones the market weights most heavily.

---

## 15. Audit reproducibility

- Repository cloned read-only at commit `aa558ec`; **no file in the existing application was modified.**
- All numeric claims were produced by an independent verification script run against a deterministic, seeded, correlated 4-asset × 1,260-day synthetic price series, importing V1's own functions unmodified. Synthetic input was chosen so that discrepancies are attributable to methodology rather than to market data.
- Control-flow claims (§5.1) were produced by `ast` parsing of `enhanced_dashboard.py`, not by reading.
- Claims of absence (tests, classes, type hints, logging, async, risk metrics) were produced by grep across all `.py` files and are stated as VERIFIED.
- The verification script is available on request and can be re-run to reproduce every figure in §2 and §3.
