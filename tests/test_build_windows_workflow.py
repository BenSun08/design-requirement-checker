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
