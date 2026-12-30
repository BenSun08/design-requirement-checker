"""Minimal Qt presentation tests for the Task 2 vertical slice.

The window must render domain values without parsing inside widgets: block
list, one-based locations, strike formatting, LIMITED warnings, and explicit
failure — with only implemented operations enabled.
"""

import sys
import threading
import time
import weakref

import fixture_factory as fixtures
import pytest
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QTextCursor, QTextDocument
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QPushButton

from design_requirement_checker.application import (
    ImportFailure,
    VerificationOutcome,
    VerificationState,
    import_document,
    verify_document,
)
from design_requirement_checker.domain import (
    BlockType,
    CheckItem,
    CheckResult,
    CheckStatus,
    ComparisonState,
    Coverage,
    Document,
    DocumentBlock,
    DocumentLocation,
    MatchEvidence,
    MatchType,
    Resolution,
    StrikeCoverage,
    TableCellCoordinates,
    TextRun,
)
from design_requirement_checker.ui.main_window import (
    MainWindow,
    UiState,
    _description_diff_html,
    format_blocks_html,
    format_location,
)


def _run(text: str, strike: bool | None = False) -> TextRun:
    return TextRun(
        text=text,
        start_offset=0,
        end_offset=len(text),
        effective_strike=strike,
        strike_origin="run-direct" if strike is not None else "default-off",
        strike_reason="" if strike is not None else "test-unknown-formatting",
    )


def _block(block_id: str, text: str) -> DocumentBlock:
    para_index = int(block_id.removeprefix("body:p"))
    location = DocumentLocation(
        document_id="doc-ui",
        block_id=block_id,
        block_type=BlockType.PARAGRAPH,
        part="body",
        paragraph_index=para_index,
    )
    return DocumentBlock(
        block_id=block_id,
        block_type=BlockType.PARAGRAPH,
        text=text,
        runs=(_run(text),),
        location=location,
    )


def _document(*blocks: DocumentBlock) -> Document:
    return Document(
        document_id="doc-ui",
        filename="ui.docx",
        content_fingerprint="ui-fingerprint",
        blocks=blocks,
        coverage=Coverage.COMPLETE,
    )


def _item(item_id: str = "a", phrase: str = "功能") -> CheckItem:
    return CheckItem(
        item_id=item_id,
        code=item_id.upper(),
        name=f"name-{item_id}",
        detection_phrase=phrase,
        aliases=(),
    )


def _result(
    item_id: str,
    *,
    status: CheckStatus | None,
    resolution: Resolution = Resolution.RESOLVED,
    comparison_state: ComparisonState = ComparisonState.NOT_COMPARED,
) -> CheckResult:
    return CheckResult(
        check_item=_item(item_id, "x"),
        document_id="doc-ui",
        resolution=resolution,
        status=status,
        evidence=(),
        comparison_state=comparison_state,
        comparison_reason="",
        review_reasons=(),
        rule_revision="r1",
    )


def _evidence(
    *,
    evidence_id: str = "e1",
    requirement_text: str = "2门控制增加开关门延时3s功能",
    match_type: MatchType = MatchType.EXACT,
    block_id: str = "body:p0",
    comparison_state: ComparisonState = ComparisonState.NOT_COMPARED,
) -> MatchEvidence:
    # Derive zero-based paragraph index from "body:pN" ids for one-based display.
    para_index = 0
    if block_id.startswith("body:p") and block_id[6:].isdigit():
        para_index = int(block_id[6:])
    return MatchEvidence(
        evidence_id=evidence_id,
        document_id="doc-ui",
        block_id=block_id,
        location=DocumentLocation(
            document_id="doc-ui",
            block_id=block_id,
            block_type=BlockType.PARAGRAPH,
            part="body",
            paragraph_index=para_index,
        ),
        raw_text=requirement_text,
        matched_span=(0, len(requirement_text)),
        requirement_span=(0, len(requirement_text)),
        requirement_text=requirement_text,
        matched_term=requirement_text,
        match_type=match_type,
        transformations=(),
        strike_coverage=StrikeCoverage.NONE,
        comparison_state=comparison_state,
    )


def _result_with_evidence(
    item_id: str,
    *,
    status: CheckStatus | None,
    comparison_state: ComparisonState = ComparisonState.SAME,
    evidence: tuple[MatchEvidence, ...] = (),
    review_reasons: tuple[str, ...] = (),
    comparison_reason: str = "",
) -> CheckResult:
    return CheckResult(
        check_item=_item(item_id, "x"),
        document_id="doc-ui",
        resolution=Resolution.RESOLVED if status is not None else Resolution.UNRESOLVED,
        status=status,
        evidence=evidence,
        comparison_state=comparison_state,
        comparison_reason=comparison_reason,
        review_reasons=review_reasons,
        rule_revision="r1",
        primary_evidence_id=evidence[0].evidence_id if evidence else "",
    )


class TestEnabledActions:
    _FILTERS = {
        "全部",
        "已配置",
        "未配置",
        "已划除",
        "待人工核查",
        "仅异常",
        # Management-page buttons live in the always-available checklist
        # section (its own enablement rules are covered separately). Rows
        # carry their own 编辑 / 禁用|启用 / 删除 buttons.
        "新增检查项",
        "编辑",
        "禁用",
        "启用",
        "删除",
        "保存基准",
        "返回文档核查",
    }

    def test_only_implemented_actions_are_enabled(self, qapp) -> None:
        window = MainWindow()
        buttons = window.findChildren(QPushButton)
        enabled = [b.text() for b in buttons if b.isEnabled() and b.text() not in self._FILTERS]
        disabled = [
            b.text() for b in buttons if not b.isEnabled() and b.text() not in self._FILTERS
        ]
        window.close()
        assert sorted(enabled) == ["选择 DOCX", "选择 DOCX 文件"]
        assert "开始核查" in disabled
        assert "取消核查" in disabled
        assert "查看详情" in disabled


class TestUiLifecycle:
    def test_initial_state_is_empty_with_run_disabled(self, qapp) -> None:
        window = MainWindow()
        assert window.state is UiState.EMPTY
        assert window._run_button.isEnabled() is False
        assert window._cancel_button.isEnabled() is False
        window.close()

    def test_document_ready_enables_run_only_with_check_items(self, qapp) -> None:
        no_items = MainWindow(check_items=())
        no_items.set_document(_document(_block("body:p0", "内容")))
        assert no_items.state is UiState.READY
        assert no_items._run_button.isEnabled() is False
        no_items.close()

        with_items = MainWindow(check_items=(_item(),))
        with_items.set_document(_document(_block("body:p0", "内容")))
        assert with_items.state is UiState.READY
        assert with_items._run_button.isEnabled() is True
        with_items.close()

    def test_verifying_state_disables_run_and_enables_cancel(self, qapp) -> None:
        window = MainWindow(check_items=(_item(),))
        window.set_document(_document(_block("body:p0", "内容")))
        generation = window.start_verification()
        assert generation == window._op_generation
        assert window.state is UiState.VERIFYING
        assert window._run_button.isEnabled() is False
        assert window._cancel_button.isEnabled() is True
        window.close()

    def test_complete_with_matching_generation_applies_results(self, qapp) -> None:
        from design_requirement_checker.matching import verify

        document = _document(_block("body:p0", "功能"))
        window = MainWindow(check_items=(_item(),))
        window.set_document(document)
        generation = window.start_verification()
        results = verify(document, (_item(),))
        applied = window.complete_verification(generation, results)
        assert applied is True
        assert window.state is UiState.COMPLETED
        assert len(window.results) == 1
        window.close()

    def test_stale_completion_is_ignored(self, qapp) -> None:
        window = MainWindow(check_items=(_item(),))
        window.set_document(_document(_block("body:p0", "内容")))
        stale_generation = window.start_verification()
        # A newer operation (new document) invalidates the running one.
        window.set_document(_document(_block("body:p0", "其他")))
        applied = window.complete_verification(stale_generation, ())
        assert applied is False
        assert window.state is UiState.READY
        assert window.results == ()
        window.close()

    def test_cancellation_is_not_completed_and_clears_results(self, qapp) -> None:
        window = MainWindow(check_items=(_item(),))
        window.set_document(_document(_block("body:p0", "内容")))
        window.start_verification()
        window.cancel_verification()
        assert window.state is not UiState.COMPLETED
        assert window.results == ()
        assert window._cancel_button.isEnabled() is False
        window.close()

    def test_failure_is_not_completed(self, qapp) -> None:
        window = MainWindow(check_items=(_item(),))
        window.set_document(_document(_block("body:p0", "内容")))
        window.start_verification()
        window.fail_verification("boom")
        assert window.state is UiState.FAILED
        assert window.state is not UiState.COMPLETED
        assert window.results == ()
        window.close()

    def test_new_document_clears_existing_results(self, qapp) -> None:
        from design_requirement_checker.matching import verify

        document = _document(_block("body:p0", "功能"))
        window = MainWindow(check_items=(_item(),))
        window.set_document(document)
        generation = window.start_verification()
        window.complete_verification(generation, verify(document, (_item(),)))
        assert window.state is UiState.COMPLETED
        window.set_document(_document(_block("body:p0", "其他")))
        assert window.state is UiState.READY
        assert window.results == ()
        window.close()


def _process_until(qapp, predicate, timeout_ms: int = 2000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000
    while time.monotonic() < deadline:
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def worker_window(qapp, monkeypatch):
    """Own background-work windows until all their threads retire.

    The monkeypatch dependency keeps fakes installed until workers exit.
    Blocking fakes must still release their Events in the test's finally.
    """
    windows = []

    def create(**kwargs):
        window = MainWindow(**kwargs)
        windows.append(window)
        return window

    yield create
    for window in windows:
        # Tests that leave an intentional draft explicitly clean it up at teardown.
        window._management_page.load_items(window._check_items)
        window.close()
        assert _process_until(qapp, lambda: not window._active_threads, timeout_ms=5000)
    qapp.processEvents()


@pytest.fixture
def check_slot_errors(monkeypatch):
    """A failing PySide slot can print a traceback and leave the UI state intact."""
    errors = []
    report = sys.excepthook

    def record(kind, error, traceback):
        errors.append((kind, str(error)))
        report(kind, error, traceback)

    monkeypatch.setattr(sys, "excepthook", record)
    yield
    assert not errors


class TestBackgroundImport:
    def test_start_import_sets_importing_state(self, qapp, worker_window) -> None:
        window = worker_window()
        window._start_import("/fake/path.docx")
        assert window.state is UiState.IMPORTING
        _assert_query_controls(window, False)
        assert window._import_button.isEnabled() is False
        assert window._run_button.isEnabled() is False
        # Cancel is not offered during import (no cooperative cancellation).
        assert window._cancel_button.isEnabled() is False
        window.close()

    def test_matching_generation_applies_import_success(self, qapp) -> None:
        window = MainWindow()
        window._op_generation = 5
        window._state = UiState.IMPORTING
        document = _document(_block("body:p0", "内容"))
        applied = window._on_import_finished(document, 5)
        assert applied is True
        assert window.state is UiState.READY
        window.close()

    def test_stale_import_finish_is_ignored(self, qapp) -> None:
        window = MainWindow()
        window._op_generation = 2  # current operation
        document_a = _document(_block("body:p0", "A"))
        applied = window._on_import_finished(document_a, 1)  # stale
        assert applied is False
        window.close()

    def test_import_failure_sets_failed_state(self, qapp) -> None:
        window = MainWindow()
        window._op_generation = 1
        window._state = UiState.IMPORTING
        failure = ImportFailure("broken.docx", "invalid-or-unreadable-document", "boom")
        applied = window._on_import_finished(failure, 1)
        assert applied is True
        assert window.state is UiState.FAILED
        assert window.results == ()
        window.close()

    def test_import_runs_off_ui_thread(self, qapp, tmp_path, worker_window) -> None:
        path = fixtures.build_normal(tmp_path / "normal.docx")
        window = worker_window()
        window._start_import(str(path))
        assert window.state is UiState.IMPORTING
        assert _process_until(qapp, lambda: window.state is UiState.READY)
        assert window._doc_name_label.text() == "normal.docx"
        assert "文本块：5" in window._summary_label.text()
        window.close()

    def test_late_stale_background_import_does_not_replace_current(
        self, qapp, tmp_path, monkeypatch, check_slot_errors
    ) -> None:
        import design_requirement_checker.application as app_mod

        path_a = str(tmp_path / "a.docx")
        path_b = str(fixtures.build_normal(tmp_path / "b.docx"))
        a_started = threading.Event()
        a_release = threading.Event()

        def fake_import(path):
            if path == path_a:
                a_started.set()
                a_release.wait()
                return ImportFailure("a.docx", "file-access-error", "stale")
            return import_document(path)

        monkeypatch.setattr(app_mod, "import_document", fake_import)

        window = MainWindow()
        try:
            window._start_import(path_a)
            thread_a = window._thread
            finished_a = QSignalSpy(thread_a.finished)
            assert _process_until(qapp, a_started.is_set, timeout_ms=5000)
            window._start_import(path_b)
            thread_b = window._thread
            assert _process_until(
                qapp,
                lambda: window.state is UiState.READY and thread_b not in window._active_threads,
                timeout_ms=5000,
            )
            assert window._doc_name_label.text() == "b.docx"
            assert "文本块：5" in window._summary_label.text()
            assert thread_a.isRunning()
            assert thread_a in window._active_threads
            assert window._thread is None
            a_release.set()
            assert _process_until(qapp, lambda: not window._active_threads, timeout_ms=5000)
            assert finished_a.count() == 1
            # Check after A's actual completion and ownership cleanup, not
            # after a predicate that returns True on the first event pass.
            assert window.state is UiState.READY
            assert window._doc_name_label.text() == "b.docx"
            assert "文本块：5" in window._summary_label.text()
            assert window._thread is None
            assert window._worker is None
            assert not window._thread_for_generation
            assert not window._worker_for_thread
        finally:
            # quit() cannot interrupt a Python Event.wait(). Always release
            # the fake, even when an assertion above fails.
            a_release.set()
            window.close()
            assert _process_until(qapp, lambda: not window._active_threads, timeout_ms=5000)

    def test_stale_import_does_not_clear_current_thread_refs(
        self, qapp, tmp_path, monkeypatch, check_slot_errors
    ) -> None:
        import design_requirement_checker.application as app_mod

        path_a = str(tmp_path / "a.docx")
        path_b = str(fixtures.build_normal(tmp_path / "b.docx"))
        a_started = threading.Event()
        a_release = threading.Event()
        b_started = threading.Event()
        b_release = threading.Event()

        def fake_import(path):
            if path == path_a:
                a_started.set()
                a_release.wait()
                return ImportFailure("a.docx", "file-access-error", "stale")
            b_started.set()
            b_release.wait()
            return import_document(path)

        monkeypatch.setattr(app_mod, "import_document", fake_import)

        window = MainWindow()
        try:
            window._start_import(path_a)
            thread_a = window._thread
            finished_a = QSignalSpy(thread_a.finished)
            assert _process_until(qapp, a_started.is_set, timeout_ms=5000)
            window._start_import(path_b)
            thread_b = window._thread
            worker_b = weakref.ref(window._worker)
            generation_b = window._op_generation
            finished_b = QSignalSpy(thread_b.finished)
            assert _process_until(qapp, b_started.is_set, timeout_ms=5000)
            assert thread_a in window._active_threads
            assert thread_b in window._active_threads

            # Deliver stale A while a real newer worker B is still blocked.
            a_release.set()
            assert _process_until(
                qapp, lambda: thread_a not in window._active_threads, timeout_ms=5000
            )
            assert finished_a.count() == 1
            assert window.state is UiState.IMPORTING
            assert window._document is None
            assert window._thread is thread_b
            assert window._worker is worker_b()
            assert window._thread_for_generation == {generation_b: thread_b}
            assert thread_b.isRunning()
            assert window._active_threads == [thread_b]

            b_release.set()
            assert _process_until(
                qapp,
                lambda: window.state is UiState.READY and not window._active_threads,
                timeout_ms=5000,
            )
            assert finished_b.count() == 1
            assert window._doc_name_label.text() == "b.docx"
            assert "文本块：5" in window._summary_label.text()
            assert window._thread is None
            assert window._worker is None
            assert not window._thread_for_generation
            assert not window._worker_for_thread
        finally:
            a_release.set()
            b_release.set()
            window.close()
            assert _process_until(qapp, lambda: not window._active_threads, timeout_ms=5000)

    def test_on_thread_finished_removes_exact_thread(self, qapp) -> None:
        from PySide6.QtCore import QThread

        window = MainWindow()
        t1 = QThread()
        t2 = QThread()
        window._active_threads = [t1, t2]
        window._on_thread_finished(t1)
        assert window._active_threads == [t2]
        window._on_thread_finished(t2)
        assert window._active_threads == []
        # A thread not in the set is a no-op.
        window._on_thread_finished(t1)
        assert window._active_threads == []
        window.close()

    @pytest.mark.parametrize("operation", ["import", "verification"])
    def test_worker_owned_until_thread_retirement(
        self, qapp, tmp_path, monkeypatch, operation
    ) -> None:
        """Result delivery must not drop the worker before its thread retires.

        Hold the thread after its event loop exits but before QThread.finished
        can schedule worker deletion. This exposes the ownership gap without
        relying on a Windows native crash or a timed sleep.
        """
        from PySide6.QtCore import QThread

        import design_requirement_checker.ui.main_window as window_mod

        retiring = threading.Event()
        release = threading.Event()

        class RetiringThread(QThread):
            def run(self):
                super().run()
                retiring.set()
                release.wait()

        monkeypatch.setattr(window_mod, "QThread", RetiringThread)
        path = fixtures.build_normal(tmp_path / "normal.docx")
        window = MainWindow(check_items=(_item(),))
        try:
            if operation == "import":
                window._start_import(str(path))
                final_state = UiState.READY
            else:
                window.set_document(import_document(path))
                window._on_run_clicked()
                final_state = UiState.COMPLETED
            thread = window._thread
            worker = weakref.ref(window._worker)
            assert _process_until(qapp, lambda: retiring.is_set() and window.state is final_state)
            assert thread.isRunning()
            assert thread in window._active_threads
            assert window._worker is None  # current operation has completed
            assert worker() is not None, "worker must stay owned until its QThread retires"
        finally:
            release.set()
            assert _process_until(qapp, lambda: not window._active_threads, timeout_ms=5000)
            window.close()
        assert not window._worker_for_thread
        assert worker() is None

    @pytest.mark.parametrize("operation", ["import", "verification"])
    @pytest.mark.parametrize("failure", [False, True])
    def test_worker_destruction_shares_gui_thread_with_result_rendering(
        self, qapp, tmp_path, monkeypatch, worker_window, operation, failure
    ) -> None:
        """Qt can hold a connection mutex while disconnectNotify enters Python.

        Observe native destruction directly instead of waiting for a chance
        collision with QTextEdit.setHtml on the GUI thread.
        """
        from PySide6.QtCore import QEvent, Qt

        import design_requirement_checker.application as app_mod

        gui = threading.get_ident()
        ran = []
        destroyed = []
        release = threading.Event()
        path = fixtures.build_normal(tmp_path / "source.docx")
        target = "import_document" if operation == "import" else "verify_document"
        original = getattr(app_mod, target)

        def controlled(*args, **kwargs):
            ran.append(threading.get_ident())
            assert release.wait(5)
            if failure:
                raise RuntimeError("controlled failure")
            return original(*args, **kwargs)

        def record_destruction():
            destroyed.append(threading.get_ident())

        monkeypatch.setattr(app_mod, target, controlled)
        window = worker_window(check_items=(_item(),))
        try:
            if operation == "import":
                window._start_import(str(path))
                expected = UiState.READY
            else:
                window.set_document(import_document(path))
                window._on_run_clicked()
                expected = UiState.COMPLETED
            window._worker.destroyed.connect(record_destruction, Qt.ConnectionType.DirectConnection)
        finally:
            release.set()
        assert _process_until(qapp, lambda: not window._active_threads, timeout_ms=5000)
        assert window.state is (UiState.FAILED if failure else expected)
        assert not window._worker_for_thread and not window._thread_for_generation
        qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert len(ran) == 1 and ran[0] != gui
        assert destroyed == [gui]

    def test_on_thread_finished_joins_thread_before_releasing_ownership(self, qapp) -> None:
        """``QThread.finished`` is emitted *before* the OS thread terminates,
        so ownership must only be released once the thread has fully stopped.
        Otherwise a close/quit that observes an empty ``_active_threads`` can
        destroy a still-terminating QThread — the Windows fast-fail 0xC0000409
        the subprocess startup test hit on CI."""
        from PySide6.QtCore import Qt, QThread

        finishing = threading.Event()
        release = threading.Event()

        def hold_during_finished():
            finishing.set()
            release.wait(5)

        window = MainWindow()
        thread = QThread()
        thread.finished.connect(hold_during_finished, Qt.ConnectionType.DirectConnection)
        thread.start()
        window._active_threads = [thread]
        thread.quit()
        try:
            assert finishing.wait(2)
            # The GUI must remain responsive while finished is being delivered.
            window._on_thread_finished(thread)
            assert window._active_threads == [thread]
            assert not thread.wait(0)
        finally:
            release.set()
            assert _process_until(qapp, lambda: not window._active_threads, timeout_ms=5000)
        assert window._active_threads == []
        assert thread.isFinished()
        assert not thread.isRunning()
        window.close()

    def test_verification_release_implies_retired_thread_terminated(
        self, qapp, tmp_path, worker_window
    ) -> None:
        """End-to-end invariant the startup subprocess test relies on: once
        ``_active_threads`` is empty after a real verification run, the
        retired thread has fully terminated and is safe to destroy."""
        document = import_document(fixtures.build_normal(tmp_path / "normal.docx"))
        window = worker_window(check_items=(_item(),))
        window.set_document(document)
        window._on_run_clicked()
        retired = window._thread
        assert retired is not None

        assert _process_until(
            qapp,
            lambda: not window._active_threads and window.state is UiState.COMPLETED,
            timeout_ms=4000,
        )
        assert retired.isFinished()
        assert not retired.isRunning()
        window.close()


def _completed_outcome(document: Document) -> VerificationOutcome:
    from design_requirement_checker.matching import verify

    results = verify(document, (_item(),))
    return VerificationOutcome(
        document_id=document.document_id,
        coverage=document.coverage,
        coverage_warnings=document.warnings,
        state=VerificationState.COMPLETED,
        results=results,
    )


class TestBackgroundVerification:
    def test_run_sets_verifying_state(self, qapp, worker_window) -> None:
        window = worker_window(check_items=(_item(),))
        window.set_document(_document(_block("body:p0", "功能")))
        window._on_run_clicked()
        assert window.state is UiState.VERIFYING
        assert window._run_button.isEnabled() is False
        assert window._cancel_button.isEnabled() is True
        window.close()

    def test_completed_verification_applied_when_current(self, qapp) -> None:
        document = _document(_block("body:p0", "功能"))
        window = MainWindow(check_items=(_item(),))
        window.set_document(document)
        window._op_generation = 7
        window._state = UiState.VERIFYING
        outcome = _completed_outcome(document)
        applied = window._on_verification_finished(outcome, 7)
        assert applied is True
        assert window.state is UiState.COMPLETED
        assert len(window.results) == 1
        window.close()

    def test_stale_verification_is_ignored(self, qapp) -> None:
        document = _document(_block("body:p0", "功能"))
        window = MainWindow(check_items=(_item(),))
        window.set_document(document)
        window._op_generation = 2
        outcome = _completed_outcome(document)
        applied = window._on_verification_finished(outcome, 1)
        assert applied is False
        assert window.results == ()
        window.close()

    def test_verification_for_changed_document_is_ignored(self, qapp) -> None:
        document = _document(_block("body:p0", "功能"))
        other_loc = DocumentLocation(
            document_id="other-doc",
            block_id="body:p0",
            block_type=BlockType.PARAGRAPH,
            part="body",
            paragraph_index=0,
        )
        other_block = DocumentBlock(
            block_id="body:p0",
            block_type=BlockType.PARAGRAPH,
            text="功能",
            runs=(_run("功能"),),
            location=other_loc,
        )
        other = Document(
            document_id="other-doc",
            filename="other.docx",
            content_fingerprint="other-fp",
            blocks=(other_block,),
            coverage=Coverage.COMPLETE,
        )
        window = MainWindow(check_items=(_item(),))
        window.set_document(other)  # current document is "other"
        window._op_generation = 3
        window._state = UiState.VERIFYING
        # outcome references a different document snapshot.
        stale = VerificationOutcome(
            document_id=document.document_id,
            coverage=document.coverage,
            coverage_warnings=(),
            state=VerificationState.COMPLETED,
            results=(),
        )
        applied = window._on_verification_finished(stale, 3)
        assert applied is False
        assert window.results == ()
        window.close()

    def test_cancelled_verification_has_no_results(self, qapp) -> None:
        document = _document(_block("body:p0", "功能"))
        window = MainWindow(check_items=(_item(),))
        window.set_document(document)
        window._op_generation = 1
        window._state = UiState.VERIFYING
        cancelled = VerificationOutcome(
            document_id=document.document_id,
            coverage=document.coverage,
            coverage_warnings=(),
            state=VerificationState.CANCELLED,
            results=(),
        )
        applied = window._on_verification_finished(cancelled, 1)
        assert applied is True
        assert window.state is UiState.CANCELLED
        assert window.results == ()
        window.close()

    def test_verification_runs_in_background(self, qapp, tmp_path, worker_window) -> None:
        document = import_document(fixtures.build_normal(tmp_path / "normal.docx"))
        window = worker_window(check_items=(_item("a", "plain"),))
        window.set_document(document)
        window._on_run_clicked()
        assert window.state is UiState.VERIFYING
        assert _process_until(qapp, lambda: window.state is UiState.COMPLETED)
        assert len(window.results) == 1
        window.close()

    @pytest.mark.parametrize(
        ("operation", "state", "message"),
        [
            ("complete", UiState.COMPLETED, "核查完成"),
            ("cancel", UiState.CANCELLED, "已取消核查 — 可重新核查"),
            ("invalidate", UiState.READY, "已导入 · 尚未核查"),
        ],
    )
    def test_footer_follows_current_run(self, qapp, worker_window, operation, state, message):
        window = worker_window(check_items=(_item(),))
        window.set_document(_document(_block("body:p0", "功能")))
        window._run_button.click()
        assert window.statusBar().currentMessage() == "正在核查…"
        # No GUI events have been dispatched since the thread was launched.
        if operation == "cancel":
            window._cancel_button.click()
        elif operation == "invalidate":
            window.set_check_items(())
        assert _process_until(qapp, lambda: window.state is state and not window._active_threads)
        assert window._doc_state_label.text() == message
        assert window.statusBar().currentMessage() == message
        assert not window._cancel_button.isEnabled()
        window.set_check_items(())
        assert window.statusBar().currentMessage() == "已导入 · 尚未核查"
        window.close()

    def test_footer_preserves_newer_market_feedback(self, qapp, worker_window):
        window = worker_window(check_items=(_item(),))
        window.set_document(_document(_block("body:p0", "功能")))
        window._run_button.click()
        window.statusBar().showMessage("市场文件清理待重试，请打开市场管理。")
        assert _process_until(qapp, lambda: window.state is UiState.COMPLETED)
        assert window.statusBar().currentMessage() == "市场文件清理待重试，请打开市场管理。"
        window.close()

    def test_cancel_then_new_run_ignores_late_first_run(self, qapp) -> None:
        document = _document(_block("body:p0", "功能"))
        window = MainWindow(check_items=(_item(),))
        window.set_document(document)
        # Run 1 starts (generation 1), then is cancelled.
        window._op_generation = 1
        window._state = UiState.VERIFYING
        window._cancel_event = threading.Event()
        window._on_cancel_clicked()
        # Run 2 starts (newer generation).
        window._op_generation = 2
        window._state = UiState.VERIFYING
        # Late run-1 completion must be ignored.
        run1_outcome = VerificationOutcome(
            document_id=document.document_id,
            coverage=document.coverage,
            coverage_warnings=(),
            state=VerificationState.CANCELLED,
            results=(),
        )
        applied = window._on_verification_finished(run1_outcome, 1)
        assert applied is False
        # Run 2's completion still applies.
        run2_outcome = VerificationOutcome(
            document_id=document.document_id,
            coverage=document.coverage,
            coverage_warnings=(),
            state=VerificationState.COMPLETED,
            results=window.results,
        )
        applied2 = window._on_verification_finished(run2_outcome, 2)
        assert applied2 is True
        window.close()


class TestWorkerFailure:
    def test_import_worker_emits_failed_on_exception(self, qapp, monkeypatch) -> None:
        import design_requirement_checker.application as app_mod

        def boom(_path):
            raise RuntimeError("parser exploded")

        monkeypatch.setattr(app_mod, "import_document", boom)
        from design_requirement_checker.ui.workers import ImportWorker

        worker = ImportWorker("/fake.docx", 3)
        received: list[tuple[str, str, int]] = []
        worker.failed.connect(lambda c, d, g: received.append((c, d, g)))
        worker.run()
        assert len(received) == 1
        category, detail, generation = received[0]
        assert category == "import-error"
        assert "parser exploded" in detail
        assert generation == 3
        # Full traceback must not leak into the detail string.
        assert "Traceback" not in detail

    def test_verification_worker_emits_failed_on_exception(self, qapp, monkeypatch) -> None:
        import design_requirement_checker.application as app_mod

        def boom(_doc, _items, cancel_check=None):
            raise RuntimeError("matcher exploded")

        monkeypatch.setattr(app_mod, "verify_document", boom)
        from design_requirement_checker.ui.workers import VerificationWorker

        document = _document(_block("body:p0", "功能"))
        cancel = threading.Event()
        worker = VerificationWorker(document, (_item(),), cancel, 5)
        received: list[tuple[str, str, int]] = []
        worker.failed.connect(lambda c, d, g: received.append((c, d, g)))
        worker.run()
        assert len(received) == 1
        category, detail, generation = received[0]
        assert category == "verification-error"
        assert "matcher exploded" in detail
        assert generation == 5
        assert "Traceback" not in detail

    def test_import_exception_drives_ui_failed_state(
        self, qapp, monkeypatch, worker_window
    ) -> None:
        import design_requirement_checker.application as app_mod

        def boom(_path):
            raise RuntimeError("cannot read")

        monkeypatch.setattr(app_mod, "import_document", boom)
        window = worker_window()
        window._start_import("/fake.docx")
        assert _process_until(qapp, lambda: window.state is UiState.FAILED)
        assert window._progress.isVisible() is False
        assert window.results == ()
        text = window._detail_view.toPlainText()
        assert "导入时发生意外错误" in text and "重新选择" in text
        assert "cannot read" in text and "import-error" in text
        # Thread must have terminated (no longer running).
        assert window._thread is None or not window._thread.isRunning()
        window.close()

    def test_verification_exception_drives_ui_failed_state(
        self, qapp, monkeypatch, worker_window
    ) -> None:
        import design_requirement_checker.application as app_mod

        def boom(_doc, _items, cancel_check=None):
            raise RuntimeError("matcher broken")

        monkeypatch.setattr(app_mod, "verify_document", boom)
        document = _document(_block("body:p0", "功能"))
        window = worker_window(check_items=(_item(),))
        window.set_document(document)
        window._on_run_clicked()
        assert _process_until(qapp, lambda: window.state is UiState.FAILED)
        assert window._progress.isVisible() is False
        assert window.results == ()
        text = window._detail_view.toPlainText()
        assert "本次核查未完成" in text and "开始核查" in text
        assert (
            "matcher broken" in text and "matcher broken" not in window.statusBar().currentMessage()
        )
        assert window._thread is None or not window._thread.isRunning()
        window.close()

    def test_import_failure_is_not_treated_as_worker_exception(self, qapp) -> None:
        """An expected ImportFailure stays on the normal finished path."""
        window = MainWindow()
        window._op_generation = 1
        window._state = UiState.IMPORTING
        failure = ImportFailure("broken.docx", "file-access-error", "denied")
        applied = window._on_import_finished(failure, 1)
        assert applied is True
        assert window.state is UiState.FAILED
        window.close()


class TestDeferredClose:
    """close must never be accepted while any QThread is still running."""

    def test_long_running_import_defers_close_until_thread_finishes(
        self, qapp, tmp_path, monkeypatch
    ) -> None:
        """Section A: close during a blocking import must be deferred."""
        import design_requirement_checker.application as app_mod

        path_a = str(tmp_path / "a.docx")
        release = threading.Event()

        def fake_import(path):
            if path == path_a:
                release.wait(timeout=5)
                return import_document(path)
            return import_document(path)

        monkeypatch.setattr(app_mod, "import_document", fake_import)

        window = MainWindow()
        window.show()
        window._start_import(path_a)
        thread = window._thread
        assert thread is not None
        # Let the worker actually enter import_document before testing close.
        time.sleep(0.1)
        qapp.processEvents()
        assert thread.isRunning()

        # FIRST close attempt: must be ignored because thread is running.
        window.close()
        assert window.isVisible(), "window must stay alive while thread runs"
        assert window._close_requested is True
        assert thread in window._active_threads

        # Release the import and let its thread finish via direct-connection quit.
        release.set()
        # Wait for thread exit with GIL-releasing poll.
        deadline = time.time() + 5.0
        while thread.isRunning() and time.time() < deadline:
            qapp.processEvents()
            time.sleep(0.02)
        assert not thread.isRunning()
        # Drain thread.finished which triggers _on_thread_finished → deferred close retry.
        assert _process_until(qapp, lambda: not window.isVisible(), timeout_ms=2000)
        assert window._active_threads == []

    def test_close_during_verification_sets_cancel_and_defers(self, qapp, monkeypatch) -> None:
        """Section B: close during verification sets cooperative cancel and
        defers the actual close until the worker terminates."""
        import design_requirement_checker.application as app_mod

        release = threading.Event()

        def fake_verify(doc, items, cancel_check=None):
            # Cooperative: check cancel each tick.
            for _ in range(20):
                if cancel_check is not None and cancel_check():
                    break
                time.sleep(0.05)
            else:
                release.wait(timeout=5)
            from design_requirement_checker.matching import _completed_outcome

            return _completed_outcome(doc)

        monkeypatch.setattr(app_mod, "verify_document", fake_verify)

        document = _document(_block("body:p0", "功能"))
        window = MainWindow(check_items=(_item(),))
        window.set_document(document)
        window.show()
        window._on_run_clicked()
        thread = window._thread
        assert thread is not None
        time.sleep(0.1)
        qapp.processEvents()
        assert thread.isRunning()

        FIRST_CANCEL_EVENT = window._cancel_event

        window.close()
        assert window.isVisible(), "window must defer close while thread runs"
        # Cooperative cancellation was set before quit.
        assert FIRST_CANCEL_EVENT.is_set()
        assert window._close_requested is True

        # Worker should see cancel and exit promptly without needing release.
        assert _process_until(qapp, lambda: not window.isVisible(), timeout_ms=4000)
        assert window._active_threads == []
        assert thread not in window._thread_for_generation.values()

    def test_close_without_running_workers_accepts_immediately(self, qapp) -> None:
        """Section C: close with no active workers behaves normally."""
        window = MainWindow()
        window.show()
        window.close()
        assert not window.isVisible()
        # Close request was set; that's fine for a window being torn down.
        assert window._close_requested is True

    def test_last_running_thread_triggers_final_close(self, qapp) -> None:
        """Section D: with two owned threads where only one remains running,
        the window stays pending-close until that last thread exits."""
        from PySide6.QtCore import QThread

        window = MainWindow()
        window.show()

        # Simulate two owned threads, one finished, one still running.
        t_done = QThread()
        t_done.start()
        t_done.quit()
        assert t_done.wait(2000)
        # Clean up the finished thread's bookkeeping as if its handler ran.
        window._on_thread_finished(t_done)

        quitting = threading.Event()
        release = threading.Event()

        class RetiringThread(QThread):
            def run(self):
                super().run()
                quitting.set()
                release.wait()

        t_alive = RetiringThread()
        t_alive.finished.connect(lambda th=t_alive: window._on_thread_finished(th))
        window._active_threads = [t_alive]
        t_alive.start()
        try:
            # closeEvent requests quit. Hold the thread between event-loop
            # exit and finished so the ownership assertions cannot race exit.
            window.close()
            assert quitting.wait(2)
            assert window._close_requested and window.isVisible()
            assert t_alive.isRunning()
            assert window._active_threads == [t_alive]
        finally:
            release.set()
            t_alive.quit()
            assert t_alive.wait(2000)
        qapp.processEvents()
        # With no threads left and close_requested, the deferred retry should
        # accept and the window disappears.
        assert _process_until(qapp, lambda: not window.isVisible(), timeout_ms=2000)
        assert not window._active_threads

    def test_final_cleanup_removes_thread_from_all_ownership_structures(
        self, qapp, tmp_path, monkeypatch
    ) -> None:
        """Section E: after final worker completion, no ownership structure
        holds a reference to the finished thread."""
        import design_requirement_checker.application as app_mod

        path_a = str(tmp_path / "a.docx")
        release = threading.Event()

        def fake_import(path):
            if path == path_a:
                release.wait(timeout=5)
                return import_document(path)
            return import_document(path)

        monkeypatch.setattr(app_mod, "import_document", fake_import)

        window = MainWindow()
        window._start_import(path_a)
        thread = window._thread
        assert thread is not None
        gen = [g for g, t in window._thread_for_generation.items() if t is thread]
        assert gen, "thread must be registered in _thread_for_generation"

        # Trigger close request while still running.
        window.show()
        window.close()
        assert window._close_requested is True

        # Finish the worker, let close retry.
        release.set()
        deadline = time.time() + 5.0
        while thread.isRunning() and time.time() < deadline:
            qapp.processEvents()
            time.sleep(0.02)
        assert not thread.isRunning()
        assert _process_until(qapp, lambda: not window.isVisible(), timeout_ms=2000)

        # All ownership structures must be clean for this thread.
        assert thread not in window._active_threads
        assert thread not in window._thread_for_generation.values()
        assert window._thread_for_generation == {}
        assert window._active_threads == []


class TestReviewWorkspaceShell:
    def test_workspace_has_splitter_with_result_and_detail_panels(self, qapp) -> None:
        from PySide6.QtWidgets import QListView, QSplitter, QTextBrowser

        window = MainWindow(check_items=(_item(),))
        splitter = window.findChild(QSplitter)
        assert splitter is not None
        assert window.findChild(QListView, "resultList") is not None
        assert window.findChild(QTextBrowser) is not None
        window.close()

    def test_summary_and_search_strip_present(self, qapp) -> None:
        from PySide6.QtWidgets import QLineEdit

        window = MainWindow(check_items=(_item(),))
        assert window._summary_label is not None
        assert isinstance(window._search_input, QLineEdit)
        window.close()

    def test_actions_remain_after_shell_rebuild(self, qapp) -> None:
        window = MainWindow(check_items=(_item(),))
        assert window._import_button.text() == "选择 DOCX"
        assert window._run_button.text() == "开始核查"
        assert window._cancel_button.text() == "取消核查"
        # Navigation is now a primary section structure (prototype parity).
        assert window._nav_tabs.count() == 2
        assert window._nav_tabs.tabText(0) == "文档核查"
        assert "检查项管理" in window._nav_tabs.tabText(1)
        window.close()

    def test_document_still_renders_after_import(self, qapp, tmp_path) -> None:
        document = import_document(fixtures.build_normal(tmp_path / "normal.docx"))
        window = MainWindow(check_items=(_item("a", "plain"),))
        window.set_document(document)
        assert window._doc_name_label.text() == "normal.docx"
        # The document blocks view still exists somewhere in the workspace.
        from PySide6.QtWidgets import QTextBrowser

        browsers = window.findChildren(QTextBrowser)
        assert any(b.toHtml() for b in browsers)
        window.close()

    def test_startup_window_size_is_desktop_target(self, qapp) -> None:
        window = MainWindow()
        assert window.width() >= 1024
        assert window.height() >= 600
        window.close()


class TestSummaryAndOrdering:
    def test_summary_counts_match_domain_states(self, qapp) -> None:
        results = (
            _result("c1", status=CheckStatus.CONFIGURED),
            _result("m1", status=CheckStatus.MISSING),
            _result("s1", status=CheckStatus.STRUCK_OUT),
            _result("u1", status=None, resolution=Resolution.UNRESOLVED),
            _result("c2", status=CheckStatus.CONFIGURED),
        )
        window = MainWindow(check_items=(_item(),))
        summary = window._compute_summary(results)
        assert summary.configured == 2
        assert summary.missing == 1
        assert summary.struck_out == 1
        assert summary.unresolved == 1
        assert summary.total == 5

    def test_different_is_orthogonal_to_total(self, qapp) -> None:
        results = (
            _result(
                "c1", status=CheckStatus.CONFIGURED, comparison_state=ComparisonState.DIFFERENT
            ),
            _result("c2", status=CheckStatus.CONFIGURED, comparison_state=ComparisonState.SAME),
        )
        window = MainWindow(check_items=(_item(),))
        summary = window._compute_summary(results)
        assert summary.total == 2
        assert summary.configured == 2
        assert summary.different == 1

    def test_ordering_priority(self, qapp) -> None:
        configured_same = _result(
            "cs", status=CheckStatus.CONFIGURED, comparison_state=ComparisonState.SAME
        )
        configured_diff = _result(
            "cd", status=CheckStatus.CONFIGURED, comparison_state=ComparisonState.DIFFERENT
        )
        missing = _result("m", status=CheckStatus.MISSING)
        struck = _result("s", status=CheckStatus.STRUCK_OUT)
        unresolved = _result("u", status=None, resolution=Resolution.UNRESOLVED)
        results = (configured_same, configured_diff, missing, struck, unresolved)
        window = _window_with_results(qapp, results)
        assert _visible_codes(window) == ["U", "M", "S", "CD", "CS"]
        window.close()

    def test_original_order_preserved_within_group(self, qapp) -> None:
        a = _result("a", status=CheckStatus.CONFIGURED, comparison_state=ComparisonState.SAME)
        b = _result("b", status=CheckStatus.CONFIGURED, comparison_state=ComparisonState.SAME)
        c = _result("c", status=CheckStatus.CONFIGURED, comparison_state=ComparisonState.SAME)
        window = _window_with_results(qapp, (c, a, b))
        assert _visible_codes(window) == ["C", "A", "B"]
        window.close()

    def test_summary_displayed_after_completion(self, qapp) -> None:
        from design_requirement_checker.matching import verify

        document = _document(_block("body:p0", "功能"))
        window = MainWindow(check_items=(_item("a", "功能"),))
        window.set_document(document)
        results = verify(document, (_item("a", "功能"),))
        window.complete_verification(window._op_generation, results)
        assert window._summary_card_values["total"].text() == "1"
        assert window._summary_card_values["configured"].text() == "1"
        assert window._summary_cards_row.isHidden() is False
        window.close()


def _window_with_results(qapp, results):
    window = MainWindow(check_items=(_item(),))
    window.set_document(_document(_block("body:p0", "x")))
    assert window.complete_verification(window.start_verification(), results)
    return window


def _visible_codes(window):
    model = window._result_list.model()
    return [
        model.index(i, 0).data(Qt.ItemDataRole.UserRole).check_item.code
        for i in range(model.rowCount())
    ]


def _select_row(window, row):
    view = window._result_list
    view.setCurrentIndex(view.model().index(row, 0))


def _row_color(view, row, x):
    image = view.viewport().grab().toImage()
    scale = image.devicePixelRatio()
    y = view.visualRect(view.model().index(row, 0)).center().y()
    return image.pixelColor(round(x * scale), round(y * scale)).name()


class TestFiltersAndSearch:
    def _results(self):
        return (
            _result("cfg", status=CheckStatus.CONFIGURED, comparison_state=ComparisonState.SAME),
            _result(
                "cfg-diff",
                status=CheckStatus.CONFIGURED,
                comparison_state=ComparisonState.DIFFERENT,
            ),
            _result("miss", status=CheckStatus.MISSING),
            _result("struck", status=CheckStatus.STRUCK_OUT),
            _result("unres", status=None, resolution=Resolution.UNRESOLVED),
        )

    def test_all_filter_shows_everything(self, qapp) -> None:
        window = _window_with_results(qapp, self._results())
        window._set_filter("全部")
        assert window._result_list.model().rowCount() == 5
        window.close()

    def test_configured_filter(self, qapp) -> None:
        window = _window_with_results(qapp, self._results())
        window._set_filter("已配置")
        assert window._result_list.model().rowCount() == 2
        window.close()

    def test_missing_filter(self, qapp) -> None:
        window = _window_with_results(qapp, self._results())
        window._set_filter("未配置")
        assert window._result_list.model().rowCount() == 1
        window.close()

    def test_struck_out_filter(self, qapp) -> None:
        window = _window_with_results(qapp, self._results())
        window._set_filter("已划除")
        assert window._result_list.model().rowCount() == 1
        window.close()

    def test_unresolved_filter(self, qapp) -> None:
        window = _window_with_results(qapp, self._results())
        window._set_filter("待人工核查")
        assert window._result_list.model().rowCount() == 1
        window.close()

    def test_exception_filter_includes_abnormal_only(self, qapp) -> None:
        window = _window_with_results(qapp, self._results())
        window._set_filter("仅异常")
        # MISSING, STRUCK_OUT, UNRESOLVED, CONFIGURED+DIFFERENT → 4
        assert window._result_list.model().rowCount() == 4
        window.close()

    def test_result_rows_expose_status_and_difference(self, qapp) -> None:
        window = _window_with_results(qapp, self._results())
        model = window._result_list.model()
        texts = [model.index(i, 0).data() for i in range(model.rowCount())]
        # Each row contains code, name, and a readable status.
        joined = " | ".join(texts)
        assert "CFG" in joined and "已配置" in joined
        assert "MISS" in joined and "未配置" in joined
        assert "STRUCK" in joined and "已划除" in joined
        assert "UNRES" in joined and "待人工核查" in joined
        # The DIFFERENT result appends the difference hint.
        diff_row = next(t for t in texts if "CFG-DIFF" in t)
        assert "已配置" in diff_row
        assert "描述有差异" in diff_row
        # A non-different configured row must NOT carry the difference hint.
        same_row = next(t for t in texts if t.startswith("CFG") and "DIFF" not in t)
        assert "描述有差异" not in same_row
        window.close()

    def test_summary_stays_stable_while_filtering(self, qapp) -> None:
        window = _window_with_results(qapp, self._results())
        before = {key: lbl.text() for key, lbl in window._summary_card_values.items()}
        window._set_filter("未配置")
        after = {key: lbl.text() for key, lbl in window._summary_card_values.items()}
        assert after == before  # filtering never recomputes verification
        window.close()

    def test_search_matches_code_name_category_expected(self, qapp) -> None:
        results = (
            _result("alpha", status=CheckStatus.CONFIGURED),
            _result("beta", status=CheckStatus.MISSING),
        )
        # Give the alpha item a category and expected description.
        results = (
            CheckResult(
                check_item=CheckItem(
                    item_id="alpha",
                    code="ALPHA",
                    name="alpha-name",
                    detection_phrase="x",
                    category="cat-alpha",
                    expected_description="door-delay",
                ),
                document_id="doc-ui",
                resolution=Resolution.RESOLVED,
                status=CheckStatus.CONFIGURED,
                evidence=(),
                comparison_state=ComparisonState.SAME,
                comparison_reason="",
                review_reasons=(),
                rule_revision="r1",
            ),
            _result("beta", status=CheckStatus.MISSING),
        )
        window = _window_with_results(qapp, results)
        window._search_input.setText("cat-alpha")
        assert window._result_list.model().rowCount() == 1
        window._search_input.setText("door-delay")
        assert window._result_list.model().rowCount() == 1
        window._search_input.setText("beta")
        assert window._result_list.model().rowCount() == 1
        window.close()

    def test_no_visible_results_shows_empty_state(self, qapp) -> None:
        window = _window_with_results(qapp, self._results())
        window._search_input.setText("zzz-no-match")
        assert window._result_list.model().rowCount() == 0
        assert not window._result_list.currentIndex().isValid()
        assert window._visible_count_label.text() == "显示 0 / 5"
        assert not window._no_matches.isHidden() and window._result_list.isHidden()
        assert window._detail_result is None
        assert "没有符合条件" in window._detail_view.toPlainText()
        window.close()

    def test_clear_search_resets(self, qapp) -> None:
        window = _window_with_results(qapp, self._results())
        view = window._result_list
        source = view.model().sourceModel()
        resets = QSignalSpy(source.modelReset)
        generation = window._op_generation
        window._search_input.setText("zzz")
        assert view.model().rowCount() == 0
        window._search_input.clear()
        assert _visible_codes(window) == ["UNRES", "MISS", "STRUCK", "CFG-DIFF", "CFG"]
        assert window._detail_result is window.results[-1]
        assert window._no_matches.isHidden() and not view.isHidden()
        assert source is view.model().sourceModel()
        assert resets.count() == 0 and generation == window._op_generation
        window.close()


def _rendered_characters(document: QTextDocument, text: str):
    """Inspect Qt's actual per-character formatting for a BMP text sample."""
    cursor = document.find(text)
    assert not cursor.isNull(), text
    start = cursor.selectionStart()
    result = []
    for offset in range(len(text)):
        cursor.setPosition(start + offset)
        cursor.setPosition(start + offset + 1, QTextCursor.MoveMode.KeepAnchor)
        result.append(cursor.charFormat())
    return result


class TestDescriptionDiff:
    """Presentation-only diff rendering for 描述有差异 results."""

    def test_common_text_stays_plain_and_differences_are_marked(self) -> None:
        expected = "2门控制增加开关门延时2s功能"
        actual = "2门控制增加开关门延时3s功能"
        diff = _description_diff_html(expected, actual)
        # Common prefix renders as plain text.
        assert "2门控制增加开关门延时" in diff
        # Character-level: only the differing digit is struck/marked; the
        # shared unit "s" stays plain — the swap is visible in place.
        assert 'text-decoration: line-through">2<' in diff
        assert '<span style="background-color: #ffdc73; color: #243247">3</span>' in diff
        assert "s功能" in diff

    def test_identical_texts_render_without_marks(self) -> None:
        diff = _description_diff_html("延时3s输出", "延时3s输出")
        assert diff == "延时3s输出"
        assert "line-through" not in diff
        assert "延时3s输出" in diff

    def test_insertions_and_deletions_are_both_shown(self) -> None:
        diff = _description_diff_html("车门打开时点亮", "车门打开时室内灯点亮")
        assert '<span style="background-color: #ffdc73; color: #243247">室内灯</span>' in diff

    def test_html_special_characters_are_escaped(self) -> None:
        assert 'line-through">&lt;b&gt;</span>' in _description_diff_html("<b>", "")
        assert _description_diff_html("", "<i>") == (
            '<span style="background-color: #ffdc73; color: #243247">&lt;i&gt;</span>'
        )

    def test_qt_renders_only_replaced_characters_with_emphasis(self, qapp) -> None:
        document = QTextDocument()
        document.setHtml(_description_diff_html("延时2s", "延时3s"))
        formats = _rendered_characters(document, "延时23s")
        assert [x.fontStrikeOut() for x in formats] == [False, False, True, False, False]
        assert [x.background().color().name() == "#ffdc73" for x in formats] == [
            False,
            False,
            False,
            True,
            False,
        ]


class TestResultDetail:
    def test_detail_shows_code_name_category(self, qapp) -> None:
        item = CheckItem(
            item_id="a",
            code="R-001",
            name="门控延时",
            detection_phrase="x",
            category="门禁",
            expected_description="2门控制增加开关门延时2s功能",
        )
        result = CheckResult(
            check_item=item,
            document_id="doc-ui",
            resolution=Resolution.RESOLVED,
            status=CheckStatus.CONFIGURED,
            evidence=(_evidence(),),
            comparison_state=ComparisonState.SAME,
            comparison_reason="",
            review_reasons=(),
            rule_revision="r1",
            primary_evidence_id="e1",
        )
        window = MainWindow(check_items=(_item(),))
        window._show_detail(result)
        text = window._detail_view.toPlainText()
        assert "R-001" in text
        assert "门控延时" in text
        assert "门禁" in text
        window.close()

    def test_status_mapping_configured(self, qapp) -> None:
        result = _result_with_evidence("a", status=CheckStatus.CONFIGURED, evidence=(_evidence(),))
        window = MainWindow(check_items=(_item(),))
        window._show_detail(result)
        assert "已配置" in window._detail_view.toPlainText()
        window.close()

    def test_status_mapping_missing(self, qapp) -> None:
        result = _result("m", status=CheckStatus.MISSING)
        window = MainWindow(check_items=(_item(),))
        window._show_detail(result)
        assert "未配置" in window._detail_view.toPlainText()
        window.close()

    def test_status_mapping_struck_out(self, qapp) -> None:
        result = _result_with_evidence("s", status=CheckStatus.STRUCK_OUT, evidence=(_evidence(),))
        window = MainWindow(check_items=(_item(),))
        window._show_detail(result)
        assert "已划除" in window._detail_view.toPlainText()
        window.close()

    def test_status_mapping_unresolved(self, qapp) -> None:
        result = _result("u", status=None, resolution=Resolution.UNRESOLVED)
        window = MainWindow(check_items=(_item(),))
        window._show_detail(result)
        assert "待人工核查" in window._detail_view.toPlainText()
        window.close()

    def test_comparison_state_mappings(self, qapp) -> None:
        window = MainWindow(check_items=(_item(),))
        diff = _result_with_evidence(
            "d",
            status=CheckStatus.CONFIGURED,
            comparison_state=ComparisonState.DIFFERENT,
            evidence=(_evidence(),),
        )
        window._show_detail(diff)
        assert "描述有差异" in window._detail_view.toPlainText()
        nc = _result_with_evidence(
            "n",
            status=CheckStatus.CONFIGURED,
            comparison_state=ComparisonState.NOT_COMPARED,
            evidence=(_evidence(),),
        )
        window._show_detail(nc)
        assert "未比较描述" in window._detail_view.toPlainText()
        window.close()

    def test_comparison_reason_tokens_are_localized(self, qapp) -> None:
        tokens = {
            "expected-description-empty": "未设置期望描述",
            "nothing-to-compare": "没有可比较的实际需求",
            "evidence-struck": "匹配证据已被划除",
            "result-unresolved": "核查结果存在不确定项",
            "requirement-span-association-uncertain": "无法可靠确定需求描述范围",
            "no-associated-requirement-content": "未找到与检测短语关联的需求内容",
            "mixed-comparison-occurrences": "多处证据的描述比较结果不一致",
        }
        window = MainWindow(check_items=(_item(),))
        for token, label in tokens.items():
            result = _result_with_evidence(
                "r",
                status=CheckStatus.CONFIGURED,
                comparison_state=ComparisonState.DIFFERENT,
                evidence=(_evidence(),),
                comparison_reason=token,
            )
            window._show_detail(result)
            text = window._detail_view.toPlainText()
            assert label in text
            # Raw stable token must not leak into the UI text.
            assert token not in text
        window.close()

    def test_expected_and_actual_text_shown(self, qapp) -> None:
        item = CheckItem(
            item_id="a",
            code="A",
            name="n",
            detection_phrase="x",
            expected_description="2门控制增加开关门延时2s功能",
        )
        ev = _evidence(
            requirement_text="2门控制增加开关门延时3s功能",
            comparison_state=ComparisonState.DIFFERENT,
        )
        result = CheckResult(
            check_item=item,
            document_id="doc-ui",
            resolution=Resolution.RESOLVED,
            status=CheckStatus.CONFIGURED,
            evidence=(ev,),
            comparison_state=ComparisonState.DIFFERENT,
            comparison_reason="delay differs",
            review_reasons=(),
            rule_revision="r1",
            primary_evidence_id="e1",
        )
        window = MainWindow(check_items=(_item(),))
        window._show_detail(result)
        text = window._detail_view.toPlainText()
        assert "2门控制增加开关门延时2s功能" in text
        assert "2门控制增加开关门延时3s功能" in text
        window.close()

    def test_different_result_shows_expected_actual_and_diff(self, qapp) -> None:
        # 描述有差异 must explain itself: expected description, the raw
        # readable actual text, and a where-do-they-differ rendering.
        item = CheckItem(
            item_id="a",
            code="A",
            name="n",
            detection_phrase="x",
            expected_description="2门控制增加开关门延时2s功能",
        )
        ev = _evidence(
            requirement_text="2门控制增加开关门延时3s功能",
            comparison_state=ComparisonState.DIFFERENT,
        )
        result = CheckResult(
            check_item=item,
            document_id="doc-ui",
            resolution=Resolution.RESOLVED,
            status=CheckStatus.CONFIGURED,
            evidence=(ev,),
            comparison_state=ComparisonState.DIFFERENT,
            comparison_reason="",
            review_reasons=(),
            rule_revision="r1",
            primary_evidence_id="e1",
        )
        window = MainWindow(check_items=(_item(),))
        window._show_detail(result)
        text = window._detail_view.toPlainText()
        assert "期望描述：2门控制增加开关门延时2s功能" in text
        assert "实际描述：2门控制增加开关门延时3s功能" in text
        # The 差异详情 line carries the difference in place: only the
        # differing digit is struck/marked, the shared unit stays plain.
        # (Markup formatting itself is asserted by TestDescriptionDiff.)
        assert "差异详情：2门控制增加开关门延时23s功能" in text
        window.close()

    def test_match_method_label(self, qapp) -> None:
        result = _result_with_evidence(
            "a",
            status=CheckStatus.CONFIGURED,
            evidence=(_evidence(match_type=MatchType.NORMALIZED),),
        )
        window = MainWindow(check_items=(_item(),))
        window._show_detail(result)
        assert "规范化匹配" in window._detail_view.toPlainText()
        window.close()

    def test_never_shows_passed_or_confidence(self, qapp) -> None:
        result = _result_with_evidence("a", status=CheckStatus.CONFIGURED, evidence=(_evidence(),))
        window = MainWindow(check_items=(_item(),))
        window._show_detail(result)
        text = window._detail_view.toPlainText().lower()
        assert "pass" not in text
        assert "通过" not in window._detail_view.toPlainText()
        assert "confidence" not in text
        window.close()

    def test_unresolved_reason_tokens_mapped_to_chinese(self, qapp) -> None:
        result = _result_with_evidence(
            "u",
            status=None,
            review_reasons=("partial-strike", "ambiguous-function-identity"),
        )
        window = MainWindow(check_items=(_item(),))
        window._show_detail(result)
        text = window._detail_view.toPlainText()
        assert "partial-strike" not in text
        assert "ambiguous-function-identity" not in text
        # Chinese mapped text should appear (at least non-empty reason text).
        assert "核查原因" in text
        window.close()


class TestStatusSpecificPresentation:
    def test_summary_only_is_visible_in_exceptions_with_its_source(self, worker_window, tmp_path):
        from docx import Document as Word

        source = Word()
        table = source.add_table(rows=2, cols=2)
        table.cell(0, 0).text = "序号"
        table.cell(0, 1).text = "功能"
        table.cell(1, 0).text = "1"
        table.cell(1, 1).text = "测试灯"
        path = tmp_path / "summary.docx"
        source.save(path)
        document = import_document(path)
        assert isinstance(document, Document)
        item = CheckItem("a", "S-1", "测试灯", "测试灯", expected_description="测试灯")
        window = worker_window(check_items=(item,))
        window.set_document(document)
        results = verify_document(document, (item,)).results
        assert window.complete_verification(window.start_verification(), results)
        window._set_filter("仅异常")
        assert _visible_codes(window) == [item.code]
        detail = window._detail_view.toPlainText()
        assert "待人工核查" in detail and "仅在功能汇总表" in detail
        assert "汇总表位置 1 处" in detail
        assert "定位原文：测试灯" in detail and "仅用于定位" in detail
        assert "原文上下文" in detail and "function-summary-only" not in detail
        window._set_filter("已配置")
        assert _visible_codes(window) == []

    def test_missing_shows_scoped_message_and_no_fake_actual(self, qapp) -> None:
        result = _result("m", status=CheckStatus.MISSING)
        window = MainWindow(check_items=(_item(),))
        window._show_detail(result)
        text = window._detail_view.toPlainText()
        assert "在已检查范围内未找到匹配证据" in text
        assert "实际需求" not in text
        assert "匹配方式" not in text
        window.close()

    def test_struck_out_shows_textual_state_and_strike(self, qapp) -> None:
        result = _result_with_evidence(
            "s",
            status=CheckStatus.STRUCK_OUT,
            evidence=(_evidence(requirement_text="门控延时功能"),),
        )
        window = MainWindow(check_items=(_item(),))
        window._show_detail(result)
        text = window._detail_view.toPlainText()
        html = window._detail_view.toHtml()
        assert "已划除" in text
        assert "门控延时功能" in text
        assert "line-through" in html
        window.close()

    def test_not_compared_shows_reason_not_same_or_different(self, qapp) -> None:
        result = _result_with_evidence(
            "n",
            status=CheckStatus.CONFIGURED,
            comparison_state=ComparisonState.NOT_COMPARED,
            evidence=(_evidence(),),
            comparison_reason="no-parameter-overlap",
        )
        window = MainWindow(check_items=(_item(),))
        window._show_detail(result)
        text = window._detail_view.toPlainText()
        assert "未比较描述" in text
        assert "no-parameter-overlap" in text
        assert "描述一致" not in text
        assert "描述有差异" not in text
        window.close()


def _review_second_occurrence(qapp):
    door = CheckItem("door", "DC-01", "开门", "开门延时", expected_description="开门延时2s")
    items = (_item("brake", "制动"), _item("warning", "警报"), door)
    document = _document(_block("body:p0", "开门延时2s"), _block("body:p1", "开门延时3s"))
    results = verify_document(document, items).results
    window = MainWindow(check_items=items)
    window.resize(1024, 600)
    window.set_document(document)
    assert window.complete_verification(window.start_verification(), results)
    window.show()
    qapp.processEvents()
    _select_row(window, 2)
    index = next(
        i
        for i, hit in enumerate(results[2].evidence)
        if hit.block_id == "body:p1" and hit.match_type is MatchType.EXACT
    )
    view = window._detail_view
    view.anchorClicked.emit(QUrl(f"evidence-location:{index}"))
    view.anchorClicked.emit(QUrl("evidence-details:toggle"))
    qapp.processEvents()
    assert "收起本处命中记录" in view.toPlainText()
    assert "当前所选位置 · 描述有差异" in view.toPlainText()
    scroll = view.verticalScrollBar()
    scroll.setValue(scroll.maximum() // 2)
    assert scroll.value() > 0
    return window, results[2].evidence[index].evidence_id


class TestReviewPosition:
    def test_filters_retain_visible_occurrence_expansion_and_scroll(self, qapp):
        window, selected_id = _review_second_occurrence(qapp)
        result = window.results[2]
        detail = window._detail_view
        edits = QSignalSpy(detail.document().contentsChanged)
        position = detail.verticalScrollBar().value()
        window._search_input.setText("开门")
        window._filter_buttons["仅异常"].click()
        window._search_input.clear()
        qapp.processEvents()
        assert window._detail_result is result
        assert result.evidence[window._evidence_index].evidence_id == selected_id
        assert "收起本处命中记录" in detail.toPlainText()
        assert "当前所选位置 · 描述有差异" in detail.toPlainText()
        assert detail.verticalScrollBar().value() == position
        assert edits.count() == 0
        window.close()

    def test_filtered_out_row_and_no_matches_discard_previous_position(self, qapp):
        window, _ = _review_second_occurrence(qapp)
        window._filter_buttons["未配置"].click()
        assert _visible_codes(window) == ["BRAKE", "WARNING"]
        assert window._detail_result is window.results[0]
        assert window._result_list.currentIndex().row() == 0
        assert not window._show_evidence_hits
        assert "开门延时" not in window._detail_view.toPlainText()
        window._search_input.setText("开门")
        assert window._detail_result is None
        assert "没有符合条件" in window._detail_view.toPlainText()
        window._filter_buttons["全部"].click()
        self._assert_fresh_position(window)
        window.close()

    @pytest.mark.parametrize("replace_document", [False, True])
    def test_fresh_run_restarts_at_primary_even_with_identical_results(
        self, qapp, replace_document
    ):
        window, _ = _review_second_occurrence(qapp)
        results = window.results
        window._search_input.setText("开门")
        if replace_document:
            window.set_document(
                _document(_block("body:p0", "开门延时2s"), _block("body:p1", "开门延时3s"))
            )
            assert window._detail_result is None
        assert window.complete_verification(window.start_verification(), results)
        self._assert_fresh_position(window)
        window.close()

    @staticmethod
    def _assert_fresh_position(window):
        current = window._detail_result
        assert current is window.results[2]
        assert current.evidence[window._evidence_index].evidence_id == current.primary_evidence_id
        assert "当前所选位置 · 完整匹配" in window._detail_view.toPlainText()
        assert not window._show_evidence_hits
        assert window._detail_view.verticalScrollBar().value() == 0


def _paged_result(count=300):
    blocks = tuple(_block(f"body:p{i}", f"要求{i + 1}号") for i in range(count))
    evidence = tuple(
        _evidence(evidence_id=f"hit{i}", requirement_text=b.text, block_id=b.block_id)
        for i, b in enumerate(blocks)
    )
    return _document(*blocks), _result_with_evidence(
        "a", status=CheckStatus.CONFIGURED, evidence=evidence
    )


def _follow_link(view, link):
    assert f'href="{link}"' in view.toHtml()
    view.anchorClicked.emit(QUrl(link))


class TestEvidencePaging:
    def test_every_position_is_linked_once_and_selection_survives_browsing(self, qapp):
        import re

        document, result = _paged_result()
        window = MainWindow(check_items=(result.check_item,))
        window.set_document(document)
        assert window.complete_verification(window.start_verification(), (result,))
        view = window._detail_view
        title = view.document().find("name-a")
        comparison = view.document().find("实际需求：要求1号")
        context = view.document().find("当前 · 匹配位置")
        for page in range(25):
            if page:
                _follow_link(view, f"evidence-page:{page}")
            ids = re.findall(r'href="evidence-location:(\d+)"', view.toHtml())
            assert list(map(int, ids)) == list(range(page * 12, page * 12 + 12))
            assert "相关位置 300 处" in view.toPlainText()
            assert window._evidence_index == 0
        assert "位置 289–300 / 300" in view.toPlainText()
        assert "下一页" not in view.toPlainText()
        assert "返回所选" in view.toPlainText()
        assert comparison.selectedText() == "实际需求：要求1号"
        assert context.selectedText() == "当前 · 匹配位置"
        _follow_link(view, "evidence-location:299")
        assert "实际需求：要求300号" in view.toPlainText()
        assert "要求299号" in view.toPlainText() and "下一段" not in view.toPlainText()
        assert "返回所选" not in view.toPlainText()
        _follow_link(view, "evidence-page:0")
        _follow_link(view, "evidence-location:11")
        _follow_link(view, "evidence-page:1")
        _follow_link(view, "evidence-location:12")
        text = view.toPlainText()
        assert "实际需求：要求13号" in text
        assert "要求12号" in text and "要求14号" in text and "要求300号" not in text
        assert title.selectedText() == "name-a"
        assert view.document().blockCount() < 100
        window.close()

    def test_mouse_click_on_next_page_preserves_comparison_scroll_and_filter(self, qapp):
        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest

        document, result = _paged_result(13)
        window = MainWindow(check_items=(result.check_item,))
        window.set_document(document)
        assert window.complete_verification(window.start_verification(), (result,))
        window.resize(1024, 600)
        window.show()
        view = window._detail_view
        qapp.processEvents()
        cursor = view.document().find("下一页")
        assert not cursor.isNull()
        cursor.setPosition(cursor.selectionStart())
        view.setTextCursor(cursor)
        view.ensureCursorVisible()
        qapp.processEvents()
        point = view.cursorRect(cursor).center() + QPoint(3, 0)
        assert view.anchorAt(point) == "evidence-page:1"
        position = view.verticalScrollBar().value()
        QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=point)
        window._search_input.setText("name-a")
        qapp.processEvents()
        assert view.verticalScrollBar().value() == position
        assert "位置 13 / 13" in view.toPlainText()
        assert "实际需求：要求1号" in view.toPlainText()
        _follow_link(view, "evidence-page:0")
        assert "位置 1–12 / 13" in view.toPlainText()
        window.close()

    def test_large_group_keeps_absolute_hit_indices_and_late_primary(self, qapp):
        from dataclasses import replace

        document, result = _paged_result(13)
        repeated = tuple(
            replace(result.evidence[-1], evidence_id=f"alias{i}", match_type=MatchType.ALIAS)
            for i in range(24)
        )
        result = replace(result, evidence=result.evidence + repeated, primary_evidence_id="alias23")
        window = MainWindow(check_items=(result.check_item,))
        window.set_document(document)
        window._show_detail(result)
        view = window._detail_view
        assert "位置 13 / 13" in view.toPlainText()
        assert "展开本处 25 条命中记录" in view.toPlainText()
        _follow_link(view, "evidence-details:toggle")
        assert "命中 25 / 25" in view.toPlainText()
        assert 'href="evidence:36"' in view.toHtml()
        assert 'href="evidence:35"' not in view.toHtml()
        _follow_link(view, "evidence-hit-page:0")
        assert "命中 1–12 / 25" in view.toPlainText()
        assert window._evidence_index == 36
        _follow_link(view, "evidence:12")
        assert "精确匹配" in view.toPlainText().split("预期要求 · 检查基准")[0]
        _follow_link(view, "evidence-hit-page:1")
        _follow_link(view, "evidence:24")
        assert result.evidence[window._evidence_index].evidence_id == "alias11"
        assert "别名匹配" in view.toPlainText().split("预期要求 · 检查基准")[0]
        assert "收起本处命中记录" in view.toPlainText()
        _follow_link(view, "evidence-location:12")
        assert window._evidence_index == 12
        assert "收起本处命中记录" not in view.toPlainText()
        window.close()

    def test_candidates_follow_requirements_and_keep_their_source_indices(self, qapp):
        from dataclasses import replace

        document, result = _paged_result(26)
        hits = tuple(
            replace(entry, match_type=MatchType.EXPECTED_DESCRIPTION) if i % 2 == 0 else entry
            for i, entry in enumerate(result.evidence)
        )
        window = MainWindow(check_items=(result.check_item,))
        window.set_document(document)
        window._show_detail(replace(result, evidence=hits))
        view = window._detail_view
        text = view.toPlainText()
        assert "相关位置 13 处" in text and "定位与候选 13 处" in text
        assert "另有 13 处定位与候选" in text
        assert text.index("正文 · 段26") < text.index("定位与候选 13 处")
        _follow_link(view, "evidence-page:2")
        assert "定位与候选 13 处" in view.toPlainText()
        _follow_link(view, "evidence-location:24")
        assert "候选原文：要求25号" in view.toPlainText()
        _follow_link(view, "evidence-page:0")
        _follow_link(view, "evidence-location:1")
        assert "实际需求：要求2号" in view.toPlainText()
        window.close()

    def test_indices_are_reused_in_scope_and_retired_on_replacement(self, qapp, monkeypatch):
        from dataclasses import replace

        from design_requirement_checker.ui import evidence

        original = evidence._evidence_location_groups
        calls = []

        def group(hits):
            calls.append(len(hits))
            return original(hits)

        monkeypatch.setattr(evidence, "_evidence_location_groups", group)
        document, result = _paged_result(14)
        other = _result_with_evidence("b", status=CheckStatus.CONFIGURED, evidence=(_evidence(),))
        window = MainWindow(check_items=(result.check_item, other.check_item))
        window.set_document(document)
        assert window.complete_verification(window.start_verification(), (result, other))
        view = window._detail_view
        edits = QSignalSpy(view.document().contentsChanged)
        for link in (
            "evidence-location:0",
            "evidence:14",
            "evidence:-1",
            "evidence:" + "1" * 5000,
            "evidence-details:toggle",
            "evidence-page:2",
            "evidence-hit-page:1",
            "unknown:2",
        ):
            view.anchorClicked.emit(QUrl(link))
        assert edits.count() == 0
        window._select_evidence(13)
        _select_row(window, 1)
        _select_row(window, 0)
        assert calls == [14, 1]
        assert window._evidence_index == 0
        assert window.complete_verification(window.start_verification(), (result,))
        assert calls == [14, 1, 14]
        target = _block("body:p13", "新文档")
        window.set_document(_document(target, _block("body:p14", "新后文")))
        assert not window._locations
        hit = _evidence(block_id=target.block_id, requirement_text=target.text)
        window._show_detail(replace(result, evidence=(hit,), primary_evidence_id=hit.evidence_id))
        assert "上一段" not in view.toPlainText()
        assert "新后文" in view.toPlainText() and "要求14号" not in view.toPlainText()
        stale = replace(hit, location=replace(hit.location, paragraph_index=0))
        window._show_detail(replace(result, evidence=(stale,)))
        assert "原文上下文" not in view.toPlainText()
        window._clear_import_context()
        assert not window._block_positions and not window._locations
        window.close()


class TestMultiEvidence:
    def test_occurrence_list_shows_individual_comparisons_and_conflicting_values(
        self, qapp, tmp_path
    ) -> None:
        expected = "延时2s后允许输出"
        path = fixtures.build_gn_description_runs(
            tmp_path / "gn.docx",
            (("延时3s后允许输出", False),),
            ((expected, False),),
            (("延时5s后允许输出", True),),
        )
        document = import_document(path)
        assert isinstance(document, Document)
        item = CheckItem(
            item_id="gn36",
            code="FD-GN36",
            name="票机延时退电功能",
            detection_phrase="票机延时",
            expected_description=expected,
        )
        (result,) = verify_document(document, (item,)).results
        window = MainWindow(check_items=(item,))
        window.set_document(document)
        try:
            assert window.complete_verification(window._op_generation, (result,))
            window._set_filter("仅异常")
            assert window._result_list.model().rowCount() == 1
            detail = window._detail_view.toPlainText()
            assert "已配置" in detail
            assert "相关位置 3 处" in detail
            assert "定位与候选 4 处" in detail
            assert detail.index("参数不一致（2s）") < detail.index("定位与候选 4 处")
            assert "完整匹配 1 处" in detail
            assert "已划除 1 处" in detail
            assert "当前所选位置 · 完整匹配" in detail
            assert "参数不一致（2s）" in detail and "参数不一致（3s）" in detail
            assert "差异详情" not in detail
            assert "展开本处 2 条命中记录" in detail
            window._on_evidence_anchor(QUrl("evidence-details:toggle"))
            assert "预期要求匹配" in window._detail_view.toPlainText()

            difference = next(
                index
                for index, evidence in enumerate(result.evidence)
                if evidence.comparison_state is ComparisonState.DIFFERENT
            )
            window._on_evidence_anchor(QUrl(f"evidence-location:{difference}"))
            detail = window._detail_view.toPlainText()
            assert "当前所选位置 · 描述有差异" in detail
            assert "实际描述：延时3s后允许输出" in detail
            assert "差异详情" in detail

            struck = next(
                index
                for index, evidence in enumerate(result.evidence)
                if evidence.strike_coverage is StrikeCoverage.FULL
            )
            window._on_evidence_anchor(QUrl(f"evidence-location:{struck}"))
            detail = window._detail_view.toPlainText()
            assert "已划除条款：延时5s后允许输出" in detail
            assert "差异详情" not in detail
        finally:
            window.close()

    def test_multiline_description_shows_all_cell_paragraphs(self, qapp, tmp_path) -> None:
        path = fixtures.build_gn_requirements(
            tmp_path / "gn.docx",
            (("延时15min；", False),),
            extra_paragraphs=(("停止驱动D30", False), ("结束采集。", False)),
        )
        document = import_document(path)
        assert isinstance(document, Document)
        item = CheckItem(
            item_id="gn36",
            code="FD-GN36",
            name="票机延时退电功能",
            detection_phrase="票机延时",
            expected_description="延时30min；\n停止驱动D30\n结束采集。",
        )
        (result,) = verify_document(document, (item,)).results
        window = MainWindow(check_items=(item,))
        window.set_document(document)
        try:
            window._show_detail(result)
            detail = window._detail_view.toPlainText()
            assert "期望描述：延时30min；\n停止驱动D30\n结束采集。" in detail
            assert "实际描述：延时15min；\n停止驱动D30\n结束采集。" in detail
            assert "描述有差异" in detail
            assert "表1 · 行2 · 单元格3 · 段3" in detail
        finally:
            window.close()

    def test_active_table_row_is_selected_with_a_struck_row_reminder(self, qapp, tmp_path) -> None:
        expected = "收到启用信号后延时30min；关闭输出"
        old = "旧条款：延时60min"
        path = fixtures.build_gn_requirements(
            tmp_path / "gn.docx", ((old, True), (expected, False))
        )
        document = import_document(path)
        assert isinstance(document, Document)
        item = CheckItem(
            item_id="gn36",
            code="FD-GN36",
            name="票机延时退电功能",
            detection_phrase="票机延时",
            expected_description=expected,
        )
        (result,) = verify_document(document, (item,)).results
        window = MainWindow(check_items=(item,))
        window.set_document(document)
        try:
            assert window.complete_verification(window._op_generation, (result,))
            window._set_filter("仅异常")
            assert window._result_list.model().rowCount() == 1
            detail = window._detail_view.toPlainText()
            assert "已配置" in detail and "描述一致" in detail
            assert "同一功能表含已划除条款" in detail
            assert f"实际需求：{expected}" in detail
            struck_index = next(
                i
                for i, e in enumerate(result.evidence)
                if e.match_type is MatchType.TABLE_DESCRIPTION
            )
            window._select_evidence(struck_index)
            assert f"已划除条款：{old}" in window._detail_view.toPlainText()
        finally:
            window.close()

    @pytest.mark.parametrize(
        ("delay", "comparison"), [("30min", "描述一致"), ("15min", "描述有差异")]
    )
    def test_partial_strike_shows_active_description_and_reminder(
        self, qapp, tmp_path, delay, comparison
    ) -> None:
        active = f"采集ON信号，延时{delay}；停止驱动（D30）"
        path = fixtures.build_gn_description_runs(
            tmp_path / "gn.docx", (("已划除的旧说明；", True), (active, False))
        )
        document = import_document(path)
        assert isinstance(document, Document)
        item = CheckItem(
            item_id="gn36",
            code="FD-GN36",
            name="票机延时退电功能",
            detection_phrase="票机延时",
            expected_description="采集ON信号，延时30min；停止驱动（D30）",
        )
        (result,) = verify_document(document, (item,)).results
        window = MainWindow(check_items=(item,))
        window.set_document(document)
        try:
            assert window.complete_verification(window._op_generation, (result,))
            window._set_filter("仅异常")
            assert window._result_list.model().rowCount() == 1
            detail = window._detail_view.toPlainText()
            assert "已配置" in detail
            assert comparison in detail
            assert f"有效描述：{active}" in detail
            assert "部分划线，已按有效描述核查" in detail
            actual = detail.split("实际内容 · 检测文档", 1)[1].split("匹配证据", 1)[0]
            old = "已划除的旧说明；"
            assert old + active in actual
            formats = _rendered_characters(window._detail_view.document(), old + active)
            assert all(fmt.fontStrikeOut() for fmt in formats[: len(old)])
            assert not any(fmt.fontStrikeOut() for fmt in formats[len(old) :])
            if delay == "15min":
                assert old not in actual.split("差异详情", 1)[1]
        finally:
            window.close()

    def test_partial_strike_in_multiline_cell_keeps_each_paragraph_in_actual_pane(
        self, tmp_path, worker_window
    ):
        path = fixtures.build_gn_requirements(
            tmp_path / "multi.docx",
            (("保持输出", False),),
            extra_paragraphs=(("旧值<2s & 3s", True), ("结束采集", False)),
        )
        document = import_document(path)
        item = _item(phrase="票机延时")
        (result,) = verify_document(document, (item,)).results
        assert result.resolution is Resolution.UNRESOLVED
        window = worker_window(check_items=(item,))
        window.set_document(document)
        window._show_detail(result)
        view = window._detail_view
        actual = view.toPlainText().split("实际内容 · 检测文档", 1)[1].split("匹配证据", 1)[0]
        assert "保持输出\n旧值<2s & 3s\n结束采集" in actual
        assert "有效描述" not in actual
        for text, struck in (("保持输出", False), ("旧值<2s & 3s", True), ("结束采集", False)):
            assert all(
                fmt.fontStrikeOut() == struck for fmt in _rendered_characters(view.document(), text)
            )

    def test_partial_strike_in_body_limits_actual_to_selected_requirement(self, worker_window):
        from dataclasses import replace

        raw = "前言。功能旧值开启。附录"
        runs = (
            _run("前言。功能"),
            replace(_run("旧值", True), start_offset=5, end_offset=7),
            replace(_run("开启。附录"), start_offset=7, end_offset=len(raw)),
        )
        document = _document(replace(_block("body:p0", raw), runs=runs))
        item = _item()
        (result,) = verify_document(document, (item,)).results
        window = worker_window(check_items=(item,))
        window.set_document(document)
        window._show_detail(result)
        view = window._detail_view
        actual = view.toPlainText().split("实际内容 · 检测文档", 1)[1].split("匹配证据", 1)[0]
        assert "功能旧值开启" in actual and "前言" not in actual and "附录" not in actual
        formats = _rendered_characters(view.document(), "功能旧值开启")
        assert [fmt.fontStrikeOut() for fmt in formats] == [False, False, True, True, False, False]

    def test_gn_difference_opens_table_cell_and_labels_other_hits(self, qapp, tmp_path) -> None:
        actual = "采集ON信号，延时15min；停止驱动（D30）"
        path = fixtures.build_gn_requirements(tmp_path / "gn.docx", ((actual, False),))
        document = import_document(path)
        assert isinstance(document, Document)
        item = CheckItem(
            item_id="gn36",
            code="FD-GN36",
            name="票机延时退电功能",
            detection_phrase="票机延时",
            expected_description="采集ON信号，延时30min；停止驱动（D30）",
        )
        (result,) = verify_document(document, (item,)).results
        window = MainWindow(check_items=(item,))
        window.set_document(document)
        window._show_detail(result)

        text = window._detail_view.toPlainText()
        assert f"实际描述：{actual}" in text
        assert "功能描述表格关联" in text
        assert "差异详情" in text

        window._select_evidence(0)
        text = window._detail_view.toPlainText()
        assert "定位原文" in text
        assert "差异详情" not in text
        window._on_evidence_anchor(QUrl("evidence-details:toggle"))
        assert "功能名称匹配" in window._detail_view.toPlainText()
        candidate = next(
            index
            for index, evidence in enumerate(result.evidence)
            if evidence.match_type is MatchType.EXPECTED_DESCRIPTION
        )
        window._on_evidence_anchor(QUrl(f"evidence-location:{candidate}"))
        assert "预期要求匹配" in window._detail_view.toPlainText()
        window.close()

    def test_evidence_selector_shows_all_occurrences(self, qapp) -> None:
        ev1 = _evidence(evidence_id="e1", requirement_text="第一处需求")
        ev2 = _evidence(evidence_id="e2", requirement_text="第二处需求", block_id="body:p1")
        result = _result_with_evidence(
            "a",
            status=CheckStatus.CONFIGURED,
            evidence=(ev1, ev2),
        )
        window = MainWindow(check_items=(_item(),))
        window._show_detail(result)
        text = window._detail_view.toPlainText()
        assert "相关位置 2 处" in text
        assert "正文 · 段1" in text
        assert "正文 · 段2" in text
        window.close()

    def test_selecting_evidence_updates_actual_text(self, qapp) -> None:
        ev1 = _evidence(evidence_id="e1", requirement_text="第一处需求")
        ev2 = _evidence(evidence_id="e2", requirement_text="第二处需求")
        result = _result_with_evidence(
            "a",
            status=CheckStatus.CONFIGURED,
            evidence=(ev1, ev2),
        )
        window = MainWindow(check_items=(_item(),))
        window._show_detail(result)
        assert "第一处需求" in window._detail_view.toPlainText()
        window._select_evidence(1)
        text = window._detail_view.toPlainText()
        assert "第二处需求" in text
        assert "第一处需求" not in text
        window.close()

    def test_match_method_label_per_evidence(self, qapp) -> None:
        ev1 = _evidence(evidence_id="e1", match_type=MatchType.EXACT)
        ev2 = _evidence(evidence_id="e2", match_type=MatchType.ALIAS)
        result = _result_with_evidence(
            "a",
            status=CheckStatus.CONFIGURED,
            evidence=(ev1, ev2),
        )
        window = MainWindow(check_items=(_item(),))
        window._show_detail(result)
        assert "精确匹配" in window._detail_view.toPlainText()
        window._select_evidence(1)
        assert "别名匹配" in window._detail_view.toPlainText()
        window.close()

    def test_evidence_location_shown(self, qapp) -> None:
        ev = _evidence(evidence_id="e1", block_id="body:p3")
        result = _result_with_evidence(
            "a",
            status=CheckStatus.CONFIGURED,
            evidence=(ev,),
        )
        window = MainWindow(check_items=(_item(),))
        window._show_detail(result)
        assert "段4" in window._detail_view.toPlainText()
        window.close()

    def test_no_confidence_score_in_detail(self, qapp) -> None:
        ev = _evidence()
        result = _result_with_evidence(
            "a",
            status=CheckStatus.CONFIGURED,
            evidence=(ev,),
        )
        window = MainWindow(check_items=(_item(),))
        window._show_detail(result)
        text = window._detail_view.toPlainText().lower()
        assert "confidence" not in text
        assert "%" not in window._detail_view.toPlainText()
        window.close()


class TestSourceContext:
    def _doc_with_three_blocks(self):
        return Document(
            document_id="doc-ui",
            filename="ui.docx",
            content_fingerprint="fp",
            blocks=(
                _block("body:p0", "前文段落"),
                _block("body:p1", "门控延时功能已配置"),
                _block("body:p2", "后文段落"),
            ),
            coverage=Coverage.COMPLETE,
        )

    def test_context_shows_prev_current_next_blocks(self, qapp) -> None:
        document = self._doc_with_three_blocks()
        ev = MatchEvidence(
            evidence_id="e1",
            document_id="doc-ui",
            block_id="body:p1",
            location=DocumentLocation(
                document_id="doc-ui",
                block_id="body:p1",
                block_type=BlockType.PARAGRAPH,
                part="body",
                paragraph_index=1,
            ),
            raw_text="门控延时功能已配置",
            matched_span=(0, 6),
            requirement_span=(0, 6),
            requirement_text="门控延时",
            matched_term="门控延时",
            match_type=MatchType.EXACT,
            transformations=(),
            strike_coverage=StrikeCoverage.NONE,
        )
        result = _result_with_evidence("a", status=CheckStatus.CONFIGURED, evidence=(ev,))
        window = MainWindow(check_items=(_item(),))
        window.set_document(document)
        window._show_detail(result)
        text = window._detail_view.toPlainText()
        assert "前文段落" in text
        assert "门控延时功能已配置" in text
        assert "后文段落" in text
        window.close()

    def test_current_block_location_is_one_based(self, qapp) -> None:
        document = self._doc_with_three_blocks()
        ev = MatchEvidence(
            evidence_id="e1",
            document_id="doc-ui",
            block_id="body:p1",
            location=DocumentLocation(
                document_id="doc-ui",
                block_id="body:p1",
                block_type=BlockType.PARAGRAPH,
                part="body",
                paragraph_index=1,
            ),
            raw_text="门控延时功能已配置",
            matched_span=(0, 6),
            requirement_span=(0, 6),
            requirement_text="门控延时",
            matched_term="门控延时",
            match_type=MatchType.EXACT,
            transformations=(),
            strike_coverage=StrikeCoverage.NONE,
        )
        result = _result_with_evidence("a", status=CheckStatus.CONFIGURED, evidence=(ev,))
        window = MainWindow(check_items=(_item(),))
        window.set_document(document)
        window._show_detail(result)
        assert "段2" in window._detail_view.toPlainText()
        window.close()

    def test_requirement_span_highlighted(self, qapp) -> None:
        document = self._doc_with_three_blocks()
        ev = MatchEvidence(
            evidence_id="e1",
            document_id="doc-ui",
            block_id="body:p1",
            location=DocumentLocation(
                document_id="doc-ui",
                block_id="body:p1",
                block_type=BlockType.PARAGRAPH,
                part="body",
                paragraph_index=1,
            ),
            raw_text="门控延时功能已配置",
            matched_span=(0, 4),
            requirement_span=(0, 4),
            requirement_text="门控延时",
            matched_term="门控延时",
            match_type=MatchType.EXACT,
            transformations=(),
            strike_coverage=StrikeCoverage.NONE,
        )
        result = _result_with_evidence("a", status=CheckStatus.CONFIGURED, evidence=(ev,))
        window = MainWindow(check_items=(_item(),))
        window.set_document(document)
        window._show_detail(result)
        try:
            formats = _rendered_characters(window._detail_view.document(), "门控延时功能已配置")
            assert all(x.background().color().name() == "#ffdc73" for x in formats[:4])
            assert all(x.background().color().name() != "#ffdc73" for x in formats[4:])
        finally:
            window.close()

    @pytest.mark.parametrize("strike", [False, True])
    def test_highlight_follows_each_occurrence_without_covering_gap(self, qapp, tmp_path, strike):
        from docx import Document as WordDocument

        path = fixtures.build_inline_omission(
            tmp_path / "selection.docx", "sym", "body", "ALARM。", "ALARM。"
        )
        if strike:
            source = WordDocument(path)
            for run in source.paragraphs[0].runs:
                run.font.strike = True
            source.save(path)
        original = path.read_bytes()
        document = import_document(path)
        item = _item(phrase="ALARM")
        results = verify_document(document, (item,)).results
        assert [hit.requirement_span for hit in results[0].evidence] == [(0, 5), (6, 11)]
        window = MainWindow(check_items=(item,))
        try:
            window.set_document(document)
            assert window.complete_verification(window.start_verification(), results)
            view = window._detail_view
            text = "ALARM。〔有内容未检查〕ALARM。"
            for index, start in ((0, 0), (1, text.rindex("ALARM")), (0, 0)):
                view.anchorClicked.emit(QUrl(f"evidence-location:{index}"))
                actual = _rendered_characters(view.document(), text)
                assert [
                    i for i, f in enumerate(actual) if f.background().color().name() == "#ffdc73"
                ] == list(range(start, start + 5))
                assert all(f.fontStrikeOut() == strike for f in actual[:6] + actual[-6:])
                assert not any(f.fontStrikeOut() for f in actual[6:-6])
            assert path.read_bytes() == original
        finally:
            window.close()

    def test_missing_has_no_source_context(self, qapp) -> None:
        document = self._doc_with_three_blocks()
        result = _result("m", status=CheckStatus.MISSING)
        window = MainWindow(check_items=(_item(),))
        window.set_document(document)
        window._show_detail(result)
        text = window._detail_view.toPlainText()
        assert "前文段落" not in text
        assert "后文段落" not in text
        window.close()


class TestLimitedCoverage:
    def _limited_doc(self):
        return Document(
            document_id="doc-ui",
            filename="ui.docx",
            content_fingerprint="fp",
            blocks=(_block("body:p0", "功能"),),
            coverage=Coverage.LIMITED,
            warnings=("页眉未解析",),
        )

    def test_limited_notice_visible_with_completed_results(self, qapp) -> None:
        document = self._limited_doc()
        window = MainWindow(check_items=(_item(),))
        window.set_document(document)
        results = (
            _result_with_evidence("a", status=CheckStatus.CONFIGURED, evidence=(_evidence(),)),
        )
        window.complete_verification(window._op_generation, results)
        assert window._coverage_notice.isHidden() is False
        assert "检查范围受限" in window._coverage_notice.summary.text()
        window.close()

    def test_limited_notice_visible_with_missing(self, qapp) -> None:
        document = self._limited_doc()
        window = MainWindow(check_items=(_item(),))
        window.set_document(document)
        missing = _result("m", status=CheckStatus.MISSING)
        window.complete_verification(window._op_generation, (missing,))
        window._show_detail(missing)
        assert window._coverage_notice.isHidden() is False
        assert "在已检查范围内" in window._detail_view.toPlainText()
        window.close()

    def test_filters_do_not_hide_coverage_notice(self, qapp) -> None:
        document = self._limited_doc()
        window = MainWindow(check_items=(_item(),))
        window.set_document(document)
        results = (
            _result_with_evidence("a", status=CheckStatus.CONFIGURED, evidence=(_evidence(),)),
        )
        window.complete_verification(window._op_generation, results)
        window._set_filter("仅异常")
        assert window._coverage_notice.isHidden() is False
        window.close()

    def test_detail_navigation_does_not_hide_coverage_notice(self, qapp) -> None:
        document = self._limited_doc()
        window = MainWindow(check_items=(_item(),))
        window.set_document(document)
        ev1 = _evidence(evidence_id="e1")
        ev2 = _evidence(evidence_id="e2", requirement_text="第二处")
        results = (_result_with_evidence("a", status=CheckStatus.CONFIGURED, evidence=(ev1, ev2)),)
        window.complete_verification(window._op_generation, results)
        window._show_detail(results[0])
        window._select_evidence(1)
        assert window._coverage_notice.isHidden() is False
        window.close()


class TestKeyboardNavigation:
    def test_down_arrow_moves_selection(self, qapp) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        document = _document(_block("body:p0", "x"))
        results = (
            _result_with_evidence("a", status=CheckStatus.CONFIGURED, evidence=(_evidence(),)),
            _result_with_evidence("b", status=CheckStatus.MISSING),
            _result_with_evidence("c", status=CheckStatus.STRUCK_OUT, evidence=(_evidence(),)),
        )
        window = MainWindow(check_items=(_item(),))
        window.set_document(document)
        window.complete_verification(window._op_generation, results)
        _select_row(window, 0)
        QTest.keyClick(window._result_list, Qt.Key_Down)
        assert window._result_list.currentIndex().row() == 1
        window.close()

    def test_up_arrow_moves_selection(self, qapp) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        document = _document(_block("body:p0", "x"))
        results = (
            _result_with_evidence("a", status=CheckStatus.CONFIGURED, evidence=(_evidence(),)),
            _result_with_evidence("b", status=CheckStatus.MISSING),
        )
        window = MainWindow(check_items=(_item(),))
        window.set_document(document)
        window.complete_verification(window._op_generation, results)
        _select_row(window, 1)
        QTest.keyClick(window._result_list, Qt.Key_Up)
        assert window._result_list.currentIndex().row() == 0
        window.close()

    @pytest.mark.parametrize(
        "key, modifiers",
        [
            (Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier),
            (Qt.Key.Key_Enter, Qt.KeyboardModifier.KeypadModifier),
        ],
    )
    def test_enter_activates_result(self, qapp, key, modifiers) -> None:
        from PySide6.QtTest import QTest

        document = _document(_block("body:p0", "x"))
        results = (
            _result_with_evidence("a", status=CheckStatus.CONFIGURED, evidence=(_evidence(),)),
            _result_with_evidence("b", status=CheckStatus.MISSING),
        )
        window = MainWindow(check_items=(_item(),))
        window.set_document(document)
        window.complete_verification(window._op_generation, results)
        # Ordering: MISSING (b) is row 0, CONFIGURED (a) is row 1.
        _select_row(window, 1)
        activated = QSignalSpy(window._result_list.activated)
        QTest.keyClick(window._result_list, key, modifiers)
        assert activated.count() == 1
        assert activated.at(0)[0] == window._result_list.currentIndex()
        assert "已配置" in window._detail_view.toPlainText()
        window._search_input.setText("no match")
        QTest.keyClick(window._result_list, key, modifiers)
        assert activated.count() == 1
        window.close()

    def test_ctrl_f_focuses_search(self, qapp) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        window = _window_with_results(qapp, (_result("uk", status=CheckStatus.MISSING),))
        window.show()
        window._result_list.setFocus()
        qapp.processEvents()
        QTest.keyClick(window, Qt.Key_F, Qt.ControlModifier)
        qapp.processEvents()
        assert window._search_input.hasFocus()
        window._search_input.setText("no match")
        _assert_query_controls(window, True)
        window._filter_buttons["全部"].setFocus()
        QTest.keyClick(window, Qt.Key_F, Qt.ControlModifier)
        qapp.processEvents()
        assert window._search_input.hasFocus()
        window._search_input.clear()
        assert _visible_codes(window) == ["UK"]
        window.close()


def _assert_query_controls(window, enabled):
    assert window._search_input.isEnabled() is enabled
    assert window._search_shortcut.isEnabled() is enabled
    assert all(button.isEnabled() is enabled for button in window._filter_buttons.values())


def test_query_controls_follow_lifecycle_and_leave_failures_visible(qapp):
    window = MainWindow(check_items=(_item(),))
    _assert_query_controls(window, False)
    document = _document(_block("body:p0", "功能"))
    window.set_document(document)
    _assert_query_controls(window, False)
    window.start_verification()
    _assert_query_controls(window, False)
    window.cancel_verification()
    _assert_query_controls(window, False)
    window.start_verification()
    window.fail_verification("synthetic failure")
    _assert_query_controls(window, False)
    window.show_import_outcome(ImportFailure("test.docx", "file-access-error", "denied"))
    _assert_query_controls(window, False)
    before = window._detail_view.toPlainText()
    assert "无法读取" in before
    window._filter_buttons["仅异常"].click()
    window._search_input.setText("test")
    assert window._detail_view.toPlainText() == before
    assert window._filter_buttons["全部"].isChecked()
    window.close()


def test_checklist_typing_never_targets_hidden_review_query(qapp):
    from PySide6.QtTest import QTest

    window = _window_with_results(qapp, (_result("uk", status=CheckStatus.MISSING),))
    window.show()
    window._search_input.setText("UK")
    window._filter_buttons["未配置"].click()
    window._nav_tabs.setCurrentIndex(1)
    table = window._management_page._table
    table.setFocus()
    qapp.processEvents()
    _assert_query_controls(window, False)
    activations = QSignalSpy(window._search_shortcut.activated)
    QTest.keyClick(table, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    qapp.processEvents()
    assert activations.count() == 0
    assert table.hasFocus()
    QTest.keyClicks(table, "test")
    window._nav_tabs.setCurrentIndex(0)
    _assert_query_controls(window, True)
    assert window._search_input.text() == "UK"
    assert window._filter_buttons["未配置"].isChecked()
    window.close()


class TestPureFormatting:
    def test_body_location_is_one_based(self) -> None:
        location = DocumentLocation(
            document_id="d",
            block_id="body:p2",
            block_type=BlockType.PARAGRAPH,
            part="body",
            paragraph_index=2,
        )
        assert format_location(location) == "正文 · 段3"

    def test_table_cell_location_is_one_based(self) -> None:
        location = DocumentLocation(
            document_id="d",
            block_id="t0r2c1:table-cell:p0",
            block_type=BlockType.TABLE_CELL_PARAGRAPH,
            part="table-cell",
            paragraph_index=0,
            cell=TableCellCoordinates(0, 2, 1),
        )
        assert format_location(location) == "表1 · 行3 · 单元格2 · 段1"

    def test_nested_cell_location_shows_ancestor_path(self) -> None:
        location = DocumentLocation(
            document_id="d",
            block_id="t0r2c1>t0r0c0:table-cell:p0",
            block_type=BlockType.TABLE_CELL_PARAGRAPH,
            part="table-cell",
            paragraph_index=0,
            cell=TableCellCoordinates(0, 0, 0),
            ancestor_path=(TableCellCoordinates(0, 2, 1),),
        )
        assert format_location(location) == "表1 · 行3 · 单元格2 › 表1 · 行1 · 单元格1 · 段1"

    def test_strike_and_unknown_formatting_markers(self, tmp_path) -> None:
        document = import_document(fixtures.build_strike_matrix(tmp_path / "strike.docx"))
        html = format_blocks_html(document)
        assert "图例" in html
        assert "<s>direct strike</s>" in html
        assert "<s>gone </s>" in html
        assert "〔maybe〕" in html
        assert "〔dbl〕" in html
        assert "〔orphan〕" in html

    def test_preview_preserves_meaningful_whitespace(self, tmp_path) -> None:
        # Raw block text such as "A  B\tC" must survive the HTML preview:
        # the paragraph style keeps Qt's rich-text engine from collapsing
        # runs of spaces.
        document = import_document(fixtures.build_normal(tmp_path / "normal.docx"))
        html = format_blocks_html(document)
        assert 'style="white-space: pre-wrap"' in html
        rendered = QTextDocument()
        rendered.setHtml(html)
        assert "A  B\tC" in rendered.toPlainText()

    def test_empty_document_renders_explicit_empty_state(self, tmp_path) -> None:
        document = import_document(fixtures.build_empty(tmp_path / "empty.docx"))
        html = format_blocks_html(document)
        assert "文档为空" in html

    def test_table_cell_paragraphs_group_under_one_cell_header(self, tmp_path) -> None:
        # Real 《设计开发要求》 documents store 功能描述 inside table cells.
        # Consecutive paragraphs of one cell must render under a single cell
        # header, each paragraph keeping its own 段 index and its own text —
        # never merged across paragraph or cell boundaries.
        document = import_document(fixtures.build_table_long_cell(tmp_path / "long-cell.docx"))
        blocks_html = format_blocks_html(document)
        long_text = (
            "KL30电后延时3s输出，检测到电压小于9V时立即关闭输出；"
            "具有过压保护功能，过压阈值为16V，过压后延时500ms恢复。"
        )
        second_para = "输出具有短路保护功能，短路解除后自动恢复。"
        # One grouped header for the description cell (no repeated 段 header).
        assert blocks_html.count("表1 · 行1 · 单元格2") == 1
        assert "段1：" in blocks_html
        assert "段2：" in blocks_html
        assert long_text in blocks_html
        assert second_para in blocks_html
        # Cell paragraphs stay visually distinct from body paragraphs.
        assert 'style="white-space: pre-wrap; background-color: #eef4fb"' in blocks_html
        # Body paragraph rendering is unchanged.
        assert "正文 · 段1" in blocks_html
        assert "功能要求汇总" in blocks_html

    def test_long_table_cell_text_is_visible_in_window(self, qapp, tmp_path) -> None:
        # End-to-end regression: importing a table-heavy document shows the
        # actual table-cell text in the document inspection detail view,
        # with the source location still visible.
        document = import_document(fixtures.build_table_long_cell(tmp_path / "long-cell.docx"))
        window = MainWindow()
        window.show_import_outcome(document)
        plain = window._detail_view.toPlainText()
        long_text = (
            "KL30电后延时3s输出，检测到电压小于9V时立即关闭输出；"
            "具有过压保护功能，过压阈值为16V，过压后延时500ms恢复。"
        )
        second_para = "输出具有短路保护功能，短路解除后自动恢复。"
        assert long_text in plain
        assert second_para in plain
        assert "表1 · 行1 · 单元格2" in plain
        # The text survives Qt's rich-text rendering, not just the HTML source.
        rendered = QTextDocument()
        rendered.setHtml(window._detail_view.toHtml())
        visible = rendered.toPlainText()
        assert long_text in visible
        assert second_para in visible
        window.close()


class TestWindowDisplay:
    def test_document_outcome_populates_summary_and_blocks(self, qapp, tmp_path) -> None:
        window = MainWindow()
        document = import_document(fixtures.build_normal(tmp_path / "normal.docx"))
        window.show_import_outcome(document)
        assert window._doc_name_label.text() == "normal.docx"
        assert "完全" in window._summary_label.text()
        assert "文本块：5" in window._summary_label.text()
        assert "plain body paragraph one" in window._detail_view.toPlainText()
        assert window._coverage_notice.isHidden() is True
        window.close()

    def test_limited_outcome_shows_warnings(self, qapp, tmp_path) -> None:
        window = MainWindow()
        document = import_document(fixtures.build_excluded_parts(tmp_path / "excluded.docx"))
        window.show_import_outcome(document)
        assert "受限" in window._summary_label.text()
        assert window._coverage_notice.isHidden() is False
        details = _open_coverage_details(window, qapp)
        for name in ("页眉", "页脚", "文本框", "内容控件", "绘图", "替代内容"):
            assert name in details
        assert "header-content-not-checked" in details
        window.close()

    @pytest.mark.parametrize("revision", ["rPrChange", "pPrChange", "tblPrChange"])
    def test_format_revision_is_limited_and_visible(self, qapp, tmp_path, revision) -> None:
        path = fixtures.build_review_format_revision(tmp_path / "properties.docx", revision)
        original = path.read_bytes()
        document = import_document(path)
        assert isinstance(document, Document)
        assert document.coverage is Coverage.LIMITED
        assert document.warnings == ("tracked-revisions-unsupported",)
        assert document.limited_table_indices == ({0} if revision == "tblPrChange" else set())
        assert [(b.text, b.block_id) for b in document.blocks] == [
            ("可见正文", "body:p0"),
            ("可见表格", "t0r0c0:table-cell:p0"),
        ]
        assert all(run.effective_strike is False for block in document.blocks for run in block.runs)
        window = MainWindow()
        window.show_import_outcome(document)
        assert not window._coverage_notice.isHidden()
        assert "tracked-revisions-unsupported" in _open_coverage_details(window, qapp)
        window.close()
        assert path.read_bytes() == original

    @pytest.mark.parametrize(
        ("code", "explanation", "action"),
        [
            ("file-access-error", "无法访问", "读取权限"),
            ("invalid-or-unreadable-document", "有效的 DOCX", "另存为"),
            ("unexpected-parser-error", "解析文档", "重新选择"),
            ("<b>new-category</b>", "无法识别", "重新选择"),
        ],
    )
    def test_recovery_import_messages_are_actionable_plain_text(
        self, qapp, worker_window, code, explanation, action
    ):
        window = worker_window(check_items=(_item(),))
        detail = '<a href="file:///sample">literal</a> & <img src="invalid">'
        window.show_import_outcome(ImportFailure("demo.docx", code, detail))
        text = window._detail_view.toPlainText()
        assert explanation in text and action in text
        assert text.index(action) < text.index("技术详情")
        assert detail in text and code in text
        assert window.state is UiState.FAILED and not window.results
        assert window._import_button.isEnabled() and not window._run_button.isEnabled()
        window.set_document(_document(_block("body:p0", "功能")))
        assert code not in window._detail_view.toPlainText()

    def test_recovery_from_denied_docx_read(self, qapp, tmp_path, worker_window, monkeypatch):
        from pathlib import Path

        path = fixtures.build_normal(tmp_path / "restricted.docx")
        read_bytes = Path.read_bytes

        def controlled_read(self):
            if self == path:
                raise PermissionError("denied")
            return read_bytes(self)

        window = worker_window()
        with monkeypatch.context() as patch:
            patch.setattr(Path, "read_bytes", controlled_read)
            window.show_import_outcome(import_document(path))
        text = window._detail_view.toPlainText()
        assert "读取权限" in text and "PermissionError" in text and "file-access-error" in text
        window.show_import_outcome(import_document(path))
        assert window.state is UiState.READY
        assert "PermissionError" not in window._detail_view.toPlainText()

    def test_recovery_header_and_unknown_warning(self, qapp, worker_window):
        from dataclasses import replace

        doc = replace(
            _document(_block("body:p0", "功能")),
            coverage=Coverage.LIMITED,
            warnings=("header-content-not-checked", "unknown-<i>token</i>"),
        )
        window = worker_window()
        window.show()
        window.set_document(doc)
        qapp.processEvents()
        preview = window._coverage_notice.preview.text()
        assert "页眉" in preview and "header-content" not in preview
        text = _open_coverage_details(window, qapp)
        assert "页眉" in text and "逐节" in text and "未识别" in text
        assert "核对原文" in text and all(code in text for code in doc.warnings)

    def test_failure_outcome_shows_explicit_error(self, qapp) -> None:
        window = MainWindow()
        failure = ImportFailure(
            filename="broken.docx",
            reason="invalid-or-unreadable-document",
            detail="BadZipFile: File is not a zip file",
        )
        window.show_import_outcome(failure)
        assert "导入失败" in window._summary_label.text()
        assert "broken.docx" in window._summary_label.text()
        assert "BadZipFile" in window._detail_view.toPlainText()
        assert window._coverage_notice.isHidden() is True
        window.close()

    def test_empty_document_is_distinct_from_failure(self, qapp, tmp_path) -> None:
        window = MainWindow()
        document = import_document(fixtures.build_empty(tmp_path / "empty.docx"))
        window.show_import_outcome(document)
        assert "导入失败" not in window._summary_label.text()
        assert "文本块：0" in window._summary_label.text()
        assert "文档为空" in window._detail_view.toPlainText()
        window.close()


class TestVisualFoundation:
    """T1: shared presentation tokens change no behavior, only looks."""

    def test_style_applies_to_application_without_behavior_change(self, qapp) -> None:
        from design_requirement_checker.ui import style

        style.apply_app_style(qapp)
        window = MainWindow(check_items=(_item(),))
        assert window.state is UiState.EMPTY
        assert window._run_button.isEnabled() is False
        window.close()

    def test_status_badge_colors_cover_known_statuses(self) -> None:
        from design_requirement_checker.ui import style

        for label in ("已配置", "未配置", "已划除", "待人工核查", "描述有差异"):
            assert style.status_color(label) == style.STATUS_COLORS[label]
        # Unknown statuses fall back to muted — unknown ≠ error.
        assert style.status_color("未知状态") == style.MUTED

    def test_mark_primary_is_presentation_only(self, qapp) -> None:
        from design_requirement_checker.ui import style

        button = QPushButton("保存")
        style.mark_primary(button)
        assert button.property("primary") is True
        # Visual marking never toggles enablement or text.
        assert button.isEnabled() is True
        assert button.text() == "保存"


class TestNavigationShell:
    """T2: 文档核查 / 检查项管理 tabs switch reliably and safely."""

    def test_tabs_switch_between_workspace_and_management(self, qapp) -> None:
        window = MainWindow(check_items=(_item("a"),))
        assert window._pages.currentIndex() == 0
        window._on_manage_clicked()
        assert window._nav_tabs.currentIndex() == 1
        assert window._pages.currentIndex() == 1
        window._nav_tabs.setCurrentIndex(0)
        assert window._pages.currentIndex() == 0
        window.close()

    def test_management_tab_disabled_during_background_work(self, qapp) -> None:
        window = MainWindow(check_items=(_item("a"),))
        assert window._nav_tabs.isTabEnabled(1) is True
        window._state = UiState.IMPORTING
        window._update_actions()
        assert window._nav_tabs.isTabEnabled(1) is False
        window._state = UiState.VERIFYING
        window._update_actions()
        assert window._nav_tabs.isTabEnabled(1) is False
        window.close()

    def test_tab_count_reflects_baseline_size(self, qapp) -> None:
        window = MainWindow(check_items=(_item("a"),))
        assert "(1)" in window._nav_tabs.tabText(1)
        window.set_check_items((_item("a"), _item("b", phrase="功能B")), baseline_id="bid")
        assert "(2)" in window._nav_tabs.tabText(1)
        window.close()


class TestSummaryCards:
    """T4: prototype summary cards — counts by domain state, 描述差异 orthogonal."""

    def test_cards_reflect_domain_counts(self, qapp) -> None:
        window = _window_with_results(
            qapp,
            (
                _result("c1", status=CheckStatus.CONFIGURED),
                _result(
                    "c2",
                    status=CheckStatus.CONFIGURED,
                    comparison_state=ComparisonState.DIFFERENT,
                ),
                _result("m1", status=CheckStatus.MISSING),
                _result("s1", status=CheckStatus.STRUCK_OUT),
                _result("u1", status=None, resolution=Resolution.UNRESOLVED),
            ),
        )
        values = window._summary_card_values
        assert values["total"].text() == "5"  # cfg + miss + struck + unresolved
        assert values["configured"].text() == "2"
        assert values["missing"].text() == "1"
        assert values["struck_out"].text() == "1"
        assert values["unresolved"].text() == "1"
        assert values["different"].text() == "1"  # counted separately
        window.close()

    def test_cards_hidden_without_results(self, qapp) -> None:
        window = MainWindow(check_items=(_item(),))
        assert window._summary_cards_row.isHidden() is True
        window.close()

    def test_cards_hidden_after_results_cleared(self, qapp) -> None:
        window = _window_with_results(qapp, (_result("c1", status=CheckStatus.CONFIGURED),))
        assert window._summary_cards_row.isHidden() is False
        # Baseline change invalidates results → stale counts must disappear.
        window.set_check_items((_item("a"), _item("b", phrase="功能B")), baseline_id="bid")
        assert window._summary_cards_row.isHidden() is True
        # A cancelled rerun never shows old counts either.
        gen = window.start_verification()
        window.complete_verification(gen, (_result("c2", status=CheckStatus.CONFIGURED),))
        assert window._summary_cards_row.isHidden() is False
        window.cancel_verification()
        assert window._summary_cards_row.isHidden() is True
        assert window._result_list.model().rowCount() == 0
        assert window._detail_result is None
        window.close()


class TestResultReviewWorkspace:
    """T5 structural parity: prototype .workspace-grid / .result-row / .detail."""

    def test_list_pane_has_heading_and_visible_count(self, qapp) -> None:
        from PySide6.QtWidgets import QLabel

        window = _window_with_results(qapp, self._three_results())
        pane_title = window.findChild(QLabel, "paneTitle")
        assert pane_title is not None and pane_title.text() == "检查项"
        assert window._visible_count_label.text() == "显示 3 / 3"
        window.close()

    def test_native_row_exposes_packaged_automation_name(self, qapp) -> None:
        from dataclasses import replace

        from PySide6.QtGui import QAccessible

        result = _result("pkg01", status=CheckStatus.CONFIGURED)
        result = replace(result, check_item=replace(result.check_item, name="Alarm"))
        window = _window_with_results(qapp, (result,))
        window.show()
        qapp.processEvents()
        view = window._result_list
        row = view.currentIndex()
        assert view.indexWidget(row) is None
        assert row.data(Qt.ItemDataRole.UserRole) is result
        expected = "PKG01 · Alarm · 已配置"
        assert row.data() == row.data(Qt.ItemDataRole.AccessibleTextRole) == expected
        accessible = QAccessible.queryAccessibleInterface(view)
        assert accessible.child(0).text(QAccessible.Text.Name) == expected
        window.close()

    @pytest.mark.parametrize(
        "reason, reminder",
        [
            ("partial-strike-active-description", "部分划线"),
            ("struck-rows-with-active-description", "含已划除条款"),
            ("struck-with-active-description", "含已划除条款"),
            ("conflicting-key-parameters", "多处有效要求不一致"),
            ("leading-prohibition", ""),
        ],
    )
    def test_exception_includes_configured_reminders(self, qapp, reason, reminder) -> None:
        from dataclasses import replace

        result = replace(_result("a", status=CheckStatus.CONFIGURED), review_reasons=(reason,))
        window = _window_with_results(qapp, (result, _result("b", status=CheckStatus.CONFIGURED)))
        window._set_filter("仅异常")
        assert _visible_codes(window) == ["A"]
        row = window._result_list.currentIndex()
        assert row.data(Qt.ItemDataRole.AccessibleDescriptionRole) == reminder
        window.close()

    def test_first_visible_row_auto_selected(self, qapp) -> None:
        from PySide6.QtCore import Qt

        results = self._three_results()
        window = _window_with_results(qapp, results)
        # Ordering puts 未配置 first; the detail pane must show a current
        # result immediately (prototype renderResults selection rule).
        assert window._result_list.currentIndex().row() == 0
        selected = window._result_list.currentIndex().data(Qt.ItemDataRole.UserRole)
        assert selected.status is CheckStatus.MISSING
        assert "未配置" in window._detail_view.toPlainText()
        window.close()

    def test_surviving_selection_kept_on_filter_change(self, qapp) -> None:
        from PySide6.QtCore import Qt

        results = self._three_results()
        window = _window_with_results(qapp, results)
        from PySide6.QtCore import QPersistentModelIndex

        _select_row(window, 1)
        current = QPersistentModelIndex(window._result_list.currentIndex())
        assert current.data(Qt.ItemDataRole.UserRole) is results[2]
        window._set_filter("已划除")
        assert window._result_list.model().rowCount() == 1
        selected = window._result_list.currentIndex().data(Qt.ItemDataRole.UserRole)
        assert selected is results[2]
        assert current.isValid() and current.row() == 0
        window.close()

    def test_replacing_run_releases_old_row_and_layout(self, qapp) -> None:
        window = _window_with_results(qapp, self._three_results())
        window.show()
        qapp.processEvents()
        view = window._result_list
        previous = weakref.ref(window.results[1])
        assert view.visualRect(view.currentIndex()).height() > 0
        window._search_input.setText("  NaMe-C ")
        assert _visible_codes(window) == ["C"]
        assert previous() is not None
        generation = window.start_verification()
        assert previous() is None
        replacement = _result("c", status=CheckStatus.MISSING)
        assert window.complete_verification(generation, (replacement,))
        assert view.currentIndex().data(Qt.ItemDataRole.UserRole) is replacement
        assert window._detail_result is replacement
        window.close()

    def test_selection_bar_marks_current_row(self, qapp) -> None:
        from PySide6.QtTest import QTest

        window = _window_with_results(qapp, self._three_results())
        window.show()
        qapp.processEvents()
        view = window._result_list
        assert _row_color(view, 0, 1) == "#245ba5"
        assert _row_color(view, 0, 8) == "#eaf1fb"
        target = view.visualRect(view.model().index(1, 0)).center()
        QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=target)
        assert _row_color(view, 0, 1) == _row_color(view, 0, 8) == "#ffffff"
        assert _row_color(view, 1, 1) == "#245ba5"
        assert window._detail_result is window.results[2]
        window.close()

    def test_detail_shows_comparison_block_headings(self, qapp) -> None:
        result = _result_with_evidence("a", status=CheckStatus.CONFIGURED, evidence=(_evidence(),))
        window = MainWindow(check_items=(_item(),))
        window._show_detail(result)
        text = window._detail_view.toPlainText()
        assert "预期要求 · 检查基准" in text
        assert "实际内容 · 检测文档" in text
        assert "匹配证据" in text
        window.close()

    def test_detail_context_section_is_prev_current_next(self, qapp) -> None:
        document = Document(
            document_id="doc-ui",
            filename="ui.docx",
            content_fingerprint="fp",
            blocks=(
                _block("body:p0", "前文段落"),
                _block("body:p1", "门控延时功能已配置"),
                _block("body:p2", "后文段落"),
            ),
            coverage=Coverage.COMPLETE,
        )
        ev = _evidence(block_id="body:p1", requirement_text="门控延时")
        result = _result_with_evidence("a", status=CheckStatus.CONFIGURED, evidence=(ev,))
        window = MainWindow(check_items=(_item(),))
        window.set_document(document)
        window._show_detail(result)
        text = window._detail_view.toPlainText()
        assert "原文上下文" in text
        assert "上一段" in text
        assert "当前 · 匹配位置" in text
        assert "下一段" in text
        window.close()

    @staticmethod
    def _three_results():
        return (
            _result("c", status=CheckStatus.CONFIGURED),
            _result("m", status=CheckStatus.MISSING),
            _result("s", status=CheckStatus.STRUCK_OUT),
        )


class TestFooterAndResponsiveChecks:
    """T8 — persistent footer disclaimer plus long-content / bounded-scale
    robustness. Structural assertions only: no pixel or golden values, so
    nothing here can break under Windows DPI scaling."""

    def test_footer_disclaimer_is_a_persistent_status_note(self, qapp) -> None:
        from PySide6.QtWidgets import QLabel

        window = MainWindow(check_items=(_item(),))
        notes = [w.text() for w in window.statusBar().findChildren(QLabel)]
        assert "工程师负责最终判断 · 已配置 ≠ 描述符合要求" in notes
        # The footer note is permanent — a transient message never removes it.
        window.statusBar().showMessage("核查完成")
        notes = [w.text() for w in window.statusBar().findChildren(QLabel)]
        assert "工程师负责最终判断 · 已配置 ≠ 描述符合要求" in notes
        assert window.statusBar().currentMessage() == "核查完成"
        window.close()

    def test_minimum_size_fits_1024x600_and_default_is_1440x900(self, qapp) -> None:
        window = MainWindow(check_items=(_item(),))
        assert window.minimumSize().width() <= 1024
        assert window.minimumSize().height() <= 600
        assert (window.width() >= 1440) and (window.height() >= 900)
        window.close()

    def test_resize_is_inert_to_selection_and_detail(self, qapp) -> None:
        window = _window_with_results(qapp, (_result("m", status=CheckStatus.MISSING),))
        assert window._result_list.currentIndex().row() == 0
        detail_before = window._detail_view.toPlainText()
        window.resize(1024, 600)
        qapp.processEvents()
        window.resize(1440, 900)
        qapp.processEvents()
        assert window._result_list.currentIndex().row() == 0
        assert window._detail_view.toPlainText() == detail_before
        window.close()

    def test_long_filename_renders_fully_in_document_bar(self, qapp) -> None:
        long_name = "整车控制器电源管理" + "与门控延时需求说明" * 20 + ".docx"
        document = Document(
            document_id="doc-ui",
            filename=long_name,
            content_fingerprint="ui-fingerprint",
            blocks=(_block("body:p0", "功能A"),),
            coverage=Coverage.COMPLETE,
        )
        window = MainWindow(check_items=(_item(),))
        window.set_document(document)
        assert window._doc_name_label.text() == long_name  # never truncated
        assert window._doc_name_label.wordWrap()  # wraps, no off-window text
        window.close()

    def test_long_chinese_name_renders_in_row_and_detail(self, qapp) -> None:
        long_name = "带过压保护与短路保护功能的门控延时上电输出控制" * 4
        long_item = CheckItem(
            item_id="long",
            code="L-01",
            name=long_name,
            detection_phrase="门控延时",
            aliases=(),
        )
        result = CheckResult(
            check_item=long_item,
            document_id="doc-ui",
            resolution=Resolution.RESOLVED,
            status=CheckStatus.CONFIGURED,
            evidence=(),
            comparison_state=ComparisonState.NOT_COMPARED,
            comparison_reason="",
            review_reasons=(),
            rule_revision="r1",
        )
        window = _window_with_results(qapp, (result,))
        assert window._result_list.model().rowCount() == 1
        assert long_name in window._result_list.model().index(0, 0).data()
        window._show_detail(result)
        assert long_name in window._detail_view.toPlainText()
        window.close()

    def test_hundred_plus_results_render_with_visible_count(self, qapp) -> None:
        results = tuple(_result(f"r{i}", status=CheckStatus.CONFIGURED) for i in range(120))
        window = _window_with_results(qapp, results)
        assert window._result_list.model().rowCount() == 120
        assert window._visible_count_label.text() == "显示 120 / 120"
        assert window._result_list.currentIndex().row() == 0  # selection still sound
        window.close()

    def test_hundred_plus_checklist_items_render_with_row_actions(self, qapp) -> None:
        items = tuple(_item(f"i{i}", phrase=f"功能{i}") for i in range(120))
        window = MainWindow(check_items=items)
        page = window._management_page
        assert page._table is None
        assert page._count_label.text() == "共 120 项"
        window._on_manage_clicked()
        assert page._table.rowCount() == 120
        # The last row still carries its own action buttons.
        assert page._table.cellWidget(119, 6) is not None
        window.close()


class TestPrototypeProportions:
    """Layout contracts use logical sizes, never screenshot pixels."""

    def test_body_type_and_controls_have_explicit_readable_scale(self, qapp) -> None:
        from design_requirement_checker.ui import style

        style.apply_app_style(qapp)
        window = MainWindow(check_items=(_item(),))
        window.show()
        qapp.processEvents()
        assert qapp.font().pointSizeF() == 10.5
        assert window._import_button.height() >= 34
        assert window._run_button.height() >= 34
        assert window.statusBar().height() >= 32
        page = window._pages.widget(0)
        margins = page.layout().contentsMargins()
        assert (margins.left(), margins.top(), margins.right()) == (24, 18, 24)
        window.close()

    def test_shell_and_empty_card_are_bounded_at_both_window_sizes(self, qapp) -> None:
        from PySide6.QtWidgets import QWidget

        from design_requirement_checker.ui import style

        style.apply_app_style(qapp)
        window = MainWindow(check_items=(_item(),))
        window.show()
        for width, height in ((1440, 900), (1024, 600)):
            window.resize(width, height)
            qapp.processEvents()
            header = window.findChild(QWidget, "appHeader")
            nav = window.findChild(QWidget, "appNav")
            card = window.findChild(QWidget, "emptyStateCard")
            assert header.height() >= 76
            assert nav.height() >= 48
            assert card.maximumWidth() == 800
            assert card.width() <= 800
            assert card.height() < window._workspace_stack.height()
            assert abs(card.geometry().center().x() - card.parentWidget().rect().center().x()) <= 1
            assert window._empty_import_button.isVisible()
            assert window._empty_import_button.height() >= 34
            assert window._empty_import_button.text() == "选择 DOCX 文件"
            assert window._nav_tabs.tabRect(1).right() < window._nav_tabs.width()
        window.close()

    def test_document_information_can_wrap_without_displacing_actions(self, qapp) -> None:
        from PySide6.QtWidgets import QWidget

        window = MainWindow(check_items=(_item(),))
        window.set_document(
            Document(
                document_id="doc-ui",
                filename="设计开发要求及整车控制器电源管理说明" * 8 + ".docx",
                content_fingerprint="fingerprint",
                blocks=(_block("body:p0", "功能A"),),
                coverage=Coverage.COMPLETE,
            )
        )
        window.resize(1024, 600)
        window.show()
        qapp.processEvents()
        bar = window.findChild(QWidget, "documentBar")
        assert window.width() == 1024
        assert window._doc_name_label.wordWrap()
        for button in (window._import_button, window._run_button, window._cancel_button):
            assert button.isVisible()
            assert bar.rect().contains(button.mapTo(bar, button.rect().bottomRight()))
        assert window._doc_name_label.height() >= window._doc_name_label.heightForWidth(
            window._doc_name_label.width()
        )
        window.close()

    def test_review_hierarchy_search_and_splitter_at_reference_sizes(self, qapp) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QLabel

        window = _window_with_results(
            qapp,
            (_result("m", status=CheckStatus.MISSING), _result("c", status=CheckStatus.CONFIGURED)),
        )
        window.show()
        qapp.processEvents()
        assert window._summary_card_values["total"].font().pointSizeF() >= 16
        assert all(
            label.frameWidth() == 0 for label in window._summary_cards_row.findChildren(QLabel)
        )
        assert window._search_input.maximumWidth() <= 300
        _select_row(window, 1)
        for size in ((1440, 900), (1024, 600)):
            window.resize(*size)
            qapp.processEvents()
            left, right = window._splitter.sizes()
            assert 0.36 <= left / (left + right) <= 0.44
            assert (
                window._result_list.currentIndex().data(Qt.ItemDataRole.UserRole).status
                is CheckStatus.CONFIGURED
            )
        window.close()

    def test_compact_results_keep_controls_and_long_names_readable(self, qapp) -> None:
        from PySide6.QtGui import QFont, QFontMetrics

        from design_requirement_checker.ui import style

        style.apply_app_style(qapp)
        long_name = "门控制与电源管理的完整工程功能名称" * 6
        item = CheckItem(item_id="long", code="DC-001", name=long_name, detection_phrase="门控制")
        result = CheckResult(
            check_item=item,
            document_id="doc-ui",
            resolution=Resolution.RESOLVED,
            status=CheckStatus.MISSING,
            evidence=(),
            comparison_state=ComparisonState.NOT_COMPARED,
            comparison_reason="nothing-to-compare",
            review_reasons=(),
            rule_revision="r1",
        )
        window = _window_with_results(qapp, (result,))
        window.show()
        row_heights = []
        for width, height in ((1024, 600), (1440, 900)):
            window.resize(width, height)
            qapp.processEvents()
            assert (window.width(), window.height()) == (width, height)
            for control in (
                *window._filter_buttons.values(),
                window._search_input,
                window._import_button,
                window._run_button,
                window._cancel_button,
            ):
                assert control.isVisible()
                assert window.rect().contains(
                    control.rect().translated(control.mapTo(window, control.rect().topLeft()))
                )
            view = window._result_list
            row = view.visualRect(view.currentIndex())
            row_heights.append(row.height())
            font = QFont(view.font())
            font.setBold(True)
            # Even using the entire viewport for the name requires several lines.
            metrics = QFontMetrics(font)
            lines = metrics.horizontalAdvance(long_name) // view.viewport().width() + 1
            assert row.height() >= lines * metrics.height()
            assert long_name in view.currentIndex().data(Qt.ItemDataRole.AccessibleTextRole)
            assert window._result_list.horizontalScrollBar().maximum() == 0
            if width == 1024:
                search_top = window._search_input.mapTo(
                    window, window._search_input.rect().topLeft()
                ).y()
                filters_bottom = max(
                    button.mapTo(window, button.rect().bottomLeft()).y()
                    for button in window._filter_buttons.values()
                )
                assert search_top > filters_bottom
        assert row_heights[0] > row_heights[1]
        window.close()


def test_incremental_checklist_loads_latest_hidden_snapshot_and_preserves_draft(
    qapp, f11_window, monkeypatch
):
    from PySide6.QtWidgets import QMessageBox, QTableWidget

    from design_requirement_checker import application
    from design_requirement_checker.domain import Market

    window, _ = f11_window
    window.show()
    page = window._management_page
    window._market_selector.setCurrentIndex(1)
    qapp.processEvents()
    assert page._table is None and page.findChild(QTableWidget) is None
    assert page.current_items() == (_item("it"),)
    assert page._enabled_label.text() == "已启用 1 项"
    window._nav_tabs.setCurrentIndex(1)
    table = page._table
    actions = table.cellWidget(0, 6)
    _market_action(actions, "禁用").click()
    draft = page.current_items()
    assert not draft[0].enabled and page._enabled_label.text() == "已启用 0 项"
    window._nav_tabs.setCurrentIndex(0)
    monkeypatch.setattr(window, "_confirm_market_switch", lambda _dest: "stay")
    window._market_selector.setCurrentIndex(0)
    assert window._market_selector.currentData() == Market.IT
    assert "未保存" in window._nav_tabs.tabText(1)
    window._nav_tabs.setCurrentIndex(1)
    assert page.current_items() == draft and page._table is table
    assert table.cellWidget(0, 6) is actions and table.currentRow() == 0
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: None)

    def denied(*args, **kwargs):
        raise PermissionError("synthetic failure")

    with monkeypatch.context() as patch:
        patch.setattr(application, "save_market_baseline", denied)
        _market_action(page, "保存基准").click()
    assert table.cellWidget(0, 6) is actions and page.current_items() == draft
    assert application.load_market_baseline(Market.IT).items == (_item("it"),)
    _market_action(actions, "启用").click()
    assert not window._has_pending_draft()
    window._nav_tabs.setCurrentIndex(0)
    window._market_selector.setCurrentIndex(0)
    assert page.current_items() == (_item("uk"),)
    assert page._count_label.text() == "共 1 项" and page._enabled_label.text() == "已启用 1 项"
    assert table.rowCount() == 0
    window._nav_tabs.setCurrentIndex(1)
    assert table.item(0, 5).data(Qt.ItemDataRole.UserRole) == "uk"


def test_incremental_checklist_snapshot_and_counts_before_activation(qapp, worker_window):
    from dataclasses import replace

    from design_requirement_checker.domain import Market

    window = worker_window(check_items=(_item(),), market=Market.UK)
    page = window._management_page
    new_items = (_item("one"), replace(_item("two"), enabled=False))
    window.set_check_items(new_items)
    assert page._table is None
    assert page.current_items() == new_items
    assert page._count_label.text() == "共 2 项" and page._enabled_label.text() == "已启用 1 项"
    assert not window._has_pending_draft()
    window._on_manage_clicked()
    assert page._table.rowCount() == 2
    assert page._table.item(1, 5).text() == "禁用"


def test_f11_draft_across_tabs(qapp, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QMessageBox

    from design_requirement_checker import baseline_store

    baseline_path = tmp_path / "baseline.json"
    monkeypatch.setattr(baseline_store, "default_path", lambda: baseline_path)
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)
    window = MainWindow(check_items=(_item(),))
    document = _document(_block("body:p0", "功能"))
    window.set_document(document)
    generation = window.start_verification()
    window.complete_verification(generation, _completed_outcome(document).results)
    assert window.results
    window._nav_tabs.setCurrentIndex(1)
    page = window._management_page
    _checklist_action(page, "禁用").click()
    window._nav_tabs.setCurrentIndex(0)
    assert window.results == ()
    assert not window._run_button.isEnabled()
    assert window._summary_cards_row.isHidden()
    assert not window._detail_view.toPlainText()
    window._on_run_clicked()
    assert window.state is UiState.READY
    window._nav_tabs.setCurrentIndex(1)
    assert not page.current_items()[0].enabled
    _checklist_action(page, "启用").click()
    assert "无待保存更改" in page._feedback_label.text()
    window._nav_tabs.setCurrentIndex(0)
    assert window._run_button.isEnabled()
    window._nav_tabs.setCurrentIndex(1)
    _checklist_action(page, "禁用").click()
    next(button for button in page.findChildren(QPushButton) if button.text() == "保存基准").click()
    reopened, _, _ = baseline_store.load_baseline(baseline_path)
    assert reopened[0].item_id == "a"
    assert not reopened[0].enabled
    window._nav_tabs.setCurrentIndex(0)
    assert not window._run_button.isEnabled()
    window.close()


@pytest.mark.parametrize("terminal", ["success", "cancelled", "error"])
def test_f11_late_verification(qapp, monkeypatch, worker_window, terminal):
    from design_requirement_checker import application

    entered_old, entered_new = threading.Event(), threading.Event()
    release_old, release_new = threading.Event(), threading.Event()
    calls = []

    def controlled_verify(document, items, cancel_check=None):
        calls.append(cancel_check)
        if len(calls) == 1:
            entered_old.set()
            assert release_old.wait(5)
            if terminal == "error":
                raise RuntimeError("stale failure")
            if terminal == "cancelled":
                return VerificationOutcome(
                    document.document_id, document.coverage, (), VerificationState.CANCELLED, ()
                )
        else:
            entered_new.set()
            assert release_new.wait(5)
        return _completed_outcome(document)

    monkeypatch.setattr(application, "verify_document", controlled_verify)
    window = worker_window(check_items=(_item(),))
    window.set_document(_document(_block("body:p0", "功能")))
    window._run_button.click()
    assert entered_old.wait(5)
    old_thread = window._thread
    try:
        window.set_check_items((_item(),))
        assert calls[0]()
        window._run_button.click()
        assert entered_new.wait(5)
        current_thread = window._thread
        release_old.set()
        assert _process_until(
            qapp, lambda: old_thread not in window._active_threads, timeout_ms=4000
        )
        assert window._thread is current_thread
        assert window.state is UiState.VERIFYING
        _assert_query_controls(window, False)
        assert not window._progress.isHidden()
        assert window.results == ()
        release_new.set()
        assert _process_until(
            qapp,
            lambda: window.state is UiState.COMPLETED and not window._active_threads,
            timeout_ms=4000,
        )
        assert len(window.results) == 1
    finally:
        release_old.set()
        release_new.set()


@pytest.fixture
def f11_window(qapp, monkeypatch, tmp_path, worker_window):
    from design_requirement_checker import application, baseline_store
    from design_requirement_checker.domain import Market

    monkeypatch.setattr(baseline_store, "default_path", lambda: tmp_path / "baseline.json")
    uk_id = application.save_market_baseline(Market.UK, (_item("uk"),))
    it_id = application.save_market_baseline(Market.IT, (_item("it"),))
    return (
        worker_window(
            check_items=(_item("uk"),),
            baseline_id=uk_id,
            market=Market.UK,
            market_baseline=application.load_market_baseline(Market.UK),
        ),
        it_id,
    )


@pytest.mark.parametrize("filter_name, query", [("未配置", ""), ("全部", "制动踏板")])
def test_switch_resets_query_and_shows_new_markets_unresolved_result(
    qapp, f11_window, filter_name, query
):
    from dataclasses import replace

    window, _ = f11_window
    block = replace(_block("body:p0", "功能"), runs=(_run("功能", None),))
    window.set_document(_document(block))
    window._run_button.click()
    assert _process_until(qapp, lambda: window.state is UiState.COMPLETED)
    window._filter_buttons[filter_name].click()
    window._search_input.setText(query)
    assert _visible_codes(window) == []
    _assert_query_controls(window, True)
    window._market_selector.setCurrentIndex(1)
    assert window.state is UiState.READY
    _assert_query_controls(window, False)
    assert window._filter_buttons["全部"].isChecked()
    assert window._search_input.text() == ""
    window._run_button.click()
    assert _process_until(qapp, lambda: window.state is UiState.COMPLETED)
    _assert_query_controls(window, True)
    assert _visible_codes(window) == ["IT"]
    assert window._detail_result.resolution is Resolution.UNRESOLVED
    assert "待人工核查" in window._detail_view.toPlainText()


def _set_market_query(window):
    window.set_document(_document(_block("body:p0", "无匹配项")))
    assert window.complete_verification(
        window.start_verification(), (_result("it", status=CheckStatus.MISSING),)
    )
    window._filter_buttons["未配置"].click()
    window._search_input.setText("IT")


def test_failed_market_selection_preserves_visible_results_and_query(f11_window, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from design_requirement_checker import application

    def cannot_select(market):
        raise OSError("synthetic selection failure")

    window, _ = f11_window
    window._market_selector.setCurrentIndex(1)
    _set_market_query(window)
    result = window._detail_result
    monkeypatch.setattr(application, "select_market", cannot_select)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: None)
    window._market_selector.setCurrentIndex(0)
    assert window._market_selector.currentText() == "意大利"
    assert window._filter_buttons["未配置"].isChecked()
    assert window._search_input.text() == "IT"
    assert window._detail_result is result and _visible_codes(window) == ["IT"]
    _assert_query_controls(window, True)


def test_same_market_reload_keeps_query(f11_window):
    window, _ = f11_window
    window._market_selector.setCurrentIndex(1)
    _set_market_query(window)
    window._market_reload.click()
    assert window.state is UiState.READY
    assert window._filter_buttons["未配置"].isChecked()
    assert window._search_input.text() == "IT"
    _assert_query_controls(window, False)


def test_f11_market_workspace(f11_window, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    window, _ = f11_window
    assert window.windowTitle() == "设计开发要求核查工具"
    assert window._market_selector.currentText() == "英国"
    assert "英国" in window._empty_caption.text() and "1" in window._empty_caption.text()
    assert not window._run_button.isEnabled()
    picked = []
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", lambda *args, **kwargs: (picked.append(True) or "", "")
    )
    window._empty_import_button.click()
    window._import_button.click()
    assert picked == [True, True]
    window._market_selector.setCurrentIndex(1)
    assert "意大利" in window._empty_caption.text()
    window._nav_tabs.setCurrentIndex(1)
    assert window._market_selector.currentText() == "意大利"
    assert window._management_page.current_items() == (_item("it"),)
    window._nav_tabs.setCurrentIndex(0)
    window.set_document(_document(_block("body:p0", "功能")))
    assert window._run_button.isEnabled()
    assert "本次核查范围" in window._scope_title.text()
    assert "IT" in window._scope_label.text() and "name-it" in window._scope_label.text()


@pytest.mark.parametrize(
    ("decision", "switched", "saved"),
    [
        ("留在当前市场", False, False),
        ("escape", False, False),
        ("放弃更改并切换", True, False),
        ("保存并切换", True, True),
    ],
)
def test_f11_dirty_switch(f11_window, decision, switched, saved):
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QMessageBox

    from design_requirement_checker import application
    from design_requirement_checker.domain import Market

    window, it_id = f11_window
    window._market_selector.setCurrentIndex(1)
    _set_market_query(window)
    window._nav_tabs.setCurrentIndex(1)
    page = window._management_page
    _checklist_action(page, "禁用").click()
    seen = []

    def choose():
        dialog = QApplication.activeModalWidget()
        if not isinstance(dialog, QMessageBox):
            return
        seen.append(
            (dialog.text(), dialog.informativeText(), window._market_selector.currentText())
        )
        if decision == "escape":
            QTest.keyClick(dialog, Qt.Key.Key_Escape)
        else:
            button = next(b for b in dialog.buttons() if b.text() == decision)
            button.click()

    QTimer.singleShot(0, choose)
    window._market_selector.setCurrentIndex(0)
    assert seen and "英国" in seen[0][0] and "意大利" in seen[0][1] and seen[0][2] == "意大利"
    assert application.selected_market() is (Market.UK if switched else Market.IT)
    assert application.load_market_baseline(Market.UK).items == (_item("uk"),)
    loaded = application.load_market_baseline(Market.IT)
    assert loaded.baseline_id == it_id
    assert loaded.items[0].enabled is not saved
    assert window._search_input.text() == ("" if switched else "IT")
    assert page._unsaved_label.isHidden() is switched
    assert ("未保存" in window._nav_tabs.tabText(1)) is not switched
    assert window._filter_buttons["全部" if switched else "未配置"].isChecked()
    if switched:
        window._market_selector.setCurrentIndex(1)
        assert page.current_items()[0].enabled is not saved
    else:
        assert not page.current_items()[0].enabled


@pytest.mark.parametrize("failure_phase", [1, 2])
def test_f11_failed_switch_save(f11_window, monkeypatch, failure_phase):
    from PySide6.QtWidgets import QMessageBox

    from design_requirement_checker import application, baseline_store
    from design_requirement_checker.domain import Market

    window, it_id = f11_window
    window._market_selector.setCurrentIndex(1)
    _set_market_query(window)
    window._nav_tabs.setCurrentIndex(1)
    page = window._management_page
    _checklist_action(page, "禁用").click()
    errors = []
    monkeypatch.setattr(
        QMessageBox, "critical", lambda parent, title, message: errors.append(message)
    )
    monkeypatch.setattr(window, "_confirm_market_switch", lambda market: "save")

    phase_replace = baseline_store._phase_replace

    def fail(*args, phase):
        if phase == failure_phase:
            raise OSError("controlled disk failure")
        phase_replace(*args, phase=phase)

    with monkeypatch.context() as patch:
        patch.setattr(baseline_store, "_phase_replace", fail)
        window._market_selector.setCurrentIndex(0)
    assert errors and "controlled disk failure" in errors[0]
    assert "未保存" in window._nav_tabs.tabText(1)
    assert not page._unsaved_label.isHidden()
    assert window._search_input.text() == "IT"
    assert window._filter_buttons["未配置"].isChecked()
    assert window._market_selector.currentText() == "意大利"
    assert application.selected_market() is Market.IT
    assert not page.current_items()[0].enabled
    assert application.load_market_baseline(Market.IT).items[0].enabled
    window._market_selector.setCurrentIndex(0)
    assert window._market_selector.currentText() == "英国"
    loaded = application.load_market_baseline(Market.IT)
    assert not loaded.items[0].enabled and loaded.baseline_id == it_id


def test_f11_switch_to_damaged_market_then_replace(f11_window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from design_requirement_checker import application
    from design_requirement_checker.domain import Market

    window, _ = f11_window
    original_id = window._baseline_id
    italy = tmp_path / "markets" / "IT" / "baseline.json"
    italy.write_bytes(b"invalid")
    window._market_selector.setCurrentIndex(1)
    assert window._baseline_load_state == "load-error"
    assert not window._baseline_banner.isHidden()
    assert window._baseline_id == ""
    assert window._management_page.current_items() == ()
    assert "0" in window._empty_caption.text()
    window.set_document(_document(_block("body:p0", "功能")))
    assert not window._run_button.isEnabled()
    assert "当前市场没有启用的检查项" in window._scope_label.text()
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    assert window._save_baseline_snapshot((_item("new"),))
    saved = application.load_market_baseline(Market.IT)
    assert saved.baseline_id and saved.baseline_id != original_id
    assert saved.items == (_item("new"),)
    window._market_selector.setCurrentIndex(0)
    assert window._baseline_id == original_id
    assert window._baseline_banner.isHidden()


def test_f11_two_market_document(qapp, tmp_path, monkeypatch, worker_window):
    from dataclasses import replace

    from PySide6.QtWidgets import QFileDialog

    from design_requirement_checker import application, baseline_store
    from design_requirement_checker.domain import Market

    monkeypatch.setattr(baseline_store, "default_path", lambda: tmp_path / "baseline.json")
    docx = fixtures.build_gn_requirements(tmp_path / "timing.docx", (("延时2s", False),))
    original = docx.read_bytes()
    uk = CheckItem(
        "uk-timing", "GN36", "票机延时退电功能", "票机延时", expected_description="延时2s"
    )
    it = replace(uk, item_id="it-timing", expected_description="延时3s")
    disabled = replace(uk, item_id="disabled", code="DV", enabled=False)
    uk_id = application.save_market_baseline(Market.UK, (uk, disabled))
    application.save_market_baseline(Market.IT, (it,))
    catalog = application.initialize_market_catalog()
    window = worker_window(
        check_items=(uk, disabled),
        baseline_id=uk_id,
        market=Market.UK,
        catalog=catalog,
        market_baseline=application.load_market_baseline(Market.UK),
    )
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args, **kw: (str(docx), ""))
    window._empty_import_button.click()
    assert _process_until(
        qapp,
        lambda: window.state is UiState.READY and not window._active_threads,
        timeout_ms=4000,
    )
    imported = window._document
    assert imported is not None
    fingerprint = imported.content_fingerprint
    assert "GN36" in window._scope_label.text()
    assert "DV" not in window._scope_label.text()

    for current, expected_comparison in (
        (uk, ComparisonState.SAME),
        (it, ComparisonState.DIFFERENT),
    ):
        window._run_button.click()
        assert _process_until(
            qapp,
            lambda: window.state is UiState.COMPLETED and not window._active_threads,
            timeout_ms=4000,
        )
        (result,) = window.results
        assert result.check_item == current
        assert result.status is CheckStatus.CONFIGURED
        assert result.comparison_state is expected_comparison
        (evidence,) = [
            entry for entry in result.evidence if entry.match_type is MatchType.TABLE_DESCRIPTION
        ]
        assert evidence.block_id == "t0r1c2:table-cell:p0"
        assert evidence.raw_text == "延时2s"
        assert current.expected_description in window._detail_view.toPlainText()
        assert window._document is imported
        assert window._document.content_fingerprint == fingerprint
        assert result.document_id == imported.document_id
        assert docx.read_bytes() == original
        if current is uk:
            window._market_selector.setCurrentIndex(1)
            assert window.state is UiState.READY
            assert window.results == ()
            assert window._summary_cards_row.isHidden()
            assert not window._detail_view.toPlainText()
            assert window._result_list.model().rowCount() == 0


@pytest.mark.parametrize("late_failure", [False, True])
def test_f11_market_round_trip_during_run(qapp, f11_window, monkeypatch, late_failure):
    from design_requirement_checker import application

    real_verify = application.verify_document
    entered, release = threading.Event(), threading.Event()

    def hold(doc, items, cancel_check=None):
        entered.set()
        assert release.wait(5)
        assert cancel_check is not None and cancel_check()
        if late_failure:
            raise OSError("late UK failure")
        return real_verify(doc, items)

    window, _ = f11_window
    document = _document(_block("body:p0", "功能"))
    window.set_document(document)
    with monkeypatch.context() as patch:
        patch.setattr(application, "verify_document", hold)
        window._run_button.click()
        assert entered.wait(5)
        old_thread = window._thread
        try:
            window._market_selector.setCurrentIndex(1)
            window._market_selector.setCurrentIndex(0)
            assert window._market_selector.currentText() == "英国"
            assert window._run_button.isEnabled()
            release.set()
            assert _process_until(
                qapp, lambda: old_thread not in window._active_threads, timeout_ms=4000
            )
            assert window.state is UiState.READY
            assert window._document is document
            assert window.results == ()
            assert window._summary_cards_row.isHidden()
            assert not window._detail_view.toPlainText()
        finally:
            release.set()
    window._run_button.click()
    assert _process_until(
        qapp,
        lambda: window.state is UiState.COMPLETED and not window._active_threads,
        timeout_ms=4000,
    )
    (result,) = window.results
    assert result.check_item == _item("uk")


@pytest.fixture
def f12_window(f11_window):
    from design_requirement_checker import application

    window, _ = f11_window
    window.show()
    return window, application.initialize_market_catalog()


def _open_coverage_details(window, qapp):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QDialog, QPlainTextEdit

    notice = window._coverage_notice
    notice.details_button.click()
    qapp.processEvents()
    (dialog,) = (d for d in notice.findChildren(QDialog, "coverageDetails") if d.isVisible())
    body = dialog.findChild(QPlainTextEdit)
    assert body.isReadOnly()
    text = body.toPlainText()
    scroll = body.verticalScrollBar()
    scroll.setValue(scroll.maximum())
    assert scroll.value() == scroll.maximum()
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    assert not dialog.isVisible()
    return text


def test_review_warning_layout_long_list_keyboard_and_replacement(qapp, f12_window):
    from dataclasses import replace

    from PySide6.QtGui import QKeySequence
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QDialog, QPlainTextEdit

    window, _ = f12_window
    window.resize(1024, 600)
    complete = _document(_block("body:p0", "功能"))
    warnings = tuple(f"warning-{i}" for i in range(60)) + ("z-<b>last warning</b>",)
    window.set_document(replace(complete, coverage=Coverage.LIMITED, warnings=warnings))
    notice = window._coverage_notice
    notice.details_button.setFocus()
    QTest.keyClick(notice.details_button, Qt.Key.Key_Space)
    qapp.processEvents()
    dialog = notice.findChild(QDialog, "coverageDetails")
    assert dialog.isVisible()
    body = dialog.findChild(QPlainTextEdit)
    assert body.isReadOnly() and warnings[-1] in body.toPlainText()
    assert body.verticalScrollBar().maximum() > 0
    QTest.keySequence(body, QKeySequence(QKeySequence.StandardKey.MoveToEndOfDocument))
    assert body.textCursor().atEnd()
    assert warnings[-1] in body.textCursor().block().text()
    assert body.viewport().rect().contains(body.cursorRect().center())
    window.set_document(complete)
    assert not dialog.isVisible()
    assert notice.isHidden() and not notice.preview.text()


def test_review_warning_layout_preserves_detail_and_access(f12_window, tmp_path, qapp):
    from dataclasses import replace

    from PySide6.QtCore import QRect

    from design_requirement_checker.ui import style

    style.apply_app_style(qapp)
    window, catalog = f12_window
    window.apply_market_catalog(catalog)
    source = import_document(fixtures.build_excluded_parts(tmp_path / "sample.docx"))
    assert len(source.warnings) == 6
    for count in (6, 2, 0):
        document = replace(
            source,
            coverage=Coverage.LIMITED if count else Coverage.COMPLETE,
            warnings=source.warnings[:count],
        )
        window.set_document(document)
        results = verify_document(document, window._check_items).results
        assert window.complete_verification(window.start_verification(), results)
        for width, height in ((1440, 900), (1024, 600)):
            window.resize(width, height)
            qapp.processEvents()
            assert (window.width(), window.height()) == (width, height)
            detail = window._detail_view
            assert detail.viewport().height() >= 5 * detail.fontMetrics().lineSpacing()
            header = (window._market_selector, window._market_reload, window._manage_markets_button)
            assert len({control.height() for control in header}) == 1
            assert (
                len({control.mapTo(window, control.rect().topLeft()).y() for control in header})
                == 1
            )
            actions = [
                *header,
                window._import_button,
                window._run_button,
                window._cancel_button,
                window._search_input,
                *window._filter_buttons.values(),
            ]
            notice = window._coverage_notice
            assert notice.isVisible() is bool(count)
            assert notice.details_button.isEnabled() is bool(count)
            if count:
                actions.append(notice.details_button)
                assert "检查范围受限" in notice.summary.text()
                assert f"{count} 项警告" in notice.summary.text()
                assert notice.preview.isVisible() is (width == 1440)
                assert notice.summary.width() >= notice.summary.sizeHint().width()
                if notice.preview.isVisible():
                    assert notice.preview.text()
                    assert notice.preview.sizeHint().width() <= notice.preview.width() + 1
                text = _open_coverage_details(window, qapp)
                assert all(code in text for code in document.warnings)
                assert all(code not in text for code in source.warnings[count:])
                assert window._detail_result is results[0]
            occupied = []
            for control in actions:
                assert control.isVisible()
                assert control.height() >= control.minimumSizeHint().height()
                if isinstance(control, QPushButton):
                    assert control.width() >= control.minimumSizeHint().width()
                rect = QRect(control.mapTo(window, control.rect().topLeft()), control.size())
                assert window.rect().contains(rect)
                assert not any(rect.intersects(other) for other in occupied)
                occupied.append(rect)


def test_market_header_keeps_privacy_note_without_duplicate_badges(f12_window, qapp):
    from PySide6.QtWidgets import QLabel

    from design_requirement_checker.ui import style

    style.apply_app_style(qapp)
    window, catalog = f12_window
    window.apply_market_catalog(catalog)
    qapp.processEvents()
    labels = {label.text() for label in window.findChildren(QLabel) if label.isVisible()}
    assert "设计开发要求核查" in labels and "本地运行 · 不上传文件" in labels
    assert not {"DR", "本地"} & labels
    selector = window._market_selector
    assert selector.height() >= window._market_reload.height()
    assert selector.width() >= selector.fontMetrics().horizontalAdvance("意大利市场") + 36


@pytest.mark.parametrize("size", [(1024, 600), (1440, 900)])
def test_market_switch_uses_available_width_and_shows_filename_once(f12_window, qapp, size):
    from PySide6.QtWidgets import QLabel

    from design_requirement_checker.ui import style

    style.apply_app_style(qapp)
    window, catalog = f12_window
    window.apply_market_catalog(catalog)
    window.resize(*size)
    window.set_document(_document(_block("body:p0", "功能")))
    window._market_selector.setCurrentIndex(1)
    qapp.processEvents()
    state = window._doc_state_label
    assert state.isVisible() and "意大利" in state.text() and "重新核查" in state.text()
    assert state.contentsRect().width() >= state.fontMetrics().horizontalAdvance(state.text())
    labels = [label.text() for label in window.findChildren(QLabel) if label.isVisible()]
    assert sum("ui.docx" in text for text in labels) == 1
    assert window._doc_name_label.isVisible() and window._summary_label.isVisible()
    assert (
        "覆盖范围" in window._summary_label.text() and "文本块：1" in window._summary_label.text()
    )
    assert window._scope_scroll.verticalScrollBar().maximum() == 0
    assert window._run_button.isEnabled()


def test_market_scope_keeps_market_and_count_visible_when_scrolling(f12_window, qapp):
    from PySide6.QtWidgets import QLabel

    window, catalog = f12_window
    window.apply_market_catalog(catalog)
    window.set_check_items(tuple(_item(f"check-{i}") for i in range(100)))
    window.set_document(_document(_block("body:p0", "功能")))
    window.resize(1024, 600)
    qapp.processEvents()
    scroll = window._scope_scroll
    bar = scroll.verticalScrollBar()
    assert bar.maximum() > 0
    bar.setValue(bar.maximum())
    qapp.processEvents()
    fixed_labels = [
        label.text()
        for label in window.findChildren(QLabel)
        if label.isVisible() and not scroll.isAncestorOf(label)
    ]
    assert "本次核查范围" in fixed_labels
    assert any("英国" in text and "100 项" in text for text in fixed_labels)
    assert "CHECK-99" in window._scope_label.text()
    window._market_selector.setCurrentIndex(1)
    qapp.processEvents()
    assert bar.value() == 0 and "CHECK-99" not in window._scope_label.text()
    assert "name-it" in window._scope_label.text()
    window.start_verification()
    assert not window._scope_label.isVisible()


def test_rename_refreshes_market_switch_prompt_without_replacing_later_feedback(f12_window):
    from design_requirement_checker import application

    window, catalog = f12_window
    window.apply_market_catalog(catalog)
    window.set_document(_document(_block("body:p0", "功能")))
    window._market_selector.setCurrentIndex(1)
    window.apply_market_catalog(application.rename_market("IT", "南欧"))
    assert "南欧" in window._scope_summary.text()
    assert "南欧" in window._doc_state_label.text()
    assert "意大利" not in window._doc_state_label.text()
    window._market_reload.click()
    window.apply_market_catalog(application.rename_market("IT", "意大利"))
    assert "重新加载" in window._doc_state_label.text()


def test_dismiss_completed_assignment_survives_refresh_but_keeps_warnings(
    worker_window, tmp_path, monkeypatch
):
    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    root = tmp_path / "baseline.json"
    monkeypatch.setattr(store, "default_path", lambda: root)
    store.save_baseline(root, (_item("legacy"),), "legacy-id")
    app.initialize_market_catalog()
    receipt = app.assign_legacy_baseline(app.inspect_legacy_baseline(), "UK")
    catalog = app.current_market_catalog()
    window = worker_window(
        market="UK",
        catalog=catalog,
        market_baseline=app.load_market_baseline("UK"),
        check_items=(_item("legacy"),),
        baseline_id="legacy-id",
    )
    window.show_legacy_assignment(receipt)
    window.set_document(_document(_block("body:p0", "功能")))
    window.show()
    assert window._legacy_notice.isVisible() and "英国" in window._legacy_notice.text()
    close = next(
        (
            button
            for button in window.findChildren(QPushButton)
            if button.accessibleName() == "关闭旧版基准归属提示"
        ),
        None,
    )
    assert close is not None and close.isVisible() and close.isEnabled()
    close.click()
    assert not window._legacy_notice.isVisible() and not close.isVisible()
    assert not close.isEnabled()
    window._nav_tabs.setCurrentIndex(1)
    window.apply_market_catalog(app.current_market_catalog())
    window._nav_tabs.setCurrentIndex(0)
    assert not window._legacy_notice.isVisible() and not window._legacy_resume.isVisible()
    assert window._run_button.isEnabled()
    assert app.current_market_catalog() == catalog
    window.apply_market_catalog(app.delete_market(app.prepare_market_deletion("UK")).catalog)
    assert window._legacy_notice.isVisible() and "随后已删除" in window._legacy_notice.text()
    close.click()
    window.show_legacy_assignment(
        app.LegacyAssignmentResult(app.LegacyAssignmentStatus.CONFLICT, detail="目标已有基准")
    )
    assert window._legacy_notice.isVisible() and "目标已有基准" in window._legacy_notice.text()
    assert not close.isVisible() and not close.isEnabled()
    window._nav_tabs.setCurrentIndex(1)
    assert window._legacy_resume.isVisible()


def _with_market_dialog(window, drive):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QDialog

    errors = []
    handled = []

    def interact():
        dialog = QApplication.activeModalWidget()
        try:
            assert isinstance(dialog, QDialog) and dialog.windowTitle() == "市场管理"
            drive(dialog)
            handled.append(True)
        except Exception as exc:
            errors.append(exc)
        finally:
            if isinstance(dialog, QDialog):
                dialog.done(0)

    button = window._manage_markets_button
    assert button.isEnabled()
    QTimer.singleShot(0, interact)
    button.click()
    if errors:
        raise errors[0]
    assert handled == [True]


def _market_action(dialog, label):
    return next(button for button in dialog.findChildren(QPushButton) if button.text() == label)


def _checklist_action(page, label, row=0):
    # A page-wide search can still find retired buttons awaiting Qt deletion.
    return _market_action(page._table.cellWidget(row, 6), label)


def _answer_market_delete(answer, captured):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    def choose():
        dialog = QApplication.activeModalWidget()
        if isinstance(dialog, QMessageBox):
            captured.append(dialog.text())
            dialog.button(answer).click()

    QTimer.singleShot(0, choose)


def test_f12_manage_add_rename_and_keep_draft(f12_window):
    from design_requirement_checker import application

    window, catalog = f12_window
    window.apply_market_catalog(catalog)
    window._nav_tabs.setCurrentIndex(1)
    page = window._management_page
    _checklist_action(page, "禁用").click()
    draft = page.current_items()

    def drive(dialog):
        assert dialog._market_table.item(0, 0).text() == "英国"
        assert dialog._market_table.item(0, 1).text() == "1"
        assert dialog._market_table.item(0, 2).text() == "当前"
        assert not _market_action(dialog, "删除市场").isEnabled()
        _market_action(dialog, "新增市场").click()
        dialog._market_name_input.setText("   ")
        _market_action(dialog, "保存市场").click()
        assert "请输入" in dialog._market_feedback.text()
        dialog._market_name_input.setText("  France  ")
        _market_action(dialog, "保存市场").click()
        assert window._market_selector.currentText() == "英国"
        assert window._market_selector.itemText(2) == "France"
        assert dialog._market_table.item(2, 1).text() == "0"
        dialog._market_table.selectRow(0)
        _market_action(dialog, "编辑市场").click()
        dialog._market_name_input.setText(" france ")
        _market_action(dialog, "保存市场").click()
        assert "已存在" in dialog._market_feedback.text()
        dialog._market_name_input.setText("英国新区")
        _market_action(dialog, "保存市场").click()
        assert window._market_selector.currentText() == "英国新区"
        assert page.current_items() == draft
        assert not _market_action(dialog, "删除市场").isEnabled()

    _with_market_dialog(window, drive)
    persisted = application.current_market_catalog()
    assert persisted.selected_market == "UK"
    assert persisted.active_markets[0].display_name == "英国新区"
    assert application.load_market_baseline("UK").items == (_item("uk"),)


def test_f12_manage_confirms_delete_and_reports_cleanup_failure(f12_window, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from design_requirement_checker import application, baseline_store

    window, catalog = f12_window
    window.apply_market_catalog(catalog)
    document = _document(_block("body:p0", "功能"))
    window.set_document(document)
    generation = window.start_verification()
    window.complete_verification(generation, _completed_outcome(document).results)
    original = window.results

    def deny(*args, **kwargs):
        raise OSError("controlled filesystem failure")

    def drive(dialog):
        messages = []
        _answer_market_delete(QMessageBox.StandardButton.No, messages)
        _market_action(dialog, "删除市场").click()
        assert "英国" in messages[0] and "1" in messages[0] and "意大利" in messages[0]
        assert window.results == original
        assert window._market_selector.currentText() == "英国"

        with monkeypatch.context() as patch:
            patch.setattr(baseline_store, "_rename_durably", deny)
            _answer_market_delete(QMessageBox.StandardButton.Yes, messages)
            _market_action(dialog, "删除市场").click()
            assert "删除市场失败" in dialog._market_feedback.text()
            assert window._market_selector.currentText() == "英国"
            assert window.results == original

        with monkeypatch.context() as patch:
            patch.setattr(baseline_store, "_remove_retired_file", deny)
            _answer_market_delete(QMessageBox.StandardButton.Yes, messages)
            _market_action(dialog, "删除市场").click()
            assert "清理待重试" in dialog._market_feedback.text()
            assert window._market_selector.currentText() == "意大利"
            assert window._document is document
            assert window.results == () and window._summary_cards_row.isHidden()
            assert window._run_button.isEnabled()
            assert not _market_action(dialog, "删除市场").isEnabled()

    _with_market_dialog(window, drive)
    assert application.current_market_catalog().retired_markets[0].cleanup_state == "pending"


@pytest.mark.parametrize("operation", ["新增市场", "编辑市场"])
def test_f12_market_name_write_failure_keeps_input(f12_window, monkeypatch, operation):
    from design_requirement_checker import application, baseline_store

    window, catalog = f12_window
    window.apply_market_catalog(catalog)

    def deny(*args, **kwargs):
        raise OSError("controlled name write failure")

    def drive(dialog):
        _market_action(dialog, operation).click()
        dialog._market_name_input.setText("有待保存")
        with monkeypatch.context() as patch:
            patch.setattr(baseline_store, "_rename_durably", deny)
            _market_action(dialog, "保存市场").click()
        assert "controlled name write failure" in dialog._market_feedback.text()
        assert dialog._market_name_input.isVisible()
        assert dialog._market_name_input.text() == "有待保存"
        assert application.current_market_catalog() == catalog
        _market_action(dialog, "保存市场").click()
        assert "有待保存" in (
            entry.display_name for entry in application.current_market_catalog().active_markets
        )

    _with_market_dialog(window, drive)


@pytest.mark.parametrize("retire_current", [False, True])
def test_f12_delete_while_verifying(qapp, f12_window, monkeypatch, retire_current):
    from PySide6.QtWidgets import QMessageBox

    from design_requirement_checker import application

    window, catalog = f12_window
    window.apply_market_catalog(catalog)
    document = _document(_block("body:p0", "功能"))
    window.set_document(document)
    entered, release, cancelled = threading.Event(), threading.Event(), threading.Event()

    def hold(current, items, cancel_check=None):
        entered.set()
        assert release.wait(5)
        if cancel_check():
            cancelled.set()
        return _completed_outcome(current)

    monkeypatch.setattr(application, "verify_document", hold)
    window._run_button.click()
    assert entered.wait(5)
    worker = window._thread

    def drive(dialog):
        dialog._market_table.selectRow(0 if retire_current else 1)
        confirmation = []
        _answer_market_delete(QMessageBox.StandardButton.Yes, confirmation)
        _market_action(dialog, "删除市场").click()
        assert confirmation and ("英国" if retire_current else "意大利") in confirmation[0]
        assert window._document is document
        if retire_current:
            assert window._market_selector.currentText() == "意大利"
            assert window.state is UiState.READY
        else:
            assert window._market_selector.currentText() == "英国"
            assert window.state is UiState.VERIFYING

    try:
        _with_market_dialog(window, drive)
    finally:
        release.set()
    assert _process_until(qapp, lambda: worker not in window._active_threads, timeout_ms=4000)
    if retire_current:
        assert cancelled.is_set()
        assert window.state is UiState.READY
        assert window.results == ()
        assert window._summary_cards_row.isHidden()
        assert not window._detail_view.toPlainText()
    else:
        assert not cancelled.is_set()
        assert window.state is UiState.COMPLETED
        assert len(window.results) == 1


def test_f12_pending_legacy_target_cannot_be_deleted_in_dialog(f12_window, tmp_path, monkeypatch):
    from design_requirement_checker import application, baseline_store

    window, _ = f12_window
    window.apply_market_catalog(application.current_market_catalog())
    path = tmp_path / "baseline.json"
    baseline_store.save_baseline(path, (_item("legacy"),), "legacy-id")
    france = application.add_market("France").active_markets[-1]

    def fail_publish(*args):
        raise OSError("controlled interruption before install")

    with monkeypatch.context() as patch:
        patch.setattr(baseline_store, "_publish_legacy_copy", fail_publish)
        result = application.assign_legacy_baseline(
            application.inspect_legacy_baseline(), france.market_id
        )
        assert result.status.value == "error"

    def drive(dialog):
        dialog._market_table.selectRow(2)
        assert dialog._market_table.item(2, 0).text() == "France"
        assert not _market_action(dialog, "删除市场").isEnabled()
        assert "旧版基准归属" in dialog._delete_hint.text()

    _with_market_dialog(window, drive)
    assert application.current_market_catalog().legacy_assignment.status.value == "pending"


def test_f12_manage_reconciles_retirement_after_ambiguous_commit(f12_window, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from design_requirement_checker import application, baseline_store

    window, catalog = f12_window
    window.apply_market_catalog(catalog)
    rename = baseline_store._rename_durably

    def replaced_then_error(source, destination, *, replace_existing):
        rename(source, destination, replace_existing=replace_existing)
        if destination.name == "index.json":
            raise OSError("controlled interruption after retirement replacement")

    def drive(dialog):
        with monkeypatch.context() as patch:
            patch.setattr(baseline_store, "_rename_durably", replaced_then_error)
            _answer_market_delete(QMessageBox.StandardButton.Yes, [])
            _market_action(dialog, "删除市场").click()
            assert window._market_selector.currentText() == "意大利"
            assert dialog._market_table.rowCount() == 1
            assert "清理待重试" in dialog._market_feedback.text()
        assert application.current_market_catalog().retired_markets[0].cleanup_state == "pending"

    _with_market_dialog(window, drive)


@pytest.mark.parametrize("operation", ["add", "rename", "retry"])
def test_f12_external_retirement_preserves_open_draft(f12_window, monkeypatch, operation):
    from PySide6.QtWidgets import QMessageBox

    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    window, catalog = f12_window
    window.apply_market_catalog(catalog)
    window._nav_tabs.setCurrentIndex(1)
    page = window._management_page
    _checklist_action(page, "禁用").click()
    draft = page.current_items()
    messages = []
    monkeypatch.setattr(QMessageBox, "critical", lambda parent, title, text: messages.append(text))

    if operation == "retry":
        extra = app.add_market("France").active_markets[-1].market_id

        def deny(path):
            raise OSError("keep cleanup pending")

        with monkeypatch.context() as patch:
            patch.setattr(store, "_remove_retired_file", deny)
            assert app.delete_market(app.prepare_market_deletion(extra)).cleanup_errors

    def drive(dialog):
        # Another instance has no knowledge of this window's dirty UK draft.
        with monkeypatch.context() as patch:
            if operation == "retry":
                patch.setattr(store, "_remove_retired_file", deny)
            app.delete_market(app.prepare_market_deletion("UK"))
        if operation == "retry":
            assert dialog._retry.isVisible()
            dialog._retry.click()
        else:
            dialog._market_table.selectRow(1)
            _market_action(dialog, "新增市场" if operation == "add" else "编辑市场").click()
            dialog._market_name_input.setText("Updated")
            _market_action(dialog, "保存市场").click()
        assert page.current_items() == draft
        assert window._market_selector.currentData() == "UK"
        assert window._has_pending_draft()
        assert "已移除" in window._market_selector.currentText()
        assert any("草稿" in message for message in messages)

    _with_market_dialog(window, drive)
    monkeypatch.setattr(
        app, "save_market_baseline", lambda *a, **kw: pytest.fail("attempted retired draft save")
    )
    for choice in ("stay", "save", "discard"):
        monkeypatch.setattr(window, "_confirm_market_switch", lambda destination, c=choice: c)
        window._market_selector.setCurrentIndex(window._market_selector.findData("IT"))
        assert app.load_market_baseline("IT").items == (_item("it"),)
        if choice != "discard":
            assert window._current_market_id() == "UK"
            assert page.current_items() == draft
    assert window._current_market_id() == "IT"
    assert page.current_items() == (_item("it"),)
    assert window._market_selector.findData("UK") == -1


def test_f12_delete_disabled_until_retired_draft_is_resolved(f12_window, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from design_requirement_checker import application as app

    window, _ = f12_window
    catalog = app.add_market("France")
    france = catalog.active_markets[-1].market_id
    window.apply_market_catalog(catalog)
    window._nav_tabs.setCurrentIndex(1)
    page = window._management_page
    _checklist_action(page, "禁用").click()
    draft = page.current_items()
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: None)

    def retire_and_refresh(dialog):
        dialog._market_table.selectRow(2)
        delete = _market_action(dialog, "删除市场")
        assert delete.isEnabled()
        app.delete_market(app.prepare_market_deletion("UK"))
        _market_action(dialog, "编辑市场").click()
        dialog._market_name_input.setText("France Nord")
        _market_action(dialog, "保存市场").click()
        assert dialog._selected_id() == france
        assert not delete.isEnabled()
        assert dialog._delete_hint.isVisible()
        assert "请先处理已移除市场的草稿" in dialog._delete_hint.text()
        assert page.current_items() == draft

    _with_market_dialog(window, retire_and_refresh)
    monkeypatch.setattr(window, "_confirm_market_switch", lambda _: "discard")
    window._market_selector.setCurrentIndex(window._market_selector.findData("IT"))
    assert window._current_market_id() == "IT"
    assert not window._has_pending_draft()

    def delete_after_discard(dialog):
        dialog._market_table.selectRow(1)
        assert dialog._selected_id() == france
        delete = _market_action(dialog, "删除市场")
        assert delete.isEnabled()
        assert not dialog._delete_hint.isVisible()
        messages = []
        _answer_market_delete(QMessageBox.StandardButton.Yes, messages)
        delete.click()
        assert "France Nord" in messages[0]

    _with_market_dialog(window, delete_after_discard)
    assert [entry.market_id for entry in app.current_market_catalog().active_markets] == ["IT"]


@pytest.mark.parametrize("operation", ["add", "rename", "switch"])
@pytest.mark.parametrize("outcome", ["uncommitted", "committed", "unknown"])
def test_f12_catalog_update_reconciles_sync_failure(f12_window, monkeypatch, operation, outcome):
    from PySide6.QtWidgets import QMessageBox

    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    window, catalog = f12_window
    window.apply_market_catalog(catalog)
    window._nav_tabs.setCurrentIndex(1)
    page = window._management_page
    _checklist_action(page, "禁用").click()
    draft = page.current_items()
    index = store.default_path().parent / "markets" / "catalog" / "index.json"
    original = index.read_bytes()
    sync = store._sync_directory
    rename = store._rename_durably
    errors = []
    sync_failures = 0

    def fail_sync(path):
        nonlocal sync_failures
        if path == index.parent and index.read_bytes() != original:
            if outcome == "unknown" or (outcome == "committed" and sync_failures == 0):
                sync_failures += 1
                raise OSError("controlled directory sync failure")
        sync(path)

    def fail_before_replace(source, destination, *, replace_existing):
        if destination == index and outcome == "uncommitted":
            raise OSError("controlled pre-replacement failure")
        rename(source, destination, replace_existing=replace_existing)

    def inject(patch):
        patch.setattr(store, "_sync_directory", fail_sync)
        patch.setattr(store, "_rename_durably", fail_before_replace)

    def drive(dialog):
        action = "新增市场" if operation == "add" else "编辑市场"
        _market_action(dialog, action).click()
        dialog._market_name_input.setText("Updated")
        with monkeypatch.context() as patch:
            inject(patch)
            _market_action(dialog, "保存市场").click()
        feedback = dialog._market_feedback.text()
        if outcome == "committed":
            assert dialog._name_editor.isHidden()
            assert ("已新增" if operation == "add" else "已保存") in feedback
            assert window._market_selector.findText("Updated") >= 0
        else:
            assert dialog._market_name_input.isVisible()
            assert dialog._market_name_input.text() == "Updated"
            assert ("无法确认" if outcome == "unknown" else "保存市场失败") in feedback
            assert window._market_selector.findText("Updated") == -1
        assert page.current_items() == draft

    if operation == "switch":
        monkeypatch.setattr(window, "_confirm_market_switch", lambda _: "discard")
        monkeypatch.setattr(
            QMessageBox, "critical", lambda parent, title, body: errors.append(body)
        )
        with monkeypatch.context() as patch:
            inject(patch)
            window._market_selector.setCurrentIndex(window._market_selector.findData("IT"))
        if outcome == "committed":
            assert not errors
            assert window._market_selector.currentData() == "IT"
            assert page.current_items() == (_item("it"),)
        else:
            assert ("无法确认" if outcome == "unknown" else "无法保存") in errors[-1]
            assert window._market_selector.currentData() == "UK"
            assert page.current_items() == draft
    else:
        _with_market_dialog(window, drive)

    observed = app.current_market_catalog()
    if outcome == "uncommitted":
        assert observed == catalog
        assert index.read_bytes() == original
    else:
        assert sync_failures >= (2 if outcome == "unknown" else 1)
        if operation == "switch":
            assert observed.selected_market == "IT"
        else:
            assert sum(entry.display_name == "Updated" for entry in observed.active_markets) == 1
            assert len(observed.active_markets) == (3 if operation == "add" else 2)


@pytest.mark.parametrize("outcome", ["uncommitted", "unknown"])
def test_f12_save_and_switch_keeps_later_draft_when_selection_fails(
    f12_window, monkeypatch, outcome
):
    from PySide6.QtWidgets import QMessageBox

    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    window, catalog = f12_window
    window.apply_market_catalog(catalog)
    window.set_document(_document(_block("body:p0", "功能")))
    window._nav_tabs.setCurrentIndex(1)
    page = window._management_page
    saved = (_item("uk"), _item("extra", "扩展内容"))
    page.load_items(saved)
    assert window._has_pending_draft()

    critical, information = [], []
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: critical.append(args[-1]))
    monkeypatch.setattr(QMessageBox, "information", lambda *args: information.append(args[-1]))
    monkeypatch.setattr(window, "_confirm_market_switch", lambda _: "save")

    index = store.default_path().parent / "markets" / "catalog" / "index.json"
    original = index.read_bytes()

    def fail_replace(*args, **kwargs):
        raise OSError("selection replacement refused")

    sync = store._sync_directory

    def fail_after_replace(path):
        if path == index.parent and index.read_bytes() != original:
            raise OSError("selection sync unavailable")
        sync(path)

    with monkeypatch.context() as patch:
        if outcome == "uncommitted":
            patch.setattr(store, "_rename_durably", fail_replace)
        else:
            patch.setattr(store, "_sync_directory", fail_after_replace)
        window._market_selector.setCurrentIndex(window._market_selector.findData("IT"))

    assert window._market_selector.currentData() == window._current_market_id() == "UK"
    assert app.load_market_baseline("UK").items == saved
    assert app.load_market_baseline("IT").items == (_item("it"),)
    assert app.selected_market() == ("UK" if outcome == "uncommitted" else "IT")
    assert len(critical) == 1
    assert ("无法保存" if outcome == "uncommitted" else "无法确认") in critical[0]
    assert not information
    assert not window._has_pending_draft()
    assert "未保存" not in window._nav_tabs.tabText(1)
    assert page._unsaved_label.isHidden() and "已保存" in page._feedback_label.text()
    assert window._run_button.isEnabled()

    _checklist_action(page, "禁用").click()
    later_draft = page.current_items()
    assert not later_draft[0].enabled and later_draft[1] == saved[1]
    assert window._has_pending_draft()
    assert "未保存" in window._nav_tabs.tabText(1) and not page._unsaved_label.isHidden()
    assert not window._run_button.isEnabled()
    window._nav_tabs.setCurrentIndex(0)
    window._nav_tabs.setCurrentIndex(1)
    assert page.current_items() == later_draft

    prompted = []

    def stay(destination):
        prompted.append(destination)
        return "stay"

    monkeypatch.setattr(window, "_confirm_market_switch", stay)
    window._market_selector.setCurrentIndex(window._market_selector.findData("IT"))
    assert prompted == ["IT"]
    assert window._market_selector.currentData() == "UK"
    assert page.current_items() == later_draft
    assert app.load_market_baseline("UK").items == saved


@pytest.mark.parametrize("existing", [True, False])
def test_f12_stale_market_draft_cannot_overwrite_another_window(
    f12_window, worker_window, monkeypatch, existing
):
    from dataclasses import replace

    from PySide6.QtWidgets import QMessageBox

    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    first, catalog = f12_window
    if not existing:
        catalog = app.add_market("France")
    market = "UK" if existing else catalog.active_markets[-1].market_id
    loaded = app.load_market_baseline(market)
    second = worker_window(
        check_items=loaded.items or (),
        baseline_id=loaded.baseline_id or "",
        market=market,
        catalog=catalog,
        market_baseline=loaded,
    )
    first.apply_market_catalog(catalog)
    first._activate_market(market)
    errors = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: errors.append(args[-1]))
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)

    for window in (first, second):
        window._nav_tabs.setCurrentIndex(1)
        page = window._management_page
        if existing:
            _checklist_action(page, "禁用").click()
        else:
            page.load_items((_item("new"),))

    first_candidate = (replace(first._management_page.current_items()[0], notes="first save"),)
    stale = second._management_page.current_items()
    assert first._save_baseline_snapshot(first_candidate)
    newer = (replace(first_candidate[0], notes="second save in the same window"),)
    assert first._save_baseline_snapshot(newer)
    primary = store.market_baseline_path(store.default_path(), market)
    backup = primary.with_suffix(".json.bak")
    before = (primary.read_bytes(), backup.read_bytes())

    assert not second._save_baseline_snapshot(stale)
    assert "另一实例" in errors[-1] and "草稿" in errors[-1]
    assert second._management_page.current_items() == stale
    assert second._has_pending_draft()
    assert app.load_market_baseline(market).items == newer
    assert (primary.read_bytes(), backup.read_bytes()) == before


def test_market_save_retries_unreadable_backup(f11_window, monkeypatch):
    from pathlib import Path

    from PySide6.QtWidgets import QMessageBox

    from design_requirement_checker import baseline_store as store

    window, _ = f11_window
    primary = store.market_baseline_path(store.default_path(), "UK")
    backup = primary.with_suffix(".json.bak")
    backup.write_bytes(b'{"schemaVersion":2,"baselineId":"future","items":[]}')
    original = primary.read_bytes(), backup.read_bytes()
    saved = window._market_baseline
    errors, successes = [], []
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: errors.append(args[-1]))
    monkeypatch.setattr(QMessageBox, "information", lambda *args: successes.append(args[-1]))
    window._nav_tabs.setCurrentIndex(1)
    page = window._management_page
    _checklist_action(page, "禁用").click()
    draft = page.current_items()
    read = Path.read_bytes

    def deny(path):
        if path == backup:
            raise PermissionError("read denied")
        return read(path)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", deny)
        _market_action(page, "保存基准").click()
    assert not successes and "重试" in errors[-1]
    assert window._market_baseline == saved and window._has_pending_draft()
    assert page.current_items() == draft and _checklist_action(page, "启用").isEnabled()
    _market_action(page, "保存基准").click()
    assert not successes and "不兼容" in errors[-1]
    assert (primary.read_bytes(), backup.read_bytes()) == original
    backup.write_bytes(original[0])
    _market_action(page, "保存基准").click()
    assert len(successes) == 1 and not window._has_pending_draft()
    assert store.load_baseline(primary)[0] == draft


@pytest.mark.parametrize("obstacle", ["unreadable", "directory"])
def test_f11_unconfirmed_backup_is_viewable_but_cannot_be_saved(f11_window, monkeypatch, obstacle):
    from pathlib import Path

    from PySide6.QtWidgets import QMessageBox

    from design_requirement_checker import baseline_store as store

    window, it_id = f11_window
    primary = store.market_baseline_path(store.default_path(), "IT")
    backup = primary.with_suffix(".json.bak")
    primary.rename(backup)
    original = backup.read_bytes()
    if obstacle == "directory":
        primary.mkdir()
    else:
        primary.write_bytes(original)

    open_path = Path.open

    def deny_primary(path, *args, **kwargs):
        if path == primary:
            raise PermissionError("controlled primary read failure")
        return open_path(path, *args, **kwargs)

    messages = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: messages.append(args[-1]))
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)

    with monkeypatch.context() as patch:
        if obstacle == "unreadable":
            patch.setattr(Path, "open", deny_primary)
        window._market_selector.setCurrentIndex(window._market_selector.findData("IT"))
        window._nav_tabs.setCurrentIndex(1)
        page = window._management_page
        assert window._baseline_load_state == "backup"
        assert window._baseline_id == it_id
        assert page.current_items() == (_item("it"),)
        assert "无法确认" in window._baseline_banner.text()
        _checklist_action(page, "禁用").click()
        draft = page.current_items()
        _market_action(page, "保存基准").click()
        assert "无法确认" in messages[-1] and "草稿" in messages[-1]
        assert window._has_pending_draft()
        assert page.current_items() == draft
        assert backup.read_bytes() == original

    # Even when the primary becomes observable, the draft was created
    # without a verifiable snapshot and still requires a reload.
    if obstacle == "unreadable":
        _market_action(page, "保存基准").click()
        assert len(messages) == 2
        assert primary.read_bytes() == original
    else:
        assert primary.is_dir()
    assert backup.read_bytes() == original
    assert page.current_items() == draft

    if obstacle == "directory":
        primary.rmdir()
    monkeypatch.setattr(window, "_confirm_market_switch", lambda _: "discard")
    window._market_selector.setCurrentIndex(window._market_selector.findData("UK"))
    window._market_selector.setCurrentIndex(window._market_selector.findData("IT"))
    _checklist_action(page, "禁用").click()
    assert page.current_items()[0].item_id == "it" and not page.current_items()[0].enabled
    assert window._has_pending_draft()
    _market_action(page, "保存基准").click()
    assert not window._has_pending_draft()
    items, _, source = store.load_baseline(primary)
    assert source.value == "primary"
    assert not items[0].enabled


def test_review_cancel_rejects_already_queued_completion(qapp) -> None:
    document = _document(_block("body:p0", "功能"))
    window = MainWindow(check_items=(_item(),))
    try:
        window.set_document(document)
        generation = window.start_verification()
        window._verification_scope = window._snapshot_verification_scope(document, generation)
        window._cancel_event = threading.Event()
        completed = _completed_outcome(document)
        window._cancel_button.click()
        assert window._on_verification_finished(completed, generation)
        assert window.state is UiState.CANCELLED
        assert window.results == ()
    finally:
        window.close()


def test_review_failed_reimport_clears_old_results_and_query(
    qapp, tmp_path, monkeypatch, worker_window
):
    from PySide6.QtWidgets import QFileDialog

    valid = fixtures.build_normal(tmp_path / "valid.docx")
    invalid = tmp_path / "invalid.docx"
    invalid.write_bytes(b"not a Word package")
    files = iter((valid, invalid))
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", lambda *args, **kwargs: (str(next(files)), "")
    )
    window = worker_window(check_items=(_item("a", "plain"),))
    window._empty_import_button.click()
    assert _process_until(qapp, lambda: window.state is UiState.READY)
    old_document = window._document
    old_generation = window._op_generation
    window._run_button.click()
    assert _process_until(qapp, lambda: window.state is UiState.COMPLETED)
    window._filter_buttons["已配置"].click()
    window._search_input.setText(window.results[0].check_item.code)
    assert window._result_list.currentIndex().isValid()
    assert window._detail_result is not None

    window._import_button.click()
    assert window.state is UiState.IMPORTING
    assert window.results == ()
    assert window._result_list.model().rowCount() == 0
    assert window._detail_result is None
    assert window._search_input.text() == ""
    assert window._filter_buttons["全部"].isChecked()
    assert _process_until(qapp, lambda: window.state is UiState.FAILED)
    assert window._document is None
    assert window._result_list.model().rowCount() == 0
    assert not window._on_import_finished(old_document, old_generation)
    assert "无法读取所选文件" in window._detail_view.toPlainText()
    assert "另存为" in window._detail_view.toPlainText()
    assert "BadZipFile" in window._detail_view.toPlainText()
    assert invalid.read_bytes() == b"not a Word package"
    window._search_input.setText("more")
    window._filter_buttons["仅异常"].click()
    assert window._result_list.model().rowCount() == 0
    assert "无法读取所选文件" in window._detail_view.toPlainText()


def test_review_restoring_retired_draft_does_not_enable_verification(f12_window, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from design_requirement_checker import application as app

    window, catalog = f12_window
    window.apply_market_catalog(catalog)
    document = _document(_block("body:p0", "功能"))
    window.set_document(document)
    window._nav_tabs.setCurrentIndex(1)
    page = window._management_page
    _checklist_action(page, "禁用").click()
    assert window._has_pending_draft()
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: None)
    window.apply_market_catalog(app.delete_market(app.prepare_market_deletion("UK")).catalog)
    _checklist_action(page, "启用").click()
    assert not window._has_pending_draft()
    assert window._document is document
    assert window._current_market_id() == "UK"
    assert not window._run_button.isEnabled()
    window._on_run_clicked()
    assert window._thread is None


@pytest.mark.parametrize("refresh_first", [True, False])
def test_review_new_run_rechecks_baseline_changed_by_another_instance(f12_window, refresh_first):
    from dataclasses import replace

    from design_requirement_checker import application as app

    window, catalog = f12_window
    window.apply_market_catalog(catalog)
    document = _document(_block("body:p0", "功能"))
    window.set_document(document)
    assert window._run_button.isEnabled()
    app.save_market_baseline("UK", (replace(window._check_items[0], enabled=False),))
    if refresh_first:
        window.apply_market_catalog(app.current_market_catalog())
        assert not window._run_button.isEnabled()
    window._on_run_clicked()
    assert window._thread is None
    assert not window._run_button.isEnabled()
    assert "重新加载" in window._scope_label.text()
    assert window._document is document and window.results == ()


def test_review_verification_publication_rechecks_saved_market_snapshot(
    qapp, f12_window, monkeypatch
):
    from dataclasses import replace

    from design_requirement_checker import application as app

    window, catalog = f12_window
    window.apply_market_catalog(catalog)
    document = _document(_block("body:p0", "功能"))
    window.set_document(document)
    entered = threading.Event()
    release = threading.Event()
    real_verify = app.verify_document

    def held_verification(*args, **kwargs):
        outcome = real_verify(*args, **kwargs)
        entered.set()
        assert release.wait(5)
        return outcome

    monkeypatch.setattr(app, "verify_document", held_verification)
    window._run_button.click()
    try:
        assert entered.wait(5)
        app.save_market_baseline("UK", (replace(window._check_items[0], enabled=False),))
    finally:
        release.set()
    assert _process_until(qapp, lambda: not window._active_threads)
    assert window._document is document
    assert not window._run_button.isEnabled()
    assert window.results == ()
    assert "重新加载" in window._scope_label.text()


@pytest.mark.parametrize("decision", ["save", "discard", "cancel", "failed-save"])
def test_review_close_protects_working_draft(f12_window, monkeypatch, decision):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    window, catalog = f12_window
    window.apply_market_catalog(catalog)
    window._nav_tabs.setCurrentIndex(1)
    _checklist_action(window._management_page, "禁用").click()
    draft = window._management_page.current_items()
    observed = []
    timer = QTimer(window)
    timer.setSingleShot(True)

    def answer():
        box = QApplication.activeModalWidget()
        if isinstance(box, QMessageBox):
            observed.append(box.text())
            role = {
                "save": QMessageBox.ButtonRole.AcceptRole,
                "failed-save": QMessageBox.ButtonRole.AcceptRole,
                "discard": QMessageBox.ButtonRole.DestructiveRole,
                "cancel": QMessageBox.ButtonRole.RejectRole,
            }[decision]
            next(button for button in box.buttons() if box.buttonRole(button) == role).click()

    timer.timeout.connect(answer)
    if decision == "failed-save":

        def denied(*args, **kwargs):
            raise OSError("injected close-time save failure")

        monkeypatch.setattr(store, "save_baseline", denied)
        monkeypatch.setattr(QMessageBox, "critical", lambda *args: None)

    timer.start(0)
    closed = window.close()
    timer.stop()
    assert observed == ["当前检查项有未保存的更改。关闭窗口前要保存吗？"]
    assert closed is (decision in ("save", "discard"))
    assert window.isVisible() is (not closed)
    assert ("未保存" in window._nav_tabs.tabText(1)) is not closed
    assert window._management_page._unsaved_label.isHidden() is closed
    assert app.load_market_baseline("UK").items == (draft if decision == "save" else (_item("uk"),))
    if not closed:
        assert window._management_page.current_items() == draft
        assert window._has_pending_draft()
        assert not window._close_requested


def test_review_delayed_close_prompts_once_after_retiring_worker(qapp, f12_window, monkeypatch):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from design_requirement_checker import application as app

    window, catalog = f12_window
    window.apply_market_catalog(catalog)
    window._nav_tabs.setCurrentIndex(1)
    _checklist_action(window._management_page, "禁用").click()
    draft = window._management_page.current_items()
    entered = threading.Event()
    release = threading.Event()
    prompts = []

    def held_import(_path):
        entered.set()
        assert release.wait(5)
        return _document(_block("body:p0", "功能"))

    monkeypatch.setattr(app, "import_document", held_import)
    original_exec = QMessageBox.exec

    def answer_cancel(box):
        prompts.append(box.text())
        QTimer.singleShot(0, lambda: QApplication.activeModalWidget().escapeButton().click())
        return original_exec(box)

    monkeypatch.setattr(QMessageBox, "exec", answer_cancel)
    window._start_import("held.docx")
    try:
        assert entered.wait(5)
        assert not window.close()
        assert not prompts and window.isVisible()
        assert window._management_page.current_items() == draft
    finally:
        release.set()
    assert _process_until(qapp, lambda: not window._close_requested)
    assert prompts == ["当前检查项有未保存的更改。关闭窗口前要保存吗？"]
    assert not window._active_threads
    assert window.state is UiState.EMPTY
    assert window.isVisible()
    assert window._management_page.current_items() == draft
    assert window._import_button.isEnabled()


@pytest.mark.parametrize("operation", ["switch", "reload", "save", "open", "rename", "delete"])
def test_review_gui_returns_while_market_lock_is_held(qapp, f12_window, monkeypatch, operation):
    from contextlib import contextmanager

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMessageBox

    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store
    from design_requirement_checker.ui.market_dialog import MarketDialog

    window, catalog = f12_window
    window.apply_market_catalog(catalog)
    errors = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: errors.append(args[-1]))
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)

    @contextmanager
    def hold_lock():
        held = threading.Event()
        release = threading.Event()
        released_by_gui = []

        def holder():
            with store.market_transaction():
                held.set()
                # The timeout only bounds failure under the former blocking code.
                released_by_gui.append(release.wait(2))

        thread = threading.Thread(target=holder)
        thread.start()
        try:
            assert held.wait(5)
            yield
            # The holding thread can only release normally when Qt handles this timer.
            QTimer.singleShot(0, release.set)
            assert _process_until(qapp, release.is_set)
        finally:
            release.set()
            thread.join(5)
        assert not thread.is_alive()
        assert released_by_gui == [True]

    if operation == "switch":
        with hold_lock():
            window._market_selector.setCurrentIndex(window._market_selector.findData("IT"))
        assert window._current_market_id() == "UK"
        assert errors
        window._market_selector.setCurrentIndex(window._market_selector.findData("IT"))
        assert window._current_market_id() == "IT"
    elif operation == "reload":
        replacement = (_item("new", "重新加载"),)
        app.save_market_baseline("UK", replacement)
        button = _market_action(window, "重新加载基准")
        with hold_lock():
            button.click()
        assert errors and window._check_items == (_item("uk"),)
        button.click()
        assert window._check_items == replacement
    elif operation == "save":
        window._nav_tabs.setCurrentIndex(1)
        page = window._management_page
        _checklist_action(page, "禁用").click()
        draft = page.current_items()
        with hold_lock():
            _market_action(page, "保存基准").click()
        assert errors and window._has_pending_draft()
        assert page.current_items() == draft
        assert app.load_market_baseline("UK").items == (_item("uk"),)
        _market_action(page, "保存基准").click()
        assert app.load_market_baseline("UK").items == draft
    elif operation == "open":
        opened = []
        monkeypatch.setattr(MarketDialog, "exec", lambda self: opened.append(True))
        with hold_lock():
            window._manage_markets_button.click()
        assert not opened and errors
        window._manage_markets_button.click()
        assert opened == [True]
    else:

        def manage(dialog):
            dialog._market_table.selectRow(1)
            if operation == "rename":
                _market_action(dialog, "编辑市场").click()
                dialog._market_name_input.setText("Italia")
                button = _market_action(dialog, "保存市场")
            else:
                monkeypatch.setattr(dialog, "_confirm_deletion", lambda confirmation: True)
                button = dialog._delete
            with hold_lock():
                button.click()
            assert "使用" in dialog._market_feedback.text()
            assert app.current_market_catalog().require_market("IT").display_name == "意大利"
            if operation == "rename":
                assert dialog._market_name_input.text() == "Italia"
                assert not dialog._name_editor.isHidden()
                button.click()
                assert app.current_market_catalog().require_market("IT").display_name == "Italia"
            else:
                button.click()
                assert "IT" not in {
                    entry.market_id for entry in app.current_market_catalog().active_markets
                }

        _with_market_dialog(window, manage)


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        ("开", "启高压输出", "开〔有内容未检查〕启高压输出"),
        ("", "开启高压输出", "〔有内容未检查〕开启高压输出"),
        ("开启高压输出", "", "开启高压输出〔有内容未检查〕"),
        ("", "", "〔有内容未检查〕"),
    ],
)
def test_review_preview_marks_hidden_inline_content_without_changing_source_offsets(
    tmp_path, before, after, expected
):
    document = import_document(
        fixtures.build_review_inline_control(tmp_path / "preview.docx", before, after)
    )
    assert isinstance(document, Document)
    preview = QTextDocument()
    preview.setHtml(format_blocks_html(document))
    assert expected in preview.toPlainText()
    assert "或关" not in preview.toPlainText()
    assert document.blocks[0].text_gaps == (len(before),)
    assert [(r.start_offset, r.end_offset) for r in document.blocks[0].runs] == [
        (start, end)
        for start, end in [(0, len(before)), (len(before), len(before + after))]
        if end > start
    ]


def test_only_market_reload_keeps_document_draft_decision_and_rejects_late_run(
    qapp, f12_window, tmp_path, monkeypatch
):
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    from design_requirement_checker import application as app

    window, _ = f12_window
    window.apply_market_catalog(app.delete_market(app.prepare_market_deletion("IT")).catalog)
    assert window._market_selector.count() == 1
    path = fixtures.build_normal(tmp_path / "one-market.docx")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
    window._empty_import_button.click()
    assert _process_until(qapp, lambda: window.state is UiState.READY)
    document = window._document
    old_items = window._check_items
    saved = (_item("new", "plain"),)
    entered, release = threading.Event(), threading.Event()
    verify = app.verify_document

    def hold(*args, **kwargs):
        outcome = verify(*args, **kwargs)
        entered.set()
        assert release.wait(5)
        return outcome

    with monkeypatch.context() as patch:
        patch.setattr(app, "verify_document", hold)
        window._run_button.click()
        try:
            assert entered.wait(5)
            app.save_market_baseline("UK", saved)
            window.apply_market_catalog(app.current_market_catalog())
            assert not window._run_button.isEnabled()
            assert "重新加载" in window._scope_label.text()
            window._nav_tabs.setCurrentIndex(1)
            _checklist_action(window._management_page, "禁用").click()
            draft = window._management_page.current_items()
            reload = _market_action(window, "重新加载基准")
            assert reload.isVisible() and reload.isEnabled()

            questions = []
            _answer_market_delete(QMessageBox.StandardButton.No, questions)
            reload.click()
            assert questions and "放弃" in questions[-1]
            assert window._management_page.current_items() == draft
            assert window._check_items == old_items and not window._run_button.isEnabled()
            _answer_market_delete(QMessageBox.StandardButton.Yes, questions)
            reload.click()
            assert window._document is document
            assert window._check_items == window._management_page.current_items() == saved
            assert app.load_market_baseline("UK").items == saved
            assert window._run_button.isEnabled()
        finally:
            release.set()
        assert _process_until(qapp, lambda: not window._active_threads)
    assert window.results == () and window._result_list.model().rowCount() == 0
    window._nav_tabs.setCurrentIndex(0)
    window._run_button.click()
    assert _process_until(qapp, lambda: window.state is UiState.COMPLETED)
    (result,) = window.results
    assert result.check_item == saved[0] and result.status is CheckStatus.CONFIGURED
    assert window._document is document


@pytest.mark.parametrize("retire", [False, True])
def test_market_manager_retries_only_completed_legacy_copy(
    qapp, worker_window, tmp_path, monkeypatch, retire
):
    from pathlib import Path

    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    legacy = tmp_path / "baseline.json"
    monkeypatch.setattr(store, "default_path", lambda: legacy)
    backup = legacy.with_suffix(".json.bak")
    store.save_baseline(legacy, (_item("current"),), "root-id")
    store.save_baseline(backup, (_item("previous"),), "backup-id")
    originals = (legacy.read_bytes(), backup.read_bytes())
    catalog = app.initialize_market_catalog()
    window = worker_window(
        market="UK", catalog=catalog, market_baseline=app.load_market_baseline("UK")
    )
    window.show()
    primary = tmp_path / "markets" / "IT" / "baseline.json"
    stage = primary.with_name(".legacy-copy")
    unlink = Path.unlink

    def deny_stage(path, *args, **kwargs):
        if path == stage:
            raise PermissionError("stage still in use")
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", deny_stage)
        receipt = app.assign_legacy_baseline(app.inspect_legacy_baseline(), "IT")
        assert receipt.status.value == "completed" and stage.read_bytes() == originals[0]
        if retire:
            app.save_market_baseline("IT", (_item("later"),))
            cleanup = app.delete_market(app.prepare_market_deletion("IT"))
            assert cleanup.catalog.retired_markets[0].cleanup_state == "complete"
            assert not primary.exists() and not primary.with_suffix(".json.bak").exists()
        index = tmp_path / "markets" / "catalog" / "index.json"
        original_catalog = index.read_bytes()

        def retry_denied(dialog):
            retry = _market_action(dialog, "重试清理")
            assert retry.isVisible() and retry.isEnabled()
            assert "清理待重试" in dialog._market_feedback.text()
            retry.click()
            assert "stage still in use" in dialog._market_feedback.text()
            assert retry.isVisible() and stage.exists()

        _with_market_dialog(window, retry_denied)

    def retry_allowed(dialog):
        retry = _market_action(dialog, "重试清理")
        assert retry.isVisible()
        retry.click()
        assert retry.isHidden() and "已完成" in dialog._market_feedback.text()
        assert not stage.exists()

    _with_market_dialog(window, retry_allowed)
    assert "已完成" in window.statusBar().currentMessage()
    assert index.read_bytes() == original_catalog
    assert app.recover_legacy_assignment() == receipt
    assert (legacy.read_bytes(), backup.read_bytes()) == originals
    if not retire:
        assert primary.read_bytes() == originals[0]


def test_multiline_legacy_alias_survives_append_and_market_save(f12_window, monkeypatch):
    from dataclasses import replace

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from design_requirement_checker import application as app
    from design_requirement_checker.domain import CheckItemAlias

    window, _ = f12_window
    original = CheckItemAlias("legacy-multi", " 第一行\r\n第二行 ", "原备注")
    single = CheckItemAlias("old-single", "第三行", "另一条备注")
    item = replace(_item("legacy"), aliases=(original, single))
    app.save_market_baseline("UK", (item,))
    window._activate_market("UK")
    window._nav_tabs.setCurrentIndex(1)
    page = window._management_page

    def append_alias():
        editor = QApplication.activeModalWidget()
        editor._aliases_edit.append("追加别名")
        _market_action(editor, "保存检查项").click()

    QTimer.singleShot(0, append_alias)
    _checklist_action(page, "编辑").click()
    assert window._has_pending_draft()
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)
    _market_action(page, "保存基准").click()
    assert not window._has_pending_draft()
    (reopened,) = app.load_market_baseline("UK").items
    assert reopened.aliases[:2] == (original, single)
    (new,) = reopened.aliases[2:]
    assert new.text == "追加别名" and new.notes == ""
    assert new.alias_id not in ("", original.alias_id, single.alias_id)


def test_only_market_failed_reload_invalidates_completed_run(
    f12_window, qapp, tmp_path, monkeypatch
):
    from PySide6.QtWidgets import QMessageBox

    from design_requirement_checker import application as app

    window, _ = f12_window
    window.apply_market_catalog(app.delete_market(app.prepare_market_deletion("IT")).catalog)
    document = _document(_block("body:p0", "功能"))
    window.set_document(document)
    window._run_button.click()
    assert _process_until(qapp, lambda: window.state is UiState.COMPLETED)
    assert window.results and window._result_list.model().rowCount() == 1
    primary = tmp_path / "markets/UK/baseline.json"
    original = primary.read_bytes()
    primary.write_bytes(b'{"schemaVersion":99}')
    errors = []
    monkeypatch.setattr(QMessageBox, "critical", lambda parent, title, text: errors.append(text))

    reload = _market_action(window, "重新加载基准")
    reload.click()
    assert errors and "99" in errors[-1]
    assert "使用兼容版本" in errors[-1]
    assert window._document is document and window.state is UiState.READY
    assert window.results == () and window._result_list.model().rowCount() == 0
    assert not window._detail_view.toPlainText() and window._summary_cards_row.isHidden()
    assert not window._run_button.isEnabled() and reload.isEnabled()
    primary.write_bytes(original)
    reload.click()
    assert window._run_button.isEnabled() and not window.results


def _busy_reload(window, qapp):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMessageBox

    from design_requirement_checker import baseline_store as store

    messages = []

    def respond():
        box = qapp.activeModalWidget()
        if isinstance(box, QMessageBox):
            messages.append(box.text())
            if yes := box.button(QMessageBox.StandardButton.Yes):
                QTimer.singleShot(0, respond)
                yes.click()
            else:
                box.accept()

    reload = _market_action(window, "重新加载基准")
    with store.market_transaction():
        QTimer.singleShot(0, respond)
        reload.click()
    qapp.processEvents()
    assert messages and "重试" in messages[-1]
    assert window.state is UiState.READY
    assert not window.results and window._result_list.model().rowCount() == 0
    assert not window._detail_view.toPlainText() and window._summary_cards_row.isHidden()
    assert not window._run_button.isEnabled() and not window._cancel_button.isEnabled()
    assert reload.isVisible() and reload.isEnabled()
    assert window._scope_label.isVisible() and "重新加载" in window._scope_label.text()
    assert "无法确认" in window._doc_state_label.text()
    assert (
        "变化" not in window._scope_label.text() and "已变更" not in window._doc_state_label.text()
    )
    assert window._market_selector.count() == 1 and window._current_market_id() == "UK"
    return reload


@pytest.mark.parametrize("changed,dirty", [(False, False), (True, False), (True, True)])
def test_only_market_busy_reload_invalidates_results_and_keeps_draft(
    f12_window, qapp, tmp_path, monkeypatch, changed, dirty
):
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    from design_requirement_checker import application as app

    window, _ = f12_window
    window.apply_market_catalog(app.delete_market(app.prepare_market_deletion("IT")).catalog)
    path = fixtures.build_normal(tmp_path / "reload.docx")
    original = path.read_bytes()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
    window._empty_import_button.click()
    assert _process_until(
        qapp, lambda: window.state is UiState.READY and not window._active_threads
    )
    document = window._document
    window._run_button.click()
    assert _process_until(
        qapp, lambda: window.state is UiState.COMPLETED and not window._active_threads
    )
    assert window._result_list.model().rowCount() == 1 and window._summary_cards_row.isVisible()
    assert window._detail_view.toPlainText() and window.results[0].status is CheckStatus.MISSING
    if dirty:
        window._nav_tabs.setCurrentIndex(1)
        _checklist_action(window._management_page, "禁用").click()
        draft = window._management_page.current_items()
        window._nav_tabs.setCurrentIndex(0)
    if changed:
        app.save_market_baseline("UK", (_item("new", "plain"),))
    reload = _busy_reload(window, qapp)
    assert window._document is document and window._has_pending_draft() is dirty
    if dirty:
        _answer_market_delete(QMessageBox.StandardButton.No, [])
        reload.click()
        assert window._management_page.current_items() == draft
        assert window._has_pending_draft() and not window._run_button.isEnabled()
        _answer_market_delete(QMessageBox.StandardButton.Yes, [])
    reload.click()
    assert window._run_button.isEnabled() and not window.results and not window._has_pending_draft()
    assert "请重新加载" not in window.statusBar().currentMessage()
    window._run_button.click()
    assert _process_until(
        qapp, lambda: window.state is UiState.COMPLETED and not window._active_threads
    )
    (result,) = window.results
    assert result.check_item == (_item("new", "plain") if changed else _item("uk"))
    assert result.status is (CheckStatus.CONFIGURED if changed else CheckStatus.MISSING)
    assert window._document is document and path.read_bytes() == original


@pytest.mark.parametrize("terminal", ["success", "cancelled", "error"])
def test_only_market_busy_reload_retires_late_worker_after_fresh_run(
    f12_window, qapp, monkeypatch, terminal, check_slot_errors
):
    from design_requirement_checker import application as app

    window, _ = f12_window
    window.apply_market_catalog(app.delete_market(app.prepare_market_deletion("IT")).catalog)
    document = _document(_block("body:p0", "功能"))
    window.set_document(document)
    entered, release = threading.Event(), threading.Event()

    def hold(doc, items, *, cancel_check):
        if items != (_item("uk"),):
            return verify_document(doc, items, cancel_check=cancel_check)
        outcome = verify_document(doc, items)
        entered.set()
        assert release.wait(10)
        if terminal == "error":
            raise RuntimeError("late worker")
        if terminal == "cancelled":
            return verify_document(doc, items, cancel_check=cancel_check)
        return outcome

    monkeypatch.setattr(app, "verify_document", hold)
    window._run_button.click()
    try:
        assert entered.wait(5)
        old_thread = window._thread
        cancel = window._cancel_event
        app.save_market_baseline("UK", (_item("new", "其他"),))
        reload = _busy_reload(window, qapp)
        assert cancel.is_set() and window._active_threads == [old_thread]
        reload.click()
        window._run_button.click()
        assert _process_until(
            qapp,
            lambda: window.state is UiState.COMPLETED and window._active_threads == [old_thread],
        )
        fresh = window.results
        assert fresh[0].check_item == _item("new", "其他")
        assert fresh[0].status is CheckStatus.MISSING
        detail = window._detail_view.toPlainText()
        assert detail
    finally:
        release.set()
    assert _process_until(qapp, lambda: not window._active_threads)
    assert not window._worker_for_thread and not window._thread_for_generation
    assert window.state is UiState.COMPLETED and window.results == fresh
    assert window._document is document and window._detail_view.toPlainText() == detail
    assert window._result_list.model().rowCount() == 1 and window._summary_cards_row.isVisible()
    assert window._run_button.isEnabled() and not window._cancel_button.isEnabled()


@pytest.mark.parametrize("transient", [True, False])
def test_busy_reload_retry_cannot_confirm_an_unreadable_primary(
    f12_window, qapp, monkeypatch, transient
):
    from pathlib import Path

    from PySide6.QtWidgets import QMessageBox

    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    window, _ = f12_window
    window.apply_market_catalog(app.delete_market(app.prepare_market_deletion("IT")).catalog)
    document = _document(_block("body:p0", "最新"))
    window.set_document(document)
    window._nav_tabs.setCurrentIndex(1)
    _checklist_action(window._management_page, "禁用").click()
    draft = window._management_page.current_items()
    window._nav_tabs.setCurrentIndex(0)
    latest = (_item("latest", "最新"),)
    app.save_market_baseline("UK", latest)
    reload = _busy_reload(window, qapp)
    path = store.market_baseline_path(store.default_path(), "UK")
    read = Path.read_bytes
    denied = False

    def fail(file):
        nonlocal denied
        if file == path and (not transient or not denied):
            denied = True
            raise PermissionError("primary unavailable")
        return read(file)

    errors = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: errors.append(args[-1]))
    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", fail)
        _answer_market_delete(QMessageBox.StandardButton.Yes, [])
        reload.click()
        assert denied and errors and "无法确认" in errors[-1]
        assert window._management_page.current_items() == draft and window._has_pending_draft()
        assert not window._run_button.isEnabled() and reload.isEnabled()
        assert window._document is document and not window.results
    _answer_market_delete(QMessageBox.StandardButton.Yes, [])
    reload.click()
    assert window._check_items == latest and not window._has_pending_draft()
    window._run_button.click()
    assert _process_until(
        qapp, lambda: window.state is UiState.COMPLETED and not window._active_threads
    )
    assert (
        window.results[0].check_item == latest[0]
        and window.results[0].status is CheckStatus.CONFIGURED
    )


@pytest.mark.parametrize("dirty", [False, True])
@pytest.mark.parametrize("unreadable", [False, True])
def test_market_save_detects_stale_review_even_without_edits(
    f12_window, qapp, monkeypatch, dirty, unreadable
):
    from pathlib import Path

    from PySide6.QtWidgets import QMessageBox

    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    window, _ = f12_window
    window.apply_market_catalog(app.delete_market(app.prepare_market_deletion("IT")).catalog)
    document = _document(_block("body:p0", "最新"))
    window.set_document(document)
    window._run_button.click()
    assert _process_until(
        qapp, lambda: window.state is UiState.COMPLETED and not window._active_threads
    )
    assert window.results and window._summary_cards_row.isVisible()
    page = window._management_page
    window._nav_tabs.setCurrentIndex(1)
    if dirty:
        _checklist_action(page, "禁用").click()
    draft = page.current_items()
    latest = (_item("latest", "最新"),)
    app.save_market_baseline("UK", latest)
    primary = store.market_baseline_path(store.default_path(), "UK")
    read = Path.read_bytes

    def deny(file):
        if file == primary:
            raise PermissionError("primary unavailable")
        return read(file)

    messages = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: messages.append(args[-1]))
    with monkeypatch.context() as patch:
        if unreadable:
            patch.setattr(Path, "read_bytes", deny)
        _market_action(page, "保存基准").click()
    assert messages and ("无法确认" if unreadable else "另一实例") in messages[-1]
    window._nav_tabs.setCurrentIndex(0)
    assert window._market_reload_required and window.state is UiState.READY
    assert window._document is document and window._has_pending_draft() is dirty
    assert page.current_items() == draft and not window.results
    assert window._result_list.model().rowCount() == 0 and not window._detail_view.toPlainText()
    assert window._summary_cards_row.isHidden() and not window._run_button.isEnabled()
    assert "重新加载" in window._scope_label.text()
    assert ("草稿" in window.statusBar().currentMessage()) is dirty
    assert app.load_market_baseline("UK").items == latest
    if dirty:
        _answer_market_delete(QMessageBox.StandardButton.Yes, [])
    _market_action(window, "重新加载基准").click()
    assert window._check_items == latest and window._run_button.isEnabled()


@pytest.mark.parametrize("obstacle", ["retired", "catalog", "lock-file", "busy"])
@pytest.mark.parametrize("dirty", [False, True])
def test_save_cannot_confirm_market_scope(f12_window, qapp, monkeypatch, obstacle, dirty):
    from contextlib import nullcontext
    from pathlib import Path

    from PySide6.QtWidgets import QMessageBox

    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    window, catalog = f12_window
    window.apply_market_catalog(catalog)
    document = _document(_block("body:p0", "文档"))
    window.set_document(document)
    window._run_button.click()
    assert _process_until(
        qapp, lambda: window.state is UiState.COMPLETED and not window._active_threads
    )
    assert window.results and window._summary_cards_row.isVisible()
    window._nav_tabs.setCurrentIndex(1)
    page = window._management_page
    if dirty:
        _checklist_action(page, "禁用").click()
    draft = page.current_items()
    if obstacle == "retired":
        app.delete_market(app.prepare_market_deletion("UK"))
    original = app.load_market_baseline("UK")
    errors = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: errors.append(args[-1]))
    original_open = Path.open

    def deny(path, *args, **kwargs):
        if path.name == ".lock":
            raise PermissionError("lock file")
        return original_open(path, *args, **kwargs)

    def fail(path):
        raise OSError("catalog unavailable")

    with monkeypatch.context() as patch:
        if obstacle == "catalog":
            patch.setattr(store, "load_market_workspace", fail)
        if obstacle == "lock-file":
            patch.setattr(Path, "open", deny)
        with store.market_transaction() if obstacle == "busy" else nullcontext():
            _market_action(page, "保存基准").click()
    window._nav_tabs.setCurrentIndex(0)
    assert window._market_reload_required and not window.results
    assert errors and "无法确认" in errors[-1] and "磁盘写入错误" not in errors[-1]
    assert window._document is document and window._current_market_id() == "UK"
    assert not window._run_button.isEnabled() and not window._cancel_button.isEnabled()
    assert not window._detail_view.toPlainText() and window._summary_cards_row.isHidden()
    assert window._result_list.model().rowCount() == 0 and "重新加载" in window._scope_label.text()
    assert page.current_items() == draft and window._has_pending_draft() is dirty
    assert app.load_market_baseline("UK") == original
    if obstacle == "retired":
        window.apply_market_catalog(app.current_market_catalog())
        assert window._current_market_id() == ("UK" if dirty else "IT")
        assert not app.load_market_baseline("UK").ok
        assert window._retired_draft is dirty
    else:
        if dirty:
            _answer_market_delete(QMessageBox.StandardButton.Yes, [])
        _market_action(window, "重新加载基准").click()
        assert window._run_button.isEnabled() and not window.results


@pytest.mark.parametrize("kind", ["sym", "markers", "drawing"])
def test_omission_preview_and_coverage(qapp, tmp_path, kind):
    document = import_document(
        fixtures.build_inline_omission(tmp_path / "gap.docx", kind, "body", "AL", "ARM")
    )
    window = MainWindow()
    try:
        window.show_import_outcome(document)
        assert "受限" in window._summary_label.text()
        assert "AL〔有内容未检查〕ARM" in window._detail_view.toPlainText()
    finally:
        window.close()
