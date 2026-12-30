# Design Requirement Checker Constitution

This document defines the non-negotiable engineering and product principles,
architectural boundaries, domain invariants, quality/validation rules and
scope-governance rules for this repository. It should change rarely; any
change here is a deliberate governance decision, not an implementation
convenience.

## 1. Purpose

A local desktop tool that checks engineering `.docx` documents against a
maintained checklist baseline and presents explainable, deterministic results
for human engineering review. Engineers select the market whose checklist
applies to a design requirements document.
Drive-module and master/slave domain-controller documents share this workflow.

## 2. Source-of-truth hierarchy

```text
constitution.md   (this file — principles and invariants; changes rarely)
      ↓
spec.md           (what the product is — requirements, semantics, UX, limitations, future features)
      ↓
plan.md           (how it is built — stack, architecture decisions, milestones, roadmap)
      ↓
tasks.md          (what work exists — completed / deferred / backlog)
```

When documents conflict, the higher document wins. [AGENTS.md](../AGENTS.md)
and [README.md](../README.md) route readers to the relevant sections.
[Supporting material](engineering/development.md#where-documentation-belongs)
explains execution or preserves evidence. These four documents own current policy.

## 3. Core engineering principles

Every result must be explainable from source evidence (**traceability**).
Identical inputs and rule revision must produce identical outputs
(**determinism**). Unsupported, ambiguous, conflicting or partially known
cases must never be silently converted into confident results (**explicit
uncertainty**). Human engineering judgment remains authoritative — the tool
surfaces evidence; it never accepts or rejects a design. The application is
local and offline: no telemetry, network calls, cloud storage or automatic
external fetches. The source `.docx` is immutable; the application never
modifies it.

No AI, fuzzy matching, hidden heuristics, services or generic frameworks may
be added unless a future task explicitly authorizes them.

These distinctions are permanent:

```text
unknown ≠ false
unsupported ≠ complete
cancelled ≠ completed
different ≠ missing
stale ≠ current
green CI ≠ deployment validated
```

## 4. Architectural boundaries

```text
PySide6 UI
    ↓
Application
    ↓
Domain + Matching
    ↑
DOCX Adapter

Baseline Store
    ↓
Domain
```

Module rules:

- `domain.py` — immutable value models, enums, invariants. No Qt, no
  python-docx, no lxml, no filesystem/storage imports, no network.
  Prefer `@dataclass(frozen=True)` with `__post_init__` validation.
- `matching.py` — deterministic pure engine. Inputs: `Document`,
  `Sequence[CheckItem]`, optional cancellation callback. Outputs: `CheckResult`
  values. No Qt, python-docx, filesystem I/O, network I/O, persistent
  storage, or presentation logic.
- `docx_adapter.py` — the only production module that knows python-docx,
  OOXML, lxml and Word package internals. Library objects must not escape it.
- `baseline_store.py` — owns persistence. No Qt imports (lazy path lookup is
  the only exception pattern already established).
- `application.py` — coordinates use cases (import, verify, baseline
  load/save, invalidation, failure translation). No QWidget logic.
- `ui/` — widgets, labels, filters/search, worker lifecycle, UI-only
  localization. Must not redefine domain semantics.
- `__main__.py` — composition root only.

Do not add a generic repository layer, DI framework, plugin system, internal
service bus or protocol framework without a concrete requirement.

## 5. Domain invariants

`CheckStatus` has exactly three values:

```text
CONFIGURED | MISSING | STRUCK_OUT
```

`UNRESOLVED` is **not** a fourth status. It is a separate dimension:

```text
Resolution.RESOLVED   → status is set
Resolution.UNRESOLVED → status is None
```

Description comparison is an independent, orthogonal dimension:

```text
ComparisonState: SAME | DIFFERENT | NOT_COMPARED
```

`CONFIGURED + DIFFERENT` is a valid result; never convert a description
difference into MISSING or UNRESOLVED unless another rule independently
requires it.

`MISSING` means no qualifying evidence was found in the supported checked
scope; it does not prove physical absence of the function. Never fabricate
evidence or source location for MISSING.

Keep **all** qualifying evidence occurrences. Do not silently discard
contradictions. `primary_evidence_id` is only an initial UI selection aid, not
evidence priority.

Do not invent confidence percentages or "PASS/通过" semantics in results.

## 6. DOCX / OOXML principles

The selected ingestion stack is python-docx 1.2.0 plus focused OOXML/lxml
access; do not replace it without explicit authorization and new evidence.

- Effective strike resolves through: run direct formatting → character style
  chain → paragraph style chain → default paragraph style (identified by
  the enabled `w:default` marker, spelled `1`, `true` or `on`) →
  docDefaults → default off. Never infer the default from a style name.
- Unknown formatting must remain unknown (invalid strike value, orphan style
  reference, broken chain, cycle, unresolved double-strike). Never silently
  map unknown strike to `False`.
- Preserve hyperlink-contained runs in document order; do not regress to
  `paragraph.runs` only.
- Known unsupported structures (tracked revisions, text boxes, content
  controls, field codes, footnote/endnote references, smart tags, `altChunk`,
  nested/invalid hyperlinks, excluded header/footer content) must force
  `Coverage.LIMITED`, never disappear silently. Coverage is not a
  CheckStatus.
- Tables preserve layout-grid offsets and column spans. Merged cells appear
  once at the master location, and nested tables preserve ancestor coordinates.
  Excluded table content is recorded against the containing top-level table.
  Separate cell paragraphs remain separate blocks.
- Never modify the source document.

## 7. Deterministic matching principles

The approved normalization allowlist is conservative and fixed:

```text
N1: ASCII space / tab / U+3000 runs → one ASCII space
N2: line-break characters in comparison text → one ASCII space
N3: selected full-width punctuation → ASCII equivalent
```

Rejected (must remain rejected unless a future decision revisits them):
ideographic full stop → ASCII, full-width digits/letters → ASCII, case
folding, NFKC, numeric/unit equivalence, negation/operator folding, general
punctuation stripping. Engineering meaning must stay distinct:
`2s != 3s`, `24V != 12V`, `开启 != 不开启`, `允许 != 禁止`, `> != <`,
`CAN != can`.

Normalized matching must retain raw-source traceability with half-open
`[start, end)` offsets; never replace stored raw text with normalized text.

Plain-text requirement spans associate forward from a matched identity term.
GN table association links a heading to separate description evidence using
document order and table coordinates. A reliably identified description cell
can supply one comparison using its paragraphs joined with line breaks.
Each source span stays in its original paragraph, with its own location
and formatting. Unsafe associations remain explicit.
An expected-description hit without identity evidence requires manual review.
An identity found only in [function summaries](spec.md#6-matching-semantics)
provides locations for manual review and cannot establish a status or a
description comparison.

Strike coverage is `NONE | FULL | PARTIAL | UNKNOWN` evaluated over the
associated requirement span. A partially struck span can provide active
evidence when the surviving description is complete against the baseline
and source boundaries establish the edit. Within a function table, live
descriptions that align with the complete baseline can coexist with fully
struck rows.
Preserve the raw spans, original strike coverage, surviving source spans,
and a review reminder. Classification:

```text
qualifying active evidence            → RESOLVED / CONFIGURED
all qualifying evidence fully struck  → RESOLVED / STRUCK_OUT
no qualifying evidence                → RESOLVED / MISSING
partial strike with unproven active text / unknown strike /
unexplained active+struck coexistence /
ambiguous function identity / identity only in function summaries /
description-only hit / uncertain function table
                                      → UNRESOLVED / status=None
```

Differences between active descriptions, including conflicts between aligned
parameter values, retain CONFIGURED and surface the affected evidence.
A complete active match can coexist with fully struck evidence across
document locations. The evidence for each location remains inspectable.

No fuzzy matching and no semantic matching in v0.1.

Cancellation is cooperative: the checkpoint belongs immediately before each
`(CheckItem, DocumentBlock)` candidate-search unit, before association and
classification, and before publishing the result. A cancelled run must never
return a misleading partial completed result set.

## 8. UI and concurrency principles

The GUI thread owns all `QWidget` mutations; workers never touch widgets.
Pattern: `QObject` worker moved to a `QThread`, results handed back via
Signals. Verification cancellation uses `threading.Event` polled by matching;
never `QThread.terminate()` for normal cancellation.

Async operations carry a monotonic generation token; a result is applied only
if its generation still matches and it belongs to the current document
snapshot. Late stale results must be ignored. Keep strong references to all
running `QThread` objects; never destroy a running thread.

On window close with workers running: request cancellation, request event-loop
quit, ignore the close while any owned `QThread` is running, and retry the
close via `QTimer.singleShot(0, self.close)` when the last worker finishes.
No `processEvents()` spin loops in `closeEvent()`, no indefinite
`thread.wait()` on the UI thread.

UI lifecycle states: `EMPTY / IMPORTING / READY / VERIFYING / COMPLETED /
CANCELLED / FAILED`. Action enablement derives from state; never expose an
enabled Cancel for an operation that cannot be cancelled.

Result presentation invariants: `total = configured + missing + struck_out +
unresolved`; description-difference count is orthogonal. Default ordering:
UNRESOLVED → MISSING → STRUCK_OUT → CONFIGURED+DIFFERENT → remaining
CONFIGURED, preserving baseline order within groups. `仅异常` includes
MISSING, STRUCK_OUT, UNRESOLVED, and CONFIGURED with differences or review
reminders. Filters/search
must not recompute verification. UI uses human-facing Chinese labels while
domain tokens stay stable.

Any input change that changes result meaning (new document, baseline change,
item edit/enable/disable/delete, new run) must invalidate existing results; a
stale background completion must not restore them.

For market-scoped verification, the workspace has one current market across
document review and checklist management. A run belongs to the selected
market, the saved enabled-item snapshot, the document snapshot and the rule
revision. A market switch preserves the imported document, invalidates the
previous run and requires an explicit new run. Finishing a worker after a
switch, even a switch away and back, cannot make its results current.
Market selection determines the checklist supplied to the matching engine.
The evidence, coverage and classification rules in §§5–7 apply in every market.

Where market administration is available, the workspace must always have
at least one selectable market. Deletion requires explicit confirmation
that identifies the market and the saved checklist affected. The current
market cannot be deleted with an unresolved draft. A committed deletion
of the current market follows the market switch invariants above.

## 9. Persistence principles

Each saved market baseline uses UTF-8 JSON, `schemaVersion = 1`, stable
baseline, item and alias IDs independent of code, name and detection phrase.
Under `QStandardPaths.AppDataLocation`, each market owns
`markets/<marketId>/baseline.json` and its adjacent `baseline.json.bak`.
The market catalog uses its own `schemaVersion = 1` at
`markets/catalog/index.json`. User data lives outside the executable
directory.

Atomic save uses the validated two-temp-file, copy-not-move algorithm:

```text
1. create parent directory
2. create temp-new in same directory
3. write UTF-8 JSON; flush + fsync temp-new
4. if primary exists: create temp-backup; copy primary → temp-backup;
   flush + fsync; atomic replace temp-backup → baseline.json.bak
5. atomic replace temp-new → baseline.json
```

Invariant: never move the existing primary away before the new primary is
successfully installed.

Recovery: primary valid → load it; primary missing/invalid + backup valid →
expose backup with `source="backup"`; both files absent → `no-baseline`;
files present but no usable copy → explicit failure;
unsupported schema → explicit failure (distinct from corruption, on load
**and** save). Never silently overwrite corrupt primary data during load.

Strict validation of all persisted fields. Baseline and required item and
alias strings must contain non-whitespace text. Item IDs must be unique
within a baseline, including disabled items. The baseline schema version
is a JSON integer and boolean values are invalid. Disabled items remain
in storage and are excluded from verification. An empty
`expected_description` is allowed; duplicate code is rejected; duplicate name
and overlapping detection phrases are flagged; delete requires explicit
confirmation.

Each market owns its saved baseline and any pending edits to it. A save, discard or recovery for one market must preserve
the others. A switch with pending edits requires an explicit decision. A
save-and-switch takes effect only after the source market's save succeeds.
Failure preserves the source market, its last saved baseline and the draft.

Market identity is stable and independent of its display name. Renaming
preserves baseline, item and alias identities, checklist ownership and any
pending edits. Creating a market starts with no checklist items. A market
administration operation applies only after its durable change succeeds.
Failure before commit preserves the previous selection, market list, saved
baselines and current draft. Deletion must durably retire the named market
and commit any replacement selection before removing its baseline files.
Retryable cleanup cannot undo retirement. Retired IDs are never reused.
Other markets and the original legacy primary and backup are protected.

**F11 upgrade contract (owner decision, 2026-12-02).** Adopt the existing
F11 workspace into the market catalog while retaining the stable UK and IT
IDs and recorded legacy assignment state. Created markets get independent
IDs. Normal saves and recovery operate on one market pair at a time under
the cross-process market lock.

The root-level legacy pair stays at its original paths with its original
bytes. The user may explicitly assign a recoverable legacy snapshot to
one market or defer assignment. Assignment copies the validated source
into a destination with neither primary nor backup. Preserve the baseline,
item and alias IDs and all item fields. An existing destination, even a
saved empty checklist or a backup alone, is protected. Migration must be
restartable without overwriting files, duplicating assignment or reporting
success before the destination has been verified. The startup market
preference grants no authority to assign data. The single-baseline v1
application reads the root primary and backup only. Managed-market changes
are never written back to the root pair.

Once committed, a legacy assignment receipt remains evidence of that
assignment even if the assigned market is later deleted. Retirement does
not erase, retarget or reopen a completed assignment. Resolve a pending
assignment to a market before retiring it. Catalog recovery must preserve
committed retirement and assignment decisions. Ordinary saving may clear an
uninstalled legacy intent under the market lock before occupying an empty
destination. An occupied pair can clear an older abandoned intent only
when its validated identities and physical files establish an independent
save. A staged copy left after completion can be removed on retry, even
after its destination is retired, without changing the receipt.

## 10. Validation and evidence discipline

Evidence categories must never be conflated:

```text
unit test          ≠ historical validation
Windows CI         ≠ clean-machine deployment
synthetic fixture  ≠ historical evidence
proposed threshold ≠ approved threshold
demo smoke check   ≠ deployment validation
```

Documentation may claim `PASS` only with actual evidence (test suite, CI run,
observed manual run); otherwise use `FAIL`, `NOT RUN`, `NOT MEASURED` or
`DEFERRED`. Ground truth for validation must be labelled independently of
checker output — never circular.

## 11. Scope-control rules

The MVP excludes: LLM/AI classification, fuzzy/semantic matching, vector
databases, RAG, confidence scores, cloud sync, shared servers, microservices,
plugins, Word automation, editing customer DOCX, automatic updaters,
multi-baseline/template frameworks and baseline history/versioning.

Current scope permits one local checklist baseline per supported market.
It includes [F11 market selection](spec.md#market-specific-checklists-for-design-requirements-f11)
and [F12 market administration](spec.md#market-administration-f12).
Customer, order and controller templates, baseline history and shared
storage remain outside this model.

Future capabilities must first be recorded in `spec.md` (Future Features),
then scheduled in `plan.md` and `tasks.md`, **before** implementation. Agents
must not silently implement future features. Task 6 historical measurement,
Task 7 formal deployment validation and any V0.2 feature require explicit
owner authorization to start.

## 12. Change-governance rules

- Reproduce matching concerns with a focused regression, compare against
  [the specified semantics](spec.md#6-matching-semantics) and report policy
  conflicts to the owner. Changing policy requires an explicit owner decision.
- Changing the DOCX stack, persistence contract, domain status/resolution
  model or threading model requires an explicit owner decision recorded in
  the canonical docs.
- Run the [quality gates](engineering/testing.md) including full pytest,
  Ruff lint and format, mypy on src, pip check and Git whitespace checks.
  Require green macOS and Windows source CI on Python 3.13.
- Authorized ordinary implementation includes focused commits on a bounded
  branch, push to the established remote and PR management. Review-only
  and preview requests stay read-only. Respect narrower user instructions.
- Review the actual diff, resolve blocking feedback and satisfy all current
  checks, required reviews and repository rules. An agent may then explicitly
  merge the reviewed ordinary PR and must verify CI on the merged main SHA.
  Never enable auto-merge, bypass protections or push directly to main.
- Check deployment triggers before push and merge. Production deployment
  requires explicit or standing authorization for the project and target.
  Public releases, destructive operations, force pushes, rewriting shared
  history, discarding work and irreversible data changes need explicit approval.
  Follow the [delivery procedure](engineering/delivery.md).

## 13. Core principle

When uncertain, preserve evidence and expose uncertainty.
