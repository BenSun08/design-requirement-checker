"""Run repository checks with the current Python interpreter, without fetching or fixing."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from importlib import metadata
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def _run(*command: str, env: dict[str, str] | None = None) -> bool:
    label = " ".join(command)
    print(f"RUN  {label}", flush=True)
    if command[0] == "git":
        # Do not implicitly download missing objects in a partial checkout.
        env = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
    try:
        result = subprocess.run(command, cwd=ROOT, env=env, check=False)
    except OSError as exc:
        print(f"FAIL {label} ({exc})", flush=True)
        return False
    passed = result.returncode == 0
    status = "PASS" if passed else f"FAIL (exit {result.returncode})"
    print(f"{status} {label}", flush=True)
    return passed


def _qt_check(*args: str) -> bool:
    # Keep overrides local to the test process. Tests that access the store also
    # inject temporary paths since native Windows known folders may ignore APPDATA.
    with TemporaryDirectory(prefix="drc-verify-") as home:
        env = dict(
            os.environ,
            QT_QPA_PLATFORM="offscreen",
            HOME=home,
            USERPROFILE=home,
            APPDATA=str(Path(home, "Roaming")),
            LOCALAPPDATA=str(Path(home, "Local")),
            XDG_DATA_HOME=str(Path(home, "data")),
            XDG_CONFIG_HOME=str(Path(home, "config")),
        )
        return _run(sys.executable, *args, env=env)


def _dependencies() -> bool:
    import tomllib

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    passed = True
    for pin in project["dependencies"] + project["optional-dependencies"]["dev"]:
        package, expected = pin.split("==")
        try:
            installed = metadata.version(package)
        except metadata.PackageNotFoundError:
            installed = "missing"
        if installed != expected:
            print(f"FAIL {pin} (found {installed})")
            passed = False
        else:
            print(f"PASS {pin}")
    return passed


def _doctor() -> bool:
    return all(
        [
            _run("git", "rev-parse", "--show-toplevel"),
            _dependencies(),
            _run(sys.executable, "-m", "pip", "check"),
            _qt_check(
                "-c",
                "from design_requirement_checker.__main__ import main; "
                "from PySide6.QtWidgets import QApplication; "
                "app = QApplication([]); print(app.platformName())",
            ),
        ]
    )


def _quality(base: str) -> bool:
    # Evaluate every gate even when an earlier command fails.
    results = [
        _run(sys.executable, "-m", "ruff", "check", "."),
        _run(sys.executable, "-m", "ruff", "format", "--check", "."),
        _run(sys.executable, "-m", "mypy", "src"),
        _run(sys.executable, "-m", "pip", "check"),
        _run("git", "diff", "--check"),
        _run("git", "diff", "--cached", "--check"),
    ]
    if not _run("git", "merge-base", "--", base, "HEAD"):
        print(f"NOT RUN {base}...HEAD whitespace check. Supply a local --base REF sharing history.")
        return False
    results.append(_run("git", "diff", "--check", f"{base}...HEAD", "--"))
    return all(results)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor", help="check Python, Git, dependencies, pip and offscreen Qt")
    commands.add_parser("docs", help="run documentation and study pack checks")
    commands.add_parser(
        "test",
        help="run pytest, optionally with selectors and flags",
        usage="%(prog)s [pytest arguments ...]",
        epilog="Example: test tests/test_ui.py -k filter",
        allow_abbrev=False,
    )
    for name, help_text in (
        ("quality", "run Ruff, mypy, pip and Git whitespace checks"),
        ("all", "run the full pytest suite and all quality checks"),
    ):
        child = commands.add_parser(name, help=help_text)
        child.add_argument(
            "--base", default="origin/main", help="local Git ref for the diff (default origin/main)"
        )
    args, extra = parser.parse_known_args(argv)
    if extra and args.command != "test":
        parser.error(f"unrecognized arguments: {' '.join(extra)}")
    if args.command in {"all", "quality"} and (not args.base or args.base.startswith("-")):
        parser.error("--base requires a nonempty Git ref that does not start with '-'")

    print(f"Python {sys.version.split()[0]} at {sys.executable}")
    if sys.version_info[:2] != (3, 13):
        print("FAIL Use Python 3.13 with the project development dependencies.")
        return 1
    if args.command == "doctor":
        return int(not _doctor())
    if args.command == "docs":
        passed = _qt_check("-m", "pytest", "-q", "tests/test_docs.py", "tests/test_study_pack.py")
        return int(not passed)
    if args.command == "test":
        if extra[:1] == ["--"]:
            extra = extra[1:]
        return int(not _qt_check("-m", "pytest", "-q", *extra))

    tests_ok = args.command != "all" or _qt_check("-m", "pytest", "-q")
    quality_ok = _quality(args.base)
    return int(not (tests_ok and quality_ok))


if __name__ == "__main__":
    raise SystemExit(main())
