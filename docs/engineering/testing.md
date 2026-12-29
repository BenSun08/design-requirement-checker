# Testing and verification

Use [the project interpreter](development.md#set-up-once) at the checkout root.
Run the smallest relevant check first, then the full gates before delivery.

| Command | Coverage |
| --- | --- |
| `python scripts/verify.py doctor` | Interpreter, Git, pins, installed dependencies and Qt startup |
| `python scripts/verify.py docs` | Documentation structure, local links, study content and builder contracts |
| `python scripts/verify.py test tests/test_ui.py -k market` | Pytest selectors and flags after `test`. Omit arguments for all tests |
| `python scripts/verify.py quality` | Static checks, installed dependencies and whitespace |
| `python scripts/verify.py all --base origin/main` | Full pytest and every quality gate, including on a test failure |

The tool returns nonzero on failure. The default base is `origin/main`.
For a different target use a local ref or SHA with shared history. If the
base is missing, fetch the intended history or supply the verified ref.
A missing comparison fails the gate. Whitespace checks cover tracked,
staged and committed changes. Review new files explicitly before staging.
To troubleshoot, run individual commands with the same interpreter.

```sh
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
python -m mypy src
python -m pip check
git diff --check
git diff --cached --check
git diff --check origin/main...HEAD
```

## Choose coverage

- Start with the [module map](../../AGENTS.md#choose-a-route). Exercise both
  sides of every changed boundary and assert independent expected outcomes.
  For example, verify adapter changes through a real synthetic DOCX and
  application call as well as focused block assertions.
- Use [synthetic fixtures](../validation/fixtures.md) and temporary stores.
  The runner requests offscreen Qt and a temporary home and data directories
  for pytest. Native Windows known folders can ignore environment overrides.
  Inject temporary paths into storage and startup tests even under the runner.
- For workers use events, controlled callbacks, deterministic fakes and
  explicit Qt event delivery. Assert lifecycle state and stale completions
  instead of sleeping. For layout or interaction changes record platform,
  DPI, window size, inputs and observed behavior separately from offscreen tests.
- For performance use [matched measurements](../plans/ux-performance.md#evidence-and-measurement).
  Record both revisions, exclusions and failures. S6 is historical probe
  code. Keep timing thresholds out of ordinary CI.
- For evaluator changes run `python scripts/verify.py test tests/test_validation_*.py`
  in a shell with glob expansion, or use `python scripts/verify.py test -k validation`.
  Only synthetic inputs belong in tests. Read the
  [measurement procedure](../validation/historical-validation.md) before corpus work.
- For study pack changes run the docs checks, then reproduce the
  [manual workflow](../../.github/workflows/build-repository-study-pack.yml)
  in an isolated build environment. Follow [the build notes](../plan.md#offline-repository-study-tooling).
  Check the ZIP after extraction, including offline browser navigation.
  Markdown source checks alone cannot validate rendered output.

CI exercises Python 3.13 on macOS and Windows. Report local results and
both platform jobs separately. Record failures with exact selectors and
reproduce suspected pre-existing issues on the unchanged base. Preserve
assertions and disclose remaining gaps in [review](review.md).
