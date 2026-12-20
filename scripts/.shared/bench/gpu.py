"""GPU lock and GPU memory sampling for real benchmark runs.

* ``GpuMutex``: the named mutex ``Local\\saropa-gpu-llm`` every Saropa tool
  that loads a model takes (plan 6.2). Windows frees an abandoned mutex when
  its holder dies, so a crashed run never blocks the next one. If another
  tool holds it, the run waits up to a time limit (WS15 task 3, polling in
  ``admission``) and then stops instead of competing for the 8 GB card.
* ``GpuSampler``: ``nvidia-smi`` once per second in a thread (plan 5.7: "peak
  memory.used sampled every second"). Under WDDM nvidia-smi cannot report
  per-process memory, so it samples whole-card used and total.

Neither is touched by a dry run or by the tests (they inject fakes).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import machine_defaults

MUTEX_NAME = "Local\\saropa-gpu-llm"
_WAIT_OBJECT_0 = 0x0
_WAIT_ABANDONED = 0x80
_WAIT_TIMEOUT = 0x102


class GpuBusy(RuntimeError):
    """Another Saropa tool holds the GPU mutex."""


class GpuMutex:
    """Context manager over the Windows named mutex; Windows only (plan scope)."""

    def __init__(self, name: str = MUTEX_NAME, wait_s: float = 0.0, log=print, who: dict | None = None,
                 holder_folder: Path | None = None):
        """Remember the name and the wait limit (0: do not wait); nothing is created until ``__enter__``.

        *who* names this run in the holder record other tools read while they wait (``kind`` is always
        ``bench``); *holder_folder* is where that record lives (default: the helper's folder under the hub).
        """
        self.name = name
        self.wait_s = wait_s
        self.log = log
        self.who = {"kind": "bench", "what": "bench", **(who or {})}
        # A bench the helper started (a queued compare, speed test or trial) names the job that owns the card.
        job_id = os.environ.get("SAROPA_JOB_ID")
        if job_id and "job_id" not in self.who:
            self.who["job_id"] = job_id
        self.holder_folder = holder_folder
        self._handle = None
        self._kernel32 = None

    def __enter__(self) -> "GpuMutex":
        """Create or open the mutex and take it without waiting."""
        # The plan targets Windows only; refuse elsewhere rather than run unlocked.
        if sys.platform != "win32":
            raise GpuBusy("the GPU mutex is Windows-only; this harness does not run unlocked")
        import ctypes  # noqa: PLC0415 - Windows-only
        from ctypes import wintypes  # noqa: PLC0415

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = wintypes.HANDLE
        k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k32.WaitForSingleObject.restype = wintypes.DWORD
        k32.ReleaseMutex.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = k32.CreateMutexW(None, False, self.name)
        if not handle:
            raise GpuBusy(f"CreateMutexW failed for {self.name} (error {ctypes.get_last_error()})")
        from bench import admission  # noqa: PLC0415 - kept next to its only use
        from daemon import locks, wait_text  # noqa: PLC0415 - the holder record and its words, loaded on use

        def probe() -> str | None:
            """Try to take the mutex without blocking; the reason when another tool holds it."""
            state = k32.WaitForSingleObject(handle, 0)
            # WAIT_ABANDONED means the previous holder died; ownership passes to us.
            if state in (_WAIT_OBJECT_0, _WAIT_ABANDONED):
                return None
            # The mutex cannot name its owner; the holder wrote a record beside it (stale ones are ignored).
            holder = locks.read_gpu_holder(self.holder_folder)
            # The sentence after the colon names the holder; the part before it stays as the run bar parses it.
            return f"{self.name} is held by another tool: {wait_text.holder_text(holder)}"

        def ends() -> str:
            """What ends the wait, from the holder named right now (it can change while this run waits)."""
            return wait_text.holder_ends_text(locks.read_gpu_holder(self.holder_folder))

        # Polled in short steps, not one long native wait, so Ctrl-C still
        # stops the run while it waits (LOCAL-VERIFY on Windows).
        try:
            admission.wait_until_clear([probe], self.wait_s, log=self.log, ends=ends)
        except admission.AdmissionTimeout as exc:
            k32.CloseHandle(handle)
            raise GpuBusy(f"{exc}; wait for the other tool to finish") from exc
        self._handle, self._kernel32 = handle, k32
        # Taken: say who holds the card from now on. A failure to write never stops the run (the mutex is ours).
        try:
            locks.write_gpu_holder(self.who, self.holder_folder)
        except OSError as exc:
            from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

            crash.note("bench gpu holder record", exc)
        return self

    def __exit__(self, *exc) -> None:
        """Release and close; runs on errors and Ctrl-C too."""
        if self._handle:
            released = self._kernel32.ReleaseMutex(self._handle)
            self._kernel32.CloseHandle(self._handle)
            self._handle = None
            # The record is removed only when Windows accepted the release; otherwise the card is still held
            # and the record is still true.
            if released is None or released:
                from daemon import locks  # noqa: PLC0415 - loaded on use

                locks.clear_gpu_holder(self.holder_folder)


def _nvidia_smi() -> str | None:
    """Path to nvidia-smi, from PATH or the driver's System32 copy."""
    found = shutil.which("nvidia-smi")
    if found:
        return found
    fallback = Path(machine_defaults.system32(), "nvidia-smi.exe")
    return str(fallback) if fallback.is_file() else None


def query_memory() -> tuple[int, int] | None:
    """(used MiB, total MiB) of GPU 0 now, or None when nvidia-smi is unavailable."""
    exe = _nvidia_smi()
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10, check=False,
                             # nvidia-smi output is ASCII; an explicit encoding keeps a locale page from crashing the decode.
                             encoding="utf-8", errors="replace").stdout
        used, total = (int(x.strip()) for x in out.splitlines()[0].split(","))
        return used, total
    except (OSError, ValueError, IndexError, subprocess.SubprocessError) as exc:
        # A failed sample is recorded as missing, never as zero; the reason is logged (was silent).
        from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

        crash.note("bench gpu memory sample (nvidia-smi)", exc)
        return None


class GpuSampler:
    """Samples GPU memory every *interval* seconds between start() and stop()."""

    def __init__(self, interval: float = 1.0, query=query_memory):
        """*query* is injectable so tests never spawn nvidia-smi."""
        self.interval = interval
        self.query = query
        self.samples: list[tuple[float, int, int]] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Begin sampling in a daemon thread (it never keeps the process alive)."""
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="gpu-sampler", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        """Sample until stopped; missing samples are skipped."""
        while not self._stop.is_set():
            got = self.query()
            if got:
                self.samples.append((time.time(), got[0], got[1]))
            self._stop.wait(self.interval)

    def stop(self) -> dict:
        """Stop and summarize: sample count, peak used, total, and spare at peak (MiB)."""
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
        if not self.samples:
            return {"samples": 0, "peak_used_mib": None, "total_mib": None, "spare_at_peak_mib": None}
        peak = max(s[1] for s in self.samples)
        total = self.samples[-1][2]
        return {"samples": len(self.samples), "peak_used_mib": peak, "total_mib": total,
                "spare_at_peak_mib": total - peak}
