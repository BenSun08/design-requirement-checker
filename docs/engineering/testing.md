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
  Use the [synthetic runner](#synthetic-benchmarks) for production paths.
  Keep timing thresholds out of ordinary CI.
- For evaluator changes run `python scripts/verify.py test tests/test_validation_*.py`
  in a shell with glob expansion, or use `python scripts/verify.py test -k validation`.
  Only synthetic inputs belong in tests. Read the
  [measurement procedure](../validation/historical-validation.md) before corpus work.
- For study pack changes run the docs checks, then reproduce the
  [manual workflow](../../.github/workflows/build-repository-study-pack.yml)
  in an isolated build environment. Follow [the build notes](../plan.md#offline-repository-study-tooling).
  Check the ZIP after extraction, including offline browser navigation.
  When testing the hosted build, also extract the downloaded artifact
  into a fresh directory. For example, if extracted into `review`, run
  `python scripts/build_study_pack.py --validate-only --output review/repository-study-pack`.
  Confirm its file count matches `validation.files` in `repository-info.json`.
  The upload service skips hidden paths. Keep workflow listings visible
  and preserve their original repository paths in the source map.

CI exercises Python 3.13 on macOS and Windows. Report local results and
both platform jobs separately. Record failures with exact selectors and
reproduce suspected pre-existing issues on the unchanged base. Preserve
assertions and disclose remaining gaps in [review](review.md).

## Synthetic benchmarks

Use the [benchmark runner](../../scripts/benchmark.py) in the development
environment with trusted, committed code. Keep the host idle. Use a new output
directory for each run. A first run on one revision and a paired comparison
of the result list use these commands.

```sh
python scripts/benchmark.py --output benchmark-results/baseline
python scripts/benchmark.py --base origin/main --group results --output benchmark-results/paired
```

Choose a base that predates the change. The runner reads production sources
from Git for both revisions. The runner and the input generator come from
the current checkout. Keep them fixed. A dirty `src/` tree is rejected.
Only use a trusted base because its application code runs locally.
Use `--group parse|verify|results|toggle|occurrence` or `--cases` followed
by names from `--help`. For a smoke check use `--iterations 1`. Fewer than
20 samples cannot support a performance claim.

- Each case and revision has its own process. Input generation, ZIP
  timestamp normalization, UI setup and verification of outputs are outside
  the timed operation. Parsing uses in-memory bytes. Verification uses
  prebuilt domain blocks and a fresh cancellation event. The S6 probe
  supplies synthetic inputs. All measured code runs on production paths.
- Qt defaults to offscreen at 1440 × 900. Apply the app style, use the UK
  market and drain Qt events and deferred deletions three times per action.
  Search alternates full and ten-row results, starting with full after warmup.
  Review both directions in the raw samples. These times exclude physical
  display latency.
- `environment.json` records the command, host, pins, commits, runner hashes
  and exclusions. Each case records raw milliseconds, median, nearest-rank
  p95 and a fresh process peak in bytes. The peak includes setup, one warmup,
  two actions and native allocations. Compare peak process memory on the
  same OS.
- A mismatch in input bytes or domain values, verification output, parsed
  document or Qt environment fails the comparison. UI checks additionally
  assert row counts, toggle state or selected evidence. Review functional
  tests and visual checks independently. Negative percentage changes mean a
  reduction. Investigate p95 and memory increases before drawing conclusions.

For a paired Windows run select [Compare synthetic benchmarks on Windows](../../.github/workflows/benchmark-windows.yml)
on the candidate ref. Supply the full trusted ancestor SHA and one group.
Inspect both the job log and the JSON artifact. Offscreen Windows measurements
do not establish native display latency, deployment or historical accuracy.
Record both revisions, samples, failures, exclusions and unresolved gaps in
the PR. Keep local reports out of Git.

### Matching profiles

The `verify` group times 800 blocks × 60 items without aliases and
3,000 × 100 with zero or two aliases, each with two hits per item.
The `verify-gn` stress case has 3,000 blocks, 100 distinct GN headings
and one description repeated in all 100 tables. Each item has two identity hits, one linked
cell and 100 independent description hits. Check the reported
`evidence_count` separately from the number of scans. The paired runner
rejects different evidence counts or full output hashes.

For attribution, run this Python snippet from the checkout root with
the project interpreter. Each case warms once and profiles one call.
Use the same fixture generator for both source revisions. Use unprofiled
paired timings for performance claims.

```python
import sys
from cProfile import Profile
from pstats import Stats
from threading import Event

sys.path.insert(0, "tests")
from design_requirement_checker.application import verify_document
from scripts.benchmark_cases import CASES, check_results, scale_fixture

for name in ("verify-3000", "verify-aliases", "verify-gn"):
    case = CASES[name]
    document, items = scale_fixture(case)
    reference = verify_document(document, items, Event().is_set)
    check_results(case, reference)
    profile = Profile()
    measured = profile.runcall(verify_document, document, items, Event().is_set)
    assert measured == reference
    print(name, sum(len(r.evidence) for r in measured.results))
    Stats(profile).sort_stats("cumulative").print_stats("matching.py|method 'find'")
```

Compare candidate collection, segmented search (`_find_all`), block and
table association, and classification. Cumulative times overlap. The
membership test for absent terms is included in candidate collection.
A positive check still requires segmented search across visible text.
Every case with 3,000 blocks and 100 items has 303,201 cancellation checks.

## Synthetic review layouts

For a visual check of the current revision, choose the same manual Windows
workflow with group `layout` and a trusted ancestor SHA. This runs
[review_layout.py](../../scripts/review_layout.py) with the Windows Qt
platform plugin at scale factors 1 and 1.25, without running timings.
The review window renders as a child of a hidden host so Windows does not
constrain its client area to the size of the virtual desktop. This checks
the Qt layout and excludes the operating system window frame.
Inspect the logged device pixel ratio and logical dimensions and the PNG
artifact for each scale. Check market alignment, readable detail, visible
actions and warning access at 1024 × 600 and 1440 × 900 for zero, two and
six warnings. A hosted widget render cannot verify a physical monitor.

Locally run `python scripts/review_layout.py --output screenshots/100`
in a fresh process for each scale with a new output directory. Set
`QT_SCALE_FACTOR` before startup. For headless Linux set
`QT_QPA_PLATFORM=offscreen`. This captures only widgets built from the
synthetic fixture and an in-memory market. Keep all output local or in the
manual workflow's temporary artifact.
