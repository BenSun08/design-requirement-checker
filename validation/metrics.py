"""Task 6 T6.3 — precise validation metrics.

Metric math is separated from report rendering and from the evaluation
harness. Every metric carries an explicit numerator and denominator; a
zero-denominator metric is ``N/A`` — never a misleading 100%.

Binary presence interpretation (documented against docs/spec.md §5 and
docs/constitution.md §5 before implementation):

- ground-truth POSITIVE: expectedStatus CONFIGURED or STRUCK_OUT — the
  document evidence says the function's text is present (active or struck);
- ground-truth NEGATIVE: expectedStatus MISSING — no qualifying evidence in
  the checked scope;
- UNRESOLVED on either side NEVER counts as negative: it is a review
  condition with no status (domain model: "UNRESOLVED has no CheckStatus"),
  so it is excluded from the 2x2 table and reported separately
  (unresolved rate, expected-unresolved count).

This matches the product acceptance rule (docs/spec.md §15 acceptance 6 and
§13): report precision/recall, false positives/negatives, strike accuracy,
and the unresolved rate *separately*, with denominators.
"""

from __future__ import annotations

import sys
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

from validation.schema import register_document_digest

#: Ground-truth / prediction tokens treated as "presence positive".
POSITIVE_STATUSES = ("CONFIGURED", "STRUCK_OUT")
#: Token treated as "presence negative".
NEGATIVE_STATUS = "MISSING"


@dataclass(frozen=True)
class Metric:
    """One measured value with explicit numerator/denominator."""

    numerator: int
    denominator: int

    @property
    def value(self) -> float | None:
        if self.denominator == 0:
            return None
        return self.numerator / self.denominator

    @property
    def display(self) -> str:
        if self.denominator == 0:
            return "N/A (0/0)"
        percent = self.numerator / self.denominator * 100
        return f"{self.numerator}/{self.denominator} = {percent:.1f}%"

    def as_dict(self) -> dict[str, Any]:
        return {
            "numerator": self.numerator,
            "denominator": self.denominator,
            "value": self.value,
            "display": self.display,
        }


def _count(numerator: int, denominator: int) -> Metric:
    return Metric(numerator, denominator)


@dataclass(frozen=True)
class Metrics:
    """Computed Task 6 metrics for one validation run."""

    payload: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return self.payload

    def render_text(self) -> str:
        """Human-readable rendering; metric math lives in compute_metrics."""
        lines: list[str] = []
        for group_name, group in self.payload.items():
            lines.append(f"[{group_name}]")
            for metric_name, entry in group.items():
                if isinstance(entry, dict) and "display" in entry:
                    lines.append(f"  {metric_name}: {entry['display']}")
                elif isinstance(entry, dict):
                    inner = ", ".join(f"{k}={v}" for k, v in entry.items())
                    lines.append(f"  {metric_name}: {inner}")
                else:
                    lines.append(f"  {metric_name}: {entry}")
        return "\n".join(lines)


HISTORICAL_SOURCES = frozenset({"local-only", "sanitized"})
SYNTHETIC_SOURCES = frozenset({"synthetic"})


def cohort_documents(results: dict[str, Any], sources: frozenset[str]) -> list[dict[str, Any]]:
    return [row for row in results.get("documents", []) if row.get("sanitizationState") in sources]


def compute_metrics(results: dict[str, Any], *, cohort: str | None = None) -> Metrics:
    """Compute all Task 6 metrics from harness result data.

    Only cases with ``includeInMetrics`` true enter the measurements;
    excluded cases are counted but never graded.
    """
    documents = results.get("documents", [])
    seen: dict[str, str] = {}
    for document in documents:
        digest = document.get("documentSha256")
        if digest is not None:
            register_document_digest(seen, document["documentId"], digest)
    run_cases = results.get("cases", [])
    cohorts = {"historical": HISTORICAL_SOURCES, "synthetic": SYNTHETIC_SOURCES}
    if cohort is None and any("sanitizationState" in doc for doc in documents):
        cohort = "historical" if cohort_documents(results, HISTORICAL_SOURCES) else "synthetic"
    if cohort is not None:
        if cohort not in cohorts:
            raise ValueError(f"unknown evaluation cohort: {cohort}")
        documents = cohort_documents(results, cohorts[cohort])
        ids = {doc["documentId"] for doc in documents}
        run_cases = [case for case in run_cases if case["documentId"] in ids]
    cases = [c for c in run_cases if c.get("includeInMetrics", True)]
    excluded = [c for c in run_cases if not c.get("includeInMetrics", True)]

    tp = tn = fp = fn = 0
    both_resolved = status_correct = 0
    observed_unresolved = expected_unresolved = 0
    strike_labelled = strike_correct = 0
    comparison_labelled = comparison_correct = 0
    coverage_labelled = coverage_correct = 0

    for case in cases:
        expected = case["expected"]
        observed = case["observed"]
        correct = case["correct"]

        exp_res = expected["resolution"]
        obs_res = observed["resolution"]
        if exp_res == "UNRESOLVED":
            expected_unresolved += 1
        if obs_res == "UNRESOLVED":
            observed_unresolved += 1

        # Binary presence table: skip anything UNRESOLVED on either side.
        if exp_res == "RESOLVED" and obs_res == "RESOLVED":
            exp_positive = expected["status"] in POSITIVE_STATUSES
            obs_positive = observed["status"] in POSITIVE_STATUSES
            if exp_positive and obs_positive:
                tp += 1
            elif not exp_positive and not obs_positive:
                tn += 1
            elif not exp_positive and obs_positive:
                fp += 1
            else:
                fn += 1
            both_resolved += 1
            if correct["status"]:
                status_correct += 1

        if expected.get("strike") and observed.get("strike") not in (None, "NOT_EVALUATED"):
            strike_labelled += 1
            if correct["strike"]:
                strike_correct += 1

        if (
            expected.get("comparison")
            and obs_res == "RESOLVED"
            and observed.get("comparison") != "NOT_EVALUATED"
        ):
            comparison_labelled += 1
            if correct["comparison"]:
                comparison_correct += 1

        if expected.get("coverage") is not None:
            coverage_labelled += 1
            if observed.get("coverage") == expected["coverage"]:
                coverage_correct += 1

    # Per-document coverage.
    doc_count = len(documents)
    limited_docs = sum(1 for d in documents if d.get("coverage") == "LIMITED")
    warned_docs = sum(1 for d in documents if d.get("coverageWarnings"))
    case_count = len(cases)
    limited_cases = sum(1 for c in cases if c["observed"].get("coverage") == "LIMITED")

    payload: dict[str, Any] = {
        "totals": {
            "includedCases": _count(case_count, case_count).as_dict(),
            "excludedCases": _count(len(excluded), case_count + len(excluded)).as_dict(),
        },
        "presence": {
            "definition": (
                "positive = CONFIGURED|STRUCK_OUT, negative = MISSING; "
                "UNRESOLVED excluded from the table and reported separately"
            ),
            "truePositive": _count(tp, tp + tn + fp + fn).as_dict(),
            "trueNegative": _count(tn, tp + tn + fp + fn).as_dict(),
            "falsePositive": _count(fp, tp + tn + fp + fn).as_dict(),
            "falseNegative": _count(fn, tp + tn + fp + fn).as_dict(),
            "precision": _count(tp, tp + fp).as_dict(),
            "recall": _count(tp, tp + fn).as_dict(),
        },
        "status": {
            "accuracy": _count(status_correct, both_resolved).as_dict(),
            "note": "exact status match among cases RESOLVED on both sides",
        },
        "unresolved": {
            "expectedUnresolved": _count(expected_unresolved, case_count).as_dict(),
            "observedUnresolved": _count(observed_unresolved, case_count).as_dict(),
            "unresolvedRate": _count(observed_unresolved, case_count).as_dict(),
        },
        "strike": {
            "accuracy": _count(strike_correct, strike_labelled).as_dict(),
            "note": "one labelled document-item aggregate across qualifying locations",
        },
        "comparison": {
            "accuracy": _count(comparison_correct, comparison_labelled).as_dict(),
            "note": "only cases with an independently labelled expectedComparison",
        },
        "coverage": {
            "labelledAccuracy": _count(coverage_correct, coverage_labelled).as_dict(),
            "limitedDocuments": _count(limited_docs, doc_count).as_dict(),
            "limitedCaseRate": _count(limited_cases, case_count).as_dict(),
            "unsupportedWarningDocumentRate": _count(warned_docs, doc_count).as_dict(),
        },
        "reviewTime": _review_time(results.get("reviewTiming"), documents),
    }
    return Metrics(payload)


def _duration_median(values: list[int | float]) -> Fraction | None:
    """Keep the exact midpoint of the recorded numbers until changes are calculated."""
    if not values:
        return None
    values.sort()
    middle = len(values) // 2
    if len(values) % 2:
        return Fraction(values[middle])
    low, high = values[middle - 1 : middle + 1]
    return (Fraction(low) + Fraction(high)) / 2


def _review_time(timing: Any, documents: list[dict[str, Any]]) -> dict[str, Any]:
    """Grade independently recorded human-review samples in the selected cohort."""
    document_ids = {
        doc["documentId"]
        for doc in documents
        if doc.get("sanitizationState") in HISTORICAL_SOURCES | SYNTHETIC_SOURCES
    }
    groups: dict[str, list[int | float]] = {"manual-only": [], "tool-assisted": []}
    exclusions: Counter[str] = Counter()
    reason = ""
    procedure = ""
    if timing is None:
        reason = "No review timing was recorded."
    elif not isinstance(timing, dict) or timing.get("source") != "human-review":
        reason = "Timing requires a human-review source."
    elif not isinstance(timing.get("samples"), list):
        reason = "Timing requires document-linked samples."
    else:
        procedure = timing.get("procedure", "")
        for sample in timing["samples"]:
            if not isinstance(sample, dict):
                exclusions["invalid sample record"] += 1
                continue
            document_id = sample.get("documentId")
            group = sample.get("group")
            seconds = sample.get("seconds")
            if not isinstance(document_id, str) or document_id not in document_ids:
                exclusions["document outside selected cohort"] += 1
            elif group not in ("manual-only", "tool-assisted"):
                exclusions["unknown timing group"] += 1
            elif type(seconds) not in (int, float) or not 0 < seconds <= sys.float_info.max:
                exclusions["invalid duration"] += 1
            else:
                groups[group].append(seconds)

    manual = _duration_median(groups["manual-only"])
    assisted = _duration_median(groups["tool-assisted"])
    change = percent = None
    if manual is None or assisted is None:
        reason = reason or "Valid samples in both groups are required."
    else:
        delta = assisted - manual
        try:
            percent = float(100 * delta / manual)
        except OverflowError:
            reason = "Timing produced a non-finite percentage change."
        else:
            change = float(delta)

    return {
        "status": "NOT MEASURED" if reason else "MEASURED",
        "reason": reason,
        "excludedSamples": dict(exclusions),
        "manualOnlySamples": len(groups["manual-only"]),
        "toolAssistedSamples": len(groups["tool-assisted"]),
        "manualOnlyMedianSeconds": float(manual) if manual is not None else None,
        "toolAssistedMedianSeconds": float(assisted) if assisted is not None else None,
        "changeSeconds": change,
        "changePercent": percent,
        "procedure": procedure if isinstance(procedure, str) else "",
    }
