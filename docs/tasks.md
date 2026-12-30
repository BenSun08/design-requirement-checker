# Design Requirement Checker — Tasks

The actionable execution and backlog document. It does not define product
semantics ([spec.md](spec.md)), engineering invariants
([constitution.md](constitution.md)) or technical decisions
([plan.md](plan.md)).

## Active work

P1 on `fix/summary-only-evidence` requires manual review for identity hits
confined to [function summaries](spec.md#6-matching-semantics). The
[regressions](history/verification-records.md#matching-rule-revisions)
cover source navigation, the exceptions filter and existing GN comparisons.
Keep these cases in the matching and review suites.

The [unchanged grid rule](history/verification-records.md#matching-rule-revisions)
on `fix/identical-grid-revisions` retains the revision warning while allowing
GN association for identical grids. Keep changed grids and other exclusions
in the regression suite for [ingestion scope](spec.md#7-document-ingestion-scope).

All ten authorized [desktop polish and performance tasks](plans/ux-performance.md)
have merged in the order below. macOS and Windows CI passed on each merged
revision. See the [delivery record](history/desktop-polish.md) for measured
outcomes and validation gaps.
Task 6, Task 7 and the V0.2 backlog remain separate.

| Priority | Work and acceptance | Depends on | State |
| --- | --- | --- | --- |
| P0 | [PERF-00](plans/ux-performance.md#perf-00) Reproducible production-path benchmark | — | [Merged](history/desktop-polish.md#perf-00) |
| P0 | [PERF-01](plans/ux-performance.md#perf-01) Filter and search without rebuilding rows | PERF-00 | [Merged](history/desktop-polish.md#perf-01) |
| P1 | [UX-01](plans/ux-performance.md#ux-01) Preserve selected evidence and scroll | PERF-01 | [Merged](history/desktop-polish.md#ux-01) |
| P1 | [UX-02](plans/ux-performance.md#ux-02) Scope search, filters and focus to the active workspace | UX-01 | [Merged](history/desktop-polish.md#ux-02) |
| P1 | [UX-03](plans/ux-performance.md#ux-03) Compact warnings and align the market header | — | [Merged](history/desktop-polish.md#ux-03) |
| P1 | [UX-04](plans/ux-performance.md#ux-04) Explain recovery and unsaved changes | UX-03 | [Merged](history/desktop-polish.md#ux-04) |
| P2 | [PERF-02](plans/ux-performance.md#perf-02) Refresh only changed checklist rows | PERF-00 | [Merged](history/desktop-polish.md#perf-02) |
| P2 | [PERF-03](plans/ux-performance.md#perf-03) Reuse style resolution within one DOCX | PERF-00 | [Merged](history/desktop-polish.md#perf-03) |
| P2 | [PERF-04](plans/ux-performance.md#perf-04) Bound rendering for many occurrences | PERF-00, UX-01 | [Merged](history/desktop-polish.md#perf-04) |
| P3 | [PERF-05](plans/ux-performance.md#perf-05) Profile matching and optimize only confirmed costs | PERF-00 | [Merged](history/desktop-polish.md#perf-05) |

When starting an authorized task, record its branch or PR, active status
and next action here. Deliver one reviewed PR at a time and verify both
CI jobs on the merged revision before starting the next task. On completion
link the revision, measured evidence and remaining gaps in [history](history/).

## Status legend

```text
[x]  implemented and merged to main
[ ]  open / not started
CANDIDATE  implemented on a review branch, pending merge
DEFERRED  intentionally postponed by the owner for the v0.1 milestone
BLOCKED   cannot proceed without external input (evidence, decision, access)
AWAITING APPROVAL  requires explicit owner authorization before starting
```

## Completed work

See [milestones](history/milestones.md) for the demo, UI fidelity, Windows
regressions and offline study pack. The links below preserve entry points
into the original records. Archived checklists describe their own revision.

## Deferred validation (DEFERRED by owner for the v0.1 internal-demo milestone)

These remain prerequisites before any production/pilot readiness claim. Do
not start them without explicit owner authorization.

**Task 6 — historical measurement (BLOCKED on evidence, not code):**

```text
[ ] obtain a real/sanitized independently labelled historical corpus
[ ] execute Task 6 real measurements (precision/recall, strike accuracy,
    comparison accuracy, unresolved rate, coverage/unsupported rate,
    review-time change — all with denominators)
[ ] classify historical discrepancies (extraction / matching / normalization /
    configuration / policy / unsupported-scope)
[ ] fix agreed high-impact failures with regression tests
[ ] agree production release thresholds with the owner
```

**Task 7 — Windows deployment validation (AWAITING APPROVAL):**

```text
[ ] clean Windows 10 x64 deployment, standard user, no admin
[ ] clean Windows 11 x64 deployment, standard user, no admin
[ ] standard-user / no-admin matrix
[ ] fully offline clean-machine test (no cached prerequisites)
[ ] company Python 3.8 present / unchanged coexistence test
[ ] Python absent machine test
[ ] enterprise endpoint-protection / execution-policy behavior recorded
[ ] application replacement / upgrade preserves baseline data
[ ] formal error-log location validation
```

**Existing manual-validation gaps (DEFERRED):**

```text
[ ] Windows DPI scaling matrix
[ ] Chinese-input (IME) validation matrix
[ ] long-description layout validation at target window sizes
[ ] target-desktop screenshots inspection
```

## DOCX inline omissions

[Inline omissions and compatibility wrappers](history/verification-records.md#docx-inline-omissions)

## DOCX candidate findings

[Review findings, probes and regression evidence](history/verification-records.md#docx-candidate-findings)

## Matching follow-up

[Matching and description comparisons](history/verification-records.md#matching-follow-up)

## F11 market-specific checklists

[Market storage, selector and desktop acceptance](history/market-workflows.md#f11-market-specific-checklists)

## F12 market administration

[Catalog, retirement and acceptance](history/market-workflows.md#f12-market-administration)

## V0.2 backlog (PROPOSED — unscheduled, not committed)

Feature definitions and constraints: [spec.md §14](spec.md). Phasing:
[plan.md §8](plan.md). No dates are assigned; each item requires an explicit
product decision before scheduling.

```text
[ ] result / report export
[ ] enhanced textual diff display
[ ] drag-and-drop DOCX import
[ ] fuzzy candidate matching for human review (labelled similarity only)
[ ] optional manual confirmation / review workflow on UNRESOLVED items
[ ] improved internal document preview
[ ] customer or order templates (separate from F11 market checklists)
[ ] baseline version / history support
```

## Future backlog (EXPLORATORY — NOT COMMITTED)

Requires an explicit owner product decision **and** authorization before any
planning or implementation:

```text
[ ] semantic / LLM fallback matching
[ ] RAG over requirement corpora
[ ] generated corrections / suggested wording
[ ] DOCX editing or rewriting (violates current source-immutability principle)
[ ] Word integration / automation
[ ] reviewer comments and multi-user team synchronization
[ ] cloud / shared baseline infrastructure
[ ] rule-version management workflows
```

## Maintenance tasks

```text
[ ] bug fixes (reproduce with a focused regression test first)
[ ] small demo usability fixes
[ ] documentation maintenance (keep the four canonical docs consistent)
[ ] keep CI green on macOS + Windows, Python 3.13
```

## Definition of ready

1. A new feature has defined semantics in [the spec](spec.md), a defect
   has a failing regression, or a documentation, tooling or benchmark task
   has an observable acceptance case.
2. The change respects the [engineering constraints](constitution.md).
3. All required evidence and applicable owner approvals are in place.
4. The work fits a focused branch with reviewable subtasks.

## Definition of done

1. Focused regressions pass with independently written expected outcomes.
2. Run the [full quality gates](engineering/testing.md) and inspect failures.
   Both supported platforms pass on the reviewed revision.
3. [Review the diff](engineering/review.md), resolve blocking issues and
   update affected documentation with observed behavior and evidence gaps.
4. Follow [change governance](constitution.md#12-change-governance-rules)
   and the [delivery procedure](engineering/delivery.md). Confirm the
   explicit merge and both post-merge CI jobs on main. If the user limits
   delivery or a gate blocks it, report that boundary and remaining work.

## Post-merge review of PR #29

[Follow-up and worker retirement](history/review-remediation.md#post-merge-review-of-pr-29)

## Whole-repository review remediation

[Review matrix and clean candidate verification](history/review-remediation.md#whole-repository-review-remediation)
