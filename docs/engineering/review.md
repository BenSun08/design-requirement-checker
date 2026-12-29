# Review a change

A review-only request stays read-only. Inspect the requested revision, its
merge base, changed files and relevant callers. Lead with defects in
severity order, locations, impact, a reproduction and the smallest remedy.
If no defects were found, report that and any coverage gaps. Do not post,
approve, push or merge for a review-only request.

## Before requesting or accepting a merge

Inspect `git diff --stat origin/main...HEAD`, the actual patch and the
uncommitted and staged diffs. Check new and ignored files for leaks.
Follow changed paths across boundaries and challenge the tests. Green CI
alone cannot establish intended behavior. Pick the relevant probes.

| Area | Check |
| --- | --- |
| Domain and matching | Independent labels, normalization offsets, contradictions, deterministic order, missing evidence and cancellation |
| DOCX | Unchanged input bytes, raw spans, unknown formatting, coverage and unsupported structures |
| Qt and workers | GUI ownership, draft and result invalidation, late completion, close during work, thread retirement and reachable error actions |
| Storage | Failure at each write, replace and recovery phase, races, legacy bytes, rollback and unsupported schemas |
| Tooling and docs | Fresh checkout paths, moved references, case-sensitive anchors, failure exit codes, supported platforms and private input handling |
| Performance | Matched baseline, separate parse / verification / UI costs, output parity, memory, outliers and unmeasured scenarios |

Check workflow triggers, token permissions and artifact contents for any
delivery change. Look for generated files, local paths, secrets, real
documents and unreviewed dependency changes. Compare claims to observed
results by revision, including failed and unrun checks.

During implementation fix findings in focused commits, rerun affected
checks and [full verification](testing.md), then review the new head. Resolve
feedback on its merits. Obtain any required independent review through the
repository's normal process. Self-review never substitutes for required
approvals. Continue with [delivery](delivery.md#pull-request-and-merge).
