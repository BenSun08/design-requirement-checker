# Design Requirement Checker — Product Specification

This is the authoritative product specification: what the product is, what
users can do, functional requirements, UX behavior, domain semantics,
supported scope, current limitations and future features. Engineering
invariants live in [constitution.md](constitution.md); how the product is
built lives in [plan.md](plan.md); work status lives in [tasks.md](tasks.md).

## 1. Product overview

Commercial-vehicle electrical/software engineers prepare order-specific
《设计开发要求》 (design and development requirements) documents. The
first release serves engineers checking UK drive-module requirements. They
look for expected functions and interpret wording and deletion formatting.
The current workflow covers multiple markets and master/slave domain
controllers through the same verification entry point.

The Design Requirement Checker is a **local desktop application** that checks
a selected `.docx` against an engineer-maintained checklist baseline and
presents explainable, deterministic results for human review. It never
decides engineering acceptance — a human reviewer does.

Key properties: local/offline operation, no account, no network, source
document bytes never modified, every positive finding backed by inspectable
evidence.

## 2. Current milestone

**v0.1 Internal Demo** closed on 2026-09-23. The published v1.0.0 release
uses the single-baseline workflow. The current source implements the
multi-market desktop workflow. These three validation states are distinct:

```text
Internal Demo Ready  ≠  Production Ready  ≠  Pilot Approved
```

The product is feature-complete for internal demo use. Formal historical
accuracy measurement (Task 6) and clean-machine/no-admin/offline deployment
validation (Task 7) are deferred by the owner; no production or pilot
readiness claim is made. See [tasks.md](tasks.md) for the deferred backlog.

## 3. Users and workflow

Primary users are the engineers checking an order. Baseline maintainers are
the same users in this milestone — there are no roles, permissions or
collaboration features.

The implemented workflow:

```text
select shared market (当前市场)
→ maintain its checklist (检查项管理)
→ import DOCX (导入 DOCX, file dialog)
→ explicit verification (开始核查, cancellable)
→ review summary counts
→ filter / search
→ inspect expected vs actual text
→ inspect every evidence occurrence
→ inspect reconstructed source context (prev/current/next block)
→ make a human engineering judgement
```

Interface language: simplified Chinese. Documentation: English.

## 4. Functional requirements

| ID | Requirement | Status |
|---|---|---|
| F01 | Import a local `.docx` via file selection; show its name; unsupported files produce actionable errors | Implemented (drag/drop not implemented — see Future Features) |
| F02 | Explicitly run verification against enabled baseline items; one result per enabled item after a complete run; no stale results presented as current | Implemented |
| F03 | Show CONFIGURED / MISSING / STRUCK_OUT for resolved results, independent of match method; UNRESOLVED (待人工核查) as a separate resolution condition with status unset | Implemented |
| F04 | Summary counts (total = configured + missing + struck_out + unresolved; description difference orthogonal), filters (全部/已配置/未配置/已划除/待人工核查/仅异常) and search; filtering never changes totals or recomputes verification | Implemented |
| F05 | Dense list/detail review workspace: selecting a result shows baseline, evidence, comparison and source context | Implemented |
| F06 | Maintain the checklist: add/edit/disable/confirmed-delete; code, name, detection phrase, category, expected description, aliases, notes; stable identifiers | Implemented |
| F07 | Preserve document structure and formatting: paragraph/table/run evidence and source coordinates survive ingestion | Implemented |
| F08 | Deterministic offline checking: same document, baseline and rule revision yield equivalent results; no network needed | Implemented |
| F09 | Explain evidence: raw text, matched term, transformations and all relevant candidates are inspectable | Implemented |
| F10 | Failures distinct from absence: a failed extraction never produces an all-missing report; partial supported-scope coverage is visibly LIMITED | Implemented |
| F11 | Select one current market for document review and checklist management. Protect pending edits on switch and verify the retained document against that market's saved, enabled items (§14). | Implemented on main. |
| F12 | Maintain the local market list by adding an empty market, renaming a market and confirming deletion of a market and its saved checklist (§14). | Implemented on main. |

## 5. Domain model

Semantics of the core concepts (exact fields are visible in
`src/design_requirement_checker/domain.py`):

- **CheckItem** — stable `item_id`, unique `code`, canonical `name`, required
  engineer-maintained `detection_phrase`, `category`, optional
  `expected_description`, `aliases[]`, `enabled`, `notes`. The matcher
  searches the detection phrase, aliases, name, and nonblank expected
  description independently. The phrase is never auto-derived from the name.
- **CheckItemAlias** — stable `alias_id`, `text`, `notes`; an explicit
  alternative detection phrase; an alias hit never asserts description
  equality.
- **Document** — immutable input snapshot: filename, content fingerprint,
  blocks, ingestion state, `Coverage` (COMPLETE/LIMITED), warnings.
- **DocumentBlock** — paragraph or table-cell paragraph with raw text,
  `TextRun[]` and location; no cross-cell concatenation.
- **TextRun** — raw text with `[start, end)` offsets and
  `effective_strike` = true / false / **unknown** (never silently false).
- **DocumentLocation** — document/part/block coordinates (body or
  table/row/cell/paragraph, nested-table ancestor paths). Internal offsets
  are zero-based; UI coordinates are one-based. Locations are stable only
  for the identified snapshot.
- **CheckResult** — item snapshot, document id, `Resolution`
  (RESOLVED/UNRESOLVED), `CheckStatus` (set only when RESOLVED), evidence
  list, `primary_evidence_id` (initial UI selection aid only),
  `ComparisonState` (SAME/DIFFERENT/NOT_COMPARED), review reasons, rule
  revision. A resolved result can carry a review reminder.
- **MatchEvidence** — raw text, matched span(s), requirement span(s),
  matched term, alias id, `MatchType` (EXACT/NORMALIZED/ALIAS/FUNCTION_NAME/
  EXPECTED_DESCRIPTION/TABLE_DESCRIPTION),
  transformations, strike coverage (NONE/FULL/PARTIAL/UNKNOWN), and raw
  source spans for any accepted surviving description. Whole-cell evidence
  uses the first paragraph for its primary location and retains the
  additional source blocks.
- **MatchType** — FUZZY, MANUAL and SEMANTIC are reserved names for
  separately approved future features, not implemented behavior.

A verification run groups the document identity, enabled baseline snapshot,
rule revision, lifecycle (completed/cancelled/failed) and results. A
cancelled or failed run is never a completed report. Coverage is run-level
and independent of status/resolution.

Status meanings: **CONFIGURED** — accepted evidence contains an active
mention of the function (not proof the whole expected description is
satisfied). **MISSING** — no qualifying evidence found within the
successfully checked supported scope (UI wording: 在已检查范围内未找到匹配
证据; not proof of physical absence). **STRUCK_OUT** — all qualifying
occurrences are fully struck with no active/partial/unknown qualifying
occurrence. **UNRESOLVED (待人工核查)** — evidence requires review, for
example when an identity appears only in a function summary, ownership is
ambiguous or strike coverage is uncertain or conflicts with active evidence.
The status stays unset and the reviewer sees the reasons and all evidence.

A single active occurrence with `3s` against an expected `2s` is
CONFIGURED + DIFFERENT. Any comparable active difference makes the
overall comparison DIFFERENT. Each occurrence reports its own comparison.
Conflicting active values add a review reminder with the affected values
and locations. An empty expected description yields NOT_COMPARED with
a visible explanation. No confidence
percentages exist anywhere; a text match is not a calibrated probability.

## 6. Matching semantics

Deterministic detection only. Conservative normalization allowlist (N1
whitespace runs, N2 line breaks in comparison text, N3 selected full-width
punctuation), raw↔normalized offset traceability, numbers/units/negation/
operators/case preserved distinctly. Identity hits come from the detection
phrase, aliases, or function name. A nonblank expected description can also
produce independent substring hits. Description hits without identity
evidence require manual review. Plain-text spans associate forward within one
paragraph or cell paragraph. Overlapping identity hits remain visible, with
the configured phrase or alias span used for description and parameter
comparison when the identity is unambiguous. A name and a phrase from
different check items claiming the same span are ambiguous.

When every identity hit is confined to the function column of one or more
function summaries, require manual review (`function-summary-only`). A
summary is a top-level table with two observed columns. Its first row has
the unmerged labels `序号` and `功能` in that order, one nonblank paragraph
each, with no text gaps or nested tables in the header. Ignore surrounding
whitespace and blank header paragraphs. Only direct hits in the second
column below the header, in cells spanning one column, count as summary
entries. An independent expected-description hit cannot establish identity.

Keep the original hits as locators, skip description comparison and include
the result in the exceptions filter. Show the review reason, distinct
summary locations and original strike formatting. An identity hit outside
those entries leaves the existing matching and GN association rules in effect.

An owner-approved policy applies when sentence- or clause-leading `禁止`
immediately precedes a positive identity hit. Keep the raw source and forward
requirement span, and flag the item for manual review. For example, the
positive baseline `开启高压输出` requires review against `禁止开启高压输出`.
`禁止断电；开启高压输出`, `解除禁止后开启高压输出` and an expected
description beginning with `禁止` are outside this rule.

A matched body heading starting with `GN<number>:` scopes a function section
up to the next such heading or the document end. A unique top-level table
with a unique `功能描述` header in its first row identifies the description
column. Each associated cell supplies one description. Join the paragraphs
from its first to its last nonblank paragraph with line breaks in document
order and compare the resulting text to the baseline under N1–N3.
Existing spaces or line breaks in the baseline can match the paragraph
separators. Preserve the source paragraphs and runs for inspection.
Identity hits remain available as location evidence. An unknown or fully
struck heading cannot supply the sole identity for an active description.
Keep both locations available for review.
When multiple items claim one GN heading, mark each heading identity hit
as ambiguous even when the matched spans do not overlap. Preserve its
original spans and strike coverage as diagnostic evidence.
Another item claiming the heading, an uncertain column or continuation,
or excluded content in the linked table requires manual review.
An excluded body block between the matched heading and its table can hide
another section. Require manual review (`uncertain-function-table`), retain
independent identity and description hits, and skip the table association.
A gap before the heading or after the table alone does not break that link.
The same review rule applies to an intervening body paragraph with an
inline omission if the text before its **first** gap could start a GN heading.
After N1–N3 and removal of leading spaces, that text must be empty, `G`,
`GN`, or `GN` followed by ASCII digits and optional spaces. This includes
a wholly omitted heading, a hidden prefix with a visible title, a hidden
number and an omitted colon. Do not inspect the omitted text. An omission
after ordinary prose cannot start a heading. Layout markers without a text
gap do not interrupt the link. The next visible heading starts its own scope.
The review pane opens on a linked description when available, preserves
line breaks in the expected and actual descriptions, and shows the
coordinates and strike formatting of the original paragraphs.
Full rules are in [constitution.md §7](constitution.md).

For a multi-paragraph description cell, derive strike coverage from the
nonblank source paragraphs. Unknown formatting in any of them takes
precedence. A fully struck cell can qualify as struck-out evidence.
Partial strike in a multi-paragraph cell requires manual review.

A partially struck description within one paragraph can provide active
evidence when the strike covers separable whole clauses or only whitespace,
the identity match is unambiguous and active, and the surviving text matches
the full normalized baseline with at most changes to standalone numeric
quantities of the same units. Separators between surviving clauses remain
in the source. Quantity structure establishes completeness. Description
comparison and conflict detection use the actual surviving values, including
aligned parameter positions. Unknown formatting and incomplete edits still
require manual review. The review workspace shows
the surviving description, a partial-strike reminder for configured results,
and the unmodified source with its strike formatting.

An inline replacement can also provide active evidence when the struck
fragment starts at a clause boundary and the following unstruck text repeats
its opening Han characters. The entire surviving description must exactly
match the normalized baseline for this rule.

When all qualifying evidence belongs to one function table with an active
heading match, fully struck rows can coexist with live rows. All live
descriptions must align with the complete baseline description. This
supports CONFIGURED, including description
differences from the baseline. The review workspace selects live evidence
and retains the struck rows with a review reminder.

A complete, unambiguously associated active description that matches a
nonblank baseline can also coexist with fully struck occurrences at other
locations. A table description qualifies for this rule under an active
heading. Bare identities and unassociated description hits cannot establish
this match. Unexplained partial strike, unknown strike and uncertain table
association still require review. Parameter conflicts require differing
values at corresponding positions in descriptions with the same literal
structure and units.

No fuzzy or semantic matching in v0.1.

## 7. Document ingestion scope

Supported: main-body paragraphs and table/cell paragraphs (including
nested/merged tables with ancestor coordinates), hyperlink-contained runs,
effective strike resolved through the full style chain.
Directional wrappers (`w:dir` and `w:bdo`) preserve runs in logical source
order, including runs inside a single hyperlink. They do not reset
hyperlink nesting or remove boundaries around unsupported content.
Within `w:t`, retain character data on both sides of XML comments and
processing instructions. The XML metadata adds no visible text or gap.

Excluded and surfaced as `Coverage.LIMITED` when detected: tracked
revisions, text boxes, content controls, field codes, footnote/endnote
references, smart tags, custom XML wrappers (`w:customXml`), Word symbols,
drawings, pictures, Office math (including direct math runs and fractions
outside an equation wrapper), ruby annotations and their base text,
legacy page-number and date placeholders,
embedded objects (`w:object`), `altChunk`, nested/invalid hyperlink structures,
subdocument anchors (`w:subDoc`), related content (`w:contentPart`) and
header/footer content. An inline content reference marks an omission
even when both adjacent text fragments belong to the same run. A body
reference marks a block gap. Referenced content supplies no searchable
text, and the checker never fetches external targets. Block equations
(`m:oMath` and `m:oMathPara`) mark a body gap or limit the containing
top-level table without consuming row or cell coordinates. Office conflict
insertions and deletions are excluded as tracked revisions. Neither side
is accepted. An isolated deletion marker (`w:delText` or `w:delInstrText`)
still marks an omission if its enclosing deletion is missing.
Malformed, protected or unreadable files fail
explicitly with categorized errors — never a fabricated all-missing report.
Within a supported paragraph or hyperlink, an inline `mc:AlternateContent`
wrapper containing alternative content between runs or inside a run
creates one omission at its position.
The adapter reports LIMITED and excludes both `mc:Choice` and `mc:Fallback`,
even if either contains ordinary text. The omission is independent of any
additional warnings for structures inside the alternatives.

Alternatives confined to run or paragraph properties create no text
boundary. XML comments and processing instructions do not change that
classification. Read strike and double-strike declarations along the current
property and style inheritance paths, including referenced styles and
document defaults. A value or style reference must agree across every
choice and fallback, including nested alternatives. A missing fallback
counts as an absent declaration. Absence throughout permits inheritance.
An incomplete or conflicting declaration at the effective layer leaves
strike unknown and requires review. The existing double-strike rule still
applies. Encountered compatibility markup limits coverage, including in
the affected top-level table. Unreferenced styles do not limit other tables.
Tracked property revisions and compatibility choices in a consulted
style, base style or document default limit coverage wherever that source
is used. This includes paragraph metadata. Only the current declarations
supply formatting.

Use the last enabled default paragraph style in each possible branch.
The marker accepts `1`, `true` and `on`. A style with no type defaults
to paragraph. A default without an identifier can supply its own properties
and base style. Do not invent an identifier. An invalid default marker or
duplicate identifier encountered during resolution limits coverage. Require
manual review when the possible strike declarations conflict. Identical
declarations remain usable, including agreement to inherit the next layer.

Field markers create a boundary and a field warning even without instruction
text. Consecutive omissions at one offset share one boundary. Direct result
runs remain searchable. All header and footer variants and merged
continuation cells report detected exclusions even without text nodes.
These include imported chunks, nonbreaking hyphens and tracked property
changes. Empty paragraphs, ordinary formatting, bookmarks, discretionary
hyphens and last-rendered page breaks alone do not limit coverage.

Block custom XML and compatibility alternatives remain outside extraction.
Within tables their warnings limit the containing top-level table, including
when the exclusion occurs in a nested table. Count wrapped rows and cell
grid spans at their own level through content controls and revision wrappers.
Count equal compatibility branch extents once. When extents disagree, use
the fallback extent (zero if absent) and warn `ambiguous-alternate-grid`.
Neither branch supplies searchable text. Word may render another layout.

For alternatives inside row and cell properties, apply this convention to
the leading grid offset and column span, including inside excluded cells.
When widths disagree and the fallback omits the property, the retained
row starts at column zero or the retained cell occupies one column. An
absent whole row or cell contributes zero. Warn about the ambiguity and
withhold GN association for the affected top-level table in either case.
Alternatives in the table grid, properties or row property exceptions
also limit that table without creating text gaps. A direct `gridBefore`
larger than a known grid width is ignored and reported. An ignored offset
and layout-only choices leave the known bound intact. Count only current
grid columns. Alternatives must agree on a single grid and its nonzero
column count before it can establish an upper bound. Do not infer a
bound from a missing, ambiguous or potentially expanded grid. A span
can extend the grid even in a branch whose fallback contains no rows.

Emit a merged cell once at its master. Sum the widths of a legacy
`w:hMerge` restart and its consecutive continuations, including implicit
continuations. Equal-width choices without a fallback contribute their
agreed leading continuation width even if the cells are partitioned
differently. Preserve that span in nested locations. A vertical group
must continue at the same grid column and width. A possible continuation
cannot supply independent evidence. Visible content in continuations,
orphan continuations, inconsistent merges and invalid or duplicate grid
declarations limit the table. A reliably extracted multi-column
`功能描述` header still cannot identify a unique description column.

Ingestion keeps paragraphs as separate blocks. Unsupported inline content
leaves a visible boundary at its original position, including the start or
end of a reconstructed paragraph. Identity and requirement spans cannot
cross the omission. Search each visible segment independently for all
four fields, retaining non-overlapping matches per term within that segment.
Normalize whitespace separately on either side. A forward requirement span
truncated by an omission
before its delimiter cannot establish a description comparison. Trailing
layout whitespace alone does not close a sentence before an omission. Table
coordinates retain excluded revision positions when numbering subsequent
rows. Tracked run, paragraph, section and table property changes also
produce a coverage warning. This includes previous numbering stored in
`w:numberingChange`, which adds no text gap.

Since `gn-identical-grid-v15`, a table grid revision still raises
`tracked-revisions-unsupported` and keeps document coverage LIMITED.
GN association is permitted when the sole `w:tblGridChange` at the
end of a grid contains one prior grid identical to the current grid.
Both must have matching grid attributes and the same nonempty sequence
of plain columns with exactly matching attributes, including widths.
Only XML layout whitespace is immaterial. A changed or uncertain grid,
another property revision or any other table exclusion still blocks
association for the containing top-level table, including when nested.
Only the current grid supplies coordinates. Prior snapshots never supply
searchable content.

Header and footer variants containing only block content controls are
also excluded and reported.
Compatibility branches in or around current section properties limit
coverage. This includes final body sections and paragraph section breaks.
Body-level content controls and custom XML may enclose section breaks.
Inspect those references while retaining the block omission. Do not
take section breaks from table cells or text boxes.
Check each internally referenced header and footer for excluded content
without selecting a branch, extracting its text or introducing a body
gap. Historical section properties are outside that lookup. Only GN
description comparison combines paragraphs within a reliably identified cell.

## 8. Review workspace UX

Compact desktop window: title/toolbar (导入 DOCX / 开始核查 / 取消核查 /
检查项管理), summary + search strip, QSplitter with a dense result list
(code/name/status/difference hint, ~40%) and a detail pane, persistent
status/footer.

Presentation follows the browser prototype using native Qt widgets: a
76-logical-pixel minimum header, 48-logical-pixel minimum navigation, 24-pixel
page side margins, and a centered import card capped at 800 logical pixels.
Native installed fonts use explicit point sizes; no fonts are bundled.
At compact widths, search moves below the filters. At short heights, the
import card and review workspace use less vertical padding. Keep the header
and text at their normal scale. The market selector and adjacent actions
share the height of the tallest native size hint. The default window is
1440 × 900 with a 1024 × 600 minimum.

- The header groups the product title and shared market controls. The
  navigation row keeps the local-processing privacy note. The document bar
  groups the filename, current action or rerun prompt, coverage, block count
  and fingerprint. Renaming the current market updates a visible switch
  prompt without replacing a later status.
- Before verification, the market and enabled count remain in view while
  the reviewer scrolls the codes and names under `本次核查范围`.
- Results are grouped by review priority, preserving checklist order within
  each group. Search covers code, name, category and expected description.
  Search, Ctrl+F and filters are available only in the active document
  workspace after verification completes, including when nothing matches.
  Opening the checklist leaves the query intact and disables the shortcut.
  Filtering updates the visible count while summary totals describe the run.
  If the selected result stays visible in this run, keep its exact evidence
  hit, expansion and detail scroll position. Otherwise select the first
  visible item. With no matches, clear selection and show how to restore
  results. A new run or document starts with the primary evidence again.
  A row wraps long names and exposes code, name, status and any difference
  hint to accessibility tools, with category and reminders in its description.
- Detail shows canonical name/category/code, status, match method, expected
  vs actual text, difference (`2s → 3s` style rendering), review reasons,
  and reconstructed prev/current/next source context with requirement-span
  highlighting. The occurrence list groups overlapping hits in one source
  span and shows each whole GN description cell as one location. Each
  location displays its strike state and comparison result. The reviewer
  can expand the list of underlying hits and select a source position.
  Locator hits and unassociated description candidates appear below the
  requirement locations. Show locations and expanded hits in groups of
  12, including totals and navigation through every page. Paging keeps
  the selected source and comparison visible in the detail document.
  When browsing another page, offer a link back to the selection. Filters
  that keep the same result visible also retain both page positions.
  Open on the page containing the primary evidence, preferring a complete
  active match when available.
- For partial strike, the actual-content column shows the selected original
  requirement with its inline strike formatting, including all paragraphs
  of a linked description cell. When matching identifies a surviving
  description, show it separately and use only that text for the difference
  display.
- STRUCK_OUT detail renders actual text with a strike line plus a textual
  label; MISSING detail shows the scope-limited message with no fabricated
  location; NOT_COMPARED shows the human-readable reason.
- A persistent 检查范围受限 notice marks LIMITED runs and survives
  filtering and navigation. Keep the count and 查看详情 visible. Omit the
  single-line preview below 1200 logical pixels wide or 720 high. A
  scrollable, read-only dialog gives keyboard access to the full list at
  any size. Show a short Chinese summary and instructions for checking
  omitted content, along with each original warning code. Unknown codes
  prompt manual review. Close the dialog when replacing the document.
- A footer showing run progress follows completion, cancellation and
  invalidation. Preserve newer market and checklist feedback.
- Selection highlight must never resemble engineering approval; no "passed"
  language.
- Keyboard: Up/Down/Enter row navigation, Ctrl+F search focus, dialog focus
  trap with Escape.
- UI lifecycle: EMPTY / IMPORTING / READY / VERIFYING / COMPLETED /
  CANCELLED / FAILED drive action enablement. Import and verification run
  in the background with indeterminate progress. Only verification supports
  cooperative cancellation. Closing during import waits asynchronously.

## 9. Baseline management

检查项管理 opens a checklist workspace for the selected market:

- Add/edit dialog: required code (unique), name, detection phrase; optional
  expected description, category, notes; aliases one per line. Stable
  `item_id`/`alias_id` survive edits and restarts. An unchanged alias retains
  its original text and notes, including legacy leading or trailing spaces
  and line endings. When an item has a multiline alias, the dialog shows a
  field for each existing alias and a separate field for appending new ones.
- Expected descriptions, aliases and notes use multiline editors. The
  resizable editor defaults to 760 × 640 (minimum 560 × 520); its form
  scrolls at smaller sizes while save/cancel remain reachable. Management
  descriptions wrap, and row heights adapt to page and column resizing.
- Duplicate code rejected; duplicate name and overlapping detection phrases
  flagged for explicit confirmation; empty expected description allowed.
  With no expected description, display 仅核查功能是否出现. The detection
  phrase and aliases still apply.
- Disable is reversible; delete requires confirmation. Disabled items are
  persisted but excluded from the next run.
- Add, edit, enable, disable, and confirmed delete update the list and its
  item count immediately. Edit and toggle keep the affected item selected
  and preserve the scroll position within the available range. After a
  deletion select the next row, or the preceding row at the end of the list.
  The page names the action and item and indicates that the changes are
  pending until Save Baseline (保存基准) succeeds.
  The tab and checklist footer both show 未保存 while the draft differs
  from the saved snapshot. The marker survives a failed write or cancelled
  switch. Clear it on restoration, explicit discard or successful save,
  even when a subsequent market selection fails.
- After the local write succeeds, a confirmation dialog shows the number
  of saved checklist items. The page also retains the saved status. If a
  save fails or is cancelled, the page shows that the baseline was not
  saved and retains the pending edits.
- Saving invalidates current results; rerun required. Baseline edits never
  silently corrupt or discard the saved data (see §10).
- Each market owns a single baseline. Customer/order templates, roles and
  synchronization remain outside the workspace.

## 10. Persistence behavior

Under `QStandardPaths.AppDataLocation`, each market stores a UTF-8 v1 JSON
baseline at `markets/<marketId>/baseline.json` with adjacent
`baseline.json.bak`. The independent catalog at `markets/catalog/index.json`
owns active and retired market IDs, selection and the legacy assignment
record. It also uses schema version 1. See the two-temp-file save,
backup and upgrade contract:
[constitution.md §9](constitution.md).

Before replacing either member, saving checks both existing files for
readability and schema compatibility. Failure to establish their state
blocks the write and retains the draft for retry. A readable but corrupt
primary is never rotated over a usable backup.

The application directory can be replaced by a newer build at any time; the
user data directory survives replacement. The single-baseline v1
application reads only the root `baseline.json` and `baseline.json.bak`.
v2 market changes are never copied back automatically.

## 11. Error / recovery behavior

- Selecting a replacement DOCX clears the previous document, results,
  selected evidence and result query immediately. Search and filters leave
  import failure details in place.
- Import failure: categorized explicit error (file-access / invalid or
  unreadable document / unexpected parser error); state stays consistent;
  never an all-missing success. Show Chinese recovery steps before the
  technical reason and detail. Handle unknown reasons explicitly. A failed
  verification also gives retry guidance and leaves the result set empty.
  Render diagnostics as selectable plain text.
- Cancelled verification: no result set shown; cancelled ≠ completed.
- Closing with unsaved checklist changes offers save and close, explicit
  discard, or cancel. A failed save leaves the window open with its draft.
  If a worker is still active, the window defers the decision until the
  worker has retired.
- Stale background outcomes (superseded generation or document) are ignored.
- Startup baseline conditions are distinct, explicit banners: normal /
  no-baseline / backup-recovered / corrupt-load-error / unsupported-schema.
  Unsupported schema is distinguished from corruption on load and save.
  The startup banner identifies a recovery action. Where diagnostic text
  is available for a catalog or baseline error, 技术详情 opens a scrollable
  read-only view. Reloading the baseline closes the old diagnostic.
- Failed saves keep the editor open with the candidate intact and never
  mutate the stored baseline.

## 12. Non-functional requirements

- Deterministic: identical inputs + rule revision → identical results.
- Offline: no network dependency at runtime; no telemetry.
- Source DOCX bytes unchanged (verified by hashing in tests).
- Responsive: import/verification off the UI thread; cancellation honored
  before each (item, block) candidate scan, before association and
  classification, and before result publication.
- Scale: designed for tens–hundreds of items and hundreds–thousands of
  blocks; demonstrated near 3,000 blocks × 100 items at ~1.1 s in the S6
  spike.
- Chinese text first-class: labels, IME input, long descriptions wrap.
- Runs on Windows 10/11 x64 as an ordinary user without administrator
  privileges or installed Python/Qt/Office (target; formal validation
  deferred — see [tasks.md](tasks.md)). Company Python 3.8 installations
  remain untouched; the packaged app carries its own runtime.

## 13. Current limitations

- No measured historical accuracy — no independently labelled corpus has
  been supplied; all metrics NOT MEASURED.
- Formal clean-machine / no-admin / offline Windows deployment matrix
  deferred (owner demo smoke check exists, which is not validation).
- No drag-and-drop import; file-dialog selection only.
- No report export.
- No fuzzy, semantic or LLM matching (by design in v0.1).
- Whole-cell description comparison is limited to reliably associated GN
  function tables. Requirement spans remain within their source paragraphs.
- LIMITED coverage still allows results from the checked scope. Review
  omitted material in the source document. Text on opposite sides of a
  recorded inline omission cannot establish a single match.
- Check [excluded symbols, fields and wrappers](history/verification-records.md#docx-candidate-findings)
  in Word. LIMITED identifies skipped material without interpreting its
  contents or determining which compatibility branch Word displayed.
- No automatic engineering approval — the tool surfaces evidence and
  uncertainty; a human decides.
- Each market has one saved baseline. There are no templates, baseline
  versions, synchronization or roles.
- DPI / Chinese-input / long-description formal validation matrices on
  Windows not executed.

## 14. Market workflows and future features

Future features are *defined* here, *phased* in
[plan.md §8](plan.md) and *scheduled* in [tasks.md](tasks.md). None may be
implemented without explicit owner authorization; adding one here is the
first required step of the governance rule in
[constitution.md §11](constitution.md).

### Market-specific checklists for design requirements (F11)

**Status.** The owner approved the market selection workflow demonstrated by
the [interactive prototype](../prototype/multi-market/index.html).
F11 was tracked in [issue #26](https://github.com/BenSun08/design-requirement-checker/issues/26)
and is implemented on main with F12 through
[PR #28](https://github.com/BenSun08/design-requirement-checker/pull/28).

#### Problem statement

An engineer reviewing an Italian order needs different checks from those
used for a UK order. With one checklist, changing the rules for the Italian
review risks overwriting the UK configuration. The same engineer may also
review drive-module and master/slave domain-controller documents.

#### Solution

Use the window title `设计开发要求核查工具`, heading `设计开发要求核查`
and a single upper-right `当前市场` dropdown shared by `文档核查` and
`检查项管理`. Support the UK (`英国`) and Italy (`意大利`) through the same
document import and verification workflow. The selected market determines
the checklist. Both controller families use the same entry point.

#### User stories

1. As a reviewer, I want to import either controller family's document through
   `导入《设计开发要求》`, so that I can start without classifying the controller.
2. As a reviewer, I want to see the same current market on both tabs, so that
   I know which checklist I am editing or running.
3. As a maintainer, I want to add, edit, enable, disable or confirm deletion of
   items in the selected market, so that I can maintain its baseline independently.
4. As a maintainer, I want to see the total, enabled count and pending-save state
   after an edit, so that I can check my work before saving.
5. As a reviewer, I want to see the selected market and enabled-item count before
   import, and the codes and names under `本次核查范围` once a document is ready,
   so that I can check the run scope before selecting `开始核查`.
6. As a reviewer, I want to keep my imported document when I switch markets,
   so that I can explicitly rerun it with the new checklist.
7. As a maintainer, I want to save my current market's edits before switching,
   so that I can return to the same saved checklist later.
8. As a maintainer, I want to discard my pending edits and switch, so that
   the current market keeps its last saved configuration.
9. As a maintainer, I want to stay in the current market with my draft intact,
   so that I can finish editing. If saving fails, I need the reason and a way to retry.
10. As a reviewer, I want the results and source evidence to belong to the
    selected market and document, even when a previous run finishes late.

#### Implementation decisions

- `选择 DOCX` and `选择 DOCX 文件` open the same local file picker.
  `检查项管理` shows the current market's total count, including disabled
  items. The management page shows total and enabled counts separately.
  Apply the existing item fields and validation rules (§9) within that
  market. Identical codes in two markets can refer to independently maintained items.
- A draft belongs to the current market across tab changes. `保存基准`
  saves only that market. Verification uses the saved enabled items. Disable
  `开始核查` while edits are pending, when there is no ready document, when
  no items are enabled, or while a run is in progress. Explain pending edits
  or an empty scope where the reviewer would start the run.
- While another process holds the storage lock, market operations return
  promptly with retry feedback. The existing selection and draft remain
  available. A retry rechecks the current saved data under the same lock.
- A clean switch updates both tabs immediately. Keep the imported document.
  Clear the previous results, summary and evidence selection. On a change
  of market ID, clear the search and select 全部. Preserve both query controls
  on a cancelled or failed switch and on reload of the same market.
  Show the new scope and prompt the engineer to rerun. With no imported
  document, keep the import view and update its market and count.
- If a catalog refresh reveals that another instance retired the current
  market, keep any unsaved draft attached to its original ID in memory.
  Mark the selection as retired and block save and verification. Restoring
  the draft to its original values does not reactivate the retired market.
  Switching away requires explicit discard while the draft is dirty.
- Check the saved market snapshot at verification dispatch and before result
  publication. Catalog refresh also detects a changed snapshot. Invalidate
  the run, retain the imported document and draft, and require reloading
  the market before another run. The current market's reload button remains
  available with a single active market. Reload keeps the imported document
  and asks before discarding a draft. If an explicit reload encounters
  a busy lock, an unreadable baseline or an incompatible version, retain
  the draft, invalidate the previous run and block verification until the
  saved scope is confirmed. Lock contention prompts a reload retry without
  claiming the baseline has changed. A readable backup alone does not
  complete an explicit reload while the primary cannot be checked.
- Before saving, compare the loaded baseline with the current market
  baseline under the market transaction lock. If the saved baseline has
  changed, refuse to overwrite it and retain the draft. A conflicting
  or unconfirmed saved snapshot invalidates the displayed review even
  when Save was clicked without editing the checklist. This includes
  failure to lock or read the catalog and external market retirement.
  Retain the document and any edits. Retry a contended save or reload
  the market. Use market management to refresh membership if the market
  was removed. To resume editing
  from the latest baseline, record the draft edits and click
  `重新加载基准`.
- A readable backup remains available for review when the file pair
  cannot be confirmed. Refuse to save and retain any draft until the
  market is reloaded with a confirmed baseline.
- For a dirty switch, the dropdown continues to show the **source** market.
  The dialog names the destination in its question and the source in its
  explanation. For example, `切换到英国市场前，保存更改吗？` and
  `意大利市场的检查项有未保存的更改。`

| Choice | Observable outcome |
|---|---|
| 保存并切换 | Save the source market. On success, switch to the destination. On failure, show the reason and retain the source selection and draft for retry. |
| 放弃更改并切换 | Discard only the source draft, retain its last saved baseline and switch to the destination. |
| 留在当前市场 | Keep the source selection and all pending edits. Escape has the same effect. |

- Verify the same document under the new market using the existing DOCX
  adapter and deterministic matching rules (§§5–7). Only an explicit new
  run can produce results for that market. The local persistence boundary
  owns saving and recovery. Each market's saved items survive restart.

#### Testing decisions

Use the existing Qt main-window workflow as the primary acceptance test.
Drive the visible controls with isolated temporary baseline storage, a
synthetic DOCX and independently specified checklists. Assert the visible
market, item counts, enabled actions, results and evidence. Reload saved
data through normal startup. Use the existing storage boundary for a
controlled write failure and the existing worker controls for late completions.

| Scenario | Acceptance condition for the desktop implementation |
|---|---|
| Same document, two markets | Give the two markets different enabled items, including an overlapping code with different text. Switch and rerun. Each run shows only its own saved enabled items and expected descriptions. The document fingerprint and source bytes are preserved. |
| Manage and restart | Make an edit in Italy. Both tabs identify Italy. The draft shows updated counts and blocks a run. Save, close and reopen. Italy retains its edit and the UK baseline retains its prior contents and IDs. |
| Resolve pending edits | Exercise each dialog choice and Escape from the same initial draft. Check the selected market, the visible draft on return and both baselines after reopening against the table above. |
| Save fails during a switch | Inject a write failure. Check the error, source selection, editable draft and previously saved data. Remove the failure and retry. The source edit persists and the destination becomes current. |
| Empty scope or no document | Disable every item and save. Show zero enabled items and disable Start. Switch before importing a file. The import view identifies the new market and Start remains disabled. |
| Switch during or after verification | Release a controlled old worker after switching, including a round trip back to the original market. Its results, summary and evidence stay cleared until a fresh run completes. |

#### Out of scope

Controller selection or inference, controller-specific matching rules,
customer/order templates, market administration, baseline history and
cloud sync are outside F11. The example items and counts illustrate the UI.
Market owners supply the actual engineering requirements.

#### Further notes

The prototype demonstrates interactions with browser storage and sample
text. The desktop application must retain real DOCX ingestion, evidence,
atomic save and recovery.

**Upgrading a single-baseline installation (F11.0, approved 2026-12-02).**
When a recoverable unassigned baseline is found, show whether the primary
or backup supplied it and its item count. Offer `英国`, `意大利` and
`暂不归属`. Require an explicit destination confirmation. Deferring keeps
the original files available and allows normal market work. Keep a visible
way to resume assignment from checklist management. If the destination
already has a primary or backup, explain the conflict and keep both sets
of data. The engineer can choose another unused market or defer.

After successful assignment, identify the source, selected market and item
count, and open that market. The reviewer can dismiss the completion notice
for the current window. Refreshing the market list keeps the same notice
hidden. A later retirement of the destination remains visible. Dismissal
leaves the assignment record and recovery warnings intact.
A fresh installation shows the UK. Subsequent
launches restore the most recent successful market selection. A cancelled
switch or failed save-and-switch retains the previous selection. A valid
backup may supply the legacy checklist when its primary is missing or
damaged. Surface unreadable data and incompatible schemas explicitly.
The legacy files remain available if the engineer returns to the older app.
Changes made in one version after the upgrade stay in that version's files.

### Market administration (F12)

**Status.** Market administration is implemented on main over the F11
workspace. The [interactive prototype](../prototype/multi-market/index.html)
preserves the original browser interactions.

#### Problem statement

An engineer who starts reviewing orders for a new market needs a dedicated
checklist. Market names can change, and markets that are no longer used make
the selector harder to navigate. Maintaining the list must protect checklists
and the document under review.

#### Solution

Add `市场管理` beside the shared `当前市场` selector. The dialog lists the
markets, their check-item counts and the current market. Maintainers can add
an empty market, change a display name or confirm removal of a market and
its saved checklist.

#### User stories

1. As a maintainer, I want to open market management from either tab, so
   that I can manage markets without leaving my current work.
2. As a maintainer, I want the list to identify the current market and show
   each market's check-item count, so that I can identify the intended row.
3. As a maintainer, I want a new market to start empty, so that I can build
   its checklist from its own engineering requirements.
4. As a reviewer, I want the new market to appear in the shared selector
   after saving, so that I can choose when to switch.
5. As a maintainer, I want clear feedback for a blank or duplicate name,
   so that I can correct it before saving.
6. As a maintainer, I want to rename a market and keep its checklist and
   pending edits, so that I can correct a label without rebuilding my work.
7. As a maintainer, I want the deletion confirmation to show the market and
   saved check-item count, so that I understand what will be removed.
8. As a maintainer, I want to cancel deletion and keep my full workspace,
   so that I can reconsider the action.
9. As a maintainer, I want to resolve pending checklist edits before I can
   delete the current market, so that I can choose what to do with my draft.
10. As a reviewer, I want the app to keep at least one market, so that there
    is always a market to select.
11. As a reviewer, I want to keep the imported document when deleting the
    current market, so that I can explicitly rerun it under the replacement.
12. As a maintainer, I want to retry a failed change with my input intact,
    so that I can recover without losing work.
13. As a maintainer, I want saved changes to survive restart, so that the
    market list reflects my previous work.

#### Implementation decisions

- Keep market identity stable and independent of the display name. Use
  that identity for the selector, checklist ownership and verification.
  Show all check items, including disabled items, in the counts. For the
  current market the count reflects its draft.
- Trim leading and trailing whitespace from names. Reject empty names and
  duplicates case-insensitively. Adding a market appends it to the list with
  zero items and keeps the current selection. Renaming updates displayed
  labels and retains the selection, saved checklist, draft and run scope.
- Disable deletion of the last market and of the current market while its
  draft has pending changes. Explain how to save the draft or switch away
  using the existing discard option. The confirmation identifies the
  market, the saved item count and, for the current market, its replacement.
  Cancel and Escape return to the market list without applying the action.
- While the window retains a draft for a retired market, disable market
  deletion and explain how to discard that draft by switching markets.
- After confirmed deletion of the current market, select the first remaining
  market in selector order and apply the existing switch semantics. Keep
  the imported document and clear the previous run, results, summary and
  evidence selection. A late completion cannot restore them. Deleting a
  different market preserves the current workspace.
- Update the market list through the local persistence boundary. Apply
  the visible change after the market catalog commits. A failure before
  commit retains the selection, checklist state and dialog input for
  retry. A file cleanup failure after deletion commits leaves the market
  removed and reports cleanup pending for retry. Market management also
  shows a retry action when a completed legacy assignment's staging copy
  remains, including after its retired destination's file pair is gone.
- If adding, renaming or switching markets encounters a catalog write
  error, check the previous and intended states against the catalog
  within the same transaction. Apply the change if the intended state
  can be confirmed and synchronized. If the outcome cannot be confirmed,
  report uncertainty and retain the current view and any pending input
  or draft.
- If a legacy assignment is pending for the selected deletion target,
  explain that the assignment must be resolved first. If the assignment
  already completed, retain its historical receipt. When the assigned
  market is later deleted, show that the assignment completed and the
  destination was subsequently deleted. The original legacy files remain
  available and the app does not offer a second assignment.

#### Testing decisions

Use the existing Qt main-window workflow as the primary desktop acceptance
seam, following the review workspace and startup tests. Drive user-visible
controls with temporary storage, independently specified checklists and a
synthetic DOCX. Check state through both tabs and a normal reopen. Inject
write failures at the storage boundary and control late verification
completions using the existing worker tests' approach.

| Scenario | Observable acceptance |
|---|---|
| Add and select | Add a third market. The existing selection stays in place and the third market appears with zero items. Select it on either tab and verify that Start is disabled until there is a saved enabled item and a ready document. |
| Validate and rename | Reject blank and duplicate names, including whitespace and case variants. Rename a market with saved items and a draft. Check that its visible name updates and its saved items and draft survive. |
| Confirm and protect | Verify the deletion summary and cancellation. Check that the last market and the current market with a draft cannot be deleted. |
| Delete and switch | Delete the current market with a ready document and a prior or in-flight run. Check the replacement selection, retained document, cleared results and rejection of late completions. Delete a non-current market and verify that the current workspace stays intact. |
| Persist and retry | Reopen after adding, renaming and deleting. Inject a failed write for each operation, verify the previous durable and visible state, and retry successfully. |
| Interrupted deletion | Interrupt after retirement and after removing each of the two checklist files. Reopen with the market still absent, finish cleanup and retain the replacement selection. |
| Delete a legacy assignment target | Resolve a pending assignment before deletion. For a completed assignment, reopen after deletion and verify the historical outcome, unchanged legacy files and absence of a second assignment prompt. Recreating the name starts with an empty checklist. |

#### Out of scope

Checklist cloning or merging, market reordering, delete undo or history, and
shared market lists are outside this feature.

#### Further notes

The prototype uses browser storage. The
[F12 desktop persistence design](plan.md#f12-desktop-persistence-design)
defines the catalog, deletion commit and legacy assignment receipt. Under
F12, a deferred assignment can target any active market without a primary or
backup, subject to the existing confirmation and verified-copy rules.

<a id="planned-desktop-polish"></a>

### Desktop polish

The [review workspace](#8-review-workspace-ux), [checklist](#9-baseline-management)
and [recovery](#11-error--recovery-behavior) sections describe the implemented
[review workflow](plans/ux-performance.md#review-workflow). Rendering changes
must preserve evidence, source locations, independent comparison, coverage
and cancellation. Enhanced diff and preview remain separate V0.2 candidates.

### V0.2 candidates

Not scheduled, not committed; each needs a product decision first.

- **Report export** — Status: V0.2 candidate. Goal: export verification
  results for engineering review/archive. Constraint: must retain
  evidence/status semantics and must not imply automatic approval.
- **Enhanced textual diff** — Status: V0.2 candidate. Goal: clearer
  expected-vs-actual difference display. Constraint: must not normalize
  away numbers/units/negation; NOT_COMPARED stays honest.
- **Fuzzy candidate matching** — Status: V0.2 candidate. Goal: surface
  near-miss candidates for human review. Constraint: labelled similarity,
  never silent resolution; must not violate the deterministic contract.
- **Manual confirmation / review workflow** — Status: V0.2 candidate.
  Goal: let reviewers record decisions on UNRESOLVED items. Constraint:
  decisions are human provenance, not automatic acceptance.
- **Improved internal preview** — Status: V0.2 candidate. Goal: richer
  source-context rendering. Constraint: still a reconstructed excerpt,
  never a Word-page fidelity claim.
- **Drag-and-drop DOCX import** — Status: V0.2 candidate. Goal: drop a
  file onto the window. Constraint: same validation as file-dialog import.
- **Customer or order templates** — Status: V0.2 candidate
  (already deferred from MVP scope). Goal: per-customer or per-order
  checklists. Constraint: stable identity and invalidation semantics must
  survive the selection model.
- **Baseline version / history support** — Status: V0.2 candidate. Goal:
  inspect what changed between baseline revisions. Constraint: run
  provenance must remain explainable.

### Later / exploratory — NOT COMMITTED

Requires an explicit product decision before any planning or
implementation:

- Semantic / LLM fallback matching
- RAG over requirement corpora
- Generated corrections or suggested wording
- DOCX editing / rewriting (the current tool never modifies source files)
- Word integration / automation
- Reviewer comments and team synchronization
- Cloud / shared baselines
- Rule-version management workflows

## 15. Desktop acceptance criteria

1. A supported local DOCX can be checked offline without modifying its bytes.
2. Enabled baseline items produce reproducible results or explicit
   unresolved conditions; coverage limits are visible; totals include
   unresolved.
3. Every positive/struck-out classification has raw evidence, formatting,
   method and retrievable source location.
4. Summary/filter/search agree; missing items have no fabricated evidence.
5. Baseline edits persist locally and require rerunning; invalid input has
   actionable feedback.
6. Historical-document validation against engineer-labelled truth remains a
   deferred prerequisite before any production/pilot readiness claim.
