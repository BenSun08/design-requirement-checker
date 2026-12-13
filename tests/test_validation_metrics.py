"""Task 6 T6.3 — metric definition tests.

Every assertion checks independently expected numerators/denominators; no
expectation is derived by calling the metric code itself.
"""

from __future__ import annotations

from typing import Any

import pytest

from validation.metrics import Metric, compute_metrics


def _case(
    expected_status: str | None,
    observed_status: str | None,
    *,
    expected_resolution: str = "RESOLVED",
    observed_resolution: str = "RESOLVED",
    expected_comparison: str | None = None,
    observed_comparison: str = "NOT_COMPARED",
    correct_comparison: bool | None = None,
    expected_strike: str | None = None,
    observed_strike: str = "NONE",
    correct_strike: bool | None = None,
    include: bool = True,
    coverage: str = "COMPLETE",
) -> dict[str, Any]:
    return {
        "documentId": "doc",
        "itemId": "item",
        "includeInMetrics": include,
        "exclusionReason": "" if include else "test exclusion",
        "expected": {
            "resolution": expected_resolution,
            "status": expected_status,
            "comparison": expected_comparison,
            "strike": expected_strike,
            "coverage": None,
        },
        "observed": {
            "resolution": observed_resolution,
            "status": observed_status,
            "comparison": observed_comparison,
            "strike": observed_strike,
            "coverage": coverage,
            "reviewReasons": [],
            "comparisonReason": "",
        },
        "correct": {
            "resolution": observed_resolution == expected_resolution,
            "status": observed_status == expected_status,
            "comparison": (
                observed_comparison == expected_comparison
                if correct_comparison is None
                else correct_comparison
            ),
            "strike": (
                observed_strike == expected_strike if correct_strike is None else correct_strike
            ),
        },
        "discrepancyCategory": "",
        "notes": "",
    }


def _payload(cases: list[dict[str, Any]], documents: list[dict[str, Any]] | None = None) -> dict:
    return compute_metrics({"cases": cases, "documents": documents or []}).as_dict()


# ---------------------------------------------------------------------------
# Metric primitive
# ---------------------------------------------------------------------------


def test_metric_zero_denominator_is_na() -> None:
    metric = Metric(0, 0)
    assert metric.value is None
    assert metric.display == "N/A (0/0)"


def test_metric_display_includes_denominator() -> None:
    assert Metric(49, 50).display == "49/50 = 98.0%"
    assert Metric(18, 20).display == "18/20 = 90.0%"
    assert Metric(7, 120).display == "7/120 = 5.8%"


# ---------------------------------------------------------------------------
# Presence precision / recall
# ---------------------------------------------------------------------------


def test_precision_recall_basic_counts() -> None:
    cases = [
        _case("CONFIGURED", "CONFIGURED"),  # TP
        _case("STRUCK_OUT", "STRUCK_OUT"),  # TP (struck text is still "present")
        _case("MISSING", "MISSING"),  # TN
        _case("MISSING", "CONFIGURED"),  # FP
        _case("CONFIGURED", "MISSING"),  # FN
    ]
    presence = _payload(cases)["presence"]
    assert presence["truePositive"]["numerator"] == 2
    assert presence["trueNegative"]["numerator"] == 1
    assert presence["falsePositive"]["numerator"] == 1
    assert presence["falseNegative"]["numerator"] == 1
    assert presence["precision"]["numerator"] == 2
    assert presence["precision"]["denominator"] == 3  # TP + FP
    assert presence["recall"]["numerator"] == 2
    assert presence["recall"]["denominator"] == 3  # TP + FN


def test_unresolved_never_counted_negative() -> None:
    """UNRESOLVED on either side is excluded from the binary presence table."""
    cases = [
        _case("CONFIGURED", "CONFIGURED"),
        _case("MISSING", "MISSING"),
        _case(None, None, expected_resolution="UNRESOLVED", observed_resolution="UNRESOLVED"),
        _case("CONFIGURED", None, observed_resolution="UNRESOLVED"),
        _case(None, "MISSING", expected_resolution="UNRESOLVED"),
    ]
    payload = _payload(cases)
    presence = payload["presence"]
    assert presence["truePositive"]["numerator"] == 1
    assert presence["trueNegative"]["numerator"] == 1
    assert presence["falsePositive"]["numerator"] == 0
    assert presence["falseNegative"]["numerator"] == 0
    unresolved = payload["unresolved"]
    assert unresolved["expectedUnresolved"]["numerator"] == 2
    assert unresolved["observedUnresolved"]["numerator"] == 2
    assert unresolved["unresolvedRate"]["denominator"] == 5


def test_zero_denominator_precision_not_100() -> None:
    """No predicted positives -> precision is N/A, not a perfect score."""
    payload = _payload([_case("CONFIGURED", "MISSING")])  # FN only
    presence = payload["presence"]
    assert presence["precision"]["display"] == "N/A (0/0)"
    assert presence["recall"]["numerator"] == 0
    assert presence["recall"]["denominator"] == 1


# ---------------------------------------------------------------------------
# Status / strike / comparison accuracy
# ---------------------------------------------------------------------------


def test_status_accuracy_only_resolved_both_sides() -> None:
    cases = [
        _case("CONFIGURED", "STRUCK_OUT"),  # wrong status, both resolved
        _case("MISSING", "MISSING"),  # correct
        _case(None, None, expected_resolution="UNRESOLVED", observed_resolution="UNRESOLVED"),
    ]
    status = _payload(cases)["status"]
    assert status["accuracy"]["numerator"] == 1
    assert status["accuracy"]["denominator"] == 2


def test_strike_accuracy_only_counts_labelled() -> None:
    cases = [
        _case("CONFIGURED", "CONFIGURED", expected_strike="NONE"),
        _case("STRUCK_OUT", "STRUCK_OUT", expected_strike="FULL", observed_strike="FULL"),
        _case("MISSING", "MISSING", expected_strike="PARTIAL", observed_strike="PARTIAL"),
        _case(
            "MISSING",
            "MISSING",
            expected_strike="PARTIAL",
            observed_strike="NONE",
            correct_strike=False,
        ),
        _case("MISSING", "MISSING"),  # strike not labelled -> excluded
    ]
    strike = _payload(cases)["strike"]
    assert strike["accuracy"]["numerator"] == 3
    assert strike["accuracy"]["denominator"] == 4


def test_comparison_accuracy_only_counts_labelled() -> None:
    cases = [
        _case(
            "CONFIGURED",
            "CONFIGURED",
            expected_comparison="DIFFERENT",
            observed_comparison="DIFFERENT",
        ),
        _case(
            "CONFIGURED",
            "CONFIGURED",
            expected_comparison="SAME",
            observed_comparison="DIFFERENT",
            correct_comparison=False,
        ),
        _case("MISSING", "MISSING"),  # not labelled
        # labelled but observed UNRESOLVED -> comparison not evaluated
        _case(
            None,
            None,
            expected_resolution="UNRESOLVED",
            observed_resolution="UNRESOLVED",
            expected_comparison="SAME",
            observed_comparison="NOT_COMPARED",
            correct_comparison=False,
        ),
    ]
    comparison = _payload(cases)["comparison"]
    assert comparison["accuracy"]["numerator"] == 1
    assert comparison["accuracy"]["denominator"] == 2


# ---------------------------------------------------------------------------
# Coverage
# ---------------------------------------------------------------------------


def test_coverage_metrics_per_document_and_per_case() -> None:
    cases = [
        _case("MISSING", "MISSING", coverage="LIMITED"),
        _case("MISSING", "MISSING", coverage="LIMITED"),
        _case("MISSING", "MISSING", coverage="COMPLETE"),
    ]
    documents = [
        {"documentId": "d1", "coverage": "LIMITED", "coverageWarnings": ["tracked-revisions"]},
        {"documentId": "d2", "coverage": "COMPLETE", "coverageWarnings": []},
        {"documentId": "d3", "coverage": "LIMITED", "coverageWarnings": ["text-box"]},
    ]
    coverage = _payload(cases, documents)["coverage"]
    assert coverage["limitedDocuments"]["numerator"] == 2
    assert coverage["limitedDocuments"]["denominator"] == 3
    assert coverage["unsupportedWarningDocumentRate"]["numerator"] == 2
    assert coverage["limitedCaseRate"]["numerator"] == 2
    assert coverage["limitedCaseRate"]["denominator"] == 3


def test_coverage_zero_documents_is_na() -> None:
    coverage = _payload([])["coverage"]
    assert coverage["limitedDocuments"]["display"] == "N/A (0/0)"


# ---------------------------------------------------------------------------
# Exclusion and totals
# ---------------------------------------------------------------------------


def test_excluded_cases_do_not_enter_metrics() -> None:
    cases = [
        _case("CONFIGURED", "CONFIGURED"),
        _case("CONFIGURED", "MISSING", include=False),
    ]
    payload = _payload(cases)
    assert payload["totals"]["includedCases"]["numerator"] == 1
    assert payload["totals"]["excludedCases"]["numerator"] == 1
    assert payload["presence"]["falseNegative"]["numerator"] == 0


# ---------------------------------------------------------------------------
# Review time
# ---------------------------------------------------------------------------


def test_review_time_not_measured_without_evidence() -> None:
    review = _payload([_case("MISSING", "MISSING")])["reviewTime"]
    assert review["status"] == "NOT MEASURED"
    assert review["manualOnlySamples"] == 0


def test_review_time_uses_only_recorded_measurements() -> None:
    results = _timing_result([600, 400, 500], [120, 180])
    review = compute_metrics(results).as_dict()["reviewTime"]
    assert review["status"] == "MEASURED"
    assert review["manualOnlySamples"] == 3
    assert review["toolAssistedSamples"] == 2
    assert review["manualOnlyMedianSeconds"] == 500.0
    assert review["toolAssistedMedianSeconds"] == 150.0


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


def test_render_text_shows_denominators() -> None:
    metrics = compute_metrics({"cases": [_case("CONFIGURED", "CONFIGURED")], "documents": []})
    text = metrics.render_text()
    assert "1/1 = 100.0%" in text
    assert "N/A (0/0)" in text  # strike/comparison unlabelled


def test_review_mixed_corpus_historical_denominators_exclude_synthetic():
    results = {
        "documents": [
            {"documentId": "real", "sanitizationState": "local-only", "coverage": "COMPLETE"},
            {"documentId": "redacted", "sanitizationState": "sanitized", "coverage": "LIMITED"},
            {"documentId": "synthetic", "sanitizationState": "synthetic", "coverage": "LIMITED"},
        ],
        "cases": [
            dict(_case("CONFIGURED", "CONFIGURED"), documentId="real"),
            dict(_case("CONFIGURED", "MISSING", coverage="LIMITED"), documentId="redacted"),
            dict(_case("MISSING", "CONFIGURED", coverage="LIMITED"), documentId="synthetic"),
        ],
    }
    historical = compute_metrics(results).as_dict()
    assert historical["presence"]["precision"]["display"] == "1/1 = 100.0%"
    assert historical["presence"]["recall"]["display"] == "1/2 = 50.0%"
    assert historical["coverage"]["limitedDocuments"]["display"] == "1/2 = 50.0%"
    synthetic = compute_metrics(results, cohort="synthetic").as_dict()
    assert synthetic["presence"]["precision"]["display"] == "0/1 = 0.0%"
    assert synthetic["coverage"]["limitedDocuments"]["display"] == "1/1 = 100.0%"


def test_review_partial_timing_groups_are_not_measured():
    for manual, assisted in (([600], []), ([], [120]), ([None, False, 0, -5, float("inf")], [120])):
        result = compute_metrics(_timing_result(manual, assisted)).as_dict()["reviewTime"]
        assert result["status"] == "NOT MEASURED"
        assert result["manualOnlySamples"] == (1 if manual == [600] else 0)
        assert result["toolAssistedSamples"] == len(assisted)
        assert result["changeSeconds"] is None
        assert result["changePercent"] is None


def test_review_timing_change_uses_group_medians():
    results = _timing_result([10, 20, 90], [4, 6])
    timing = compute_metrics(results).as_dict()["reviewTime"]
    assert timing["status"] == "MEASURED"
    assert timing["manualOnlySamples"] == 3
    assert timing["toolAssistedSamples"] == 2
    assert timing["manualOnlyMedianSeconds"] == 20
    assert timing["toolAssistedMedianSeconds"] == 5
    assert timing["changeSeconds"] == -15
    assert timing["changePercent"] == -75


def _timing_result(manual, assisted):
    return {
        "documents": [
            {"documentId": "trial", "sanitizationState": "local-only", "coverage": "COMPLETE"},
            {"documentId": "fixture", "sanitizationState": "synthetic", "coverage": "COMPLETE"},
        ],
        "reviewTiming": {
            "source": "human-review",
            "procedure": "recorded stopwatch trial",
            "samples": [
                {"documentId": "trial", "group": group, "seconds": seconds}
                for group, values in (("manual-only", manual), ("tool-assisted", assisted))
                for seconds in values
            ],
        },
    }


def test_historical_markdown_ignores_legacy_timing_from_synthetic_procedure():
    from validation.report import render_report

    results = _timing_result([], [])
    results["reviewTiming"] = {
        "manualOnlySeconds": [100, 200],
        "toolAssistedSeconds": [10, 20],
        "procedure": "synthetic tooling exercise",
    }
    report = render_report(results, compute_metrics(results))
    assert "NOT MEASURED" in report
    assert "source" in report.partition("## Review-time change")[2]


def test_historical_markdown_timing_checks_samples_and_source():
    from validation.report import render_report

    results = _timing_result([10, 20, 90], [4, 6])
    study = results["reviewTiming"]
    study["samples"] += [
        {"documentId": "fixture", "group": "manual-only", "seconds": 999},
        {"documentId": "unregistered", "group": "tool-assisted", "seconds": 900},
        {"documentId": "trial", "group": "setup", "seconds": 800},
    ]
    report = render_report(results, compute_metrics(results))
    assert "MEASURED (3 manual-only / 2 tool-assisted samples)" in report
    assert "Manual median: 20 s" in report and "Tool-assisted median: 5 s" in report
    assert "-15 s (-75.0%)" in report
    assert "3 sample(s) excluded" in report
    assert "document outside selected cohort (2)" in report
    assert "unknown timing group (1)" in report
    for sample in study["samples"]:
        if sample["group"] == "tool-assisted":
            sample["documentId"] = "fixture"
    report = render_report(results, compute_metrics(results))
    assert "NOT MEASURED" in report and "3 manual-only / 0 assisted" in report
    study["source"] = "synthetic"
    report = render_report(results, compute_metrics(results))
    assert "NOT MEASURED" in report and "0 manual-only / 0 assisted" in report


def test_historical_markdown_rejects_nonfinite_timing_change():
    import json

    from validation.report import render_report

    # Old unscoped arrays and document-linked samples describe the same extreme trial.
    results = _timing_result([1e-300], [1e300])
    results["reviewTiming"].update(manualOnlySeconds=[1e-300], toolAssistedSeconds=[1e300])
    metrics = compute_metrics(results)
    report = render_report(results, metrics)
    assert "NOT MEASURED" in report
    assert "non-finite" in report
    assert metrics.as_dict()["reviewTime"]["changePercent"] is None
    json.dumps(metrics.as_dict(), allow_nan=False)


def test_large_finite_medians_stay_finite_in_the_report():
    from validation.report import render_report

    results = _timing_result([1e308, 1e308], [5e307, 5e307])
    report = render_report(results, compute_metrics(results))
    assert "Manual median: 1e+308 s" in report
    assert "Tool-assisted median: 5e+307 s" in report
    assert "-5e+307 s (-50.0%)" in report


@pytest.mark.parametrize("second_source", ["local-only", "synthetic"])
def test_saved_report_rejects_duplicate_content_before_selecting_cohort(second_source):
    from validation.report import render_report

    digest = "ea" * 32
    records = [
        {"documentId": "one", "sanitizationState": "sanitized", "documentSha256": digest},
        {"documentId": "two", "sanitizationState": second_source, "documentSha256": digest},
    ]
    saved = {"metadata": {"validationSchemaVersion": 1}, "documents": records, "cases": []}
    prior_metrics = compute_metrics({**saved, "documents": records[:1]})
    for cohort in (None, "synthetic", "historical"):
        with pytest.raises(ValueError, match=f"duplicate DOCX content .*{digest}.*'one'.*'two'"):
            compute_metrics(saved, cohort=cohort)
    with pytest.raises(ValueError, match="duplicate DOCX content"):
        render_report(saved, prior_metrics)


def test_equal_subnormal_medians_report_zero_change():
    import json
    from math import ulp

    from validation.report import render_report

    unit = ulp(0.0)
    results = _timing_result([unit, 4 * unit], [2 * unit, 3 * unit])
    metrics = compute_metrics(results)
    timing = metrics.as_dict()["reviewTime"]
    assert timing["status"] == "MEASURED"
    assert timing["manualOnlyMedianSeconds"] == timing["toolAssistedMedianSeconds"] == 2 * unit
    assert timing["changeSeconds"] == timing["changePercent"] == 0
    assert "+0 s (+0.0%)" in render_report(results, metrics)
    json.dumps(metrics.as_dict(), allow_nan=False)


def test_render_rejects_duplicate_before_reading_cohort():
    from validation.report import render_report

    class Record(dict):
        def get(self, key, default=None):
            if key == "sanitizationState":
                pytest.fail("cohort read before duplicate rejection")
            return super().get(key, default)

    saved = {
        "metadata": {"validationSchemaVersion": 1},
        "documents": [
            Record(documentId="a", sanitizationState="local-only", documentSha256="ab" * 32),
            Record(documentId="legacy", sanitizationState="sanitized"),
            Record(documentId="b", sanitizationState="synthetic", documentSha256="ab" * 32),
        ],
    }
    prior = compute_metrics({"documents": []})
    with pytest.raises(ValueError, match="duplicate DOCX content .*'a'.*'b'"):
        render_report(saved, prior)


def test_render_duplicate_error_takes_precedence_over_synthetic_only():
    from validation.report import render_report

    records = [
        {"documentId": key, "sanitizationState": "synthetic", "documentSha256": "ba" * 32}
        for key in ("a", "b")
    ]
    saved = {"metadata": {"validationSchemaVersion": 1}, "documents": records}
    prior = compute_metrics({"documents": records[:1]})
    with pytest.raises(ValueError, match="duplicate DOCX content .*'a'.*'b'"):
        render_report(saved, prior)
    records[1]["documentSha256"] = "cd" * 32
    with pytest.raises(ValueError, match="purely synthetic"):
        render_report(saved, prior)


@pytest.mark.parametrize("recorded", [0, 1, 3])
def test_saved_report_retains_distinct_records_with_missing_digests(recorded):
    from validation.report import render_report

    records = [
        {"documentId": "a", "sanitizationState": "local-only", "coverage": "COMPLETE"},
        {"documentId": "b", "sanitizationState": "sanitized", "coverage": "LIMITED"},
        {"documentId": "c", "sanitizationState": "synthetic", "coverage": "COMPLETE"},
    ]
    for i, record in enumerate(records[:recorded]):
        record["documentSha256"] = f"{i:064x}"
    saved = {"metadata": {"validationSchemaVersion": 1}, "documents": records}
    historical = compute_metrics(saved)
    synthetic = compute_metrics(saved, cohort="synthetic")
    assert historical.as_dict()["coverage"]["limitedDocuments"]["display"] == "1/2 = 50.0%"
    assert synthetic.as_dict()["coverage"]["limitedDocuments"]["display"] == "0/1 = 0.0%"
    assert "Historical documents: 2" in render_report(saved, historical)
