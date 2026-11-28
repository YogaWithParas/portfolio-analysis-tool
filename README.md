# Portfolio Decision Engine

[![CI](https://github.com/YogaWithParas/portfolio-analysis-tool/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/YogaWithParas/portfolio-analysis-tool/actions/workflows/ci.yml)

A ground-up rebuild of the earlier Portfolio Analysis Tool.

The first version explored Modern Portfolio Theory in a Dash dashboard. It worked well enough to learn from, and an audit of it — kept in `research/V1_AUDIT.md` — found problems serious enough that extending it was the wrong move: results that changed between runs, assets silently dropped when market data had gaps, two different definitions of return plotted on the same chart, and no tests over any of the financial logic.

This rebuild is organised around the things that audit found missing.

## What the rebuild focuses on

- **Financial correctness** — one explicitly stated return convention used everywhere, with calculations verified against independently hand-computed reference values.
- **Data quality** — market data validated before anything is computed, with its source and as-of date recorded. No asset is ever silently dropped, substituted or reweighted.
- **Reproducibility** — the same inputs produce the same result, with a run record that makes it checkable.
- **Constrained portfolio construction** — a real numerical optimizer working under position limits, transaction costs and turnover, rather than random sampling.
- **Decision-ready output** — a comparison of the current and proposed portfolios, the trades required, and a written explanation of what changed and why.

## Status

**Implementation is in progress.** Nothing above is finished yet.

This README describes what is being built, not what currently runs. It will be updated to describe actual behaviour as capabilities land, and it will not claim a capability before that capability exists.

## Project documents

| Document | Contents |
|---|---|
| `MVP_SPEC.md` | What is being built and why |
| `TECH_SPEC.md` | How — the eight-stage pipeline contracts and the conventions register |
| `BUILD_BACKLOG.md` | Order of work, acceptance criteria, and the Application Ready gate |
| `research/` | The market research and the V1 audit the plan is grounded in |

## The original version

The first implementation is preserved in this repository's history at the tag **`v1-original`**.

```bash
git show v1-original          # the tagged commit
git checkout v1-original      # inspect the original working tree
```

It was removed from the active working tree rather than kept in a `legacy/` folder, because a clean tree is easier to reason about and Git already keeps the history.

---

Educational and portfolio project. Not investment advice.

## Development roadmap

See [Portfolio Analyst extension proposal](PORTFOLIO_ANALYST_PLAN.md) for the proposed upgrade and its acceptance criteria.
