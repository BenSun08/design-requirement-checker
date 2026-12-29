"""Checklist draft and its on-demand table.

The in-memory items and counts stay current while the document tab is active.
Only a successful save publishes the candidate through MainWindow.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from functools import partial

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QShowEvent
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from design_requirement_checker.domain import CheckItem
from design_requirement_checker.ui import style

_COLUMN_HEADERS = (
    "编号",
    "功能名称",
    "分类",
    "检测短语",
    "预期要求",
    "状态",
    "操作",
)

#: Column indexes tests and row actions rely on.
_STATUS_COLUMN = 5
_ACTIONS_COLUMN = 6


@dataclass(frozen=True)
class _ChecklistRow:
    cells: tuple[QTableWidgetItem, ...]
    toggle: QPushButton

    @property
    def index(self) -> int:
        # Qt keeps this position current when a preceding row is deleted.
        return self.cells[_STATUS_COLUMN].row()


class ChecklistPage(QWidget):
    """View and manage the current baseline in-memory working copy.

    ``items`` is the current snapshot supplied by MainWindow.
    ``save_handler`` receives the candidate snapshot when the reviewer
    requests a save; it must return ``True`` only after validation and
    persistence both succeeded — only then is ``saved`` emitted. Without a
    handler (stand-alone use) Save simply emits ``saved``. ``close_requested``
    mirrors the former dialog 关闭 path: it never calls the save handler, so
    the current baseline and results can never change by leaving.
    """

    saved = Signal()
    close_requested = Signal()
    draft_changed = Signal()

    def __init__(
        self,
        items: Sequence[CheckItem],
        parent: QWidget | None = None,
        save_handler: Callable[[tuple[CheckItem, ...]], bool] | None = None,
    ) -> None:
        super().__init__(parent)
        self._items: list[CheckItem] = list(items)
        self._save_handler = save_handler

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 18, 24, 18)
        outer.setSpacing(12)

        # Prototype .management-title — heading + subtitle on the left,
        # the primary 新增检查项 action on the right.
        title_row = QHBoxLayout()
        title_column = QVBoxLayout()
        title_column.setSpacing(2)
        self._title = QLabel("检查项管理")
        self._title.setTextFormat(Qt.TextFormat.PlainText)
        title_font = self._title.font()
        title_font.setBold(True)
        title_font.setPointSizeF(style.FONT_TITLE_PT)
        self._title.setFont(title_font)
        subtitle = QLabel("维护核查基准。保存后持久化到本地基准文件。")
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet(f"color: {style.MUTED}; font-size: {style.FONT_SECONDARY_PT}pt;")
        title_column.addWidget(self._title)
        title_column.addWidget(subtitle)
        title_row.addLayout(title_column, 1)
        self._add_button = QPushButton("新增检查项")
        style.mark_primary(self._add_button)
        self._add_button.clicked.connect(self._on_add)
        title_row.addWidget(self._add_button)
        outer.addLayout(title_row)

        # Prototype .management-note — both sentences are production-true:
        # a baseline change invalidates results; disabled items are excluded
        # from verification.
        notice = QLabel("基准变更后需重新核查。禁用的检查项不计入核查结果。")
        notice.setWordWrap(True)
        notice.setStyleSheet(
            f"background-color: {style.INFO_BG};"
            f"border: 1px solid {style.INFO_BORDER};"
            f"color: {style.TEXT}; padding: 10px 14px;"
        )
        outer.addWidget(notice)

        self._table: QTableWidget | None = None
        self._rows: dict[str, _ChecklistRow] = {}
        self._table_slot = QVBoxLayout()
        outer.addLayout(self._table_slot, 1)

        self._feedback_label = QLabel()
        self._feedback_label.setTextFormat(Qt.TextFormat.PlainText)
        self._feedback_label.setWordWrap(True)
        self._feedback_label.setStyleSheet(f"color: {style.PRIMARY_DARK};")
        self._feedback_label.hide()
        outer.addWidget(self._feedback_label)

        # Footer — production-only: the prototype has no persistence, so it
        # has no save action. 保存基准 runs the handler (validate → persist →
        # publish); 返回文档核查 never saves.
        footer = QHBoxLayout()
        self._count_label = QLabel(f"共 {len(self._items)} 项")
        footer.addWidget(self._count_label)
        self._enabled_label = QLabel()
        self._enabled_label.hide()
        self._market_name: str | None = None
        footer.addWidget(self._enabled_label)
        self._unsaved_label = QLabel("未保存")
        self._unsaved_label.setStyleSheet(f"color: {style.WARNING_TEXT}; font-weight: 600;")
        self._unsaved_label.hide()
        footer.addWidget(self._unsaved_label)
        footer.addStretch()
        self._legacy_resume = QPushButton("归属旧版基准")
        self._legacy_resume.hide()
        footer.addWidget(self._legacy_resume)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Close
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("保存基准")
        style.mark_primary(buttons.button(QDialogButtonBox.StandardButton.Save))
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("返回文档核查")
        buttons.accepted.connect(self._on_save_requested)
        buttons.rejected.connect(self._on_close_requested)
        footer.addWidget(buttons)
        outer.addLayout(footer)

    def showEvent(self, event: QShowEvent) -> None:
        self.ensure_table()
        super().showEvent(event)

    def ensure_table(self) -> QTableWidget:
        """Render the current snapshot only when first needed or replaced."""
        if self._table is None:
            self._table = self._build_table()
            self._table_slot.addWidget(self._table)
            # A child added during showEvent otherwise starts at Qt's default
            # size. Lay it out before calculating the first wrapped row heights.
            self._table.show()
            self._table_slot.activate()
        table = self._table
        if not table.rowCount() and self._items:
            table.setRowCount(len(self._items))
            for row, item in enumerate(self._items):
                self._insert_cells(table, row, item)
            self._row_height_timer.start(0)
        # An activated tab may already have rows when its header first stretches.
        if self.isVisible() and self._row_height_timer.isActive():
            self._row_height_timer.stop()
            table.resizeRowsToContents()
        return table

    def _build_table(self) -> QTableWidget:
        table = QTableWidget(0, len(_COLUMN_HEADERS))
        table.setStyleSheet(
            f"QPushButton {{ padding: 4px 8px; font-size: {style.FONT_SECONDARY_PT}pt; }}"
        )
        table.setHorizontalHeaderLabels(_COLUMN_HEADERS)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setMinimumSectionSize(60)
        table.setWordWrap(True)
        table.setTextElideMode(Qt.TextElideMode.ElideNone)
        table.setShowGrid(False)
        hdr = table.horizontalHeader()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        # Include the table cell's padding around the three button widgets.
        # ResizeToContents only counts the widget hint, then Qt subtracts
        # that padding and clips the labels inside the resulting cell.
        table.setColumnWidth(6, 204)
        for column, width in ((0, 90), (1, 150), (2, 90), (3, 140), (5, 64)):
            table.setColumnWidth(column, width)
        self._row_height_timer = QTimer(self)
        self._row_height_timer.setSingleShot(True)
        self._row_height_timer.timeout.connect(table.resizeRowsToContents)
        hdr.sectionResized.connect(lambda *_args: self._row_height_timer.start(0))
        table.doubleClicked.connect(lambda _index: self._on_edit_selected())
        return table

    def load_items(self, items: Sequence[CheckItem]) -> None:
        """Saving returns the same immutable items. A fresh load can reuse their IDs."""
        if len(items) != len(self._items) or any(
            old is not new for old, new in zip(self._items, items, strict=True)
        ):
            self._items = list(items)
            self._update_counts()
            if self._table is not None:
                self._rows.clear()
                self._table.setRowCount(0)
                if not self.isHidden():
                    self.ensure_table()
        self._feedback_label.clear()
        self._feedback_label.hide()

    def _on_save_requested(self) -> None:
        """Handle 保存基准 without discarding the candidate on failure.

        ``saved`` is emitted only when the handler reports a fully successful
        validate+persist cycle. On failure the handler has already shown the
        reason; the candidate rows remain visible and editable. Without a
        handler the page emits ``saved`` directly (stand-alone usage).
        """
        if self._save_handler is None:
            self.saved.emit()
            return
        if self._save_handler(self.current_items()):
            self.show_saved()
            self.saved.emit()
        else:
            self._show_feedback("基准未保存。当前修改已保留。")

    def _on_close_requested(self) -> None:
        """返回/关闭 without saving — the handler is never touched."""
        self.close_requested.emit()

    def _insert_cells(self, table: QTableWidget, index: int, item: CheckItem) -> None:
        cells = tuple(QTableWidgetItem() for _ in range(_ACTIONS_COLUMN))
        for column, cell in enumerate(cells):
            cell.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            table.setItem(index, column, cell)
        cells[_STATUS_COLUMN].setData(Qt.ItemDataRole.UserRole, item.item_id)
        actions = QWidget(table.viewport())
        row = _ChecklistRow(cells, QPushButton(actions))
        self._rows[item.item_id] = row

        layout = QHBoxLayout(actions)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(4)
        for button, callback in (
            (QPushButton("编辑", actions), self._on_edit_selected),
            (row.toggle, self._on_toggle_enabled),
            (QPushButton("删除", actions), self._on_delete_selected),
        ):
            button.clicked.connect(partial(self._act_on_item, item.item_id, row, callback))
            layout.addWidget(button)
        table.setCellWidget(index, _ACTIONS_COLUMN, actions)
        self._update_row(item)

    def _act_on_item(self, item_id: str, row: _ChecklistRow, action: Callable[[], None]) -> None:
        # Retired buttons can still emit until Qt processes deferred deletions.
        # A replacement baseline can reuse the ID. Only the live row may act.
        if self._rows.get(item_id) is not row:
            return
        table = self.ensure_table()
        top = table.verticalScrollBar().value()
        left = table.horizontalScrollBar().value()
        table.selectRow(row.index)
        action()
        table.verticalScrollBar().setValue(top)
        table.horizontalScrollBar().setValue(left)

    def _update_row(self, item: CheckItem) -> None:
        row = self._rows[item.item_id]
        values = (
            item.code,
            item.name,
            item.category or "未分类",
            item.detection_phrase,
            item.expected_description or "未设置 · 仅核查功能是否出现",
            "启用" if item.enabled else "禁用",
        )
        foreground = QBrush() if item.enabled else QBrush(QColor(style.MUTED))
        background = QBrush() if item.enabled else QBrush(QColor(style.PANEL_HEADING))
        for cell, text in zip(row.cells, values, strict=True):
            if cell.text() != text:
                cell.setText(text)
                cell.setToolTip(text)
            cell.setForeground(foreground)
            cell.setBackground(background)
        row.toggle.setText("禁用" if item.enabled else "启用")

    def _update_counts(self) -> None:
        self._count_label.setText(f"共 {len(self._items)} 项")
        self._update_enabled_count()

    def set_market_name(self, name: str) -> None:
        self._market_name = name
        self._title.setText(f"{name}市场检查项")
        self._update_enabled_count()

    def _update_enabled_count(self) -> None:
        if self._market_name is not None:
            self._enabled_label.setText(f"已启用 {sum(item.enabled for item in self._items)} 项")
            self._enabled_label.show()

    def _show_feedback(self, message: str) -> None:
        self._feedback_label.setText(message)
        self._feedback_label.show()

    def set_pending_changes(self, pending: bool) -> None:
        self._unsaved_label.setVisible(pending)

    def show_saved(self) -> None:
        self._show_feedback("基准已保存到本地。")

    def show_restored_draft(self) -> None:
        self._show_feedback("已恢复为当前基准，无待保存更改。")

    def _show_item_change(self, action: str, item: CheckItem) -> None:
        self._update_counts()
        self._show_feedback(f"已{action}检查项 “{item.code}”。尚未保存到本地，请点击「保存基准」。")
        self.draft_changed.emit()

    def current_items(self) -> tuple[CheckItem, ...]:
        """Return the current working snapshot (immutable tuple)."""
        return tuple(self._items)

    # ------------------------------------------------------------------
    # Add / edit
    # ------------------------------------------------------------------

    def _item_at_row(self, row: int) -> CheckItem | None:
        if 0 <= row < len(self._items):
            return self._items[row]
        return None

    def _selected_row(self) -> int:
        return self._table.currentRow() if self._table is not None else -1

    def _on_add(self) -> None:
        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

        dialog = ItemEditorDialog(existing=None, parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        candidate = dialog.candidate()
        if candidate is None:
            return
        table = self.ensure_table()
        row = len(self._items)
        self._items.append(candidate)
        table.insertRow(row)
        self._insert_cells(table, row, candidate)
        table.resizeRowToContents(row)
        self._show_item_change("新增", candidate)

    def _on_edit_selected(self) -> None:
        row = self._selected_row()
        existing = self._item_at_row(row)
        if existing is None:
            return
        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

        dialog = ItemEditorDialog(existing=existing, parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        candidate = dialog.candidate()
        if candidate is None:
            return
        if self._item_at_row(row) is not existing:
            return
        self._items[row] = candidate
        table = self.ensure_table()
        self._update_row(candidate)
        table.resizeRowToContents(row)
        self._show_item_change("更新", candidate)

    def _on_toggle_enabled(self) -> None:
        row = self._selected_row()
        existing = self._item_at_row(row)
        if existing is None:
            return
        updated = replace(existing, enabled=not existing.enabled)
        self._items[row] = updated
        self._update_row(updated)
        self._show_item_change("禁用" if existing.enabled else "启用", updated)

    def _on_delete_selected(self) -> None:
        row = self._selected_row()
        existing = self._item_at_row(row)
        if existing is None:
            return
        reply = QMessageBox.question(
            self,
            "确认删除",
            f"确定删除检查项 “{existing.code} · {existing.name}” 吗？\n"
            "点击「保存基准」后，删除才会写入本地文件。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        if self._item_at_row(row) is not existing:
            return
        table = self.ensure_table()
        del self._items[row]
        del self._rows[existing.item_id]
        table.removeRow(row)
        if self._items:
            table.selectRow(min(row, len(self._items) - 1))
        self._show_item_change("删除", existing)
