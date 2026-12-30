# Verification records

Historical snapshot. Status, pending steps and evidence here refer to the
revisions under review at the time. See [current work](../tasks.md) and
[engineering decisions](../plan.md) before acting on any checklist.

## 6. Validation evidence summary

[PR #30](https://github.com/BenSun08/design-requirement-checker/pull/30)
merged inline omission fixes at `e48b4ea`. Both Python 3.13 jobs passed in
[post-merge source CI](https://github.com/BenSun08/design-requirement-checker/actions/runs/49292121698)
on macOS and Windows. Additional synthetic probes on that commit exposed
[DOCX findings and local repairs](#docx-candidate-findings). Packaging and deployment
require separate evidence.

The local omission remediation at `3cbd26e` passed 187 focused tests and
all 1,140 tests on macOS with Python 3.13.7 and isolated application data.
Ruff lint and format, mypy, pip check and diff whitespace checks passed.
Qt checks ran offscreen. Candidate macOS and Windows CI, manual GUI review,
packaging and clean-machine deployment were NOT RUN.

The subsequent candidate at `1b2c2c2` passed 1,667 collected tests on
macOS with Python 3.13.7, offscreen Qt and isolated application data.
All six local quality commands and whitespace checks against both the
reviewed main and the previous candidate passed. The [review record](#docx-candidate-findings)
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
| R2 · possible omitted heading | `375887e` applies [the first-gap rule](../spec.md#6-matching-semantics) before the relevant table. Independent hits survive. The rule revision is `gn-prefix-omission-v14`. |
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
the distribution version update. See [worker retirement](review-remediation.md#worker-retirement-review)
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

## Matching rule revisions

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
[spec.md §6](../spec.md#6-matching-semantics). Both retain their original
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
[GN heading prefix](../spec.md#6-matching-semantics). The search still reports
independent identity and description hits in their original blocks.

Revision `gn-identical-grid-v15` separates the [document revision warning](../spec.md#7-document-ingestion-scope)
from GN association eligibility for identical table grids. Of the 19
[synthetic grid revision cases](../../tests/test_legacy_table_grid.py),
four reproduced blocked links on `03ff9c5` and 15 preserved existing
safeguards. All 19 passed locally after the change. These tests cover
current and nested grids, separate revisions and other exclusions.
They do not measure historical accuracy.

Revision `function-summary-only-v16` keeps [function summary hits](../spec.md#6-matching-semantics)
available as locators and requires manual review when they supply all
identity evidence. Of the 23 [synthetic DOCX cases](../../tests/test_function_summary.py)
and one [offscreen Qt case](../../tests/test_ui.py), 11 failed on `1366790`
and 13 controls passed. All 24 passed locally with the new rule. The cases
cover identity fields, repeated positions, preserved review reasons,
header boundaries, the exceptions filter and independent body or GN evidence.
Historical accuracy and packaged desktop behavior remain unmeasured.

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
