# Local development

Start at the repository root with Git and CPython 3.13. Use a project
virtual environment. Keep company Python 3.8, system PATH and user data
untouched. Direct runtime and development pins live in [pyproject.toml](../../pyproject.toml).
Transitive packages can vary by OS. Keep build tools out of the app.

## Set up once

macOS or a compatible POSIX shell

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python scripts/verify.py doctor
```

Windows PowerShell

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe scripts/verify.py doctor
```

If the host lacks ensurepip and uv is available, use
`uv venv --python 3.13 --seed .venv` for the creation step in a fresh
directory. Reuse an existing compatible environment. For an isolated PC
follow the [offline Windows instructions](../../README.md#offline-windows-development-setup)
with a bundle matching the checkout.

In the guides, `python` means the selected environment's interpreter.
Use the explicit path above or activate the environment first. The
[verification tool](../../scripts/verify.py) runs subprocesses from the
repository root with the same interpreter. It never installs packages.
Doctor checks the Python version, Git checkout, direct dependency pins,
pip consistency, app imports and offscreen Qt initialization. If Qt fails
to load, check OS libraries and the PySide6 installation before changing tests.
GitHub access is separate and unnecessary for local checks.

## Find the change

Inspect `git status --short --branch`, remotes and the relevant diff. Follow
[branch preparation](delivery.md#start-a-branch) before implementation. Use
[the task map](../../AGENTS.md#choose-a-route) to find the smallest relevant
spec, invariants, production boundary and tests. Read the callers and error
paths. Run the focused suite before changing behavior. Define a failing
regression or an independently verifiable acceptance case, implement the
smallest coherent slice and [test it](testing.md).

For interactive work run `python -m design_requirement_checker` in a
disposable OS profile with synthetic data. This uses native application
storage. Never run against an engineer's live checklist for tests. The
shared [debug launch](../../.vscode/launch.json) uses the editor's selected interpreter.

## Where documentation belongs

Keep the canonical [authority order](../constitution.md#2-source-of-truth-hierarchy).
Route each fact to one owner and link from other pages. Preserve the bilingual
README and maintain project guidance in English. Obtain owner approval
before introducing a documentation generator or a new documentation dependency.

| Material | Location |
| --- | --- |
| Invariants, product behavior, technical decisions, task state | The four existing files directly in `docs/` |
| Ordered implementation steps and acceptance per topic | [plans](../plans/) |
| Setup, tests, review and delivery | [engineering](./) |
| Revision-specific results, closed checklists, review matrices | [history](../history/) |
| Corpus procedure, fixture policy and release criteria | [validation](../validation/) |
| Authored offline lessons | [study-pack](../study-pack/) |

Keep executable tools under `scripts/`, tests under `tests/`, and evaluation
code and synthetic templates under `validation/`. The study builder uses a
fixed source allowlist. Review it when moving references. Keep generated
bundles, scratch reports, customer files and labels outside version control.
When closing a plan, retain its acceptance evidence by revision, move
historical detail to the archive and update inbound links together.
