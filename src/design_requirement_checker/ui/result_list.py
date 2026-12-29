"""One immutable result snapshot per run, filtered and painted on the GUI thread."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QPersistentModelIndex,
    QRect,
    QSize,
    QSortFilterProxyModel,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeyEvent, QPainter
from PySide6.QtWidgets import QListView, QStyle, QStyledItemDelegate, QStyleOptionViewItem

from design_requirement_checker.domain import CheckResult, CheckStatus, ComparisonState, Resolution
from design_requirement_checker.ui import style

type _Index = QModelIndex | QPersistentModelIndex
_ROW_ROLE = Qt.ItemDataRole.UserRole.value + 1
_WRAP = Qt.TextFlag.TextWordWrap.value | Qt.TextFlag.TextWrapAnywhere.value
_REMINDERS = {
    "partial-strike-active-description": "部分划线",
    "struck-rows-with-active-description": "含已划除条款",
    "struck-with-active-description": "含已划除条款",
    "conflicting-key-parameters": "多处有效要求不一致",
}
COMPARISON_LABELS = {
    ComparisonState.SAME: "描述一致",
    ComparisonState.DIFFERENT: "描述有差异",
    ComparisonState.NOT_COMPARED: "未比较描述",
}


def result_status(result: CheckResult) -> str:
    if result.resolution is Resolution.UNRESOLVED:
        return "待人工核查"
    if result.status is CheckStatus.CONFIGURED:
        return "已配置"
    if result.status is CheckStatus.MISSING:
        return "未配置"
    if result.status is CheckStatus.STRUCK_OUT:
        return "已划除"
    return "未知"


def _priority(result: CheckResult) -> int:
    if result.resolution is Resolution.UNRESOLVED:
        return 0
    if result.status is CheckStatus.MISSING:
        return 1
    if result.status is CheckStatus.STRUCK_OUT:
        return 2
    if result.comparison_state is ComparisonState.DIFFERENT:
        return 3
    return 4


@dataclass(frozen=True, eq=False)
class _Row:
    result: CheckResult
    search: str
    status: str
    exception: bool
    caption: str
    difference: str
    reminder: str
    label: str

    @classmethod
    def from_result(cls, result: CheckResult) -> _Row:
        item = result.check_item
        status = result_status(result)
        difference = (
            COMPARISON_LABELS[ComparisonState.DIFFERENT]
            if result.comparison_state is ComparisonState.DIFFERENT
            else ""
        )
        configured = result.status is CheckStatus.CONFIGURED
        reminder = ""
        if configured:
            reminder = " · ".join(
                label for reason, label in _REMINDERS.items() if reason in result.review_reasons
            )
        return cls(
            result,
            " ".join((item.code, item.name, item.category, item.expected_description)).lower(),
            status,
            not configured or bool(difference or result.review_reasons),
            f"{item.code} · {item.category}" if item.category else item.code,
            difference,
            reminder,
            " · ".join(filter(None, (item.code, item.name, status, difference))),
        )


class _Results(QAbstractListModel):
    rows: tuple[_Row, ...] = ()

    def replace(self, results: Sequence[CheckResult]) -> None:
        rows = tuple(_Row.from_result(r) for r in sorted(results, key=_priority))
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent: _Index = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid() or index.row() >= len(self.rows):
            return None
        row = self.rows[index.row()]
        if role == _ROW_ROLE:
            return row
        if role == Qt.ItemDataRole.UserRole:
            return row.result
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole):
            return row.label
        if role == Qt.ItemDataRole.AccessibleDescriptionRole:
            return " · ".join(filter(None, (row.result.check_item.category, row.reminder)))
        return None


class _Filter(QSortFilterProxyModel):
    def __init__(self, source: _Results) -> None:
        super().__init__(source)
        self._source = source
        self._name = "全部"
        self._query = ""
        self.setSourceModel(source)

    def apply(self, name: str, query: str) -> None:
        query = query.strip().lower()
        if (name, query) == (self._name, self._query):
            return
        self.beginFilterChange()
        self._name, self._query = name, query
        self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def filterAcceptsRow(self, source_row: int, source_parent: _Index) -> bool:
        row = self._source.rows[source_row]
        return self._query in row.search and (
            self._name in ("全部", row.status) or (self._name == "仅异常" and row.exception)
        )


@dataclass(frozen=True)
class _Line:
    text: str
    font: QFont
    color: str
    rect: QRect


class _Delegate(QStyledItemDelegate):
    """Measure and draw with identical wrap flags, even for unbroken tokens."""

    def __init__(self, view: QListView) -> None:
        super().__init__(view)
        self._view = view
        self._width = 0
        self._font = QFont()
        self._layouts: dict[_Row, tuple[QSize, list[_Line]]] = {}
        view.model().modelAboutToBeReset.connect(self._layouts.clear)

    def _layout(self, option: QStyleOptionViewItem, row: _Row) -> tuple[QSize, list[_Line]]:
        width = self._view.viewport().width()
        if (width, option.font) != (self._width, self._font):
            self._layouts.clear()
            self._width, self._font = width, QFont(option.font)
        if row in self._layouts:
            return self._layouts[row]

        status = QFont(option.font)
        status.setWeight(QFont.Weight.DemiBold)
        metrics = QFontMetrics(status)
        status_width = metrics.horizontalAdvance(row.status) + 4
        status_x = width - 16 - status_width
        text_width = max(1, status_x - 10 - 16)
        lines: list[_Line] = []
        y = 12
        for text, size, weight, color in (
            (row.caption, 11, QFont.Weight.Normal, style.MUTED),
            (row.result.check_item.name, 0, QFont.Weight.Bold, style.TEXT),
            (row.difference, 12, QFont.Weight.DemiBold, style.DIFFERENCE),
            (row.reminder, 12, QFont.Weight.Normal, style.MUTED),
        ):
            if not text:
                continue
            font = QFont(option.font)
            if size:
                font.setPixelSize(size)
            font.setWeight(weight)
            bounds = QFontMetrics(font).boundingRect(QRect(0, 0, text_width, 0), _WRAP, text)
            rect = QRect(16, y, text_width, bounds.height())
            lines.append(_Line(text, font, color, rect))
            y += rect.height() + 2
        height = max(69, y - 2 + 12 + 1, metrics.height() + 1)
        status_y = (height - metrics.height()) // 2
        status_rect = QRect(status_x, status_y, status_width, metrics.height())
        color = style.status_color(row.status)
        lines.append(_Line(row.status, status, color, status_rect))
        self._layouts[row] = QSize(width, height), lines
        return self._layouts[row]

    def sizeHint(self, option: QStyleOptionViewItem, index: _Index) -> QSize:
        return self._layout(option, index.data(_ROW_ROLE))[0]

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        _, lines = self._layout(option, index.data(_ROW_ROLE))
        selected = option.state & QStyle.StateFlag.State_Selected
        painter.save()
        try:
            painter.setClipRect(option.rect)
            painter.translate(option.rect.topLeft())
            width, height = option.rect.width(), option.rect.height()
            painter.fillRect(
                0, 0, width, height, QColor(style.SELECTED_ROW if selected else style.CARD)
            )
            if selected:
                painter.fillRect(0, 0, 3, height, QColor(style.PRIMARY))
            painter.fillRect(0, height - 1, width, 1, QColor(style.ROW_BORDER))
            for line in lines:
                painter.setFont(line.font)
                painter.setPen(QColor(line.color))
                painter.drawText(line.rect, _WRAP, line.text)
        finally:
            painter.restore()


class ResultList(QListView):
    resultSelected = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("resultList")
        self.setMinimumWidth(300)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self._source = _Results(self)
        self._proxy = _Filter(self._source)
        self.setModel(self._proxy)
        self.setItemDelegate(_Delegate(self))
        self._filtering = False
        self.selectionModel().currentChanged.connect(self._selected)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        # Native QListView activation keys vary by platform, notably on macOS.
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and event.modifiers() in (
            Qt.KeyboardModifier.NoModifier,
            Qt.KeyboardModifier.KeypadModifier,
        ):
            current = self.currentIndex()
            if current.isValid():
                self.activated.emit(current)
            event.accept()
            return
        super().keyPressEvent(event)

    def set_results(self, results: Sequence[CheckResult]) -> None:
        self._source.replace(results)

    def apply_filter(self, name: str, query: str) -> int:
        # Removing rows can temporarily select a neighbour. Publish only the
        # surviving source index or the first visible result.
        previous = self._proxy.mapToSource(self.currentIndex())
        self._filtering = True
        try:
            self._proxy.apply(name, query)
            current = self._proxy.mapFromSource(previous)
            self.setCurrentIndex(current if current.isValid() else self._proxy.index(0, 0))
        finally:
            self._filtering = False
        self._selected(self.currentIndex())
        return self._proxy.rowCount()

    def _selected(self, index: QModelIndex) -> None:
        if not self._filtering and index.isValid():
            self.resultSelected.emit(index.data(Qt.ItemDataRole.UserRole))
