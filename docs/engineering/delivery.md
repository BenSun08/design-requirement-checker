# Branch, PR and delivery

Follow [change governance](../constitution.md#12-change-governance-rules) and
the current task's authorization. Ordinary implementation includes the
branch, relevant commits, push, PR and a deliberate merge once all gates
are met. Respect explicit limits such as local-only work or stopping at a PR.

## Start a branch

1. Inspect `git status --short --branch`, `git remote -v` and the target.
   Keep unrelated edits intact. Use an isolated checkout if necessary.
   Confirm the established project remote and run `git fetch origin main`.
2. Verify prerequisite merges and both CI jobs on the latest main commit.
   Inspect repository rules, required reviews and deployment integrations
   using GitHub or an authenticated CLI. Verify the local Git identity.
3. Create a focused branch with `git switch --no-track -c <type>/<topic> origin/main`.
   Continue an existing task branch when applicable. Keep independent
   numbered tasks separate unless the owner requests stacked work.
4. [Implement](development.md#find-the-change), [test](testing.md) and
   [review](review.md) each slice. Stage named paths only. Inspect
   `git diff --cached` and run `git diff --cached --check` before committing.
   Use focused messages such as `fix(ui): preserve evidence selection`.
   If unrelated changes are already staged, isolate the task or use
   `git commit --only -- <paths>` for files wholly owned by this change.
   Check `git show --stat HEAD` and confirm the unrelated index is intact.
   Avoid empty commits and squashing.

## Pull request and merge

1. Run `python scripts/verify.py all --base origin/main`. Review the complete
   committed diff, including docs and new files. Record the tested SHA.
   Investigate failures and separate reproducible host issues from changes.
2. Before pushing and again before merging inspect [workflows](../../.github/workflows/)
   and connected deployment triggers. Source CI runs on pushes and PRs.
   Windows packaging, benchmark comparisons, the offline dev bundle and
   study pack are manual. Keep them manual. A production trigger requires
   explicit or standing authorization for that project and target before
   the triggering action.
3. Push the named branch with `git push -u origin HEAD`. Find an existing
   PR for this branch or open one targeting `main` using the
   [PR template](../../.github/pull_request_template.md). Include scope,
   evidence, gaps, risks and rollback. Use GitHub or `gh pr create`.
4. Check the current PR head, base, mergeability, latest CI runs, review
   decisions, threads and repository rules. Both macOS and Windows on
   Python 3.13 must pass on the current PR. Wait for other required checks.
   Resolve findings and recheck after each change. If the base advances,
   compare against current main and confirm integration CI is current.
   Never bypass rules, dismiss required reviews or approve your own PR.
5. With the actual diff reviewed, no blocking feedback, all required approvals
   and checks satisfied, explicitly merge the ordinary PR once. Use a merge
   commit to retain focused history where permitted. For example,
   `gh pr merge <number> --merge --match-head-commit <reviewed-sha>`.
   Never enable auto-merge or use admin overrides. If the head changed,
   restart review at the new revision.
6. Verify the merged SHA on main and watch its **push** CI through both
   jobs. Report PR URL, commits, tests, remaining risks and post-merge status.
   If CI fails, inspect logs and fix within scope through another reviewed PR.
   Prefer a corrective commit or a reviewed revert PR for rollback. Protect
   unrelated changes and never rewrite shared history.

If access or a required decision is missing, finish independent checks,
leave the branch or PR intact and report the exact blocked action. Do not
invent a green result or proceed to another numbered feature.

## Release boundary

A merge delivers source. [Release strategy](../plan.md#9-release-strategy)
governs Windows builds, artifact inspection and upgrade compatibility.
Check deployment health and rollback in authorized environments. Keep
public release, tags, distribution, formal deployment validation, destructive
operations, force pushes, discarding work and irreversible data changes
behind explicit approval. Ordinary PR authorization grants none of these.
