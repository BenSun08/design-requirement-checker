# Design Requirement Checker

A local, offline desktop application that checks engineering `.docx`
documents (《设计开发要求》) against an engineer-maintained checklist
baseline and presents deterministic, evidence-backed results for human
engineering review.

## Status

The v0.1 internal demo milestone closed on 2026-09-23. The
[v1.0.0 First Stable Release](https://github.com/BenSun08/design-requirement-checker/releases/tag/v1.0.0)
preserves the single-baseline desktop release. Current source implements
market-scoped checklists and market administration. [PR #29](https://github.com/BenSun08/design-requirement-checker/pull/29)
merged the v2 candidate (Python package `2.0.0rc1`) into main.

Historical accuracy measurement (Task 6) and clean-machine, standard-user,
offline Windows deployment (Task 7) remain deferred. See the
[review matrix](docs/tasks.md#whole-repository-review-remediation) and
[validation evidence](docs/plan.md#6-validation-evidence-summary).

## What it does

- Import a local `.docx` (file dialog; source bytes are never modified).
- Select the market shared by document review and checklist management. Add,
  rename or retire local markets. Maintain each market’s checklist with
  code, name, detection phrase, aliases, expected description, category and
  notes; stable IDs survive restarts.
- Run deterministic verification: exact / normalized (conservative
  allowlist) / alias detection with full evidence retention.
- Classify each enabled item as 已配置 (CONFIGURED), 未配置 (MISSING),
  已划除 (STRUCK_OUT), or 待人工核查 (UNRESOLVED — uncertain
  evidence with status deliberately unset), with an independent
  expected-vs-actual description comparison (SAME / DIFFERENT / NOT_COMPARED).
- Review results in a Qt workspace with summary counts, priority ordering,
  filters, search, per-location comparisons, parameter conflict reminders
  and reconstructed source context.
- Save each market’s baseline atomically as local JSON with backup recovery.
  Switching markets retains the imported DOCX and clears the previous run.
- The checker shows a LIMITED notice for detected exclusions. Some Word
  structures still escape detection (see [current limitations](#current-limitations)).

## Quick start

Run from source (development machine, Python 3.13):

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m design_requirement_checker
```

On Windows, substitute `py -3.13 -m venv .venv` and
`.\.venv\Scripts\python.exe` for the interpreter paths.

Workflow: 当前市场 → 检查项管理 → save items → 导入 DOCX → 开始核查 →
review exceptions → inspect evidence and source context → decide.

For the packaged Windows artifact, extract the **whole**
`DesignRequirementChecker/` directory and launch
`DesignRequirementChecker.exe`; no Python installation is required or
intended for end users.

Saved checklists live in the per-user
`QStandardPaths.AppDataLocation/markets/<marketId>/baseline.json` and
`baseline.json.bak`. The local market catalog lives in
`markets/catalog/index.json`. Application replacement preserves those
folders. An existing root-level `baseline.json` and `baseline.json.bak`
remain available for explicit assignment to an unused market or for
downgrade. The v1 application reads only that root pair. Edits in a v2
market stay in its market pair.

The Git tag identifies source for a release. The Python package version
in `pyproject.toml` identifies this candidate as `2.0.0rc1`. The baseline JSON and market
catalog each use their own `schemaVersion = 1`. These four identifiers
serve independent purposes.

## Architecture

One local desktop process; boundaries are normative in
[docs/constitution.md](docs/constitution.md):

```text
PySide6 UI (ui/)
    ↓
Application (application.py)
    ↓
Domain (domain.py) + Matching (matching.py)
    ↑
DOCX Adapter (docx_adapter.py — the only python-docx/OOXML boundary)

Baseline Store (baseline_store.py — the only persistence boundary)
    ↓
Domain
```

`__main__.py` is the composition root. Import and verification run off the
UI thread on `QThread` workers with cooperative cancellation and stale-result
suppression.

## Development

```sh
.venv/bin/python -m pytest -q
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
.venv/bin/python -m mypy src
.venv/bin/python -m pip check
git diff --check
```

GitHub Actions CI runs these checks on `macos-latest` and `windows-latest`
with Python 3.13. Debug by selecting the `.venv` interpreter in VS Code /
Cursor and launching the `design_requirement_checker` module
(`.vscode/launch.json` is shared and interpreter-path-free).

macOS and Windows are development and CI platforms; the production runtime
target is Windows 10/11 x64 only.

## Offline Windows development setup

End users should use the packaged Windows `.exe`. For development on an offline
Windows PC, manually run the `Build Windows offline development bundle` GitHub
Actions workflow and download its artifact. Transfer it with the matching
repository source and an official Python 3.13 x64 installer to the offline PC,
then follow `README-OFFLINE-INSTALL.txt` in the bundle. It supports development,
tests, quality checks, running from source, and local Windows PyInstaller
packaging. Copy the entire resulting `DesignRequirementChecker/` directory
when transferring the packaged application.

## Offline repository study pack

In GitHub, open **Actions → Build Repository Study Pack → Run workflow**.
When it finishes, download the single
`DesignRequirementChecker-repository-study-pack` artifact ZIP. Transfer that
ZIP from your phone through WeCom / 企业微信, extract the whole ZIP on the
company PC, and open `repository-study-pack/index.html`.

The generated pack is fully static and intended for offline company PCs:
no Internet, Python, Node.js, LLM/API key, browser extension or local server
is needed after extraction. It includes source-grounded guides, rendered
SVG diagrams, exercises and offline source references for the selected commit.
For a local build, a custom `--output` basename supplies the extracted folder
and ZIP name. The builder refuses to replace an existing archive.

The committed [.ua graph](.ua/meta.json) describes historical source commit
`91d4a2138387418e327e66f555b333c905af85af` (2026-11-04). The study pack
builds its source shelf and diagrams from the current checkout.

## Windows build

Windows artifacts are built **on Windows** via the manually triggered
`build-windows.yml` workflow (no macOS-to-Windows cross-compilation). The
package is a PyInstaller **onedir** bundle (`console=False`) carrying its own
Python 3.13, Qt and native runtime: end users need no Python, Qt, pip,
administrator privileges or network access. The company's existing Python 3.8
installation remains untouched.

Source CI, Windows onedir packaging, artifact inspection, native GUI
acceptance and Task 7 deployment each have their own evidence. See
[the validation record](docs/plan.md#6-validation-evidence-summary).

## Documentation

Canonical project documentation (English; authority order
constitution > spec > plan > tasks):

- [docs/constitution.md](docs/constitution.md) — non-negotiable engineering
  principles, architecture boundaries, domain invariants and governance.
- [docs/spec.md](docs/spec.md) — product specification: requirements, domain
  semantics, UX behavior, current limitations and future features.
- [docs/plan.md](docs/plan.md) — engineering plan: stack, key decisions,
  completed milestones, validation evidence and roadmap.
- [docs/tasks.md](docs/tasks.md) — actionable work list: completed, deferred
  and backlog items with ready/done definitions.

[AGENTS.md](AGENTS.md) is the operating manual for AI coding agents.

The [v0.1 prototype](prototype/index.html) and the
[multi-market prototype](prototype/multi-market/index.html) preserve the
historical browser interactions and use sample data.

## Current limitations

- No measured historical accuracy (no independently labelled corpus supplied).
- No formal clean-machine / no-admin / offline Windows deployment matrix.
- No drag-and-drop import (file dialog only); no report export.
- No fuzzy, semantic or LLM matching (deterministic rules only, by design).
- Whole-cell joining is limited to the paragraphs of one reliably associated
  GN description cell. Other source spans remain inside their paragraph.
- The checker skips inline custom XML, embedded objects and Word
  compatibility alternatives. It marks coverage LIMITED and keeps matches
  on opposite sides separate. Review the skipped content in Word, even
  when one alternative contains ordinary text.
- Even with COMPLETE coverage, check Word symbols and custom XML around
  paragraphs, rows or cells in the original document. Symbols can join
  unrelated text into a match. Wrapped content can be missed and later
  table locations can shift. See the [open findings](docs/tasks.md#open-docx-findings).
- No automatic engineering approval — a human reviewer decides.

Full list in [docs/spec.md §13](docs/spec.md); backlog in
[docs/tasks.md](docs/tasks.md).
