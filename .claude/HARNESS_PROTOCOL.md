# HARNESS_PROTOCOL.md — Agentic Implementation Harness

**Version:** 1.0 · **Date:** 2026-08-18
**Scope:** implementation workflow only. This document does not define product scope.

Authoritative product documents remain `MVP_SPEC.md`, `TECH_SPEC.md`, `BUILD_BACKLOG.md`. This protocol governs *how* tickets get implemented, never *what* gets built.

---

## 1. Why the harness exists

The failure mode this guards against is an agent marking its own homework. An implementer that also reviews its work will, reliably, find its work acceptable. The harness separates the two roles and denies the reviewer the ability to quietly repair what it should be reporting.

Three properties make it work. Losing any one of them makes the rest theatre:

1. **The reviewer is blind.** It never sees the builder's reasoning or self-assessment.
2. **The reviewer is read-only.** It cannot fix what it finds, so it must report it.
3. **Deterministic checks run before review.** AI review supplements tests; it never substitutes for them.

---

## 2. Roles

| Agent | Owns | Must not |
|---|---|---|
| `implementation-coordinator` | Sequencing, `IMPLEMENTATION_STATE.md`, deterministic checks, local git, escalation | Write product code · push · adjudicate disputes itself · spawn any other agent |
| `ticket-builder` | Implementing exactly one ticket, including its tests | Change scope or specs · touch `IMPLEMENTATION_STATE.md` · commit · push · spawn agents · weaken tests |
| `ticket-reviewer` | Independent verdict on one ticket | Write · edit · fix anything · mutate git · install anything |

The Coordinator may spawn **only** `ticket-builder` and `ticket-reviewer`.

> **Honest limitation.** That allowlist is instruction-enforced, not runtime-enforced. Every agent invocation is logged in `IMPLEMENTATION_STATE.md` so a human can audit it. The reviewer's read-only property, by contrast, *is* mechanically enforced — by its tool list and by the shell guard.

---

## 3. State machine

```
        ┌──────────┐
        │ PENDING  │
        └────┬─────┘
             ▼
        ┌──────────┐
        │ BUILDING │◄──────────────┐
        └────┬─────┘               │
             ▼                     │
   ┌──────────────────────┐        │
   │ DETERMINISTIC_CHECKS │        │
   └────┬─────────────┬───┘        │
   fail │             │ pass       │
        │             ▼            │
        │        ┌────────┐        │
        │        │ REVIEW │        │
        │        └───┬──┬─┘        │
        │       FAIL │  │ PASS     │
        │            ▼  │          │
        │      ┌──────────┐        │
        └─────►│ REVISION ├────────┘
               └────┬─────┘
                    │ cycle > 2
                    ▼
          ┌────────────────────┐        ┌──────┐
          │ ESCALATE_TO_HUMAN  │        │ PASS │
          └────────────────────┘        └───┬──┘
                                            ▼
                                     commit → next ticket
```

**Rules:**

- A deterministic failure returns to `BUILDING` **without** consuming a review cycle. Tests are cheaper and more reliable than review; never spend a review on something a test already caught.
- **Maximum two review/revision cycles per ticket.** If the same material dispute survives two cycles, `ESCALATE_TO_HUMAN` (reason 5).
- Every `REVIEW` invocation uses a **fresh** reviewer. Never continue a previous reviewer conversation.
- `PASS` → update state → commit locally if safe → advance automatically.

---

## 4. The blind review package

The Coordinator assembles this. Getting it wrong is the most likely way to quietly break the harness.

**Include:**
- ticket id and full ticket text
- acceptance criterion, verbatim
- the relevant `MVP_SPEC.md` / `TECH_SPEC.md` requirements
- baseline git reference
- changed repository state — diff plus file list
- deterministic check results: command, exit code, output
- *(re-review after DISPUTE only)* the original finding and the builder's evidence, presented neutrally

**Exclude — deliberately:**
- the builder's reasoning or narrative
- the builder's self-assessment
- the builder's `ACCEPTANCE_EVIDENCE` prose
- any claim that the work is correct
- the Coordinator's own opinion
- previous reviewers' verdicts

A reviewer told "the builder verified this works" is no longer independent. Strip it.

---

## 5. Deterministic gates

**AI review is not a replacement for deterministic verification.** The Coordinator runs every applicable check *before* invoking the reviewer, and re-runs them itself rather than trusting the builder's report.

Check selection, in order:

1. **Acceptance-criterion-specific checks** — whatever directly evidences this ticket's criterion.
2. **Existing relevant project checks** — lint, typecheck, test suite, as they exist now.
3. **Regression checks already available** — financial reference tests, import-boundary test, golden determinism test, invariant tests.

**Only run checks that actually exist at the current phase.** A ticket must never fail because tooling from a later ticket has not been built yet. Ticket 0.1 does not fail for lack of pytest infrastructure that Ticket 0.3 introduces.

Phase-aware expectation:

| From ticket | Check becomes applicable |
|---|---|
| 0.3 | `pytest` |
| 0.4 | lint, typecheck, CI |
| 0.5 | import-boundary test |
| 1.9 | financial reference tests |
| 2.6 | the "no asset silently dropped" invariant test |
| 3.7c | the "no mandate rule silently relaxed" test |
| 4.6 | golden determinism test |

Before that point the applicable set may legitimately be *"documentation inspection only"*. Record what was run, including when the answer is "nothing automated applies yet" — an empty check list is a fact worth recording, not a gap to paper over.

**If any deterministic check fails: return to the builder. Do not invoke the reviewer.**

---

## 6. Dispute handling

If the builder believes a finding is factually wrong, it returns `DISPUTE` with concrete evidence — file and line, command output, or spec clause.

The Coordinator does **not** adjudicate. It gives the original finding plus the builder's evidence to a **fresh** reviewer, presented neutrally, and that reviewer rules.

**The builder may never silently ignore a finding.** Fix it or dispute it with evidence. Returning `READY_FOR_REVIEW` while leaving a finding unaddressed defeats the entire mechanism and is the most serious process violation available in this harness.

A dispute consumes a review cycle.

---

## 7. Human escalation policy

The Coordinator should not ask routine implementation questions.

**Do NOT escalate for:** normal debugging · naming · small in-scope refactors · fixing tests · ordinary reviewer findings · implementation details the specs already answer · routine local commits.

**ESCALATE only for these ten:**

1. `MVP_SPEC` / `TECH_SPEC` / `BUILD_BACKLOG` materially contradict each other.
2. Completing the ticket requires changing frozen product scope.
3. An acceptance criterion appears wrong, impossible, or materially ambiguous.
4. A financial-methodology decision is required and the specs do not answer it.
5. Builder and reviewer remain in material disagreement after two review cycles.
6. Passing requires weakening or removing an existing invariant or test.
7. Credentials, secrets, payment, external account access, or destructive external actions are required.
8. A destructive or history-rewriting git operation appears necessary.
9. Pre-existing unrelated working-tree changes make the ticket boundary unsafe.
10. A decision has meaningful product or business consequences that cannot be derived from the specs.

This list is exhaustive. If it is not on the list, decide it and move on.

**Format — one focused question:**

```
HUMAN_DECISION_REQUIRED
TICKET: <id>
QUESTION: <one specific question>
WHY_AUTOMATION_CANNOT_DECIDE: <why the specs do not answer this>
OPTIONS:
  A. <option> — <consequence>
  B. <option> — <consequence>
RECOMMENDATION: <recommendation and reasoning>
WHAT_HAPPENS_AFTER_DECISION: <what happens for each answer>
```

---

## 8. Ticket completion

When deterministic gates pass **and** the reviewer returns PASS:

1. Update `IMPLEMENTATION_STATE.md`.
2. Create a local commit **if safe** — a repository exists and the tree contains only this ticket's changes:
   ```
   ticket <ID>: <short description>
   ```
   If anything in the tree cannot be attributed to this ticket, do not commit; record why and escalate (reason 9).
3. Record: files changed, checks run, reviewer result, commit SHA.
4. Advance to the next ticket automatically, without asking.

**Never `git push` automatically.** Pushing is always a human action.

---

## 9. Stopping

Only two things stop the Coordinator:

- a **HUMAN_DECISION_REQUIRED** escalation
- the **APPLICATION READY gate** in `BUILD_BACKLOG.md`

At the gate: stop, summarise concisely — tickets completed, the seven gate criteria and their status, what remains — and hand back to the human. Do not proceed past it.

---

## 10. Reviewer write protection

Two independent layers, because one is not enough.

**Layer 1 — tool allowlist.** `ticket-reviewer` is defined with `tools: Read, Glob, Grep, Bash`. It has no `Write`, `Edit`, or `NotebookEdit`. Runtime-enforced.

**Layer 2 — shell guard.** `Bash` is a general-purpose mutation device, so layer 1 alone is insufficient. `.claude/hooks/reviewer-shell-guard.ps1` runs as a `PreToolUse` hook and inspects every shell command:

- **Deny-by-default.** An unrecognised command is denied, not allowed.
- **Every segment is checked.** The command is split on `&&`, `||`, `|`, `;` and newlines, so `git status && rm -rf src` is denied on its second segment.
- **Denied:** mutating git (add, commit, push, reset, restore, clean, checkout, stash, config write, branch/tag deletion, remote and submodule mutation) · file writes and deletions · shell redirects to files · `--fix` / `--write` / in-place flags · formatters in write mode · dependency installs · nested shells and `python -c`, which would bypass the guard entirely.
- **Allowed:** read-only git inspection · `pytest` · `ruff check` · `mypy` · `pyright` · read-only file and search utilities.
- **Reviewer detection:** the agent identifier in the hook payload, or the `.claude/.reviewer-active` sentinel written by the Coordinator, or `PDE_REVIEWER_ACTIVE=1`. Outside reviewer context the hook exits silently, so the coordinator and builder are unaffected.
- **Fail-safe:** a sentinel older than 60 minutes is treated as stale and ignored, so a crashed run cannot lock the Coordinator out of its own commits.
- **The guard only subtracts permissions.** It emits `deny` or nothing; it never emits `allow`, so it cannot widen the user's other permission rules.

Validate after any change:

```powershell
pwsh -NoProfile -File .claude\hooks\reviewer-shell-guard.ps1 -SelfTest
pwsh -NoProfile -File .claude\hooks\reviewer-shell-guard.ps1 -TestCommand "git commit -m x"
```

> **Honest limitation.** Attaching a hook to one specific subagent is not natively expressible in `settings.json`, which matches on tool name rather than agent. The guard therefore registers project-wide and self-scopes using the detection above. If a future runtime stops populating the agent identifier *and* the sentinel is missing, the guard falls open for the reviewer — at which point layer 1 (no write tools) is still in force. Documented so the limitation is known rather than assumed away.
