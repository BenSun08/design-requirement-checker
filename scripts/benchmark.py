"""Run one synthetic benchmark suite against HEAD and optionally an earlier source tree."""

from __future__ import annotations

import argparse
import io
import json
import math
import os
import platform
import statistics
import subprocess
import sys
import tarfile
from dataclasses import asdict
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.benchmark_cases import CASES, run_case  # noqa: E402

CHECKS = ("fixture_sha256", "output_sha256", "evidence_count", "ui")
GROUPS = {
    "parse": ("parse",),
    "verify": ("verify",),
    "results": ("filter", "search"),
    "toggle": ("toggle",),
    "occurrence": ("occurrence",),
}


def _git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def _snapshot(sha: str, destination: Path) -> Path:
    # Use only committed production files. Keep one runner, fixture generator and
    # interpreter for both sides, including when the base predates this script.
    archive = subprocess.check_output(["git", "archive", sha, "src"], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(archive)) as files:
        files.extractall(destination, filter="data")
    return destination / "src"


def _worker(src: Path, name: str, iterations: int) -> dict:
    env = dict(
        os.environ,
        PYTHONHASHSEED="0",
        PYTHONPATH=os.pathsep.join((str(src), str(ROOT / "tests"))),
        QT_QPA_PLATFORM=os.environ.get("QT_QPA_PLATFORM", "offscreen"),
    )
    command = [
        sys.executable,
        "-X",
        "utf8",
        str(Path(__file__).resolve()),
        "--worker",
        str(src),
        name,
        str(iterations),
    ]
    return json.loads(subprocess.check_output(command, cwd=ROOT, env=env))


def _require_match(reference: dict, measured: dict) -> None:
    for key in CHECKS:
        if reference[key] != measured[key]:
            raise ValueError(f"Incomparable samples: {key} changed")


def summarize(samples: list[float]) -> dict:
    return {
        "median_ms": statistics.median(samples),
        "p95_ms": sorted(samples)[math.ceil(0.95 * len(samples)) - 1],
    }


def _measure(src: Path, name: str, iterations: int) -> dict:
    result = _worker(src, name, iterations)
    # Separate fresh process. Include both directions of toggling and searching.
    memory = _worker(src, name, 2)
    _require_match(result, memory)
    result["peak_bytes"] = memory["peak_bytes"]
    result.update(summarize(result["samples_ms"]))
    return result


def _environment() -> dict:
    cpu = platform.processor()
    if sys.platform == "linux":
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[-1].strip()
                break
    return {
        "os": platform.platform(),
        "arch": platform.machine(),
        "cpu": cpu,
        "logical_cpus": os.cpu_count(),
        "python": sys.version,
        "packages": {name: version(name) for name in ("PySide6", "python-docx", "lxml")},
    }


def _compare(baseline: dict, candidate: dict) -> dict:
    _require_match(baseline, candidate)
    return {
        key: 100 * (candidate[key] / baseline[key] - 1)
        for key in ("median_ms", "p95_ms", "peak_bytes")
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", help="trusted local Git revision to compare against HEAD")
    parser.add_argument("--iterations", type=int, default=20, help="below 20 is a smoke check")
    parser.add_argument("--output", type=Path, required=True, help="new directory for JSON reports")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--cases", choices=sorted(CASES), nargs="+")
    selection.add_argument("--group", choices=sorted(GROUPS))
    args = parser.parse_args()
    if args.iterations < 1:
        parser.error("--iterations must be positive")
    if args.output.exists():
        parser.error("choose a new --output directory")
    if _git("status", "--porcelain", "--", "src"):
        parser.error("commit or isolate production changes before measuring HEAD")
    head = _git("rev-parse", "HEAD")
    revisions = {}
    if args.base:
        revisions["base"] = _git(
            "rev-parse", "--verify", "--end-of-options", args.base + "^{commit}"
        )
    revisions["head"] = head
    names = args.cases or [
        name
        for name, case in CASES.items()
        if not args.group or case.operation in GROUPS[args.group]
    ]
    environment = _environment()
    environment.update(
        {
            "revisions": revisions,
            "command": ["python", "scripts/benchmark.py", *sys.argv[1:]],
            "iterations": args.iterations,
            "warmups": 1,
            "smoke_only": args.iterations < 20,
            "runner_sha256": {
                file: sha256((ROOT / file).read_bytes()).hexdigest()
                for file in (
                    "scripts/benchmark.py",
                    "scripts/benchmark_cases.py",
                    "tests/s6_probe.py",
                )
            },
            "exclusions": [
                "file I/O",
                "input construction",
                "UI setup",
                "physical display latency",
            ],
        }
    )
    args.output.mkdir(parents=True)
    (args.output / "environment.json").write_text(
        json.dumps(environment, indent=2) + "\n", encoding="utf-8"
    )
    with TemporaryDirectory() as tmp:
        sources = {key: _snapshot(sha, Path(tmp) / key) for key, sha in revisions.items()}
        for name in names:
            report = {"case": asdict(CASES[name])}
            for key, source in sources.items():
                result = report[key] = _measure(source, name, args.iterations)
                count = result["evidence_count"]
                evidence = f" evidence={count}" if count is not None else ""
                print(
                    f"{name} {key} {revisions[key][:8]} median={result['median_ms']:.2f} ms "
                    f"p95={result['p95_ms']:.2f} ms peak={result['peak_bytes'] / 2**20:.2f} MiB"
                    f"{evidence}",
                    flush=True,
                )
            if "base" in report:
                report["change_percent"] = _compare(report["base"], report["head"])
            (args.output / f"{name}.json").write_text(
                json.dumps(report, indent=2) + "\n", encoding="utf-8"
            )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        from design_requirement_checker import domain

        if not Path(domain.__file__).resolve().is_relative_to(Path(sys.argv[2]).resolve()):
            raise RuntimeError("Production import did not come from the requested snapshot")
        print(json.dumps(run_case(CASES[sys.argv[3]], int(sys.argv[4]))))
    else:
        main()
