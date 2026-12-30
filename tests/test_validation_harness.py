"""Task 6 T6.2 — evaluator harness tests.

The corpus here is SYNTHETIC and exists only to prove the harness behaves
correctly. Synthetic fixtures are NOT historical validation evidence and must
never be presented as measured Task 6 results (see docs/validation/historical-validation.md,
ground-truth separation rule).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
from docx import Document

from design_requirement_checker.baseline_store import save_baseline
from design_requirement_checker.domain import CheckItem
from validation.harness import run_validation

# ---------------------------------------------------------------------------
# Synthetic corpus construction helpers
# ---------------------------------------------------------------------------


def _build_docx(path: Path) -> None:
    """One active 3s paragraph (DIFFERENT vs expected 2s), one fully struck
    paragraph, and no mention of the third function."""
    doc = Document()
    doc.add_paragraph("A功能增加延时3s")
    struck = doc.add_paragraph("B功能增加延时2s")
    for run in struck.runs:
        run.font.strike = True
    doc.save(path)


def _items() -> tuple[CheckItem, ...]:
    return (
        CheckItem(
            item_id="item-a",
            code="DR-A",
            name="A功能",
            detection_phrase="A功能增加延时",
            expected_description="A功能增加延时2s",
        ),
        CheckItem(
            item_id="item-b",
            code="DR-B",
            name="B功能",
            detection_phrase="B功能增加延时",
        ),
        CheckItem(
            item_id="item-c",
            code="DR-C",
            name="C功能",
            detection_phrase="C功能增加延时",
        ),
    )


def _labels_doc() -> dict[str, object]:
    return {
        "schemaVersion": 1,
        "documentId": "hist-001",
        "documentFile": "corpus/hist-001.docx",
        "labelledBy": "synthetic-test-fixture",
        "sanitizationState": "synthetic",
        "notes": "synthetic evaluator self-test corpus, not historical evidence",
        "labels": [
            {
                "itemId": "item-a",
                "expectedResolution": "RESOLVED",
                "expectedStatus": "CONFIGURED",
                "expectedComparison": "DIFFERENT",
                "expectedStrike": "NONE",
                "includeInMetrics": True,
            },
            {
                "itemId": "item-b",
                "expectedResolution": "RESOLVED",
                "expectedStatus": "STRUCK_OUT",
                "expectedStrike": "FULL",
                "includeInMetrics": True,
            },
            {
                "itemId": "item-c",
                "expectedResolution": "RESOLVED",
                "expectedStatus": "MISSING",
                "includeInMetrics": True,
            },
        ],
    }


@pytest.fixture()
def corpus(tmp_path: Path) -> Path:
    """Lay out a valid synthetic corpus; return the manifest path."""
    corpus_dir = tmp_path / "corpus"
    corpus_dir.mkdir()
    labels_dir = tmp_path / "labels"
    labels_dir.mkdir()
    docx = corpus_dir / "hist-001.docx"
    _build_docx(docx)
    labels = _labels_doc()
    labels["documentSha256"] = hashlib.sha256(docx.read_bytes()).hexdigest()
    save_baseline(corpus_dir / "baseline.json", _items(), "baseline-synthetic")
    (labels_dir / "hist-001.json").write_text(
        json.dumps(labels, ensure_ascii=False), encoding="utf-8"
    )
    manifest = {
        "schemaVersion": 1,
        "baselineFile": "corpus/baseline.json",
        "documents": [
            {
                "documentId": "hist-001",
                "documentFile": "corpus/hist-001.docx",
                "labelsFile": "labels/hist-001.json",
            }
        ],
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return manifest_path


# ---------------------------------------------------------------------------
# Harness
# ---------------------------------------------------------------------------


def test_harness_produces_expected_case_records(corpus: Path) -> None:
    results = run_validation(corpus)
    cases = {c["itemId"]: c for c in results["cases"]}
    assert set(cases) == {"item-a", "item-b", "item-c"}

    case_a = cases["item-a"]
    assert case_a["observed"]["resolution"] == "RESOLVED"
    assert case_a["observed"]["status"] == "CONFIGURED"
    assert case_a["observed"]["comparison"] == "DIFFERENT"
    assert case_a["correct"] == {
        "resolution": True,
        "status": True,
        "comparison": True,
        "strike": True,
        "coverage": True,
    }

    case_b = cases["item-b"]
    assert case_b["observed"]["status"] == "STRUCK_OUT"
    assert case_b["observed"]["strike"] == "FULL"
    assert case_b["correct"]["status"] is True

    case_c = cases["item-c"]
    assert case_c["observed"]["status"] == "MISSING"
    assert case_c["correct"]["status"] is True


def test_harness_records_discrepancy(corpus: Path) -> None:
    """A wrong label must be detected as incorrect, not silently accepted."""
    labels_path = corpus.parent / "labels" / "hist-001.json"
    data = json.loads(labels_path.read_text(encoding="utf-8"))
    for label in data["labels"]:
        if label["itemId"] == "item-c":
            label["expectedStatus"] = "CONFIGURED"  # deliberately wrong
    labels_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    results = run_validation(corpus)
    case_c = next(c for c in results["cases"] if c["itemId"] == "item-c")
    assert case_c["observed"]["status"] == "MISSING"
    assert case_c["correct"]["status"] is False
    assert case_c["discrepancyCategory"] == ""


def test_harness_reproducibility_metadata(corpus: Path) -> None:
    metadata = run_validation(corpus)["metadata"]
    assert metadata["ruleRevision"] == "function-summary-only-v16"
    assert metadata["validationSchemaVersion"] == 1
    assert metadata["documentCount"] == 1
    assert metadata["labelledCaseCount"] == 3
    assert metadata["excludedCaseCount"] == 0
    assert metadata["gitCommit"]
    assert metadata["pythonVersion"]
    assert metadata["platform"]
    # Timestamp is recorded but never part of pass/fail behavior.
    assert metadata["timestampUtc"]


def test_harness_fails_loudly_on_import_error(corpus: Path) -> None:
    (corpus.parent / "corpus" / "hist-001.docx").write_bytes(b"not a docx")
    with pytest.raises(RuntimeError, match="import failed"):
        run_validation(corpus)


def test_harness_fails_on_label_item_not_in_baseline(corpus: Path) -> None:
    labels_path = corpus.parent / "labels" / "hist-001.json"
    data = json.loads(labels_path.read_text(encoding="utf-8"))
    data["labels"].append(
        {
            "itemId": "item-ghost",
            "expectedResolution": "RESOLVED",
            "expectedStatus": "MISSING",
        }
    )
    labels_path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(RuntimeError, match="missing from"):
        run_validation(corpus)


def test_harness_output_is_json_serializable(corpus: Path) -> None:
    results = run_validation(corpus)
    text = json.dumps(results, ensure_ascii=False)
    assert "hist-001" in text


def test_harness_records_document_sanitization_state(corpus: Path) -> None:
    results = run_validation(corpus)
    assert results["documents"][0]["sanitizationState"] == "synthetic"


# ---------------------------------------------------------------------------
# Generic report rendering (T6.4 infrastructure)
# ---------------------------------------------------------------------------


def test_renderer_refuses_purely_synthetic_run(corpus: Path) -> None:
    from validation.metrics import compute_metrics
    from validation.report import render_report

    results = run_validation(corpus)
    with pytest.raises(ValueError, match="not historical evidence"):
        render_report(results, compute_metrics(results))


def test_renderer_rejects_missing_provenance() -> None:
    """A run with no documents (or no provenance) has no historical evidence."""
    from validation.metrics import compute_metrics
    from validation.report import is_historical_run, render_report

    assert not is_historical_run({"cases": [], "documents": []})
    assert not is_historical_run({"documents": [{"documentId": "x", "coverage": "COMPLETE"}]})
    with pytest.raises(ValueError, match="not historical evidence"):
        render_report(
            {"cases": [], "documents": []},
            compute_metrics({"cases": [], "documents": []}),
        )


def test_renderer_emits_measured_table_for_sanitized_run() -> None:
    from validation.metrics import compute_metrics
    from validation.report import render_report

    results = {
        "metadata": {
            "documentCount": 1,
            "ruleRevision": "task3-v1",
            "validationSchemaVersion": 1,
            "gitCommit": "abc123",
            "timestampUtc": "2026-09-23T00:00:00+00:00",
        },
        "baselineId": "baseline-1",
        "documents": [
            {
                "documentId": "hist-001",
                "coverage": "LIMITED",
                "coverageWarnings": ["tracked-revisions"],
                "sanitizationState": "sanitized",
            }
        ],
        "cases": [
            {
                "documentId": "hist-001",
                "itemId": "item-a",
                "includeInMetrics": True,
                "exclusionReason": "",
                "expected": {
                    "resolution": "RESOLVED",
                    "status": "CONFIGURED",
                    "comparison": None,
                    "strike": None,
                    "coverage": None,
                },
                "observed": {
                    "resolution": "RESOLVED",
                    "status": "MISSING",
                    "comparison": "NOT_COMPARED",
                    "strike": "NONE",
                    "coverage": "LIMITED",
                    "reviewReasons": [],
                    "comparisonReason": "",
                },
                "correct": {
                    "resolution": True,
                    "status": False,
                    "comparison": True,
                    "strike": True,
                },
                "discrepancyCategory": "",
                "notes": "",
            }
        ],
    }
    report = render_report(results, compute_metrics(results))
    assert "hist-001 / item-a" in report
    assert "RESOLVED/CONFIGURED" in report
    assert "RESOLVED/MISSING" in report
    assert "UNCLASSIFIED" in report
    assert "NOT MEASURED" in report
    assert "task3-v1" in report
    # Every metric row shows a denominator.
    assert "0/1 = 0.0%" in report


@pytest.mark.parametrize("input_name", ["manifest", "label", "docx", "baseline", "backup"])
@pytest.mark.parametrize("alias", ["direct", "hard-link", "symlink"])
def test_review_cli_refuses_to_overwrite_inputs(corpus, input_name, alias):
    from scripts.run_historical_validation import main

    directory = corpus.parent
    baseline = directory / "corpus" / "baseline.json"
    backup = baseline.with_suffix(".json.bak")
    baseline_path = baseline
    if input_name == "backup":
        baseline.replace(backup)
        baseline.write_bytes(b"{damaged")
        baseline_path = backup
    inputs = {
        "manifest": corpus,
        "label": directory / "labels" / "hist-001.json",
        "docx": directory / "corpus" / "hist-001.docx",
        "baseline": baseline,
        "backup": baseline_path,
    }
    selected = inputs[input_name]
    if alias == "hard-link":
        output = directory / "hardlink.json"
        output.hardlink_to(selected)
    elif alias == "symlink":
        output = directory / "symlink.json"
        try:
            output.symlink_to(selected)
        except OSError as exc:
            pytest.skip(f"symlink unavailable: {exc}")
    else:
        output = selected.parent / ".." / selected.parent.name / selected.name

    before = {path: path.read_bytes() for path in inputs.values()}
    assert main([str(corpus), "--out", str(output)]) == 1
    assert {path: path.read_bytes() for path in inputs.values()} == before


@pytest.mark.parametrize("missing_primary", [False, True], ids=["unused-backup", "missing-primary"])
def test_cli_preserves_both_baseline_paths(corpus, missing_primary):
    primary = corpus.parent / "corpus" / "baseline.json"
    backup = primary.with_suffix(".json.bak")
    backup.write_bytes(primary.read_bytes() + b"\n")
    output = backup
    if missing_primary:
        # Test against the behavior of the volume containing the fixture.
        case_alias = primary.with_name("BASELINE.JSON")
        if not case_alias.is_file():
            pytest.skip("requires a case-insensitive filesystem")
        primary.unlink()
        output = case_alias
    original_primary = None if missing_primary else primary.read_bytes()
    original_backup = backup.read_bytes()
    script = Path(__file__).resolve().parents[1] / "scripts" / "run_historical_validation.py"

    result = subprocess.run(
        [sys.executable, str(script), str(corpus), "--out", str(output)],
        capture_output=True,
        text=True,
        check=False,
    )

    saved_primary = primary.read_bytes() if primary.exists() else None
    assert (result.returncode, saved_primary, backup.read_bytes()) == (
        1,
        original_primary,
        original_backup,
    ), result.stderr
    assert "report output collides with an input" in result.stderr


def test_review_cli_atomic_write_failure_retains_existing_report(corpus, monkeypatch):
    import os

    from scripts.run_historical_validation import main

    output = corpus.parent / "report.json"
    previous = b'{"earlier":"report"}\n'
    output.write_bytes(previous)
    input_bytes = corpus.read_bytes()
    replace = os.replace

    def fail_report(src, dst):
        if Path(dst) == output:
            raise OSError("injected report installation failure")
        return replace(src, dst)

    monkeypatch.setattr(os, "replace", fail_report)
    assert main([str(corpus), "--out", str(output)]) == 1
    assert output.read_bytes() == previous
    assert corpus.read_bytes() == input_bytes
    assert set(corpus.parent.glob("*.json")) == {corpus, output}


@pytest.mark.parametrize("alias", ["ba\u0301seline.json", "BA\u0301SELINE.JSON"])
def test_cli_protects_missing_unicode_baseline(corpus, alias):
    directory = corpus.parent / "corpus"
    primary = directory / "báseline.json"
    (directory / "baseline.json").rename(primary)
    output = directory / alias
    try:
        aliases_primary = output.samefile(primary)
    except FileNotFoundError:
        aliases_primary = False
    if not aliases_primary:
        pytest.skip("volume distinguishes these Unicode filenames")
    manifest = json.loads(corpus.read_bytes())
    manifest["baselineFile"] = "corpus/báseline.json"
    corpus.write_text(json.dumps(manifest), encoding="utf-8")
    baseline_bytes = primary.read_bytes()
    backup = primary.with_suffix(".json.bak")
    primary.rename(backup)
    script = Path(__file__).resolve().parents[1] / "scripts" / "run_historical_validation.py"
    command = [sys.executable, str(script), str(corpus), "--out"]
    result = subprocess.run(
        [*command, str(output)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1, result.stdout
    assert "report output collides with an input" in result.stderr
    normal_report = directory / "report.json"
    subprocess.run([*command, str(normal_report)], check=True)
    source = json.loads(normal_report.read_bytes())["metadata"]["baselineSource"]
    assert source["role"] == "backup"
    assert source["sha256"] == hashlib.sha256(baseline_bytes).hexdigest()
    assert not primary.exists()
    assert backup.read_bytes() == baseline_bytes


def test_backup_report_path_uses_slashes_under_windows_semantics(corpus, monkeypatch):
    import ntpath
    from unittest.mock import Mock

    from validation import harness

    primary = corpus.parent / "corpus" / "baseline.json"
    backup = primary.with_suffix(".json.bak")
    primary.rename(backup)
    assert ntpath.relpath(backup, corpus.parent) == r"corpus\baseline.json.bak"
    monkeypatch.setattr(harness, "os", Mock(wraps=harness.os, path=ntpath, sep=ntpath.sep))
    source = run_validation(corpus)["metadata"]["baselineSource"]
    assert source["role"] == "backup"
    assert source["sha256"] == hashlib.sha256(backup.read_bytes()).hexdigest()
    assert source["path"] == "corpus/baseline.json.bak"


def test_review_same_id_label_for_other_docx_rejected(corpus):
    labels_path = corpus.parent / "labels" / "hist-001.json"
    data = json.loads(labels_path.read_text(encoding="utf-8"))
    other = Document()
    other.add_paragraph("unrelated")
    other.save(corpus.parent / "corpus" / "other.docx")
    data["documentFile"] = "corpus/other.docx"
    labels_path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="documentFile"):
        run_validation(corpus)


@pytest.mark.parametrize(
    ("override_repository", "installed"), [(False, False), (True, False), (True, True)]
)
def test_review_metadata_uses_loaded_repo_and_actual_input_bytes(
    corpus, tmp_path, override_repository, installed
):
    import os

    from design_requirement_checker import application

    checker_dir = Path(application.__file__).resolve().parent
    checker_head = subprocess.check_output(
        ["git", "-C", str(checker_dir), "rev-parse", "HEAD"], text=True
    ).strip()
    elsewhere = tmp_path / "unrelated"
    elsewhere.mkdir()
    subprocess.run(["git", "init", "-q", elsewhere], check=True)
    (elsewhere / "application.py").write_text("# unrelated module\n", encoding="utf-8")
    subprocess.run(["git", "-C", elsewhere, "add", "application.py"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            elsewhere,
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            "unrelated",
        ],
        check=True,
    )
    if installed:
        import shutil

        # An installed module can sit under another tracked checkout.
        package = elsewhere / "site-packages" / checker_dir.name
        shutil.copytree(checker_dir, package, ignore=shutil.ignore_patterns("__pycache__"))
    else:
        package = checker_dir
    env = dict(os.environ, PYTHONPATH=str(package.parent))
    if override_repository:
        env.update(GIT_DIR=str(elsewhere / ".git"), GIT_WORK_TREE=str(elsewhere))
    baseline = corpus.parent / "corpus" / "baseline.json"
    backup = baseline.with_suffix(".json.bak")
    baseline.rename(backup)
    baseline.write_bytes(b"{damaged")
    output = tmp_path / "report.json"
    script = Path(__file__).resolve().parents[1] / "scripts/run_historical_validation.py"
    subprocess.run(
        [sys.executable, script, corpus, "--out", output], cwd=elsewhere, env=env, check=True
    )
    result = json.loads(output.read_bytes())
    metadata = result["metadata"]
    assert metadata["manifestSha256"] == hashlib.sha256(corpus.read_bytes()).hexdigest()
    assert metadata["gitCommit"] == ("unknown" if installed else checker_head)
    if installed:
        assert metadata["gitWorktreeDirty"] is None
    else:
        assert isinstance(metadata["gitWorktreeDirty"], bool)
    assert metadata["checkerModule"] == str(package / "application.py")
    assert (
        metadata["checkerSourceSha256"]["application.py"]
        == hashlib.sha256((package / "application.py").read_bytes()).hexdigest()
    )
    assert metadata["baselineSource"] == {
        "role": "backup",
        "path": "corpus/baseline.json.bak",
        "sha256": hashlib.sha256(backup.read_bytes()).hexdigest(),
    }
    doc_report = result["documents"][0]
    assert (
        doc_report["documentSha256"]
        == hashlib.sha256((corpus.parent / "corpus" / "hist-001.docx").read_bytes()).hexdigest()
    )
    assert (
        doc_report["labelsSha256"]
        == hashlib.sha256((corpus.parent / "labels" / "hist-001.json").read_bytes()).hexdigest()
    )


def test_review_document_replaced_at_labelled_path_is_rejected(corpus):
    # The same human ID and the same path are insufficient after replacement.
    replacement = Document()
    replacement.add_paragraph("new document under the same name")
    replacement.save(corpus.parent / "corpus" / "hist-001.docx")
    with pytest.raises(ValueError, match="documentSha256"):
        run_validation(corpus)


@pytest.mark.parametrize("first_row_struck", [False, True])
def test_review_strike_score_uses_all_requirement_locations(corpus, first_row_struck):
    import fixture_factory as fixtures

    root = corpus.parent
    path = root / "corpus" / "hist-001.docx"
    expected = "采集ON信号，延时30min；停止驱动（D30）"
    first = (("旧条款", True),) if first_row_struck else (("旧说明；", True), (expected, False))
    fixtures.build_gn_description_runs(path, first, ((expected, False),))
    save_baseline(
        root / "corpus" / "baseline.json",
        (CheckItem("gn", "GN36", "票机延时退电功能", "票机延时", expected_description=expected),),
        "synthetic-gn",
    )
    labels_path = root / "labels" / "hist-001.json"
    labels = json.loads(labels_path.read_text(encoding="utf-8"))
    labels["documentSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    labels["labels"] = [
        {
            "itemId": "gn",
            "expectedResolution": "RESOLVED",
            "expectedStatus": "CONFIGURED",
            "expectedComparison": "SAME",
            "expectedStrike": "PARTIAL",
        }
    ]
    labels_path.write_text(json.dumps(labels), encoding="utf-8")

    (case,) = run_validation(corpus)["cases"]
    assert case["observed"]["status"] == "CONFIGURED"
    assert case["observed"]["strike"] == "PARTIAL"
    assert case["correct"]["strike"]
    assert [row["coverage"] for row in case["observed"]["strikeEvidence"]] == [
        "FULL" if first_row_struck else "PARTIAL",
        "NONE",
    ]


def test_review_coverage_difference_appears_in_discrepancies(corpus):
    from validation.metrics import compute_metrics
    from validation.report import render_report

    labels_path = corpus.parent / "labels" / "hist-001.json"
    labels = json.loads(labels_path.read_text(encoding="utf-8"))
    # Exercise the historical renderer in memory; all files in the corpus are synthetic.
    labels["labels"][0]["expectedCoverage"] = "LIMITED"
    labels_path.write_text(json.dumps(labels), encoding="utf-8")
    results = run_validation(corpus)
    results["documents"][0]["sanitizationState"] = "sanitized"
    case = results["cases"][0]
    assert not case["correct"]["coverage"]
    report = render_report(results, compute_metrics(results))
    assert "hist-001 / item-a" in report
    assert "coverage: LIMITED → COMPLETE" in report


@pytest.mark.parametrize("second_source", ["synthetic", "local-only"])
def test_cli_rejects_duplicate_document_content(corpus, second_source):
    root = corpus.parent
    content = (root / "corpus/hist-001.docx").read_bytes()
    (root / "corpus/other.docx").write_bytes(content)
    label = json.loads((root / "labels/hist-001.json").read_bytes())
    label.update(
        documentId="other", documentFile="corpus/other.docx", sanitizationState=second_source
    )
    (root / "labels/other.json").write_text(json.dumps(label), encoding="utf-8")
    manifest = json.loads(corpus.read_bytes())
    manifest["documents"].append(
        {
            "documentId": "other",
            "documentFile": "corpus/other.docx",
            "labelsFile": "labels/other.json",
        }
    )
    corpus.write_text(json.dumps(manifest), encoding="utf-8")
    script = Path(__file__).resolve().parents[1] / "scripts/run_historical_validation.py"
    output = root / "results.json"
    result = subprocess.run(
        [sys.executable, script, corpus, "--out", output], capture_output=True, text=True
    )
    assert result.returncode == 1, result.stdout
    assert all(
        s in result.stderr for s in ("hist-001", "other", hashlib.sha256(content).hexdigest())
    )
    assert not output.exists()


@pytest.mark.parametrize(
    ("prefix", "status", "span"), [("", "CONFIGURED", [1, 6]), ("GN12：", None, [6, 11])]
)
def test_strike_score_keeps_ambiguous_full_hit_for_diagnosis(corpus, prefix, status, span):
    from design_requirement_checker.domain import CheckItemAlias

    root = corpus.parent
    path = root / "corpus/hist-001.docx"
    doc = Document()
    doc.add_paragraph("独立别名")
    doc.add_paragraph().add_run(prefix + "2门控制延时").font.strike = True
    if prefix:
        table = doc.add_table(rows=2, cols=1)
        table.cell(0, 0).text = "功能描述"
        table.cell(1, 0).text = "正文"
    doc.save(path)
    save_baseline(
        root / "corpus/baseline.json",
        (
            CheckItem(
                "broad",
                "A",
                "项目甲",
                "门控制延时",
                aliases=(CheckItemAlias("alias-1", "独立别名"),),
            ),
            CheckItem("narrow", "B", "项目乙", "2门控制延时"),
        ),
        "synthetic-overlap",
    )
    label_path = root / "labels/hist-001.json"
    label = json.loads(label_path.read_bytes())
    label["documentSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    label["labels"] = [
        {
            "itemId": "broad",
            "expectedResolution": "RESOLVED" if status else "UNRESOLVED",
            "expectedStatus": status,
            "expectedStrike": "NONE",
        }
    ]
    label_path.write_text(json.dumps(label), encoding="utf-8")
    (case,) = run_validation(corpus)["cases"]
    observed = case["observed"]
    assert observed["status"] == status
    assert observed["strike"] == "NONE"
    assert case["correct"]["strike"]
    assert [
        (row["requirementSpan"], row["coverage"], row["ambiguous"])
        for row in observed["strikeEvidence"]
    ] == [([0, 4], "NONE", False), (span, "FULL", True)]
    assert len({row["blockId"] for row in observed["strikeEvidence"]}) == 2


@pytest.mark.parametrize(
    ("heading", "spans"),
    [
        ("GN13：液压控制；应急项目", [(5, 9), (10, 14)]),
        ("GN13：主泵启动", [(6, 9), (5, 9)]),
    ],
)
@pytest.mark.parametrize("alias", [None, False, True])
def test_shared_heading_diagnostics_are_never_scored(corpus, heading, spans, alias):
    from design_requirement_checker.application import import_document, verify_document
    from design_requirement_checker.domain import (
        CheckItemAlias,
        ComparisonState,
        Resolution,
        StrikeCoverage,
    )
    from validation.metrics import compute_metrics

    items = (
        CheckItem("x", "X", "液压控制", "泵启动", aliases=(CheckItemAlias("a", "供油动作"),)),
        CheckItem("y", "Y", "应急项目", "主泵启动"),
    )
    root = corpus.parent
    path = root / "corpus/hist-001.docx"
    doc = Document()
    if alias is not None:
        doc.add_paragraph().add_run("供油动作").font.strike = alias
    doc.add_paragraph().add_run(heading).font.strike = True
    table = doc.add_table(rows=2, cols=1)
    table.cell(0, 0).text = "功能描述"
    table.cell(1, 0).text = "节温"
    doc.save(path)
    original = path.read_bytes()
    save_baseline(root / "corpus/baseline.json", items, "synthetic-shared")
    label_path = root / "labels/hist-001.json"
    labels = json.loads(label_path.read_bytes())
    labels["documentSha256"] = hashlib.sha256(original).hexdigest()
    labels["labels"] = [
        {
            "itemId": key,
            "expectedResolution": "UNRESOLVED",
            "expectedStatus": None,
            "expectedStrike": "FULL",
        }
        for key in ("x", "y")
    ]
    label_path.write_text(json.dumps(labels), encoding="utf-8")

    results = verify_document(import_document(path), items).results
    output = root / "machine.json"
    run_validation(corpus, out_path=output)
    data = json.loads(output.read_bytes())
    accuracy = compute_metrics(data, cohort="synthetic").as_dict()["strike"]["accuracy"]
    assert (accuracy["numerator"], accuracy["denominator"]) == (
        int(alias is True),
        int(alias is not None),
    )
    assert path.read_bytes() == original

    block_id = "body:p0" if alias is None else "body:p1"
    for result, span, case in zip(results, spans, data["cases"], strict=True):
        assert result.status is None and result.resolution is Resolution.UNRESOLVED
        assert result.review_reasons == ("uncertain-function-table",)
        assert result.comparison_state is ComparisonState.NOT_COMPARED
        (locator,) = [e for e in result.evidence if e.block_id == block_id]
        assert locator.raw_text == heading
        assert locator.matched_span == locator.requirement_span == span
        assert locator.strike_coverage is StrikeCoverage.FULL
        assert locator.comparison_blocker == "function-table-locator"
        assert locator.ambiguous and locator.shared_heading
        observed = case["observed"]
        rows = observed["strikeEvidence"]
        assert rows[-1] == {
            "blockId": block_id,
            "requirementSpan": list(span),
            "matchedSpan": list(span),
            "coverage": "FULL",
            "ambiguous": True,
            "sharedHeading": True,
        }
        if case["itemId"] == "x" and alias is not None:
            expected = "FULL" if alias else "NONE"
            assert observed["strike"] == expected
            assert rows[:-1] == [
                {
                    "blockId": "body:p0",
                    "requirementSpan": [0, 4],
                    "coverage": expected,
                    "ambiguous": False,
                }
            ]
        else:
            assert observed["strike"] == "NOT_EVALUATED"
            assert len(rows) == 1


@pytest.mark.parametrize("shared", [False, True])
def test_gn_repeated_fields_preserve_distinct_spans_at_one_location(corpus, shared):
    from design_requirement_checker.application import import_document, verify_document
    from design_requirement_checker.domain import CheckItemAlias
    from validation.metrics import compute_metrics

    root = corpus.parent
    path = root / "corpus/hist-001.docx"
    doc = Document()
    doc.add_paragraph("GN13：液压控制系统" + ("；应急项目" if shared else ""))
    table = doc.add_table(rows=2, cols=1)
    table.cell(0, 0).text = "功能描述"
    table.cell(1, 0).text = "节温"
    doc.save(path)
    items = (
        CheckItem("x", "X", "液压", "液压", aliases=(CheckItemAlias("a", "液压控制"),)),
        CheckItem("y", "Y", "应急项目", "主泵启动"),
    )
    save_baseline(root / "corpus/baseline.json", items, "synthetic-fields")
    label_path = root / "labels/hist-001.json"
    labels = json.loads(label_path.read_bytes())
    labels["documentSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    labels["labels"] = [
        {
            "itemId": "x",
            "expectedResolution": "UNRESOLVED" if shared else "RESOLVED",
            "expectedStatus": None if shared else "CONFIGURED",
            "expectedStrike": "NONE",
        }
    ]
    label_path.write_text(json.dumps(labels), encoding="utf-8")
    result = verify_document(import_document(path), items).results[0]
    locators = [e for e in result.evidence if e.block_id == "body:p0"]
    assert [e.matched_span for e in locators] == [(5, 7), (5, 7), (5, 9)]
    assert all(e.requirement_span == (5, 11) and e.shared_heading is shared for e in locators)
    data = run_validation(corpus)
    observed = data["cases"][0]["observed"]
    rows = observed["strikeEvidence"]
    accuracy = compute_metrics(data, cohort="synthetic").as_dict()["strike"]["accuracy"]
    if shared:
        assert [row["matchedSpan"] for row in rows] == [[5, 7], [5, 9]]
        assert all(row["ambiguous"] and row["requirementSpan"] == [5, 11] for row in rows)
        assert observed["strike"] == "NOT_EVALUATED"
        assert (accuracy["numerator"], accuracy["denominator"]) == (0, 0)
    else:
        (description,) = rows
        assert description["blockId"] == "t0r1c0:table-cell:p0"
        assert description["requirementSpan"] == [0, 2] and not description["ambiguous"]
        assert observed["status"] == "CONFIGURED" and observed["strike"] == "NONE"
        assert (accuracy["numerator"], accuracy["denominator"]) == (1, 1)
