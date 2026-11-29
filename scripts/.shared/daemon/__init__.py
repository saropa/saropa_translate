"""Background daemon and job control (WS11, hub plan 6 and 9).

One per-user process owns the GPU and the Ollama connection, runs jobs the
owner queued or scheduled (ruling D1) when the machine is idle, yields within
5 s, checkpoints every string and reports status. This package holds the
platform-free logic, tested against fakes in the cloud:

* ``clock``: wall clock interface and a fake for tests.
* ``schema``: the job record (owner record, scope, limits, priority, window).
* ``status``: the ``jobs.v1`` status document (plan 6.8).
* ``api``: the loopback API routes and action kinds for WS08 and WS13.
* ``journal``: append-only job journal; resume after a crash.
* ``queue``: the job queue (priority, reorder, controls, limits).
* ``worker``: runs one job batch by batch with checkpoints.
* ``signals``: the ``Signals`` interface and ``FakeSignals``.
* ``debounce``: when a changed English key becomes eligible (plan 6.3).
* ``admission``: whether a job may start or continue (plan 6.4, 6.5).
* ``scheduler``: overnight window, stop-by, keep-awake, morning summary (plan 9.3, 9.4).

Windows signals, locks and the live server (tasks 4, 5, 8) are separate
modules. Nothing here contacts Ollama, opens a socket or starts a process.
"""
