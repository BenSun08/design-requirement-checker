"""Render synthetic review widgets only. No desktop capture or user storage."""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QWidget

from design_requirement_checker import application, baseline_store
from design_requirement_checker.domain import CheckItem, Coverage, Document, Market
from design_requirement_checker.ui import style
from design_requirement_checker.ui.main_window import MainWindow


def _document() -> Document:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
    from fixture_factory import build_excluded_parts

    with TemporaryDirectory() as temp:
        source = build_excluded_parts(Path(temp) / "示例需求.docx")
        document = application.import_document(source)
    if not isinstance(document, Document) or len(document.warnings) != 6:
        raise ValueError("Expected six synthetic coverage warnings")
    return document


def _capture(widget: QWidget, path: Path) -> None:
    for _ in range(3):
        QApplication.processEvents()
    if not widget.isVisible() or not widget.grab().save(str(path)):
        raise RuntimeError(f"Cannot render {path.name}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New PNG directory")
    output = parser.parse_args().output
    output.mkdir(parents=True)
    app = QApplication([])
    style.apply_app_style(app)
    source = _document()
    items = (
        CheckItem(
            "door",
            "DC-01",
            "开门延时控制",
            "visible body",
            category="电气控制",
            expected_description="visible body",
        ),
        CheckItem("alarm", "DC-02", "车门关闭报警", "警报"),
    )
    catalog = baseline_store.MarketCatalog(
        active_markets=(
            baseline_store.MarketEntry(Market.UK, "英国"),
            baseline_store.MarketEntry(Market.IT, "意大利"),
        )
    )
    window = MainWindow(
        items,
        "demo",
        market=Market.UK,
        catalog=catalog,
        market_baseline=application.BaselineLoadResult(items, "demo", "primary", None),
    )
    # A top-level HWND is capped by the runner's small virtual desktop.
    # Render the same client area as a child with its own normal size limits.
    host = QWidget()
    host.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    host.resize(1440, 900)
    window.setParent(host, Qt.WindowType.Widget)
    host.show()
    window.show()
    print(f"Qt {app.platformName()} DPR={window.devicePixelRatioF()} DPI={window.logicalDpiY()}")
    for count in (0, 2, 6):
        document = replace(
            source,
            warnings=source.warnings[:count],
            coverage=Coverage.LIMITED if count else Coverage.COMPLETE,
        )
        window.set_document(document)
        results = application.verify_document(document, items).results
        if not window.complete_verification(window.start_verification(), results):
            raise RuntimeError("Verification results were not published")
        window._result_list.setCurrentIndex(window._result_list.model().index(1, 0))
        for width, height in ((1024, 600), (1440, 900)):
            window.resize(width, height)
            _capture(window, output / f"review-{width}-{count}.png")
            controls = (
                window._market_selector,
                window._market_reload,
                window._manage_markets_button,
            )
            detail = window._detail_view
            print(
                f"{window.width()}x{window.height()} warnings={count} "
                f"header={[c.height() for c in controls]} detail={detail.viewport().height()}"
            )
            if (window.width(), window.height()) != (width, height):
                raise RuntimeError("Unexpected window size")
            if len({c.height() for c in controls}) != 1:
                raise RuntimeError("Market controls are misaligned")
            if detail.viewport().height() < 5 * detail.fontMetrics().lineSpacing():
                raise RuntimeError("Insufficient space for review")
    window._coverage_notice.details_button.click()
    _capture(window.findChild(QDialog, "coverageDetails"), output / "warnings.png")
    host.close()


if __name__ == "__main__":
    main()
