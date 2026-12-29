# Desktop polish and performance implementation plan

Use the [task queue](../tasks.md#active-work) for priority, dependencies and
status. The scenarios below describe the original problems and acceptance
criteria. See the [delivery record](../history/desktop-polish.md) for results,
revisions and remaining gaps.

Pick one ID per bounded change. Follow the [architecture and
invariants](../constitution.md), [workspace behavior](../spec.md#8-review-workspace-ux)
and [engineering decisions](../plan.md#4-key-technical-decisions). Update the
spec with approved behavior changes and record measured outcomes in the PR.
Paths below are relative to `src/design_requirement_checker/` unless linked.

## Evidence and measurement

Exploratory medians in milliseconds at `afa4923` on Linux, CPython 3.13.5,
PySide6 6.11.2 offscreen, python-docx 1.2.0. All inputs were synthetic.

| Timed operation | Workload | Median (ms) | Samples |
| --- | --- | ---: | ---: |
| Parse in-memory DOCX | 800 paragraphs, one run each | 300.20 | 5 |
| Parse in-memory DOCX | 3,000 paragraphs, one / five runs each | 1,155.96 / 3,884.63 | 5 each |
| Verify prebuilt blocks × items | 800 × 60 / 3,000 × 100, no aliases | 97.15 / 498.04 | 5 each |
| Verify prebuilt blocks × items | 3,000 × 100, two aliases per item | 751.98 | 5 |
| Reapply 仅异常 with every row visible | 100 / 300 results | 748.12 / 4,651.71 | 5 each |
| Toggle the second checklist item | 100 / 300 items | 237.95 / 731.24 | 6 each |
| Select the next occurrence | 500 blocks, one item, 300 hits | 214.96 | 3 |

Repeating the three verification cases in table order on a shared Linux
runner gave 143.60, 844.87 and 1,329.03 ms (five samples each) with unchanged
production code. Use fresh paired measurements to control for host variability.

A separate 100-row query took about 0.1 ms in `_filtered_results` alone.
The UI samples include synchronous updates and three rounds of Qt event
processing and deferred deletion. They approximate interaction cost and
exclude physical display latency. Parsing excludes file I/O and fixture
generation. Verification excludes parsing and rendering. These samples
establish neither Windows performance nor historical accuracy. The
[earlier S6 spike](../plan.md#4-key-technical-decisions) used a different
engine. Tail latency and memory were unmeasured.

### PERF-00

**Make the comparison reproducible.** Use the [opt-in runner](../engineering/testing.md#synthetic-benchmarks)
for separate parse, verify, filter, search, toggle and occurrence cases.
Use [generate_scale_document](../../tests/s6_probe.py) for inputs only.
Convert to production domain values with two hits per item (300 for the
occurrence case). Preserve the generated phrases and expected 2s against
actual 3s. Assign codes `DC-001` onwards, zero-based names like
`延时功能000控制`, category `电气控制`, and
optional aliases `设置第{j}项延迟{k}秒` for k = 0, 1.

- Split paragraph text at `i * len(text) // runs`, serialize before timing
  and supply bytes to `docx_adapter.read_document`. Time
  `application.verify_document` separately with a fresh unset cancellation
  event. Warm each case once. Assert input and output counts.
- Apply the app style, show a 1440 × 900 UK market window and drain events
  before timing. Clear search, repeat the all-visible filter, alternate
  toggle state and advance through distinct hits. Also alternate real
  searches between full and partial results to catch a cheap no-op.
  Use `processEvents` followed by deferred deletion three times after each
  action inside the timed section. Keep event flushing confined to the probe.
- Compare base and candidate on the same idle machine with the same runner,
  fixture bytes, dependency versions, Qt backend, fonts, scaling and window.
  Record both SHAs, hardware, OS, commands, exclusions, raw samples, median
  and nearest-rank p95 over at least 20 measured iterations per case.
  Measure peak process memory in separate fresh runs to include native Qt.
- Add fast fixture and result parity tests. Report deltas and investigate
  tail or memory regressions even if medians improve. The targets below
  apply to matched local medians. Keep wall-clock thresholds out of CI.
  Repeat UI cases on Windows before claiming target-platform gains.

## Rendering and computation

### PERF-01

**Filter without rebuilding every row.** In `ui/main_window.py` replace
`_populate_results` widget creation with a Qt list model, filter proxy and
delegate. Group once per run, cache search text and paint visible rows.
Keep verification off the GUI thread and model changes on it. Target ≤50 ms
for 100 results and ≤100 ms for 300 on both filter and search changes.

Replace private row-widget assertions in `test_ui.py` with checks for order,
counts, exception reminders, selected styling, wrapped Chinese names,
Up/Down/Enter and accessible text. Verify zero matches and restored results
without rerunning verification. Preserve the exact Windows UI Automation
name `PKG01 · Alarm · 已配置` in the [packaged smoke test](../../packaging/windows/smoke.ps1).
Check it on a Windows build and flag missing packaged validation explicitly.

### PERF-02

**Update only changed checklist rows.** In `ui/checklist_page.py` defer
hidden table construction until first use. Keep the draft snapshot and
counts current independently. Replace the full refresh in `_show_item_change`
with row updates keyed by item ID. Target ≤50 ms per toggle at 100 and 300
items. In `test_checklist_ui.py` and `test_ui.py`, delete a preceding row,
then edit and toggle its successor. Check identity, counts, scroll, selection,
failed save, switch cancellation and return to a hidden draft.

### PERF-03

**Reuse DOCX style resolution within one import.** An 800-paragraph,
five-run profile attributed roughly 70% of cumulative time to
`_resolve_strike`. Cache inherited style lookups in `docx_adapter.py`'s
`_StyleResolver`. Evaluate direct overrides per run and preserve warning
emission for each affected table. Target ≥30% less parse time for 3,000
five-run paragraphs. Check the one-run control for regression.

Compare block order, raw spans, strike including unknown, warnings,
coverage and source hashes. Exercise cycles, missing styles, overrides,
two tables sharing an unsupported style and two documents reusing a style
ID in the adapter, compatibility-strike and legacy-table tests.

### PERF-04

**Bound detail work per selection.** Index blocks by ID once per document.
Reuse grouped locations per result in `ui/main_window.py`. Render locations
in batches with a visible total and a way to reach every hit. Avoid rebuilding
unchanged detail sections. Target ≤100 ms to select another occurrence among
300. Test first, last and batch boundaries, overlapping hits, GN multi-paragraph
cells, partial strike, contradictory evidence and document replacement in
`test_ui.py`. Preserve original offsets and previous/current/next context.

### PERF-05

**Profile repeated scans before changing matching.** Measure
`matching.py` candidate collection, substring search, association and
classification separately on both alias cases. Also stress repeated GN
descriptions shared by many items. Record the evidence count separately
to distinguish scanning cost from output size. Reuse repeated expression
lookups within a verification only if profiling supports it. Keep the
3,000 × 100 no-alias median at or below its matched baseline and demonstrate
a repeatable gain on the targeted case. Retain the simpler code if gains
are inconclusive.

Compare complete ordered results including evidence IDs, offsets, reasons
and contradictions in matching, GN, omission and application tests. Exercise
cancellation before each item/block scan, association, classification and
publication. Preserve policy and deterministic ordering.

## Review workflow

### UX-01

**Keep the reviewer’s place.** Select the second of two 2s/3s occurrences,
expand hits, scroll and search for `开门` with the same item still visible.
The original `_show_detail` reset to primary evidence. In `ui/main_window.py`
retain evidence ID, expansion and scroll for the same run and visible item.
Test first-visible fallback when filtered out, empty detail at zero matches
and fresh primary selection after a rerun or replacement.

### UX-02

**Scope queries to usable results.** A UK `未配置` filter or `制动踏板`
query previously hid Italy’s only unresolved result. Reset both on successful
market change. Keep both on cancelled switching. Enable search, filters
and Ctrl+F only for the visible completed workspace, including zero matches.
Verify that typing on the checklist never edits hidden search. Cover empty,
importing, ready, verifying, cancelled and failed states, stale worker
completion and intact failure details in `test_ui.py`.

### UX-03

**Reserve space for review at minimum size.** Six warnings from
[build_excluded_parts](../../tests/fixture_factory.py) left only 28 logical
pixels of detail at 1024 × 600 (74 in a repeat probe). Collapse warning
details at compact sizes while keeping the LIMITED notice, count and
expansion control visible.
Align the market selector and adjacent controls using shared size hints.
Reproduce the Linux header test's 34/35-pixel mismatch without relaxing
its intent. Check 1024 × 600 and 1440 × 900 at 100% and 125% scale with
zero, two and six warnings. Require readable detail, reachable warnings,
aligned controls and no clipped actions. Record Windows visual checks separately.

### UX-04

**Make recovery and draft state explicit.** Map warning and failure
categories to Chinese explanations and actionable next steps in the UI.
Cover `header-content-not-checked`, invalid ZIP, access failure and unknown
codes. Keep technical details available safely. Display a persistent unsaved
marker while the draft differs from its saved snapshot. Keep it after a
failed save and clear it on successful save or restoration. Replace
`仅核查名称` with `仅核查功能是否出现` for empty expectations. Verify startup,
checklist and workspace messages without changing matching or storage.

Enhanced textual diff and document preview remain separate product decisions.
This plan does not schedule historical-corpus validation, deployment or release.
