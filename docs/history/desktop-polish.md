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

## UX-01

[PR #37](https://github.com/BenSun08/design-requirement-checker/pull/37) merged as [`93d70cb`](https://github.com/BenSun08/design-requirement-checker/commit/93d70cb408d2584b9abd62b13562944cd908a4b5).
[Post-merge CI](https://github.com/BenSun08/design-requirement-checker/actions/runs/52512947399)
passed on macOS and Windows with Python 3.13.

Same-run filters preserved the selected 3s occurrence, expansion and scroll
without editing the detail document. Reruns restarted at the primary match.
Alternating search at 300 rows fell from 53.34 to 19.96 ms on Linux and
5.97 to 2.77 ms on [hosted Windows](https://github.com/BenSun08/design-requirement-checker/actions/runs/52509961531).
Small peak differences showed no sustained growth over 100 filter actions.
Offscreen results exclude physical display and IME behavior.

## UX-02

[PR #38](https://github.com/BenSun08/design-requirement-checker/pull/38) merged as [`08cf699`](https://github.com/BenSun08/design-requirement-checker/commit/08cf69919e5e40e40fbffd1dbd8f8fc8c7b61a85).
[Post-merge CI](https://github.com/BenSun08/design-requirement-checker/actions/runs/52520991331)
passed on macOS and Windows with Python 3.13.

A UK filter or query no longer masks Italy's unresolved result. Same-market
reload, cancellation and failed switches keep the current query. Focus,
late worker, failure and zero-match checks passed offscreen. Native IME
behavior remains unverified. Post-merge macOS passed after hosted runner
capacity retries.

## UX-03

[PR #39](https://github.com/BenSun08/design-requirement-checker/pull/39) merged as [`9d6ff43`](https://github.com/BenSun08/design-requirement-checker/commit/9d6ff43505cd10f97044cce3ac1ee76b18daaccc).
[Post-merge CI](https://github.com/BenSun08/design-requirement-checker/actions/runs/52553307255)
passed on macOS and Windows with Python 3.13.

A compact count and keyboard-accessible warning dialog keep review readable.
At 1024 × 600 with six warnings, detail grew from 28 to 144 logical pixels
on Linux offscreen. [Windows Qt renders](https://github.com/BenSun08/design-requirement-checker/actions/runs/52542089591)
gave 149 / 148 pixels at 100% / 125% and 35-pixel aligned market controls.
The probe uses a child widget to avoid virtual desktop limits. Physical
monitors and OS window frames are untested. The original Linux header
assertion now passes. Hosted macOS capacity retries succeeded.

## UX-04

[PR #40](https://github.com/BenSun08/design-requirement-checker/pull/40) merged as [`a8dd647`](https://github.com/BenSun08/design-requirement-checker/commit/a8dd6473163278acf5a7d0323532d1b57e879247).
[Post-merge CI](https://github.com/BenSun08/design-requirement-checker/actions/runs/52587516488)
passed on macOS and Windows with Python 3.13.

Chinese guidance covers 25 warning types, import and worker failures,
startup diagnostics and unknown codes. The checklist footer and tab reflect
the saved snapshot across restoration, failed saves and market transitions.
[Windows renders](https://github.com/BenSun08/design-requirement-checker/actions/runs/52572610790)
kept the compact detail heights. No real-document or usability study was
run. A synthetic capture before Qt deferred deletion showed overlapping
old checklist actions after a toggle, to be checked in PERF-02.

## PERF-02

[PR #41](https://github.com/BenSun08/design-requirement-checker/pull/41) merged as [`a816400`](https://github.com/BenSun08/design-requirement-checker/commit/a81640071268395d2e0bd2884a87822433eac654).
[Post-merge CI](https://github.com/BenSun08/design-requirement-checker/actions/runs/52601151359)
passed on macOS and Windows with Python 3.13.

A single toggle now updates one row. For 300 items the median fell from
1049.45 to 10.58 ms on Linux and 460.17 to 2.30 ms on
[hosted Windows](https://github.com/BenSun08/design-requirement-checker/actions/runs/52599640081).
The overlapping controls disappeared. Windows CI exposed premature sizing
of the first wrapped row. Both activation orders passed after the layout fix.
Building the table on demand increased the first Linux checklist visit
from 259 to 631 ms. Combined window construction and first visit fell
from 1783 to 781 ms. These offscreen samples exclude display latency.
The post-merge macOS check passed after a hosted capacity cancellation.

## PERF-03

[PR #42](https://github.com/BenSun08/design-requirement-checker/pull/42) merged as [`00e30e6`](https://github.com/BenSun08/design-requirement-checker/commit/00e30e6167eed52936c6c6d4ccbc679df9ca948b).
[Post-merge CI](https://github.com/BenSun08/design-requirement-checker/actions/runs/52613484119)
passed on macOS and Windows with Python 3.13.

Lookup reuse is confined to one import and replays warnings on every
affected table. A differential check of 688 synthetic inputs matched
684 parsed values and four errors with unchanged source bytes.
For 3,000 paragraphs with five runs each, median parse time fell 57.91%
on Linux and [53.83%](https://github.com/BenSun08/design-requirement-checker/actions/runs/52609220547)
and [56.77%](https://github.com/BenSun08/design-requirement-checker/actions/runs/52609969480)
in two Windows comparisons. One-run controls also improved. Peak changes
were small and inconsistent. The probes exclude disk access and real documents.

## PERF-04

[PR #43](https://github.com/BenSun08/design-requirement-checker/pull/43) merged as [`a375fc8`](https://github.com/BenSun08/design-requirement-checker/commit/a375fc87fb316b1a11a10dc78a56f4f0cacae96e).
[Post-merge CI](https://github.com/BenSun08/design-requirement-checker/actions/runs/52625328318)
passed on macOS and Windows with Python 3.13.

For 300 hits, the median time to select another occurrence fell from
126.34 to 6.23 ms on Linux and from 56.94 to 3.63 ms on
[hosted Windows](https://github.com/BenSun08/design-requirement-checker/actions/runs/52617026092).
All locations remain reachable in pages of 12. A Linux comparison of
140 selections matched evidence IDs, nonblank comparison and context lines,
strike fragments and highlights. The changed list and blank-line spacing
were excluded. Offscreen checks omit display latency. The hosted
macOS checks passed on retry after capacity cancellations.
