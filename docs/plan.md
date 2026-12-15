# Design Requirement Checker — Engineering Plan

This document records how the product is built and evolved: technology
choices, architecture, lasting technical decisions, completed milestones,
validation evidence, deferred work and the roadmap. Detailed product
requirements live in [spec.md](spec.md); non-negotiable invariants in
[constitution.md](constitution.md); the actionable work list in
[tasks.md](tasks.md).

## 1. Current state

The **v0.1 Internal Demo** milestone closed on 2026-09-23 with production
Tasks 2–5 on main. The later published
[v1.0.0 First Stable Release](https://github.com/BenSun08/design-requirement-checker/releases/tag/v1.0.0)
points to single-baseline source `f66b8ef`. Main added market checklists and
administration in [PR #28](https://github.com/BenSun08/design-requirement-checker/pull/28),
followed by the save-and-switch draft fix at the review base `6fa004e`.

The [v0.1 browser mock](../prototype/index.html) and
[multi-market prototype](../prototype/multi-market/index.html) preserve the
historical interactions. Qt is the desktop runtime. The
[whole-repository review matrix](tasks.md#whole-repository-review-remediation)
records the fixes merged in [PR #29](https://github.com/BenSun08/design-requirement-checker/pull/29)
at `2b91ac4`. Task 6 historical measurement and Task 7
deployment remain deferred.

## 2. Technical stack

| Concern | Choice |
|---|---|
| Language / runtime | Python 3.13 (development, CI and packaged runtime) |
| UI | PySide6 / Qt Widgets (one local desktop process; no QML, no embedded web engine) |
| DOCX access | python-docx 1.2.0 + focused OOXML/lxml access |
| Persistence | UTF-8 JSON via `QStandardPaths.AppDataLocation` |
| Testing | pytest (with `pytest-qt` for widget tests) |
| Lint / format / types | Ruff, Ruff format, mypy (strict on `src`) |
| Packaging | PyInstaller 6.22.3, **onedir**, `console=False` |
| Production target | Windows 10 / 11 x64, standard user, no admin |
| Development / CI platforms | macOS and Windows (Python 3.13) |

Direct development dependencies are pinned in `pyproject.toml`. Pins are not
a cross-platform transitive lock or an offline dependency bundle.

### Offline repository study tooling

The manual `build-repository-study-pack.yml` workflow builds a static study
pack on Ubuntu with Python 3.13. `scripts/build_study_pack.py` orchestrates
Pydeps module analysis, focused Pyan3 callable-use graphs, Mermaid SVG
rendering, reviewed Markdown explanations and local HTML source listings.
Graphviz runs through the build-only Viz.js WebAssembly renderer; Node and
all analysis dependencies remain outside the artifact and production app.
Python tooling pins and the Node lockfile live in `scripts/study_pack/`.

The build validates required pages, local links/anchors, static resources,
source-symbol references and ZIP integrity. An extracted-file browser check
uses `file://` with networking and page JavaScript disabled at desktop and
phone widths. One artifact preserves `repository-study-pack/` as its root
folder. This is study material, not application deployment or historical
accuracy evidence. Static use graphs approximate relationships and do not
resolve Qt signal delivery; the authored runtime flows explain those edges.

For a local tooling build, install `scripts/study_pack/requirements.txt` in a
separate Python 3.13 environment and run `npm ci --ignore-scripts --prefix
scripts/study_pack`. Set `PUPPETEER_EXECUTABLE_PATH` to a local Chrome binary,
then run `python scripts/build_study_pack.py`. Output must be absent or empty;
the builder never deletes an existing directory or replaces a ZIP. A
custom output basename determines the archive filename, ZIP root and
transfer instructions. Generated default output is ignored by Git. These dependencies are only for the build machine, never the reader.

## 3. Architecture

One local desktop process with the boundaries defined in
[constitution.md §4](constitution.md):

```text
ui/            Qt Widgets, worker lifecycle, presentation only
application.py use-case orchestration, invalidation, failure translation
domain.py      frozen value models, enums, invariants (no I/O, no Qt)
matching.py    pure deterministic engine (no I/O, no Qt)
docx_adapter.py  the only python-docx / OOXML / lxml boundary
baseline_store.py  the only persistence boundary
__main__.py    composition root
```

Background work uses `QObject` workers on `QThread`s with signal handoff and
`threading.Event` cooperative cancellation. During `QThread.finished` the
worker moves itself back to its creating GUI thread. The window retains
both objects until a nonblocking `wait(0)` confirms termination, retrying
via a timer if needed. This keeps worker destruction on the GUI thread.
A macOS offscreen reimport stalled while Qt disconnected worker signals
and the window updated rich text. The worker was waiting for the Python
lock in `disconnectNotify` and the GUI for a Qt mutex in `setHtml`.

There is no sidecar, HTTP service, plugin system or generic repository
layer, and none is planned.

## 4. Key technical decisions

Only lasting decisions are recorded here. The detailed original spike
transcripts are preserved in Git history (see the pre-consolidation
`docs/technical-spikes.md` at commit `e85a44f` and earlier).

| Decision | Selected approach | Evidence | Known limitation |
|---|---|---|---|
| Application stack | Python + PySide6 / Qt Widgets, one local process | Owner decision (2026-09-10) after a five-option comparison; Electron/Tauri/.NET/sidecar variants rejected on maintained-language count, footprint and 8 h/week sustainability | Qt model/view learning curve; packaging needs desktop testing |
| DOCX extraction | python-docx 1.2.0 + focused OOXML/lxml access | S1/S2 spike (2026-09-18, macOS, synthetic fixtures): high-level APIs omit hyperlink-contained runs and obscure style inheritance | Unsupported detected structures yield LIMITED coverage; encrypted DOCX validated only as a container-format failure path |
| Strike resolution | Full inheritance chain, enabled `w:default` marker, tri-state unknown | S1/S2 + Task 2 remediation and candidate compatibility regressions | Unresolved double-strike semantics stay unknown |
| Matching | Deterministic rule engine, N1–N3 normalization allowlist, forward-only requirement spans, span-level strike coverage | S6 spike (2026-09-19): hand-labelled rule tests, scale 3,000 blocks × 100 items ≈ 1.1 s, ≈ 0.13 MB transient peak, per-(item, block) cancellation checkpoints, determinism | Whole-cell comparison requires a reliably associated GN description cell |
| Status model | 3 `CheckStatus` values + separate `Resolution` (UNRESOLVED ⇒ status unset) | Owner-confirmed product rule; enforced as a domain invariant | — |
| Persistence | UTF-8 JSON, `schemaVersion = 1`, two-temp-file atomic save, `.bak` recovery, strict validation | Persistence spike (2026-09-20, corrected 2026-09-22; 56 spike tests): SQLite and single-temp alternatives rejected for failure-phase risk | Backup/replacement behavior untested against the real distribution format |
| Packaging | PyInstaller onedir, built on a Windows runner via a manually triggered workflow | `build-windows.yml` requires a packaged synthetic check before upload | Hosted execution leaves clean-machine deployment unverified |
| Concurrency | QThread workers + signals, `threading.Event` cancel, generation token for stale suppression | Task 4 (13 subtasks) + teardown-segfault fix: never destroy a running QThread | Windows DPI/IME behavior unvalidated |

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

## 6. Validation evidence summary

[PR #30](https://github.com/BenSun08/design-requirement-checker/pull/30)
merged inline omission fixes at `e48b4ea`. Both Python 3.13 jobs passed in
[post-merge source CI](https://github.com/BenSun08/design-requirement-checker/actions/runs/49292121698)
on macOS and Windows. Additional synthetic probes on that commit exposed
[DOCX findings and local repairs](tasks.md#docx-candidate-findings). Packaging and deployment
require separate evidence.

The local omission remediation at `3cbd26e` passed 187 focused tests and
all 1,140 tests on macOS with Python 3.13.7 and isolated application data.
Ruff lint and format, mypy, pip check and diff whitespace checks passed.
Qt checks ran offscreen. Candidate macOS and Windows CI, manual GUI review,
packaging and clean-machine deployment were NOT RUN.

The subsequent candidate at `1b2c2c2` passed 1,667 collected tests on
macOS with Python 3.13.7, offscreen Qt and isolated application data.
All six local quality commands and whitespace checks against both the
reviewed main and the previous candidate passed. The [review record](tasks.md#docx-candidate-findings)
separates the original failures from the follow-up application and
thread-lifecycle evidence.

In separate processes, the v1.0.0 source at `f66b8ef` wrote a synthetic
primary and backup. The candidate exercised fresh startup, deferral,
occupied-market protection, assignment, editing, market retirement and
restart. The original pair and both unrelated market pairs remained
byte-identical. The v1 code read the original primary and recovered from
a separate backup-only copy. These are local source checks. Source CI,
the Windows ZIP, its runtime check and deployment each need their own
evidence tied to the appropriate revision.

The following table records the original internal-demo readout. The
whole-repository review matrix records the earlier PR #29 candidate separately.

| Evidence | State |
|---|---|
| Repository test suite (552 tests, independent expected labels) | PASS |
| Ruff check / format, strict mypy on `src`, `pip check`, `git diff --check` | PASS |
| GitHub Actions CI, macOS 3.13 + Windows 3.13 | PASS |
| Windows PyInstaller onedir artifact build (`build-windows.yml`) | AVAILABLE |
| Owner manual run of the downloaded exe on a company computer | PASS — demo smoke check only |
| Historical measured precision / recall / strike accuracy / unresolved rate | NOT MEASURED |
| Clean-machine Win10/Win11, no-admin, offline, Python-3.8-coexistence matrix | NOT RUN |
| DPI / Chinese-input / long-description matrices on Windows | NOT RUN |
| Release thresholds | NOT APPROVED (proposal only) |

The owner smoke check recorded no OS version, admin status, network state,
endpoint-policy state or Python presence, and none may be inferred from it.

**Prototype visual fidelity follow-up (2026-11-03, merged in PR #15).**
The existing Qt architecture is retained. Scoped container styles remove
unintended child borders, logical layout constraints restore prototype
proportions, and explicit native-font point sizes remove platform-default
type-size variation. The import card is capped at 800 logical pixels;
compact layouts reflow search and wrapped rows rather than shrinking type.
The multiline editor remains resizable with scrollable form content and
reachable actions. Local macOS-host checks: full pytest **607 PASS**;
Ruff, format, strict mypy, pip check and diff checks **PASS**. Structural
layout tests cover 1024 × 600 and 1440 × 900; the nine focused layout tests
also pass with `QT_SCALE_FACTOR=1.25`. Native macOS rendered inspection
covers empty, imported, results, management and editor screens. Browser
preview was unavailable in the agent environment; prototype comparison
used the committed HTML/CSS/JavaScript and Qt captures. Windows rendered
inspection, Windows 100%/125% DPI and Chinese IME operation remain **NOT RUN**.
Branch CI is a separate required gate; local checks do not establish it.

**Windows pytest regression follow-up (2026-11-03; merged in PR #16).**
Pre-fix Windows/Python 3.13 probes independently reproduced the first-launch
assertion with a populated synthetic baseline, a standalone workflow exit
`0xC0000409`, and an access violation during import-thread retirement before
verification or window close ([diagnostics](https://github.com/BenSun08/design-requirement-checker/actions/runs/41640458057)).
A controlled retirement barrier reproduced premature worker destruction for
both import and verification: clearing the current-operation pointer could
drop the worker while its thread remained owned and running. Each worker is
now retained by thread identity until the existing termination join completes.
Generation checks, cancellation and deferred close semantics are preserved.
First-launch tests explicitly use an absent temporary baseline and inspect
named actions on the visible page. Stale-import tests synchronize both
completion orders with Events and await finished signals and ownership
cleanup; failure paths release blocked fakes before teardown.

Local macOS checks: startup **5 PASS**, UI **136 PASS**, full pytest **609
PASS**; Ruff, formatting, mypy, pip check and diff checks **PASS**. At the
production-fix revision `667c614`, both platform CI jobs
[passed](https://github.com/BenSun08/design-requirement-checker/actions/runs/41641231285),
and a separate Windows diagnostic run passed **20 workflow repetitions** and
**five full-suite repetitions of 609 tests**
([evidence](https://github.com/BenSun08/design-requirement-checker/actions/runs/41641231296)).
These repetitions precede the final teardown-test refinements; final branch
CI is reported separately in the PR. The temporary diagnostic workflow was
removed after collecting evidence. Windows rendered GUI and formal deployment
validation remain **NOT RUN**.

**Repository study pack (2026-11-04; merged in PR #18).**
Local Python 3.13 build and ZIP CRC checks **PASS**; relative-link/anchor and
external-resource checks **PASS**. Extracted files passed headless Chrome
checks at 1440 px and 390 px with networking and page JavaScript disabled,
including image loading, relative navigation and native answer disclosures.
Desktop landing/architecture rendering was visually inspected. Focused tooling
tests **22 PASS**, full pytest **631 PASS**; Ruff, format, mypy, pip check and
diff checks **PASS**. Independent review found no blocking issue; the
persistence guide incorporates its damaged-primary confirmation suggestion.
Branch macOS/Windows CI, the new Ubuntu workflow/artifact upload, real phone
transfer and company Windows-browser validation remain **NOT RUN**. These
results describe static study material, not application deployment validation.

## 7. Deferred release validation

Deferred by the owner for the v0.1 internal-demo milestone — prerequisites
before any production/pilot readiness claim, not deleted requirements:

- Independently labelled historical corpus and Task 6 measurement
  (precision/recall, false positives/negatives, strike accuracy, unresolved
  and coverage rates, review-time change, all with denominators).
- Discrepancy classification (extraction / matching / normalization /
  configuration / policy / unsupported-scope) and agreed high-impact fixes.
- Owner-agreed release thresholds and pilot scope.
- Task 7 / S3: repeated clean Windows 10 and 11 x64 deployments as a
  standard user with no developer runtimes; fully offline transfer,
  extraction, first launch and checking; Python 3.8 present/unchanged and
  Python absent; enterprise endpoint-protection behavior; app
  replacement/upgrade preserving baseline data; error-log location.
- Existing manual gaps: Windows DPI matrix, Chinese-input validation,
  long-description layout, target-size screenshots.

The deployment matrix to satisfy: Win10 x64, Win11 x64, company Python 3.8
installed, no Python installed, network disabled, standard non-admin user,
Chinese paths, long paths, endpoint protection, real company DOCX files.
Goal: copy → unzip → double-click → works, with no administrator, internet,
Python, pip, Qt or Office automation.

## 8. Future roadmap

Feature definitions live in [spec.md §14](spec.md); the actionable backlog in
[tasks.md](tasks.md). The F11 implementation plan follows the roadmap.

Rule revision `gn-description-cell-v6` compares each linked GN description
cell as one unit while retaining the original blocks. The review pane uses
those source blocks for paragraph locations and formatting.

Rule revision `multiple-occurrences-v7` evaluates comparison and aligned
parameter conflicts in the matching engine and exposes each source
location to the Qt review pane. Synthetic DOCX and matching tests cover
status aggregation and uncertain source associations. Qt tests cover
location selection and the exception filter.

Rule revision `source-evidence-v8` corrects exclusions, inline source
boundaries, inherited strike and GN heading confidence. Revision
`leading-prohibition-v9` adds the owner-approved narrow rule documented in
[spec.md §6](spec.md#6-matching-semantics). Both retain their original
source spans and independent status and comparison outputs. Revision
`omission-boundary-v10` uses the visible text before each omission to
distinguish a complete sentence from a requirement truncated after layout whitespace.
Revision `omission-search-v11` maps omission boundaries to normalized
offsets and bounds each search before consuming a match. A prefix before
an omission cannot hide an intact occurrence after it.
Revision `shared-heading-v12` exposes joint GN heading ownership on
individual evidence records independently of literal overlap. This
diagnostic retains the existing uncertain-section classification.
Revision `body-omission-v13` records excluded body positions as counts of
preceding extracted blocks. The owner approved withholding a GN table
association across an intervening excluded body block. This preserves
source indices without inserting artificial evidence or guessing a heading.
Revision `gn-prefix-omission-v14` extends that decision to retained body
paragraphs before the table. The first gap must interrupt a possible
[GN heading prefix](spec.md#6-matching-semantics). The search still reports
independent identity and description hits in their original blocks.

Rule revision `active-description-v5` merged in PR #23. It covers
exact inline replacements and complete, consistent live descriptions
alongside fully struck rows in one function table. Synthetic DOCX and Qt
tests exercise both cases and the selection of live evidence.

The partial-strike follow-up merged in PR #21 as rule revision
`partial-strike-v4`. It uses complete surviving clauses and their source
spans for description comparison and shows a review reminder in Qt.
Synthetic DOCX regressions cover separable deletions, incomplete edits, and
conflicting surviving parameters.

The function-name and description follow-up merged in PR #20. Rule revision
`structured-match-v3` searches each field independently and uses existing
block coordinates for GN-scoped description association. Synthetic DOCX tests
exercise section boundaries, strike conflicts, and whole-description
comparison.

```text
Milestone A — v0.1 Internal Demo        DONE (2026-09-23)
Milestone B — production validation      DEFERRED by owner
              (Task 6 measurement, Task 7 deployment, thresholds)
Next desktop change — F11 and F12        IMPLEMENTED AND ACCEPTED LOCALLY
              market-specific checklists, catalog adoption and market administration
V0.2 — usability & review enhancements   PROPOSED (not scheduled)
              export, enhanced diff, fuzzy candidates, manual confirmation,
              improved preview, drag-and-drop, customer/order templates, versions
Future — AI / collaboration capabilities UNCOMMITTED
              semantic/LLM fallback, RAG, generated corrections, DOCX
              editing, Word integration, team sync, cloud baselines
```

### F11 implementation plan

**Goal.** An engineer can verify the same imported document against separately
maintained UK and Italian checklists and identify which market produced the results.

**Architecture.** The main window owns one current market across both tabs. The
application loads and saves the selected market through the baseline store.
Verification receives the document and an immutable snapshot of enabled items.
Market selection introduces no branch in extraction, matching or evidence comparison.

**Stack and inputs.** Python 3.13, PySide6 Widgets, the existing local JSON
store, python-docx and pytest. Read the [F11 specification](spec.md#market-specific-checklists-for-design-requirements-f11),
[constitution §§8–9](constitution.md#8-ui-and-concurrency-principles) and
[approved prototype](../prototype/multi-market/index.html).
[Issue #26](https://github.com/BenSun08/design-requirement-checker/issues/26)
tracks the feature. F11 passed local desktop acceptance on
`feat/v2-multi-market`. See [F11.4](tasks.md#f114--accept-the-complete-desktop-workflow)
for the checks and validation scope.

**Global constraints.** Keep the source DOCX immutable, all data local, and
the existing stable baseline, item and alias IDs. Preserve atomic replacement,
backup recovery, explicit unsupported-schema failures and cooperative cancellation.
Use the same import action for both controller families. Market owners supply
engineering content. Prototype seed rows, browser storage and demo matching
are confined to the prototype.

**Delivery order.** The owner settled the legacy-data decision (F11.0). Next deliver
market storage (F11.1), draft and run invalidation (F11.2), the shared selector
and guarded switch (F11.3), and integrated DOCX acceptance (F11.4).
The [execution checklist](tasks.md#f11-market-specific-checklists) owns the
test cases, commands and commit boundaries. For implementation, use
`superpowers:subagent-driven-development` or `superpowers:executing-plans`
according to the owner's choice. Approval of this plan and execution are separate.

#### F11.0 review of the existing store

The v1 serializer records `schemaVersion`, `baselineId` and `items`. It
records no market. A temporary-directory probe exercised eight inputs through
the current application loader. Neither the primary nor its backup changed
on read. The returned source was:

| Synthetic v1 input | Observed outcome |
|---|---|
| Neither file exists | `no-baseline`, empty ID |
| Valid empty primary with ID L; no backup | `primary`, ID L |
| Valid primary L and valid backup B | `primary`, ID L |
| Missing or malformed primary; valid backup L (two cases) | `backup`, ID L |
| Malformed primary and backup | `load-error` |
| Unsupported primary with valid backup, or missing primary with unsupported backup (two cases) | `unsupported-schema` |

A separate probe saved over a valid, zero-item destination. Ordinary save
installed the new ID and rotated the previous primary to backup. A migration
that must preserve an occupied destination cannot use this operation without
an exclusive destination check. Even a saved empty checklist has an owner.

#### F11.0 upgrade and recovery decision

The owner selected independent market files and explicit, deferrable legacy
assignment on 2026-12-02. A single multi-market container would require a new
container contract and joint recovery of both markets. Separate pairs retain
the existing v1 payload and isolate replacement and backup recovery. Leaving
the legacy pair permanently outside the app would preserve it but give the
engineer no way to bring the checklist into use. The chosen workflow provides
that path without assuming all historic files belong to the UK.

Use the paths in [constitution §9](constitution.md#9-persistence-principles).
Resolve legacy reads once from the original application data root. A new
installation starts in the UK. Restore the last successfully selected market
on later launches; an unavailable preference falls back to the UK display.
Report unreadable settings. Selecting a market never imports legacy data.

| Before (synthetic example) | Required outcome after upgrade or retry |
|---|---|
| No legacy file or backup and no market files | Show UK with zero items. Loading creates no baseline. Each market receives its own new ID on its first explicit save. |
| Valid legacy primary L and prior backup B; user selects Italy | Copy the exact verified L bytes to the Italian primary. Its first install creates no Italian backup. Preserve both old files and every ID. Report source, destination and count. Subsequent Italian saves rotate only the Italian primary. |
| Missing or damaged legacy primary; valid backup L | Identify the source as backup before confirmation. On assignment, copy L as the new market primary. Preserve the missing/damaged source state and original backup. |
| Both legacy files unusable, including corruption with no backup | Show the load error, offer the legacy location for recovery, and leave all files intact. No sample checklist or other market supplies replacement data. |
| Unsupported legacy primary and valid backup, or unsupported backup needed for recovery | Report incompatible schema and stop assignment. Ordinary startup can still load independent market data. A valid supported primary is sufficient without consulting an unused backup. |
| User chooses to defer | Preserve the legacy pair, create no market baseline, and expose resume in checklist management. Resume revalidates the source and destination. |
| Destination has a primary, a saved zero-item baseline, an unreadable file, or only a backup | Report the occupied destination; preserve its pair and the legacy pair. No merge or replacement. A verified retry of this very assignment is the only completion case described below. |
| Crash before the destination is installed | Keep the original pair and previous active market. Resume or defer the recorded assignment after rechecking source identity and destination availability. |
| Crash after installation and before completion is recorded | Reconcile the pending operation against the recorded destination and exact source digest. A verified match completes it once; conflicting or unprovable state is reported without writing either market. |
| Normal restart, later edit or app downgrade | A completed assignment is not offered a second time, even if the destination is later edited. A downgraded app reads the original legacy paths. New edits on either side are never merged or copied back automatically. |

**Implementation constraints for F11.1.** Keep installation state separate
from the v1 payload. Record the confirmed source (primary or backup), its
SHA-256 and baseline ID, the destination and a pending/completed outcome.
Persist the pending intent before installation. Serialize conflicting
writers, recheck the pair and publish the verified bytes atomically without
clobbering an occupied destination. Reopen and validate the installed file
before committing completion and the selected market. Keep pending intent
on failure, report the phase and allow retry. If the source changed before
installation, require fresh review. If the record is damaged or concurrent
ownership cannot be established, preserve all files and report the conflict.
An ordinary save uses the existing copy-not-move rotation: if final
replacement fails after backup rotation, the primary remains valid but the
backup may already contain that same primary. Recovery in either market
must always use its own pair.

The original F11 store coordinated managed access with an OS lock in
`markets/` and used `markets/workspace.json` for selection and assignment.
The active F12 catalog adopts those records. Managed desktop actions use a
nonblocking attempt to acquire the same OS lock. Contention leaves the
existing selection and draft available and asks for a retry. Locked
transactions re-read the current catalog and pair before using them.
Legacy publication uses a no-replace hard link to a flushed staged copy.
For new assignments the intent also binds the physical file identity
to the source digest and destination before the staging name is published.
The staged copy can be removed after completion. Local
tests on macOS exercised interruption before and after publication.
One subprocess exited immediately after publication before the completion
record. The next production startup reconciled the assignment without
replacing the installed file or creating a backup. Windows filesystem
durability and recovery after power loss are **NOT RUN**.

#### Responsibilities and planned interfaces

These historical F11 proposals use paths relative to
`src/design_requirement_checker/`. F12 uses string market IDs for the
catalog, application calls and UI switches. The current
`save_market_baseline` also accepts the keyword arguments `expected` and
`replace_damaged`. Explicit-path callers retain their existing interfaces.

| Owner | Change and interface |
|---|---|
| `domain.py` | Introduce `Market` with stable values `UK` and `IT`. Keep Chinese display labels in the UI. Existing `CheckItem`, `Document` and `CheckResult` semantics continue to apply. |
| `application.py` — ordinary market load/save | `load_market_baseline(market: Market) -> BaselineLoadResult` retains the existing source/error tokens. `save_market_baseline(market: Market, items: Sequence[CheckItem]) -> str` returns the committed baseline ID after a successful write. The application owns ID allocation: generate a fresh UUID for a never-saved market, reuse that market's existing or recovered ID on edit, and preserve the existing validation, confirmation and failure contracts. Resolve the identity and write within the store's coordinated save operation. The caller supplies no ID and publishes none on failure. Explicit-path v1 callers keep their existing signatures. |
| `application.py` — explicit legacy assignment | `inspect_legacy_baseline() -> LegacyInspection` returns the loader's source/error plus, for a usable candidate, the baseline ID, item count and SHA-256 of the selected bytes. `assign_legacy_baseline(candidate: LegacyInspection, destination: Market) -> LegacyAssignmentResult` consumes the candidate the user confirmed; revalidate it before creating pending intent. Deferral leaves assignment unconfirmed. |
| `application.py` — restart/retry | `recover_legacy_assignment() -> LegacyAssignmentResult` reconciles durable intent on startup without assigning unconfirmed data. Both assignment entry points report the observable outcome (no assignment, pending review/retry, completed, conflict or error), the recorded destination and failure phase/reason where applicable. A completed record on a later startup respects subsequent successful market selections. |
| `baseline_store.py` — write coordination | Own paths, intent and completion records, and exact-byte publication. Coordinate assignment for the **one legacy source across both destinations**, and coordinate destination publication with ordinary writes to that market. Validate the bytes that will be installed, publish only into an unoccupied pair, then reopen and compare the destination digest. Only verified installation of this assignment can commit completion and the selected market. Keep ordinary save's reserialization and backup rotation out of this path. |
| `__main__.py` | Wire startup through the same market load as subsequent switches. Keep the application identity used by `QStandardPaths` stable when changing the visible window title. |
| `ui/checklist_page.py` | Retain `current_items() -> tuple[CheckItem, ...]` and `load_items(...)`. Emit a proposed `draft_changed` Qt signal on user mutations. Compare the candidate with the saved tuple so undoing an edit can restore a clean state. |
| `ui/main_window.py` | Route both tabs through `_request_market_switch(destination: Market) -> None`. Use the existing boolean `_save_baseline_snapshot` for both save actions. Replace the current market, ID, load condition and items together on a switch, including an empty destination ID. |
| `ui/main_window.py`, `ui/workers.py` | Associate each verification generation with the market, document identity, saved enabled-item tuple and current `RULE_REVISION`. Retain the worker's existing generation-tagged terminal signals and `verify_document` signature. Drop stale success, cancellation and failure while still retiring the originating thread. |

#### Review focus

| Failure to reproduce before accepting the slice | Owning task |
|---|---|
| Legacy primary/backup, interrupted migration or repeated startup can overwrite a destination or regenerate IDs. Inspect both markets after reopening. | F11.0–1 |
| Entering an empty or damaged market after a populated one can reuse the previous ID, rows or recovery banner. Verify first save and reload separately. | F11.1, F11.3 |
| A dirty draft can disappear on a tab change or failed save. Check visible edits, active market and stored contents after each dialog choice. | F11.2–3 |
| A late UK worker can finish in Italy or after returning to the UK with the same document. Check both visible results and thread retirement. | F11.2, F11.4 |
| The same code in both markets can hide an incorrect union or a stale expected description. Use different IDs and expected text, plus a disabled item. | F11.1, F11.4 |

### F12 desktop persistence design

**Status.** F12 adopted the F11 workspace and passed desktop acceptance
locally on `feat/v2-multi-market`. See
[F12.4](tasks.md#f124--accept-the-desktop-market-administration-workflow)
for execution evidence and remaining platform checks.

#### Market catalog

The baseline store owns `markets/catalog/index.json` under the per-user
application data root. The catalog is UTF-8 JSON with its own
`schemaVersion = 1`, independent of the baseline schema.

| Field | Meaning |
|---|---|
| `schemaVersion` | Catalog format version. Reject unsupported versions explicitly. |
| `activeMarkets` | Ordered non-empty list of `{marketId, displayName}` entries. Keep the existing `UK` and `IT` identities when adopting F11. Allocate UUIDs for user-created markets. |
| `selectedMarketId` | Last committed selected market. It must identify an active entry. |
| `retiredMarkets` | Retired IDs with `cleanupState` of `pending` or `complete`. Retain these entries after cleanup and never reuse these IDs. |
| `legacyAssignment` | Null, pending intent or completed receipt for the one legacy assignment. Preserve the F11.0 source role, SHA-256, baseline ID and destination market ID. A completed receipt also stores the destination display name at assignment as historical context. |

Store checklist content in the existing v1 primary and backup pair for each
market, addressed by its validated market ID. Paths are constructed by the
store from validated IDs. Renaming changes one display value in the catalog.
Adding an empty market requires no baseline file. Validate identifiers,
name uniqueness, active and retired membership, and the selected ID before
using the catalog. A completed receipt may reference an active or retired
market. A pending intent must identify an active market.

On first F12 adoption, seed UK and Italy in that order, import a valid F11
selection or use UK, and carry forward the exact F11 assignment state and
provenance. When importing an older receipt without a label, use the
corresponding F11 display name. An unreadable or unsupported F11 assignment
record blocks adoption and is reported. Prepare and flush the first catalog
in a temporary sibling directory, then durably publish that directory at
`markets/catalog/` under the store lock. A crash before publication leaves
F11 metadata authoritative for the next adoption attempt. Once the published
directory exists, a missing, damaged or unsupported index requires explicit
recovery. Keep the F11 metadata as import evidence. Never merge it back
automatically or substitute an older catalog that could reintroduce retired
IDs or discard a completed receipt. In-place use of the pre-F12 market
workspace against an adopted catalog is unsupported. The original root-level
v1 baseline pair stays available to the single-baseline release.

Serialize catalog mutations, managed baseline writes, legacy assignment
and deletion cleanup under a store-owned cross-process lock. Re-read and
validate authoritative state within the lock. Managed loads also check
current membership under that coordination. Explicit-path legacy reads
retain their existing contract. Commit catalog changes by writing and
flushing a temporary file in the same directory and durably replacing the
catalog. Verify the file and directory durability guarantees on the target
desktop platforms before relying on them. When replacement may have
committed but durability is unconfirmed, block further mutations and
cleanup until the authoritative state is reconciled. Earlier snapshots
may be retained for diagnosis only.

#### Deletion transaction and restart

1. Prepare a confirmation from the target ID, visible name, observed
   baseline pair state and replacement market when applicable. Before
   committing, recheck the confirmed state, current draft guard and
   last-market guard. If another writer changed the confirmation inputs,
   require a fresh confirmation. A pending legacy assignment to that
   market must be resolved through the existing F11 recovery workflow
   before deletion can proceed.
2. Commit deletion in a single catalog replacement. Remove the active
   entry, record its ID as retired with cleanup pending and update the
   saved selection to the first remaining market if necessary. Preserve
   the legacy assignment record. Until this commit succeeds, keep both
   baseline files and the visible workspace intact. After it succeeds,
   retire the market immediately and reject all managed loads and saves
   for that ID. If it was current, apply the workspace switch rules.
3. Only after the catalog retirement is durable, remove the retired
   market's primary and backup from their exact store-owned paths. Treat
   an already-missing member as complete for that file. Refuse cleanup if
   a redirected path prevents establishing that the pair belongs to the
   retired market. Leave unrelated entries and directories alone.
   Record cleanup complete only after
   durable removal of both files. If cleanup fails, report that the
   market was removed and file cleanup is pending. Retry idempotently on
   startup or explicit retry. A crash during cleanup leaves the same
   market retired and never cancels the operation or exposes its files.

On POSIX the store flushes the containing directory after removing the
retired pair. On Windows it requests a same-volume write-through rename
of each file out of the baseline namespace, then unlinks it from private
retirement staging. Catalog replacement and initial publication also use
[the Windows write-through rename API](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-movefileexw).
The macOS tests exercised simulated interruptions before and after
catalog replacement and after removal of each file. Production startup
also reconciled a separate process exit after primary removal and
completed backup removal. Windows runtime verification and power-loss
behavior on both platforms are **NOT RUN**.

#### Legacy assignment after retirement

A completed receipt is a record of a verified historical copy. Keeping it
requires neither the destination files nor the destination's active
membership. When its destination is retired, report that the original
assignment completed and its market was subsequently deleted. Do not
offer another assignment, retarget the receipt or infer a new target from
the replacement selection. Recreating the same display name creates a
new market ID and an empty checklist. The root-level legacy primary and
backup remain byte-for-byte intact.

If assignment was deferred, F12 can offer any active market with neither
a primary nor a backup. Confirmation still identifies an exact source and
destination. Follow the F11 exact-byte install and restart rules. After
verifying the destination, commit the completed receipt and selected
market together in the catalog. Startup reconciliation of a pending
intent uses its recorded destination and digest. A normal save can clear an
uninstalled pending intent under the same lock before occupying its empty
destination. New schema 1 workspace and catalog
records carry an optional `stageIdentity` array. Before exposing the
flushed copy as `.legacy-copy`, the store records its device, file ID
and birth time in nanoseconds (zero if unavailable or unstable) in the
pending intent. New Windows records use zero because NTFS can restore
a previous creation time when a staging name is reused. The volume and
file ID must still match. An existing nonzero birth time must also match.
It retains these fields in the completed receipt. Recovery requires that
identity, the confirmed digest, and the prescribed link relationship.
Completion requires a verified target linked to the copy and no backup.
Cleanup accepts a single owned name or the exact completed target link.
Redirected entries, including Windows reparse points, are refused.
An occupied pair can clear an abandoned intent only with a recorded
stage identity and safe cleanup. Each occupied file must be valid, have
a different baseline ID and be a single-link regular file on the recorded
volume with a usable file ID distinct from the staged file. A changed
volume or missing file ID cannot establish independence.

Each new intent also persists an `installToken` (32 lowercase hex digits).
On Windows, publication creates a second hard link at the corresponding
sibling `.install-<token>` and renames it to the target with write-through
and no replacement. If the process exits before rename, cleanup or an
explicit retry can remove that one link only when the recorded physical
identity, digest and exact two-name relationship all agree. Cleanup leaves
the pending decision intact. Explicit reassignment checks the source again.
Ordinary saving abandons the uninstalled intent only after safe cleanup.
After rename, the verified target and stage can complete the receipt on
restart. After receipt commit, retry only removes the validated witness,
including after retirement. Cleanup never scans old `.install-*` directories.

Older records remain readable. A pending operation without residue can
be retried. An older receipt stays authoritative. With no recorded physical
identity, preserve any remaining witness and report recovery for manual
inspection. Keep an older pending intent when its destination is occupied, even
with a different baseline ID. Without a physical identity, a prior save
and an edited installation with a missing witness can look identical.
After preserving the affected files and resolving the conflict outside
the app, retry cleanup or assignment. Never infer ownership from the digest.

These checks assume a trusted workspace and cooperating writers using
the market lock. They detect ordinary file substitution across restarts,
not forged metadata, reuse of the complete identity tuple or adversarial
path swaps during system calls. On Windows the file ID and volume come
from Python filesystem metadata. Unavailable IDs or identity changes fail
closed. Native Windows and power-loss durability remain unverified.
An abrupt exit during private temporary writes may leave unreferenced
temporary files. Their names do not authorize later deletion.

#### Required validation before desktop delivery

Exercise adoption with absent, deferred, pending and completed F11
assignment state. Interrupt adoption before and after publication and
verify that initialization is retried only before the catalog exists.
For deletion, inject failures before catalog replacement, after retirement
and after removal of each file. Reopen
through normal startup and check selection, membership, both baseline
paths, the cleanup state and the legacy bytes and receipt. Also exercise
a concurrent save against a stale confirmation, attempts to write a retired
ID, a corrupt or missing catalog, and recreation of the deleted name.
Verify that deleting a completed assignment target never reoffers
assignment. The [F12 task record](tasks.md#f12-market-administration)
reports simulated interruption and abrupt process-exit evidence separately.
Power-loss verification is **NOT RUN**.

## 9. Release strategy

The internal demo used `0.1.0` metadata and had no tag. The existing
v1.0.0 GitHub Release and source tag are historical records. PR #29
merged the first v2 candidate with distribution version `2.0.0rc1`.
This review branch sets the Python distribution in `pyproject.toml`
to `2.0.0`. A release tag identifies approved source independently.
The PyInstaller spec does not set a Windows executable version resource.

Market-scoped storage, explicit legacy assignment and single-baseline
rollback define the upgrade boundary. Baseline schema version 1 and
catalog schema version 1 remain independent. The v1 release reads only
the root primary and backup. Normal v2 market saves leave both untouched.

Build the Windows x64 onedir artifact on Windows. Before upload, the
workflow checks the source revision and installed distribution, then
exercises the packaged application with a synthetic baseline and DOCX
on the disposable hosted runner. The check requires bundled Python and
Qt modules, a visible configured result, unchanged DOCX bytes and a
clean exit. The executable and `_internal/` must stay together.
Label pre-merge artifacts as candidates. Build and verify the release
artifact from the approved post-merge source. Track source CI, packaging,
artifact inspection, native GUI acceptance and deployment separately.
Historical corpus measurement, approved thresholds, pilot scope and formal
deployment evidence remain separate owner decisions. A push, PR, merge,
tag, GitHub Release, build dispatch, distribution and deployment each
require their own authorization.
