"""Exercise the real startup path without requiring an interactive desktop."""

import os
import subprocess
import sys
from pathlib import Path
from textwrap import indent

import pytest

from design_requirement_checker.baseline_store import save_baseline
from design_requirement_checker.domain import CheckItem

_TESTS_DIR = str(Path(__file__).resolve().parent)


def _item(item_id: str = "a") -> CheckItem:
    return CheckItem(
        item_id=item_id,
        code=item_id.upper(),
        name=f"name-{item_id}",
        detection_phrase=f"功能{item_id.upper()}",
        aliases=(),
    )


def _run_startup_script(
    tmp_path: Path, assertions: str, *, setup: str = ""
) -> subprocess.CompletedProcess[str]:
    """Run production ``main()`` in a subprocess with the baseline path
    redirected to ``tmp_path`` (never the developer's real AppData) and the
    given post-startup assertions executed against the created MainWindow.
    Optional setup installs fault injection before the startup call.
    """
    script = f"""
import os
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
import design_requirement_checker.__main__ as entry
import design_requirement_checker.baseline_store as store

baseline_file = Path(os.environ["TEST_BASELINE_PATH"])
store.default_path = lambda: baseline_file
{setup}

app = QApplication([])
created = []
failures = []

def inspect_and_close():
    windows = [w for w in app.topLevelWidgets() if w.isVisible()]
    try:
        assert len(windows) == 1, "Startup must show one main window"
        window = windows[0]
        created.append(window)
{indent(assertions.strip(), "        ")}
    except Exception as exc:
        import traceback
        traceback.print_exc()
        failures.append(repr(exc))
    finally:
        for window in windows:
            window.close()
        app.quit()

QTimer.singleShot(0, inspect_and_close)
assert entry.main([]) == 0
assert not failures, failures
assert len(created) == 1, "Startup must show one main window"
print("STARTUP-OK")
"""
    return subprocess.run(
        [sys.executable, "-c", script],
        env={
            **os.environ,
            "QT_QPA_PLATFORM": "offscreen",
            "TEST_BASELINE_PATH": str(tmp_path / "baseline.json"),
        },
        capture_output=True,
        text=True,
        timeout=30,
    )


class TestPersistedBaselineStartupComposition:
    """HOTFIX H3 — integration regression across the composition boundary.

    The unit tests separately proved that ``load_baseline_from`` returns
    source="primary" and that the UI handles no-baseline/backup/errors, but
    the boundary between them (``__main__.main`` feeding the source token
    into ``MainWindow.apply_baseline_load``) crashed on every normal
    restart with a persisted baseline. These tests exercise the real
    production path end-to-end in a subprocess with a temp baseline file.
    """

    def test_valid_primary_baseline_starts_without_crash(self, tmp_path) -> None:
        baseline_path = tmp_path / "markets" / "UK" / "baseline.json"
        items = (_item("a"), _item("b"))
        save_baseline(baseline_path, items, "bid-startup-1")

        result = _run_startup_script(
            tmp_path,
            """
assert window._baseline_load_state == "normal", window._baseline_load_state
assert window._baseline_banner.isHidden()
assert [i.item_id for i in window._check_items] == ["a", "b"]
assert window._baseline_id == "bid-startup-1"
assert window._management_page._table is None
assert window._management_page._count_label.text() == "共 2 项"
assert len(window._management_page.current_items()) == 2
""",
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert "STARTUP-OK" in result.stdout

    def test_backup_recovery_startup_shows_warning(self, tmp_path) -> None:
        baseline_path = tmp_path / "markets" / "UK" / "baseline.json"
        backup_path = baseline_path.with_suffix(".json.bak")
        baseline_path.parent.mkdir(parents=True)
        # Primary corrupt, backup valid → recovery from backup.
        baseline_path.write_text("{ not json", encoding="utf-8")
        save_baseline(backup_path, (_item("a"),), "bid-startup-2")

        result = _run_startup_script(
            tmp_path,
            """
assert window._baseline_load_state == "backup", window._baseline_load_state
assert not window._baseline_banner.isHidden()
assert "已从备份基准恢复" in window._baseline_banner.text()
assert len(window._check_items) == 1
assert window._baseline_id == "bid-startup-2"
""",
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert "STARTUP-OK" in result.stdout

    def test_first_launch_no_baseline_startup(self, tmp_path) -> None:
        # No baseline.json and no .bak → ordinary first-use state.
        result = _run_startup_script(
            tmp_path,
            """
assert window._baseline_load_state == "no-baseline", window._baseline_load_state
assert window._baseline_banner.isHidden()
assert window._check_items == ()
""",
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert "STARTUP-OK" in result.stdout


class TestImportWorkflowStaysAlive:
    """HOTFIX H4 — reproduce the reported user workflow end-to-end.

    Start with a valid persisted PRIMARY baseline, import a real DOCX
    through the background ImportWorker, wait for completion, run
    verification, and confirm the process never exits unexpectedly. This
    runs the real production composition in a subprocess so an unhandled
    exception (the kind PyInstaller surfaces as a startup dialog) fails
    the run.
    """

    def test_startup_then_import_then_verify_keeps_process_alive(self, tmp_path) -> None:
        baseline_path = tmp_path / "markets" / "UK" / "baseline.json"
        # Detection phrase matches text produced by fixture_factory.build_normal.
        item = CheckItem(
            item_id="a",
            code="A",
            name="name-a",
            detection_phrase="plain body paragraph one",
            aliases=(),
        )
        save_baseline(baseline_path, (item,), "bid-import-1")
        docx_path = tmp_path / "sample.docx"

        script = f"""
import os, sys
sys.path.insert(0, {os.path.join(_TESTS_DIR)!r})
from pathlib import Path
import fixture_factory
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
import design_requirement_checker.__main__ as entry
import design_requirement_checker.baseline_store as store

docx_file = Path(os.environ["TEST_DOCX_PATH"])
fixture_factory.build_normal(docx_file)

baseline_file = Path(os.environ["TEST_BASELINE_PATH"])
store.default_path = lambda: baseline_file

app = QApplication([])
created = []
stage = {{"name": "startup"}}
failure = []

def record_stage(name, window):
    stage["name"] = name
    print("WORKFLOW", name, "state=", window.state.name, "threads=",
          [(t.isRunning(), t.isFinished()) for t in window._active_threads], flush=True)

def stop_when_retired():
    # Failure paths must also preserve QApplication/window until all owned
    # workers finish. quit() requests loop exit; it cannot interrupt Python.
    window = created[0] if created else None
    if window is not None and window._active_threads:
        if window._cancel_event is not None:
            window._cancel_event.set()
        for thread in window._active_threads:
            thread.quit()
        QTimer.singleShot(10, stop_when_retired)
        return
    if window is not None:
        record_stage("retired", window)
        window.close()
    app.quit()

def find_window():
    for w in app.topLevelWidgets():
        if w.isVisible():
            return w
    return None

def step_import():
    try:
        window = find_window()
        assert window is not None
        created.append(window)
        assert window._baseline_load_state == "normal"
        record_stage("startup", window)
        window._start_import(str(docx_file))
        assert window.state.name == "IMPORTING"
        record_stage("importing", window)
        QTimer.singleShot(50, poll_ready)
    except Exception as exc:  # noqa: BLE001
        failure.append(("import", repr(exc)))
        stop_when_retired()

def poll_ready():
    try:
        window = find_window()
        assert window.state.name != "FAILED", window._summary_label.text()
        if window.state.name != "READY":
            QTimer.singleShot(50, poll_ready)
            return
        assert window._document is not None
        record_stage("ready", window)
        window._on_run_clicked()
        assert window.state.name == "VERIFYING"
        record_stage("verifying", window)
        QTimer.singleShot(50, poll_completed)
    except Exception as exc:  # noqa: BLE001
        failure.append((stage["name"], repr(exc)))
        stop_when_retired()

def poll_completed():
    try:
        window = find_window()
        assert window.state.name != "FAILED", window._summary_label.text()
        if window.state.name != "COMPLETED":
            QTimer.singleShot(50, poll_completed)
            return
        assert len(window._results) == 1
        assert window._results[0].status.name == "CONFIGURED"
        if stage["name"] != "completed":
            record_stage("completed", window)
        # Do not tear down while a worker QThread is still alive: closing or
        # quitting mid-teardown races the thread's deleteLater cleanup and
        # fast-fails the process on Windows (0xC0000409).
        if window._active_threads:
            QTimer.singleShot(50, poll_completed)
            return
        stop_when_retired()
    except Exception as exc:  # noqa: BLE001
        failure.append((stage["name"], repr(exc)))
        stop_when_retired()

QTimer.singleShot(150, step_import)
rc = entry.main([])
assert not failure, f"workflow failed at {{failure}}"
assert stage["name"] == "retired", stage["name"]
assert created[0].state.name == "COMPLETED"
assert not created[0]._active_threads
print("WORKFLOW-OK rc=", rc)
"""
        result = subprocess.run(
            [sys.executable, "-c", script],
            env={
                **os.environ,
                "QT_QPA_PLATFORM": "offscreen",
                "TEST_BASELINE_PATH": str(tmp_path / "baseline.json"),
                "TEST_DOCX_PATH": str(docx_path),
                "PYTHONFAULTHANDLER": "1",
            },
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert result.returncode == 0, (
            f"return code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
        assert "WORKFLOW-OK" in result.stdout


def test_startup_shows_window_and_exits_when_closed(tmp_path) -> None:
    # Catch a missing show(), broken composition, or event loop that never exits.
    # First launch explicitly means neither the temporary primary nor backup
    # exists. Never read or delete a developer's actual AppData baseline.
    assert not (tmp_path / "baseline.json").exists()
    assert not (tmp_path / "baseline.json.bak").exists()
    result = _run_startup_script(
        tmp_path,
        """
assert window._baseline_load_state == "no-baseline"
assert window._check_items == ()
assert window._management_page._table is None
assert window._management_page.current_items() == ()
assert window._pages.currentIndex() == 0
assert window._pages.currentWidget().isVisible()
assert window._workspace_stack.currentIndex() == 0
assert window._workspace_stack.currentWidget().isVisible()
assert not window._management_page.isVisible()

for button, label, enabled in (
    (window._import_button, "选择 DOCX", True),
    (window._empty_import_button, "选择 DOCX 文件", True),
    (window._run_button, "开始核查", False),
    (window._cancel_button, "取消核查", False),
):
    assert button.text() == label
    assert button.isVisible(), label
    assert button.isEnabled() is enabled, label

assert window._nav_tabs.isVisible()
assert window._nav_tabs.currentIndex() == 0
assert window._nav_tabs.isTabEnabled(0)
assert window._nav_tabs.isTabEnabled(1)
window._nav_tabs.setCurrentIndex(1)
assert window._pages.currentWidget() is window._management_page
assert window._management_page.isVisible()
assert window._management_page._table.rowCount() == 0
assert not window._empty_import_button.isVisible()
window._nav_tabs.setCurrentIndex(0)
assert window._pages.currentIndex() == 0
assert window._empty_import_button.isVisible()
assert not window._management_page.isVisible()
""",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "STARTUP-OK" in result.stdout


def test_f11_startup_defers_legacy_and_can_resume(tmp_path):
    legacy_backup = tmp_path / "baseline.json.bak"
    save_baseline(legacy_backup, (_item("legacy"),), "legacy-id")
    before = legacy_backup.read_bytes()
    result = _run_startup_script(
        tmp_path,
        """
from PySide6.QtWidgets import QMessageBox
from design_requirement_checker.domain import Market
assert window._market_selector.currentText() == "英国"
assert window._check_items == ()
assert not (baseline_file.parent / "markets" / "UK" / "baseline.json").exists()
assert "备份" in window._legacy_notice.text() and "1" in window._legacy_notice.text()
window._nav_tabs.setCurrentIndex(1)
assert window._legacy_resume.isVisible()
window._choose_legacy_destination = lambda candidate: None
window._legacy_resume.click()
assert window._market_selector.currentText() == "英国"
window._choose_legacy_destination = lambda candidate: Market.IT
QMessageBox.question = lambda *args: QMessageBox.StandardButton.Yes
window._legacy_resume.click()
assert window._market_selector.currentText() == "意大利"
assert window._baseline_id == "legacy-id"
assert [item.item_id for item in window._check_items] == ["legacy"]
assert "备份" in window._legacy_notice.text()
""",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "markets" / "IT" / "baseline.json").read_bytes() == before
    assert legacy_backup.read_bytes() == before
    reopened = _run_startup_script(
        tmp_path,
        """
assert window._market_selector.currentText() == "意大利"
assert window._baseline_id == "legacy-id"
assert window._legacy_resume.isHidden()
""",
    )
    assert reopened.returncode == 0, reopened.stdout + reopened.stderr


def test_f11_startup_reconciles_after_abrupt_process_exit(tmp_path):
    baseline = tmp_path / "baseline.json"
    save_baseline(baseline, (_item("legacy"),), "legacy-id")
    original = baseline.read_bytes()
    process = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import os
from pathlib import Path
from design_requirement_checker import application, baseline_store
from design_requirement_checker.domain import Market

baseline_store.default_path = lambda: Path(os.environ["TEST_BASELINE_PATH"])
publish = baseline_store._publish_legacy_copy

def install_and_exit(target, raw):
    publish(target, raw)
    os._exit(73)

baseline_store._publish_legacy_copy = install_and_exit
application.assign_legacy_baseline(application.inspect_legacy_baseline(), Market.IT)
""",
        ],
        env={**os.environ, "TEST_BASELINE_PATH": str(baseline)},
        capture_output=True,
        timeout=15,
    )
    assert process.returncode == 73, process.stdout + process.stderr
    target = tmp_path / "markets" / "IT" / "baseline.json"
    assert target.read_bytes() == original
    reopened = _run_startup_script(
        tmp_path,
        """
assert window._market_selector.currentText() == "意大利"
assert window._baseline_id == "legacy-id"
assert window._legacy_resume.isHidden()
assert "已将旧版基准主文件" in window._legacy_notice.text()
""",
    )
    assert reopened.returncode == 0, reopened.stdout + reopened.stderr
    assert target.read_bytes() == baseline.read_bytes() == original
    assert not target.with_suffix(".json.bak").exists()


def test_f12_startup_adopts_catalog_and_reports_invalid_index(tmp_path):
    result = _run_startup_script(
        tmp_path,
        """
assert window._market_selector.currentText() == "英国"
assert window._manage_markets_button.isVisible()
assert window._manage_markets_button.isEnabled()
""",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    index = tmp_path / "markets" / "catalog" / "index.json"
    assert index.is_file()
    index.write_bytes(b"malformed index")
    blocked = _run_startup_script(
        tmp_path,
        """
assert "市场目录" in window._baseline_banner.text()
assert "权限" in window._baseline_banner.text() and "重启" in window._baseline_banner.text()
assert window._baseline_details.isVisible() and window._baseline_details.isEnabled()
assert not window._market_selector.isEnabled()
assert not window._manage_markets_button.isEnabled()
assert not window._nav_tabs.isTabEnabled(1)
""",
    )
    assert blocked.returncode == 0, blocked.stdout + blocked.stderr
    assert index.read_bytes() == b"malformed index"


def test_f12_startup_retries_cleanup_and_keeps_retired_legacy_history(tmp_path):
    legacy = tmp_path / "baseline.json"
    backup = tmp_path / "baseline.json.bak"
    save_baseline(legacy, (_item("legacy"),), "legacy-id")
    save_baseline(backup, (_item("older"),), "older-id")
    original_pair = (legacy.read_bytes(), backup.read_bytes())
    process = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import os
from pathlib import Path
from design_requirement_checker import application, baseline_store

baseline_store.default_path = lambda: Path(os.environ["TEST_BASELINE_PATH"])
application.initialize_market_catalog()
market = application.add_market("Legacy region").active_markets[-1]
application.assign_legacy_baseline(application.inspect_legacy_baseline(), market.market_id)
application.save_market_baseline(market.market_id, ())
confirmation = application.prepare_market_deletion(market.market_id)
print(market.market_id, flush=True)
remove = baseline_store._remove_retired_file

def remove_then_exit(path):
    remove(path)
    os._exit(74)

baseline_store._remove_retired_file = remove_then_exit
application.delete_market(confirmation)
""",
        ],
        env={**os.environ, "TEST_BASELINE_PATH": str(legacy)},
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert process.returncode == 74, process.stdout + process.stderr
    retired_id = process.stdout.strip()
    primary = tmp_path / "markets" / retired_id / "baseline.json"
    assert not primary.exists()
    assert primary.with_suffix(".json.bak").exists()
    reopened = _run_startup_script(
        tmp_path,
        f"""
from design_requirement_checker import application
catalog = application.current_market_catalog()
assert window._market_selector.currentText() == "英国"
assert window._market_selector.findText("Legacy region") < 0
assert catalog.retired_markets[0].market_id == {retired_id!r}
assert catalog.retired_markets[0].cleanup_state == "complete"
assert catalog.legacy_assignment.destination == {retired_id!r}
assert "Legacy region" in window._legacy_notice.text()
assert "该市场随后已删除" in window._legacy_notice.text()
assert window._legacy_resume.isHidden()
app_catalog = application.add_market("Legacy region")
recreated = app_catalog.active_markets[-1]
assert recreated.market_id != {retired_id!r}
assert application.load_market_baseline(recreated.market_id).source == "no-baseline"
""",
    )
    assert reopened.returncode == 0, reopened.stdout + reopened.stderr
    assert not primary.with_suffix(".json.bak").exists()
    assert (legacy.read_bytes(), backup.read_bytes()) == original_pair


def test_f12_startup_reopens_added_renamed_and_selected_market(tmp_path):
    created = _run_startup_script(
        tmp_path,
        """
from design_requirement_checker import application
market = application.add_market("France").active_markets[-1]
application.rename_market(market.market_id, "French market")
application.select_market(market.market_id)
""",
    )
    assert created.returncode == 0, created.stdout + created.stderr
    reopened = _run_startup_script(
        tmp_path,
        """
assert window._market_selector.count() == 3
assert window._market_selector.currentText() == "French market"
assert "French market" in window._empty_caption.text()
assert window._check_items == ()
assert not window._run_button.isEnabled()
""",
    )
    assert reopened.returncode == 0, reopened.stdout + reopened.stderr


def test_f11_startup_restores_last_switch_and_preserves_unsaved_draft_boundary(tmp_path):
    markets = tmp_path / "markets"
    save_baseline(markets / "UK" / "baseline.json", (_item("uk"),), "uk-baseline-id")
    save_baseline(markets / "IT" / "baseline.json", (_item("it"),), "it-baseline-id")

    for selected, decision in (("英国", "stay"), ("意大利", "save"), ("英国", None)):
        script = f"""
from PySide6.QtWidgets import QPushButton
from design_requirement_checker import application
assert window._market_selector.currentText() == {selected!r}
decision = {decision!r}
if decision is not None:
    if decision == "stay":
        window._market_selector.setCurrentIndex(1)
    window._nav_tabs.setCurrentIndex(1)
    page = window._management_page
    assert page.current_items()[0].item_id == "it"
    assert page.current_items()[0].enabled
    next(button for button in page.findChildren(QPushButton) if button.text() == "禁用").click()
    window._confirm_market_switch = lambda destination: decision
    window._market_selector.setCurrentIndex(0)
    assert window._market_selector.currentText() == ("意大利" if decision == "stay" else "英国")
    if decision == "stay":
        assert window._has_pending_draft()
        from PySide6.QtWidgets import QApplication, QMessageBox

        def discard_on_close():
            box = QApplication.activeModalWidget()
            assert isinstance(box, QMessageBox)
            next(button for button in box.buttons()
                 if box.buttonRole(button) == QMessageBox.ButtonRole.DestructiveRole).click()

        QTimer.singleShot(0, discard_on_close)
else:
    assert window._baseline_id == "uk-baseline-id"
    assert window._check_items[0].item_id == "uk"
    window._market_selector.setCurrentIndex(1)
    assert window._baseline_id == "it-baseline-id"
    assert not window._check_items[0].enabled
"""
        result = _run_startup_script(tmp_path, script)
        assert result.returncode == 0, result.stdout + result.stderr


def test_f12_desktop_assigns_deferred_legacy_to_an_added_market(tmp_path):
    legacy = tmp_path / "baseline.json"
    save_baseline(legacy, (_item("legacy"),), "legacy-id")
    original = legacy.read_bytes()
    prepared = _run_startup_script(
        tmp_path,
        """
from design_requirement_checker import application
application.add_market("France")
""",
    )
    assert prepared.returncode == 0, prepared.stdout + prepared.stderr

    assigned = _run_startup_script(
        tmp_path,
        """
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QMessageBox, QPushButton
from design_requirement_checker import application

def confirm_assignment():
    confirmation = QApplication.activeModalWidget()
    assert isinstance(confirmation, QMessageBox)
    assert "France" in confirmation.text()
    confirmation.button(QMessageBox.StandardButton.Yes).click()

def choose_market():
    dialog = QApplication.activeModalWidget()
    assert isinstance(dialog, QDialog)
    choices = dialog.findChild(QComboBox)
    assert choices.currentText() == "暂不归属"
    choices.setCurrentIndex(choices.findText("France"))
    QTimer.singleShot(0, confirm_assignment)
    next(button for button in dialog.findChildren(QPushButton) if button.text() == "继续").click()

window._nav_tabs.setCurrentIndex(1)
QTimer.singleShot(0, choose_market)
window._legacy_resume.click()
assert window._market_selector.currentText() == "France"
assert window._legacy_resume.isHidden()
assert window._baseline_id == "legacy-id"
catalog = application.current_market_catalog()
assert catalog.legacy_assignment.destination == catalog.selected_market
assert catalog.legacy_assignment.destination_name == "France"
""",
    )
    assert assigned.returncode == 0, assigned.stdout + assigned.stderr
    assert legacy.read_bytes() == original


_WINDOWS_RETIREMENT_STAGING = """
import sys
from types import SimpleNamespace
from unittest.mock import patch

# On Windows, use the actual write-through rename. On other hosts, exercise
# the real staging/unlink logic with a local rename in its place. Limit the
# platform override to cleanup so the transaction uses the host's OS lock.
if sys.platform != "win32":
    remove = store._remove_retired_file

    def rename_in_test(source, destination, *, replace_existing):
        assert not replace_existing
        assert not destination.exists()
        source.rename(destination)

    def remove_with_windows_staging(path):
        with (
            patch.object(store, "sys", SimpleNamespace(platform="win32")),
            patch.object(store, "_rename_durably", rename_in_test),
        ):
            remove(path)

    store._remove_retired_file = remove_with_windows_staging
"""


@pytest.mark.parametrize(
    "filename", ["baseline.json", "baseline.json.bak"], ids=["primary", "backup"]
)
def test_f12_startup_finishes_interrupted_windows_staging(tmp_path, monkeypatch, filename):
    import json

    from design_requirement_checker import application
    from design_requirement_checker import baseline_store as store

    legacy = tmp_path / "baseline.json"
    monkeypatch.setattr(store, "default_path", lambda: legacy)
    application.initialize_market_catalog()
    for market in ("UK", "IT"):
        application.save_market_baseline(market, (_item(f"{market}-old"),))
        application.save_market_baseline(market, (_item(f"{market}-new"),))
    application.select_market("IT")

    markets = tmp_path / "markets"
    primary = markets / "IT" / "baseline.json"
    backup = primary.with_suffix(".json.bak")
    unrelated = {path: path.read_bytes() for path in (markets / "UK").glob("baseline.json*")}
    assert len(unrelated) == 2
    staging = markets / "catalog" / ".retired-files" / "IT"
    target = staging / filename
    original = (primary.parent / filename).read_bytes()
    probe = f"""
retirement_stage = baseline_file.parent / "markets" / "catalog" / ".retired-files" / "IT"
staged_target = retirement_stage / {filename!r}
original_target = baseline_file.parent / "markets" / "IT" / {filename!r}
unlink = Path.unlink
"""
    crashed = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import os
from pathlib import Path
from design_requirement_checker import application, baseline_store as store

baseline_file = Path(os.environ["TEST_BASELINE_PATH"])
store.default_path = lambda: baseline_file
"""
            + _WINDOWS_RETIREMENT_STAGING
            + probe
            + """
def exit_before_staged_unlink(path, *args, **kwargs):
    if path == staged_target and path.is_file():
        assert not original_target.exists()
        os._exit(74)
    return unlink(path, *args, **kwargs)

Path.unlink = exit_before_staged_unlink
application.delete_market(application.prepare_market_deletion("IT"))
""",
        ],
        env={**os.environ, "TEST_BASELINE_PATH": str(legacy)},
        capture_output=True,
        text=True,
        timeout=20,
    )

    def assert_retirement_state(state):
        index = json.loads((markets / "catalog" / "index.json").read_text(encoding="utf-8"))
        assert index["retiredMarkets"] == [{"marketId": "IT", "cleanupState": state}]
        assert index["selectedMarketId"] == "UK"
        assert [entry["marketId"] for entry in index["activeMarkets"]] == ["UK"]
        assert {path: path.read_bytes() for path in unrelated} == unrelated

    assert crashed.returncode == 74, crashed.stdout + crashed.stderr
    assert_retirement_state("pending")
    assert not primary.exists()
    assert backup.exists() == (filename == "baseline.json")
    assert not (primary.parent / filename).exists()
    assert target.read_bytes() == original
    assert list(staging.iterdir()) == [target]

    blocked = _run_startup_script(
        tmp_path,
        """
assert window._market_selector.currentData() == "UK"
assert window._market_selector.findData("IT") == -1
assert "清理待重试" in window.statusBar().currentMessage()
""",
        setup=_WINDOWS_RETIREMENT_STAGING
        + probe
        + """
def deny_staged_unlink(path, *args, **kwargs):
    if path == staged_target:
        raise PermissionError("controlled staging cleanup failure")
    return unlink(path, *args, **kwargs)

Path.unlink = deny_staged_unlink
""",
    )
    assert blocked.returncode == 0, blocked.stdout + blocked.stderr
    assert target.read_bytes() == original
    assert_retirement_state("pending")

    reopened = _run_startup_script(
        tmp_path,
        """
assert window._market_selector.currentData() == "UK"
assert window._market_selector.findData("IT") == -1
assert window._check_items[0].item_id == "UK-new"
assert "清理待重试" not in window.statusBar().currentMessage()
""",
        setup=_WINDOWS_RETIREMENT_STAGING,
    )
    assert reopened.returncode == 0, reopened.stdout + reopened.stderr
    assert not primary.exists()
    assert not backup.exists()
    assert not list(staging.glob("*"))
    assert_retirement_state("complete")


@pytest.mark.parametrize("retry", ["assign", "ordinary", "foreign", "moved", "changed"])
def test_legacy_install_process_exit_before_windows_rename(tmp_path, monkeypatch, retry):
    """Exit with the actual hard link present, before entering MoveFileExW."""
    from design_requirement_checker import application as app
    from design_requirement_checker import baseline_store as store

    legacy = tmp_path / "baseline.json"
    monkeypatch.setattr(store, "default_path", lambda: legacy)
    save_baseline(legacy, (), "prior")
    save_baseline(legacy, (_item("legacy"),), "original")
    backup = legacy.with_suffix(".json.bak")
    original = legacy.read_bytes(), backup.read_bytes()
    child = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import os
from pathlib import Path
from types import SimpleNamespace
from design_requirement_checker import application as app, baseline_store as store
root = Path(os.environ["TEST_BASELINE_PATH"])
store.default_path = lambda: root
app.initialize_market_catalog()
target = store.market_baseline_path(root, "IT")
stage = target.with_name(".legacy-copy")
publish = store._publish_legacy_copy

def before_rename(src, dst, *, replace_existing):
    assert dst == target and not replace_existing and not target.exists()
    assert src.samefile(stage) and stage.stat().st_nlink == 2
    (root.parent / "link-path").write_text(str(src), encoding="utf-8")
    os._exit(77)

def windows_publish(*args):
    store.sys = SimpleNamespace(platform="win32")
    store._rename_durably = before_rename
    publish(*args)

store._publish_legacy_copy = windows_publish
app.assign_legacy_baseline(app.inspect_legacy_baseline(), "IT")
""",
        ],
        env={**os.environ, "TEST_BASELINE_PATH": str(legacy)},
        capture_output=True,
        timeout=15,
    )
    assert child.returncode == 77, child.stdout + child.stderr
    target = store.market_baseline_path(legacy, "IT")
    stage = target.with_name(".legacy-copy")
    link = Path((tmp_path / "link-path").read_text(encoding="utf-8"))
    assert link.samefile(stage) and not target.exists()
    assert (legacy.read_bytes(), backup.read_bytes()) == original
    intent = app.initialize_market_catalog().legacy_assignment
    assert app.recover_legacy_assignment() == intent and intent.status.value == "pending"
    candidate = app.inspect_legacy_baseline()
    if retry in ("foreign", "moved"):
        unrelated = link.rename(target.with_name("independent"))
        if retry == "foreign":
            link.write_bytes(original[0])
        assert app.retry_market_cleanup().cleanup_errors
        assert app.assign_legacy_baseline(candidate, "IT").status.value == "error"
        assert not target.exists() and app.current_market_catalog().legacy_assignment == intent
        assert unrelated.samefile(stage) and app.inspect_market_cleanup()[1]
        if retry == "foreign":
            assert link.read_bytes() == original[0] and not link.samefile(stage)
            link.unlink()
        unrelated.rename(link)
    if retry == "ordinary":
        app.save_market_baseline("IT", ())
        assert app.recover_legacy_assignment().status.value == "none"
        assert app.load_market_baseline("IT").items == ()
    else:
        if retry == "changed":
            save_baseline(legacy, (), "revised")
            original = legacy.read_bytes(), backup.read_bytes()
            assert app.assign_legacy_baseline(candidate, "IT").status.value == "conflict"
            assert not target.exists()
            candidate = app.inspect_legacy_baseline()
        if retry == "assign":
            assert app.inspect_market_cleanup()[1]
            assert not app.retry_market_cleanup().cleanup_errors
            assert not link.exists() and stage.stat().st_nlink == 1
        receipt = app.assign_legacy_baseline(candidate, "IT")
        assert receipt.status.value == "completed", receipt.detail
        assert app.recover_legacy_assignment() == receipt
        assert target.read_bytes() == original[0]
    assert not link.exists() and not stage.exists() and not target.with_suffix(".json.bak").exists()
    assert not app.delete_market(app.prepare_market_deletion("IT")).cleanup_errors
    assert (legacy.read_bytes(), backup.read_bytes()) == original
