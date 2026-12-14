# Design Requirement Checker — Tasks

The actionable execution and backlog document. It does not define product
semantics ([spec.md](spec.md)), engineering invariants
([constitution.md](constitution.md)) or technical decisions
([plan.md](plan.md)).

## Status legend

```text
[x]  implemented and merged to main
[ ]  open / not started
CANDIDATE  implemented on a review branch, pending merge
DEFERRED  intentionally postponed by the owner for the v0.1 milestone
BLOCKED   cannot proceed without external input (evidence, decision, access)
AUTHORIZED  requires explicit owner authorization before starting
```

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
125% remains NOT RUN; see [plan.md §6](plan.md) for evidence boundaries.

## Windows pytest regression follow-up (merged in PR #16)

First-launch startup tests use temporary baseline storage and visible-action
assertions. A reproduced worker-retirement ownership gap is fixed for import
and verification. Stale-import tests now synchronize actual completion orders
and guarantee release of blocking fakes before teardown. Local checks and
Windows repetition evidence are recorded in [plan.md §6](plan.md); final
branch CI is reported in the PR. This maintenance slice does not start Task 6
or Task 7.

## Offline repository study pack (merged in PR #18)

Owner-authorized developer tooling: manual Actions build, focused static
graphs, source-grounded guides, offline source references, learning exercises,
local-resource validation and one transfer ZIP. Production code and runtime
dependencies are unchanged. Implementation decisions and local build usage
are recorded in [plan.md](plan.md); reader instructions are in README.
Remote workflow execution/artifact upload and company Windows-browser smoke
validation remain NOT RUN until separately observed. This does not start
Task 6 measurement, Task 7 application deployment or V0.2 product features.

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

**Task 7 — Windows deployment validation (AUTHORIZED-gated):**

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

- [x] Prevent false identity and description matches across inline
  `w:customXml`. On `2b91ac4`, runs `AL` and `ARM` separated by a wrapper
  containing `OTHER` incorrectly matched `ALARM` as CONFIGURED.
- [x] Report LIMITED for an excluded `w:object` while keeping its existing
  matching boundary. A bare object previously left coverage COMPLETE.

The adapter now uses the same structure list for warning detection and
inline boundaries. Seven of eight synthetic regression cases failed before
the repair. All eight passed afterward, including the existing object
boundary behavior. The cases cover body paragraphs, hyperlinks, table
cells, source bytes, offsets and intact descriptions on both sides of a
truncated requirement. The application, adapter and matching suites passed
335 tests locally. These fixtures exercise the markup, not the contents of
embedded files.

### PR #30 compatibility wrappers (R1–R3)

- [x] Treat inline `mc:AlternateContent` as one omission. Preserve the
  warning for the wrapper and any detected custom XML or embedded object.
- [x] Cover wrappers between runs and inside a run, including hyperlinks
  and table cells. Keep the eight direct-element cases unchanged.
- [x] Document the exclusion of both alternatives, including plain text.

On `2d2dad5`, 11 of 14 new synthetic cases failed. Nine joined `AL` and
`ARM` across alternatives containing custom XML, an object or plain text.
Two classified an interrupted description as SAME. Three direct same-run
object controls passed. After repair, all 22 omission cases passed locally.
The split identity produced MISSING with no evidence and a gap at offset 2.
The interrupted description ended at offset 10 and was NOT_COMPARED.
The intact occurrences on both sides remained SAME.

## DOCX candidate findings

Review base `e48b4ea` (PR #30 merged). On Python 3.13.7, all 26 focused
omission tests and the full 1,048-test suite passed. Separate synthetic probes
used `read_document` and, for identity checks, `verify_document` with
detection phrase `ALARM` and name `AlarmName`. These are observations
from local probes recorded in `0ac91ba`. The entries preserve the original
reproductions. CANDIDATE refers to the repair in this branch. Only the
earlier PR #30 fixes above had merged at the review base.

- **P1 · CANDIDATE · High — false CONFIGURED across a symbol.** Put a run containing
  `w:sym` (Wingdings, `F0FC`) between separate runs `AL` and `ARM`.
  The adapter returned `ALARM` with no gaps or warnings and COMPLETE
  coverage. Verification returned CONFIGURED. Add a regression requiring
  LIMITED and a boundary at offset 2 with no cross-gap evidence. Check
  same-run text and intact hits on either side as controls.
- **P2 · CANDIDATE · High — missing evidence and displaced table locations.** Wrap
  the only `ALARM` paragraph in body or cell `w:customXml`, or wrap its
  row or cell. All four probes returned COMPLETE and MISSING. In a 2×2
  table, wrapping the first row moved the second row to index 0. Wrapping
  the first cell moved the next cell to column 0. The limited-table set
  stayed empty. Require LIMITED for exclusions, mark the affected table
  and preserve grid positions, including spans.
- **P3 · CANDIDATE · Coverage warning missing for field markers.** Insert consecutive
  `w:fldChar` begin, separate and end runs without `w:instrText` between
  `AL` and `ARM`. The adapter records a boundary but reports COMPLETE.
  Require LIMITED while retaining the boundary. Keep ordinary fields
  with instruction text as a control.

### Original local remediation evidence

Commits `a40dba0` (P1 and P3), `3754551` (P2), `78310c0` (skipped
regions), `67bc1e2` (ruby and generated text), `1dbff71` (adjacent
evidence) and `3cbd26e` (body gaps) precede the local report `e5fa903`.
That report recorded 187 focused and 1,140 full-suite passes. Independent
review still blocked that candidate. Its 305 paired synthetic DOCX cases
compared the reviewed main with the local candidate. Replaying both sides
reproduced the original outputs. The additional findings concern
directional content, retained paragraphs, grid properties, strike, legacy
merges, conflict revisions, skipped regions and branch status (R1–R8).
Source CI, packaging, merge and release each require separate evidence.
The following results describe the original local run.

- The inline application and Qt selection initially had 24 failures and
  14 passes. Symbols between and within runs and inline equations produced
  false hits. Drawings, pict and marker-only fields already split runs but
  lacked warnings. The repaired selection including compatibility controls
  passed all 52 cases. Intact flanking descriptions retain source offsets.
  Direct objects, inline alternatives and instructed fields were controls.
- The grid and GN selection initially had 17 failures and 6 passes. Wrapped
  rows and spanned cells shifted following evidence, including through
  controls and revisions. The GN probe compared remarks as DIFFERENT.
  All 23 passed after repair. Excluded text stays unchecked. Supported
  siblings remain searchable and affected tables require review.
- Two unequal-branch cases failed before applying the owner's fallback
  coordinate decision. Both passed in the 69-case grid and GN selection.
  Nested tables retain their ancestor path. Equal branches count once.
- Four symbol/drawing cases in headers and merged continuations reported
  COMPLETE before repair. All 74 adapter tests then passed.
- Ruby and legacy page/date placeholders produced 24 false identity hits
  across paragraphs, hyperlinks and cells. All 24 cases passed after repair.
- A symbol within the GN prefix already produced UNRESOLVED with no
  description comparison once the adapter recorded the gap. Layout probes
  for a discretionary hyphen and a last-rendered page break kept contiguous
  text searchable. These do not establish an intervening visible character
  independent of rendering. No layout or normalization change was made.
- A hidden GN37 heading between GN36 and its table gave RESOLVED and SAME
  for both custom XML and content controls. The two intervening cases failed
  and four outside-section controls passed before the approved change.
  All six now pass. Only an intervening body exclusion blocks the link.
- Five application controls confirmed MISSING without evidence for excluded
  ALARM and CONFIGURED with the original span for adjacent KEEP.

### Candidate review and verification (R1–R8)

**CANDIDATE.** The following repairs build on `e5fa903`. The R numbers
refer to the later 305-case review, independently of PR #30's earlier list.

| Finding | Repair and regression coverage |
|---|---|
| R1 · directional containers | `f5482c1` retains visible text and boundaries inside dir/bdo, hyperlinks and table cells. Spans and strike remain tied to the original runs. |
| R2 · possible omitted heading | `375887e` applies [the first-gap rule](spec.md#6-matching-semantics) before the relevant table. Independent hits survive. The rule revision is `gn-prefix-omission-v14`. |
| R3 · alternate grid properties | `25c2d4e` preserves sibling coordinates and limits unsafe associations. Equal extents count once. Disagreement uses the fallback, including zero for an absent whole row or cell. |
| R4 · alternate strike properties | `232a6f0` resolves compatible declarations through styles and defaults. Uncertain strike stays unknown. Formatting metadata alone adds no omission. |
| R5 · horizontal merge | `0c06821` emits the master with the group width. Continuations cannot supply independent hits or an unambiguous one-column description header. |
| R6 · conflict revisions | `704e4e0` excludes both conflict directions and separates the searchable segments. |
| R7 · skipped regions | `8f76500` reports revisions and nontext content in skipped parts, continuations and table grids. Empty parts and ordinary layout markers alone leave coverage complete. |
| R8 · review status | `4f5fce9` and `bddc801` distinguish candidate repairs, proposed work and merged history. |

Follow-up probes covered related content, equations, orphan deletion
markers, XML comments, default styles and inherited formatting, malformed
geometry, historical properties, tracked numbering and current section
references. Further fixes retain reliable coordinates through nested
alternatives and preserve evidence selection, highlight, strike and
current progress text in Qt. For malformed default-style markers with
identical effective declarations, the checker warns and retains the
agreed result. One independent label expected unknown even when both
paths inherited off. That difference is recorded separately from the
836 matching labels in that probe.

At `1b2c2c2`, local Python 3.13.7 collected and passed 1,667 tests.
Lint, formatting, type, dependency and whitespace checks passed.
The 305-case replay checked 72 changed and 233 unchanged observations.
Fresh independent application checks covered 65 synthetic documents,
90 expected outcomes and 274 raw spans with unchanged source files.
P1–P3 and R1–R8 have candidate evidence. These observations predate
the distribution version update. See [worker retirement](#worker-retirement-review)
for the additional lifecycle checks.

## Matching follow-up

- [x] Add independent function-name and expected-description hits, with
  manual review for description-only evidence (merged in PR #20).
- [x] Associate matched GN headings with their description tables and display
  the linked cell evidence in the review workspace (merged in PR #20).
- [x] Compare independently complete active descriptions in partially
  struck evidence and show a review reminder (merged in PR #21).
- [x] Recognize exact inline replacements and retain complete live table
  descriptions alongside fully struck rows (merged in PR #23).
- [x] Compare all paragraphs of each linked GN description cell and display
  the complete multiline description with its source locations.
- [x] Report multiple occurrences with individual comparisons. Preserve
  CONFIGURED for differing active descriptions and flag aligned parameter
  conflicts. Verify cross-location strike coexistence and the review pane.

## F11 market-specific checklists

**Status.** F11.1–4 were accepted locally on `feat/v2-multi-market`
and merged to main in PR #28. The checkboxes below preserve the
pre-implementation acceptance plan. Local execution evidence is recorded in each slice.
Use the interfaces and review focus in the [F11 implementation plan](plan.md#f11-implementation-plan)
and the six acceptance scenarios in the [specification](spec.md#testing-decisions).

| Spec acceptance scenario | Final desktop check |
|---|---|
| Same document, two markets | F11.4 checks per-market descriptions, evidence and the unchanged DOCX. |
| Manage and restart | F11.3 reloads both markets through normal startup. |
| Resolve pending edits | F11.3 checks all three choices and Escape. |
| Save fails during a switch | F11.3 injects a write failure, retains the draft and retries. |
| Empty scope or no document | F11.3 checks both Start guards and the displayed count. |
| Switch during or after verification | F11.4 checks both a completed run and a late worker after a round trip. |

Each numbered slice ends at its reviewable commit. Select the project
Python 3.13 environment first.
Use `tmp_path` for every storage root (including legacy files and backups)
and independent expected values. For each code slice, run the named focused
command after writing its tests, observe the expected behavior fail, then run
the same command after implementation and require all selected tests to pass.
A selection that collects zero tests does not satisfy either step.

### F11.0 — Decide how existing installations upgrade

**Owner decision recorded, 2026-12-02.** The engineer explicitly assigns
the legacy baseline to the UK or Italy, or defers. Each market owns its v1
primary and backup. A new installation starts in the UK; assignment selects
the destination, and future launches restore the last successful selection.
See the [upgrade and recovery matrix](plan.md#f110-upgrade-and-recovery-decision)
and [persistence contract](constitution.md#9-persistence-principles).

F11.0 review evidence: 48 existing storage tests passed. Eight isolated synthetic
load cases preserved the input bytes. A separate occupied-destination probe
confirmed ordinary save replaces a valid empty baseline. F11.1 and F11.4
record the subsequent migration, restart and desktop acceptance checks.

### F11.1 — Isolate market persistence and implement the approved upgrade

**Depends on F11.0.** Modify `src/design_requirement_checker/domain.py`,
`baseline_store.py` and `application.py` in that package. Test in
`tests/test_baseline_store.py` and `tests/test_application.py`.

**Local automated evidence.** The first market round-trip test failed on
the missing market loader, then passed. The migration slice collected 20
new cases, all failing on the missing inspection entry point. The same
F11 selection then passed all 21 cases. Running both complete suites
passed 146 tests. The interruption cases inject an exception at the
publication boundary and reopen durable state. Real process termination,
power loss and desktop startup acceptance are **NOT RUN** at this slice.

- [ ] In `test_f11_market_round_trip`, load two never-saved markets
  (`no-baseline`, empty item tuples). Save via the application entry point
  without passing IDs. Assert both returned IDs are nonempty and distinct.
  Use the same code with distinct item/alias IDs and text in each market.
  Reopen both, edit Italy, save again and confirm its ID is stable. Check
  the saved UK items, IDs and file pair before and after the Italian edit.
  Repeat a save from a recovered backup and retain that market's ID.
  Inject a first-save write failure on a fresh root: the call raises, reload
  still reports `no-baseline`, and only a successful retry returns a saved ID.
- [ ] Parameterize `test_f11_legacy_upgrade` over the [F11.0 matrix](plan.md#f110-upgrade-and-recovery-decision).
  Include independently authored, valid v1 bytes with CRLF and non-default
  key order. Exercise both primary and backup as the confirmed source.
  Capture all relevant paths as bytes or absent before acting. On success:

  ```python
  assert target_primary.read_bytes() == confirmed_source_bytes
  assert not target_backup.exists()
  assert snapshot(legacy_pair) == legacy_before
  assert snapshot(other_market_pair) == other_market_before
  ```

  Here `snapshot` is a test-local read of each named path, preserving absence.
  Reload and assert original baseline/item/alias IDs and item fields. An
  occupied destination (including backup alone or saved empty primary),
  corrupt data, unsupported schema and deferral must produce their specific
  matrix outcomes. Check both market pairs and the legacy pair after each.
- [ ] Add `test_f11_ordinary_save_wins_before_install`: after inspection
  observes an unused destination, let an ordinary writer finish a save
  before assignment exclusively claims it. The assignment must report a
  conflict. Compare **both** destination paths to the ordinary writer's
  committed state, including backup absence or contents.
- [ ] Add `test_f11_one_legacy_two_destinations`: two independent app
  instances inspect the same source and confirm UK and Italy respectively.
  Coordinate them at the claim boundary with events or barriers. With two
  empty destinations and no injected failure, exactly one succeeds. The
  other reports a conflict, its market pair stays absent, the legacy pair
  is unchanged and reopening identifies only the winner. Use no timing sleeps.
- [ ] In `test_f11_restart_before_install`, interrupt **after durable intent,
  before target publication**. Reopen the same temporary root with fresh
  application state. Assert pending intent, absent destination, unchanged
  source and previous market. Exercise deferral, successful retry, changed
  source (fresh review) and newly occupied target (conflict) independently.
- [ ] In `test_f11_restart_after_install`, interrupt **after publication,
  before the completion/selection commit**. The target already contains
  the confirmed bytes. On fresh startup, a verified pending install completes
  once with the intended market and no rewrite or backup rotation; fail the
  test if recovery attempts a second target publication. Restart
  again after an edit and a later market switch; preserve both. In separate
  cases, change the target bytes or damage the intent record before recovery.
  Assert a conflict/error, the previous selection, and no writes to either
  market pair. Never infer completion solely from an equal baseline ID.
- [ ] Run `python -m pytest tests/test_baseline_store.py tests/test_application.py -k f11 -q` for the red result.
- [ ] Implement `Market` and the five [application entry points](plan.md#responsibilities-and-planned-interfaces):
  `load_market_baseline`, `save_market_baseline`, `inspect_legacy_baseline`,
  `assign_legacy_baseline` and `recover_legacy_assignment`. Ordinary saves
  validate duplicates within one market and reuse v1 atomic save. Migration
  uses the store's coordinated no-overwrite installation of the confirmed
  bytes. Keep explicit-path callers working. UI wiring belongs to F11.3.
- [ ] Rerun the focused command and both complete suites. Commit
  `feat(storage): isolate market baselines and preserve legacy data`.

### F11.2 — Protect drafts and invalidate obsolete runs

**Local automated evidence.** The focused F11 Qt selection failed in four
cases. A checklist edit left a prior result visible, and invalidating each
of three held workers did not request cancellation. After the change, the
four cases passed, including old success, cancellation and error arriving
while a newer run remained active. Both complete Qt suites passed 200 tests.

**Depends on F11.1.** Modify `src/design_requirement_checker/ui/checklist_page.py`
and `ui/main_window.py` in the same package. Reuse the terminal signals in
`ui/workers.py`. Test in `tests/test_checklist_ui.py` and `tests/test_ui.py`.

- [ ] Add `test_f11_draft_across_tabs`: edit an item, change tabs and return.
  Assert the draft and counts survive, stale results and evidence clear, and
  Start stays disabled until the draft is saved or restored to its original
  contents. Save, restart with temporary storage and check the saved snapshot.
- [ ] Add `test_f11_late_verification` using the existing controlled-worker
  pattern. Invalidate an active run, start another, then release the old
  success, cancellation or error. Assert the new run keeps its progress and
  result state and the retired worker releases its owned thread.
- [ ] Run `python -m pytest tests/test_checklist_ui.py tests/test_ui.py -k f11 -q` for the red result.
- [ ] Wire `draft_changed` to action enablement and invalidation. Separate
  clearing results from installing saved items so edits cannot publish a
  draft. Bind the saved run inputs to the generation at dispatch. Use the
  existing cancellation event and generation checks before applying terminal
  UI changes. Both the Start button and its handler enforce eligibility.
- [ ] Rerun the focused command and both complete suites. Commit
  `feat(review): protect pending checklist edits and invalidate stale runs`.

### F11.3 — Connect both tabs to one guarded market selector

**Local automated evidence.** Seven focused startup and Qt cases failed
on the missing selector or the old window title. With market startup and
switching wired, the focused selection passed, and the complete startup,
checklist and review suites passed 213 tests. This includes recovery from
backup through the production entry point in a separate offscreen process,
draft choices and Escape, write-failure retry, and entry into a damaged
market followed by an explicitly confirmed replacement.

**Depends on F11.1–2.** Modify `src/design_requirement_checker/__main__.py`,
`ui/main_window.py` and `ui/checklist_page.py` in that package. Test from
normal startup and visible controls in `tests/test_startup.py`,
`tests/test_ui.py` and `tests/test_checklist_ui.py`.

- [ ] Add `test_f11_market_workspace`: use the upper-right `当前市场` on
  each tab. Check the approved window/header/import copy, both file-picker
  actions, the empty import count, management total/enabled counts and
  `本次核查范围` codes/names after import. Start is disabled without a
  ready document, with no enabled items, with pending edits and during a run.
  Exercise add/edit/enable/disable/confirmed delete and reopen both markets.
- [ ] Add `test_f11_dirty_switch` from the same Italian draft for each
  choice. The dialog names Italy as source and the UK as destination.
  Assert `留在当前市场` and Escape keep the draft; `放弃更改并切换`
  restores the last saved Italian rows on return; `保存并切换` persists
  only Italy and selects the UK. Verify both saved baselines after restart.
- [ ] Add `test_f11_failed_switch_save`: fail the source write at the store
  boundary. Assert the reason is visible, selection still shows Italy and the
  draft is editable. Retry successfully. Also select an empty destination
  and a destination with a load error; its scope, identity and banner must
  describe that destination. Its first save must never inherit the source ID.
- [ ] Run `python -m pytest tests/test_startup.py tests/test_checklist_ui.py tests/test_ui.py -k f11 -q` for the red result.
- [ ] Wire startup, explicit save and switching to the market-aware application
  calls. Implement `_request_market_switch` and the three-choice Qt dialog.
  Keep the selector on the source until a choice permits switching. Publish
  the destination load result and refresh both tabs together. Preserve the
  document and clear results, counts and evidence on an actual switch.
  Update the startup subprocess fixture to redirect the new storage lookup
  as well as the legacy path before starting Qt. Keep the header selector
  usable during verification so a switch can cancel and invalidate the run.
- [ ] Extend the startup test through fresh install, defer/resume and explicit
  assignment from backup. Reopen after successful and cancelled switches;
  check the displayed market, persisted selection and assignment feedback.
- [ ] Rerun the focused command and the three complete suites. Commit
  `feat(ui): switch market checklists across the desktop workspace`.

### F11.4 — Accept the complete desktop workflow

**Local acceptance.** The F11 selection across application, storage,
startup and Qt suites passed 37 cases. The full suite passed 727 cases.
Ruff check, Ruff format check, mypy, pip check and `git diff --check`
passed. The existing implementation passed the new F11.4 acceptance cases
on their first run. The same real DOCX produced `CONFIGURED + SAME` in
the UK and `CONFIGURED + DIFFERENT` in Italy. The test asserted both
expected descriptions, the actual 2s source text and location, unchanged
source bytes, and an explicit rerun after clearing the previous result.
A pending UK worker released after a round trip could publish neither a
late success nor a late error. Two separate processes exercised abrupt
exit after legacy publication and normal startup reconciliation.

The two-market DOCX acceptance also passed in a visible native macOS Qt
Cocoa window under automated control. Human-operated desktop validation,
F11 branch macOS and Windows CI, Windows packaging and deployment, and
power-loss recovery are **NOT RUN**. The green PR #27 merge CI applies to
the main baseline only.

**Depends on F11.3.** Extend `tests/test_ui.py` and `tests/test_startup.py`
using `tests/fixture_factory.py`. Drive the real window, import and matching
path. Use existing worker controls only where deterministic ordering is needed.

- [ ] Add `test_f11_two_market_document`: import one synthetic DOCX with an
  active requirement containing `2s`. Use the same item code/identity phrase
  in both markets, with UK expecting `2s` and Italy expecting `3s`.
  Assert one result per enabled item, `CONFIGURED + SAME` in the UK and
  `CONFIGURED + DIFFERENT` in Italy, with the corresponding expected text
  and original location. Between runs, check that the completed UK summary,
  results and selected evidence clear. Include a disabled item. Check the document ID,
  fingerprint and original file hash across both runs; switch without reimport.
- [ ] Add `test_f11_market_round_trip_during_run`: hold a UK verification,
  switch UK → Italy → UK using the selector, release it, and assert empty
  results, summary and detail until explicit rerun. Wait on finished signals
  and thread retirement. A late failure must also leave the new scope intact.
- [ ] Run `python -m pytest tests/test_ui.py tests/test_startup.py -k f11 -q`.
  Record the observed result. Prior slices may already pass these acceptance
  tests; repair any failure at its owning seam and rerun.
- [ ] Run the full Definition of Done gates below, inspect the desktop flow
  against the approved prototype, and record local, macOS/Windows CI and
  manual evidence separately. Leave Task 6 and Task 7 deferred. Commit
  `test(review): cover cross-market verification through the desktop window`.

## F12 market administration

**Implementation and acceptance.** F12 is on main after PR #28.
F11 local acceptance was recorded at `e055a9c`. Use the [market administration requirements](spec.md#market-administration-f12)
and [desktop persistence design](plan.md#f12-desktop-persistence-design).
The checklist below preserves the execution plan. Each slice records
local test results obtained with temporary application data.

### F12.1 — Adopt the F11 workspace into a versioned market catalog

**Local automated evidence.** The initial 13 F12 tests collected and failed
on missing catalog entry points. The first combined F11/F12 selection
passed 34 tests. Two additional adoption cases exercise an already
installed F11 intent and fallback from an unavailable preference. Both
complete application and storage suites passed 161 tests.

- [ ] Test fresh and deferred adoption, valid F11 selection, pending and
  completed receipts, invalid F11 metadata, failures on both sides of
  catalog publication, and published catalog corruption or missing index.
  Preserve the original F11 metadata and baseline pair bytes.
- [ ] Validate version, selector order, active and retired membership, IDs,
  names and receipt provenance before using a catalog. Managed reads,
  saves, selection and assignment consult the catalog under the store lock.
- [ ] Test add and rename through the application. Append a third market,
  reject blank and duplicate names, keep the current selection, and retain
  baseline data and identities across rename and restart. A new market
  starts empty and may be selected for a deferred legacy assignment.
- [ ] Run the F12 application and storage selection and its F11 regressions.
  Commit `feat(storage): adopt the versioned market catalog`.

### F12.2 — Retire markets and resume file cleanup

**Local automated evidence.** Eight initial retirement tests collected and
failed on the missing deletion preparation entry point, then passed.
A ninth case injected an error after catalog replacement and blocked
writes and cleanup until the next successful synchronization. Both
complete application and storage suites passed 170 tests. The checks
also exercised retained historical receipts, same-name recreation and
refusal to follow a redirected retired directory.

Three independent-process tests passed locally on macOS. The contenders
observed OS lock contention in a shared temporary application directory
before the parent released the holder to save, retire the market, or exit
without releasing the lock through Python. The tests verified stale
confirmation rejection, refusal to save a draft for a retired market, and
lock acquisition after abrupt exit. Windows execution of these tests has
not been observed locally.

Two startup tests also passed on macOS with the Windows staging path and
a host rename in place of the Windows write-through API. A child process
exited after moving either baseline file into staging but before unlinking
it. Startup with a denied unlink kept cleanup pending. A subsequent
startup removed the staged files and marked cleanup complete, preserving
the other market's primary and backup bytes. Native Windows execution
and power-loss durability were not verified.

- [ ] Confirm the target ID, name, checklist pair, item count and replacement
  selection. Reject stale confirmations, the last market, a dirty current
  market and a target with pending legacy assignment.
- [ ] Commit retirement and replacement selection together before removing
  either file. Test pre-commit failure and interruption after retirement,
  after primary removal and after backup removal. Retry idempotently from
  startup. Refuse redirected paths and preserve all unrelated data.
- [ ] Test a concurrent save against a stale confirmation, writes to retired
  IDs, cleanup failure feedback, historical receipt after retirement, and
  same-name creation with a new ID and empty checklist.
- [ ] Run the storage and application suites. Commit
  `feat(storage): retire markets before checklist cleanup`.

### F12.3 — Expose market management in the desktop workspace

**Local automated evidence.** Five focused tests collected and failed on
the missing management action or catalog integration. With the desktop
workflow wired, the complete startup, checklist and review suites passed
222 tests. Native macOS Qt automation also passed market creation, rename
with a retained draft, deletion cancellation, pre-commit failure and
post-retirement cleanup failure feedback.

- [ ] Drive visible Qt controls on both tabs. Check displayed counts,
  current selection, name feedback, add, rename with a retained draft,
  cancellation and guarded deletion. Verify visible and persisted behavior
  before and after failures, including cleanup pending after committed deletion.
- [ ] Adopt the catalog on production startup, show explicit load failures,
  and preserve existing F11 data for recovery. Reuse the F11 switch rules
  when current-market deletion selects a replacement. Keep the current
  document and run intact when another market is deleted or renamed.
- [ ] Run the startup and Qt suites. Commit
  `feat(ui): manage the local market list`.

### F12.4 — Accept the desktop market administration workflow

**Local acceptance.** The F12 selection passed 36 tests and the F11
regression selection passed 39. Both used
`python -m pytest tests/test_baseline_store.py tests/test_application.py tests/test_ui.py tests/test_startup.py tests/test_checklist_ui.py -q`
with `-k f12` and `-k 'f11 and not f12'`, respectively. The final
acceptance tests initially exposed two defects. A restored draft still
showed a pending-save message, and the desktop still displayed a retired
market after a recoverable catalog commit error. Both regressions passed
after the fixes.

The full `python -m pytest -q` suite passed 765 tests. Ruff lint, Ruff
format, mypy, pip check and `git diff --check` also passed.

The offscreen Qt suites covered new and renamed markets on normal startup,
explicit legacy assignment to an added market, active worker handling for
current and non-current retirement, and disabling deletion of a pending
assignment target. A subprocess exited immediately after primary removal.
The next production startup finished backup removal, retained the retired
ID and original legacy files, showed the prior assignment, and allowed a
same-name market with a new ID and empty checklist. Controlled exceptions
also covered retirement before replacement and after each cleanup phase.

Automated native macOS Qt acceptance passed the adopted-catalog F11 DOCX
scenario and F12 creation, rename, deletion, and recovery feedback.
Human-operated GUI validation, development-branch macOS and Windows CI,
Windows packaging and deployment, and power-loss recovery are **NOT RUN**.

- [ ] Reopen through the production entry point after CRUD, interrupted
  cleanup and retirement of a completed legacy target. Include native Qt
  acceptance where available and rerun the cross-market DOCX test.
- [ ] Run the F12 focused suites, all F11 cases and the complete definition
  of done. Report local, native Qt, manual, CI, packaging, deployment,
  simulated interruption, process exit and power-loss evidence separately.
  Commit `test(markets): accept desktop catalog and retirement workflows`.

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

## Maintenance tasks (default agent work for the v0.1 milestone)

```text
[ ] bug fixes (reproduce with a focused regression test first)
[ ] small demo usability fixes
[ ] documentation maintenance (keep the four canonical docs consistent)
[ ] keep CI green on macOS + Windows, Python 3.13
```

## Definition of ready

A work item is ready when:

1. its product semantics exist in `spec.md` (new features) or the defect is
   reproduced with a failing focused test;
2. its engineering constraints are checked against `constitution.md`;
3. its prerequisite evidence or owner authorization exists (especially for
   deferred/backlog sections);
4. it is bounded enough for one focused branch with reviewable subtasks.

## Definition of done

A task is done when:

1. focused tests pass with independently written expected outcomes;
2. the full quality gates pass: `python -m pytest -q`, `ruff check .`,
   `ruff format --check .`, `mypy src`, `pip check`, `git diff --check`;
3. CI is green on macOS and Windows (Python 3.13);
4. the diff has been reviewed against the actual implementation, not only
   commit messages or green CI;
5. documentation matches observed behavior — no unverified PASS claims;
6. the branch/PR is **not** auto-merged; merge requires its own authorization.

## Post-merge review of PR #29

[PR #29](https://github.com/BenSun08/design-requirement-checker/pull/29)
merged at `2b91ac4` on main. [Post-merge source CI](https://github.com/BenSun08/design-requirement-checker/actions/runs/49282567365)
passed on macOS and Windows with Python 3.13. The earlier candidate results
below describe their original revisions. Packaging and deployment remain
separate gates.

Commit `9f8cc7c` repaired the two direct-element cases. The subsequent
PR #30 review exposed a separate gap for compatibility wrappers.
See [DOCX inline omissions](#docx-inline-omissions) for the regression results.

### Worker retirement review

**CANDIDATE.** The PR #29 review identified an unbounded GUI
`thread.wait()` after `finished`. It did not reproduce a freeze. A later
offscreen reimport at `328aa66` stalled during simultaneous worker
destruction and GUI rendering. The [threading decision](plan.md#3-architecture)
records that distinct lock conflict.

In `1b2c2c2`, the worker returns to the GUI thread before destruction.
The GUI retains ownership and retries `wait(0)` on a timer until actual
exit. The regression checks capture uncaught slot failures, exercise
both terminal signals and hold native thread exit open. Independent
offscreen runs observed 87 worker destructions on the GUI thread. A
separate delayed-exit probe held nine threads per round for four rounds.
GUI timers remained responsive and close waited for the last thread.

## Whole-repository review remediation

Review base and observed remote main were both
`6fa004eec61b4aafbc621312cb41f3e6f919bca8`. PR #28 was merged.
[Baseline source CI](https://github.com/BenSun08/design-requirement-checker/actions/runs/48689763610)
passed both macOS and Windows Python 3.13 jobs. Remote `v1.0.0` pointed to
`f66b8ef336b2d5636f213190a42c49724b946973`. The isolated baseline suite
passed 791 tests. Qt resolved the production identity to
`/tmp/drc-review-appdata.*/Library/Application Support/Design Requirement Checker/baseline.json`
with the temporary home configured.

| Item | Reproduction, regression and observed result | Local commit |
|---|---|---|
| 1. Tracked rows and blocks | Five only-hit cases returned COMPLETE before the fix. Production import and verification now exclude tracked row and block content with LIMITED, preserve row coordinates and leave the DOCX bytes unchanged. | `c15465f` |
| 2. Inline gaps | Two split-run cases returned SAME across a content control. Verified no cross-gap identity or description comparison, original run offsets and the omitted-content indicator in the preview. | `c15465f`, `e83a4d1` |
| 3. Strike inheritance | Seven failures in the format matrix. Checked direct, character-chain, paragraph-chain, default style and document defaults, and explicit-off or invalid double-strike values. | `b8796a1` |
| 4. GN heading identity | Unknown and wholly struck headings returned CONFIGURED + SAME. Both now require review with original heading and description evidence. Existing live and struck-row coexistence checks passed. | `b8796a1` |
| 5. Header and footer coverage | Each of six content-control-only parts previously returned COMPLETE. All report the correct exclusion; existing ordinary header/footer checks passed. | `c15465f` |
| 6. Baseline identity | Twelve failed cases across duplicate IDs, source and backup reads, legacy inspection and invalid saves. The corrected application, store, domain and matching suites passed 309 cases. | `8ce0573` |
| 7. Leading prohibition | Owner approved the bounded sentence/clause-leading `禁止` rule. Two cases failed before the change, five counterexamples already passed. The resulting application and matching suites passed 225 cases. | `6028535` |
| 8. Failed reimport | Started a real failed import after a completed check and found the old UI row. The regression now checks list, evidence, query, failure details and late completion. Qt suites passed 243 cases. | `ebe90ce` |
| 9. Retired or stale verification scope | Four regressions failed before repair. Dry restoration of a retired draft, stale start with and without catalog refresh, and stale worker publication now retain the document and suppress obsolete results. F11/F12 plus targeted Qt selection passed 46 cases. | `72d99dd` |
| 10. Interrupted legacy assignment | Owner approved clearing the uninstalled intent under the transaction lock when ordinary save would occupy its target. Restart, second save, reassignment and retirement passed for interrupted and pre-fix independently saved targets. Application and store suites passed 217 cases. | `7d91462` |
| 11. Legacy copy cleanup | Injected witness unlink failures after the receipt. Explicit retry removed the verified witness before and after retirement, preserving the receipt and root bytes. Application and store suites passed 217 cases. | `7d91462` |
| 12. Late cancellation | Two Event-barrier cases and a queued Qt completion reproduced published results after cancellation. The combined application, matching, DOCX, spike and Qt suites passed 519 selected cases. The follow-up verifies cancellation between table association and classification. | `b8796a1`, `e83a4d1` |
| 13. Responsive market lock contention | Five actions previously waited for the lock holder's timeout. Event-driven tests verify the Qt loop can release the real lock holder, then retry after fresh checks. Targeted Qt, F11/F12 and lifecycle selection passed 67 cases. | `69d6171` |
| 14. Close with a draft | Four close choices and one deferred worker case failed before repair. Verified actual dialog choices, save failure preserving the draft, worker retirement and fresh production startup with confirmed discard. | `69d6171` |
| 15. Alias text and identity | Unrelated category edit lost legacy whitespace, ID and notes. The category, replacement and deletion cases passed in the 243-case Qt run. | `ebe90ce` |
| 16. Report output safety | 15 direct/alias input collisions and a failed atomic install reproduced. CLI now refuses aliases and preserves the last report on installation failure. | `a68174c` |
| 17. Actual document identity | Same ID paired with another DOCX passed before repair. Wrong path and same-path replacement are covered using the independently pinned DOCX digest. | `a68174c` |
| 18. Historical denominators | Mixed fixture cohort previously counted synthetic false positives and coverage. Historical precision/recall and document coverage now use the historical cohort, with explicit synthetic diagnostics. Evaluator suites passed 84 cases. | `840e559` |
| 19. Strike and coverage scoring | Configured PARTIAL and mixed locations were scored NONE; coverage discrepancies were omitted. Verified all contributing source locations and coverage correctness and discrepancy output. | `840e559` |
| 20. Evaluation provenance | Unrelated calling checkout supplied the old SHA. Reproduced and verified loaded-checker Git context plus baseline/backup, DOCX and label digests. Combined evaluation and store suites passed 123 cases. | `a68174c` |
| 21. Review timing and input freeze | Single-group timing was reported MEASURED and two-group delta was absent. Verified sample counts, medians and change. The guide now freezes the selected market's actual primary and backup inputs. | `840e559` |
| 22. Synthetic validation | Task 6 tooling was exercised solely against isolated synthetic files. Historical metrics, thresholds and pilot scope remain deferred. | `a68174c`, `840e559` |
| 23. Windows quality gate | The structural test failed on the shared PowerShell step. Each quality command now gates the packaging step independently. Local structural test passed; Windows build dispatch NOT RUN. | `a3a9fee` |
| 24. Repository study pack | Two ZIP collision cases and a stale offline anchor reproduced. Authored links, custom ZIP root and transfer guidance, no-overwrite behavior and offline Chrome navigation verified. The browser checker now verifies nested page enumeration, with 156 visits across the two widths. The committed .ua graph remains labelled with its historical SHA. | `60ac25e` and browser-check follow-up |
| 25. Canonical and release documentation | Current multi-market and rollback paths documented. The confirmed existing v1.0.0 Release, v0.1, prototypes and rule history are retained. The owner delegated version selection based on the implemented scope. Python package `2.0.0rc1` identifies the local v2 review candidate. Both persisted schema versions remain 1. | This documentation commit |
| 26. Delivery evidence | Baseline CI is recorded above. Candidate remote source CI, Windows onedir packaging, Windows artifact inspection, human-operated native GUI and real power-loss recovery are NOT RUN. Task 7 Windows 10/11 standard-user offline deployment is DEFERRED. | This documentation commit |

### Clean candidate verification

Source and package-tooling verification ran from a new local clone of
`0ce56c622a09dd5203abc4eec92995950dc5322a` on macOS with Python 3.13.7.
Qt resolved the production AppData identity inside the run's temporary
root. All document and persistence probes used synthetic data.

| Gate | Observed result |
|---|---|
| Full pytest | PASS, 896 tests |
| Ruff lint and format check | PASS, 85 Python files already formatted |
| Strict mypy | PASS, 14 production files |
| pip check | PASS, no broken requirements |
| git diff --check | PASS for the clean checkout and the candidate range |
| Native macOS Qt automated acceptance | PASS for two-market SAME/DIFFERENT review, failed reimport and empty result list |
| Archived v1.0.0 source with isolated AppData | PASS, read only the original root pair after v2 market writes; root bytes unchanged |
| Candidate study pack | PASS for clean source provenance, custom ZIP root and instructions, both directory and ZIP integrity checks, offline dependencies, 29,203 local links and 156 offline visits covering all 78 HTML pages at both widths |
| Candidate macOS and Windows remote source CI | NOT RUN |
| Windows onedir build and packaged artifact inspection | NOT RUN |
| Human-operated native GUI acceptance | NOT RUN |
| Windows 10/11 standard-user offline deployment | DEFERRED, Task 7 |
| Actual power-loss recovery | NOT RUN. Filesystem fault injection and independent process-exit recovery are covered by local automated tests. |
| Historical Task 6 measurement, thresholds and pilot | DEFERRED, owner decision and evidence required |

The local workflow structure check for item 23 ran without dispatching a
remote build. The original worktree remained clean on the review base.
