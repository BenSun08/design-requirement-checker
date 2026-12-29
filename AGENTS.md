# Working on Design Requirement Checker

This is an offline PySide6 desktop application for deterministic review of
engineering DOCX requirements. Work only on the requested outcome. Keep
review and preview requests read-only. Preserve confidential data and
unrelated work. Use synthetic examples.

## Start small

1. Inspect the working tree, branch and task. Check the
   [active queue](docs/tasks.md#active-work) for scope and prerequisites.
2. Read the relevant route below, nearby code, tests and any more specific
   instructions. Expand into other sections only when the change crosses
   their boundaries. History is optional evidence.
3. Define acceptance and a focused regression, state the approach briefly,
   then follow the workflow for the requested type of work.

Resolve conflicts in this order, with each topic owned once.

1. [Constitution](docs/constitution.md) governs invariants, scope and authority.
2. [Specification](docs/spec.md) defines product behavior and limitations.
3. [Engineering plan](docs/plan.md) records architecture and decisions.
4. [Tasks](docs/tasks.md) owns sequencing, readiness and completion.

The [README](README.md) is the bilingual landing page. Keep canonical and
supporting guidance in English. Use the [documentation map](docs/engineering/development.md#where-documentation-belongs)
when adding or moving material. Update the owner and links together.

## Choose a route

Paths below are relative to `src/design_requirement_checker/` and `tests/`.
For cross-module work check [architecture](docs/constitution.md#4-architectural-boundaries).

| Change | Read | Start with implementation and tests |
| --- | --- | --- |
| Status, evidence or comparison | [Domain](docs/constitution.md#5-domain-invariants), [model](docs/spec.md#5-domain-model) | `domain.py`, `test_domain.py` |
| Matching | [Rules](docs/constitution.md#7-deterministic-matching-principles), [semantics](docs/spec.md#6-matching-semantics) | `matching.py`, `test_matching.py`, GN and omission tests |
| Word ingestion | [OOXML](docs/constitution.md#6-docx--ooxml-principles), [coverage](docs/spec.md#7-document-ingestion-scope) | `docx_adapter.py`, `test_docx_adapter.py`, `fixture_factory.py` |
| Use cases and startup | [Architecture](docs/plan.md#3-architecture), [recovery](docs/spec.md#11-error--recovery-behavior) | `application.py`, `__main__.py`, `test_application.py`, `test_startup.py` |
| Review, workers and editing | [Concurrency](docs/constitution.md#8-ui-and-concurrency-principles), [UX](docs/spec.md#8-review-workspace-ux), [checklists](docs/spec.md#9-baseline-management) | `ui/`, `test_ui.py`, `test_checklist_ui.py` |
| Market data and recovery | [Persistence](docs/constitution.md#9-persistence-principles), [F11](docs/plan.md#f110-upgrade-and-recovery-decision), [F12](docs/plan.md#f12-desktop-persistence-design) | `baseline_store.py`, `test_baseline_store.py`, startup and application tests |
| UX and performance | [Work packages](docs/plans/ux-performance.md) | Follow the selected ID and its measurement protocol |
| Documentation and study pack | [Placement](docs/engineering/development.md#where-documentation-belongs), [build](docs/plan.md#offline-repository-study-tooling) | `test_docs.py`, `test_study_pack.py` |
| Evaluation tooling | [Fixture rules](docs/validation/fixtures.md), [procedure](docs/validation/historical-validation.md) | `validation/` at the root, `test_validation_*.py` |
| Windows packaging | [Release strategy](docs/plan.md#9-release-strategy) | `packaging/windows/` at the root, `test_build_windows_workflow.py` |

## Implement and verify

- [Set up](docs/engineering/development.md) Python 3.13 and use the project
  interpreter. Run `python scripts/verify.py doctor`.
- [Prepare a bounded branch](docs/engineering/delivery.md#start-a-branch)
  from current green main. Check prerequisites and existing work first.
- [Test](docs/engineering/testing.md) with independent expectations.
  Use `python scripts/verify.py docs` for guidance and `python scripts/verify.py test tests/test_ui.py`
  for a focused suite. Finish with `python scripts/verify.py all`.
- [Review the actual diff](docs/engineering/review.md). Update affected
  documentation and verify new files, tests and all failure paths.
- For authorized implementation, [deliver](docs/engineering/delivery.md)
  focused commits, push the task branch, open or update a PR, resolve CI
  and feedback, explicitly merge once eligible and confirm main CI.
  Respect narrower user instructions and [change governance](docs/constitution.md#12-change-governance-rules).

## Boundaries and reporting

Preserve source bytes, all evidence, uncertainty, deterministic rules,
GUI-thread ownership, cancellation, stale-result protection and atomic
market recovery. Keep real documents, baselines, labels, reports and
credentials local. The browser prototypes are historical references.

Check [scope](docs/constitution.md#11-scope-control-rules) before expanding
behavior. Task 6 measurement, Task 7 deployment and V0.2 features require
explicit approval. A plan alone does not authorize implementation. Never
auto-merge, bypass protections, publish a release or take destructive action
under ordinary delivery authority. Check deployment triggers before pushes
and merges.

Report changes, commit IDs, PR, local gates, both platform jobs, post-merge
CI and remaining risks. Distinguish synthetic checks, manual observations,
packaging and deployment. Record unrun work and failures accurately.
