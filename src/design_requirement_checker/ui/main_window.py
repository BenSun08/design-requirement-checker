"""Minimal desktop workspace: import and inspect a real DOCX document.

This slice (Task 2) shows filename, coverage warnings and document blocks
with effective-strike formatting. Parsing stays outside widgets: the window
only calls the application-layer import use case and renders the returned
domain values. Verification, checklist management and background execution
remain unimplemented and stay disabled.

Task 4 adds an explicit UI lifecycle (UiState), an operation-generation token
that prevents stale background outcomes from becoming current, and injected
in-memory CheckItems. Background import/verification workers arrive in later
Task 4 subtasks; the state transitions here are the foundation they build on.
"""

from __future__ import annotations

import difflib
import html
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QSignalBlocker, QSize, Qt, QThread, QTimer, QUrl
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QKeySequence,
    QPainter,
    QPaintEvent,
    QPalette,
    QPen,
    QResizeEvent,
    QShortcut,
)
from PySide6.QtWidgets import (
    QBoxLayout,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QStyledItemDelegate,
    QTabBar,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from design_requirement_checker import application
from design_requirement_checker.application import (
    BaselineLoadResult,
    LegacyAssignmentResult,
    LegacyAssignmentStatus,
    LegacyInspection,
    MarketCatalog,
    VerificationOutcome,
    VerificationState,
)
from design_requirement_checker.domain import (
    RULE_REVISION,
    CheckItem,
    CheckResult,
    CheckStatus,
    ComparisonState,
    Coverage,
    Document,
    DocumentBlock,
    DocumentLocation,
    Market,
    MatchEvidence,
    MatchType,
    Resolution,
    StrikeCoverage,
    TextRun,
)
from design_requirement_checker.ui import style
from design_requirement_checker.ui.checklist_page import ChecklistPage
from design_requirement_checker.ui.market_dialog import MarketDialog
from design_requirement_checker.ui.workers import ImportWorker, VerificationWorker

if TYPE_CHECKING:
    from design_requirement_checker.application import ImportFailure

_LEGEND = "图例：<s>删除线</s>＝已划线文本；〔…〕＝删除线状态未知；其余为未划线原文。"
_MARKET_LABELS: dict[str, str] = {Market.UK: "英国", Market.IT: "意大利"}


@dataclass(frozen=True)
class _VerificationScope:
    generation: int
    market: str | None
    document_id: str
    enabled_items: tuple[CheckItem, ...]
    saved_baseline: BaselineLoadResult | None
    rule_revision: str


_COMPARISON_LABELS = {
    ComparisonState.SAME: "描述一致",
    ComparisonState.DIFFERENT: "描述有差异",
    ComparisonState.NOT_COMPARED: "未比较描述",
}

_MATCH_TYPE_LABELS = {
    MatchType.EXACT: "精确匹配",
    MatchType.NORMALIZED: "规范化匹配",
    MatchType.ALIAS: "别名匹配",
    MatchType.FUNCTION_NAME: "功能名称匹配",
    MatchType.EXPECTED_DESCRIPTION: "预期要求匹配",
    MatchType.TABLE_DESCRIPTION: "功能描述表格关联",
}

# UI-only mapping of review reason and reminder tokens to Chinese text.
_REASON_LABELS: dict[str, str] = {
    "partial-strike": "部分划线",
    "partial-strike-active-description": "部分划线，已按有效描述核查",
    "unknown-strike-formatting": "划线格式未知",
    "active-and-struck-coexist": "生效与划线共存",
    "struck-rows-with-active-description": "同一功能表含已划除条款，已按有效描述核查",
    "struck-with-active-description": "存在完整有效匹配，另有已划除记录",
    "conflicting-key-parameters": "多处有效要求的关键参数不一致，请核对各处取值",
    "ambiguous-function-identity": "功能身份歧义",
    "expected-description-only": "仅命中预期要求，需确认功能归属",
    "uncertain-function-table": "无法可靠确定功能描述表格或描述范围",
    "leading-prohibition": "句首或分句首的禁止直接修饰功能标识，请核对原文",
    "inactive-function-table-heading": "功能标题已划除或格式未知，且缺少独立的有效功能标识",
}

# UI-only mapping for comparison_reason tokens. Domain tokens are left
# unchanged; this only affects what the reviewer reads.
_COMPARISON_REASON_LABELS: dict[str, str] = {
    "expected-description-empty": "未设置期望描述",
    "nothing-to-compare": "没有可比较的实际需求",
    "evidence-struck": "匹配证据已被划除",
    "result-unresolved": "核查结果存在不确定项",
    "requirement-span-association-uncertain": "无法可靠确定需求描述范围",
    "no-associated-requirement-content": "未找到与检测短语关联的需求内容",
    "mixed-comparison-occurrences": "多处证据的描述比较结果不一致",
}


@dataclass(frozen=True)
class ResultSummary:
    """Counts derived from domain states; 描述有差异 is orthogonal to total."""

    total: int
    configured: int
    missing: int
    struck_out: int
    unresolved: int
    different: int


def _result_group(result: CheckResult) -> int:
    """Stable sort key for result ordering (lower sorts first).

    1. UNRESOLVED → 2. MISSING → 3. STRUCK_OUT → 4. CONFIGURED+DIFFERENT
    → 5. remaining CONFIGURED.
    """
    if result.resolution is Resolution.UNRESOLVED:
        return 0
    if result.status is CheckStatus.MISSING:
        return 1
    if result.status is CheckStatus.STRUCK_OUT:
        return 2
    if (
        result.status is CheckStatus.CONFIGURED
        and result.comparison_state is ComparisonState.DIFFERENT
    ):
        return 3
    return 4


class UiState(Enum):
    """UI lifecycle states driving action availability."""

    EMPTY = "empty"
    IMPORTING = "importing"
    READY = "ready"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


def _cell_path_text(location: DocumentLocation) -> str:
    """One-based table-cell path of a location, without the paragraph index."""
    cells = [*location.ancestor_path]
    if location.cell is not None:
        cells.append(location.cell)
    return " › ".join(
        f"表{c.table_index + 1} · 行{c.row_index + 1} · 单元格{c.column_index + 1}" for c in cells
    )


def format_location(location: DocumentLocation) -> str:
    """Human-readable one-based location; domain coordinates are zero-based."""
    if location.part == "body":
        return f"正文 · 段{location.paragraph_index + 1}"
    return f"{_cell_path_text(location)} · 段{location.paragraph_index + 1}"


def _evidence_location_groups(evidence: tuple[MatchEvidence, ...]) -> list[list[int]]:
    """Group overlapping source spans and hits within a linked description cell."""
    cell_anchors: dict[str, int] = {}
    for index, entry in enumerate(evidence):
        if entry.match_type is MatchType.TABLE_DESCRIPTION:
            cell_anchors[entry.block_id] = index
            for paragraph in entry.additional_cell_paragraphs:
                cell_anchors[paragraph.block_id] = index
    groups: dict[int, list[int]] = {}
    previous_block = ""
    group_start = 0
    group_end = 0
    for index, entry in enumerate(evidence):
        anchor = cell_anchors.get(entry.block_id)
        if anchor is None:
            start, end = entry.requirement_span
            if entry.block_id != previous_block or start >= group_end:
                previous_block, group_start, group_end = entry.block_id, index, end
            else:
                group_end = max(group_end, end)
            anchor = group_start
        groups.setdefault(anchor, []).append(index)
    return list(groups.values())


def _occurrence_comparison(entry: MatchEvidence) -> str:
    if entry.comparison_state is ComparisonState.SAME:
        return "完整匹配"
    if entry.comparison_state is ComparisonState.DIFFERENT:
        return "描述有差异"
    if entry.comparison_blocker == "no-associated-requirement-content":
        return "描述不足"
    return "未比较描述"


_OCCURRENCE_STRIKE_LABELS = {
    StrikeCoverage.NONE: "有效",
    StrikeCoverage.FULL: "已划除",
    StrikeCoverage.PARTIAL: "部分划线",
    StrikeCoverage.UNKNOWN: "划线格式未知",
}


def _format_run_html(run: TextRun) -> str:
    text = html.escape(run.text)
    if not text:
        return ""
    if run.effective_strike is True:
        return f"<s>{text}</s>"
    if run.effective_strike is None:
        return f"〔{text}〕"
    return text


def _highlight_html(escaped_html: str) -> str:
    """Qt rich text supports span backgrounds but ignores HTML5 mark elements."""
    return (
        f'<span style="background-color: {style.TEXT_HIGHLIGHT}; color: {style.TEXT}">'
        f"{escaped_html}</span>"
    )


def _format_block_with_highlight(
    block: DocumentBlock,
    highlight_span: tuple[int, int] | None,
    *,
    source_span: tuple[int, int] | None = None,
) -> str:
    """Render all or part of a block, keeping offsets in the original paragraph."""
    start, end = source_span or (0, len(block.text))
    chars: list[tuple[str, bool | None]] = []
    for run in block.runs:
        for ch in block.text[max(start, run.start_offset) : min(end, run.end_offset)]:
            chars.append((ch, run.effective_strike))
    segments: list[tuple[str, bool | None, bool] | None] = []
    gaps = set(block.text_gaps)
    cur_text = ""
    cur_strike: bool | None = False
    cur_hl = False
    for i, (ch, strike) in enumerate(chars, start):
        hl = bool(highlight_span and highlight_span[0] <= i < highlight_span[1])
        if cur_text and (strike != cur_strike or hl != cur_hl or i in gaps):
            segments.append((cur_text, cur_strike, cur_hl))
            cur_text = ""
        if i in gaps:
            segments.append(None)
        cur_text += ch
        cur_strike = strike
        cur_hl = hl
    if cur_text:
        segments.append((cur_text, cur_strike, cur_hl))
    if end in gaps:
        segments.append(None)
    rendered = ""
    for segment in segments:
        if segment is None:
            rendered += "〔有内容未检查〕"
            continue
        text, strike, hl = segment
        piece = html.escape(text)
        if strike is True:
            piece = f"<s>{piece}</s>"
        elif strike is None:
            piece = f"〔{piece}〕"
        if hl:
            piece = _highlight_html(piece)
        rendered += piece
    return rendered or "（空段落）"


def _multiline_html(text: str) -> str:
    return html.escape(text).replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br>")


def _description_diff_html(expected: str, actual: str) -> str:
    """Presentation-only character-level diff of expected vs actual description.

    Explanation aid for ``ComparisonState.DIFFERENT`` results. It never
    changes comparison semantics — matching already decided DIFFERENT; this
    only shows where the two texts differ. Common text stays plain, text only
    in the expected description is struck through, text only in the actual
    description is highlighted. Uses stdlib ``difflib`` over raw characters
    (Chinese text has no spaces to split on) without any extra normalization
    beyond what matching itself applied.
    """
    matcher = difflib.SequenceMatcher(a=expected, b=actual, autojunk=False)
    pieces: list[str] = []
    for tag, a_start, a_end, b_start, b_end in matcher.get_opcodes():
        if tag == "equal":
            pieces.append(_multiline_html(expected[a_start:a_end]))
            continue
        if tag in ("delete", "replace"):
            pieces.append(
                f'<span style="color: {style.DIFF_DELETE}; text-decoration: line-through">'
                f"{_multiline_html(expected[a_start:a_end])}</span>"
            )
        if tag in ("insert", "replace"):
            pieces.append(_highlight_html(_multiline_html(actual[b_start:b_end])))
    return "".join(pieces)


def _format_preview_block(block: DocumentBlock) -> str:
    if block.text_gaps:
        return _format_block_with_highlight(block, None)
    return "".join(_format_run_html(run) for run in block.runs) or "（空段落）"


def format_blocks_html(document: Document) -> str:
    """Render document blocks as Qt rich text with strike formatting.

    Consecutive table-cell paragraphs of the same cell are grouped under one
    cell header, and table-cell text is rendered on a tinted background so
    table content is clearly distinguishable from body paragraphs. Every
    paragraph keeps its own line, its own 段 index and its own runs — text is
    never merged across paragraph or cell boundaries (constitution §6). Run
    paragraphs use ``white-space: pre-wrap`` so multiple spaces and tabs from
    the raw block text stay visible (Qt's rich-text engine collapses them in
    plain ``<p>`` elements). The underlying domain text is unchanged.
    """
    if not document.blocks:
        return "<p>文档为空：未发现正文段落或表格内容。</p>"
    parts = [f"<p>{_LEGEND}</p>"]
    blocks = document.blocks
    index = 0
    while index < len(blocks):
        block = blocks[index]
        if block.location.cell is None:
            runs_html = _format_preview_block(block)
            parts.append(f"<p><b>{html.escape(format_location(block.location))}</b></p>")
            parts.append(f'<p style="white-space: pre-wrap">{runs_html}</p>')
            index += 1
            continue
        # Group consecutive paragraphs of the same table cell (same cell and
        # ancestor path); non-adjacent blocks of one cell are never merged.
        cell_key = (block.location.ancestor_path, block.location.cell)
        group_end = index
        while group_end < len(blocks):
            location = blocks[group_end].location
            if location.cell is None or (location.ancestor_path, location.cell) != cell_key:
                break
            group_end += 1
        parts.append(f"<p><b>{html.escape(_cell_path_text(block.location))}</b></p>")
        for cell_block in blocks[index:group_end]:
            runs_html = _format_preview_block(cell_block)
            parts.append(
                f'<p style="white-space: pre-wrap; background-color: {style.TABLE_CELL_TINT}">'
                f"<b>段{cell_block.location.paragraph_index + 1}：</b>{runs_html}</p>"
            )
        index = group_end
    return "".join(parts)


#: Explicit UI baseline lifecycle states. These are UI semantics, not
#: persistence provenance tokens.
_BASELINE_LOAD_STATES = (
    "normal",
    "no-baseline",
    "backup",
    "load-error",
    "unsupported-schema",
)

#: Map application-layer ``BaselineLoadResult.source`` tokens onto UI states.
#: Persistence provenance ("primary" / "backup" / "no-baseline" from
#: BaselineLoadSource) plus the application failure tokens ("load-error" /
#: "unsupported-schema") are translated here, at the composition boundary,
#: so the UI never parses strings and "primary" — the ordinary successful
#: case — becomes UI state "normal" instead of being rejected.
_BASELINE_SOURCE_TO_UI_STATE = {
    "primary": "normal",
    "no-baseline": "no-baseline",
    "backup": "backup",
    "load-error": "load-error",
    "unsupported-schema": "unsupported-schema",
}


class _MarketSelector(QComboBox):
    """Keep the native combo interaction and draw a scalable chevron on its flat button."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("marketSelector")
        self.setAccessibleName("当前市场")
        self.setMinimumWidth(152)
        self.setMaximumWidth(240)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.setItemDelegate(QStyledItemDelegate(self))

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        x, y = self.width() - 17, self.height() // 2
        pen = QPen(QColor(style.PRIMARY_DARK if self.isEnabled() else style.MUTED))
        pen.setWidthF(1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(pen)
            painter.drawLine(x - 4, y - 2, x, y + 2)
            painter.drawLine(x, y + 2, x + 4, y - 2)


class MainWindow(QMainWindow):
    def __init__(
        self,
        check_items: Sequence[CheckItem] = (),
        baseline_id: str = "",
        baseline_load_state: str | None = None,
        *,
        market: str | None = None,
        catalog: MarketCatalog | None = None,
        market_baseline: BaselineLoadResult | None = None,
    ) -> None:
        super().__init__()
        self.setWindowTitle("设计开发要求核查工具")
        self.resize(1440, 900)
        self.setMinimumSize(1024, 600)

        self._check_items: tuple[CheckItem, ...] = tuple(check_items)
        self._baseline_id: str = baseline_id
        self._market_baseline = market_baseline
        self._market_reload_required = False
        self._market = market
        self._showing_market_switch = False
        self._market_names: dict[str, str] = (
            {entry.market_id: entry.display_name for entry in catalog.active_markets}
            if catalog is not None
            else dict(_MARKET_LABELS)
        )
        self._retired_draft = False
        self._catalog_enabled = catalog is not None
        self._market_unavailable = False
        self._legacy_available = False
        #: Startup baseline UI lifecycle state — never inferred from banner
        #: text or item counts. Valid values: normal / no-baseline / backup /
        #: load-error / unsupported-schema. Persistence provenance tokens
        #: (e.g. "primary") are mapped to UI states by apply_baseline_load(),
        #: not stored here directly.
        if baseline_load_state is None:
            baseline_load_state = "normal" if check_items else "no-baseline"
        if baseline_load_state not in _BASELINE_LOAD_STATES:
            raise ValueError(f"unknown baseline_load_state: {baseline_load_state!r}")
        self._baseline_load_state: str = baseline_load_state
        self._document: Document | None = None
        self._results: tuple[CheckResult, ...] = ()
        self._state: UiState = UiState.EMPTY
        #: Monotonic operation generation; workers complete only when their
        #: generation still matches, so stale outcomes never become current.
        self._op_generation: int = 0
        self._verification_scope: _VerificationScope | None = None

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())
        root.addWidget(self._build_nav())
        self._dismissed_legacy_message = ""
        root.addWidget(self._build_legacy_banner())

        # --- pages: workspace (文档核查) and management (检查项管理) ---
        self._pages = QStackedWidget()
        self._pages.addWidget(self._build_workspace_page())
        self._management_page = ChecklistPage(
            self._check_items, save_handler=self._save_baseline_snapshot
        )
        # Leaving the management section never saves; a fully persisted save
        # is announced via `saved` (publishing already happened in the
        # handler, which ran validation + persistence before returning).
        self._management_page.close_requested.connect(self._on_management_close)
        self._management_page.saved.connect(self._on_management_saved)
        self._management_page.draft_changed.connect(self._on_draft_changed)
        self._legacy_resume = self._management_page._legacy_resume
        self._legacy_resume.clicked.connect(self._on_legacy_resume)
        if market is not None:
            self._management_page.set_market_name(self._market_names[market])
        self._pages.addWidget(self._management_page)
        #: Identity of the baseline snapshot the management page last loaded.
        #: A different object (set_check_items installs a new tuple) means
        #: the page's working copy must be re-synced on next activation;
        #: identical object means unsaved candidates survive tab switches.
        self._management_source: tuple[CheckItem, ...] | None = self._check_items
        root.addWidget(self._pages, 1)
        self._nav_tabs.currentChanged.connect(self._on_nav_changed)

        self.setCentralWidget(central)
        self._search_shortcut = QShortcut(QKeySequence("Ctrl+F"), self)
        self._search_shortcut.activated.connect(self._search_input.setFocus)
        # Prototype footer — the persistent review disclaimer lives in the
        # status bar as a permanent (never obscured) note; transient
        # operation feedback keeps using status-bar messages on the left.
        # 本地运行 · 不上传文件 is stated in the nav row beside the tabs.
        footer_note = QLabel("工程师负责最终判断 · 已配置 ≠ 描述符合要求")
        self.statusBar().addPermanentWidget(footer_note)
        if self._check_items:
            self.statusBar().showMessage(f"已加载 {len(self._check_items)} 项检查基准")
        else:
            self.statusBar().showMessage("尚未加载检查基准 — 点击检查项管理以配置")
        self._thread: QThread | None = None
        self._worker: ImportWorker | VerificationWorker | None = None
        self._active_threads: list[QThread] = []
        #: Retain every worker until its thread has fully terminated, even
        #: after the current-operation pointer is cleared.
        self._worker_for_thread: dict[QThread, ImportWorker | VerificationWorker] = {}
        #: Thread owned by each operation generation, so a stale completion can
        #: still quit exactly its own thread without touching current refs.
        self._thread_for_generation: dict[int, QThread] = {}
        self._cancel_event: threading.Event | None = None
        self._close_requested = False
        self._closing_draft_prompt = False
        self._detail_result: CheckResult | None = None
        self._evidence_index: int = 0
        self._show_evidence_hits = False
        self._update_actions()

    # --- shell: header, navigation, pages (prototype parity) ----------------

    def _build_header(self) -> QWidget:
        """Shared workspace title and market controls."""
        header = QWidget()
        header.setObjectName("appHeader")
        header.setMinimumHeight(76)
        header.setStyleSheet(
            f"#appHeader {{ background: {style.CARD}; border-bottom: 1px solid {style.BORDER}; }}"
        )
        row = QHBoxLayout(header)
        row.setContentsMargins(style.MARGIN_PAGE, 12, style.MARGIN_PAGE, 12)
        row.setSpacing(12)
        title = QLabel("设计开发要求核查")
        title_font = title.font()
        title_font.setBold(True)
        title_font.setPointSizeF(style.FONT_BRAND_PT)
        title.setFont(title_font)
        row.addWidget(title)
        row.addStretch()
        self._market_selector = _MarketSelector()
        self._market_reload = QPushButton("重新加载基准")
        self._market_reload.clicked.connect(self._reload_current_market)
        self._manage_markets_button = QPushButton("市场管理")
        self._manage_markets_button.setVisible(self._catalog_enabled)
        self._manage_markets_button.clicked.connect(self._open_market_management)
        if self._market is not None:
            market_label = QLabel("当前市场")
            market_label.setStyleSheet(f"color: {style.MUTED};")
            market_label.setBuddy(self._market_selector)
            row.addWidget(market_label)
            row.addWidget(self._market_selector)
            row.addWidget(self._market_reload)
            row.addWidget(self._manage_markets_button)
            for market, name in self._market_names.items():
                self._market_selector.addItem(name, market)
            self._restore_market_selector()
            self._market_selector.currentIndexChanged.connect(self._on_market_selected)
        else:
            self._market_selector.hide()
        return header

    def _build_nav(self) -> QWidget:
        """Prototype nav: 文档核查 / 检查项管理 (N) + local-run note."""
        nav = QWidget()
        nav.setObjectName("appNav")
        nav.setMinimumHeight(48)
        nav.setStyleSheet(
            f"#appNav {{ background: {style.CARD}; border-bottom: 1px solid {style.BORDER}; }}"
        )
        row = QHBoxLayout(nav)
        row.setContentsMargins(24, 0, 24, 0)
        row.setSpacing(0)
        self._nav_tabs = QTabBar()
        self._nav_tabs.setExpanding(False)
        self._nav_tabs.setUsesScrollButtons(False)
        self._nav_tabs.setMinimumHeight(48)
        self._nav_tabs.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self._nav_tabs.setDrawBase(False)
        self._nav_tabs.addTab("文档核查")
        self._nav_tabs.addTab(self._management_tab_text())
        row.addWidget(self._nav_tabs)
        row.addStretch()
        note = QLabel("本地运行 · 不上传文件")
        note.setStyleSheet(f"color: {style.MUTED};")
        row.addWidget(note)
        return nav

    def _management_tab_text(self) -> str:
        """Nav label with the current baseline size (all items counted)."""
        return f"检查项管理 ({len(self._check_items)})"

    def _build_legacy_banner(self) -> QWidget:
        self._legacy_banner = QWidget()
        self._legacy_banner.setObjectName("legacyBanner")
        row = QHBoxLayout(self._legacy_banner)
        row.setContentsMargins(style.MARGIN_PAGE, 6, style.MARGIN_PAGE, 6)
        self._legacy_notice = QLabel()
        self._legacy_notice.setTextFormat(Qt.TextFormat.PlainText)
        self._legacy_notice.setWordWrap(True)
        row.addWidget(self._legacy_notice, 1)
        self._legacy_close = QPushButton("关闭")
        self._legacy_close.setAccessibleName("关闭旧版基准归属提示")
        self._legacy_close.setEnabled(False)
        self._legacy_close.clicked.connect(self._dismiss_legacy_notice)
        row.addWidget(self._legacy_close)
        self._legacy_banner.hide()
        return self._legacy_banner

    def _dismiss_legacy_notice(self) -> None:
        # Catalog refresh replays the receipt. A changed message (e.g. retirement)
        # must still be shown, and dismissal never alters the durable assignment.
        self._dismissed_legacy_message = self._legacy_notice.text()
        self._legacy_close.setEnabled(False)
        self._legacy_banner.hide()

    def _build_workspace_page(self) -> QWidget:
        """The 文档核查 page: notices, document bar, empty/work areas."""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(style.MARGIN_PAGE, 18, style.MARGIN_PAGE, 18)
        layout.setSpacing(12)

        # Persistent startup/recovery banner (backup / load error / schema).
        self._baseline_banner = QLabel("")
        self._baseline_banner.setWordWrap(True)
        self._baseline_banner.setVisible(False)
        layout.addWidget(self._baseline_banner)

        # LIMITED coverage notice — compact card, never buried or hidden.
        self._warnings_label = QLabel("")
        self._warnings_label.setWordWrap(True)
        self._warnings_label.setVisible(False)
        self._warnings_label.setStyleSheet(style.banner_stylesheet())
        layout.addWidget(self._warnings_label)

        # --- document bar (prototype document-bar) ---
        bar = QWidget()
        bar.setObjectName("documentBar")
        bar_row = QHBoxLayout(bar)
        bar_row.setContentsMargins(16, 12, 16, 12)
        bar_row.setSpacing(12)
        left = QVBoxLayout()
        left.setSpacing(4)
        caption = QLabel("当前文档")
        caption.setStyleSheet(f"color: {style.MUTED};")
        self._doc_name_label = QLabel("尚未选择文档")
        self._doc_name_label.setTextFormat(Qt.TextFormat.PlainText)
        name_font = self._doc_name_label.font()
        name_font.setBold(True)
        self._doc_name_label.setFont(name_font)
        self._doc_name_label.setWordWrap(True)
        self._doc_name_label.setMinimumWidth(0)
        self._doc_name_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._doc_state_label = QLabel("等待导入")
        self._doc_state_label.setTextFormat(Qt.TextFormat.PlainText)
        self._doc_state_label.setWordWrap(True)
        self._doc_state_label.setStyleSheet(
            f"color: {style.PRIMARY_DARK}; border-left: 1px solid {style.BORDER};"
            " padding-left: 12px;"
        )
        info_row = QHBoxLayout()
        info_row.setSpacing(12)
        info_row.addWidget(caption)
        info_row.addWidget(self._doc_state_label, 1)
        left.addLayout(info_row)
        left.addWidget(self._doc_name_label)
        self._summary_label = QLabel()
        self._summary_label.setTextFormat(Qt.TextFormat.PlainText)
        self._summary_label.setWordWrap(True)
        self._summary_label.setStyleSheet(
            f"color: {style.MUTED}; font-size: {style.FONT_SECONDARY_PT}pt;"
        )
        self._summary_label.hide()
        left.addWidget(self._summary_label)
        bar_row.addLayout(left, 1)

        actions = QVBoxLayout()
        actions.setSpacing(style.SPACING)
        buttons_row = QHBoxLayout()
        buttons_row.setSpacing(style.SPACING)
        self._import_button = QPushButton("选择 DOCX")
        self._import_button.clicked.connect(self._on_import_clicked)
        buttons_row.addWidget(self._import_button)
        self._run_button = QPushButton("开始核查")
        self._run_button.setEnabled(False)
        style.mark_primary(self._run_button)
        self._run_button.clicked.connect(self._on_run_clicked)
        buttons_row.addWidget(self._run_button)
        self._cancel_button = QPushButton("取消核查")
        self._cancel_button.setEnabled(False)
        self._cancel_button.clicked.connect(self._on_cancel_clicked)
        buttons_row.addWidget(self._cancel_button)
        actions.addLayout(buttons_row)
        self._progress = QProgressBar()
        self._progress.setRange(0, 0)  # indeterminate
        self._progress.setVisible(False)
        actions.addWidget(self._progress)
        bar_row.addLayout(actions)
        layout.addWidget(bar)

        layout.addWidget(self._build_market_scope())

        # Empty import state vs the review work area.
        self._workspace_stack = QStackedWidget()
        self._workspace_stack.addWidget(self._build_empty_state())
        self._workspace_stack.addWidget(self._build_work_area())
        layout.addWidget(self._workspace_stack, 1)
        return page

    def _build_market_scope(self) -> QWidget:
        """Keep the market and count in view while the enabled items scroll."""
        self._scope_panel = QWidget()
        self._scope_panel.setObjectName("marketScope")
        row = QHBoxLayout(self._scope_panel)
        row.setContentsMargins(16, 10, 16, 10)
        row.setSpacing(16)
        heading = QVBoxLayout()
        heading.setSpacing(3)
        self._scope_title = QLabel("本次核查范围")
        self._scope_title.setStyleSheet("font-weight: 600;")
        self._scope_summary = QLabel()
        self._scope_summary.setTextFormat(Qt.TextFormat.PlainText)
        self._scope_summary.setStyleSheet(f"color: {style.PRIMARY_DARK};")
        self._scope_summary.setMinimumWidth(156)
        heading.addStretch()
        heading.addWidget(self._scope_title)
        heading.addWidget(self._scope_summary)
        heading.addStretch()
        row.addLayout(heading)
        divider = QFrame()
        divider.setFixedWidth(1)
        divider.setStyleSheet(f"background: {style.BORDER};")
        row.addWidget(divider)
        self._scope_label = QLabel()
        self._scope_label.setTextFormat(Qt.TextFormat.PlainText)
        self._scope_label.setWordWrap(True)
        self._scope_scroll = QScrollArea()
        self._scope_scroll.setAccessibleName("本次核查范围")
        self._scope_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scope_scroll.setWidgetResizable(True)
        self._scope_scroll.setWidget(self._scope_label)
        self._scope_label.setAutoFillBackground(False)
        row.addWidget(self._scope_scroll, 1)
        return self._scope_panel

    def _build_empty_state(self) -> QWidget:
        """Prototype dropzone look — without drag/drop and without any mock
        使用示例文档 action (production parses the real file)."""
        page = QWidget()
        self._empty_page_layout = QVBoxLayout(page)
        self._empty_page_layout.setContentsMargins(0, 32, 0, 32)
        self._empty_page_layout.setSpacing(0)
        card = QWidget()
        card.setMaximumWidth(800)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        card.setObjectName("emptyStateCard")
        card.setStyleSheet(
            f"#emptyStateCard {{ background: {style.CARD}; "
            "border: 2px dashed #adbdd0; border-radius: 5px; }"
        )
        outer = QVBoxLayout(card)
        self._empty_card_layout = outer
        outer.setContentsMargins(24, 54, 24, 54)
        outer.setSpacing(10)
        outer.setAlignment(Qt.AlignmentFlag.AlignTop)
        symbol = QLabel("W")
        symbol.setAlignment(Qt.AlignmentFlag.AlignCenter)
        symbol.setStyleSheet(
            f"background: {style.PRIMARY_LIGHT}; color: {style.PRIMARY};"
            f"border: 1px solid #bfd0e7; padding: 14px 20px;"
            " font-size: 28px; font-weight: 600;"
        )
        outer.addWidget(symbol, 0, Qt.AlignmentFlag.AlignCenter)
        title = QLabel("导入《设计开发要求》")
        title_font = title.font()
        title_font.setBold(True)
        title_font.setPointSizeF(style.FONT_TITLE_PT)
        title.setFont(title_font)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setWordWrap(True)
        outer.addWidget(title)
        instruction = QLabel("点击下方按钮选择 .docx 文件（本地解析 · 不上传文件）")
        instruction.setAlignment(Qt.AlignmentFlag.AlignCenter)
        instruction.setWordWrap(True)
        instruction.setStyleSheet(f"color: {style.MUTED};")
        outer.addWidget(instruction)
        self._empty_import_button = QPushButton("选择 DOCX 文件")
        style.mark_primary(self._empty_import_button)
        self._empty_import_button.clicked.connect(self._on_import_clicked)
        outer.addWidget(self._empty_import_button, 0, Qt.AlignmentFlag.AlignCenter)
        self._empty_caption = QLabel()
        self._empty_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_caption.setWordWrap(True)
        self._empty_caption.setStyleSheet(
            f"color: {style.MUTED}; font-size: {style.FONT_SECONDARY_PT}pt;"
        )
        self._empty_caption.setText(self._empty_state_caption())
        outer.addSpacing(6)
        outer.addWidget(self._empty_caption)
        card_row = QHBoxLayout()
        card_row.setContentsMargins(0, 0, 0, 0)
        card_row.addStretch()
        card_row.addWidget(card, 1)
        card_row.addStretch()
        self._empty_page_layout.addLayout(card_row)
        self._empty_page_layout.addStretch()
        return page

    def _empty_state_caption(self) -> str:
        """Honest baseline summary — no mock claims, no result promises."""
        if self._market is not None:
            enabled_count = sum(item.enabled for item in self._check_items)
            return f"{self._market_names[self._market]}市场 · {enabled_count} 个已启用检查项"
        if self._check_items:
            return f"{len(self._check_items)} 个检查项 · 本地核查"
        return "尚未配置检查基准 — 切换到 “检查项管理” 新增"

    def _build_summary_cards(self) -> QWidget:
        """Prototype .summary: one white bar of count cards + orthogonality note.

        检查项总数 = 已配置 + 未配置 + 已划除 + 待人工核查; 描述差异 is
        counted separately and never folded into the total (constitution §5).
        """
        bar = QWidget()
        bar.setObjectName("summaryBar")
        bar.setStyleSheet(
            f"#summaryBar {{ background: {style.CARD}; border: 1px solid {style.BORDER}; }}"
        )
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 14, 0, 14)
        row.setSpacing(0)
        self._summary_card_values: dict[str, QLabel] = {}
        stats = (
            ("total", "检查项", style.TEXT),
            ("configured", "已配置", style.CONFIGURED),
            ("missing", "未配置", style.MISSING),
            ("struck_out", "已划除", style.STRUCK_OUT),
            ("unresolved", "待人工核查", style.UNRESOLVED),
            ("different", "描述差异", style.DIFFERENCE),
        )
        for key, caption_text, color in stats:
            stat = QWidget()
            stat.setObjectName("summaryStat")
            stat.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
            stat.setStyleSheet(f"#summaryStat {{ border-right: 1px solid {style.BORDER}; }}")
            stat_row = QHBoxLayout(stat)
            stat_row.setContentsMargins(16, 0, 16, 0)
            stat_row.setSpacing(6)
            value = QLabel("0")
            value_font = value.font()
            value_font.setBold(True)
            value_font.setPointSizeF(style.FONT_NUMBER_PT)
            value.setFont(value_font)
            value.setStyleSheet(f"color: {color};")
            caption = QLabel(caption_text)
            caption.setStyleSheet(f"color: {style.MUTED};")
            stat_row.addWidget(value)
            stat_row.addWidget(caption)
            row.addWidget(stat)
            self._summary_card_values[key] = value
        row.addStretch()
        note = QLabel("描述差异与配置状态独立统计")
        self._summary_note = note
        note.setStyleSheet(f"color: {style.MUTED}; font-size: 12px;")
        row.addWidget(note)
        bar.setVisible(False)
        return bar

    def _build_work_area(self) -> QWidget:
        """Summary cards, filters, search and the result/detail splitter."""
        area = QWidget()
        layout = QVBoxLayout(area)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # Result summary cards (prototype .summary) — visible with results.
        self._summary_cards_row = self._build_summary_cards()
        layout.addWidget(self._summary_cards_row)

        # Filter buttons + search.
        self._current_filter = "全部"
        self._filter_buttons: dict[str, QPushButton] = {}
        filter_row = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._filter_row = filter_row
        filters = QWidget()
        filter_buttons_row = QHBoxLayout(filters)
        filter_buttons_row.setContentsMargins(0, 0, 0, 0)
        filter_buttons_row.setSpacing(5)
        for name in ("全部", "仅异常", "已配置", "未配置", "已划除", "待人工核查"):
            btn = QPushButton(name)
            btn.setProperty("filter", True)
            btn.setCheckable(True)
            btn.setChecked(name == "全部")
            btn.clicked.connect(lambda _checked=False, n=name: self._set_filter(n))
            self._filter_buttons[name] = btn
            filter_buttons_row.addWidget(btn)
        filter_row.addWidget(filters)
        filter_row.addStretch()
        self._search_input = QLineEdit()
        self._search_input.setMinimumWidth(245)
        self._search_input.setMaximumWidth(300)
        self._search_input.setMinimumHeight(34)
        self._search_input.setPlaceholderText("搜索：编号 / 名称 / 类别 / 期望描述")
        self._search_input.setClearButtonEnabled(True)
        self._search_input.textChanged.connect(self._populate_results)
        filter_row.addWidget(self._search_input)
        layout.addLayout(filter_row)

        # Result list (left) + detail (right) inside one bordered review
        # card (prototype .workspace-grid). The splitter keeps both panes
        # user-resizable — a production affordance the browser grid lacks.
        self._splitter = QSplitter()
        self._splitter.setObjectName("workspaceGrid")
        list_pane = QWidget()
        list_pane.setObjectName("listPane")
        list_layout = QVBoxLayout(list_pane)
        list_layout.setContentsMargins(0, 0, 0, 0)
        list_layout.setSpacing(0)
        pane_heading = QWidget()
        pane_heading.setObjectName("paneHeading")
        heading_row = QHBoxLayout(pane_heading)
        heading_row.setContentsMargins(16, 10, 16, 10)
        pane_title = QLabel("检查项")
        pane_title.setObjectName("paneTitle")
        pane_title.setStyleSheet(f"color: {style.MUTED}; font-size: 12px; font-weight: 600;")
        self._visible_count_label = QLabel("")
        self._visible_count_label.setStyleSheet(f"color: {style.MUTED}; font-size: 12px;")
        heading_row.addWidget(pane_title)
        heading_row.addStretch()
        heading_row.addWidget(self._visible_count_label)
        list_layout.addWidget(pane_heading)
        self._result_list = QListWidget()
        self._result_list.setMinimumWidth(300)
        self._result_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._result_list.viewport().installEventFilter(self)
        list_layout.addWidget(self._result_list, 1)

        detail_pane = QWidget()
        detail_layout = QVBoxLayout(detail_pane)
        detail_layout.setContentsMargins(0, 0, 0, 0)
        detail_layout.setSpacing(0)
        self._detail_view = QTextBrowser()
        self._detail_view.setOpenExternalLinks(False)
        self._detail_view.setObjectName("detailView")
        self._detail_view.setStyleSheet(
            f"#detailView {{ border: 0; background: {style.CARD}; padding: 22px 24px; }}"
        )
        self._detail_view.document().setDocumentMargin(0)
        self._detail_view.document().setDefaultStyleSheet(
            f"h3 {{ font-size: 15pt; margin: 0 0 6px; }} table {{ border-color: {style.BORDER}; }}"
        )
        self._detail_view.anchorClicked.connect(self._on_evidence_anchor)
        detail_layout.addWidget(self._detail_view, 1)

        self._splitter.addWidget(list_pane)
        self._splitter.addWidget(detail_pane)
        self._splitter.setStretchFactor(0, 2)
        self._splitter.setStretchFactor(1, 3)
        self._splitter.setSizes((500, 750))
        layout.addWidget(self._splitter, 1)
        self._result_list.currentItemChanged.connect(self._on_result_selected)
        return area

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        compact = self.width() < 1200
        self._summary_note.setVisible(not compact)
        self._filter_row.setDirection(
            QBoxLayout.Direction.TopToBottom if compact else QBoxLayout.Direction.LeftToRight
        )
        self._filter_row.setAlignment(
            self._search_input,
            Qt.AlignmentFlag.AlignLeft if compact else Qt.AlignmentFlag.AlignRight,
        )
        # At 600 logical pixels high, retain all import controls by reducing
        # whitespace, never by shrinking the text or the header/navigation.
        short = self.height() < 720
        self._empty_page_layout.setContentsMargins(0, 12 if short else 32, 0, 12 if short else 32)
        self._empty_card_layout.setContentsMargins(24, 20 if short else 54, 24, 20 if short else 54)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._result_list.viewport() and event.type() == QEvent.Type.Resize:
            self._resize_result_rows()
        return super().eventFilter(watched, event)

    def _resize_result_rows(self) -> None:
        """Reflow wrapped names when the user resizes either splitter pane."""
        width = self._result_list.viewport().width()
        for index in range(self._result_list.count()):
            item = self._result_list.item(index)
            row = self._result_list.itemWidget(item)
            if row is not None:
                layout = row.layout()
                if layout is None:
                    continue
                height = layout.totalHeightForWidth(width)
                # The item's bottom border consumes one logical pixel of
                # its size hint outside the embedded row widget.
                item.setSizeHint(QSize(width, max(69, height + 1)))

    # --- navigation (prototype: tabs, not a modal utility) -----------------

    def _on_nav_changed(self, index: int) -> None:
        self._pages.setCurrentIndex(index)
        if index == 1:
            self._sync_management_page()

    def _sync_management_page(self) -> None:
        """Re-sync the management working copy only when the baseline moved.

        ``set_check_items`` installs a new immutable tuple, so identity is the
        cheap dirty check: same object → the page may hold unsaved candidates
        that survive tab switches; different object → the working copy is
        stale and must be rebuilt from the current snapshot.
        """
        if self._management_source is not self._check_items:
            self._management_page.load_items(self._check_items)
            self._management_source = self._check_items

    def _on_management_close(self) -> None:
        """返回文档核查 — leaving the section never publishes anything."""
        self._nav_tabs.setCurrentIndex(0)

    def _has_pending_draft(self) -> bool:
        return (
            self._management_source is self._check_items
            and self._management_page.current_items() != self._check_items
        )

    def _on_draft_changed(self) -> None:
        self._nav_tabs.setTabText(1, f"检查项管理 ({len(self._management_page.current_items())})")
        if self._has_pending_draft():
            self._invalidate_verification()
            if self._document is not None:
                self._set_doc_state("检查项有未保存的更改，请保存后再核查")
        else:
            self._management_page.show_restored_draft()
            if self._state is UiState.READY:
                self._set_doc_state("已导入 · 尚未核查")
        self._update_actions()

    def _restore_market_selector(self) -> None:
        assert self._market is not None
        with QSignalBlocker(self._market_selector):
            self._market_selector.setCurrentIndex(self._market_selector.findData(self._market))
        self._market_selector.setToolTip(self._market_selector.currentText())

    def _on_market_selected(self, index: int) -> None:
        if index >= 0 and self._market is not None:
            self._request_market_switch(self._market_selector.itemData(index))

    def _confirm_market_switch(self, destination: str) -> str:
        assert self._market is not None
        dialog = QMessageBox(QMessageBox.Icon.Question, "切换市场", "", parent=self)
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText(f"切换到{self._market_names[destination]}市场前，保存更改吗？")
        dialog.setInformativeText(f"{self._market_names[self._market]}市场的检查项有未保存的更改。")
        save = dialog.addButton("保存并切换", QMessageBox.ButtonRole.AcceptRole)
        discard = dialog.addButton("放弃更改并切换", QMessageBox.ButtonRole.DestructiveRole)
        stay = dialog.addButton("留在当前市场", QMessageBox.ButtonRole.RejectRole)
        dialog.setDefaultButton(stay)
        dialog.setEscapeButton(stay)
        dialog.exec()
        clicked = dialog.clickedButton()
        if clicked is save:
            return "save"
        if clicked is discard:
            return "discard"
        return "stay"

    @application.market_access_without_wait()
    def _request_market_switch(self, destination: str) -> None:
        self._restore_market_selector()
        if (
            destination == self._market
            or self._state is UiState.IMPORTING
            or self._market_unavailable
        ):
            return
        if self._has_pending_draft():
            choice = self._confirm_market_switch(destination)
            if choice == "stay":
                return
            if choice == "save":
                if not self._save_baseline_snapshot(self._management_page.current_items()):
                    return
                # The editor stays in the source market if selecting the destination fails.
                self._management_source = self._check_items
        try:
            loaded = application.select_market(destination)
        except application.MarketLockBusy:
            QMessageBox.critical(self, "市场存储正被使用", "市场存储正被使用，请稍后重试切换市场。")
            return
        except application.MarketCatalogCommitUnknown as exc:
            QMessageBox.critical(
                self,
                "无法确认市场选择",
                f"无法确认市场选择是否已保存。当前窗口保留原选择，请等市场目录恢复后再切换。\n{exc}",
            )
            return
        except (ValueError, OSError) as exc:
            QMessageBox.critical(self, "切换市场失败", f"无法保存市场选择：{exc}")
            return
        self._activate_market(destination, loaded)

    @application.market_access_without_wait()
    def _reload_current_market(self) -> None:
        market = self._current_market_id()
        if self._has_pending_draft():
            answer = QMessageBox.question(
                self,
                "重新加载基准",
                "放弃当前草稿并重新加载此市场已保存的基准吗？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        try:
            loaded = application.load_market_baseline(market)
        except application.MarketLockBusy:
            self._require_market_reload()
            QMessageBox.critical(self, "市场存储正被使用", "无法确认已保存的基准，请稍后重试。")
            return
        if not loaded.ok or loaded.snapshot_unconfirmed:
            self._require_market_reload()
            QMessageBox.critical(
                self,
                "无法重新加载基准",
                loaded.error or "无法确认主基准文件状态。请检查主备文件权限后重试。",
            )
            return
        self._activate_market(market, loaded)
        if self._document is not None:
            self._set_doc_state("已重新加载市场基准，请重新核查")

    @application.market_access_without_wait()
    def _activate_market(self, market: str, loaded: BaselineLoadResult | None = None) -> None:
        busy = False
        if loaded is None:
            try:
                loaded = application.load_market_baseline(market)
            except application.MarketLockBusy:
                busy = True
                loaded = BaselineLoadResult(
                    None, None, "load-error", "市场存储正被使用，请重新加载。"
                )
        if self._market_reload_required and loaded.ok:
            self.statusBar().clearMessage()
        self._market_baseline = None if busy else loaded
        self._market_reload_required = busy
        if self._retired_draft:
            retired = self._current_market_id()
            with QSignalBlocker(self._market_selector):
                self._market_selector.removeItem(self._market_selector.findData(retired))
            del self._market_names[retired]
            self._retired_draft = False
        self._market = market
        self._restore_market_selector()
        self._baseline_id = loaded.baseline_id or ""
        self.set_check_items(loaded.items or ())
        self._management_page.load_items(self._check_items)
        self._management_source = self._check_items
        self._management_page.set_market_name(self._market_names[market])
        self.apply_baseline_load(loaded.source, loaded.error)
        self._update_actions()
        if self._document is not None:
            self._show_market_switch_prompt()

    def _show_market_switch_prompt(self) -> None:
        name = self._market_names[self._current_market_id()]
        display = self._doc_state_label.fontMetrics().elidedText(
            name, Qt.TextElideMode.ElideMiddle, 280
        )
        self._set_doc_state(f"已切换至{display}市场，请重新核查")
        self._showing_market_switch = True

    def _current_market_id(self) -> str:
        assert self._market is not None
        return self._market

    @application.market_access_without_wait()
    def apply_market_catalog(self, catalog: MarketCatalog) -> None:
        self._catalog_enabled = True
        names = {entry.market_id: entry.display_name for entry in catalog.active_markets}
        # Another instance can retire the draft owner while the dialog is open.
        # Keep its identity until the user explicitly leaves the draft.
        if self._market is not None and self._market not in names and self._has_pending_draft():
            names[self._market] = self._market_names[self._market]
            QMessageBox.critical(
                self,
                "市场已移除",
                "当前市场已被移除。草稿仍保留在本窗口，无法保存到原市场。"
                "请先记录需要保留的内容，再切换市场并选择放弃更改。",
            )
            self._retired_draft = True
            self._invalidate_verification()
        else:
            self._retired_draft = False
        self._market_names = names
        with QSignalBlocker(self._market_selector):
            self._market_selector.clear()
            for market_id, name in self._market_names.items():
                if self._retired_draft and market_id == self._market:
                    name += "（已移除，草稿）"
                self._market_selector.addItem(name, market_id)
        if self._market not in self._market_names:
            self._activate_market(catalog.selected_market)
        else:
            self._restore_market_selector()
            self._management_page.set_market_name(self._market_names[self._current_market_id()])
            if self._showing_market_switch:
                self._show_market_switch_prompt()
            self._empty_caption.setText(self._empty_state_caption())
            self._confirm_verification_baseline()
        assignment = catalog.legacy_assignment
        if assignment is not None and assignment.status is LegacyAssignmentStatus.COMPLETED:
            self.show_legacy_assignment(assignment)
        self._manage_markets_button.show()
        self._update_actions()

    def show_market_storage_failure(self, error: str) -> None:
        self._market_unavailable = True
        self.set_baseline_failure(f"市场目录无法读取：{error}")
        self._update_actions()

    def show_market_cleanup_pending(self, errors: tuple[str, ...]) -> None:
        if errors:
            self.statusBar().showMessage("市场文件清理待重试：" + "；".join(errors))

    @application.market_access_without_wait()
    def _open_market_management(self) -> None:
        try:
            catalog, cleanup_pending = application.inspect_market_cleanup()
        except application.MarketLockBusy:
            QMessageBox.critical(self, "市场存储正被使用", "市场存储正被使用，请稍后重试。")
            return
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "无法打开市场管理", f"市场目录无法读取：{exc}")
            return
        self.apply_market_catalog(catalog)
        dialog = MarketDialog(
            catalog,
            cleanup_pending,
            self._current_market_id,
            lambda: len(self._management_page.current_items()),
            self._has_pending_draft,
            self.apply_market_catalog,
            self,
        )
        dialog.cleanup_reported.connect(self._on_cleanup_reported)
        dialog.exec()

    def _on_cleanup_reported(self, errors: tuple[str, ...]) -> None:
        if errors:
            self.show_market_cleanup_pending(errors)
        else:
            self.statusBar().showMessage("已完成市场文件清理。")

    def show_legacy_assignment(self, result: LegacyAssignmentResult) -> None:
        self._legacy_available = False
        message = ""
        if result.status is LegacyAssignmentStatus.COMPLETED:
            assert result.destination is not None and result.candidate is not None
            source = "备份" if result.candidate.source == "backup" else "主文件"
            destination = result.destination_name or self._market_names[result.destination]
            message = (
                f"已将旧版基准{source}的 {result.candidate.item_count} 项检查项"
                f"归属到{destination}市场。"
            )
            if result.destination not in self._market_names:
                message += "该市场随后已删除，原始旧版文件仍保留。"
        elif result.status in (LegacyAssignmentStatus.CONFLICT, LegacyAssignmentStatus.ERROR):
            message = f"旧版基准归属需要处理：{result.detail}"
            self._legacy_available = result.status is LegacyAssignmentStatus.CONFLICT
        else:
            candidate = application.inspect_legacy_baseline()
            if candidate.error is not None:
                message = f"无法读取旧版基准：{candidate.error}"
            elif candidate.digest is not None:
                source = "备份" if candidate.source == "backup" else "主文件"
                message = (
                    f"发现旧版基准{source}，共 {candidate.item_count} 项。"
                    "可在「检查项管理」确认归属，也可以暂不归属。"
                )
                self._legacy_available = True
        completed = result.status is LegacyAssignmentStatus.COMPLETED
        visible = bool(message) and not (completed and message == self._dismissed_legacy_message)
        self._legacy_banner.setStyleSheet(style.legacy_banner_stylesheet(completed=completed))
        self._legacy_notice.setText(message)
        self._legacy_close.setVisible(completed)
        self._legacy_close.setEnabled(completed and visible)
        self._legacy_banner.setVisible(visible)
        self._legacy_resume.setVisible(self._legacy_available)
        self._update_actions()

    def _choose_legacy_destination(self, candidate: LegacyInspection) -> str | None:
        source = "备份" if candidate.source == "backup" else "主文件"
        dialog = QDialog(self)
        dialog.setWindowTitle("归属旧版基准")
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(f"旧版基准{source} · {candidate.item_count} 项。请选择归属市场。"))
        choices = QComboBox()
        choices.addItem("暂不归属", None)
        for market, name in self._market_names.items():
            choices.addItem(name, market)
        layout.addWidget(choices)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("继续")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        destination = choices.currentData()
        return destination if isinstance(destination, str) else None

    @application.market_access_without_wait()
    def _on_legacy_resume(self) -> None:
        try:
            self._resume_legacy_assignment()
        except application.MarketLockBusy:
            QMessageBox.critical(self, "市场存储正被使用", "市场存储正被使用，请稍后重试。")

    def _resume_legacy_assignment(self) -> None:
        if self._has_pending_draft():
            return
        candidate = application.inspect_legacy_baseline()
        if candidate.digest is None:
            self.show_legacy_assignment(application.recover_legacy_assignment())
            return
        destination = self._choose_legacy_destination(candidate)
        if destination is None:
            return
        answer = QMessageBox.question(
            self,
            "确认归属旧版基准",
            f"将旧版基准的 {candidate.item_count} 项检查项"
            f"归属到{self._market_names[destination]}市场？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        result = application.assign_legacy_baseline(candidate, destination)
        if result.status is LegacyAssignmentStatus.COMPLETED:
            self._activate_market(destination)
            self.show_legacy_assignment(result)
            if not self._catalog_enabled:
                return
            try:
                _, pending = application.inspect_market_cleanup()
            except (OSError, ValueError, application.MarketLockBusy):
                self.statusBar().showMessage("请在市场管理中核对文件清理状态。")
            else:
                if pending:
                    self.statusBar().showMessage("市场文件清理待重试，请打开市场管理。")
        else:
            QMessageBox.critical(self, "旧版基准归属失败", result.detail or "无法完成归属")
            self.show_legacy_assignment(application.recover_legacy_assignment())

    def _on_management_saved(self) -> None:
        """Keep the saved snapshot in sync and confirm the completed write."""
        from PySide6.QtWidgets import QMessageBox

        self._management_source = self._check_items
        QMessageBox.information(
            self,
            "基准保存成功",
            f"基准保存成功。\n已将 {len(self._check_items)} 项检查项保存到本地。",
        )

    def _confirm_close_draft(self) -> bool:
        dialog = QMessageBox(QMessageBox.Icon.Question, "关闭前保存检查项", "", parent=self)
        dialog.setText("当前检查项有未保存的更改。关闭窗口前要保存吗？")
        save = dialog.addButton("保存并关闭", QMessageBox.ButtonRole.AcceptRole)
        save.setEnabled(not self._retired_draft and not self._market_unavailable)
        discard = dialog.addButton("放弃更改并关闭", QMessageBox.ButtonRole.DestructiveRole)
        stay = dialog.addButton("取消关闭", QMessageBox.ButtonRole.RejectRole)
        dialog.setDefaultButton(stay)
        dialog.setEscapeButton(stay)
        dialog.exec()
        clicked = dialog.clickedButton()
        if clicked is save:
            if not self._save_baseline_snapshot(self._management_page.current_items()):
                return False
            self._management_source = self._check_items
            return True
        if clicked is discard:
            self._management_page.load_items(self._check_items)
            self._management_source = self._check_items
            return True
        return False

    def closeEvent(self, event: QCloseEvent) -> None:
        """Retire workers before resolving any draft and accepting window close."""
        if self._closing_draft_prompt:
            event.ignore()
            return
        if self._active_threads:
            self._close_requested = True
            if self._cancel_event is not None:
                self._cancel_event.set()
            for thread in self._active_threads:
                thread.quit()
            # The last finished handler retries close after releasing ownership.
            event.ignore()
            return
        if self._has_pending_draft():
            self._closing_draft_prompt = True
            try:
                confirmed = self._confirm_close_draft()
            finally:
                self._closing_draft_prompt = False
            if not confirmed:
                self._close_requested = False
                self._progress.setVisible(False)
                if self._state is UiState.IMPORTING:
                    self._state = UiState.EMPTY
                    self._doc_name_label.setText("尚未选择文档")
                    self._set_doc_state("尚未导入")
                elif self._state is UiState.VERIFYING:
                    self.cancel_verification()
                self._update_actions()
                event.ignore()
                return
        self._close_requested = True
        event.accept()

    # --- public lifecycle API ----------------------------------------------

    @property
    def state(self) -> UiState:
        return self._state

    @property
    def results(self) -> tuple[CheckResult, ...]:
        return self._results

    @property
    def has_check_items(self) -> bool:
        return bool(self._check_items)

    def set_document(self, document: Document) -> None:
        """Replace the current document; clears results and invalidates ops."""
        self._op_generation += 1
        self._document = document
        self._clear_verification_results()
        self._state = UiState.READY
        self._show_document(document)
        self._update_actions()

    def start_verification(self) -> int:
        """Begin a verification run; returns the operation generation token."""
        self._op_generation += 1
        self._state = UiState.VERIFYING
        self._clear_verification_results()
        self._set_doc_state("正在核查…")
        self._update_actions()
        return self._op_generation

    def complete_verification(self, generation: int, results: Sequence[CheckResult]) -> bool:
        """Apply results only if the generation is still current."""
        if generation != self._op_generation:
            return False
        self._results = tuple(results)
        self._state = UiState.COMPLETED
        self._populate_results()
        self._update_summary()
        self._set_doc_state("核查完成")
        self._update_actions()
        return True

    # --- Baseline startup / recovery UX (Task 5) -------------------------

    def apply_baseline_load(self, source: str, error: str | None = None) -> None:
        """Translate the startup load source into a UI state and show its banner.

        ``source`` is the application-layer ``BaselineLoadResult.source``
        token — persistence provenance (``primary`` / ``backup`` /
        ``no-baseline``) or an application failure token (``load-error`` /
        ``unsupported-schema``) — passed explicitly; the UI never infers the
        condition from error strings or item counts. The token is mapped to
        a UI lifecycle state via ``_BASELINE_SOURCE_TO_UI_STATE``: a
        successful ``primary`` load is the ordinary case and becomes UI
        state ``normal`` with no banner. Unknown tokens still raise
        ``ValueError``.
        """
        if source not in _BASELINE_SOURCE_TO_UI_STATE:
            raise ValueError(f"unknown baseline load source: {source!r}")
        state = _BASELINE_SOURCE_TO_UI_STATE[source]
        self._baseline_load_state = state
        self.clear_baseline_banner()
        if state == "backup":
            message = "已从备份基准恢复 · 主基准文件不可用 · 建议检查文件系统权限"
            if self._market_baseline is not None and self._market_baseline.snapshot_unconfirmed:
                message += "\n无法确认基准文件状态，重新加载并确认前无法保存。"
            self.set_baseline_recovered(message)
        elif state == "load-error":
            self.set_baseline_failure(error or "未知错误")
        elif state == "unsupported-schema":
            self._baseline_banner.setStyleSheet(style.banner_stylesheet(error=True))
            self._baseline_banner.setText(
                "当前基准文件由不兼容的较新版本创建。\n"
                "本版本不会覆盖该文件。\n"
                "请使用兼容版本打开，或先人工备份/移走该文件。"
            )
            self._baseline_banner.setVisible(True)
            self.statusBar().showMessage("检查基准不兼容")
        # normal (from "primary") / no-baseline: no banner, ordinary experience.

    def set_baseline_recovered(self, message: str) -> None:
        """Show a persistent warning that the baseline came from backup."""
        self._baseline_banner.setStyleSheet(style.banner_stylesheet())
        self._baseline_banner.setText(message)
        self._baseline_banner.setVisible(True)

    def set_baseline_failure(self, message: str) -> None:
        """Show an explicit compatibility / load failure banner."""
        self._baseline_banner.setStyleSheet(style.banner_stylesheet(error=True))
        self._baseline_banner.setText(
            f"检查基准加载失败：{message}\n请检查 AppData 目录权限或重新配置基准。"
        )
        self._baseline_banner.setVisible(True)
        self.statusBar().showMessage("检查基准加载失败")

    def clear_baseline_banner(self) -> None:
        """Hide the baseline banner; used after a successful recovery save."""
        self._baseline_banner.clear()
        self._baseline_banner.setVisible(False)

    # --- result summary & ordering -----------------------------------------

    @staticmethod
    def _compute_summary(results: Sequence[CheckResult]) -> ResultSummary:
        configured = sum(1 for r in results if r.status is CheckStatus.CONFIGURED)
        missing = sum(1 for r in results if r.status is CheckStatus.MISSING)
        struck_out = sum(1 for r in results if r.status is CheckStatus.STRUCK_OUT)
        unresolved = sum(1 for r in results if r.resolution is Resolution.UNRESOLVED)
        different = sum(1 for r in results if r.comparison_state is ComparisonState.DIFFERENT)
        return ResultSummary(
            total=configured + missing + struck_out + unresolved,
            configured=configured,
            missing=missing,
            struck_out=struck_out,
            unresolved=unresolved,
            different=different,
        )

    @staticmethod
    def _order_results(results: Sequence[CheckResult]) -> tuple[CheckResult, ...]:
        """Order by review priority; original order is stable within a group."""
        return tuple(sorted(results, key=_result_group))

    def _populate_results(self) -> None:
        """Rebuild the visible result rows; never recomputes verification.

        Prototype .result-list behavior: the still-visible selection is kept
        when it survives a filter/search change, otherwise the first visible
        row is selected so the detail pane always shows a current result.
        """
        if not self._results and self._state is not UiState.COMPLETED:
            return
        previous = self._result_list.currentItem()
        previous_result = previous.data(Qt.ItemDataRole.UserRole) if previous is not None else None
        self._result_list.clear()
        visible = self._filtered_results()
        self._visible_count_label.setText(f"显示 {len(visible)} / {len(self._results)}")
        if not visible:
            self._result_list.addItem("无匹配结果")
            self._detail_view.setHtml(
                f'<p style="color: {style.MUTED}">没有符合条件的检查项。</p>'
                f'<p style="color: {style.MUTED}">调整筛选或搜索词可重新显示结果。</p>'
            )
            return
        keep_row: int | None = None
        if isinstance(previous_result, CheckResult):
            keep_row = next((i for i, r in enumerate(visible) if r is previous_result), None)
        for result in visible:
            item = result.check_item
            parts = [item.code, item.name, self._status_text(result)]
            if result.comparison_state is ComparisonState.DIFFERENT:
                parts.append(_COMPARISON_LABELS[ComparisonState.DIFFERENT])
            label = " · ".join(parts)
            list_item = QListWidgetItem(label)
            list_item.setData(Qt.ItemDataRole.UserRole, result)
            self._result_list.addItem(list_item)
            row = self._build_result_row(result)
            list_item.setSizeHint(row.sizeHint())
            self._result_list.setItemWidget(list_item, row)
            # QListWidget changes the embedded widget's role to Base;
            # retain Window so the explicit selection surface is painted.
            row.setBackgroundRole(QPalette.ColorRole.Window)
        self._resize_result_rows()
        # Auto-select: keep the still-visible selection, else the first row.
        self._result_list.setCurrentRow(keep_row if keep_row is not None else 0)

    def _build_result_row(self, result: CheckResult) -> QWidget:
        """Prototype .result-row: code·category / bold name / difference hint
        on the left, colored status on the right.

        The QListWidgetItem keeps carrying the same plain text (code · name ·
        status · 描述有差异) for accessibility and keyboard navigation; this
        widget only changes how the row is presented.
        """
        item = result.check_item
        row = QWidget()
        # Opaque item widgets cover the default item text while the plain
        # text remains available to accessibility and keyboard navigation.
        row.setAutoFillBackground(True)
        palette = row.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(style.CARD))
        row.setPalette(palette)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 16, 0)
        layout.setSpacing(10)
        # 3px selection bar (prototype .result-row.selected inset); styled
        # on selection changes via _style_row_selection.
        bar = QWidget()
        bar.setObjectName("selectionBar")
        bar.setFixedWidth(3)
        bar.setStyleSheet("background: transparent;")
        layout.addWidget(bar)
        left = QVBoxLayout()
        left.setContentsMargins(3, 12, 0, 12)
        left.setSpacing(2)
        code_text = item.code if not item.category else f"{item.code} · {item.category}"
        code_label = QLabel(code_text)
        code_label.setStyleSheet(f"color: {style.MUTED}; font-size: 11px;")
        name_label = QLabel(item.name)
        name_label.setWordWrap(True)
        name_label.setMinimumWidth(0)
        name_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        name_font = name_label.font()
        name_font.setBold(True)
        name_label.setFont(name_font)
        left.addWidget(code_label)
        left.addWidget(name_label)
        if result.comparison_state is ComparisonState.DIFFERENT:
            diff_label = QLabel(_COMPARISON_LABELS[ComparisonState.DIFFERENT])
            diff_label.setStyleSheet(
                f"color: {style.DIFFERENCE}; font-size: 12px; font-weight: 600;"
            )
            left.addWidget(diff_label)
        if result.status is CheckStatus.CONFIGURED:
            reminders = [
                label
                for reason, label in (
                    ("partial-strike-active-description", "部分划线"),
                    ("struck-rows-with-active-description", "含已划除条款"),
                    ("struck-with-active-description", "含已划除条款"),
                    ("conflicting-key-parameters", "多处有效要求不一致"),
                )
                if reason in result.review_reasons
            ]
        else:
            reminders = []
        if reminders:
            reminder_label = QLabel(" · ".join(reminders))
            reminder_label.setStyleSheet(f"color: {style.MUTED}; font-size: 12px;")
            left.addWidget(reminder_label)
        layout.addLayout(left, 1)
        status_text = self._status_text(result)
        status_label = QLabel(status_text)
        status_label.setStyleSheet(style.status_badge_style(status_text))
        layout.addWidget(status_label, 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    def _style_row_selection(
        self, current: QListWidgetItem | None, previous: QListWidgetItem | None
    ) -> None:
        """Move the prototype's blue selection bar between rows (visual only)."""
        for item, selected in ((previous, False), (current, True)):
            if item is None:
                continue
            row = self._result_list.itemWidget(item)
            if row is None:
                continue
            palette = row.palette()
            palette.setColor(
                QPalette.ColorRole.Window,
                QColor(style.SELECTED_ROW if selected else style.CARD),
            )
            row.setPalette(palette)
            bar = row.findChild(QWidget, "selectionBar")
            if bar is not None:
                bar.setStyleSheet(
                    f"background: {style.PRIMARY};" if selected else "background: transparent;"
                )

    def _set_filter(self, name: str) -> None:
        self._current_filter = name
        for btn_name, btn in self._filter_buttons.items():
            btn.setChecked(btn_name == name)
        self._populate_results()

    def _filtered_results(self) -> tuple[CheckResult, ...]:
        """Apply active filter and search; never recomputes verification."""
        results = list(self._order_results(self._results))
        f = self._current_filter
        if f == "已配置":
            results = [r for r in results if r.status is CheckStatus.CONFIGURED]
        elif f == "未配置":
            results = [r for r in results if r.status is CheckStatus.MISSING]
        elif f == "已划除":
            results = [r for r in results if r.status is CheckStatus.STRUCK_OUT]
        elif f == "待人工核查":
            results = [r for r in results if r.resolution is Resolution.UNRESOLVED]
        elif f == "仅异常":
            results = [r for r in results if self._is_exception(r)]
        query = self._search_input.text().strip().lower()
        if query:
            results = [r for r in results if self._matches_search(r, query)]
        return tuple(results)

    @staticmethod
    def _is_exception(result: CheckResult) -> bool:
        return (
            result.status in (CheckStatus.MISSING, CheckStatus.STRUCK_OUT)
            or result.resolution is Resolution.UNRESOLVED
            or (
                result.status is CheckStatus.CONFIGURED
                and (
                    result.comparison_state is ComparisonState.DIFFERENT
                    or bool(result.review_reasons)
                )
            )
        )

    @staticmethod
    def _matches_search(result: CheckResult, query: str) -> bool:
        item = result.check_item
        haystack = " ".join(
            (item.code, item.name, item.category, item.expected_description)
        ).lower()
        return query in haystack

    # --- result detail ------------------------------------------------------

    def _on_result_selected(
        self, current: QListWidgetItem | None, previous: QListWidgetItem | None
    ) -> None:
        if self._close_requested or current is None:
            return
        self._style_row_selection(current, previous)
        result = current.data(Qt.ItemDataRole.UserRole)
        if isinstance(result, CheckResult):
            self._show_detail(result)

    @staticmethod
    def _status_text(result: CheckResult) -> str:
        if result.resolution is Resolution.UNRESOLVED:
            return "待人工核查"
        if result.status is CheckStatus.CONFIGURED:
            return "已配置"
        if result.status is CheckStatus.MISSING:
            return "未配置"
        if result.status is CheckStatus.STRUCK_OUT:
            return "已划除"
        return "未知"

    def _show_detail(self, result: CheckResult) -> None:
        self._detail_result = result
        self._show_evidence_hits = False
        self._evidence_index = next(
            (
                i
                for i, evidence in enumerate(result.evidence)
                if evidence.evidence_id == result.primary_evidence_id
            ),
            0,
        )
        self._render_detail()

    def _select_evidence(self, index: int) -> None:
        if self._detail_result is None:
            return
        if 0 <= index < len(self._detail_result.evidence):
            self._evidence_index = index
            self._render_detail()

    def _on_evidence_anchor(self, url: QUrl) -> None:
        scheme, _, value = url.toString().partition(":")
        if scheme == "evidence-details" and value == "toggle":
            scrollbar = self._detail_view.verticalScrollBar()
            position = scrollbar.value()
            self._show_evidence_hits = not self._show_evidence_hits
            self._render_detail()
            scrollbar.setValue(position)
        elif scheme in ("evidence", "evidence-location") and value.isdigit():
            if scheme == "evidence-location":
                self._show_evidence_hits = False
            self._select_evidence(int(value))

    def _evidence_locations_html(self, evidence: tuple[MatchEvidence, ...]) -> str:
        groups = _evidence_location_groups(evidence)
        representatives = [
            max(
                group,
                key=lambda i: (
                    evidence[i].match_type is MatchType.TABLE_DESCRIPTION,
                    evidence[i].comparison_state is ComparisonState.SAME,
                    evidence[i].comparison_state is ComparisonState.DIFFERENT,
                    evidence[i].match_type is not MatchType.EXPECTED_DESCRIPTION,
                ),
            )
            for group in groups
        ]
        locations: list[tuple[list[int], int]] = []
        locator_hits: list[tuple[list[int], int]] = []
        for group, index in zip(groups, representatives, strict=True):
            entry = evidence[index]
            if (
                entry.match_type is MatchType.EXPECTED_DESCRIPTION
                or entry.comparison_blocker == "function-table-locator"
            ):
                locator_hits.append((group, index))
            else:
                locations.append((group, index))
        entries = [evidence[i] for _, i in locations]
        totals = (
            ("完整匹配", sum(e.comparison_state is ComparisonState.SAME for e in entries)),
            ("描述有差异", sum(e.comparison_state is ComparisonState.DIFFERENT for e in entries)),
            ("已划除", sum(e.strike_coverage is StrikeCoverage.FULL for e in entries)),
        )
        summary = [f"相关位置 {len(locations)} 处"]
        summary.extend(f"{label} {count} 处" for label, count in totals if count)
        rows = ["<tr><th>位置</th><th>原文状态</th><th>本处比较</th></tr>"]
        for row_index, (group, index) in enumerate(locations + locator_hits):
            if row_index == len(locations):
                rows.append(f'<tr><th colspan="3">定位与候选 {len(locator_hits)} 处</th></tr>')
            entry = evidence[index]
            location = html.escape(format_location(entry.location))
            strike = _OCCURRENCE_STRIKE_LABELS[entry.strike_coverage]
            if entry.strike_coverage is StrikeCoverage.NONE:
                if entry.ambiguous or entry.match_type is MatchType.EXPECTED_DESCRIPTION:
                    strike = "待确认归属"
                elif entry.comparison_blocker == "function-table-locator":
                    strike = "仅用于定位"
            comparison = _occurrence_comparison(entry)
            if entry.conflicting_parameters:
                values = html.escape("、".join(entry.conflicting_parameters))
                comparison += f"<br>参数不一致（{values}）"
            current = self._evidence_index in group
            row_style = f' bgcolor="{style.CONTEXT_CURRENT}"' if current else ""
            rows.append(
                f"<tr{row_style}>"
                f'<td><a href="evidence-location:{index}">{location}</a></td>'
                f"<td>{strike}</td><td>{comparison}</td></tr>"
            )
            if current and len(group) > 1:
                toggle = (
                    "收起本处命中记录"
                    if self._show_evidence_hits
                    else f"展开本处 {len(group)} 条命中记录"
                )
                hit_details = f'<a href="evidence-details:toggle">{toggle}</a>'
                if self._show_evidence_hits:
                    links = " · ".join(
                        f'<a href="evidence:{i}">{_MATCH_TYPE_LABELS[evidence[i].match_type]}</a>'
                        for i in group
                    )
                    hit_details += f"<br>{links}"
                rows.append(f'<tr><td colspan="3">{hit_details}</td></tr>')
        return (
            f"<p>{' · '.join(summary)}</p>"
            '<table width="100%" cellspacing="0" cellpadding="5" border="1">'
            + "".join(rows)
            + "</table>"
        )

    def _render_detail(self) -> None:
        """Render the selected result as the prototype .detail-pane.

        Show the overall result, the selected source comparison, the
        occurrence list and the original source context.
        """
        result = self._detail_result
        if result is None:
            return
        item = result.check_item
        evidence = result.evidence
        selected = (
            evidence[self._evidence_index] if 0 <= self._evidence_index < len(evidence) else None
        )
        comparison_source = selected.description_source_text if selected is not None else ""
        source_html = _multiline_html(comparison_source)
        blocks = self._document.blocks if self._document is not None else ()
        source_index = None
        if selected is not None:
            source_index = next(
                (i for i, block in enumerate(blocks) if block.location == selected.location), None
            )
        actual_text = selected.requirement_text if selected is not None else ""
        if selected is not None and (
            selected.match_type is MatchType.TABLE_DESCRIPTION
            or selected.comparison_state is ComparisonState.SAME
        ):
            actual_text = comparison_source
        show_difference = (
            selected is not None and selected.comparison_state is ComparisonState.DIFFERENT
        )
        match_method = (
            _MATCH_TYPE_LABELS.get(selected.match_type, "") if selected is not None else ""
        )
        comparison_text = _COMPARISON_LABELS.get(result.comparison_state, "未比较描述")
        status_text = self._status_text(result)
        status_color = style.STATUS_COLORS.get(status_text, style.MUTED)

        # .detail-title — name and code/category on the left, status right.
        code_line = html.escape(item.code)
        if item.category:
            code_line += f" / {html.escape(item.category)}"
        parts: list[str] = [
            '<table width="100%" cellspacing="0" cellpadding="0" border="0"><tr>'
            f'<td valign="top"><h3>{html.escape(item.name)}</h3>'
            f'<p style="color: {style.MUTED}; font-size: 12px">{code_line}</p></td>'
            '<td width="25%" align="right" valign="top">'
            "<p><b>"
            f'<span style="color: {status_color}; font-size: 13px">{status_text}</span>'
            "</b></p>"
            "</td></tr></table>"
        ]

        parts.append(f'<p style="color: {style.MUTED}">总体描述比较 · <b>{comparison_text}</b></p>')
        if selected is not None:
            parts.append(
                f"<p>当前所选位置 · <b>{_occurrence_comparison(selected)}</b> · {match_method}</p>"
            )

        # .comparison — expected vs actual side by side.
        expected_cell = (
            f'<p style="color: {style.MUTED}; font-size: 12px"><b>预期要求 · 检查基准</b></p>'
            f"<p>期望描述：{_multiline_html(item.expected_description)}</p>"
        )
        if selected is not None and selected.strike_coverage is StrikeCoverage.PARTIAL:
            start, end = selected.requirement_span
            original = _multiline_html(selected.raw_text[start:end])
            if source_index is not None:
                original = _format_block_with_highlight(
                    blocks[source_index], None, source_span=selected.requirement_span
                )
            for paragraph in selected.additional_cell_paragraphs:
                original += "<br>"
                if paragraph.text or paragraph.text_gaps:
                    original += _format_block_with_highlight(paragraph, None)
            label = "文档原文"
            if selected.comparison_blocker == "function-table-locator":
                label = "定位原文"
            elif selected.match_type is MatchType.EXPECTED_DESCRIPTION:
                label = "候选原文"
            actual_body = f'<p style="white-space: pre-wrap">{label}：{original}</p>'
            if selected.active_description_spans:
                actual_body += f"<p>有效描述：{source_html}</p>"
        elif show_difference:
            actual_body = f"<p>实际描述：{source_html}</p>"
        elif selected is not None and selected.comparison_blocker == "function-table-locator":
            actual_body = f"<p>定位原文：{source_html}</p>"
        elif selected is not None and selected.match_type is MatchType.EXPECTED_DESCRIPTION:
            actual_body = f"<p>候选原文：{source_html}</p>"
        elif (
            result.status is not CheckStatus.STRUCK_OUT
            and selected is not None
            and selected.strike_coverage is StrikeCoverage.FULL
        ):
            actual_body = f"<p>已划除条款：<s>{source_html}</s></p>"
        elif result.status is CheckStatus.MISSING:
            actual_body = (
                "<p>在已检查范围内未找到匹配证据。</p><p>请人工确认文档是否使用了其他表述。</p>"
            )
        elif actual_text:
            if result.status is CheckStatus.STRUCK_OUT:
                actual_body = f"<p>实际需求：<s>{_multiline_html(actual_text)}</s></p>"
            else:
                actual_body = f"<p>实际需求：{_multiline_html(actual_text)}</p>"
        else:
            actual_body = "<p>无证据内容可显示。</p>"
        actual_cell = (
            f'<p style="color: {style.MUTED}; font-size: 12px"><b>实际内容 · 检测文档</b></p>'
            f"{actual_body}"
        )
        parts.append(
            '<table width="100%" cellspacing="0" cellpadding="15" border="1"><tr>'
            f'<td width="50%" valign="top">{expected_cell}</td>'
            f'<td width="50%" valign="top" bgcolor="{style.PANEL_TINT}">{actual_cell}</td>'
            "</tr></table>"
        )

        # .diff-banner — where the two descriptions differ, in place.
        if show_difference:
            parts.append(
                '<table width="100%" cellspacing="0" cellpadding="10" border="0"><tr>'
                f'<td bgcolor="{style.WARNING_BG}"><b>差异详情：</b>'
                f"{_description_diff_html(item.expected_description, comparison_source)}"
                "<br>功能已出现但描述不同，请人工核实订单要求。</td></tr></table>"
            )

        if result.comparison_reason:
            reason_text = _COMPARISON_REASON_LABELS.get(
                result.comparison_reason, result.comparison_reason
            )
            parts.append(
                f'<p style="color: {style.MUTED}">比较原因：{html.escape(reason_text)}</p>'
            )
        if result.review_reasons:
            reasons = "".join(
                f"<li>{html.escape(_REASON_LABELS.get(r, r))}</li>" for r in result.review_reasons
            )
            label = "核查原因" if result.resolution is Resolution.UNRESOLVED else "核查提醒"
            parts.append(f"<p>{label}：</p><ul>{reasons}</ul>")

        # .evidence — source locations with independently evaluated comparisons.
        parts.append("<p><b>匹配证据</b></p>")
        if result.status is CheckStatus.MISSING:
            parts.append(
                "<p>未配置是检测结果，不代表已确认无需配置。</p>"
                f'<p style="color: {style.MUTED}">没有匹配证据，因此不显示虚构的原文位置。</p>'
            )
        elif evidence:
            parts.append(self._evidence_locations_html(evidence))
            if selected is not None:
                parts.append(f"<p>位置：{html.escape(format_location(selected.location))}</p>")
            parts.append(
                f'<p style="color: {style.MUTED}; font-size: 12px">'
                "匹配方式不等于工程结论，请人工核实。</p>"
            )

        if (
            selected is not None
            and source_index is not None
            and result.status is not CheckStatus.MISSING
        ):
            parts.append(self._source_context_html(selected, source_index))

        self._detail_view.setHtml("".join(parts))

    def _source_context_html(self, evidence: MatchEvidence, idx: int) -> str:
        """Rebuild the prototype .context block from the current document.

        Show the preceding and following blocks around the highlighted
        source paragraph(s), under a 原文上下文 heading that
        repeats the caveat: this is a reconstructed excerpt, not a Word page
        rendering.
        """
        if self._document is None:
            return ""
        blocks = self._document.blocks
        span = evidence.requirement_span
        current = blocks[idx]
        parts = [
            "<p><b>原文上下文</b>　"
            f'<span style="color: {style.MUTED}; font-size: 12px">'
            f"{html.escape(format_location(current.location))} · 重建摘录，非 Word 页面</span></p>"
        ]
        rows: list[str] = []
        if idx > 0:
            prev = blocks[idx - 1]
            rows.append(
                f"<td><p"
                f' style="color: {style.MUTED}; font-size: 11px">上一段 · '
                f"{html.escape(format_location(prev.location))}</p>"
                f'<p style="white-space: pre-wrap">'
                f"{_format_block_with_highlight(prev, None)}</p></td>"
            )
        rows.append(
            f'<td bgcolor="{style.CONTEXT_CURRENT}">'
            f'<p style="color: {style.MUTED}; font-size: 11px">当前 · 匹配位置</p>'
            f'<p style="white-space: pre-wrap">'
            f"{_format_block_with_highlight(current, span)}</p></td>"
        )
        for paragraph in evidence.additional_cell_paragraphs:
            rows.append(
                f'<td bgcolor="{style.CONTEXT_CURRENT}">'
                f'<p style="color: {style.MUTED}; font-size: 11px">匹配位置 · '
                f"{html.escape(format_location(paragraph.location))}</p>"
                f'<p style="white-space: pre-wrap">'
                f"{_format_block_with_highlight(paragraph, (0, len(paragraph.text)))}</p></td>"
            )
        next_index = idx + len(evidence.additional_cell_paragraphs) + 1
        if next_index < len(blocks):
            nxt = blocks[next_index]
            rows.append(
                f"<td><p"
                f' style="color: {style.MUTED}; font-size: 11px">下一段 · '
                f"{html.escape(format_location(nxt.location))}</p>"
                f'<p style="white-space: pre-wrap">'
                f"{_format_block_with_highlight(nxt, None)}</p></td>"
            )
        parts.append(
            '<table width="100%" cellspacing="0" cellpadding="10" border="1"><tr>'
            + "</tr><tr>".join(rows)
            + "</tr></table>"
        )
        return "".join(parts)

    def _update_summary(self) -> None:
        """Refresh the summary cards; hide them whenever results are cleared.

        Called after every results transition — completion shows current
        counts, and every path that empties ``_results`` (new run,
        cancellation, failure, baseline change, new document, import
        failure) must hide stale counts: a stale background completion may
        never restore them.
        """
        if not self._results:
            self._summary_cards_row.setVisible(False)
            return
        s = self._compute_summary(self._results)
        for key, value in (
            ("total", s.total),
            ("configured", s.configured),
            ("missing", s.missing),
            ("struck_out", s.struck_out),
            ("unresolved", s.unresolved),
            ("different", s.different),
        ):
            self._summary_card_values[key].setText(str(value))
        self._summary_cards_row.setVisible(True)

    def cancel_verification(self) -> None:
        """Mark the run cancelled; results stay empty, never completed."""
        self._state = UiState.CANCELLED
        self._results = ()
        self._update_summary()
        self._set_doc_state("已取消核查 — 可重新核查")
        self._update_actions()

    def fail_verification(self, message: str) -> None:
        """Mark the run failed; results stay empty, never completed."""
        self._state = UiState.FAILED
        self._results = ()
        self._update_summary()
        self._set_doc_state("核查失败")
        self.statusBar().showMessage(f"核查失败：{message}")
        self._update_actions()

    # --- action enablement --------------------------------------------------

    def _update_actions(self) -> None:
        s = self._state
        idle_for_ui = s not in (UiState.IMPORTING, UiState.VERIFYING)
        self._import_button.setEnabled(idle_for_ui)
        self._empty_import_button.setEnabled(idle_for_ui)
        self._run_button.setEnabled(self._can_run())
        # Cancel only applies to verification; import has no cooperative cancel.
        self._cancel_button.setEnabled(s is UiState.VERIFYING)
        # The management section is available whenever no background work is
        # running (same rule the former modal entry button carried).
        self._nav_tabs.setTabEnabled(1, idle_for_ui and not self._market_unavailable)
        self._market_selector.setEnabled(
            s is not UiState.IMPORTING and not self._market_unavailable
        )
        self._market_reload.setEnabled(
            self._market_selector.isEnabled() and not self._retired_draft
        )
        self._manage_markets_button.setEnabled(
            self._catalog_enabled and s is not UiState.IMPORTING and not self._market_unavailable
        )
        self._legacy_resume.setEnabled(self._legacy_available and not self._has_pending_draft())
        self._update_market_scope()
        # Empty import state vs the review work area. A first import keeps
        # the empty card visible (with a busy document bar); an import
        # failure must show its reason in the detail view instead.
        show_empty = self._document is None and s is not UiState.FAILED
        self._workspace_stack.setCurrentIndex(0 if show_empty else 1)

    def _can_run(self) -> bool:
        return (
            self._document is not None
            and self._state in (UiState.READY, UiState.COMPLETED, UiState.CANCELLED, UiState.FAILED)
            and not self._has_pending_draft()
            and not self._retired_draft
            and not self._market_unavailable
            and not self._market_reload_required
            and (self._market is None or self._market_baseline is not None)
            and any(item.enabled for item in self._check_items)
        )

    def _update_market_scope(self) -> None:
        show_scope = (
            self._market is not None
            and self._document is not None
            and self._state not in (UiState.IMPORTING, UiState.VERIFYING, UiState.COMPLETED)
        )
        self._scope_panel.setVisible(show_scope)
        if self._market is None or not show_scope:
            return
        items = [f"{item.code} · {item.name}" for item in self._check_items if item.enabled]
        count = f"{len(items)} 项"
        if self._retired_draft:
            items = ["当前市场已移除。请保留所需草稿内容，然后切换到可用市场。"]
        elif self._market_reload_required:
            count = "待确认"
            items = ["请重新加载基准，确认核查范围后再核查。"]
        elif self._has_pending_draft():
            items.insert(0, "当前市场有未保存的更改，请保存后再核查。")
        elif not items:
            items.append("当前市场没有启用的检查项。")
        summary = f"{self._market_names[self._market]}市场 · {count}"
        self._scope_summary.setToolTip(summary)
        self._scope_summary.setText(
            self._scope_summary.fontMetrics().elidedText(summary, Qt.TextElideMode.ElideMiddle, 240)
        )
        contents = "\n".join(items)
        if contents != self._scope_label.text():
            self._scope_label.setText(contents)
            lines = 2 if len(items) <= 2 else 3
            self._scope_scroll.setMaximumHeight(
                lines * self._scope_label.fontMetrics().lineSpacing()
            )
            self._scope_scroll.verticalScrollBar().setValue(0)

    def _set_doc_state(self, text: str) -> None:
        """Update the document-bar run-state line (导入/核查 lifecycle)."""
        self._showing_market_switch = False
        # Keep a mirrored run message current without replacing newer feedback
        # about market data, saving a checklist or recovering a baseline.
        previous = self._doc_state_label.text()
        if previous and self.statusBar().currentMessage() == previous:
            self.statusBar().showMessage(text)
        self._doc_state_label.setText(text)

    # --- background import --------------------------------------------------

    def _on_import_clicked(self) -> None:
        path, _selected_filter = QFileDialog.getOpenFileName(
            self, "选择 DOCX 文件", "", "Word 文档 (*.docx)"
        )
        if not path:
            return
        self._start_import(path)

    def _start_import(self, path: str) -> None:
        """Run import off the UI thread; stale completions are discarded."""
        self._op_generation += 1
        generation = self._op_generation
        self._state = UiState.IMPORTING
        if self._cancel_event is not None:
            self._cancel_event.set()
        self._clear_import_context()
        self._doc_name_label.setText(Path(path).name)
        self._progress.setVisible(True)
        self._set_doc_state("正在导入…")
        self.statusBar().showMessage("正在读取文档…")
        self._update_actions()

        thread = QThread()
        worker = ImportWorker(path, generation)
        self._thread = thread
        self._worker = worker
        self._wire_worker(thread, worker, generation, self._on_import_finished)
        thread.start()

    def _wire_worker(
        self,
        thread: QThread,
        worker: ImportWorker | VerificationWorker,
        generation: int,
        finished_handler: Callable[..., bool],
    ) -> None:
        """Connect a worker to its thread with stable captured references.

        All ``thread.finished`` handlers capture the specific ``thread``/
        ``worker`` locals so a stale operation's cleanup never touches the
        current operation's objects. The thread is also registered by
        generation so handlers can quit exactly their own thread.
        """
        self._thread_for_generation[generation] = thread
        self._worker_for_thread[thread] = worker
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(finished_handler)
        worker.failed.connect(self._on_worker_failed)
        # quit() is thread-safe; use DirectConnection so the worker thread
        # stops its own event loop without waiting for the UI thread.
        worker.finished.connect(thread.quit, Qt.ConnectionType.DirectConnection)
        worker.failed.connect(thread.quit, Qt.ConnectionType.DirectConnection)
        # Deleting a PySide worker here can enter Python's disconnectNotify
        # while holding a Qt connection lock needed by GUI result rendering.
        # Move it back from its own thread and destroy it on the GUI thread.
        thread.finished.connect(worker.return_to_owner, Qt.ConnectionType.DirectConnection)
        thread.finished.connect(
            lambda t=thread: self._on_thread_finished(t), Qt.ConnectionType.QueuedConnection
        )
        self._active_threads.append(thread)

    def _on_thread_finished(self, thread: QThread) -> None:
        """Remove exactly the thread that finished from every ownership
        structure, by identity so stale-generation handlers can't block cleanup.

        ``QThread.finished`` is emitted just *before* the OS thread terminates,
        so this queued handler can run while the thread is still executing its
        final instructions. Check the join without blocking the GUI. Keep
        both objects owned until it succeeds. Destroying a still-terminating
        QThread can fast-fail the whole process on Windows (0xC0000409).

        After cleanup, if a deferred close is pending and no threads remain,
        schedule a non-reentrant close retry on the UI event loop.
        """
        if thread not in self._active_threads:
            return
        if not thread.wait(0):
            QTimer.singleShot(1, lambda: self._on_thread_finished(thread))
            return
        # The parentless Python-owned worker now has GUI affinity. Release
        # our final reference here, after its native thread has stopped.
        self._worker_for_thread.pop(thread, None)
        self._active_threads.remove(thread)
        thread.deleteLater()
        # Clean thread_for_generation by identity in case the generation-based
        # pop was already consumed by a stale handler path.
        dead = [g for g, t in self._thread_for_generation.items() if t is thread]
        for g in dead:
            self._thread_for_generation.pop(g, None)
        if self._close_requested and not self._active_threads:
            # Non-reentrant: don't call self.close() directly from inside a
            # signal handler that itself is fired from QThread.finished.
            QTimer.singleShot(0, self.close)

    def _finish_operation(self, generation: int) -> None:
        """Quit and forget the thread owned by one operation generation.

        Safe for both current and stale completions: only the thread registered
        for ``generation`` is quit, and ``self._thread``/``self._worker`` are
        cleared only when they still refer to this operation.
        Worker lifetime remains owned by _worker_for_thread until the
        corresponding thread has fully terminated.
        """
        thread = self._thread_for_generation.pop(generation, None)
        if thread is not None:
            thread.quit()
        if self._thread is thread:
            self._thread = None
            self._worker = None

    def _on_import_finished(self, outcome: Document | ImportFailure, generation: int) -> bool:
        """Apply the import outcome only if its generation is still current."""
        self._finish_operation(generation)
        if self._close_requested or generation != self._op_generation:
            return False
        self._progress.setVisible(False)
        self.show_import_outcome(outcome)
        return True

    def show_import_outcome(self, outcome: Document | ImportFailure) -> None:
        """Display an import outcome; parsing happens outside this window."""
        from design_requirement_checker.application import ImportFailure

        if isinstance(outcome, ImportFailure):
            self._show_failure(outcome)
        else:
            self.set_document(outcome)

    # --- background verification -------------------------------------------

    @application.market_access_without_wait()
    def _on_run_clicked(self) -> None:
        if not self._can_run() or not self._confirm_verification_baseline():
            return
        assert self._document is not None
        generation = self.start_verification()
        scope = self._snapshot_verification_scope(self._document, generation)
        self._verification_scope = scope
        self._cancel_event = threading.Event()
        self._progress.setVisible(True)
        self.statusBar().showMessage("正在核查…")

        thread = QThread()
        worker = VerificationWorker(
            self._document, scope.enabled_items, self._cancel_event, generation
        )
        self._thread = thread
        self._worker = worker
        self._wire_worker(thread, worker, generation, self._on_verification_finished)
        thread.start()

    def _on_cancel_clicked(self) -> None:
        if self._cancel_event is not None:
            self._cancel_event.set()

    def _on_manage_clicked(self) -> None:
        """Activate the checklist management section (nav tab).

        The embedded page keeps its candidate working copy across tab
        switches; it calls into :meth:`_save_baseline_snapshot` on 保存基准
        and publishes only through that handler. Validation errors, declined
        warnings, persistence failures and declined destructive-recovery
        confirmations all leave the candidate intact — a failed save never
        silently discards edits. Only a successful save publishes the draft. A failed scope
        check invalidates the previous review. Leaving the section (返回文档核查)
        never saves.
        """
        self._sync_management_page()
        self._nav_tabs.setCurrentIndex(1)

    @application.market_access_without_wait()
    def _save_baseline_snapshot(self, new_items: tuple[CheckItem, ...]) -> bool:
        """Validate → confirm → persist → publish one candidate snapshot.

        Returns True only when the snapshot was persisted and published.
        Failure retains the editor and loaded baseline. A conflicting or
        unconfirmed market scope requires a fresh review.
        """
        from design_requirement_checker.application import save_baseline_to, validate_baseline
        from design_requirement_checker.baseline_store import (
            UnsupportedBaselineSchemaError,
            default_path,
        )

        if self._retired_draft:
            QMessageBox.critical(self, "无法保存", "原市场已移除，草稿仍保留在本窗口。")
            return False
        if self._market_unavailable:
            return False
        validation = validate_baseline(new_items)

        # --- Validation errors block save entirely ---
        if validation.errors:
            msg = "；".join(e.message for e in validation.errors)
            QMessageBox.critical(
                self,
                "检查基准无法保存",
                f"存在硬错误必须修复后才能保存：\n{msg}",
            )
            self.statusBar().showMessage("基准校验未通过 — 未保存")
            return False

        # --- Warnings are visible but do not block ---
        if validation.warnings:
            warn_text = "\n".join(f"· {w.message}" for w in validation.warnings)
            reply = QMessageBox.warning(
                self,
                "基准存在警告",
                f"以下警告不会阻止保存，但建议人工复核：\n\n{warn_text}\n\n仍要保存吗？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                self.statusBar().showMessage("已取消保存")
                return False

        # --- Destructive replacement over a damaged primary is explicit ---
        if self._baseline_load_state == "load-error":
            reply = QMessageBox.question(
                self,
                "确认替换损坏的基准",
                "当前基准无法读取。\n继续保存将创建新的基准并替换损坏的主文件。\n是否继续？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                self.statusBar().showMessage("已取消保存")
                return False

        # --- Persist first; only after success do we publish ---
        try:
            import uuid

            if self._market is not None:
                if self._market_baseline is None:
                    raise ValueError("请先重新加载当前市场的基准。")
                baseline_id = application.save_market_baseline(
                    self._market,
                    new_items,
                    replace_damaged=self._baseline_load_state == "load-error",
                    expected=self._market_baseline,
                )
                self._market_baseline = BaselineLoadResult(new_items, baseline_id, "primary", None)
                self._market_reload_required = False
            else:
                baseline_id = self._baseline_id or uuid.uuid4().hex
                save_baseline_to(default_path(), new_items, baseline_id)
        except (
            application.MarketLockBusy,
            application.MarketBaselineSnapshotUnconfirmed,
            application.MarketBaselineConflict,
        ) as exc:
            changed = isinstance(exc, application.MarketBaselineConflict)
            self._require_market_reload(changed=changed)
            if changed:
                title = "基准已变更"
                reason = "当前市场的已保存基准可能已被另一实例更改。"
            elif isinstance(exc, application.MarketLockBusy):
                title = "市场存储正被使用"
                reason = "无法确认已保存的基准，请稍后重试保存。"
            else:
                title = "无法确认基准文件状态"
                reason = "无法确认当前市场或基准。请在市场管理中确认市场仍可用，并检查文件权限。"
            dirty = self._has_pending_draft()
            if dirty:
                reason += "草稿仍保留在本窗口，请先记录要保留的编辑。"
            QMessageBox.critical(self, title, reason + "\n请点击「重新加载基准」。")
            action = "草稿未保存" if dirty else "请重新加载基准"
            self.statusBar().showMessage(f"{title} — {action}")
            return False
        except UnsupportedBaselineSchemaError:
            QMessageBox.critical(
                self,
                "基准版本不兼容",
                "现有基准文件由不兼容的较新版本创建，本版本不会覆盖该文件。\n"
                "请使用兼容版本打开，或先人工备份/移走该文件后再保存。",
            )
            self.statusBar().showMessage("基准版本不兼容 — 未保存")
            return False
        except (OSError, ValueError) as exc:
            reason = "基准读写权限不足" if isinstance(exc, PermissionError) else "磁盘写入错误"
            QMessageBox.critical(
                self,
                "基准保存失败",
                f"{reason}：{exc}\n\n请检查磁盘空间和主备文件权限后重试。草稿仍保留。",
            )
            self.statusBar().showMessage("基准保存失败 — 未变更")
            return False

        # --- Publish: mutate snapshot + invalidate stale results ---
        self.set_check_items(new_items, baseline_id)
        # A successful save installs a new primary: recovery/first-launch
        # conditions end here and the window operates from a normal baseline.
        if self._baseline_load_state in ("backup", "load-error", "no-baseline"):
            self._baseline_load_state = "normal"
            self.clear_baseline_banner()
        self.statusBar().showMessage("检查基准已保存 — 请重新核查以生成新结果")
        return True

    def set_check_items(
        self,
        items: tuple[CheckItem, ...],
        baseline_id: str = "",
    ) -> None:
        """Publish a new baseline snapshot and invalidate existing results.

        Called after a successful save (T5.8) or after startup load (T5.7).
        Increments the op generation so any in-flight verification workers
        are discarded on completion. Clears results + detail view but keeps
        the document and current state (READY if a document exists, EMPTY
        otherwise).
        """
        self._check_items = items
        if baseline_id:
            self._baseline_id = baseline_id
        self._nav_tabs.setTabText(1, self._management_tab_text())
        self._empty_caption.setText(self._empty_state_caption())
        self._invalidate_verification()
        self._update_actions()

    def _invalidate_verification(self) -> None:
        if self._state is not UiState.IMPORTING:
            self._op_generation += 1
            if self._cancel_event is not None:
                self._cancel_event.set()
            self._state = UiState.READY if self._document is not None else UiState.EMPTY
            self._progress.setVisible(False)
            if self._document is not None:
                self._set_doc_state("已导入 · 尚未核查")
        self._clear_verification_results()

    def _clear_verification_results(self) -> None:
        self._verification_scope = None
        self._results = ()
        self._update_summary()
        self._result_list.clear()
        self._visible_count_label.setText("")
        self._detail_result = None
        self._evidence_index = 0
        self._show_evidence_hits = False
        self._detail_view.clear()

    def _confirm_verification_baseline(self) -> bool:
        if self._retired_draft or self._market_unavailable or self._market_reload_required:
            return False
        if self._market is None:
            return True
        saved = self._market_baseline
        if saved is None:
            return False
        try:
            current = application.load_market_baseline(self._market)
        except application.MarketLockBusy:
            self._invalidate_verification()
            self.statusBar().showMessage("市场存储正被使用，请稍后重新核查")
            self._update_actions()
            return False
        if current == saved:
            return True
        self._require_market_reload(changed=current.ok and not current.snapshot_unconfirmed)
        return False

    def _require_market_reload(self, *, changed: bool = False) -> None:
        self._market_reload_required = True
        self._invalidate_verification()
        reason = "市场基准已变更" if changed else "无法确认市场基准"
        self._set_doc_state(f"{reason} · 需要重新加载")
        self.statusBar().showMessage("请重新加载当前市场的已保存基准")
        self._update_actions()

    def _snapshot_verification_scope(
        self, document: Document, generation: int
    ) -> _VerificationScope:
        return _VerificationScope(
            generation,
            self._market,
            document.document_id,
            tuple(item for item in self._check_items if item.enabled),
            self._market_baseline,
            RULE_REVISION,
        )

    def _is_current_verification(self, generation: int) -> bool:
        if self._document is None or generation != self._op_generation:
            return False
        scope = self._verification_scope
        return scope is None or scope == self._snapshot_verification_scope(
            self._document, generation
        )

    @application.market_access_without_wait()
    def _on_verification_finished(self, outcome: VerificationOutcome, generation: int) -> bool:
        """Apply a verification outcome only if it is still current.

        Stale outcomes (wrong generation or a document that is no longer
        current) are discarded. A cancelled run never carries results.
        """
        self._finish_operation(generation)
        if self._close_requested or not self._is_current_verification(generation):
            return False
        if self._document is None or outcome.document_id != self._document.document_id:
            return False
        cancel_requested = (
            self._verification_scope is not None
            and self._cancel_event is not None
            and self._cancel_event.is_set()
        )
        self._verification_scope = None
        self._progress.setVisible(False)
        if cancel_requested or outcome.state is VerificationState.CANCELLED:
            self.cancel_verification()
        elif outcome.state is VerificationState.COMPLETED:
            if not self._confirm_verification_baseline():
                return False
            self.complete_verification(generation, outcome.results)
        else:  # VerificationState.FAILED
            self.fail_verification("verification failed")
        return True

    def _on_worker_failed(self, category: str, detail: str, generation: int) -> bool:
        """Handle an unexpected worker exception; never shows partial results."""
        self._finish_operation(generation)
        if self._close_requested or generation != self._op_generation:
            return False
        if category == "verification-error":
            if not self._is_current_verification(generation):
                return False
            self._verification_scope = None
        self._progress.setVisible(False)
        if category == "import-error":
            self._state = UiState.FAILED
            self._clear_import_context()
            self._set_doc_state("导入失败")
            self._summary_label.setText("导入失败：出现意外错误")
            self._summary_label.setVisible(True)
            self._detail_view.setHtml(f"<p>无法读取所选文件：{html.escape(detail)}</p>")
            self.statusBar().showMessage("导入失败")
            self._update_actions()
        else:
            self.fail_verification(detail)
        return True

    def _show_document(self, document: Document) -> None:
        if document.coverage is Coverage.COMPLETE:
            coverage_text = "完全"
        else:
            coverage_text = f"受限（{len(document.warnings)} 项警告）"
        self._doc_name_label.setText(document.filename)
        self._set_doc_state("已导入 · 尚未核查")
        self._summary_label.setText(
            f"覆盖范围：{coverage_text}    ·    文本块：{len(document.blocks)}"
            f"    ·    指纹：{document.content_fingerprint[:12]}…"
        )
        self._summary_label.setVisible(True)
        if document.warnings:
            self._warnings_label.setText("检查范围受限：" + "、".join(document.warnings))
            self._warnings_label.setVisible(True)
        else:
            self._warnings_label.setText("")
            self._warnings_label.setVisible(False)
        self._detail_view.setHtml(format_blocks_html(document))
        self.statusBar().showMessage(
            f"已导入 {document.filename} · {len(document.blocks)} 个文本块"
            f" · 覆盖范围：{coverage_text}"
        )

    def _clear_import_context(self) -> None:
        self._document = None
        self._clear_verification_results()
        with QSignalBlocker(self._search_input):
            self._search_input.clear()
        self._set_filter("全部")
        self._summary_label.clear()
        self._summary_label.setVisible(False)
        self._warnings_label.clear()
        self._warnings_label.setVisible(False)

    def _show_failure(self, failure: ImportFailure) -> None:
        self._state = UiState.FAILED
        self._clear_import_context()
        self._doc_name_label.setText(failure.filename)
        self._set_doc_state("导入失败")
        self._summary_label.setText(f"导入失败：{failure.filename}")
        self._summary_label.setVisible(True)
        self._detail_view.setHtml(
            f"<p>无法读取所选文件（原因：{html.escape(failure.reason)}）。</p>"
            f"<p>{html.escape(failure.detail)}</p>"
        )
        self.statusBar().showMessage(f"导入失败：{failure.filename}")
        self._update_actions()
