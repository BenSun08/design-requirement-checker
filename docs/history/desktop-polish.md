# Desktop polish and performance delivery

See the [implementation plan](../plans/ux-performance.md) and
[work queue](../tasks.md#active-work) for scope and status. The linked
PRs record validation, failures and exclusions for each revision. Synthetic
times depend on the workload and host. Source CI is separate from native
UI or deployment validation.

## PERF-00

[PR #35](https://github.com/BenSun08/design-requirement-checker/pull/35) merged as [`28602f0`](https://github.com/BenSun08/design-requirement-checker/commit/28602f0056cf830ebe961370ce401516324ebc27).
[Post-merge CI](https://github.com/BenSun08/design-requirement-checker/actions/runs/52495921245)
passed on macOS and Windows with Python 3.13.

Measured 13 synthetic production-path cases with 20 samples each and
a fresh-process memory run. See the PR for raw samples and exclusions.
[Windows repeat](https://github.com/BenSun08/design-requirement-checker/actions/runs/52495973703)
on unchanged app sources gave 48.05 and 49.35 ms for next-occurrence
selection. No product speedup claimed. The Linux header mismatch is
tracked in UX-03.

## PERF-01

[PR #36](https://github.com/BenSun08/design-requirement-checker/pull/36) merged as [`43499da`](https://github.com/BenSun08/design-requirement-checker/commit/43499da7197d13cd61f381d00ac4fed571990a2c).
[Post-merge CI](https://github.com/BenSun08/design-requirement-checker/actions/runs/52507528475)
passed on macOS and Windows with Python 3.13.

All four 20-sample filter and search medians met budget. At 300 rows,
filter/search medians fell from 6661.60/3388.30 to 31.25/64.12 ms on
Linux and from 1518.11/786.98 to 7.46/13.40 ms on
[hosted Windows](https://github.com/BenSun08/design-requirement-checker/actions/runs/52503528465).
Linux search p95 remained 120.92 ms. See the PR for raw samples and revisions.
[Windows package](https://github.com/BenSun08/design-requirement-checker/actions/runs/52503518028)
passed synthetic UI Automation, including the configured row name.
Explicit Return and keypad Enter handling fixed the initial macOS failure.
Physical display and screen-reader validation remain open.
