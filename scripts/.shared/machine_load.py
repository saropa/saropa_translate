"""Say why a test run is going to be slow, and what to do about it, before it starts.

Why: a publish with 0.4 GB of memory free ran its tests on 1 worker instead of
17 (about 6 minutes instead of 1) while Firefox held 19.7 GB and a forgotten
``python.exe -`` kept a CPU core busy. Nothing on screen said so.

``assess`` returns the lines to print: one neutral line when nothing is wrong,
otherwise each problem with its fix in the same block (docs/UI_STYLE_GUIDE.md:
no warning without its fix). Nothing is ever closed or stopped from here; the
fix is text for the person to act on.

Standard library only: processes are read with the Windows API through ctypes;
PowerShell is started only to read the command line of a process that is
already known to be busy. A probe that fails leaves its part out; it never
raises, because a release must not stop over a speed hint.
"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime

import test_parallel

GB = 1024 ** 3
# How long the CPU use of every process is watched; long enough to tell a busy loop from a blip.
SAMPLE_SECONDS = 1.0
# The share of one core, over the sample, that counts as "using a full core".
BUSY_CORES = 0.8
# How many memory holders and busy processes are named; more would bury the fix.
HOLDERS_SHOWN = 4
HOGS_SHOWN = 3
# A program holding less than this is not worth asking anyone to close.
WORTH_CLOSING_GB = 0.5
# The command line is cut to this many characters: enough to recognize the process.
COMMAND_SHOWN = 80
# Seconds the PowerShell command-line lookup may take on a PC that is short of memory.
COMMAND_TIMEOUT = 10
# Parts of Windows: they are shown as memory holders but nobody is told to close or stop them.
SYSTEM_NAMES = frozenset({
    "system", "registry", "memory compression", "memcompression", "secure system", "smss.exe", "csrss.exe",
    "wininit.exe", "winlogon.exe", "services.exe", "lsass.exe", "svchost.exe", "dwm.exe", "explorer.exe",
    "fontdrvhost.exe", "msmpeng.exe", "vmmem", "vmmemwsl",
})


@dataclass
class Proc:
    """One running process as one sample saw it."""

    pid: int
    parent: int
    name: str
    # Bytes of memory that closing it would give back (its own pages that are in RAM).
    memory: int = 0
    # Processor seconds used since it started; two samples give its use now.
    cpu: float = 0.0
    # Start time as seconds since 1970; 0 when Windows did not say.
    started: float = 0.0


@dataclass
class Report:
    """What to print before the tests, and what to repeat after them."""

    # (color name or "", text) per line.
    lines: list[tuple[str, str]] = field(default_factory=list)
    # One sentence (reason and fix) when fewer workers run than could; "" otherwise.
    summary: str = ""


def processes() -> list[Proc] | None:
    """Every process this user may read, or None where there is no way to ask (not Windows)."""
    # The calls below exist on Windows only; elsewhere the report goes without process names.
    if os.name != "nt":
        return None
    from ctypes import wintypes  # noqa: PLC0415 - Windows only

    class Entry(ctypes.Structure):
        """PROCESSENTRY32W: one row of the process snapshot."""

        _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD),
                    ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                    ("parent", wintypes.DWORD), ("priority", ctypes.c_long), ("flags", wintypes.DWORD),
                    ("name", ctypes.c_wchar * 260)]

    class Memory(ctypes.Structure):
        """PROCESS_MEMORY_COUNTERS_EX."""

        _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (label, ctypes.c_size_t) for label in
            ("peak_working", "working", "peak_paged", "paged", "peak_nonpaged", "nonpaged",
             "pagefile", "peak_pagefile", "private")]

    # A private handle to the library, so these argument types do not leak into other callers.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    kernel.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Memory), wintypes.DWORD]

    # 0x2: TH32CS_SNAPPROCESS, the list of processes.
    snapshot = kernel.CreateToolhelp32Snapshot(0x2, 0)
    # INVALID_HANDLE_VALUE: no list could be taken.
    if snapshot == wintypes.HANDLE(-1).value:
        return None
    found: list[Proc] = []
    try:
        entry = Entry()
        entry.size = ctypes.sizeof(Entry)
        more = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            proc = Proc(entry.pid, entry.parent, entry.name)
            # 0x1000: PROCESS_QUERY_LIMITED_INFORMATION, allowed without admin for most processes.
            # PID 0 is the idle process, whose "CPU use" is the unused CPU.
            handle = kernel.OpenProcess(0x1000, False, entry.pid) if entry.pid else None
            if handle:
                try:
                    _measure(kernel, wintypes, handle, proc, Memory())
                finally:
                    kernel.CloseHandle(handle)
            # An unreadable process is kept (with zeros) so the parent chain stays whole.
            found.append(proc)
            more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    return found


def _measure(kernel, wintypes, handle, proc: Proc, memory) -> None:
    """Fill in *proc*'s memory, processor time and start time from its open *handle*."""
    times = [wintypes.FILETIME() for _ in range(4)]
    if kernel.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
        # FILETIME counts 100-nanosecond steps; created, exited, kernel, user in that order.
        created, _exited, system, user = [(t.dwHighDateTime << 32) | t.dwLowDateTime for t in times]
        proc.cpu = (system + user) / 1e7
        # 11644473600 seconds lie between 1601 (FILETIME's start) and 1970.
        proc.started = created / 1e7 - 11644473600
    memory.size = ctypes.sizeof(memory)
    if kernel.K32GetProcessMemoryInfo(handle, ctypes.byref(memory), memory.size):
        # The smaller of the two: the working set counts shared pages once per process (a browser
        # with 20 processes would be overstated), private bytes count pages already swapped out.
        proc.memory = min(memory.working, memory.private)


def own_tree(procs: list[Proc], me: int) -> tuple[set[int], set[int]]:
    """(this process and its parents, those plus everything this process started).

    These are the publish itself: they are never reported as in the way, and the
    names of the parents (the terminal, the editor) are never suggested for closing.
    """
    by_pid = {p.pid: p for p in procs}
    parents = {me}
    current = by_pid.get(me)
    while current:
        parent = by_pid.get(current.parent)
        # Windows reuses process IDs: a "parent" that started after its child is a stranger.
        if not parent or parent.pid in parents or (parent.started and parent.started > current.started):
            break
        parents.add(parent.pid)
        current = parent
    tree = {me}
    grew = True
    while grew:
        children = {p.pid for p in procs if p.parent in tree and p.pid not in tree
                    and p.started >= by_pid.get(p.parent, p).started}
        grew = bool(children)
        tree |= children
    return parents, tree | parents


def memory_holders(procs: list[Proc], skip: set[int]) -> list[tuple[str, float]]:
    """(program name, GB) of the largest memory users, all processes of one name added up."""
    totals: dict[str, float] = {}
    for proc in procs:
        if proc.pid not in skip and proc.memory:
            totals[proc.name] = totals.get(proc.name, 0.0) + proc.memory / GB
    return sorted(totals.items(), key=lambda item: item[1], reverse=True)


def busy(before: list[Proc], after: list[Proc], seconds: float, skip: set[int]) -> list[Proc]:
    """Processes outside *skip* that used about a full core between the two samples, busiest first."""
    # The start time is part of the key, so a reused process ID is not compared with its predecessor.
    earlier = {(p.pid, p.started): p.cpu for p in before}
    used = [(proc.cpu - earlier[(proc.pid, proc.started)], proc) for proc in after
            if proc.pid and proc.pid not in skip and (proc.pid, proc.started) in earlier]
    return [proc for spent, proc in sorted(used, key=lambda item: item[0], reverse=True)
            if spent >= BUSY_CORES * seconds]


def command_lines(pids: list[int]) -> dict[int, str]:
    """The command line of each of *pids*, as far as Windows will tell; {} when it will not."""
    if os.name != "nt" or not pids:
        return {}
    wanted = " OR ".join(f"ProcessId={int(pid)}" for pid in pids)
    script = (f"Get-CimInstance Win32_Process -Filter '{wanted}' | "
              "Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress")
    try:
        shown = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                               capture_output=True, text=True, errors="replace", timeout=COMMAND_TIMEOUT,
                               stdin=subprocess.DEVNULL, check=False)
        rows = json.loads(shown.stdout or "[]")
        # One result comes back as an object, several as a list.
        rows = rows if isinstance(rows, list) else [rows]
        return {int(row["ProcessId"]): str(row.get("CommandLine") or "") for row in rows}
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError):
        # The process is still named and can still be stopped by its ID.
        return {}


def _clock(started: float) -> str:
    """A start time on a 12-hour clock, with the date when it was not today."""
    if started <= 0:
        return "unknown"
    when = datetime.fromtimestamp(started)
    text = when.strftime("%I:%M %p").lstrip("0")
    return text if when.date() == datetime.now().date() else f"{when:%b} {when.day}, {text}"


def _memory_fix(holders: list[tuple[str, float]], keep: set[str], short: float) -> str:
    """The act that frees memory: close the largest programs until *short* GB is covered."""
    closing: list[str] = []
    freed = 0.0
    for name, size in holders:
        # Windows' own parts cannot be closed, and closing a parent would end this run's terminal.
        if name.lower() in SYSTEM_NAMES or name.lower() in keep or size < WORTH_CLOSING_GB:
            continue
        closing.append(name)
        freed += size
        if freed >= short:
            break
    # Nothing named is worth closing (or no process list): the act is still said plainly.
    if not closing:
        return f"Close other programs to free {short:.1f} GB, then run again"
    return f"Close {' and '.join(closing)} to free about {freed:.1f} GB, then run again"


def assess(units: int, workers: int, free: float | None, *, sample: float = SAMPLE_SECONDS,
           probe=None, commands=None, sleep=time.sleep) -> Report:
    """The report for a run of *units* test files on *workers* workers with *free* GB of memory.

    *probe*, *commands* and *sleep* stand in for the real process list, command
    line lookup and wait in tests.
    """
    probe = probe or processes
    commands = commands or command_lines
    # The most that could run: one per core, and never more than there are files.
    most = max(1, min(os.cpu_count() or 1, units))
    before = after = None
    try:
        before = probe()
        if before is not None:
            sleep(sample)
            after = probe()
    except Exception:  # noqa: BLE001 - a speed hint must never end a release
        after = None
    parents: set[int] = set()
    skip: set[int] = set()
    if after:
        try:
            parents, skip = own_tree(after, os.getpid())
        except Exception:  # noqa: BLE001 - without the tree no process can safely be blamed
            after = None
    report = Report()
    if workers < most:
        _reduced(report, workers, most, free, after, parents, skip)
    hogs: list[Proc] = []
    if before and after:
        try:
            hogs = busy(before, after, sample, skip)[:HOGS_SHOWN]
            _hogs(report, hogs, commands([p.pid for p in hogs]) if hogs else {})
        except Exception:  # noqa: BLE001 - see above
            report.lines.append(("", "[test] speed: busy processes could not be listed"))
    # All workers: say so in one neutral line, ahead of any busy process.
    if workers >= most:
        calm = "; no other process is using a full CPU core" if after and not hogs else ""
        report.lines.insert(0, ("", f"[test] speed: {workers} of {most} workers{calm}"))
    return report


def _reduced(report: Report, workers: int, most: int, free: float | None, procs: list[Proc] | None,
             parents: set[int], skip: set[int]) -> None:
    """Add the block for fewer workers than possible: why, who holds the memory, and the fix."""
    needed = test_parallel.MEMORY_RESERVE_GB + most * test_parallel.MEMORY_PER_WORKER_GB
    head = f"[test] SLOW RUN: {workers} of {most} workers"
    # Enough memory for every worker means the owner's own cap is what lowered the count.
    if free is None or free >= needed - 1e-9:
        why = f"{test_parallel.WORKERS_ENV} limits the count"
        fix = f"Remove-Item Env:{test_parallel.WORKERS_ENV}   (then run again)"
        report.lines += [("yellow", f"{head} because {why}"), ("yellow", f"[test]   fix: {fix}")]
    else:
        why = f"only {free:.1f} GB RAM free, {needed:.1f} GB is needed for all {most}"
        report.lines.append(("yellow", f"{head}: {why}"))
        holders: list[tuple[str, float]] = []
        keep: set[str] = set()
        if procs:
            try:
                # This run's own processes are left out; its parents' names are never suggested.
                holders = memory_holders(procs, skip)
                keep = {p.name.lower() for p in procs if p.pid in parents}
            except Exception:  # noqa: BLE001 - the reason and a general fix still show
                holders = []
        if holders:
            shown = ", ".join(f"{name} {size:.1f} GB" for name, size in holders[:HOLDERS_SHOWN])
            report.lines.append(("", f"[test]   top memory: {shown}"))
        fix = _memory_fix(holders, keep, needed - free)
        report.lines.append(("yellow", f"[test]   fix: {fix}"))
    report.summary = f"slow run, {workers} of {most} workers: {why}. Fix: {fix}"


def _hogs(report: Report, hogs: list[Proc], lines: dict[int, str]) -> None:
    """Add one block per busy process: what it is and how to stop it."""
    for proc in hogs:
        command = " ".join(lines.get(proc.pid, "").split()) or "(command line unavailable)"
        if len(command) > COMMAND_SHOWN:
            command = command[:COMMAND_SHOWN - 3] + "..."
        report.lines.append(("yellow", f"[test] SLOW RUN: {proc.name} (PID {proc.pid}, started "
                                       f"{_clock(proc.started)}) is using a full CPU core: {command}"))
        # Windows' own processes must not be stopped; waiting is the fix there.
        if proc.name.lower() in SYSTEM_NAMES:
            report.lines.append(("yellow", "[test]   fix: it is part of Windows; wait for it to finish, "
                                           "then run again"))
        else:
            report.lines.append(("yellow", f"[test]   fix, if you do not need it: Stop-Process -Id {proc.pid}"))
