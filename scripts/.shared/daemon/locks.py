"""Single instance, the GPU lock and child-process cleanup (WS11 task 5, plan 6.2; CLOUD written, LOCAL-VERIFY).

* ``InstanceLock``: one daemon per user. On Windows the named mutex
  ``Local\\saropa-translate-daemon`` (Windows frees it when the holder dies)
  plus the lock file ``daemon.lock`` with the PID and the process start time;
  the start time defeats PID reuse (V7: processes are never identified by
  command line or image name). Elsewhere (the cloud tests) an exclusive
  ``fcntl.flock`` on the lock file stands in for the mutex.
* ``GpuLock``: the named mutex ``Local\\saropa-gpu-llm`` that every Saropa tool
  takes before loading a model. An abandoned mutex (holder died) is taken
  over, and reported as such. Windows offers no way to ask who owns a mutex,
  so the holder writes ``gpu_holder.json`` (pid, start time, who, job) beside
  the daemon files on acquire and removes it on release; waiters read it to
  say who they wait for. A record whose process is gone is stale and ignored.
* ``JobObject``: processes the daemon starts are assigned to a Job Object
  with ``JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE``, so they die with the daemon
  (plan 6.7: no orphaned ``llama-server.exe``).

The lock file is information for people and for ``stale``; the mutex (or
flock) is what actually excludes a second instance.
"""
from __future__ import annotations

import json
import os
import signal
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

DAEMON_MUTEX = "Local\\saropa-translate-daemon"
GPU_MUTEX = "Local\\saropa-gpu-llm"
LOCK_FILE = "daemon.lock"
# Who holds the GPU mutex: written by the holder on acquire, removed on release (see ``GpuLock``).
GPU_HOLDER_FILE = "gpu_holder.json"
# Win32 constants (winerror.h, winbase.h, winnt.h).
ERROR_ALREADY_EXISTS = 183
WAIT_OBJECT_0 = 0x00000000
WAIT_ABANDONED = 0x00000080
WAIT_TIMEOUT = 0x00000102
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
JobObjectExtendedLimitInformation = 9


class AlreadyRunning(RuntimeError):
    """A second daemon instance was refused; ``holder`` is the lock file content when readable."""

    def __init__(self, holder: dict | None):
        """Keep who holds the lock, for the message."""
        super().__init__("another daemon is running")
        self.holder = holder


def process_start_time(pid: int) -> str | None:
    """The start time of *pid* as text (Windows creation FILETIME; Linux /proc start ticks); None if gone."""
    if sys.platform == "win32":
        import ctypes  # noqa: PLC0415
        from ctypes import wintypes  # noqa: PLC0415
        k32 = ctypes.windll.kernel32
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return None
        try:
            # An exited process can still be opened while another program holds a handle to it; it is gone.
            code = wintypes.DWORD()
            STILL_ACTIVE = 259
            if k32.GetExitCodeProcess(handle, ctypes.byref(code)) and code.value != STILL_ACTIVE:
                return None
            times = [wintypes.FILETIME() for _ in range(4)]
            if not k32.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
                return None
            created = times[0]
            return str((created.dwHighDateTime << 32) | created.dwLowDateTime)
        finally:
            k32.CloseHandle(handle)
    stat = Path(f"/proc/{pid}/stat")
    try:
        # Field 22 (starttime) after the parenthesized command name, which may hold spaces.
        return stat.read_text(encoding="ascii").rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError):
        return None


@dataclass(frozen=True)
class Holder:
    """What the lock file says."""

    pid: int
    start: str | None

    def alive(self, start_of=process_start_time) -> bool:
        """True when that process still runs with the same start time (not a reused PID)."""
        current = start_of(self.pid)
        return current is not None and current == self.start


def read_holder(path: Path) -> Holder | None:
    """The lock file's holder, or None when the file is missing or unreadable."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return Holder(int(data["pid"]), data.get("start"))
    except (OSError, ValueError, KeyError, TypeError):
        return None


# ``stop_holder`` outcomes.
STOPPED = "stopped"
NOT_RUNNING = "not_running"
NOT_STOPPED = "not_stopped"
# How long a stopped helper may take to be gone.
STOP_WAIT_SECONDS = 10.0


def stop_holder(folder: Path, *, start_of=process_start_time, kill=os.kill, sleep=time.sleep,
                session_file: str = "") -> str:
    """End the helper that holds the lock in *folder*, whoever started it; returns an outcome above.

    Only the tool's own helper is ever ended: the process must be the one the lock file names, with the same
    start time, so a reused PID is never touched (V7: processes are never identified by command line). The
    journal is written before each step, so a helper ended here loses at most the text in flight, and its Job
    Object takes any model server with it. *session_file* (the daemon's) is removed with the lock file, so
    clients read "stopped" at once instead of asking a port nobody holds.
    """
    path = Path(folder) / LOCK_FILE
    holder = read_holder(path)
    if holder is None or not holder.alive(start_of):
        # A helper that was hard-killed leaves its session file, and whatever holds that port now reads as a
        # helper that does not answer. Clearing it is what lets a new one start.
        _clear_files(folder, session_file, holder, start_of)
        return NOT_RUNNING
    try:
        # On Windows this is TerminateProcess; elsewhere SIGTERM, which the helper handles.
        kill(holder.pid, signal.SIGTERM)
    except OSError:
        # Gone between the check and the call is a success; anything else (access denied) is not.
        if holder.alive(start_of):
            return NOT_STOPPED
    waited = 0.0
    while holder.alive(start_of):
        if waited >= STOP_WAIT_SECONDS:
            return NOT_STOPPED
        sleep(0.2)
        waited += 0.2
    _clear_files(folder, session_file, holder, start_of)
    return STOPPED


def _clear_files(folder: Path, session_file: str, gone: Holder | None, start_of) -> None:
    """Remove the files a helper that no longer runs left behind, but never those of one that started since."""
    current = read_holder(Path(folder) / LOCK_FILE)
    # A new helper writes the lock file before its session file, so a live new holder means both are its own.
    if current is not None and current != gone and current.alive(start_of):
        return
    for name in filter(None, (LOCK_FILE, session_file)):
        try:
            (Path(folder) / name).unlink()
        except OSError:
            # Already removed by the helper itself: nothing to clean.
            pass


class _Win32Mutex:
    """A named mutex (Windows)."""

    def __init__(self, name: str, kernel32=None):
        """*kernel32* is injectable so the cloud test checks the calls."""
        if kernel32 is None:
            import ctypes  # noqa: PLC0415
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.k32 = kernel32
        self.name = name
        self.handle = None

    def create_exclusive(self) -> bool:
        """Create and own the mutex; False when it already exists (another instance)."""
        handle = self.k32.CreateMutexW(None, True, self.name)
        if not handle:
            raise OSError(f"CreateMutexW failed for {self.name}")
        if self._last_error() == ERROR_ALREADY_EXISTS:
            self.k32.CloseHandle(handle)
            return False
        self.handle = handle
        return True

    def wait(self, timeout_ms: int) -> str:
        """Open (or create) the mutex and wait: ``acquired``, ``abandoned`` or ``timeout``."""
        handle = self.k32.CreateMutexW(None, False, self.name)
        if not handle:
            raise OSError(f"CreateMutexW failed for {self.name}")
        result = self.k32.WaitForSingleObject(handle, timeout_ms)
        if result in (WAIT_OBJECT_0, WAIT_ABANDONED):
            self.handle = handle
            # Abandoned: the holder died holding it; we own it now (plan 6.2).
            return "abandoned" if result == WAIT_ABANDONED else "acquired"
        self.k32.CloseHandle(handle)
        return "timeout"

    def _last_error(self) -> int:
        """GetLastError right after the call (ctypes.get_last_error with use_last_error)."""
        getter = getattr(self.k32, "last_error", None)
        if callable(getter):
            return getter()
        import ctypes  # noqa: PLC0415
        return ctypes.get_last_error()

    def release(self) -> bool:
        """Release and close; False when Windows refused the release (not the owning thread), else True.

        Why the result: the call's return value used to be dropped, so a release made from the wrong thread
        failed silently and the mutex stayed held with nothing saying so.
        """
        if not self.handle:
            # Nothing held (never taken, or already released): a second release is harmless.
            return True
        result = self.k32.ReleaseMutex(self.handle)
        self.k32.CloseHandle(self.handle)
        self.handle = None
        # Fakes in tests return None; Windows returns 0 on failure and non-zero on success.
        return result is None or bool(result)


class _Flock:
    """Stand-in for the mutex off Windows: an exclusive, non-blocking flock on the lock file."""

    def __init__(self, path: Path):
        """The lock is held while the file stays open."""
        self.path = Path(path)
        self.fd = None

    def create_exclusive(self) -> bool:
        """Take the lock; False when another process holds it."""
        import fcntl  # noqa: PLC0415 - POSIX only
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return False
        self.fd = fd
        return True

    def release(self) -> None:
        """Drop the lock."""
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


class InstanceLock:
    """One daemon per user: mutex (or flock) plus the PID and start-time lock file."""

    def __init__(self, folder: Path, *, mutex=None, pid: int | None = None, start_of=process_start_time):
        """*folder* is the daemon folder; *mutex* is injectable for tests."""
        self.path = Path(folder) / LOCK_FILE
        self.pid = pid or os.getpid()
        self.start_of = start_of
        if mutex is None:
            mutex = _Win32Mutex(DAEMON_MUTEX) if sys.platform == "win32" else _Flock(self.path.with_suffix(".flock"))
        self.mutex = mutex

    def acquire(self) -> None:
        """Take the lock or raise ``AlreadyRunning``; writes the lock file."""
        if not self.mutex.create_exclusive():
            raise AlreadyRunning(self.holder_info())
        record = {"pid": self.pid, "start": self.start_of(self.pid)}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(record) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)

    def holder_info(self) -> dict | None:
        """The lock file's holder and whether it is still that process."""
        holder = read_holder(self.path)
        if holder is None:
            return None
        return {"pid": holder.pid, "alive": holder.alive(self.start_of)}

    def release(self) -> None:
        """Remove our lock file (only if it is ours) and release the mutex."""
        holder = read_holder(self.path)
        if holder is not None and holder.pid == self.pid:
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass
        self.mutex.release()

    def __enter__(self):
        """Context manager form."""
        self.acquire()
        return self

    def __exit__(self, *exc) -> None:
        """Always release."""
        self.release()


def gpu_holder_path(folder: Path | None = None) -> Path:
    """``gpu_holder.json`` in *folder* (default: ``<hub>/daemon``, where the helper's own files live)."""
    if folder is None:
        import data_paths  # noqa: PLC0415 - loaded on use; the lock classes need no hub folder

        folder = data_paths.hub_root() / "daemon"
    return Path(folder) / GPU_HOLDER_FILE


def write_gpu_holder(who: dict, folder: Path | None = None, *, pid: int | None = None,
                     start_of=process_start_time) -> dict:
    """Record that this process holds the GPU lock, and return the record.

    *who* says what is using the card: ``kind`` (``helper`` or ``bench``), ``what`` (the work, for example
    ``translate``), and any of ``job_id``, ``run_id`` and ``project``. The pid and the process start time are
    added here: the start time is what tells a reused pid from the real holder (V7), so a stale record can
    be told apart from a live one. Written through a temporary file so a reader never sees half a record.
    """
    pid = pid or os.getpid()
    record = {"pid": pid, "start": start_of(pid), "since": datetime.now().astimezone().isoformat(timespec="seconds"),
              **{k: v for k, v in who.items() if v not in (None, "")}}
    path = gpu_holder_path(folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return record


def read_gpu_holder(folder: Path | None = None, *, start_of=process_start_time) -> dict | None:
    """Who holds the GPU lock now, or None when nothing says.

    A record whose process is gone (a crashed holder, or a reused pid with another start time) is stale: it
    is removed and ignored, so a waiter never names a program that no longer exists. An unreadable record
    counts as none for the same reason.
    """
    path = gpu_holder_path(folder)
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        holder = Holder(int(record["pid"]), record.get("start"))
    except (OSError, ValueError, KeyError, TypeError):
        # Missing is the normal idle case; a damaged file says nothing usable either way.
        return None
    if not holder.alive(start_of):
        # The holder ended without releasing (killed): the mutex is already free, so the record is cleaned.
        _remove_stale_holder(path, holder)
        return None
    return record


def _remove_stale_holder(path: Path, dead: Holder) -> None:
    """Remove the record at *path* only when it is still the *dead* holder's, never a newer holder's.

    Race this fixes: the reader read a record, judged its holder dead, and then a new holder took the GPU lock
    and replaced the file before the reader's ``unlink``; a plain ``unlink`` deleted the LIVE holder's record,
    so waiters stopped naming it. A re-read before ``unlink`` only narrows the window, so the file is first
    claimed by an atomic rename to a private name: whatever sat at *path* at that instant is what is judged.
    A record that is not the dead holder's (same pid and start time) is put back, untouched, and nothing is
    deleted. If the put-back finds yet another record already at *path*, that newer record wins and the claimed
    one (older) is dropped.
    """
    tomb = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex}.stale")
    try:
        # Atomic: afterwards the file at *path* is gone and the tomb holds exactly what was there.
        os.replace(path, tomb)
    except OSError:
        # Another reader cleaned it first, or the holder released: nothing left to remove.
        return
    try:
        claimed = json.loads(tomb.read_text(encoding="utf-8"))
        same = Holder(int(claimed["pid"]), claimed.get("start")) == dead
    except (OSError, ValueError, KeyError, TypeError):
        # Unreadable claimed file: it was not a valid live record, so dropping it matches the old behavior.
        same = True
    if not same:
        # A new holder wrote its record between the read and the claim: give it back (link fails if an even
        # newer record exists, which is the right outcome).
        try:
            os.link(tomb, path)
        except OSError:
            # No hard links here (or the put-back failed): move it back instead when nothing newer took the path,
            # so a live holder's record is never lost to the claim.
            if not path.exists():
                try:
                    os.replace(tomb, path)
                except OSError:
                    pass
    try:
        tomb.unlink()
    except OSError:
        # Read-only folder or already gone: a leftover tomb name is harmless (nothing reads it).
        pass


def clear_gpu_holder(folder: Path | None = None, *, pid: int | None = None) -> None:
    """Remove the holder record, but only when it is this process's (a later holder's record stays)."""
    pid = pid or os.getpid()
    path = gpu_holder_path(folder)
    try:
        if int(json.loads(path.read_text(encoding="utf-8")).get("pid", -1)) != pid:
            return
        path.unlink()
    except (OSError, ValueError, TypeError):
        # No record, or one that is not readable: nothing of ours to remove.
        pass


class GpuLock:
    """``Local\\saropa-gpu-llm``: held while a model may be loaded (Windows; a no-op elsewhere).

    ``who`` (set by the caller before ``acquire``) is written to ``gpu_holder.json`` when the lock is taken
    and removed on release, so a waiting tool can name the holder (the mutex itself cannot say).
    """

    def __init__(self, mutex=None, folder: Path | None = None, who: dict | None = None):
        """*mutex* is injectable; off Windows there is no GPU work, so the lock always succeeds."""
        if mutex is None and sys.platform == "win32":
            mutex = _Win32Mutex(GPU_MUTEX)
        self.mutex = mutex
        self.folder = folder
        self.who: dict = dict(who or {})
        self.last = None

    def acquire(self, timeout_ms: int = 0) -> bool:
        """True when held (``last`` says ``acquired`` or ``abandoned``); False on timeout."""
        if self.mutex is None:
            self.last = "acquired"
            return True
        self.last = self.mutex.wait(timeout_ms)
        held = self.last != "timeout"
        if held:
            self._record()
        return held

    def _record(self) -> None:
        """Write the holder record; a failure is noted and never stops the work (the lock itself is held)."""
        try:
            write_gpu_holder(self.who or {"kind": "helper"}, self.folder)
        except OSError as exc:
            # The record is information for waiters; losing it must not fail a job that holds the lock.
            from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

            crash.note("gpu lock holder record", exc)

    def release(self) -> None:
        """Release (after the model is unloaded, plan 6.5) and remove the holder record.

        Safe to call twice: the second call finds nothing held. The record stays when Windows refused the
        release, because the lock is then still held and the record is still true.
        """
        if self.mutex is not None:
            released = self.mutex.release()
            if released is not False:
                clear_gpu_holder(self.folder)


class JobObject:
    """Children die with the daemon (Windows Job Object, kill on close)."""

    def __init__(self, kernel32=None):
        """Create the job and set kill-on-close; *kernel32* injectable for tests."""
        if kernel32 is None:
            if sys.platform != "win32":
                raise OSError("JobObject needs Windows")
            import ctypes  # noqa: PLC0415
            kernel32 = ctypes.windll.kernel32
        self.k32 = kernel32
        self.handle = self.k32.CreateJobObjectW(None, None)
        if not self.handle:
            raise OSError("CreateJobObjectW failed")
        info = self._limit_info()
        if not self.k32.SetInformationJobObject(self.handle, JobObjectExtendedLimitInformation, info[0], info[1]):
            raise OSError("SetInformationJobObject failed")

    def _limit_info(self):
        """(pointer, size) of JOBOBJECT_EXTENDED_LIMIT_INFORMATION with kill-on-close set."""
        import ctypes  # noqa: PLC0415
        from ctypes import wintypes  # noqa: PLC0415

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [(n, ctypes.c_ulonglong) for n in ("ReadOperationCount", "WriteOperationCount",
                                                          "OtherOperationCount", "ReadTransferCount",
                                                          "WriteTransferCount", "OtherTransferCount")]

        class BASIC(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class EXTENDED(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", BASIC), ("IoInfo", IO_COUNTERS),
                        ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

        info = EXTENDED()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        self._info = info   # kept alive for the call
        return ctypes.byref(info), ctypes.sizeof(info)

    def assign(self, process_handle) -> None:
        """Put a started child into the job (call right after it starts)."""
        if not self.k32.AssignProcessToJobObject(self.handle, process_handle):
            raise OSError("AssignProcessToJobObject failed")

    def close(self) -> None:
        """Closing the last handle kills every process in the job."""
        if self.handle:
            self.k32.CloseHandle(self.handle)
            self.handle = None
