"""Independent rich-text regions in the read-only evidence detail browser."""

from PySide6.QtGui import QTextCursor, QTextDocument, QTextFrameFormat, QTextLength
from PySide6.QtWidgets import QTextBrowser


def _end(document: QTextDocument) -> QTextCursor:
    cursor = QTextCursor(document)
    cursor.movePosition(QTextCursor.MoveOperation.End)
    return cursor


class _Section:
    """Qt moves the frame boundaries when another section changes length."""

    def __init__(self, document: QTextDocument) -> None:
        layout = QTextFrameFormat()
        layout.setWidth(QTextLength(QTextLength.Type.PercentageLength, 100))
        self.frame = _end(document).insertFrame(layout)
        self._html = ""

    def replace(self, content: str) -> None:
        if self._html == content:
            return
        cursor = self.frame.firstCursorPosition()
        cursor.setPosition(self.frame.lastPosition(), QTextCursor.MoveMode.KeepAnchor)
        cursor.insertHtml(content)
        self._html = content


class DetailSections:
    """Keep the title, review reasons and totals in place until the result changes."""

    def __init__(self, browser: QTextBrowser, title: str, reasons: str) -> None:
        browser.setHtml(title)
        self.document = browser.document()
        self.comparison = _Section(self.document)
        _end(self.document).insertHtml(reasons)
        self.locations = _Section(self.document)
        self.context = _Section(self.document)

    def update(self, comparison: str, locations: str, context: str) -> None:
        cursor = QTextCursor(self.document)
        cursor.beginEditBlock()
        try:
            self.comparison.replace(comparison)
            self.locations.replace(locations)
            self.context.replace(context)
        finally:
            cursor.endEditBlock()
