# Repository map

Read responsibilities before directories. The source shelf below is an offline,
line-numbered representation of selected text files, each included once. It is
not an executable distribution or a second repository archive.

| Area | What to look for |
|---|---|
| `docs/constitution.md` | Architectural boundaries and invariants; highest authority |
| `docs/spec.md` | Status semantics, supported scope, UX and future features |
| `docs/plan.md` | Implementation decisions and verification strategy |
| `docs/tasks.md` | Current, blocked and deferred work |
| `docs/history/` | Earlier milestones, verification records, market workflows and review remediation |
| `docs/validation/` | Fixture guidance, historical validation procedure and proposed thresholds |
| `docs/study-pack/` | Reviewed articles for these six sections |
| `src/design_requirement_checker/` | The actual desktop implementation |
| `tests/` | Independent expected outcomes and deterministic fixture construction |
| `validation/` | Evaluation code, example manifest and example labels |
| `.github/workflows/` | Source CI, Windows packaging, offline development bundle, study pack |
| `packaging/` | Windows PyInstaller build configuration, separate from this pack |
| `prototype/` | Historical browser UX reference, not production behavior |
| `.ua/` | Existing analysis metadata, not application authority or a runtime dependency |
| `scripts/study_pack/` | Build-only graph, rendering and offline validation tools |

Start at [[AGENTS.md]] for the repository workflow. Product authority follows
constitution → spec → plan → tasks. Use the history files to trace decisions
and check current behavior against the implementation and tests.

The article links target the generated HTML pages and SVG diagrams. The
builder resolves source references to the selected listings below. Only
the reviewed articles and selected files enter the offline pack.

[Markdown map](repository-map.md) is also included. The rendered page below
provides direct links suitable for a browser with no Markdown viewer.
