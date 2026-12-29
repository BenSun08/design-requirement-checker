# Qt worker ownership and signal handoff

![Thread lifecycle](../assets/qt-threading.svg)

A `QThread` object controls an operating-system thread; the `QObject` worker
is moved to it so its `run` work can execute off the GUI thread. Widgets remain
owned by the GUI thread. Workers emit values instead of mutating widgets.

`_wire_worker` records three ownership relationships: all active threads,
generation → thread, and thread → worker. Keeping just the mutable “current
worker” pointer is insufficient: an old operation can still be retiring after
a new one starts. The maps preserve the exact objects until termination.

Worker terminal signals also connect to `thread.quit` with DirectConnection,
which is safe because `quit` is thread-safe. When `thread.finished` fires,
`worker.return_to_owner` restores GUI affinity through a direct connection.
A queued GUI callback calls `_on_thread_finished` for the captured thread.

The OS thread can still be terminating when that callback runs. If
`thread.wait(0)` returns false, a one-millisecond timer schedules a retry.
The GUI keeps both objects alive until the check succeeds, then releases the
worker and schedules thread deletion. This avoids blocking the event loop.

Generation checks protect logical freshness. Ownership maps protect object
lifetime. Neither substitutes for the other.

References: [[src/design_requirement_checker/ui/main_window.py::MainWindow._wire_worker]],
[[src/design_requirement_checker/ui/main_window.py::MainWindow._on_thread_finished]],
[[src/design_requirement_checker/ui/workers.py]], [[tests/test_ui.py]]. Next: [shutdown](shutdown.html).
