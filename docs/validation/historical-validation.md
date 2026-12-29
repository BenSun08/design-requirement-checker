# Task 6 — Historical Validation

**Deferred by the owner.** Historical accuracy remains unmeasured. Begin
only with explicit owner authorization and an independently labelled
historical corpus. See [deferred work](../tasks.md) and the
[release-readiness proposal](release-readiness-proposal.md).

The [evaluation tooling](../../validation/) compares deterministic checker
predictions with independent labels. The product under `src/` must never
import the evaluator. For routine development, use
[synthetic fixtures](fixtures.md) and the harness tests.

## Independent ground truth

Required workflow:

```text
historical/sanitized DOCX
    ↓  human reads the document, decides the truth WITHOUT running the checker
independent ground-truth label (validation/corpus-local/labels/<doc-id>.json)
    ↓
run current checker (production application path)
    ↓
prediction
    ↓
compare (scripts/run_historical_validation.py)
```

Forbidden workflow:

```text
run checker → inspect result → copy result into expected label
```

Copying checker output into labels creates circular validation: the checker
would be graded against itself and the measurement would be meaningless.
Every label must be established by a human (or an approved independent
process) reading the source document.

Synthetic cases exercise implementation behavior only. Mark synthetic
documents with `"sanitizationState": "synthetic"`. Synthetic cases stay
outside the historical cohort even when included in fixture diagnostics.
Record `exclusionReason` on any item with `"includeInMetrics": false`.

## Layout

All paths below start at the repository root. Inside the manifest, file
paths are relative to the manifest directory. The
[manifest example](../../validation/manifest.example.json) and
[label example](../../validation/labels/example.json) illustrate the schema.
They have no source document or independent measurements.

```text
docs/validation/
  historical-validation.md        this guide
  fixtures.md                     synthetic test cases
  release-readiness-proposal.md   proposed thresholds awaiting owner review
validation/
  schema.py                       versioned ground-truth contract and parser
  harness.py                      production checker invocation and comparison
  metrics.py                      cohort selection and scoring
  report.py                       Markdown rendering
  manifest.example.json           template only
  labels/example.json             template only
  manifest.json                   local working manifest
  corpus-local/                   local DOCX, baseline and working labels
  reports/latest-results.json     local CLI output
scripts/
  run_historical_validation.py
tests/
  test_validation_manifest.py
  test_validation_harness.py
  test_validation_metrics.py
```

## Anonymization and storage

- Keep all source documents, frozen baselines, working manifests, labels,
  timing records and reports private and outside version control. Use the
  ignored local paths above or an approved private directory. Only synthetic
  examples may enter public tests or documentation.
- Use stable anonymous IDs (`hist-001`, `hist-002`) in manifests and labels.
  Never record customer names, order numbers, VINs or personal information.
- Refer to cases by `documentId / itemId` in reports. Omit confidential
  source text.

The CLI protects the manifest, labels, DOCX and both baseline paths from
report output collisions, including an unused backup. Missing baseline
paths reserve case variants and canonically equivalent Unicode spellings
of their filenames in the same directory.
A successful run replaces the report atomically. Machine-readable results
carry the loaded baseline role and hash, DOCX and label hashes, the
manifest hash, and checker source provenance. A recovered backup is
reported as the source of the run. `baselineSource.path` is relative to the
manifest directory and uses forward slashes on every platform.

## Schema (schemaVersion 1)

Result tokens are uppercase and stable. Presentation labels never enter metric logic.

Manifest (`manifest.json` / `manifest.example.json`):

| Field | Meaning |
|---|---|
| `schemaVersion` | must be `1` |
| `baselineFile` | production baseline JSON (same format as `baseline_store.py`), path relative to the manifest |
| `documents[]` | `documentId`, `documentFile`, `labelsFile`, optional `notes` |

Per-document labels (`corpus-local/labels/<document-id>.json`):

| Field | Meaning |
|---|---|
| `schemaVersion` | must be `1` |
| `documentId` | anonymous ID, must match the manifest entry |
| `documentFile` | DOCX path relative to the manifest, identifying the same file as the manifest entry |
| `documentSha256` | Lowercase SHA-256 of the exact DOCX bytes independently labelled. Required for evaluation. The example omits it because it has no source document. |
| `labelledBy` | provenance of the independent labels (person/process, never the checker) |
| `sanitizationState` | `sanitized` / `synthetic` / `local-only` |
| `labels[]` | one entry per (document, CheckItem) pair — see below |

Per-item label:

| Field | Tokens / rule |
|---|---|
| `itemId` | stable CheckItem id from the baseline |
| `expectedResolution` | `RESOLVED` / `UNRESOLVED` |
| `expectedStatus` | `CONFIGURED` / `MISSING` / `STRUCK_OUT`; required iff resolution is `RESOLVED`, forbidden iff `UNRESOLVED` |
| `expectedComparison` | optional `SAME` / `DIFFERENT` / `NOT_COMPARED`; omit when not independently labelable |
| `expectedStrike` | optional `NONE` / `FULL` / `PARTIAL` / `UNKNOWN` |
| `expectedCoverage` | optional `COMPLETE` / `LIMITED` |
| `includeInMetrics` | boolean, default `true`; `false` requires `exclusionReason` |
| `exclusionReason` | required when excluded from metrics |
| `notes` | rationale; free text (Unicode allowed) |

`schema.py` rejects: unknown tokens, `UNRESOLVED` + status, `RESOLVED` without
status, missing identities, exclusion without reason, duplicate `itemId`
inside one document, duplicate `(documentId, itemId)` across the manifest,
manifest/labels `documentId` disagreement, and unsupported schema versions.
It validates ground truth independently — production `CheckResult`
constructors are not used as the label validator.

## Preparing an authorized corpus

1. Obtain approved historical `设计开发要求` DOCX files.
2. **Sanitize** each document (or keep it local-only):
   - remove/replace customer names, order numbers, vehicle VINs, project
     codes and personal information;
   - keep the engineering wording, tables and strike formatting intact —
     that is what is being validated;
   - if the document cannot be safely sanitized, place it in
     `validation/corpus-local/` (gitignored) and set
     `"sanitizationState": "local-only"`; never commit it.
3. Assign stable anonymous IDs (`hist-001`, `hist-002`, …) and copy the
   sanitized files to `validation/corpus-local/` (or an approved location).
4. Freeze the saved baseline for the intended market. In the desktop app,
   save the market's checklist, record its market ID and close all instances
   before taking the copy. Find the market ID in
   `<AppDataLocation>/markets/catalog/index.json` and copy the original bytes
   from `<AppDataLocation>/markets/<marketId>/baseline.json` and, if needed
   for recovery, its adjacent `baseline.json.bak` into an isolated corpus
   directory. Confirm the intended saved copy and set `baselineFile` to
   its primary filename in the corpus. Record the market ID and baseline ID
   in the manifest notes. The report identifies whether the copied backup
   supplied the data. Keep the source and frozen copies intact while
   labelling. The root `baseline.json` is the legacy single-baseline file.
5. A human reviewer — who has not looked at checker output — fills
   `validation/corpus-local/labels/<id>.json` per the schema above:
   - hash the final DOCX bytes and record the digest in `documentSha256`;
   - label every (document, item) pair that can be judged from the document;
   - include ambiguous and unsupported cases; anything not safely labelable
     gets `includeInMetrics: false` with an explicit `exclusionReason`;
   - record in `labelledBy` who/what produced the labels;
   - aim to cover CONFIGURED / MISSING / STRUCK_OUT / UNRESOLVED, SAME /
     DIFFERENT descriptions, partial/unknown/mixed strike, conflicting
     parameters, alias and NORMALIZED matches, and LIMITED coverage with
     unsupported OOXML structures — but only as actually present in the
     historical documents; never force categories.
6. Create `validation/manifest.json` from the manifest template. Replace
   example paths with the actual relative paths, including
   `corpus-local/labels/<id>.json` for each document's `labelsFile`.
7. Run the evaluator from the repository root. Review the local JSON and
   classify each discrepancy as EXTRACTION, MATCHING, NORMALIZATION,
   CONFIGURATION, POLICY, UNSUPPORTED_SCOPE or LABEL_ERROR. Record counts,
   denominators, exclusions and failures privately.

## Running the evaluator

Use the project Python environment after the corpus and authorization are
available. The command writes the local machine-readable result.

```sh
python scripts/run_historical_validation.py validation/manifest.json --out validation/reports/latest-results.json
```

The harness calls the production `import_document` and `verify_document`
functions. A successful exit indicates a completed run. The CLI does not
apply release thresholds or generate a Markdown report.

### Metric scopes

The report's historical cohort includes only `local-only` and `sanitized`
documents and their labelled cases. Use `compute_metrics(results,
cohort="synthetic")` for fixture diagnostics isolated from history.
The CLI rejects repeated DOCX byte digests across all manifest IDs and cohorts.
Metric calculation and Markdown rendering check the recorded digests in saved
reports before selecting a cohort. Older schema 1 records without a digest
remain in their original cohort. Content uniqueness cannot be established
for those records.
Document coverage rates count each historical document once, including
documents with excluded item labels. A labelled coverage difference is
also included in case correctness and the discrepancy table.

Strike accuracy scores one labelled document-item pair. The machine report
lists requirement locations and their observed strike coverage. Ambiguous
identity hits, including shared GN heading locators, remain visible with
`ambiguous: true` and do not contribute to the score. Shared heading rows
add `sharedHeading: true` and the original half-open `matchedSpan` alongside
`requirementSpan`. Two items may claim disjoint terms in the same heading.
Repeated fields at the same hit and requirement span appear once.
A configured occurrence can still be `PARTIAL`. Use
`UNKNOWN` if any contributing span is unknown. Use `PARTIAL` for a partially
struck occurrence or mixed active and struck locations. Uniform locations
retain their common coverage. Heading locators and redundant overlap hits
do not stand in for requirement locations.

### Review timing

The CLI does not collect review durations. To render timing, add a
`reviewTiming` object to a local copy of the machine result before calling
`compute_metrics` and `render_report`. Each sample identifies a document in
that run, the review group, and elapsed seconds from an independently
recorded human review. The following invented example shows the input shape.

```json
{
  "reviewTiming": {
    "source": "human-review",
    "procedure": "Stopwatch from opening the document until review is recorded.",
    "samples": [
      {"documentId": "hist-001", "group": "manual-only", "seconds": 180},
      {"documentId": "hist-002", "group": "tool-assisted", "seconds": 130}
    ]
  }
}
```

The historical report uses samples for documents labelled `local-only` or
`sanitized`. It counts exclusions for unknown or out-of-cohort documents,
unknown groups, invalid records and durations. Durations must be positive
finite JSON numbers representable as floats. Both groups need at least one
eligible sample. The report gives sample counts, medians and the assisted
median minus the manual median in seconds and as a percentage of the manual
median. The calculation uses the exact numeric midpoints of the recorded
samples and rounds each output when producing JSON numbers.
Missing provenance, legacy unlinked duration arrays, incomplete
groups and a non-finite derived percentage result in `NOT MEASURED`.
