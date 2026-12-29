"""Persistent LIMITED notice and plain-text recovery dialogs."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from design_requirement_checker.ui import style
from design_requirement_checker.ui.messages import warning_detail, warning_title


class _WarningPreview(QLabel):
    """Use the space left by the summary and button after layout."""

    def __init__(self) -> None:
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._full_text = ""

    def set_message(self, message: str) -> None:
        self._full_text = message
        self._refresh()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._refresh()

    def _refresh(self) -> None:
        self.setText(
            self.fontMetrics().elidedText(
                self._full_text, Qt.TextElideMode.ElideRight, self.width()
            )
        )


class CoverageNotice(QFrame):
    def __init__(self) -> None:
        super().__init__()
        self._warnings: tuple[str, ...] = ()
        self.setObjectName("coverageNotice")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setStyleSheet(
            f"#coverageNotice {{ background: {style.WARNING_BG};"
            f" border: 1px solid {style.WARNING_BORDER}; border-radius: 4px; }}"
            f"#coverageNotice > QLabel {{ color: {style.WARNING_TEXT}; }}"
        )
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 4, 8, 4)
        row.setSpacing(12)
        self.summary = QLabel()
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setStyleSheet("font-weight: 600;")
        row.addWidget(self.summary)
        self.preview = _WarningPreview()
        row.addWidget(self.preview, 1)
        self.details_button = QPushButton("查看详情")
        self.details_button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.details_button.setAccessibleName("查看全部检查范围警告")
        self.details_button.clicked.connect(self._open_details)
        row.addWidget(self.details_button)
        self.set_warnings(())

    def set_warnings(self, warnings: tuple[str, ...]) -> None:
        for dialog in self.findChildren(QDialog, "coverageDetails"):
            dialog.close()
        self._warnings = warnings
        self.summary.setText(f"检查范围受限 · {len(warnings)} 项警告" if warnings else "")
        self.preview.set_message("、".join(warning_title(code) for code in warnings))
        self.details_button.setEnabled(bool(warnings))
        self.setVisible(bool(warnings))

    def set_compact(self, compact: bool) -> None:
        self.preview.setVisible(not compact)

    def _open_details(self) -> None:
        if not self._warnings:
            return
        details = "\n\n".join(
            f"{i}. {warning_detail(code)}" for i, code in enumerate(self._warnings, 1)
        )
        open_details(
            self,
            "coverageDetails",
            self.summary.text(),
            "以下内容未能完整核查，请对照原文确认。",
            details,
        )


def open_details(parent: QWidget, name: str, title: str, explanation: str, text: str) -> None:
    """Keep arbitrary codes and diagnostics selectable without interpreting markup."""
    dialog = QDialog(parent)
    dialog.setObjectName(name)
    dialog.setWindowTitle(title)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dialog.resize(620, 360)
    layout = QVBoxLayout(dialog)
    message = QLabel()
    message.setTextFormat(Qt.TextFormat.PlainText)
    message.setText(explanation)
    message.setWordWrap(True)
    layout.addWidget(message)
    body = QPlainTextEdit()
    body.setReadOnly(True)
    body.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByKeyboard
        | Qt.TextInteractionFlag.TextSelectableByMouse
    )
    body.setAccessibleName(title + "详情")
    body.setPlainText(text)
    layout.addWidget(body)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.button(QDialogButtonBox.StandardButton.Close).setText("关闭")
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.open()
