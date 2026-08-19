# IMPLEMENTATION_STATE.md

**Owner: `implementation-coordinator`.** `ticket-builder` and `ticket-reviewer` must not edit this file.

Operational state only. Product decisions live in `MVP_SPEC.md`, `TECH_SPEC.md`, `BUILD_BACKLOG.md`.

---

## Current

```
ACTIVE_TICKET:              0.2
STATUS:                     PENDING
BASELINE_COMMIT:            <set by coordinator at ticket start>
REVIEW_CYCLE:               0
LAST_DETERMINISTIC_RESULT:  none
LAST_REVIEW_RESULT:         none
LAST_PASSED_TICKET:         none
LAST_COMMIT:                <clean-rebuild commit; see ticket log>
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
| 0.2 | **ACTIVE** | — | — | — | First active implementation ticket. |

---

## Why 0.1 is superseded rather than passed

Ticket 0.1's acceptance criterion was *"The V1 README contains no claim contradicted by V1_AUDIT.md §6.1."*

A rewritten V1 README was produced, but it was never committed and never went through blind review. The clean rebuild then removed the V1 working tree entirely, so the file that criterion governs is no longer part of the active project.

The ticket is therefore closed as **superseded**, not **passed**. Recording it as `PASS` would assert a verification that never happened.

The credibility concern 0.1 existed to address is handled by the new `README.md`, which describes the rebuild without claiming unimplemented capabilities. That README is part of the clean-rebuild commit and is subject to normal review from Ticket 0.2 onward.

---

## Known items for the coordinator

**1 — `.gitignore` is inherited from V1 and excludes files V2 will need.**
The V1 `.gitignore` contains `*.csv`, `*.xlsx` and `*.json` exclusions. `TECH_SPEC.md` requires committed fixture data — frozen price panels and sample portfolio CSVs — so those patterns would silently prevent fixtures from being tracked, which is precisely the class of silent-omission failure this project exists to avoid.

Ticket 0.2 (`New repository scaffold`) explicitly covers `.gitignore`. **Resolve this inside 0.2.** It is not an escalation; it is a known task with a known owner.

**2 — First ticket is 0.2.** Tickets 0.3 through 0.5 follow in the order given in `BUILD_BACKLOG.md` Phase 0.

---

## Agent invocation log

Appended by the coordinator. Exists so a human can audit that only `ticket-builder` and `ticket-reviewer` were ever spawned.

| # | Timestamp (UTC) | Agent | Ticket | Cycle | Outcome |
|---|---|---|---|---|---|
| — | — | — | — | — | *(none yet)* |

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
