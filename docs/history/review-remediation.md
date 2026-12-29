# Review and remediation records

Historical snapshot. Status, pending steps and evidence here refer to the
revisions under review at the time. See [current work](../tasks.md) and
[engineering decisions](../plan.md) before acting on any checklist.

## Post-merge review of PR #29

[PR #29](https://github.com/BenSun08/design-requirement-checker/pull/29)
merged at `2b91ac4` on main. [Post-merge source CI](https://github.com/BenSun08/design-requirement-checker/actions/runs/49282567365)
passed on macOS and Windows with Python 3.13. The earlier candidate results
below describe their original revisions. Packaging and deployment remain
separate gates.

Commit `9f8cc7c` repaired the two direct-element cases. The subsequent
PR #30 review exposed a separate gap for compatibility wrappers.
See [DOCX inline omissions](verification-records.md#docx-inline-omissions) for the regression results.

### Worker retirement review

**CANDIDATE.** The PR #29 review identified an unbounded GUI
`thread.wait()` after `finished`. It did not reproduce a freeze. A later
offscreen reimport at `328aa66` stalled during simultaneous worker
destruction and GUI rendering. The [threading decision](../plan.md#3-architecture)
records that distinct lock conflict.

In `1b2c2c2`, the worker returns to the GUI thread before destruction.
The GUI retains ownership and retries `wait(0)` on a timer until actual
exit. The regression checks capture uncaught slot failures, exercise
both terminal signals and hold native thread exit open. Independent
offscreen runs observed 87 worker destructions on the GUI thread. A
separate delayed-exit probe held nine threads per round for four rounds.
GUI timers remained responsive and close waited for the last thread.

## Whole-repository review remediation

Review base and observed remote main were both
`6fa004eec61b4aafbc621312cb41f3e6f919bca8`. PR #28 was merged.
[Baseline source CI](https://github.com/BenSun08/design-requirement-checker/actions/runs/48689763610)
passed both macOS and Windows Python 3.13 jobs. Remote `v1.0.0` pointed to
`f66b8ef336b2d5636f213190a42c49724b946973`. The isolated baseline suite
passed 791 tests. Qt resolved the production identity to
`/tmp/drc-review-appdata.*/Library/Application Support/Design Requirement Checker/baseline.json`
with the temporary home configured.

| Item | Reproduction, regression and observed result | Local commit |
|---|---|---|
| 1. Tracked rows and blocks | Five only-hit cases returned COMPLETE before the fix. Production import and verification now exclude tracked row and block content with LIMITED, preserve row coordinates and leave the DOCX bytes unchanged. | `c15465f` |
| 2. Inline gaps | Two split-run cases returned SAME across a content control. Verified no cross-gap identity or description comparison, original run offsets and the omitted-content indicator in the preview. | `c15465f`, `e83a4d1` |
| 3. Strike inheritance | Seven failures in the format matrix. Checked direct, character-chain, paragraph-chain, default style and document defaults, and explicit-off or invalid double-strike values. | `b8796a1` |
| 4. GN heading identity | Unknown and wholly struck headings returned CONFIGURED + SAME. Both now require review with original heading and description evidence. Existing live and struck-row coexistence checks passed. | `b8796a1` |
| 5. Header and footer coverage | Each of six content-control-only parts previously returned COMPLETE. All report the correct exclusion; existing ordinary header/footer checks passed. | `c15465f` |
| 6. Baseline identity | Twelve failed cases across duplicate IDs, source and backup reads, legacy inspection and invalid saves. The corrected application, store, domain and matching suites passed 309 cases. | `8ce0573` |
| 7. Leading prohibition | Owner approved the bounded sentence/clause-leading `禁止` rule. Two cases failed before the change, five counterexamples already passed. The resulting application and matching suites passed 225 cases. | `6028535` |
| 8. Failed reimport | Started a real failed import after a completed check and found the old UI row. The regression now checks list, evidence, query, failure details and late completion. Qt suites passed 243 cases. | `ebe90ce` |
| 9. Retired or stale verification scope | Four regressions failed before repair. Dry restoration of a retired draft, stale start with and without catalog refresh, and stale worker publication now retain the document and suppress obsolete results. F11/F12 plus targeted Qt selection passed 46 cases. | `72d99dd` |
| 10. Interrupted legacy assignment | Owner approved clearing the uninstalled intent under the transaction lock when ordinary save would occupy its target. Restart, second save, reassignment and retirement passed for interrupted and pre-fix independently saved targets. Application and store suites passed 217 cases. | `7d91462` |
| 11. Legacy copy cleanup | Injected witness unlink failures after the receipt. Explicit retry removed the verified witness before and after retirement, preserving the receipt and root bytes. Application and store suites passed 217 cases. | `7d91462` |
| 12. Late cancellation | Two Event-barrier cases and a queued Qt completion reproduced published results after cancellation. The combined application, matching, DOCX, spike and Qt suites passed 519 selected cases. The follow-up verifies cancellation between table association and classification. | `b8796a1`, `e83a4d1` |
| 13. Responsive market lock contention | Five actions previously waited for the lock holder's timeout. Event-driven tests verify the Qt loop can release the real lock holder, then retry after fresh checks. Targeted Qt, F11/F12 and lifecycle selection passed 67 cases. | `69d6171` |
| 14. Close with a draft | Four close choices and one deferred worker case failed before repair. Verified actual dialog choices, save failure preserving the draft, worker retirement and fresh production startup with confirmed discard. | `69d6171` |
| 15. Alias text and identity | Unrelated category edit lost legacy whitespace, ID and notes. The category, replacement and deletion cases passed in the 243-case Qt run. | `ebe90ce` |
| 16. Report output safety | 15 direct/alias input collisions and a failed atomic install reproduced. CLI now refuses aliases and preserves the last report on installation failure. | `a68174c` |
| 17. Actual document identity | Same ID paired with another DOCX passed before repair. Wrong path and same-path replacement are covered using the independently pinned DOCX digest. | `a68174c` |
| 18. Historical denominators | Mixed fixture cohort previously counted synthetic false positives and coverage. Historical precision/recall and document coverage now use the historical cohort, with explicit synthetic diagnostics. Evaluator suites passed 84 cases. | `840e559` |
| 19. Strike and coverage scoring | Configured PARTIAL and mixed locations were scored NONE; coverage discrepancies were omitted. Verified all contributing source locations and coverage correctness and discrepancy output. | `840e559` |
| 20. Evaluation provenance | Unrelated calling checkout supplied the old SHA. Reproduced and verified loaded-checker Git context plus baseline/backup, DOCX and label digests. Combined evaluation and store suites passed 123 cases. | `a68174c` |
| 21. Review timing and input freeze | Single-group timing was reported MEASURED and two-group delta was absent. Verified sample counts, medians and change. The guide now freezes the selected market's actual primary and backup inputs. | `840e559` |
| 22. Synthetic validation | Task 6 tooling was exercised solely against isolated synthetic files. Historical metrics, thresholds and pilot scope remain deferred. | `a68174c`, `840e559` |
| 23. Windows quality gate | The structural test failed on the shared PowerShell step. Each quality command now gates the packaging step independently. Local structural test passed; Windows build dispatch NOT RUN. | `a3a9fee` |
| 24. Repository study pack | Two ZIP collision cases and a stale offline anchor reproduced. Authored links, custom ZIP root and transfer guidance, no-overwrite behavior and offline Chrome navigation verified. The browser checker now verifies nested page enumeration, with 156 visits across the two widths. The committed .ua graph remains labelled with its historical SHA. | `60ac25e` and browser-check follow-up |
| 25. Canonical and release documentation | Current multi-market and rollback paths documented. The confirmed existing v1.0.0 Release, v0.1, prototypes and rule history are retained. The owner delegated version selection based on the implemented scope. Python package `2.0.0rc1` identifies the local v2 review candidate. Both persisted schema versions remain 1. | This documentation commit |
| 26. Delivery evidence | Baseline CI is recorded above. Candidate remote source CI, Windows onedir packaging, Windows artifact inspection, human-operated native GUI and real power-loss recovery are NOT RUN. Task 7 Windows 10/11 standard-user offline deployment is DEFERRED. | This documentation commit |

### Clean candidate verification

Source and package-tooling verification ran from a new local clone of
`0ce56c622a09dd5203abc4eec92995950dc5322a` on macOS with Python 3.13.7.
Qt resolved the production AppData identity inside the run's temporary
root. All document and persistence probes used synthetic data.

| Gate | Observed result |
|---|---|
| Full pytest | PASS, 896 tests |
| Ruff lint and format check | PASS, 85 Python files already formatted |
| Strict mypy | PASS, 14 production files |
| pip check | PASS, no broken requirements |
| git diff --check | PASS for the clean checkout and the candidate range |
| Native macOS Qt automated acceptance | PASS for two-market SAME/DIFFERENT review, failed reimport and empty result list |
| Archived v1.0.0 source with isolated AppData | PASS, read only the original root pair after v2 market writes; root bytes unchanged |
| Candidate study pack | PASS for clean source provenance, custom ZIP root and instructions, both directory and ZIP integrity checks, offline dependencies, 29,203 local links and 156 offline visits covering all 78 HTML pages at both widths |
| Candidate macOS and Windows remote source CI | NOT RUN |
| Windows onedir build and packaged artifact inspection | NOT RUN |
| Human-operated native GUI acceptance | NOT RUN |
| Windows 10/11 standard-user offline deployment | DEFERRED, Task 7 |
| Actual power-loss recovery | NOT RUN. Filesystem fault injection and independent process-exit recovery are covered by local automated tests. |
| Historical Task 6 measurement, thresholds and pilot | DEFERRED, owner decision and evidence required |

The local workflow structure check for item 23 ran without dispatching a
remote build. The original worktree remained clean on the review base.
