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
from datetime import datetime, timedelta

# Default time limit for the bench_run command, in minutes. A starting value
# (plan 6.4 thresholds are tuned later); the owner overrides it per run.
DEFAULT_WAIT_MINUTES = 30.0
# How often a busy signal is checked again, in seconds.
POLL_SECONDS = 15.0
# How often a long wait says it is still waiting, with the time so far, the limit and what ends it (a 16-minute
# silence looked like a hang, so a wait never goes longer than this without a line).
HEARTBEAT_SECONDS = 60.0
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


def wait_detail(waited_s: float, limit_s: float, ends: str, now: datetime | None = None) -> str:
    """The bracketed tail of a wait line: time so far, the limit, when the run gives up, and what ends the wait."""
    from daemon.wait_text import clock_text, duration_text  # noqa: PLC0415 - loaded on use, words come from the catalog
    from hub.l10n import t  # noqa: PLC0415

    now = now or datetime.now()
    # The give-up time is the wall-clock moment the limit is reached, so a person can compare it with their own clock.
    until = clock_text(now + timedelta(seconds=max(0.0, limit_s - waited_s)))
    return t("bench.wait.detail", waited=duration_text(waited_s), limit=duration_text(limit_s), until=until,
             ends=ends)


def wait_until_clear(probes: list[Probe], limit_s: float, poll_s: float = POLL_SECONDS,
                     clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
                     log: Callable[[str], None] = print, ends: Callable[[], str] | None = None,
                     heartbeat_s: float = HEARTBEAT_SECONDS,
                     now: Callable[[], datetime] = datetime.now) -> float:
    """Poll *probes* until all are clear; returns seconds waited, raises AdmissionTimeout past *limit_s*.

    A line is logged when the reason changes and again every *heartbeat_s* seconds while it stays the same.
    Each line ends with the time waited, the limit, the clock time the run gives up and what ends the wait
    (*ends* names it; without it, the other tool finishing).
    """
    started = clock()
    reason = first_busy(probes)
    last_logged = None
    last_beat = None
    while reason:
        waited = clock() - started
        # Out of time: report the reason that was still true at the end.
        if waited >= limit_s:
            raise AdmissionTimeout(f"GPU still busy after {waited:.0f} s (limit {limit_s:.0f} s): {reason}")
        # A new reason is logged at once; the same reason is repeated each heartbeat, so a long wait is one
        # line a minute with the running numbers, never hundreds and never silence.
        if reason != last_logged or last_beat is None or waited - last_beat >= heartbeat_s:
            from hub.l10n import t  # noqa: PLC0415 - loaded on use

            ends_text = ends() if ends else t("bench.wait.ends_default")
            log(f"[bench] waiting for the GPU (up to {limit_s:.0f} s): {reason} "
                f"{wait_detail(waited, limit_s, ends_text, now())}")
            last_logged, last_beat = reason, waited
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
