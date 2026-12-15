"""The manual Windows build runs each quality command as its own failing step."""

from pathlib import Path


def test_windows_quality_steps_gate_pyinstaller():
    workflow = (
        Path(__file__).resolve().parents[1] / ".github/workflows/build-windows.yml"
    ).read_text(encoding="utf-8")
    steps = workflow.split("      - name: ")[1:]
    packaging = next(index for index, step in enumerate(steps) if " -m PyInstaller " in step)
    for command in (
        "python -m pytest -q",
        "python -m ruff check .",
        "python -m ruff format --check .",
        "python -m mypy src",
        "python -m pip check",
    ):
        matches = [
            index
            for index, step in enumerate(steps)
            if f"        run: {command}" in step.splitlines()
        ]
        assert len(matches) == 1 and matches[0] < packaging, command
        assert "continue-on-error:" not in steps[matches[0]]
    assert "continue-on-error:" not in workflow
    assert "if: always()" not in steps[packaging]


def test_windows_upload_requires_packaged_application_smoke():
    root = Path(__file__).resolve().parents[1]
    workflow = (root / ".github/workflows/build-windows.yml").read_text(encoding="utf-8")
    steps = workflow.split("      - name: ")[1:]
    build = next(i for i, step in enumerate(steps) if " -m PyInstaller " in step)
    upload = next(i for i, step in enumerate(steps) if "actions/upload-artifact@" in step)
    smoke = [i for i, step in enumerate(steps) if "packaging/windows/smoke.ps1" in step]
    assert len(smoke) == 1 and build < smoke[0] < upload
    assert "shell: powershell" in steps[smoke[0]]
    assert "timeout-minutes:" in steps[smoke[0]]
    assert "if:" not in steps[smoke[0]] + steps[upload]
    assert "path: dist/DesignRequirementChecker/" in steps[upload]
    assert "continue-on-error:" not in workflow


def test_windows_smoke_guards_synthetic_profile_and_checks_results():
    # Windows PowerShell 5.1 needs a BOM for the localized UI Automation names.
    raw = (Path(__file__).resolve().parents[1] / "packaging/windows/smoke.ps1").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    script = raw.decode("utf-8-sig").replace("\r\n", "\n")
    seed = script.split("@'\n", 1)[1].split("\n'@ | python -", 1)[0]
    compile(seed.encode("ascii"), "<synthetic smoke>", "exec")
    assert script.index("github-hosted") < script.index("save_market_baseline(")
    assert script.index("$env:GITHUB_SHA") < script.index("Start-Process")
    assert seed.index("any(root.iterdir())") < seed.index("save_market_baseline(")
    assert "PKG01 · Alarm · 已配置" in script
    assert "qwindows.dll" in script and "python313.dll" in script
    assert "$app.ExitCode -ne 0" in script
    assert "(Get-FileHash $sample -Algorithm SHA256).Hash -ne $before" in script


def test_windows_smoke_handles_native_picker_controls_exposed_as_panes():
    # Hosted Windows reported three nested controls with ID 1148, plus a list item
    # and a button with ID 1. Neither required control offered its usual UIA role.
    script = (Path(__file__).resolve().parents[1] / "packaging/windows/smoke.ps1").read_text(
        encoding="utf-8-sig"
    )
    assert "Find-PickerControl '1148' 'Edit'" in script
    assert "Find-PickerControl '1' 'Button'" in script
    selector = script.split("function Find-PickerControl", 1)[1].split("\n}", 1)[0]
    assert "$dialog.FindAll($subtree, $ownProcess)" in selector
    assert ".AutomationId" in selector and ".ClassName" in selector
    assert ".NativeWindowHandle -ne 0" in selector
    assert ".ControlType" not in selector
    assert "WM_SETTEXT" in script and "BM_CLICK" in script
    assert "SendMessageTimeout" in script
    choose = script.index("[SmokePicker]::Choose(")
    assert script.index("Wait-SmokeControl 'file picker'") < choose
    assert choose < script.index("Wait-SmokeControl 'enabled verification button'")
