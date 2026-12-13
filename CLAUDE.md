# CLAUDE.md — Portfolio Decision Engine

## This repository

One repository, `portfolio-analysis-tool`, which is now the Portfolio Decision Engine. There is no separate V2 repository.

The original implementation was removed from the active working tree in a clean rebuild and is preserved in history at the tag **`v1-original`**. Do not reintroduce V1 code into the working tree, and do not reuse V1 financial logic without independent verification — `research/V1_AUDIT.md` records specific defects in it, including a wrong portfolio-return formula and silent asset dropping.

## Authoritative documents

Product scope is frozen and defined by three documents. Nothing else overrides them:

- **`MVP_SPEC.md`** — what is being built and why
- **`TECH_SPEC.md`** — how, including the eight-stage pipeline contracts and the conventions register
- **`BUILD_BACKLOG.md`** — order of work, ticket definitions, acceptance criteria, and the Application Ready gate

`research/` holds the evidence these were derived from. `research/V1_AUDIT.md` explains why several invariants exist and is worth reading before changing them.

## Automated implementation

Implementation runs through an agentic harness defined in **`.claude/HARNESS_PROTOCOL.md`**. Read it before doing implementation work here.

- **`implementation-coordinator`** owns sequencing. It selects the next backlog ticket, runs deterministic checks, invokes review, commits on pass, and advances. It does not write product code.
- **`ticket-builder`** implements exactly one ticket, including its tests. It cannot change scope, edit the specs, touch `IMPLEMENTATION_STATE.md`, commit, or push.
- **`ticket-reviewer`** reviews that ticket independently and **blind** — it never receives the builder's reasoning or self-assessment. It is read-only on source, enforced both by its tool list and by a `PreToolUse` shell guard. It reports findings; it never repairs code.

`IMPLEMENTATION_STATE.md` is the operational state file and is owned solely by the coordinator.

The loop is: build → deterministic checks → blind review → fix or dispute → re-check → re-review → pass → commit → next ticket.

## Human involvement

Humans are contacted only under the escalation policy in `.claude/HARNESS_PROTOCOL.md` §7 — spec contradictions, frozen-scope changes, broken or ambiguous acceptance criteria, unanswered financial-methodology decisions, unresolved builder/reviewer disagreement after two cycles, pressure to weaken an invariant or test, credentials or destructive external actions, destructive git operations, unsafe working-tree state, and decisions with product consequences the specs do not determine.

Routine debugging, naming, in-scope refactors, fixing tests, ordinary review findings, and local commits are handled without asking.

The harness also stops at the **Application Ready gate** and hands back to the human.

## Standing rules

- Never `git push` automatically.
- Never rewrite Git history. The `v1-original` tag and everything before it must remain reachable.
- Never weaken or delete a test to make a ticket pass.
- Never silently drop, substitute or reweight an asset — see `TECH_SPEC.md` §4 STAGE 2. This is the project's defining behavioural commitment.
- Never silently relax a mandate rule to obtain a solution.
- One return convention on the risk/return plane; μ and Σ are computed once and passed by reference.
- Report evidence, not confidence. No self-rating in agent output.
- The README describes what exists, never what is planned.

## Portfolio Analyst extension

Read [PORTFOLIO_ANALYST_PLAN.md](PORTFOLIO_ANALYST_PLAN.md) when asked to plan or build the Portfolio Analyst Agent. It documents proposed post–Application Ready work. Follow the authoritative specs and backlog for implementation sequencing.
