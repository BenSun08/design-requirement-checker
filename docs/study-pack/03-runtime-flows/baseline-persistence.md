# Save: validate the market snapshot before publishing it

![Persistence](../assets/baseline-persistence.svg)

Checklist editing produces a draft for one market. The window validates the
draft, presents warnings and confirms any replacement of damaged data.
[[src/design_requirement_checker/application.py::save_market_baseline]] checks
the loaded market snapshot against the current pair under the cross-process
market lock. An inactive market or stale snapshot leaves the draft intact.

The store writes UTF-8 JSON to a same-directory temp-new file, flushes it and
calls `fsync`. For a valid previous primary, it copies that file to a
flushed temp-backup and atomically replaces `.bak`. Only then does it replace
the primary with temp-new. A corrupt primary is never rotated into the backup.
An unsupported schema prevents replacement. A failure installing the primary
can leave `.bak` refreshed from the still-present primary.

The window publishes the saved tuple only after persistence succeeds. A
market switch keeps the imported DOCX and invalidates the old run. Saved
baseline identities and draft ownership follow stable market IDs.

Legacy assignment uses verified bytes, a persisted intent and a no-replace
install. Completion records a receipt, then attempts staged-copy cleanup.
Retirement commits catalog membership and replacement selection before file
cleanup. Startup or explicit cleanup retry can finish an interrupted
cleanup. The original legacy files and completed assignment receipt survive
retirement.

References: [[src/design_requirement_checker/ui/main_window.py::MainWindow._save_baseline_snapshot]],
[[src/design_requirement_checker/baseline_store.py::market_transaction]],
[[src/design_requirement_checker/baseline_store.py::save_baseline]],
[[src/design_requirement_checker/baseline_store.py::recover_legacy_copy]],
[[src/design_requirement_checker/baseline_store.py::retire_market]],
[[tests/test_baseline_store.py]]. Next: [persistence tutorial](../05-concepts/persistence.html).
