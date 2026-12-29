# ui/main_window.py — the desktop review coordinator

## Purpose and libraries

`MainWindow(QMainWindow)` owns widgets, state transitions, result selection,
worker lifetime and baseline publication. Qt's event loop owns widget mutations.
`QThread`, `QTimer` and `threading.Event` support background work without moving
UI policy into workers. `difflib.SequenceMatcher` highlights textual changes
for presentation; it is not a fuzzy matcher used to classify requirements.

## Important types and functions

`UiState` controls actions; `ResultSummary` represents displayed counts.
`_start_import`, `_on_run_clicked` and `_wire_worker` launch work.
`_on_import_finished` and `_on_verification_finished` reject stale outcomes.
`_on_thread_finished` retires exact thread/worker ownership. `closeEvent` defers
closure. `_save_baseline_snapshot` persists candidates; `set_check_items`
publishes a new baseline and invalidates results.

## Inputs, outputs and data flow

Inputs include user actions, immutable snapshots and worker terminal signals.
Outputs are visible state, selected evidence, source context and use-case calls.
[[src/design_requirement_checker/ui/result_list.py::ResultList.apply_filter]]
filters the completed run through a Qt proxy and restores selection by source
index. The delegate paints visible rows. Summary totals cover the entire run.
As long as the selected result stays visible in the same run, filtering
keeps its hit, expansion and scroll position. A successful market switch
clears search and filters. Ctrl+F works only in the active review tab
after verification completes.

[[src/design_requirement_checker/ui/evidence.py::EvidencePage]]
tracks the selected hit separately from the page being browsed. Locations
and expanded hits each have up to 12 entries per page. Their indices point
back to the original evidence. Selecting a hit can change the comparison
and neighbouring source blocks. [[src/design_requirement_checker/ui/detail_sections.py::DetailSections]]
uses Qt text frames to replace only the changed parts of the detail view.
`_source_context_html` escapes literal text when presenting the source.

## Important invariants and design reasons

Verification checks generation, document ID, market, saved snapshot and
cancellation before publishing. Thread →
worker ownership survives clearing the current-operation pointer. MISSING shows
no invented source context. [[src/design_requirement_checker/ui/notices.py::CoverageNotice]]
keeps the warning count and details action visible even at compact sizes.
[[src/design_requirement_checker/ui/messages.py::warning_detail]] gives a
Chinese explanation and a next step alongside the technical code.
Description differences do not become missing items. A baseline save publishes
only after persistence, then increments generation to invalidate late workers.

## Failure modes

A stale callback must clean up its own thread without clearing a newer one.
Dropping the last worker reference before thread retirement risks native crashes.
`quit` stops a thread event loop, not a synchronous parser already running.
After `finished`, the GUI polls `thread.wait(0)` via a timer until the native
thread exits. The window defers close while it still owns any thread. UI
imports store path/error types, an existing coupling described on the
dependency page.

References: [[src/design_requirement_checker/ui/main_window.py::MainWindow]],
[[src/design_requirement_checker/ui/main_window.py::_description_diff_html]], [[tests/test_ui.py]].
Next: [thread lifecycle](../03-runtime-flows/qt-threading.html).
