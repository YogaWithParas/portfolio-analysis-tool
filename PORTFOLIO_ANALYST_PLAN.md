# Portfolio Analyst Agent build plan

## Placement and scope

This is a proposal for a post–Application Ready extension. Follow [CLAUDE.md](CLAUDE.md) and [BUILD_BACKLOG.md](BUILD_BACKLOG.md) for the existing harness, scope, and sequence. Before implementing this proposal, obtain scope approval and add scoped tickets to the authoritative backlog. Continue to use the existing deterministic engine as the source of numerical results.

## Existing integration points

- `portfolio_decision_engine/api/app.py` invokes `run_full_pipeline` and exposes the downloadable run record at `GET /runs/{execution_id}/record`.
- `pipeline/context.py` defines the run record, identity, stages, results, and provenance.
- `adapters/market_data.py` already supplies a yfinance provider. Fixture paths support reproducible demos without external prices.
- Reuse the existing Jinja result view and Docker entry point. Preserve analytics conventions, quality checks, optimization rules, and recorded run identity.

## Build order

1. **Week 10 — Evidence contract.** Add `portfolio_decision_engine/agents/evidence.py` to transform a run record into typed, citable evidence. Carry execution ID, as-of date, data source, stage outcomes, and stable metric references with units. Start with balanced, bad-input, and broken-data fixtures.
2. **Week 11 — Bounded workflow.** Add `portfolio_decision_engine/agents/graph.py`. The supervisor coordinates Research to retrieve approved notes and provenance, Analyst to assemble a memo with metric references, and Critic to flag unsupported conclusions or missing caveats. Reuse Policy Pal’s retrieval contract through a local notes adapter so this demo runs independently. Reuse the engine for calculations and price provenance.
3. **Week 12 — Validation.** Add `portfolio_decision_engine/agents/validation.py`. Models emit references and code renders numbers from validated record fields. Check references, units, dates, note citations, and run eligibility. Permit at most one revision, then surface a bounded failure or available diagnostics. Exercise fabricated Sharpe, invalid citations, and failed price-quality runs.
4. **Week 13 — UI and traces.** Add a Generate decision memo action to the existing result view and `POST /runs/{execution_id}/memo`. Record the execution ID, route, latency, token usage, and budget outcome. Cap iteration and model spend. Use LangSmith for sanitized demo traces.
5. **Week 14 — Deploy and publish case study.** Extend the existing Docker deployment. Compare the deterministic explanation and agent memo on identical fixture runs. Show what the memo adds, one rejected output, and observed cost and latency.

## First ticket after scope approval

Build and test the evidence adapter. A balanced run should resolve metric references to exact values from its record. Failed runs should expose diagnostics without presenting unavailable risk or optimization metrics. Preserve the current result and record outputs.

## Demo

Ask what a rebalance improves, what it costs, and which mandate constraint matters most. Show links from the memo to the engine evidence and demonstrate a failed-data run that produces diagnostics.
