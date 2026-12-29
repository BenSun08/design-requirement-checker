"""Task 5 checklist-management UI regression tests.

Covers the startup baseline conditions (primary / no-baseline / backup /
load-error / unsupported-schema), the checklist management workflows, and candidate
preservation across failed saves. No test writes to real user AppData:
persistence targets are injected via tmp_path + monkeypatched ``default_path``.
"""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QMessageBox, QPushButton

from design_requirement_checker.application import load_baseline_from, save_baseline_to
from design_requirement_checker.baseline_store import UnsupportedBaselineSchemaError
from design_requirement_checker.domain import (
    BlockType,
    CheckItem,
    CheckItemAlias,
    Coverage,
    Document,
    DocumentBlock,
    DocumentLocation,
    TextRun,
)
from design_requirement_checker.ui.main_window import MainWindow, UiState


def _item(item_id: str = "a", phrase: str = "功能A") -> CheckItem:
    return CheckItem(
        item_id=item_id,
        code=item_id.upper(),
        name=f"name-{item_id}",
        detection_phrase=phrase,
        aliases=(),
    )


def _assert_feedback(page, *fragments: str) -> None:
    assert any(
        not label.isHidden() and all(fragment in label.text() for fragment in fragments)
        for label in page.findChildren(QLabel)
    )


def _save_via_page(
    window: MainWindow,
    candidate_items: tuple[CheckItem, ...],
    tmp_path,
    *,
    save_side_effect: Exception | None = None,
    mock_save: bool = True,
):
    """Open a real ChecklistPage wired to the window save handler and press
    保存基准 once.

    Persistence is redirected to ``tmp_path``. By default
    ``application.save_baseline_to`` is mocked (``save_side_effect`` injects
    a failure); with ``mock_save=False`` the real application+store stack
    runs against ``tmp_path`` so the persisted file itself can be asserted.
    Returns ``(page, save_mock, accepted)`` where ``save_mock`` is None
    when the real stack was used and ``accepted`` records whether the save
    fully succeeded (the page emitted ``saved``).
    """
    from design_requirement_checker.ui.checklist_page import ChecklistPage

    def _run() -> tuple[object, list[bool]]:
        dialog = ChecklistPage(
            window._check_items,
            parent=window,
            save_handler=window._save_baseline_snapshot,
        )
        dialog._items = list(candidate_items)
        accepted: list[bool] = []
        dialog.saved.connect(lambda: accepted.append(True))
        dialog._on_save_requested()
        return dialog, accepted

    with patch(
        "design_requirement_checker.baseline_store.default_path",
        return_value=tmp_path / "baseline.json",
    ):
        if mock_save:
            with patch(
                "design_requirement_checker.application.save_baseline_to",
                side_effect=save_side_effect,
            ) as save_mock:
                dialog, accepted = _run()
            return dialog, save_mock, accepted
        save_mock = None
        dialog, accepted = _run()
        return dialog, save_mock, accepted


class TestStartupLoadStates:
    """R5.7 — NO_BASELINE / BACKUP / LOAD_ERROR / UNSUPPORTED_SCHEMA stay
    distinct and drive explicit behavior."""

    def test_constructor_rejects_unknown_state(self, qapp) -> None:
        with pytest.raises(ValueError, match="unknown baseline_load_state"):
            MainWindow(baseline_load_state="bogus")

    def test_apply_baseline_load_rejects_unknown_source(self, qapp) -> None:
        window = MainWindow()
        with pytest.raises(ValueError, match="unknown baseline load source"):
            window.apply_baseline_load("bogus")
        window.close()

    def test_primary_source_maps_to_normal_ui_state(self, qapp, tmp_path) -> None:
        """HOTFIX regression: a persisted PRIMARY baseline must not crash startup.

        ``application.load_baseline_from`` deliberately preserves the
        persistence provenance token ``BaselineLoadSource.PRIMARY.value ==
        "primary"``. That provenance token is NOT an exceptional UI state:
        it is the ordinary successful case and must map to UI state
        ``"normal"`` with no recovery/error banner. Previously the UI
        rejected "primary" outright → ValueError → packaged startup crash.
        """
        window = MainWindow(check_items=(_item("a"),), baseline_id="bid-1")
        window.apply_baseline_load("primary")

        # Persistence provenance "primary" ≠ exceptional UI state.
        assert window._baseline_load_state == "normal"
        assert window._baseline_banner.isHidden()

        # Normal baseline-management behavior remains available: a save from
        # this state needs no destructive confirmation and succeeds.
        with patch("PySide6.QtWidgets.QMessageBox.question") as mock_question:
            _dialog, mock_save, accepted = _save_via_page(
                window, (_item("a"), _item("b", phrase="功能B")), tmp_path
            )
        mock_question.assert_not_called()
        mock_save.assert_called_once()
        assert accepted == [True]
        assert window._baseline_load_state == "normal"
        window.close()

    def test_no_baseline_allows_first_save_without_confirmation(self, qapp, tmp_path) -> None:
        window = MainWindow(baseline_load_state="no-baseline")
        window.apply_baseline_load("no-baseline")
        assert window._baseline_banner.isHidden()
        assert window._baseline_load_state == "no-baseline"

        new_items = (_item("a"),)
        with patch("PySide6.QtWidgets.QMessageBox.question") as mock_question:
            _dialog, mock_save, accepted = _save_via_page(window, new_items, tmp_path)

        mock_question.assert_not_called()  # no destructive confirmation
        mock_save.assert_called_once()
        assert accepted == [True]
        assert window._check_items == new_items
        assert window._baseline_load_state == "normal"
        window.close()

    def test_backup_state_shows_banner_and_save_clears_it(self, qapp, tmp_path) -> None:
        window = MainWindow(baseline_load_state="backup")
        window.apply_baseline_load("backup")
        assert not window._baseline_banner.isHidden()
        assert "已从备份基准恢复" in window._baseline_banner.text()

        new_items = (_item("a"),)
        _dialog, _mock_save, accepted = _save_via_page(window, new_items, tmp_path)

        # Successful save installs a new primary: recovery banner cleared.
        assert accepted == [True]
        assert window._check_items == new_items
        assert window._baseline_load_state == "normal"
        assert window._baseline_banner.isHidden()
        window.close()

    def test_unsupported_schema_banner_and_save_refused(self, qapp, tmp_path) -> None:
        window = MainWindow(baseline_load_state="unsupported-schema")
        window.apply_baseline_load("unsupported-schema")
        assert not window._baseline_banner.isHidden()
        assert "不兼容的较新版本" in window._baseline_banner.text()
        assert "本版本不会覆盖该文件" in window._baseline_banner.text()

        new_items = (_item("a"),)
        with patch("PySide6.QtWidgets.QMessageBox.critical") as mock_critical:
            _dialog, mock_save, accepted = _save_via_page(
                window,
                new_items,
                tmp_path,
                save_side_effect=UnsupportedBaselineSchemaError("unsupported schemaVersion: 999"),
            )

        mock_save.assert_called_once()  # attempted, store refused
        # Compat-specific failure, not a generic disk error.
        # QMessageBox.critical(parent, title, text) → title is args[1].
        titles = [call.args[1] for call in mock_critical.call_args_list]
        assert "基准版本不兼容" in titles
        assert accepted == []  # page keeps the candidate
        # Nothing published; compatibility state and banner persist.
        assert window._check_items == ()
        assert window._baseline_load_state == "unsupported-schema"
        assert not window._baseline_banner.isHidden()
        window.close()

    def test_load_error_save_requires_confirmation_and_no_blocks(self, qapp, tmp_path) -> None:
        window = MainWindow(baseline_load_state="load-error")
        window.apply_baseline_load("load-error", error="两份文件均无法读取")
        assert not window._baseline_banner.isHidden()
        assert "检查基准加载失败" in window._baseline_banner.text()

        new_items = (_item("a"),)
        with patch(
            "PySide6.QtWidgets.QMessageBox.question",
            return_value=QMessageBox.StandardButton.No,
        ) as mock_question:
            _dialog, mock_save, accepted = _save_via_page(window, new_items, tmp_path)

        mock_question.assert_called_once()  # destructive replacement is explicit
        prompt = mock_question.call_args.args[2]
        assert "当前基准无法读取" in prompt
        mock_save.assert_not_called()
        assert accepted == []
        assert window._check_items == ()
        assert window._baseline_load_state == "load-error"
        assert not window._baseline_banner.isHidden()
        window.close()

    def test_load_error_save_confirmed_yes_proceeds(self, qapp, tmp_path) -> None:
        window = MainWindow(baseline_load_state="load-error")
        window.apply_baseline_load("load-error", error="两份文件均无法读取")

        new_items = (_item("a"),)
        with patch(
            "PySide6.QtWidgets.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes.value,
        ) as mock_question:
            _dialog, mock_save, accepted = _save_via_page(window, new_items, tmp_path)

        mock_question.assert_called_once()
        mock_save.assert_called_once()
        assert accepted == [True]
        assert window._check_items == new_items
        assert window._baseline_load_state == "normal"
        assert window._baseline_banner.isHidden()
        window.close()

    def test_normal_state_save_needs_no_confirmation(self, qapp, tmp_path) -> None:
        window = MainWindow(check_items=(_item("a"),))
        assert window._baseline_load_state == "normal"
        with patch("PySide6.QtWidgets.QMessageBox.question") as mock_question:
            _dialog, _mock_save, accepted = _save_via_page(
                window, (_item("a"), _item("b", phrase="功能B")), tmp_path
            )
        mock_question.assert_not_called()
        assert accepted == [True]
        assert window._check_items == (_item("a"), _item("b", phrase="功能B"))
        window.close()


def test_recovery_baseline_details_are_literal_and_cleared(qapp):
    from PySide6.QtWidgets import QPlainTextEdit

    from design_requirement_checker.domain import Market

    window = MainWindow(market=Market.UK)
    window.show()
    detail = "<b>synthetic</b> & invalid JSON"
    window.apply_baseline_load("load-error", detail)
    assert "重新加载基准" in window._baseline_banner.text()
    assert detail not in window._baseline_banner.text()
    window._baseline_details.click()
    qapp.processEvents()
    dialog = window.findChild(QDialog, "baselineDetails")
    assert dialog.isVisible()
    body = dialog.findChild(QPlainTextEdit)
    assert body.isReadOnly() and detail in body.toPlainText()
    window.apply_baseline_load("primary")
    assert not dialog.isVisible()
    assert not window._baseline_details.isEnabled() and window._baseline_details.isHidden()
    window.close()


def test_unsaved_marker_tracks_snapshot_across_feedback_failure_and_save(
    qapp, monkeypatch, tmp_path
):
    from design_requirement_checker import application, baseline_store

    path = tmp_path / "baseline.json"
    monkeypatch.setattr(baseline_store, "default_path", lambda: path)
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: None)
    window = MainWindow(check_items=(_item(),))
    window.show()
    window._on_manage_clicked()
    page = window._management_page
    assert page._table.item(0, 4).text() == "未设置 · 仅核查功能是否出现"
    assert not page._unsaved_label.isVisible() and "未保存" not in window._nav_tabs.tabText(1)
    actions = page._table.cellWidget(0, 6)
    toggle = next(b for b in actions.findChildren(QPushButton) if b.text() == "禁用")
    toggle.click()
    page._feedback_label.clear()
    assert page._unsaved_label.isVisible() and "未保存" in page._unsaved_label.text()
    window._nav_tabs.setCurrentIndex(0)
    assert "未保存" in window._nav_tabs.tabText(1)
    window._on_manage_clicked()
    toggle.click()
    assert not page._unsaved_label.isVisible() and "未保存" not in window._nav_tabs.tabText(1)
    assert "无待保存更改" in page._feedback_label.text()
    toggle.click()
    with patch.object(application, "save_baseline_to", side_effect=PermissionError("denied")):
        page._on_save_requested()
    assert page._unsaved_label.isVisible() and "未保存" in window._nav_tabs.tabText(1)
    assert not path.exists()
    page._on_save_requested()
    assert not page._unsaved_label.isVisible() and "未保存" not in window._nav_tabs.tabText(1)
    assert load_baseline_from(path).items == page.current_items()
    assert page._table.cellWidget(0, 6) is actions and page._table.currentRow() == 0
    window.close()


class TestCandidatePreservation:
    """R5.8 — failed validation/persistence keeps the candidate in the page
    intact; the current baseline and results never change."""

    def test_page_emits_saved_only_when_handler_succeeds(self, qapp) -> None:
        from design_requirement_checker.ui.checklist_page import ChecklistPage

        accepted: list[bool] = []

        dialog = ChecklistPage((_item("a"),), save_handler=lambda _items: False)
        dialog.saved.connect(lambda: accepted.append(True))
        dialog._on_save_requested()
        assert accepted == []
        assert len(dialog.current_items()) == 1  # candidate rows remain

        dialog2 = ChecklistPage((_item("a"),), save_handler=lambda _items: True)
        dialog2.saved.connect(lambda: accepted.append(True))
        dialog2._on_save_requested()
        assert accepted == [True]

    def test_duplicate_code_blocks_save_and_candidate_remains(self, qapp, tmp_path) -> None:
        window = MainWindow(check_items=(_item("a"),))
        dup = CheckItem(
            item_id="dup-1",
            code="A",  # same code as _item("a")
            name="other-name",
            detection_phrase="功能X",
            aliases=(),
        )
        candidate = (_item("a"), dup)

        with patch("PySide6.QtWidgets.QMessageBox.critical") as mock_critical:
            _dialog, mock_save, accepted = _save_via_page(window, candidate, tmp_path)

        mock_save.assert_not_called()  # validation error blocks persistence
        mock_critical.assert_called_once()  # reason shown
        assert accepted == []  # page keeps the candidate
        assert window._check_items == (_item("a"),)  # current baseline untouched
        window.close()

    def test_warning_declined_keeps_candidate_unsaved(self, qapp, tmp_path) -> None:
        # Same detection phrase on both items → overlap warning (not error).
        window = MainWindow(check_items=(_item("a"),))
        candidate = (_item("a"), _item("b", phrase="功能A"))

        with (
            patch(
                "PySide6.QtWidgets.QMessageBox.warning",
                return_value=QMessageBox.StandardButton.No,
            ) as mock_warning,
            patch("design_requirement_checker.application.save_baseline_to") as mock_save,
        ):
            _dialog, _unused, accepted = _save_via_page(window, candidate, tmp_path)

        mock_warning.assert_called_once()
        mock_save.assert_not_called()
        assert accepted == []
        assert window._check_items == (_item("a"),)
        window.close()

    def test_warning_confirmed_yes_proceeds(self, qapp, tmp_path) -> None:
        window = MainWindow(check_items=(_item("a"),))
        candidate = (_item("a"), _item("b"))
        with patch(
            "PySide6.QtWidgets.QMessageBox.warning",
            return_value=QMessageBox.StandardButton.Yes.value,
        ):
            _page, _mock_save, accepted = _save_via_page(window, candidate, tmp_path)

        assert accepted == [True]
        assert window._check_items == candidate
        window.close()

    def test_disk_failure_keeps_candidate_and_current_state(self, qapp, tmp_path) -> None:
        from design_requirement_checker.matching import verify

        existing = (_item("a"),)
        document = _doc_one_block()
        window = MainWindow(check_items=existing)
        window.set_document(document)
        gen0 = window.start_verification()
        window.complete_verification(gen0, verify(document, existing))
        assert len(window.results) == 1
        gen_before = window._op_generation

        candidate = (_item("a"), _item("b", phrase="功能B"))
        window._on_manage_clicked()
        page = window._management_page
        page.load_items(candidate)
        with (
            patch("PySide6.QtWidgets.QMessageBox.critical") as critical,
            patch("PySide6.QtWidgets.QMessageBox.information") as information,
            patch(
                "design_requirement_checker.baseline_store.default_path",
                return_value=tmp_path / "baseline.json",
            ),
            patch(
                "design_requirement_checker.application.save_baseline_to",
                side_effect=OSError("disk full"),
            ) as mock_save,
        ):
            save = page.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save)
            save.click()

        mock_save.assert_called_once()
        assert "磁盘写入错误" in critical.call_args.args[2]
        information.assert_not_called()
        assert page.current_items() == candidate
        _assert_feedback(page, "基准未保存", "已保留")
        assert window._check_items == existing  # current baseline unchanged
        assert len(window.results) == 1  # results unchanged
        assert window._op_generation == gen_before  # no invalidation
        page.load_items(existing)
        window.close()

    def test_successful_save_publishes_and_emits_saved(self, qapp, tmp_path) -> None:
        from design_requirement_checker.matching import verify

        existing = (_item("a"),)
        document = _doc_one_block()
        window = MainWindow(check_items=existing)
        window.set_document(document)
        gen0 = window.start_verification()
        window.complete_verification(gen0, verify(document, existing))
        assert len(window.results) == 1

        candidate = (_item("a"), _item("b", phrase="功能B"))
        # Real application+store stack against tmp_path: prove real persistence.
        _dialog, save_mock, accepted = _save_via_page(window, candidate, tmp_path, mock_save=False)

        assert save_mock is None
        assert accepted == [True]
        assert window._check_items == candidate  # published
        assert window.results == ()  # invalidated
        assert (tmp_path / "baseline.json").exists()  # persisted via real store
        window.close()


class TestDuplicateAliasIdentity:
    """R5.9 — duplicate alias texts are matched occurrence-by-occurrence so
    each keeps its own alias_id and notes; editing never collapses them onto
    one object, never duplicates alias_id and never silently deduplicates."""

    @staticmethod
    def _existing_item() -> CheckItem:
        from design_requirement_checker.domain import CheckItemAlias

        return CheckItem(
            item_id="dup",
            code="DUP",
            name="dup-item",
            detection_phrase="功能A",
            aliases=(
                CheckItemAlias(alias_id="id1", text="X", notes="n1"),
                CheckItemAlias(alias_id="id2", text="X", notes="n2"),
            ),
        )

    def test_duplicate_texts_keep_distinct_identities(self, qapp) -> None:
        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

        dialog = ItemEditorDialog(self._existing_item())
        result = dialog._build_aliases(["X", "X"])

        assert [a.alias_id for a in result] == ["id1", "id2"]
        assert [a.notes for a in result] == ["n1", "n2"]

    def test_extra_duplicate_occurrence_gets_new_identity(self, qapp) -> None:
        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

        dialog = ItemEditorDialog(self._existing_item())
        result = dialog._build_aliases(["X", "X", "X"])

        assert [a.alias_id for a in result[:2]] == ["id1", "id2"]
        assert result[2].alias_id not in {"id1", "id2"}  # genuinely new alias
        assert result[2].notes == ""

    def test_removed_duplicate_occurrence_is_dropped(self, qapp) -> None:
        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

        dialog = ItemEditorDialog(self._existing_item())
        result = dialog._build_aliases(["X"])

        # First occurrence consumed; the removed one is gone, not merged.
        assert [a.alias_id for a in result] == ["id1"]
        assert result[0].notes == "n1"

    def test_alias_ids_stay_unique_after_edit(self, qapp) -> None:
        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

        dialog = ItemEditorDialog(self._existing_item())
        result = dialog._build_aliases(["X", "X", "Y"])

        ids = [a.alias_id for a in result]
        assert len(ids) == len(set(ids))  # never duplicate alias_id values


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


def _doc_one_block() -> Document:
    """Minimal one-block document for verification setup."""
    return _document(_block("body:p0", "功能A"))


def _with_alias(
    item: CheckItem, *, text: str = "alt-phrase", notes: str = "alias note"
) -> CheckItem:
    """Return a copy of ``item`` carrying one stable alias with given notes."""
    alias = CheckItemAlias(alias_id=uuid.uuid4().hex, text=text, notes=notes)
    return CheckItem(
        item_id=item.item_id,
        code=item.code,
        name=item.name,
        detection_phrase=item.detection_phrase,
        aliases=(alias,),
        category=item.category,
        expected_description=item.expected_description,
        enabled=item.enabled,
        notes=item.notes,
    )


def test_incremental_rows_follow_item_after_preceding_delete_and_edit(qapp):
    from dataclasses import replace

    from PySide6.QtCore import Qt

    from design_requirement_checker.ui.checklist_page import ChecklistPage

    original = tuple(_item(str(i), f"功能{i}") for i in range(40))
    page = ChecklistPage(original)
    page.set_market_name("英国")
    page.resize(1100, 640)
    page.show()
    try:
        table = page._table
        qapp.processEvents()
        table.verticalScrollBar().setValue(12)
        qapp.processEvents()
        top = table.verticalScrollBar().value()
        assert top > 0
        before = table.cellWidget(13, 6)
        target = table.cellWidget(14, 6)
        following = table.cellWidget(15, 6)
        untouched = table.item(15, 0)
        toggle = next(b for b in target.findChildren(QPushButton) if b.text() == "禁用")
        edit = next(b for b in target.findChildren(QPushButton) if b.text() == "编辑")
        delete = next(b for b in before.findChildren(QPushButton) if b.text() == "删除")
        table.selectRow(14)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            delete.click()
        assert not before.isVisible()
        assert table.cellWidget(13, 6) is target
        assert table.cellWidget(14, 6) is following and table.item(14, 0) is untouched
        assert table.item(13, 5).data(Qt.ItemDataRole.UserRole) == original[14].item_id
        assert table.currentRow() == 13 and table.verticalScrollBar().value() == top
        assert page._count_label.text() == "共 39 项"
        assert page._enabled_label.text() == "已启用 39 项"

        updated = replace(original[14], name="修改后", expected_description="开门延时。" * 26)
        editor = MagicMock()
        editor.exec.return_value = QDialog.DialogCode.Accepted
        editor.candidate.return_value = updated
        with patch(
            "design_requirement_checker.ui.item_editor_dialog.ItemEditorDialog", return_value=editor
        ) as create:
            edit.click()
        assert create.call_args.kwargs["existing"] == original[14]
        assert table.item(13, 1).text() == "修改后"
        assert table.item(13, 4).toolTip() == updated.expected_description
        assert table.rowHeight(13) > 60
        toggle.click()
        qapp.processEvents()
        assert table.currentRow() == 13 and table.verticalScrollBar().value() == top
        assert (
            page.current_items()
            == original[:13] + (replace(updated, enabled=False),) + original[15:]
        )
        assert page._enabled_label.text() == "已启用 38 项"
        assert table.cellWidget(13, 6) is target and table.cellWidget(14, 6) is following
        assert table.item(14, 0) is untouched and table.item(13, 5).text() == "禁用"
        assert toggle.text() == "启用" and toggle.isVisible()
        assert table.item(13, 0).foreground().style() != Qt.BrushStyle.NoBrush
        toggle.click()
        assert toggle.text() == "禁用"
        assert table.item(13, 0).foreground().style() == Qt.BrushStyle.NoBrush
        assert table.item(13, 0).background().style() == Qt.BrushStyle.NoBrush
        assert page.current_items()[13] == updated and table.currentRow() == 13
    finally:
        page.close()


@pytest.mark.parametrize("phrase", ["功能A", "新短语"])
def test_incremental_rows_ignore_stale_actions_even_when_reusing_an_id(qapp, phrase):
    from design_requirement_checker.ui.checklist_page import ChecklistPage

    page = ChecklistPage((_item(),))
    page.show()
    try:
        table = page._table
        stale = next(
            b for b in table.cellWidget(0, 6).findChildren(QPushButton) if b.text() == "禁用"
        )
        replacement = (_item(phrase=phrase),)
        page.load_items(replacement)
        assert not stale.isVisible()
        stale.click()
        assert page.current_items() == replacement and table.item(0, 5).text() == "启用"
    finally:
        page.close()


class TestChecklistWorkspace:
    """Page-level working-copy behavior: rendering, add/edit wiring,
    disable/re-enable and confirmed delete. The page only mutates its own
    working copy; save/publish behavior lives in the MainWindow flow tests."""

    def test_empty_baseline_renders_zero_rows(self, qapp) -> None:
        from design_requirement_checker.ui.checklist_page import ChecklistPage

        dialog = ChecklistPage(())
        dialog.ensure_table()
        assert dialog._table.rowCount() == 0
        assert dialog._count_label.text() == "共 0 项"
        assert dialog.current_items() == ()

    def test_existing_rows_rendered(self, qapp) -> None:
        from design_requirement_checker.ui.checklist_page import ChecklistPage

        dialog = ChecklistPage((_item("a"), _item("b")))
        dialog.ensure_table()
        assert dialog._table.rowCount() == 2
        assert dialog._count_label.text() == "共 2 项"
        assert dialog._table.item(0, 0).text() == "A"  # code column
        assert dialog._table.item(0, 5).text() == "启用"

    def test_toggle_disable_and_reenable(self, qapp) -> None:
        from design_requirement_checker.ui.checklist_page import ChecklistPage

        dialog = ChecklistPage((_item("a"),))
        dialog.ensure_table()
        dialog._table.selectRow(0)
        dialog._on_toggle_enabled()
        assert dialog.current_items()[0].enabled is False
        assert dialog._table.item(0, 5).text() == "禁用"
        _assert_feedback(dialog, "已禁用", "未保存")
        dialog._on_toggle_enabled()
        assert dialog.current_items()[0].enabled is True
        assert dialog._table.item(0, 5).text() == "启用"
        _assert_feedback(dialog, "已启用", "未保存")

    def test_delete_cancel_keeps_item(self, qapp) -> None:
        from design_requirement_checker.ui.checklist_page import ChecklistPage

        dialog = ChecklistPage((_item("a"),))
        dialog.ensure_table()
        dialog._table.selectRow(0)
        with patch(
            "PySide6.QtWidgets.QMessageBox.question",
            return_value=QMessageBox.StandardButton.No,
        ):
            dialog._on_delete_selected()
        assert len(dialog.current_items()) == 1

    def test_incremental_delete_last_selects_preceding_then_clears_selection(self, qapp):
        from design_requirement_checker.ui.checklist_page import ChecklistPage

        page = ChecklistPage((_item("a"), _item("b")))
        page.set_market_name("英国")
        table = page.ensure_table()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            table.selectRow(1)
            page._on_delete_selected()
            assert table.currentRow() == 0 and page.current_items() == (_item("a"),)
            page._on_delete_selected()
        assert table.currentRow() == -1 and table.rowCount() == 0
        assert page.current_items() == ()
        assert page._count_label.text() == "共 0 项" and page._enabled_label.text() == "已启用 0 项"

    def test_delete_confirm_refreshes_rows_and_persists_on_save(self, qapp, tmp_path) -> None:
        baseline_path = tmp_path / "baseline.json"
        first, deleted, last = _item("a", "门控制"), _item("b", "温度报警"), _item("c", "过流保护")
        original = (first, deleted, last)
        save_baseline_to(baseline_path, original, "test-baseline")
        window = MainWindow(check_items=original, baseline_id="test-baseline")
        window.show()
        window._on_manage_clicked()
        page = window._management_page
        table = page._table
        table.selectRow(0)  # the clicked row, even if another is selected, is the target

        def confirm_delete() -> None:
            box = qapp.activeModalWidget()
            if isinstance(box, QMessageBox):
                box.button(QMessageBox.StandardButton.Yes).click()

        actions = table.cellWidget(1, 6)
        delete = next(
            button for button in actions.findChildren(QPushButton) if button.text() == "删除"
        )
        QTimer.singleShot(0, confirm_delete)
        delete.click()

        assert page.current_items() == (first, last)
        assert [table.item(row, 0).text() for row in range(table.rowCount())] == ["A", "C"]
        assert page._count_label.text() == "共 2 项"
        _assert_feedback(page, "已删除", "B", "未保存")
        assert load_baseline_from(baseline_path).items == original

        saved_notices = []

        def acknowledge_save() -> None:
            box = qapp.activeModalWidget()
            if isinstance(box, QMessageBox):
                saved_notices.append((box.icon(), box.text(), load_baseline_from(baseline_path)))
                box.accept()

        with patch(
            "design_requirement_checker.baseline_store.default_path", return_value=baseline_path
        ):
            save = page.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save)
            QTimer.singleShot(0, acknowledge_save)
            save.click()
            qapp.processEvents()

        assert len(saved_notices) == 1
        icon, text, saved = saved_notices[0]
        assert icon == QMessageBox.Icon.Information
        assert "保存成功" in text and "2 项" in text and "本地" in text
        assert saved.items == (first, last)
        assert load_baseline_from(baseline_path).items == (first, last)
        assert window._nav_tabs.tabText(1) == "检查项管理 (2)"
        _assert_feedback(page, "基准已保存")
        window.close()

    def test_add_item_appends_with_fresh_identity(self, qapp) -> None:
        from design_requirement_checker.ui.checklist_page import ChecklistPage

        dialog = ChecklistPage((_item("a"),))
        actions = dialog.ensure_table().cellWidget(0, 6)
        fresh = CheckItem(
            item_id="new-id",
            code="B",
            name="name-b",
            detection_phrase="功能B",
            aliases=(),
        )
        editor = MagicMock()
        editor.exec.return_value = QDialog.DialogCode.Accepted
        editor.candidate.return_value = fresh
        with patch(
            "design_requirement_checker.ui.item_editor_dialog.ItemEditorDialog",
            return_value=editor,
        ) as mock_editor:
            dialog._on_add()

        mock_editor.assert_called_once_with(existing=None, parent=dialog)
        assert dialog.current_items() == (_item("a"), fresh)
        assert dialog._table.rowCount() == 2
        assert dialog._table.cellWidget(0, 6) is actions
        _assert_feedback(dialog, "已新增", "B", "未保存")

    def test_edit_selected_replaces_row_keeping_identity(self, qapp) -> None:
        from design_requirement_checker.ui.checklist_page import ChecklistPage

        dialog = ChecklistPage((_item("a"),))
        dialog.ensure_table()
        edited = CheckItem(
            item_id="a",  # editor preserves the stable item_id
            code="A",
            name="renamed",
            detection_phrase="功能A",
            aliases=(),
        )
        editor = MagicMock()
        editor.exec.return_value = QDialog.DialogCode.Accepted
        editor.candidate.return_value = edited
        dialog._table.selectRow(0)
        with patch(
            "design_requirement_checker.ui.item_editor_dialog.ItemEditorDialog",
            return_value=editor,
        ) as mock_editor:
            dialog._on_edit_selected()

        assert mock_editor.call_args.kwargs["existing"] == _item("a")
        assert dialog.current_items() == (edited,)
        assert dialog._table.rowCount() == 1  # replaced, not appended
        assert dialog._table.item(0, 1).text() == "renamed"
        _assert_feedback(dialog, "已更新", "A", "未保存")

    def test_edit_cancelled_keeps_row(self, qapp) -> None:
        from design_requirement_checker.ui.checklist_page import ChecklistPage

        dialog = ChecklistPage((_item("a"),))
        dialog.ensure_table()
        editor = MagicMock()
        editor.exec.return_value = QDialog.DialogCode.Rejected
        dialog._table.selectRow(0)
        with patch(
            "design_requirement_checker.ui.item_editor_dialog.ItemEditorDialog",
            return_value=editor,
        ):
            dialog._on_edit_selected()
        assert dialog.current_items() == (_item("a"),)

    def test_close_without_save_never_calls_handler(self, qapp) -> None:
        """Leaving the section (返回文档核查) is not a save: the handler must
        stay untouched so the current baseline/results can never change."""
        from design_requirement_checker.ui.checklist_page import ChecklistPage

        handler = MagicMock(return_value=True)
        dialog = ChecklistPage((_item("a"),), save_handler=handler)
        dialog._on_close_requested()
        handler.assert_not_called()


class TestItemEditorFields:
    """Required-field enforcement and stable identity in the item editor."""

    def test_add_empty_code_blocks_accept(self, qapp) -> None:
        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

        dlg = ItemEditorDialog(existing=None)
        dlg._name_edit.setText("Something")
        dlg._phrase_edit.setText("Something")
        dlg._on_save()
        assert dlg.candidate() is None
        assert "编号" in dlg._error_label.text()  # inline #formError alert

    def test_add_empty_name_blocks_accept(self, qapp) -> None:
        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

        dlg = ItemEditorDialog(existing=None)
        dlg._code_edit.setText("C1")
        dlg._name_edit.setText("")
        dlg._phrase_edit.setText("Something")
        dlg._on_save()
        assert dlg.candidate() is None
        assert "功能名称" in dlg._error_label.text()

    def test_add_empty_phrase_blocks_accept(self, qapp) -> None:
        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

        dlg = ItemEditorDialog(existing=None)
        dlg._code_edit.setText("C1")
        dlg._name_edit.setText("N")
        dlg._phrase_edit.setText("")
        dlg._on_save()
        assert dlg.candidate() is None
        assert "检测短语" in dlg._error_label.text()

    def test_add_empty_expected_description_allowed(self, qapp) -> None:
        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

        dlg = ItemEditorDialog(existing=None)
        dlg._code_edit.setText("C1")
        dlg._name_edit.setText("N")
        dlg._phrase_edit.setText("P")
        dlg._expected_edit.setPlainText("")
        dlg._on_save()
        candidate = dlg.candidate()
        assert candidate is not None
        assert candidate.expected_description == ""

    def test_edit_preserves_stable_item_id(self, qapp) -> None:
        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

        existing = _item("keep-id")
        dlg = ItemEditorDialog(existing=existing)
        dlg._name_edit.setText("Renamed")
        dlg._on_save()
        candidate = dlg.candidate()
        assert candidate is not None
        assert candidate.item_id == "keep-id"
        assert candidate.name == "Renamed"

    def test_expected_description_is_multi_line_editor(self, qapp) -> None:
        from PySide6.QtWidgets import QPlainTextEdit

        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

        dlg = ItemEditorDialog(existing=None)
        assert isinstance(dlg._expected_edit, QPlainTextEdit)
        # Several lines visible by default; dialog large and resizable.
        assert dlg._expected_edit.minimumHeight() >= 96
        assert dlg.minimumWidth() >= 560
        assert dlg.minimumHeight() >= 520

    def test_long_multiline_expected_description_loads_edits_saves(self, qapp) -> None:
        """Real engineering descriptions are long: load → edit → save must
        round-trip the full multi-line text without truncation."""
        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

        long_desc = (
            "KL30电后延时3s输出，检测到电压小于9V时立即关闭输出；\n"
            "具有过压保护功能，过压阈值为16V，过压后延时500ms恢复；\n"
            "输出具有短路保护功能，短路解除后自动恢复，并记录故障码。"
        )
        existing = CheckItem(
            item_id="long-item",
            code="L-01",
            name="长描述项",
            detection_phrase="延时上电",
            expected_description=long_desc,
        )
        dlg = ItemEditorDialog(existing=existing)
        assert dlg._expected_edit.toPlainText() == long_desc  # loads untruncated
        edited = long_desc + "\n追加一行：低温启动功能要求。"
        dlg._expected_edit.setPlainText(edited)
        dlg._on_save()
        candidate = dlg.candidate()
        assert candidate is not None
        assert candidate.expected_description == edited  # saves untruncated
        assert candidate.expected_description.count("\n") == 3


class TestItemEditorPrototypeAlignment:
    """T7 — the editor follows the prototype form structure: labels above
    inputs, 编号+分类 on one row, multiline 备注, inline error, prototype
    dialog-actions wording with a primary 保存检查项."""

    def test_actions_use_prototype_wording_and_primary_save(self, qapp) -> None:
        from PySide6.QtWidgets import QDialogButtonBox

        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

        dlg = ItemEditorDialog(existing=None)
        box = dlg.findChild(QDialogButtonBox)
        assert box is not None
        save = box.button(QDialogButtonBox.StandardButton.Save)
        cancel = box.button(QDialogButtonBox.StandardButton.Cancel)
        assert save.text() == "保存检查项"
        assert save.property("primary") is True
        assert cancel.text() == "取消"

    def test_notes_is_multiline_and_error_starts_empty(self, qapp) -> None:
        from PySide6.QtWidgets import QPlainTextEdit

        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

        dlg = ItemEditorDialog(existing=None)
        assert isinstance(dlg._notes_edit, QPlainTextEdit)
        assert dlg._error_label.text() == ""  # no fabricated error state
        assert dlg._enabled_check.text() == "启用此检查项"


class TestAliasMetadataPreservation:
    """R5.4 — _build_aliases must preserve alias_id AND notes for unchanged
    text; only genuinely new alias texts get a fresh identity."""

    def test_unchanged_alias_preserves_id_and_notes(self, qapp) -> None:
        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

        item = _with_alias(_item("a"), text="alt", notes="keep-me")
        dlg = ItemEditorDialog(existing=item)
        result = dlg._build_aliases(["alt"])
        assert len(result) == 1
        assert result[0].alias_id == item.aliases[0].alias_id
        assert result[0].text == "alt"
        assert result[0].notes == "keep-me"

    def test_new_alias_gets_fresh_id_and_empty_notes(self, qapp) -> None:
        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

        dlg = ItemEditorDialog(existing=_item("a"))  # no existing aliases
        result = dlg._build_aliases(["brand-new"])
        assert len(result) == 1
        assert result[0].text == "brand-new"
        assert result[0].notes == ""

    def test_removed_alias_is_absent(self, qapp) -> None:
        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

        item = _with_alias(_item("a"), text="gone", notes="x")
        dlg = ItemEditorDialog(existing=item)
        assert dlg._build_aliases([]) == ()

    def test_edit_unrelated_field_preserves_all_alias_metadata(self, qapp) -> None:
        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

        item = _with_alias(_item("a"), text="keep-me", notes="note-A")
        dlg = ItemEditorDialog(existing=item)
        # Re-read the alias rows exactly the way _on_save does after editing
        # only category/name — the alias metadata must come through intact.
        raw = [
            line.strip() for line in dlg._aliases_edit.toPlainText().splitlines() if line.strip()
        ]
        new_aliases = dlg._build_aliases(raw)
        assert new_aliases[0].alias_id == item.aliases[0].alias_id
        assert new_aliases[0].text == item.aliases[0].text
        assert new_aliases[0].notes == item.aliases[0].notes

    def test_two_unchanged_aliases_both_preserved(self, qapp) -> None:
        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

        a1 = CheckItemAlias(alias_id="alias-1", text="alt-a", notes="note-a")
        a2 = CheckItemAlias(alias_id="alias-2", text="alt-b", notes="note-b")
        item = CheckItem(
            item_id="i1",
            code="C",
            name="N",
            detection_phrase="功能A",
            aliases=(a1, a2),
        )
        dlg = ItemEditorDialog(existing=item)
        result = dlg._build_aliases(["alt-a", "alt-b"])
        assert result[0].alias_id == "alias-1"
        assert result[0].notes == "note-a"
        assert result[1].alias_id == "alias-2"
        assert result[1].notes == "note-b"


class TestManageSectionAvailability:
    """检查项管理 tab availability derives from the UI lifecycle state."""

    def test_enabled_when_idle(self, qapp) -> None:
        window = MainWindow(check_items=(_item("a"),))
        window._update_actions()
        assert window._nav_tabs.isTabEnabled(1) is True
        window.close()

    def test_disabled_during_importing(self, qapp) -> None:
        window = MainWindow(check_items=(_item("a"),))
        window._state = UiState.IMPORTING
        window._update_actions()
        assert window._nav_tabs.isTabEnabled(1) is False
        window.close()

    def test_disabled_during_verifying(self, qapp) -> None:
        window = MainWindow(check_items=(_item("a"),))
        window._state = UiState.VERIFYING
        window._update_actions()
        assert window._nav_tabs.isTabEnabled(1) is False
        window.close()


class TestManageSectionWiring:
    """_on_manage_clicked activates the real embedded page wired to the real
    save handler and the current snapshot; leaving never publishes."""

    def test_manage_activates_page_with_handler_and_current_items(self, qapp) -> None:
        window = MainWindow(check_items=(_item("a"),))
        window._on_manage_clicked()
        assert window._nav_tabs.currentIndex() == 1
        assert window._pages.currentIndex() == 1
        page = window._management_page
        assert page.current_items() == (_item("a"),)
        assert page._save_handler == window._save_baseline_snapshot

        # Leaving the section without saving never publishes.
        page._on_close_requested()
        assert window._nav_tabs.currentIndex() == 0
        assert window._check_items == (_item("a"),)
        window.close()

    def test_management_page_resyncs_after_baseline_change(self, qapp) -> None:
        window = MainWindow(check_items=(_item("a"),))
        window._on_manage_clicked()
        assert window._management_page.current_items() == (_item("a"),)

        # An external baseline change (set_check_items installs a new tuple)
        # must replace a stale working copy on the next activation.
        window.set_check_items((_item("b"),), baseline_id="bid-b")
        window._on_manage_clicked()
        assert window._management_page.current_items() == (_item("b"),)
        window.close()

    def test_management_candidate_survives_tab_switch(self, qapp) -> None:
        window = MainWindow(check_items=(_item("a"),))
        window._on_manage_clicked()
        window._management_page._items.append(_item("b", phrase="功能B"))  # unsaved
        window._nav_tabs.setCurrentIndex(0)
        window._on_manage_clicked()
        assert len(window._management_page.current_items()) == 2  # candidate kept
        window._management_page.load_items(window._check_items)
        window.close()


class TestBaselineChangeInvalidatesStaleVerification:
    """A baseline change bumps the operation generation: results are cleared
    and a verification from the old generation can never become current."""

    def test_set_check_items_clears_results_and_bumps_gen(self, qapp) -> None:
        from design_requirement_checker.matching import verify

        window = MainWindow(check_items=(_item("a"),))
        document = _document(_block("body:p0", "功能A"))
        window.set_document(document)
        gen0 = window.start_verification()
        results = verify(document, (_item("a"),))
        window.complete_verification(gen0, results)
        assert len(window.results) == 1
        old_gen = window._op_generation

        window.set_check_items((_item("a"), _item("b", phrase="功能B")), baseline_id="new-bid")
        assert window.results == ()
        assert window._op_generation > old_gen
        assert window._baseline_id == "new-bid"
        window.close()

    def test_stale_verification_discarded_after_baseline_change(self, qapp) -> None:
        from design_requirement_checker.matching import verify

        window = MainWindow(check_items=(_item("a"),))
        document = _document(_block("body:p0", "功能A"))
        window.set_document(document)
        gen0 = window.start_verification()
        # Baseline changes mid-run — the in-flight outcome is now stale.
        window.set_check_items((_item("a"), _item("b", phrase="功能B")))
        results = verify(document, (_item("a"),))
        applied = window.complete_verification(gen0, results)
        assert applied is False
        assert window.results == ()
        window.close()


class TestPrototypeManagementLayout:
    def test_actions_and_wrapped_descriptions_fit_management_table(self, qapp) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QPushButton

        from design_requirement_checker.ui.checklist_page import ChecklistPage
        from design_requirement_checker.ui.style import apply_app_style

        apply_app_style(qapp)
        description = "开关门延时功能需支持工程师维护的完整要求；" * 12
        page = ChecklistPage(
            (
                CheckItem(
                    item_id="long",
                    code="DC-001",
                    name="门控制",
                    detection_phrase="门控制",
                    expected_description=description,
                    enabled=False,
                ),
            )
        )
        page.resize(976, 600)
        page.show()
        qapp.processEvents()
        table = page._table
        actions = table.cellWidget(0, 6)
        assert table.columnWidth(6) >= actions.minimumSizeHint().width()
        assert table.rowHeight(0) >= actions.minimumSizeHint().height()
        assert table.item(0, 4).text() == description
        assert table.wordWrap()
        assert table.textElideMode() is Qt.TextElideMode.ElideNone
        assert table.rowHeight(0) > 60  # multiple readable lines, not a clipped single row
        for button in actions.findChildren(QPushButton):
            assert button.width() >= button.minimumSizeHint().width()
            assert button.height() >= button.minimumSizeHint().height()
            assert actions.rect().contains(
                button.rect().translated(button.mapTo(actions, button.rect().topLeft()))
            )
        page.close()

    def test_editor_scrolls_form_and_keeps_actions_reachable_at_minimum(self, qapp) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QDialogButtonBox, QPlainTextEdit, QScrollArea

        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog
        from design_requirement_checker.ui.style import apply_app_style

        apply_app_style(qapp)
        dlg = ItemEditorDialog()
        assert (dlg.width(), dlg.height()) == (760, 640)
        dlg.resize(560, 520)
        dlg.show()
        qapp.processEvents()
        scroll = dlg.findChild(QScrollArea)
        assert scroll is not None and scroll.widgetResizable()
        assert isinstance(dlg._expected_edit, QPlainTextEdit)
        assert dlg._expected_edit.testAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled)
        assert dlg._expected_edit.minimumHeight() >= 96
        buttons = dlg.findChild(QDialogButtonBox)
        assert dlg.rect().contains(buttons.geometry())
        scroll.ensureWidgetVisible(dlg._notes_edit)
        qapp.processEvents()
        assert (
            scroll.viewport()
            .rect()
            .intersects(
                dlg._notes_edit.rect().translated(
                    dlg._notes_edit.mapTo(scroll.viewport(), dlg._notes_edit.rect().topLeft())
                )
            )
        )
        dlg.close()

    @pytest.mark.parametrize("activate_before_show", [False, True])
    def test_management_reflows_requirements_after_column_resize(
        self, qapp, activate_before_show
    ) -> None:
        from PySide6.QtCore import QDeadlineTimer, QEventLoop

        from design_requirement_checker.ui.checklist_page import ChecklistPage

        item = CheckItem(
            item_id="long",
            code="DC-001",
            name="门控制",
            detection_phrase="门控制",
            expected_description="开关门延时功能需支持工程师维护的完整要求；" * 12,
        )
        page = ChecklistPage((item,))
        page.resize(1392, 700)
        if activate_before_show:
            page.ensure_table()
        page.show()
        # A lazy table must use the available width before measuring wrapped rows.
        assert page._table.isVisible() and page._table.width() > page.width() // 2
        qapp.processEvents()
        before = page._table.rowHeight(0)
        page._table.setColumnWidth(1, 550)
        # Header stretching and the queued row-height timer can take more
        # than one event-loop turn on Windows. Wait for the visible result,
        # not a particular timer order or an arbitrary sleep duration.
        deadline = QDeadlineTimer(2000)
        while page._table.rowHeight(0) <= before and not deadline.hasExpired():
            qapp.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
        assert page._table.rowHeight(0) > before
        page.close()

    def test_editor_default_size_shows_notes_without_scrolling(self, qapp) -> None:
        from PySide6.QtWidgets import QScrollArea

        from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

        dlg = ItemEditorDialog()
        dlg.show()
        qapp.processEvents()
        scroll = dlg.findChild(QScrollArea)
        assert (
            scroll.viewport()
            .rect()
            .contains(
                dlg._notes_edit.rect().translated(
                    dlg._notes_edit.mapTo(scroll.viewport(), dlg._notes_edit.rect().topLeft())
                )
            )
        )
        dlg.close()


@pytest.mark.parametrize("edit", ["category", "replace", "delete"])
def test_review_legacy_alias_survives_unrelated_edit(qapp, edit) -> None:
    from design_requirement_checker.ui.item_editor_dialog import ItemEditorDialog

    item = _with_alias(_item("a"), text=" 旧别名 ", notes="keep original notes")
    dialog = ItemEditorDialog(existing=item)
    if edit == "category":
        dialog._category_edit.setText("新类别")
    else:
        dialog._aliases_edit.setPlainText(" 新内容 " if edit == "replace" else "")
    dialog._on_save()
    candidate = dialog.candidate()
    assert candidate is not None
    if edit == "category":
        assert candidate.category == "新类别"
        assert candidate.aliases == item.aliases
    elif edit == "replace":
        (alias,) = candidate.aliases
        assert alias.text == "新内容"
        assert alias.alias_id != item.aliases[0].alias_id
        assert alias.notes == ""
    else:
        assert not candidate.aliases
