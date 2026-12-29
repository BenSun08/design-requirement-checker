## Goal and scope

What changes for the user or maintainer? Link the task and acceptance criteria.

## Implementation and review

Summarize the changed paths, consequential decisions and independent checks of the diff.
Call out policy, data, compatibility or trigger changes.

## Verification

- Tested revision, environment and focused regressions
- Full pytest, Ruff lint and format, mypy, pip check and Git whitespace checks
- macOS and Windows Python 3.13 CI links or pending status
- Manual, packaging and deployment evidence where applicable
- Failures, skipped cases and unverified assumptions

For performance claims include matched base and candidate, inputs, method,
exclusions, deltas and output parity. Mark unrelated checks as not applicable.

## Documentation, risk and rollback

Link updated guidance or explain why behavior is unchanged.
Describe likely failures, rollout, deployment triggers and the safe rollback path.
