"""Synthetic inputs and actions for benchmark.py. Never load a user's application data."""

from __future__ import annotations

import io
import sys
from collections.abc import Callable
from dataclasses import dataclass, replace
from hashlib import sha256
from threading import Event
from time import perf_counter_ns
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from design_requirement_checker import application, docx_adapter
from design_requirement_checker.domain import (
    BlockType,
    CheckItem,
    CheckItemAlias,
    CheckStatus,
    ComparisonState,
    Coverage,
    Document,
    DocumentBlock,
    Market,
    TableCellCoordinates,
)


@dataclass(frozen=True)
class Case:
    operation: str
    blocks: int
    items: int
    runs: int = 1
    hits: int = 2
    aliases: int = 0
    shared_gn: bool = False


CASES = {
    "parse-800": Case("parse", 800, 60),
    "parse-3000": Case("parse", 3000, 100),
    "parse-3000x5": Case("parse", 3000, 100, runs=5),
    "verify-800": Case("verify", 800, 60),
    "verify-3000": Case("verify", 3000, 100),
    "verify-aliases": Case("verify", 3000, 100, aliases=2),
    "verify-gn": Case("verify", 3000, 100, hits=103, shared_gn=True),
    "filter-100": Case("filter", 800, 100),
    "filter-300": Case("filter", 800, 300),
    "search-100": Case("search", 800, 100),
    "search-300": Case("search", 800, 300),
    "toggle-100": Case("toggle", 800, 100),
    "toggle-300": Case("toggle", 800, 300),
    "occurrence": Case("occurrence", 500, 1, hits=300),
}


_SHARED_DESCRIPTION = "收到有效信号后延时2s允许输出"


def _add_gn_tables(blocks: list[DocumentBlock], items: tuple[CheckItem, ...]) -> None:
    """Each section has two distinct locators and one shared description."""
    from s6_probe import make_block

    step = len(blocks) // len(items)
    if step < 5:
        raise ValueError("Each GN section requires a heading and four cells")
    for i, item in enumerate(items):
        start = i * step
        blocks[start] = make_block(start, [(f"GN{i + 1}：{item.name}", False)])
        cells = ("名称", "功能描述", item.detection_phrase, _SHARED_DESCRIPTION)
        for offset, text in enumerate(cells):
            row, column = divmod(offset, 2)
            block = make_block(0, [(text, False)])
            location = replace(
                block.location,
                block_id=f"t{i}:r{row}:c{column}:p0",
                block_type=BlockType.TABLE_CELL_PARAGRAPH,
                part="table-cell",
                cell=TableCellCoordinates(i, row, column),
            )
            blocks[start + offset + 1] = DocumentBlock(
                location.block_id, location.block_type, text, block.runs, location
            )


def scale_fixture(case: Case) -> tuple[Document, tuple[CheckItem, ...]]:
    from s6_probe import generate_scale_document

    seeds, blocks = generate_scale_document(
        case.blocks, case.items, 0 if case.shared_gn else case.hits
    )
    items = tuple(
        CheckItem(
            item_id=seed.item_id,
            code=f"DC-{j + 1:03}",
            name=f"延时功能{j:03}控制",
            category="电气控制",
            detection_phrase=seed.detection_phrase,
            expected_description=(
                _SHARED_DESCRIPTION if case.shared_gn else seed.expected_description
            ),
            aliases=tuple(
                CheckItemAlias(f"a-{j}-{k}", f"设置第{j}项延迟{k}秒") for k in range(case.aliases)
            ),
        )
        for j, seed in enumerate(seeds)
    )
    if len(items) != case.items or len(blocks) != case.blocks:
        raise ValueError("Synthetic generator returned the wrong dimensions")
    if case.shared_gn:
        _add_gn_tables(blocks, items)
    fingerprint = sha256(repr(blocks).encode()).hexdigest()
    return Document(
        blocks[0].location.document_id, "scale.docx", fingerprint, tuple(blocks), Coverage.COMPLETE
    ), items


@dataclass(frozen=True)
class MemoryDocx:
    """Only the read_bytes and name surface of Path used by the adapter."""

    data: bytes
    name: str = "scale.docx"

    def read_bytes(self) -> bytes:
        return self.data


def serialize_docx(document: Document, runs: int) -> MemoryDocx:
    from docx import Document as WordDocument

    word = WordDocument()
    for block in document.blocks:
        paragraph = word.add_paragraph()
        n = len(block.text)
        for i in range(runs):
            paragraph.add_run(block.text[i * n // runs : (i + 1) * n // runs])
    raw = io.BytesIO()
    word.save(raw)
    # python-docx timestamps ZIP entries at save time. Freeze those for paired runs.
    normalized = io.BytesIO()
    with ZipFile(raw) as source, ZipFile(normalized, "w") as target:
        for name in sorted(source.namelist()):
            target.writestr(ZipInfo(name), source.read(name), compress_type=ZIP_DEFLATED)
    return MemoryDocx(normalized.getvalue())


def check_results(case: Case, outcome: application.VerificationOutcome) -> None:
    if (
        outcome.state is not application.VerificationState.COMPLETED
        or len(outcome.results) != case.items
    ):
        raise ValueError("Unexpected verification state or result count")
    comparison = ComparisonState.SAME if case.shared_gn else ComparisonState.DIFFERENT
    for i, result in enumerate(outcome.results):
        if (
            result.check_item.item_id != f"item-{i}"
            or result.status is not CheckStatus.CONFIGURED
            or result.comparison_state is not comparison
            or len(result.evidence) != case.hits
        ):
            raise ValueError(f"Unexpected result or evidence for item {i}")


def measure(iterations: int, action: Callable, check: Callable) -> tuple[list[float], object]:
    """Warm once, time the action only, validate outside the timed region."""
    samples = []
    for index in range(iterations + 1):
        start = perf_counter_ns()
        result = action(index)
        elapsed = perf_counter_ns() - start
        check(index, result)
        if index:
            samples.append(elapsed / 1e6)
        if index == iterations:
            return samples, result
        del result
    raise ValueError("Negative iteration count")


def _ui_samples(case, iterations, document, items, outcome):
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtGui import QFontInfo
    from PySide6.QtWidgets import QApplication, QPushButton

    from design_requirement_checker.ui.main_window import MainWindow
    from design_requirement_checker.ui.style import apply_app_style

    def drain():
        for _ in range(3):
            app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    app = QApplication.instance() or QApplication([])
    apply_app_style(app)
    window = MainWindow(items, "synthetic", market=Market.UK)
    window.show()
    page = window._management_page
    if case.operation == "toggle":
        window._nav_tabs.setCurrentIndex(1)
    else:
        window.set_document(document)
        if not window.complete_verification(window.start_verification(), outcome.results):
            raise ValueError("Stale synthetic verification")
        window._search_input.clear()
    drain()
    if (window.width(), window.height()) != (1440, 900):
        raise ValueError("Unexpected benchmark window size")
    environment = {
        "backend": app.platformName(),
        "font": QFontInfo(app.font()).family(),
        "font_pt": app.font().pointSizeF(),
        "dpi": window.logicalDpiX(),
        "scale": window.devicePixelRatioF(),
        "window": [window.width(), window.height()],
    }

    def act(index):
        if case.operation == "filter":
            window._filter_buttons["仅异常"].click()
        elif case.operation == "search":
            window._search_input.setText("" if index % 2 else "延时功能00")
        elif case.operation == "toggle":
            widget = page._table.cellWidget(1, page._table.columnCount() - 1)
            next(
                b for b in widget.findChildren(QPushButton) if b.text() in {"启用", "禁用"}
            ).click()
        elif case.operation == "occurrence":
            window._select_evidence((index + 1) % case.hits)
        else:
            raise ValueError(case.operation)
        drain()

    def check(index, _):
        if case.operation == "toggle":
            current = page.current_items()
            valid = (
                len(current) == case.items
                and current[1].item_id == items[1].item_id
                and current[1].enabled == bool(index % 2)
            )
        elif case.operation == "occurrence":
            valid = window._evidence_index == (index + 1) % case.hits
        else:
            count = 10 if case.operation == "search" and not index % 2 else case.items
            valid = window._result_list.model().rowCount() == count
            if case.operation == "filter":
                valid = valid and window._current_filter == "仅异常"
        if not valid:
            raise ValueError(f"Unexpected {case.operation} state at iteration {index}")

    try:
        samples, _ = measure(iterations, act, check)
        return samples, environment
    finally:
        # No workers or saves. Do not open the unsaved-draft prompt.
        window.hide()
        window.deleteLater()
        drain()


def peak_bytes() -> int:
    """Process high-water RSS including native allocations."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("page_faults", wintypes.DWORD),
                ("peak_working_set", ctypes.c_size_t),
                ("remaining", ctypes.c_size_t * 7),
            ]

        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        current = ctypes.windll.kernel32.GetCurrentProcess
        current.restype = wintypes.HANDLE
        if not ctypes.windll.psapi.GetProcessMemoryInfo(
            wintypes.HANDLE(current()), ctypes.byref(counters), counters.cb
        ):
            raise ctypes.WinError()
        return counters.peak_working_set

    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


def run_case(case: Case, iterations: int) -> dict:
    document, items = scale_fixture(case)
    fixture = sha256(repr((document, items)).encode()).hexdigest()
    ui = None
    if case.operation == "parse":
        source = serialize_docx(document, case.runs)
        fixture = sha256(source.data).hexdigest()

        def check_parse(_, result):
            if (
                result.content_fingerprint != fixture
                or len(result.blocks) != case.blocks
                or any(len(b.runs) != case.runs for b in result.blocks)
            ):
                raise ValueError("Unexpected parsed fixture")

        samples, output = measure(
            iterations, lambda _: docx_adapter.read_document(source), check_parse
        )
    elif case.operation == "verify":
        samples, output = measure(
            iterations,
            lambda _: application.verify_document(document, items, Event().is_set),
            lambda _, value: check_results(case, value),
        )
    else:
        output = application.verify_document(document, items, Event().is_set)
        check_results(case, output)
        samples, ui = _ui_samples(case, iterations, document, items, output)
    return {
        "peak_bytes": peak_bytes(),
        "evidence_count": (
            sum(len(r.evidence) for r in output.results) if case.operation != "parse" else None
        ),
        "samples_ms": samples,
        "fixture_sha256": fixture,
        "output_sha256": sha256(repr(output).encode()).hexdigest(),
        "ui": ui,
    }
