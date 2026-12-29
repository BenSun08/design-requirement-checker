"""Verify local check selection and exit status without invoking nested test runners."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import verify

PYTEST = (sys.executable, "-m", "pytest", "-q")


@pytest.fixture
def runner(monkeypatch):
    calls = []
    failures = {}

    def run(command, *, cwd, env, check):
        assert cwd == Path(__file__).resolve().parents[1]
        assert check is False
        if command[0] == "git":
            assert env["GIT_NO_LAZY_FETCH"] == "1"
        if command[:4] == PYTEST or command[1] == "-c":
            assert env["QT_QPA_PLATFORM"] == "offscreen"
            assert Path(env["HOME"]).is_dir()
            profile_keys = ("APPDATA", "LOCALAPPDATA", "USERPROFILE")
            for key in (*profile_keys, "XDG_DATA_HOME", "XDG_CONFIG_HOME"):
                assert Path(env[key]).is_relative_to(env["HOME"])
        calls.append(command)
        return subprocess.CompletedProcess(command, failures.get(command, 0))

    monkeypatch.setattr(verify.subprocess, "run", run)
    return calls, failures


def test_docs_use_only_documentation_suites(runner):
    calls, _ = runner
    assert verify.main(["docs"]) == 0
    assert calls == [(*PYTEST, "tests/test_docs.py", "tests/test_study_pack.py")]


@pytest.mark.parametrize("separator", [[], ["--"]])
def test_focused_test_forwards_selectors_and_preserves_parent_environment(
    runner, monkeypatch, separator
):
    calls, _ = runner
    monkeypatch.setenv("QT_QPA_PLATFORM", "native")
    args = ["-k", "selection or focus", "tests/test_ui.py", "--maxfail=2"]
    assert verify.main(["test", *separator, *args]) == 0
    assert calls == [(*PYTEST, *args)]
    assert os.environ["QT_QPA_PLATFORM"] == "native"


def test_all_reports_independent_failures_and_checks_every_diff(runner, capsys):
    calls, failures = runner
    failures[PYTEST] = 1
    failures[("git", "diff", "--cached", "--check")] = 2
    assert verify.main(["all", "--base", "topic/base"]) == 1
    assert calls == [
        PYTEST,
        (sys.executable, "-m", "ruff", "check", "."),
        (sys.executable, "-m", "ruff", "format", "--check", "."),
        (sys.executable, "-m", "mypy", "src"),
        (sys.executable, "-m", "pip", "check"),
        ("git", "diff", "--check"),
        ("git", "diff", "--cached", "--check"),
        ("git", "merge-base", "--", "topic/base", "HEAD"),
        ("git", "diff", "--check", "topic/base...HEAD", "--"),
    ]
    output = capsys.readouterr().out
    assert "FAIL (exit 1)" in output and "FAIL (exit 2)" in output
    assert "PASS git diff --check topic/base...HEAD" in output


def test_missing_base_does_not_fetch_or_mask_the_gap(runner, capsys):
    calls, failures = runner
    failures[("git", "merge-base", "--", "origin/main", "HEAD")] = 128
    assert verify.main(["quality"]) == 1
    assert PYTEST not in calls
    assert ("git", "diff", "--check") in calls
    assert ("git", "diff", "--cached", "--check") in calls
    assert not any("fetch" in call or "origin/main...HEAD" in call for call in calls)
    assert "NOT RUN origin/main...HEAD" in capsys.readouterr().out


def test_quality_checks_branch_even_without_local_edits(runner):
    calls, failures = runner
    assert verify.main(["quality"]) == 0
    assert calls[-1] == ("git", "diff", "--check", "origin/main...HEAD", "--")
    failures[calls[-1]] = 2
    assert verify.main(["quality"]) == 1


def test_doctor_reports_missing_dependency_and_still_probes_qt(runner, monkeypatch, capsys):
    calls, _ = runner
    version = verify.metadata.version

    def missing(package):
        if package == "ruff":
            raise verify.metadata.PackageNotFoundError(package)
        return version(package)

    monkeypatch.setattr(verify.metadata, "version", missing)
    assert verify.main(["doctor"]) == 1
    assert "FAIL ruff==" in capsys.readouterr().out
    assert ("git", "rev-parse", "--show-toplevel") in calls
    assert (sys.executable, "-m", "pip", "check") in calls
    assert calls[-1][0:2] == (sys.executable, "-c")
    assert not any(call[0] == "gh" for call in calls)


def test_wrong_interpreter_is_actionable(runner, monkeypatch, capsys):
    calls, _ = runner
    monkeypatch.setattr(verify.sys, "version_info", (3, 12))
    assert verify.main(["doctor"]) == 1
    assert not calls
    assert "Use Python 3.13" in capsys.readouterr().out


def test_unavailable_executable_is_reported(monkeypatch, capsys):
    def unavailable(*args, **kwargs):
        raise FileNotFoundError("git unavailable")

    monkeypatch.setattr(verify.subprocess, "run", unavailable)
    assert not verify._run("git", "diff", "--check")
    assert "FAIL git diff --check" in capsys.readouterr().out


@pytest.mark.parametrize("args", [["all", "--base=--output=out"], ["docs", "--unknown"]])
def test_invalid_options_launch_nothing(runner, args):
    calls, _ = runner
    with pytest.raises(SystemExit) as exc:
        verify.main(args)
    assert exc.value.code == 2
    assert not calls
