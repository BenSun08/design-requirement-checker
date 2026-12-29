"""Contract tests for the optional benchmark. No CI latency thresholds."""

import json
from dataclasses import replace
from hashlib import sha256
from threading import Event

import pytest

from design_requirement_checker import application, docx_adapter
from design_requirement_checker.domain import CheckStatus, ComparisonState, MatchType
from scripts import benchmark, benchmark_cases
from scripts.benchmark_cases import Case, check_results, measure, scale_fixture, serialize_docx


def test_fixture_and_production_verification_have_independent_ground_truth():
    case = Case("verify", 6, 2, aliases=2)
    document, items = scale_fixture(case)
    assert [i.code for i in items] == ["DC-001", "DC-002"]
    assert items[0].category == "电气控制"
    assert items[0].name == "延时功能000控制"
    assert items[0].expected_description == "功能0增加延时2s功能"
    assert [a.text for a in items[1].aliases] == ["设置第1项延迟0秒", "设置第1项延迟1秒"]
    outcome = application.verify_document(document, items, Event().is_set)
    assert outcome.state is application.VerificationState.COMPLETED
    assert len(outcome.results) == 2
    for i, result in enumerate(outcome.results):
        assert result.status is CheckStatus.CONFIGURED
        assert result.comparison_state is ComparisonState.DIFFERENT
        assert [e.block_id for e in result.evidence] == [f"body:p{i + 2}", f"body:p{i + 3}"]
        assert [e.requirement_text for e in result.evidence] == [f"功能{i}增加延时3s功能"] * 2
    with pytest.raises(ValueError, match="evidence"):
        check_results(replace(case, hits=3), outcome)
    with pytest.raises(ValueError, match="count"):
        check_results(replace(case, items=1), outcome)


def test_shared_gn_descriptions_retain_all_candidates_and_link_only_the_matching_table():
    case = Case("verify", 12, 2, hits=5, shared_gn=True)
    document, items = scale_fixture(case)
    assert [item.expected_description for item in items] == ["收到有效信号后延时2s允许输出"] * 2
    outcome = application.verify_document(document, items, Event().is_set)
    check_results(case, outcome)
    for index, result in enumerate(outcome.results):
        assert result.status is CheckStatus.CONFIGURED
        assert result.comparison_state is ComparisonState.SAME
        candidates = [e for e in result.evidence if e.match_type is MatchType.EXPECTED_DESCRIPTION]
        assert [e.location.cell.table_index for e in candidates] == [0, 1]
        assert all(e.comparison_blocker == "unassociated-expected-description" for e in candidates)
        (linked,) = (e for e in result.evidence if e.match_type is MatchType.TABLE_DESCRIPTION)
        assert linked.evidence_id == result.primary_evidence_id
        assert linked.location.cell.table_index == index
        assert linked.raw_text == "收到有效信号后延时2s允许输出"
        assert [
            e.matched_term
            for e in result.evidence
            if e.comparison_blocker == "function-table-locator"
        ] == [f"延时功能{index:03}控制", f"功能{index}增加延时"]
    assert benchmark_cases.run_case(case, 1)["evidence_count"] == 10
    with pytest.raises(ValueError, match="heading and four cells"):
        scale_fixture(replace(case, blocks=9))


@pytest.mark.parametrize("runs", [1, 5])
def test_frozen_docx_bytes_and_text_survive_the_production_adapter(runs):
    document, _ = scale_fixture(Case("parse", 6, 2))
    file = serialize_docx(document, runs)
    original = file.read_bytes()
    assert original == serialize_docx(document, runs).read_bytes()
    parsed = docx_adapter.read_document(file)
    assert original == file.read_bytes()
    assert parsed.content_fingerprint == sha256(original).hexdigest()
    assert [b.text for b in parsed.blocks] == [b.text for b in document.blocks]
    assert all(len(b.runs) == runs for b in parsed.blocks)
    assert all(r.effective_strike is False for b in parsed.blocks for r in b.runs)


def test_warmup_validated_but_excluded_and_p95_uses_nearest_rank(monkeypatch):
    ticks = iter([0, 100, 200, 204, 300, 305])
    monkeypatch.setattr(benchmark_cases, "perf_counter_ns", lambda: next(ticks) * 10**6)
    seen = []
    samples, last = measure(2, lambda i: i * 3, lambda i, result: seen.append((i, result)))
    assert seen == [(0, 0), (1, 3), (2, 6)]
    assert samples == [4, 5]
    assert last == 6
    assert benchmark.summarize(list(range(20, 0, -1))) == {"median_ms": 10.5, "p95_ms": 19}


@pytest.mark.parametrize("field", ["fixture_sha256", "output_sha256", "evidence_count", "ui"])
def test_incomparable_results_are_rejected(field):
    result = {
        "fixture_sha256": "same",
        "output_sha256": "same",
        "evidence_count": 2,
        "ui": {"scale": 1},
    }
    with pytest.raises(ValueError, match=field):
        benchmark._compare(result, {**result, field: "changed"})


def test_benchmark_uses_fresh_workers_and_separate_memory_samples(monkeypatch, tmp_path):
    calls = []

    def worker(source, case, iterations):
        calls.append((source, case, iterations))
        return {
            "fixture_sha256": "source",
            "output_sha256": "result",
            "evidence_count": 2,
            "ui": None,
            "peak_bytes": 1000 if iterations == 2 else 3000,
            "samples_ms": [1.0] * iterations,
        }

    destination = tmp_path / "run"
    monkeypatch.setattr(benchmark, "_worker", worker)
    monkeypatch.setattr(benchmark, "_git", lambda *args: "" if args[0] == "status" else "abc")
    monkeypatch.setattr(benchmark, "_snapshot", lambda sha, path: path)
    monkeypatch.setattr(
        "sys.argv",
        ["benchmark", "--base", "abc", "--output", str(destination), "--cases", "verify-800"],
    )
    benchmark.main()
    assert [(path.name, iterations) for path, _, iterations in calls] == [
        ("base", 20),
        ("base", 2),
        ("head", 20),
        ("head", 2),
    ]
    env = json.loads((destination / "environment.json").read_text(encoding="utf-8"))
    assert env["revisions"] == {"base": "abc", "head": "abc"}
    assert env["smoke_only"] is False
    report = json.loads((destination / "verify-800.json").read_text(encoding="utf-8"))
    assert report["head"]["peak_bytes"] == 1000
    assert report["head"]["evidence_count"] == report["base"]["evidence_count"] == 2
    assert report["base"]["samples_ms"] == [1.0] * 20
    assert report["change_percent"] == {"median_ms": 0, "p95_ms": 0, "peak_bytes": 0}
    with pytest.raises(SystemExit) as error:
        benchmark.main()
    assert error.value.code == 2


def test_operating_system_reports_a_positive_process_peak():
    assert benchmark_cases.peak_bytes() > 0


@pytest.mark.parametrize("operation", ["filter", "search", "toggle", "occurrence"])
def test_ui_smoke_checks_real_state_without_a_time_limit(qapp, operation):
    # Preserve application-wide styling for the rest of pytest.
    font, palette, stylesheet = qapp.font(), qapp.palette(), qapp.styleSheet()
    try:
        result = benchmark_cases.run_case(Case(operation, 24, 12, hits=3), 2)
        assert len(result["samples_ms"]) == 2
        assert result["ui"]["window"] == [1440, 900]
        assert result["ui"]["backend"] == "offscreen"
    finally:
        qapp.setStyleSheet(stylesheet)
        qapp.setPalette(palette)
        qapp.setFont(font)


def test_windows_comparison_is_manual_read_only_and_uses_same_runner():
    workflow = benchmark.ROOT / ".github/workflows/benchmark-windows.yml"
    text = workflow.read_text(encoding="utf-8")
    assert "workflow_dispatch:" in text
    assert "push:" not in text and "pull_request:" not in text
    assert "contents: read" in text
    assert "persist-credentials: false" in text
    assert 'git merge-base --is-ancestor "$BASE_SHA" HEAD' in text
    assert 'python scripts/benchmark.py --base "$env:BASE_SHA"' in text
    assert "- layout\n" in text
    assert text.count("if: inputs.group != 'layout'") == 2
    assert text.count("if: inputs.group == 'layout'") == 3
    assert text.count("QT_QPA_PLATFORM: windows") == 2
    for scale, folder in (("1", "100"), ("1.25", "125")):
        assert (
            f'QT_SCALE_FACTOR: "{scale}"\n'
            f"        run: python scripts/review_layout.py --output screenshots/{folder}"
        ) in text
    assert "path: screenshots/*/*.png" in text
    for name in benchmark.GROUPS:
        assert f"- {name}\n" in text
