"""Desktop entry point; compose the UI with baseline loading (Task 5)."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from design_requirement_checker import application
from design_requirement_checker.domain import Market
from design_requirement_checker.ui import style
from design_requirement_checker.ui.main_window import MainWindow


def main(argv: list[str] | None = None) -> int:
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv if argv is None else argv)
    if not isinstance(app, QApplication):
        raise RuntimeError("Desktop startup requires QApplication")
    app.setApplicationName("Design Requirement Checker")
    style.apply_app_style(app)

    assignment = application.recover_legacy_assignment()
    try:
        market = Market(application.selected_market())
    except (OSError, ValueError) as exc:
        market = Market.UK
        assignment = application.LegacyAssignmentResult(
            application.LegacyAssignmentStatus.ERROR, detail=str(exc)
        )
    load_result = application.load_market_baseline(market)

    if load_result.ok:
        items = load_result.items or ()
        baseline_id = load_result.baseline_id or ""
    else:
        items = ()
        baseline_id = ""

    # On success source is "primary" / "backup" / "no-baseline"; on failure
    # "load-error" / "unsupported-schema". The window records the condition
    # explicitly and shows the matching banner — no error-string parsing.
    window = MainWindow(check_items=items, baseline_id=baseline_id, market=market)
    window.apply_baseline_load(load_result.source, error=load_result.error)
    window.show_legacy_assignment(assignment)

    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
