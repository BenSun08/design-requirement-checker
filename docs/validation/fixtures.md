# Synthetic test fixtures

Use [the fixture factory](../../tests/fixture_factory.py) to create DOCX
cases in pytest's `tmp_path`. For example, `build_normal` exercises split
runs and whitespace. `build_table` includes multiple paragraphs in one
cell. Use a small, documented OOXML patch only when the public python-docx
API cannot express the case.

Write expectations independently of checker output. Assert original text,
source coordinates, formatting, unsupported content and uncertainty in
[adapter tests](../../tests/test_docx_adapter.py). Isolate matching rules
with domain values in [matching tests](../../tests/test_matching.py).
[Harness tests](../../tests/test_validation_harness.py) assemble a synthetic
corpus, baseline, manifest and labels in a temporary directory.

From the repository root with the project Python environment active, run

```sh
python -m pytest -q tests/test_docx_adapter.py tests/test_matching.py tests/test_validation_harness.py
```

Keep fixtures synthetic. Never commit private documents, real labels or
evaluation reports. Synthetic results do not establish historical accuracy.
See [historical validation](historical-validation.md) for the independent
evidence and owner authorization required by Task 6.
