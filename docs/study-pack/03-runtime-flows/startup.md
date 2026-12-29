# Startup: open the saved market workspace

![Startup](../assets/startup.svg)

[[src/design_requirement_checker/__main__.py::main]] creates or reuses
`QApplication`, sets the stable application name used by
`QStandardPaths.AppDataLocation` and applies local styling. The store owns the
paths under the per-user application directory.

[[src/design_requirement_checker/application.py::initialize_market_catalog]]
uses the store to read or durably adopt the catalog. Fresh installations
start with the UK and Italy. Adoption carries forward a previous F11
selection and any recorded legacy-assignment intent or receipt. A damaged
published catalog opens a window with an explicit storage failure. The
application cannot substitute an older catalog for an adopted one.

Startup reconciles a pending legacy assignment and retries committed
retirement cleanup. The selected active market supplies its own checklist
and backup. `apply_baseline_load` maps normal, recovered, absent and
incompatible/corrupt inputs to explicit UI states. The window receives the
catalog and loaded market snapshot, then enters Qt's event loop.

The root-level v1 baseline pair stays available for explicit assignment.
Selecting a market grants no authority to assign it. The application keeps
the original pair for an older single-baseline installation.

References: [[src/design_requirement_checker/baseline_store.py::adopt_market_catalog]],
[[src/design_requirement_checker/application.py::recover_legacy_assignment]],
[[src/design_requirement_checker/application.py::retry_market_cleanup]],
[[src/design_requirement_checker/ui/main_window.py::MainWindow.apply_baseline_load]],
[[tests/test_startup.py]]. Next: [DOCX import](docx-import.html).
