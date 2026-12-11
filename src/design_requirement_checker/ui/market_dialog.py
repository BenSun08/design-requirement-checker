"""Qt controls for the local market catalog."""

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from design_requirement_checker import application
from design_requirement_checker.application import MarketCatalog, MarketDeletion
from design_requirement_checker.ui import style


class MarketDialog(QDialog):
    cleanup_reported = Signal(tuple)

    def __init__(
        self,
        catalog: MarketCatalog,
        cleanup_pending: bool,
        current_market: Callable[[], str],
        current_count: Callable[[], int],
        has_pending_draft: Callable[[], bool],
        apply_catalog: Callable[[MarketCatalog], None],
        parent: QWidget,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("市场管理")
        self.resize(580, 400)
        self._catalog = catalog
        self._cleanup_pending = cleanup_pending
        self._current_market = current_market
        self._current_count = current_count
        self._has_pending_draft = has_pending_draft
        self._apply_catalog = apply_catalog
        self._renaming_id: str | None = None

        layout = QVBoxLayout(self)
        self._market_table = QTableWidget(0, 3)
        self._market_table.setHorizontalHeaderLabels(("市场", "检查项", "当前市场"))
        self._market_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._market_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._market_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._market_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        self._market_table.verticalHeader().hide()
        self._market_table.currentCellChanged.connect(self._update_actions)
        layout.addWidget(self._market_table, 1)

        self._name_editor = QWidget()
        editor_layout = QHBoxLayout(self._name_editor)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        label = QLabel("市场名称")
        self._market_name_input = QLineEdit()
        label.setBuddy(self._market_name_input)
        editor_layout.addWidget(label)
        editor_layout.addWidget(self._market_name_input, 1)
        save_name = QPushButton("保存市场")
        style.mark_primary(save_name)
        editor_layout.addWidget(save_name)
        cancel_name = QPushButton("取消编辑")
        editor_layout.addWidget(cancel_name)
        save_name.clicked.connect(self._save_name)
        self._market_name_input.returnPressed.connect(self._save_name)
        cancel_name.clicked.connect(self._cancel_edit)
        self._name_editor.hide()
        layout.addWidget(self._name_editor)

        self._market_feedback = QLabel()
        self._market_feedback.setTextFormat(Qt.TextFormat.PlainText)
        self._market_feedback.setWordWrap(True)
        layout.addWidget(self._market_feedback)
        self._delete_hint = QLabel()
        self._delete_hint.setWordWrap(True)
        layout.addWidget(self._delete_hint)
        actions = QHBoxLayout()
        self._add = QPushButton("新增市场")
        self._rename = QPushButton("编辑市场")
        self._delete = QPushButton("删除市场")
        self._add.clicked.connect(lambda: self._edit_name(None))
        self._rename.clicked.connect(lambda: self._edit_name(self._selected_id()))
        self._delete.clicked.connect(self._delete_market)
        for button in (self._add, self._rename, self._delete):
            actions.addWidget(button)
        actions.addStretch()
        self._retry = QPushButton("重试清理")
        self._retry.clicked.connect(self._retry_cleanup)
        actions.addWidget(self._retry)
        close = QPushButton("关闭")
        close.clicked.connect(self.reject)
        actions.addWidget(close)
        layout.addLayout(actions)
        self._refresh_catalog(current_market())
        if cleanup_pending:
            self._market_feedback.setText("市场文件清理待重试。")

    def _selected_id(self) -> str | None:
        item = self._market_table.item(self._market_table.currentRow(), 0)
        data = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        return data if isinstance(data, str) else None

    @application.market_access_without_wait()
    def _refresh_catalog(self, selected: str | None) -> None:
        self._market_table.blockSignals(True)
        try:
            self._market_table.setRowCount(len(self._catalog.active_markets))
            select_row = 0
            for row, entry in enumerate(self._catalog.active_markets):
                current = entry.market_id == self._current_market()
                if current:
                    count = str(self._current_count())
                else:
                    try:
                        loaded = application.load_market_baseline(entry.market_id)
                    except application.MarketLockBusy:
                        count = "存储使用中"
                    else:
                        count = str(len(loaded.items or ())) if loaded.ok else "无法读取"
                name = QTableWidgetItem(entry.display_name)
                name.setData(Qt.ItemDataRole.UserRole, entry.market_id)
                self._market_table.setItem(row, 0, name)
                self._market_table.setItem(row, 1, QTableWidgetItem(count))
                self._market_table.setItem(row, 2, QTableWidgetItem("当前" if current else ""))
                if entry.market_id == selected:
                    select_row = row
            self._market_table.setCurrentCell(select_row, 0)
        finally:
            self._market_table.blockSignals(False)
        self._update_actions()

    def _update_actions(self) -> None:
        selected = self._selected_id()
        editing = not self._name_editor.isHidden()
        self._add.setEnabled(not editing)
        self._rename.setEnabled(selected is not None and not editing)
        self._market_table.setEnabled(not editing)
        hint = ""
        legacy = self._catalog.legacy_assignment
        current = self._current_market()
        if self._has_pending_draft() and all(
            entry.market_id != current for entry in self._catalog.active_markets
        ):
            hint = "请先处理已移除市场的草稿。记录需要保留的内容后，切换市场并放弃更改。"
        elif len(self._catalog.active_markets) == 1:
            hint = "至少保留一个市场。"
        elif selected == current and self._has_pending_draft():
            hint = "请先保存当前市场的检查项，或切换市场并放弃更改。"
        elif (
            legacy is not None
            and legacy.status is application.LegacyAssignmentStatus.PENDING
            and selected == legacy.destination
        ):
            hint = "请先处理该市场待完成的旧版基准归属。"
        self._delete.setEnabled(selected is not None and not hint and not editing)
        self._delete_hint.setText(hint)
        self._delete_hint.setVisible(bool(hint))
        self._retry.setVisible(self._cleanup_pending)
        self._retry.setEnabled(not editing)

    def _edit_name(self, market_id: str | None) -> None:
        self._renaming_id = market_id
        name = self._catalog.require_market(market_id).display_name if market_id is not None else ""
        self._market_name_input.setText(name)
        self._market_feedback.clear()
        self._name_editor.show()
        self._update_actions()
        self._market_name_input.setFocus()
        self._market_name_input.selectAll()

    def _cancel_edit(self) -> None:
        self._name_editor.hide()
        self._market_feedback.clear()
        self._update_actions()

    def reject(self) -> None:
        if not self._name_editor.isHidden():
            self._cancel_edit()
        else:
            super().reject()

    @application.market_access_without_wait()
    def _save_name(self) -> None:
        if self._name_editor.isHidden():
            return
        text = self._market_name_input.text()
        try:
            if self._renaming_id is None:
                updated = application.add_market(text)
                selected = updated.active_markets[-1].market_id
                message = f"已新增「{text.strip()}」。"
            else:
                selected = self._renaming_id
                updated = application.rename_market(selected, text)
                message = f"已保存市场名称「{text.strip()}」。"
        except application.MarketLockBusy:
            self._market_feedback.setText("市场存储正被使用。输入已保留，请稍后重试。")
            return
        except application.MarketCatalogCommitUnknown as exc:
            self._market_feedback.setText(
                f"无法确认市场是否已保存。输入已保留，请重新打开市场管理核对后再试。\n{exc}"
            )
            return
        except (OSError, ValueError) as exc:
            self._market_feedback.setText(f"保存市场失败：{exc}")
            return
        self._name_editor.hide()
        self._publish(updated, selected, message)

    def _publish(self, catalog: MarketCatalog, selected: str | None, message: str) -> None:
        self._catalog = catalog
        self._apply_catalog(catalog)
        self._refresh_catalog(selected)
        self._market_feedback.setText(message)

    def _confirm_deletion(self, confirmation: MarketDeletion) -> bool:
        dialog = QMessageBox(QMessageBox.Icon.Warning, "确认删除市场", "", parent=self)
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        name = confirmation.target.display_name
        count = confirmation.saved_item_count
        affected = f"已保存的 {count} 项检查项" if count is not None else "无法读取的已保存检查项"
        message = f"删除「{name}」将同时移除该市场{affected}，此操作无法撤销。"
        if confirmation.replacement is not None:
            message += f"\n删除后将切换到「{confirmation.replacement.display_name}」。"
        dialog.setText(message)
        dialog.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        dialog.setDefaultButton(QMessageBox.StandardButton.No)
        dialog.setEscapeButton(QMessageBox.StandardButton.No)
        dialog.button(QMessageBox.StandardButton.Yes).setText("确认删除")
        dialog.button(QMessageBox.StandardButton.No).setText("取消")
        return dialog.exec() == QMessageBox.StandardButton.Yes

    @application.market_access_without_wait()
    def _delete_market(self) -> None:
        market = self._selected_id()
        if market is None:
            return
        try:
            confirmation = application.prepare_market_deletion(
                market,
                has_pending_draft=self._has_pending_draft(),
                current_market_id=self._current_market(),
            )
            if not self._confirm_deletion(confirmation):
                return
            result = application.delete_market(
                confirmation,
                has_pending_draft=self._has_pending_draft(),
                current_market_id=self._current_market(),
            )
        except application.MarketLockBusy:
            self._market_feedback.setText("市场存储正被使用，请稍后重新确认删除。")
            return
        except (OSError, ValueError) as exc:
            self._market_feedback.setText(f"删除市场失败：{exc}")
            return
        message = f"已删除「{confirmation.target.display_name}」。"
        self._cleanup_pending = bool(result.cleanup_errors)
        self.cleanup_reported.emit(result.cleanup_errors)
        if result.cleanup_errors:
            message += " 文件清理待重试：" + "；".join(result.cleanup_errors)
        self._publish(result.catalog, result.catalog.selected_market, message)

    @application.market_access_without_wait()
    def _retry_cleanup(self) -> None:
        try:
            result = application.retry_market_cleanup()
        except application.MarketLockBusy:
            self._market_feedback.setText("市场存储正被使用，请稍后重试清理。")
            return
        except (OSError, ValueError) as exc:
            self._market_feedback.setText(f"清理失败：{exc}")
            return
        self._cleanup_pending = bool(result.cleanup_errors)
        self.cleanup_reported.emit(result.cleanup_errors)
        message = (
            "文件清理待重试：" + "；".join(result.cleanup_errors)
            if result.cleanup_errors
            else "已完成市场文件清理。"
        )
        self._publish(result.catalog, self._selected_id(), message)
