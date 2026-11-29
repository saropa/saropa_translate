"""Wait for the GPU instead of stopping at once (WS15 task 3, plan 6.4 style admission).

Before task 3 a run stopped the moment the GPU looked busy: another tool held
the GPU mutex, another client had a model loaded, or (new here) free VRAM was
below what the candidate needs. A benchmark the owner starts and walks away
from then did nothing. Now each of these is a *signal* that is polled until it
clears or a time limit passes; only then does the run stop, with the last
reason.

Plan 6.4 states the admission signals for the daemon; the benchmark takes
the GPU ones only (the mutex, other loaded models, free VRAM with 0.5 GiB
spare). It never unloads someone else's model (plan 6.2) and never waits
without a limit. A limit of 0 keeps the old behavior: stop on the first busy
signal.

Every function takes the clock, the sleep and the probes as arguments, so
tests drive it with fakes and never touch a GPU, a socket or a process.
"""
from __future__ import annotations

import time
from collections.abc import Callable

# Default time limit for the bench_run command, in minutes. A starting value
# (plan 6.4 thresholds are tuned later); the owner overrides it per run.
DEFAULT_WAIT_MINUTES = 30.0
# How often a busy signal is checked again, in seconds.
POLL_SECONDS = 15.0
# Plan 6.4: free VRAM must cover the model plus 0.5 GiB.
SPARE_MIB = 512
BYTES_PER_MIB = 1024 * 1024

# A probe returns None when its signal is clear, else the reason it is busy.
Probe = Callable[[], "str | None"]


class AdmissionTimeout(RuntimeError):
    """A busy signal did not clear within the time limit."""


def first_busy(probes: list[Probe]) -> str | None:
    """Reason of the first busy probe, or None when all are clear."""
    for probe in probes:
        reason = probe()
        # Probes run in order and stop at the first busy one, so a cheap
        # signal (loaded models) is checked before an expensive one.
        if reason:
            return reason
    return None


def wait_until_clear(probes: list[Probe], limit_s: float, poll_s: float = POLL_SECONDS,
                     clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
                     log: Callable[[str], None] = print) -> float:
    """Poll *probes* until all are clear; returns seconds waited, raises AdmissionTimeout past *limit_s*."""
    started = clock()
    reason = first_busy(probes)
    last_logged = None
    while reason:
        waited = clock() - started
        # Out of time: report the reason that was still true at the end.
        if waited >= limit_s:
            raise AdmissionTimeout(f"GPU still busy after {waited:.0f} s (limit {limit_s:.0f} s): {reason}")
        # Log only when the reason changes, so a long wait is one line, not hundreds.
        if reason != last_logged:
            log(f"[bench] waiting for the GPU (up to {limit_s:.0f} s): {reason}")
            last_logged = reason
        sleep(min(poll_s, max(0.0, limit_s - waited)))
        reason = first_busy(probes)
    return clock() - started


def other_models_probe(ps: Callable[[], list[dict]]) -> Probe:
    """Busy while any model is loaded: we have none loaded yet, so it belongs to another client."""
    def probe() -> str | None:
        """Names of loaded models, as the reason."""
        loaded = ps()
        if loaded:
            return f"another client has {[m.get('name') for m in loaded]} loaded"
        return None
    return probe


def free_vram_probe(query: Callable[[], "tuple[int, int] | None"], need_mib: int | None) -> Probe:
    """Busy while free VRAM is under *need_mib* + SPARE_MIB; clear when either number is unknown.

    Unknown is clear on purpose: the load itself is still checked
    (size_vram == size), so a missing nvidia-smi does not block a run.
    """
    def probe() -> str | None:
        """Free and needed MiB, as the reason."""
        got = query()
        if not got or need_mib is None:
            return None
        used, total = got
        free = total - used
        if free < need_mib + SPARE_MIB:
            return f"free VRAM {free} MiB, needs {need_mib} + {SPARE_MIB} MiB"
        return None
    return probe


def need_mib_from_size(size_bytes) -> int | None:
    """Model file size from /api/tags in MiB, or None when the server did not report it."""
    # The file size is a lower bound for the load (KV and buffers come on top);
    # plan 5.4 measures the real need after the first load.
    if not isinstance(size_bytes, int) or size_bytes <= 0:
        return None
    return -(-size_bytes // BYTES_PER_MIB)
