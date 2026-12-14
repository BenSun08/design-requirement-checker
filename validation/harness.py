"""Task 6 T6.2 — deterministic historical-validation harness.

Evaluates the *production* checker (``import_document`` -> ``verify_document``)
against independently labelled ground truth and records per-case comparison
data. Matching logic is never duplicated here: the only production entry
points used are the application use cases and the baseline store loader.

The harness is pure evaluation tooling (validation/), not product runtime.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from design_requirement_checker import application
from design_requirement_checker.application import (
    ImportFailure,
    VerificationState,
    import_document,
    verify_document,
)
from design_requirement_checker.baseline_store import load_baseline_with_provenance
from design_requirement_checker.domain import RULE_REVISION, CheckResult, CheckStatus, MatchType
from validation.schema import (
    DocumentLabels,
    ValidationManifest,
    load_manifest_and_labels,
    register_document_digest,
    same_input_file,
)

#: Sentinel for "this dimension was not evaluated" (not labelled, or not
#: applicable given the observed/expected resolution).
NOT_EVALUATED = "NOT_EVALUATED"


def _token(value: str) -> str:
    """Convert a domain enum value (e.g. ``struck-out``) to the stable
    uppercase validation token (``STRUCK_OUT``)."""
    return value.upper().replace("-", "_")


@dataclass(frozen=True)
class CaseRecord:
    """One (document, item) comparison between ground truth and prediction."""

    document_id: str
    item_id: str
    include_in_metrics: bool
    exclusion_reason: str
    expected_resolution: str
    expected_status: str | None
    expected_comparison: str | None
    expected_strike: str | None
    expected_coverage: str | None
    observed_resolution: str
    observed_status: str | None
    observed_comparison: str
    observed_strike: str
    strike_evidence: tuple[dict[str, Any], ...]
    observed_coverage: str
    observed_review_reasons: tuple[str, ...]
    observed_comparison_reason: str
    correct_resolution: bool
    correct_status: bool
    correct_comparison: bool
    correct_strike: bool
    correct_coverage: bool
    notes: str


def _observed_strike(result: CheckResult) -> tuple[str, tuple[dict[str, Any], ...]]:
    """Score one (document, item) across its distinct requirement source spans."""
    locations = {}
    for evidence in result.evidence:
        if evidence.match_type is MatchType.EXPECTED_DESCRIPTION:
            continue
        if not evidence.ambiguous and evidence.comparison_blocker in (
            "function-table-locator",
            "overlapping-identity-hit",
        ):
            continue
        # Shared heading terms can have distinct raw hits within one forward span.
        hit = evidence.matched_span if evidence.shared_heading else None
        row = {
            "blockId": evidence.block_id,
            "requirementSpan": list(evidence.requirement_span),
            "coverage": _token(evidence.strike_coverage.value),
            "ambiguous": evidence.ambiguous,
        }
        if hit is not None:
            row.update(sharedHeading=True, matchedSpan=list(hit))
        locations[(evidence.block_id, evidence.requirement_span, evidence.ambiguous, hit)] = row
    source = tuple(locations.values())
    coverages = {row["coverage"] for row in source if not row["ambiguous"]}
    if not coverages:
        return ("NONE" if result.status is CheckStatus.MISSING else NOT_EVALUATED), source
    if "UNKNOWN" in coverages:
        return "UNKNOWN", source
    if len(coverages) == 1:
        return coverages.pop(), source
    return "PARTIAL", source


def compare_case(
    labels: DocumentLabels,
    label_item_id: str,
    expected_by_item: dict[str, Any],
    results_by_item: dict[str, CheckResult],
    observed_coverage: str,
) -> CaseRecord:
    """Compare one independent label with the production prediction."""
    label = expected_by_item[label_item_id]
    result = results_by_item.get(label_item_id)
    if result is None:
        # The item was not part of the verification (e.g. disabled in the
        # baseline). Record an explicit non-result instead of guessing.
        observed_resolution = "NOT_VERIFIED"
        observed_status = None
        observed_comparison = NOT_EVALUATED
        observed_strike = NOT_EVALUATED
        strike_evidence = ()
    else:
        observed_resolution = _token(result.resolution.value)
        observed_status = _token(result.status.value) if result.status else None
        observed_comparison = _token(result.comparison_state.value)
        observed_strike, strike_evidence = _observed_strike(result)

    correct_resolution = observed_resolution == label.expected_resolution
    # Status is only meaningful when both sides are RESOLVED.
    if label.expected_resolution == "RESOLVED" and observed_resolution == "RESOLVED":
        correct_status = observed_status == label.expected_status
    else:
        correct_status = correct_resolution
    # Comparison is only evaluated when independently labelled.
    if label.expected_comparison is not None and observed_resolution == "RESOLVED":
        correct_comparison = observed_comparison == label.expected_comparison
    else:
        correct_comparison = True
    # Strike is only evaluated when independently labelled.
    if label.expected_strike is not None and observed_strike != NOT_EVALUATED:
        correct_strike = observed_strike == label.expected_strike
    else:
        correct_strike = True

    return CaseRecord(
        document_id=labels.document_id,
        item_id=label_item_id,
        include_in_metrics=label.include_in_metrics,
        exclusion_reason=label.exclusion_reason,
        expected_resolution=label.expected_resolution,
        expected_status=label.expected_status,
        expected_comparison=label.expected_comparison,
        expected_strike=label.expected_strike,
        expected_coverage=label.expected_coverage,
        observed_resolution=observed_resolution,
        observed_status=observed_status,
        observed_comparison=observed_comparison,
        observed_strike=observed_strike,
        strike_evidence=strike_evidence,
        observed_coverage=observed_coverage,
        observed_review_reasons=result.review_reasons if result else (),
        observed_comparison_reason=result.comparison_reason if result else "",
        correct_resolution=correct_resolution,
        correct_status=correct_status,
        correct_comparison=correct_comparison,
        correct_strike=correct_strike,
        correct_coverage=label.expected_coverage in (None, observed_coverage),
        notes=label.notes,
    )


def _checker_provenance() -> dict[str, Any]:
    module = Path(application.__file__).resolve()
    # Inherited Git settings can redirect discovery, the index and the object database.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(module.parent), *args],
            env=env,
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout.strip()

    commit, dirty = "unknown", None
    try:
        # An installed wheel can sit inside another checkout's virtualenv.
        # Only use Git when the package source itself is tracked there.
        root = Path(git("rev-parse", "--show-toplevel")).resolve()
        if module == root / "src/design_requirement_checker/application.py":
            git("ls-files", "--error-unmatch", "--", module.name)
            head = git("rev-parse", "--verify", "HEAD")
            dirty = bool(git("status", "--porcelain", "--untracked-files=normal"))
            commit = head
    except (OSError, subprocess.SubprocessError):
        pass
    return {
        "gitCommit": commit,
        "gitWorktreeDirty": dirty,
        "checkerModule": str(module),
        "checkerSourceSha256": {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(module.parent.glob("*.py"))
        },
    }


def reproducibility_metadata(
    manifest: ValidationManifest,
    case_count: int,
    excluded_count: int,
) -> dict[str, Any]:
    """Run metadata for reproducibility. Never used for pass/fail behavior."""
    return {
        **_checker_provenance(),
        "ruleRevision": RULE_REVISION,
        "validationSchemaVersion": 1,
        "documentCount": len(manifest.documents),
        "labelledCaseCount": case_count,
        "excludedCaseCount": excluded_count,
        "timestampUtc": datetime.now(UTC).isoformat(),
        "pythonVersion": sys.version,
        "platform": platform.platform(),
    }


def run_validation(manifest_path: Path, *, out_path: Path | None = None) -> dict[str, Any]:
    """Evaluate the whole manifest; returns the machine-readable result dict.

    Raises ``RuntimeError`` when a referenced document cannot be imported or
    the baseline cannot be loaded — a failed run is never reported as an
    all-missing measurement.
    """
    manifest_path = Path(manifest_path)
    manifest, labelled_documents, manifest_digest = load_manifest_and_labels(manifest_path)
    base = manifest_path.parent

    primary_path = base / manifest.baseline_file
    backup_path = primary_path.with_suffix(primary_path.suffix + ".bak")
    baseline = load_baseline_with_provenance(primary_path)
    if baseline.path is None:
        raise RuntimeError(f"baseline load failed: no baseline at {primary_path}")
    inputs = [manifest_path, primary_path, backup_path]
    for entry in manifest.documents:
        inputs.extend((base / entry.document_file, base / entry.labels_file))
    if out_path is not None:
        _check_report_destination(out_path, inputs)
    check_items = baseline.items

    cases: list[CaseRecord] = []
    document_reports: list[dict[str, Any]] = []
    document_ids_by_digest: dict[str, str] = {}
    for entry, (labels, labels_digest) in zip(manifest.documents, labelled_documents, strict=True):
        doc_result = import_document(base / entry.document_file)
        if isinstance(doc_result, ImportFailure):
            raise RuntimeError(
                f"document import failed for {entry.document_id}: "
                f"{doc_result.reason} ({doc_result.detail})"
            )
        if labels.document_sha256 != doc_result.content_fingerprint:
            raise ValueError(f"missing or mismatched documentSha256 for {entry.document_id}")
        register_document_digest(
            document_ids_by_digest, entry.document_id, doc_result.content_fingerprint
        )
        outcome = verify_document(doc_result, check_items)
        if outcome.state is not VerificationState.COMPLETED:
            raise RuntimeError(
                f"verification did not complete for {entry.document_id}: {outcome.state.value}"
            )
        observed_coverage = doc_result.coverage.value.upper()
        results_by_item = {r.check_item.item_id: r for r in outcome.results}
        expected_by_item = {label.item_id: label for label in labels.labels}

        unknown = sorted(set(expected_by_item) - {i.item_id for i in check_items})
        if unknown:
            raise RuntimeError(
                f"labels for {entry.document_id} reference items missing from "
                f"the baseline: {unknown}"
            )
        not_verified = sorted(set(expected_by_item) - set(results_by_item))
        if not_verified:
            raise RuntimeError(
                f"labels for {entry.document_id} reference items that produce no "
                f"verification result (disabled or missing): {not_verified}"
            )

        for label in labels.labels:
            cases.append(
                compare_case(
                    labels,
                    label.item_id,
                    expected_by_item,
                    results_by_item,
                    observed_coverage,
                )
            )
        document_reports.append(
            {
                "documentId": entry.document_id,
                "documentSha256": doc_result.content_fingerprint,
                "labelsSha256": labels_digest,
                "coverage": observed_coverage,
                "coverageWarnings": list(doc_result.warnings),
                "sanitizationState": labels.sanitization_state,
                "labelledCases": len(labels.labels),
            }
        )

    case_count = len(cases)
    excluded_count = sum(1 for c in cases if not c.include_in_metrics)
    metadata = reproducibility_metadata(manifest, case_count, excluded_count)
    metadata["manifestSha256"] = manifest_digest
    metadata["baselineSource"] = {
        "role": baseline.source.value,
        "path": os.path.relpath(baseline.path, base).replace(os.sep, "/"),
        "sha256": baseline.sha256,
    }
    report = {
        "metadata": metadata,
        "baselineId": baseline.baseline_id,
        "documents": document_reports,
        "cases": [_case_to_dict(c) for c in cases],
    }
    if out_path is not None:
        write_results(report, out_path, inputs=tuple(inputs))
    return report


def _case_to_dict(case: CaseRecord) -> dict[str, Any]:
    return {
        "documentId": case.document_id,
        "itemId": case.item_id,
        "includeInMetrics": case.include_in_metrics,
        "exclusionReason": case.exclusion_reason,
        "expected": {
            "resolution": case.expected_resolution,
            "status": case.expected_status,
            "comparison": case.expected_comparison,
            "strike": case.expected_strike,
            "coverage": case.expected_coverage,
        },
        "observed": {
            "resolution": case.observed_resolution,
            "status": case.observed_status,
            "comparison": case.observed_comparison,
            "strike": case.observed_strike,
            "strikeEvidence": list(case.strike_evidence),
            "coverage": case.observed_coverage,
            "reviewReasons": list(case.observed_review_reasons),
            "comparisonReason": case.observed_comparison_reason,
        },
        "correct": {
            "resolution": case.correct_resolution,
            "status": case.correct_status,
            "comparison": case.correct_comparison,
            "strike": case.correct_strike,
            "coverage": case.correct_coverage,
        },
        # Discrepancy classification is a human review step (T6.6); the
        # harness only leaves the placeholder here.
        "discrepancyCategory": "",
        "notes": case.notes,
    }


def _check_report_destination(out_path: Path, inputs: list[Path] | tuple[Path, ...]) -> None:
    destination = out_path.resolve()

    def filename_key(name: str) -> str:
        # A missing file has no inode. Reserve canonical spellings in the same directory.
        return unicodedata.normalize("NFD", unicodedata.normalize("NFD", name).casefold())

    for path in inputs:
        if same_input_file(path, out_path):
            raise ValueError(f"report output collides with an input: {path}")
        reserved = path.resolve()
        if (
            not reserved.exists()
            and not destination.exists()
            and filename_key(reserved.name) == filename_key(destination.name)
            and same_input_file(reserved.parent, destination.parent)
        ):
            raise ValueError(f"report output collides with an input: {path}")


def write_results(
    results: dict[str, Any], out_path: Path, *, inputs: tuple[Path, ...] = ()
) -> None:
    out_path = Path(out_path)
    _check_report_destination(out_path, inputs)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=out_path.parent, prefix=".validation-", suffix=".tmp")
    staging = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(results, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        _check_report_destination(out_path, inputs)
        os.replace(staging, out_path)
    finally:
        staging.unlink(missing_ok=True)
