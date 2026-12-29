# Milestones and completed work

Historical snapshot. Status, pending steps and evidence here refer to the
revisions under review at the time. See [current work](../tasks.md) and
[engineering decisions](../plan.md) before acting on any checklist.

## 5. Completed milestones

**Task 1 — technical validation (spikes).** S1/S2 (DOCX fidelity, locations,
coverage), S6 (deterministic rules and scale) and the persistence-validation
spike executed on macOS with synthetic fixtures and hand-written expected
labels. Result: the ingestion, matching and persistence contracts were
selected before production code. Caveat: S3 (Windows deployment) was never
executed; all spike evidence is synthetic-fixture evidence.

**Task 2 — real DOCX ingestion.** Domain value models, the validated
python-docx + OOXML adapter, `import_document` with categorized failures,
and a minimal Qt document view. A same-day remediation pass closed ingestion
gaps: hyperlink-wrapped runs extracted, header/footer variants detected,
known unsupported structures force LIMITED, default style resolved from
`w:default="1"`, distinct read-failure categories, whitespace-preserving
preview. 100 tests.

**Task 3 — deterministic verification.** Production `matching.py` plus the
verification domain models, implementing exactly the validated S6 contract:
allowlist normalization with raw-offset traceability, exact/normalized/alias
detection from configured phrases only, forward-only spans with explicit
uncertainty reasons, span-level strike coverage, the confirmed truth table,
retained conflicting evidence, independent comparison, cooperative
cancellation, deterministic ordering, rule revision `task3-v1`. 245 tests; a
later remediation moved the cancellation checkpoint to immediately before
each (item, block) candidate search without changing matching policy.

**Task 4 — Qt review workspace.** 13 reviewable subtasks: `UiState`
lifecycle driving enablement, monotonic operation-generation token,
off-thread import/verification workers, QSplitter list/detail workspace,
summary counts with the total invariant, priority ordering, six filters plus
search over cached results, multi-evidence selector, reconstructed source
context with span highlighting, persistent LIMITED notice, keyboard
navigation, scoped MISSING wording. 317 tests. A teardown-segfault fix
established the "never destroy a running QThread" ownership rule.

**Task 5 — baseline management and persistence.** `baseline_store.py` with
the two-temp-file atomic save, `.bak` recovery, strict `schemaVersion = 1`
validation and `UnsupportedBaselineSchemaError` on both load and save; the
checklist and item-editor dialogs with stable item/alias identities,
duplicate-code rejection and name/phrase overlap warnings; explicit startup
baseline conditions; result invalidation with stale suppression. 493 tests
after a 12-commit remediation pass.

**Task 6 — evaluation tooling only.** `validation/` (schema, harness,
metrics, report renderer, README workflow) plus
`scripts/run_historical_validation.py`, self-tested against synthetic
fixtures. 552 tests. **The task is BLOCKED, not complete**: no independently
labelled historical corpus has been supplied, so every metric is NOT
MEASURED (denominator 0) and thresholds remain proposals with PENDING OWNER
APPROVAL.

**Demo closeout (2026-09-23).** Owner decision to stop formal validation for
this milestone and close as v0.1 Internal Demo. Documentation-only slice:
status/evidence/runbook docs written and de-drifted, `pyproject` description
updated. No tag, no GitHub Release.

## Completed work

```text
[x] S1/S2 DOCX fidelity, locations and coverage spikes
[x] S6 deterministic rules and scale spike
[x] Baseline persistence validation spike (atomic-save contract corrected)
[x] Task 2 — real DOCX ingestion (+ ingestion/coverage remediation)
[x] Task 3 — deterministic verification engine (+ cancellation-checkpoint remediation)
[x] Task 4 — Qt review workspace (background import/verify, cancel, stale suppression,
           summary, ordering, filters, search, multi-evidence, source context, LIMITED notice)
[x] Task 5 — baseline management and persistence (checklist/editor dialogs,
           atomic JSON store, backup recovery, startup conditions, invalidation)
[x] Task 6 — evaluation tooling only (validation/ schema, harness, metrics, report, CLI)
[x] v0.1 demo documentation closeout
[x] Cross-platform CI (macOS + Windows, Python 3.13) and Windows onedir build workflow
[x] Documentation consolidation into constitution / spec / plan / tasks
```

Detailed subtask history and commit SHAs live in Git, not here.

## Prototype visual fidelity follow-up (merged in PR #15)

UI.1–UI.5 refine proportions, typography, import/review/management layout and
structural layout tests. This is presentation polish over the existing
prototype-parity implementation. Matching, extraction, persistence and
worker lifecycle are unchanged. Windows screenshot inspection at 100% and
125% remains NOT RUN; see [plan.md §6](../plan.md) for evidence boundaries.

## Windows pytest regression follow-up (merged in PR #16)

First-launch startup tests use temporary baseline storage and visible-action
assertions. A reproduced worker-retirement ownership gap is fixed for import
and verification. Stale-import tests now synchronize actual completion orders
and guarantee release of blocking fakes before teardown. Local checks and
Windows repetition evidence are recorded in [plan.md §6](../plan.md); final
branch CI is reported in the PR. This maintenance slice does not start Task 6
or Task 7.

## Offline repository study pack (merged in PR #18)

Owner-authorized developer tooling: manual Actions build, focused static
graphs, source-grounded guides, offline source references, learning exercises,
local-resource validation and one transfer ZIP. Production code and runtime
dependencies are unchanged. Implementation decisions and local build usage
are recorded in [plan.md](../plan.md); reader instructions are in README.
Remote workflow execution/artifact upload and company Windows-browser smoke
validation remain NOT RUN until separately observed. This does not start
Task 6 measurement, Task 7 application deployment or V0.2 product features.
