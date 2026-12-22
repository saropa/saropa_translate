"""Windows signals for admission, through ctypes (WS11 task 4; CLOUD written, LOCAL-VERIFY).

Two layers, so the cloud can test everything except the Win32 calls:

* ``Win32Native``: the raw calls, one method each. Imported only on Windows
  (``ctypes.windll``); every signature below must be checked against the
  Windows SDK on the owner's PC (``bugs/human/WS11_DAEMON_ON_WINDOWS.md``).
* ``WindowsSignals``: turns the raw values into a ``signals.Snapshot``
  (states by name, own process excluded, busy-process rule, CPU minus the
  daemon's own). A reading that fails becomes ``None``, which admission
  treats as blocking.

Raw calls (plan 6.4):

| Signal | Call |
|---|---|
| idle time | ``user32.GetLastInputInfo`` and ``kernel32.GetTickCount`` (same 32-bit tick base) |
| fullscreen | ``shell32.SHQueryUserNotificationState`` |
| free RAM | ``hub.pc_profile.live`` (``GlobalMemoryStatusEx``, WS18) |
| VRAM and GPU load | NVML (``nvml.dll``: ``nvmlDeviceGetMemoryInfo``, ``nvmlDeviceGetUtilizationRates``); else WS18's read-only ``nvidia-smi`` query for VRAM |
| other GPU processes | PDH ``\\GPU Process Memory(*)\\Local Usage`` (memory resident on the card per process; ``nvidia-smi`` shows N/A under WDDM) |
| CPU | PDH ``\\Processor(_Total)\\% Processor Time`` minus the daemon's own (``time.process_time``) |
| Ollama CPU (reported only) | ``kernel32.GetProcessTimes`` of each Ollama process over the same interval and scale |
| power | ``kernel32.GetSystemPowerStatus`` |
| busy processes | Toolhelp32 snapshot: image name and parent of every process; ``ntdll.NtQueryInformationProcess`` for the command line of a ``dart.exe`` that would block |
| keep awake | ``kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)`` (display may sleep, D25) |
"""
from __future__ import annotations

import ntpath
import os
import re
import sys
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from . import clock as _clock
from . import signals as sg

# SHQueryUserNotificationState result values (QUERY_USER_NOTIFICATION_STATE, shellapi.h).
QUNS = {1: sg.NOTIFY_NOT_PRESENT, 2: sg.NOTIFY_BUSY, 3: sg.NOTIFY_D3D_FULLSCREEN, 4: sg.NOTIFY_PRESENTATION,
        5: sg.NOTIFY_ACCEPTS, 6: sg.NOTIFY_QUIET_TIME, 7: sg.NOTIFY_APP}
# Shortest span between two PDH collections for a rate counter such as
# % Processor Time. Shorter spans read 0 or 100 percent, or fail, because
# Windows updates idle time on its clock tick (measured on the owner's PC).
MIN_PDH_INTERVAL_S = 1.0
# SetThreadExecutionState flags (winbase.h).
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
# The Ollama server and its model runners (their CPU is monitored).
OLLAMA_IMAGES = frozenset({"ollama.exe", "ollama app.exe", "llama-server.exe", "ollama_llama_server.exe"})
# Images whose GPU memory is ours: the daemon itself and the Ollama server it owns.
OWN_GPU_IMAGES = OLLAMA_IMAGES
# Known limit of the resident figure: when the card is oversubscribed Windows moves
# memory off it, so a paged-out game can hold less than the 1 GiB limit here. The
# notification state still catches a fullscreen game; a windowed one while our model
# is loaded can be missed. Total committed is no substitute: dwm.exe alone had
# 1012 MiB, at the limit, which would block every job.
# Per-process GPU counter. Fix: "Dedicated Usage" is not usable. On the owner's PC it
# gave dwm.exe 3150 MiB against 1012 MiB total committed, and its per-process sum
# (7488 MiB) exceeded what the whole card had in use (4622 MiB). "Local Usage" (memory
# resident on the card) agreed with the adapter's own local figure (3106 vs 3025 MiB).
GPU_PROCESS_COUNTER = "\\GPU Process Memory(*)\\Local Usage"
# Busy processes (plan 6.4: flutter, dart analyze, dart test, npm run compile,
# publish scripts) are found by image and parent chain: one of these images
# whose ancestors include a shell was started from a terminal (a build, test or
# publish). Exception: an editor also starts some background servers through
# cmd.exe, so a dart.exe that would block is let through when its command line
# is one of the known server signatures (``is_editor_background``).
# node.exe is NOT here: it runs Claude Code, language servers and editor hosts all day, so the image alone
# proves nothing. It is judged by command line (``node_build_label``) in ``busy_processes``.
# python.exe / py.exe / pythonw.exe are NOT here: any python under a shell (the hub's own jobs, scripts the
# owner runs) blocked every start, and the image alone proves no build, test or publish.
TOOL_IMAGES = frozenset({"dart.exe", "dartaotruntime.exe", "flutter.exe", "npm.exe", "npx.exe",
                         "msbuild.exe", "gradle.exe", "java.exe"})
SHELL_IMAGES = frozenset({"cmd.exe", "powershell.exe", "pwsh.exe", "bash.exe", "wsl.exe", "windowsterminal.exe"})
# One argument of a Windows command line: quoted and unquoted parts with no space between
# them ('--packages="a b"' is one argument). Escaped quotes do not occur in these paths.
_ARG = re.compile(r'(?:"[^"]*"|[^\s"])+')
# The saropa_lints analysis server's script, from a source checkout or the pub cache
# ("saropa_lints-17.2.0"). Anchored on both folders so another lsp_server.dart still blocks.
_LINTS_LSP = re.compile(r"[\\/]saropa_lints(-\d[\w.+-]*)?[\\/]bin[\\/]lsp_server\.dart$", re.IGNORECASE)
# The one list of what node can run that is a build, test or publish: script file name without extension.
# It is an allow list, so assistants, language servers and editor hosts need no "never a build" list: their
# scripts (cli, tsserver, eslintServer) are simply not on it.
_NODE_BUILD_TOOLS = frozenset({"tsc", "vsce", "ovsx", "jest", "vitest", "webpack", "esbuild", "mocha", "rollup"})
# Entry scripts whose file name says nothing: (npm package folder, script name) -> the tool above.
# Why: webpack's command line runs as webpack-cli/bin/cli.js, and "cli" alone is also Claude Code.
_NODE_PACKAGE_ENTRY = {("webpack-cli", "cli"): "webpack"}
# npm/npx/yarn/pnpm wrappers that node runs, and the sub-commands of them that build, test or publish.
_NODE_PACKAGE_CLIS = frozenset({"npm-cli", "npx-cli", "yarn", "pnpm"})
_NODE_PACKAGE_BUILD_CMDS = frozenset({"run", "run-script", "test", "t", "build", "ci", "install", "i",
                                      "publish", "pack", "exec", "compile", "package"})
# Node's own options that take their value as the next argument (the value is not the script).
_NODE_VALUE_OPTIONS = frozenset({"-r", "--require", "--import", "--loader", "--experimental-loader",
                                 "--conditions", "-C"})
# Flags of a long-lived server or watcher; "--watch=..." counts too unless it is "=false".
_NODE_STAYS_FLAGS = frozenset({"--watch", "--watchall", "--serve", "--servedir", "--stdio", "--node-ipc"})
# Tools whose "-w" means watch. Jest's -w is the worker count and npm's is the workspace.
_NODE_SHORT_WATCH_TOOLS = frozenset({"tsc", "vitest", "webpack", "rollup", "mocha"})
# Sub-command (or npm script name) words that start a watcher or dev server.
# Only these tools take one as a sub-command: for jest or mocha "dev" is just a test or file filter.
_NODE_SUBCOMMAND_TOOLS = frozenset({"vitest", "webpack"})
_NODE_STAYS_WORDS = frozenset({"watch", "serve", "dev", "start"})
# PDH GPU Process Memory instance names: "pid_1234_luid_0x..._phys_0".
_PDH_PID = re.compile(r"^pid_(\d+)_")


@dataclass(frozen=True)
class Proc:
    """One row of the process table."""

    pid: int
    ppid: int
    image: str


def notification_name(value: int | None) -> str | None:
    """The ``signals.NOTIFY_*`` name of a raw QUNS value; None when unknown."""
    return QUNS.get(value) if value is not None else None


def idle_seconds(last_input_tick: int, now_tick: int) -> float:
    """Seconds since the last input, with the 32-bit tick wrap (every 49.7 days) handled."""
    return ((now_tick - last_input_tick) & 0xFFFFFFFF) / 1000.0


def pdh_pid(instance: str) -> int | None:
    """The process id in a PDH GPU instance name, or None."""
    match = _PDH_PID.match(instance)
    return int(match.group(1)) if match else None


def gpu_by_process(instances: Mapping[str, float], procs: Iterable[Proc], own_pids: set[int]) -> dict[str, int]:
    """Resident GPU bytes per other process image (summed over adapters and its processes), ours excluded."""
    names = {p.pid: p.image for p in procs}
    out: dict[str, int] = {}
    for instance, value in instances.items():
        pid = pdh_pid(instance)
        # Unparsable instance, our own process, or Ollama (whose memory is our model).
        if pid is None or pid in own_pids:
            continue
        image = names.get(pid, f"pid {pid}")
        if image.lower() in OWN_GPU_IMAGES:
            continue
        out[image] = out.get(image, 0) + int(value)
    return out


def ancestors(pid: int, procs: Mapping[int, Proc], limit: int = 32) -> list[Proc]:
    """The parent chain of *pid* (nearest first); stops at a loop, a gap or *limit*."""
    chain, seen = [], {pid}
    current = procs.get(pid)
    while current is not None and len(chain) < limit:
        parent = procs.get(current.ppid)
        # PIDs are reused: a parent that is the process itself or already seen ends the chain.
        if parent is None or parent.pid in seen:
            break
        chain.append(parent)
        seen.add(parent.pid)
        current = parent
    return chain


def is_editor_background(image: str, command_line: str | None) -> bool:
    """True when this is a background server an editor starts on its own, not a build, test or publish.

    Only dart.exe, and only the signatures seen on the owner's PC with VS Code
    open. Each is matched on the shape of the arguments, so ``dart test``,
    ``dart analyze``, ``flutter build`` and the like never match, even when a
    path or an argument contains one of these words. An unknown command line is
    False: the process keeps counting as busy.
    """
    # Other programs are not covered, and without a command line nothing can be proven.
    if image.lower() != "dart.exe" or not command_line:
        return False
    # Drop the quotes (they differ between cmd.exe and the editor) and the program path.
    args = [a.replace('"', "") for a in _ARG.findall(command_line)][1:]
    # Skip the Dart VM options before the command or script (--packages=, --old_gen_heap_size=).
    while args and args[0].startswith("--"):
        args = args[1:]
    # Nothing but the program and its options: not a known server.
    if not args:
        return False
    head, rest = args[0], args[1:]
    # Dart analysis server as an editor runs it: LSP protocol plus the editor's client id.
    if head == "language-server":
        return "--protocol=lsp" in rest and any(a.startswith("--client-id=") for a in rest)
    # Dart Tooling Daemon in machine mode.
    if head == "tooling-daemon":
        return rest == ["--machine"]
    # DevTools server: embedded in the editor, or started by the Flutter daemon with no browser.
    if head == "devtools":
        return rest == ["--no-launch-browser"] or ("--machine" in rest and "--allow-embedding" in rest)
    # Flutter device daemon ("flutter daemon"): the tool snapshot with that one argument.
    if re.split(r"[\\/]", head)[-1].lower() == "flutter_tools.snapshot":
        return rest == ["daemon"]
    # saropa_lints analysis server: the script alone, with no further arguments.
    return not rest and _LINTS_LSP.search(head) is not None


def _node_tool(script: str) -> str | None:
    """The build tool or package manager a script path is, from its file name and npm package folder.

    Why: no other folder is looked at, so a project in "build", "test" or "claude-notes" changes nothing.
    """
    # normpath folds the "node_modules\\.bin\\..\\pkg" form npm's .cmd shims pass.
    parts = ntpath.normpath(script).lower().split("\\")
    stem = re.sub(r"\.(c|m)?js$", "", parts[-1])
    # A known file name is enough: it also covers installs outside node_modules (yarn's own folder).
    if stem in _NODE_BUILD_TOOLS or stem in _NODE_PACKAGE_CLIS:
        return stem
    # Otherwise the package is the folder after the LAST node_modules (nested installs sit deeper).
    for i in range(len(parts) - 2, -1, -1):
        if parts[i] == "node_modules":
            return _NODE_PACKAGE_ENTRY.get((parts[i + 1], stem))
    return None


def _node_stays_running(tool: str, rest: list[str]) -> bool:
    """True when the arguments make *tool* a server or watcher, which never ends by itself."""
    for arg in rest:
        flag, _, value = arg.partition("=")
        # "--watch=false" and "--watchAll=false" turn watching off, so that run does end.
        if flag in _NODE_STAYS_FLAGS and value != "false":
            return True
        # "-w" is only read as watch where the tool defines it so.
        if arg == "-w" and tool in _NODE_SHORT_WATCH_TOOLS:
            return True
    if tool not in _NODE_SUBCOMMAND_TOOLS:
        return False
    words = [a for a in rest if not a.startswith("-")]
    # webpack's flags take separate values ("--mode development serve"), so its word can be anywhere.
    if tool == "webpack":
        return any(w in ("serve", "watch") for w in words)
    # vitest takes its sub-command first; later words are filters or option values.
    return bool(words) and words[0] in _NODE_STAYS_WORDS


def node_build_label(command_line: str | None) -> str | None:
    """"node.exe (tsc)"-style label when this node.exe is a real build, test or publish; None otherwise.

    Why: ``node.exe`` is on every dev PC (Claude Code, language servers, npm helpers), so treating the
    image as busy held idle jobs for 11+ minutes. Only a known build tool script, or an npm-style
    wrapper run with a build/test/publish sub-command, counts. An unreadable command line is None: unlike
    dart, node cannot be assumed busy, because nearly always it is not a build.
    """
    if not command_line:
        return None
    # Drop the quotes and the program path; what remains is the script and its arguments.
    args = [a.replace('"', "") for a in _ARG.findall(command_line)][1:]
    # Skip node's own options before the script, with the separate value some of them take.
    while args and args[0].startswith("-"):
        args = args[2 if args[0] in _NODE_VALUE_OPTIONS else 1:]
    if not args:
        return None
    tool = _node_tool(args[0])
    # Flags and words are compared in one case.
    rest = [a.lower() for a in args[1:]]
    if tool in _NODE_BUILD_TOOLS:
        # A watcher or dev server is never a build to wait for.
        return None if _node_stays_running(tool, rest) else f"node.exe ({tool})"
    if tool not in _NODE_PACKAGE_CLIS:
        return None
    words = [a for a in rest if not a.startswith("-")]
    sub = words[0] if words else ""
    # Server and watch flags passed through to the script ("npm test -- --watch") still apply.
    if sub not in _NODE_PACKAGE_BUILD_CMDS or _node_stays_running(tool, [a for a in rest if a.startswith("-")]):
        return None
    # "run watch:ts", "run dev:server" and "run test:watch" are watchers; "run build:dev" is a build.
    if sub in ("run", "run-script") and len(words) > 1:
        name = words[1].split(":")
        if name[0] in _NODE_STAYS_WORDS or "watch" in name:
            return None
    # "exec vite dev": the words after exec are the command being run.
    if sub == "exec" and _NODE_STAYS_WORDS.intersection(words[1:]):
        return None
    return f"node.exe ({tool.removesuffix('-cli')} {sub})"


def busy_processes(procs: Iterable[Proc], own_pid: int,
                   command_line: Callable[[int], str | None] | None = None) -> tuple[str, ...]:
    """Tool processes started from a terminal, excluding the daemon's own tree (sorted image names).

    *command_line* reads one process's command line (None when it cannot); it is
    asked about a dart.exe that would otherwise block (to let editor background
    servers through) and about every node.exe (``node_build_label``: only real
    builds count). Without it dart blocks and node never does.
    """
    table = {p.pid: p for p in procs}
    own = {own_pid} | {p.pid for p in ancestors(own_pid, table)}
    found = set()
    for proc in table.values():
        if proc.pid in own:
            continue
        if proc.image.lower() == "node.exe":
            # Judged by command line, not image (see ``node_build_label``).
            chain = ancestors(proc.pid, table)
            if (command_line is not None and any(a.image.lower() in SHELL_IMAGES for a in chain)
                    and not any(a.pid == own_pid for a in chain)):
                label = node_build_label(command_line(proc.pid))
                if label:
                    found.add(label)
            continue
        if proc.image.lower() not in TOOL_IMAGES:
            continue
        chain = ancestors(proc.pid, table)
        # Started under a shell, and not one of the daemon's own ancestors' children chain.
        if any(a.image.lower() in SHELL_IMAGES for a in chain) and not any(a.pid == own_pid for a in chain):
            # An editor's own server under cmd.exe is not a build. Read the command line only
            # for dart.exe, so no other program's arguments are ever looked at.
            if (command_line is not None and proc.image.lower() == "dart.exe"
                    and is_editor_background(proc.image, command_line(proc.pid))):
                continue
            found.add(proc.image)
    return tuple(sorted(found))


def ollama_cpu_pct(before: Mapping[int, float] | None, after: Mapping[int, float] | None,
                   wall: float, cpus: int) -> float | None:
    """Ollama's share of all CPUs between two samples of {pid: CPU seconds used}.

    None (unknown) when either sample failed, no time passed, or an Ollama
    process ended inside the interval: its CPU since the first sample cannot
    be read, and leaving it out would understate. One that started inside the
    interval counts in full (all its CPU time falls in it), so loading a model
    does not make the share unknown. No Ollama process in both is a known 0.
    """
    if before is None or after is None or wall <= 0 or not before.keys() <= after.keys():
        return None
    used = [after[pid] - before.get(pid, 0.0) for pid in after]
    # A total that went down means the process id now belongs to another process.
    if any(seconds < 0 for seconds in used):
        return None
    return 100.0 * sum(used) / (wall * cpus)


class CpuMeter:
    """Other processes' CPU: total minus the daemon's own share since the last reading."""

    def __init__(self, cpus: int | None = None, process_time=time.process_time, monotonic=time.monotonic):
        """*cpus* defaults to ``os.cpu_count()``; the time functions are injectable for tests."""
        self.cpus = cpus or os.cpu_count() or 1
        self._pt, self._mono = process_time, monotonic
        self.restart()

    def restart(self) -> None:
        """Start the own-CPU interval now (called when the PDH counter is primed, so both span the same time)."""
        self._last = (self._pt(), self._mono())
        # Length of the last interval ``other`` measured; Ollama's share uses the same one.
        self.wall = 0.0

    def other(self, total_pct: float | None) -> float | None:
        """*total_pct* (PDH, all CPUs) minus the daemon's own percent over the same interval."""
        pt, mono = self._pt(), self._mono()
        used, wall = pt - self._last[0], mono - self._last[1]
        self._last = (pt, mono)
        self.wall = wall
        if total_pct is None:
            return None
        own = 100.0 * used / (wall * self.cpus) if wall > 0 else 0.0
        return max(0.0, total_pct - own)


class WindowsSignals:
    """``signals.Signals`` from a native layer (``Win32Native`` on the owner's PC)."""

    def __init__(self, clock: _clock.Clock, native=None, resources=None, own_pid: int | None = None,
                 cpu: CpuMeter | None = None, monotonic=time.monotonic):
        """*native* and *resources* default to the real Windows readers; *monotonic* is injectable for tests."""
        self.clock = clock
        self.native = native if native is not None else Win32Native()
        self.resources = resources
        self.own_pid = own_pid or os.getpid()
        self.cpu = cpu or CpuMeter()
        self._mono = monotonic
        # Last CPU reading and when it was taken; None until the first one.
        self._cpu_at: float | None = None
        self._cpu_value: float | None = None
        # True once the counter is primed and the own-CPU interval restarted with it.
        self._primed = False
        # Ollama's CPU seconds at the last collection, and its share over that interval.
        self._ollama_times: dict[int, float] | None = None
        self._ollama_pct: float | None = None

    def _try(self, fn, *args):
        """Call one reader; any failure is an unknown reading (``None``)."""
        try:
            return fn(*args)
        except Exception as exc:  # noqa: BLE001 - one failed reader must not stop the others
            # Logged with the reader's name (was silent) so a counter that is always unknown can be traced.
            from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

            crash.note(f"signals_windows reader {getattr(fn, '__name__', repr(fn))}", exc)
            return None

    def _ram(self) -> tuple[int | None, int | None]:
        """(free RAM, total RAM) from the WS18 live reader."""
        if self.resources is None:
            return None, None
        reading = self.resources.free_ram()
        return reading.free, getattr(reading, "total", None)

    def _vram(self) -> tuple[int | None, float | None, int | None]:
        """(free VRAM, utilization, total VRAM): NVML first; VRAM from WS18's nvidia-smi query otherwise."""
        nvml = self._try(self.native.nvml)
        if nvml is not None:
            # The total NVML read with the free figure; a native layer without it leaves it unknown.
            return (*nvml, self._try(lambda: self.native.nvml_total()))
        if self.resources is None:
            return None, None, None
        readings = self._try(self.resources.free_vram) or []
        free = [r.free for r in readings if r.free is not None]
        totals = [t for t in (getattr(r, "total", None) for r in readings) if t is not None]
        # The largest card of each: a need is impossible only when no card could ever hold it.
        return (max(free) if free else None), None, (max(totals) if totals else None)

    def _ollama_sample(self) -> dict[int, float] | None:
        """{pid: CPU seconds used} of every Ollama process now; None when any cannot be read."""
        procs = self._try(self.native.processes)
        # An empty listing is a failed one (see read).
        if not procs:
            return None
        times = {p.pid: self._try(self.native.process_cpu_seconds, p.pid)
                 for p in procs if p.image.lower() in OLLAMA_IMAGES}
        # One unreadable process makes the total unknown, not smaller.
        return None if any(v is None for v in times.values()) else times

    def _other_cpu(self) -> float | None:
        """Other processes' CPU; a read within MIN_PDH_INTERVAL_S of the last one repeats its value.

        The worker reads the signals before every string, so reads can be
        milliseconds apart. Collecting then would either give a garbage rate
        or stall the run while the native layer waits. Neither the counter nor
        ``CpuMeter`` is touched, so both still measure the same interval at
        the next real reading. An unknown (None) reading is repeated as
        unknown, never replaced by a number.
        """
        if self._cpu_at is not None and self._mono() - self._cpu_at < MIN_PDH_INTERVAL_S:
            return self._cpu_value
        # Fix: the own-CPU interval began when CpuMeter was made, the PDH one when
        # the counter was primed (later), so the first reading subtracted a share
        # measured over a different span. Prime first, then restart the meter.
        if not self._primed:
            try:
                self.native.prime()
            except Exception as exc:  # noqa: BLE001 - the CPU read below fails too and reports unknown
                # Logged (was silent): the reason the CPU counter could not be primed.
                from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

                crash.note("signals_windows CPU counter prime", exc)
            else:
                self.cpu.restart()
                # Ollama's baseline is taken at the same moment.
                self._ollama_times = self._ollama_sample()
                self._primed = True
        self._cpu_value = self.cpu.other(self._try(self.native.cpu_total_pct))
        # Sampled right after the collection, over the interval CpuMeter just measured.
        # No extra wait: reads within the interval repeat this value with the CPU one.
        before, self._ollama_times = self._ollama_times, self._ollama_sample()
        self._ollama_pct = ollama_cpu_pct(before, self._ollama_times, self.cpu.wall, self.cpu.cpus)
        # Stamped after the collection, so the next real one is a full interval after it.
        self._cpu_at = self._mono()
        return self._cpu_value

    def read(self) -> sg.Snapshot:
        """Every reading now; unknown values are None."""
        # CPU first: its collection refreshes the PDH query the GPU figures come
        # from (reading GPU first returned the previous collection's figures).
        # It may wait, so the process list and the rest are read after it.
        cpu = self._other_cpu()
        # Windows always has processes, so an empty list is a failed listing, not a quiet PC.
        procs = self._try(self.native.processes) or None
        idle = self._try(self.native.idle_ticks)
        free_vram, util, total_vram = self._vram()
        free_ram, total_ram = self._try(self._ram) or (None, None)
        gpu = self._try(self.native.gpu_process_memory)
        # Unknown stays None so admission blocks. Without the process list our own
        # and Ollama's GPU memory cannot be told from others', so that is unknown too.
        other_gpu = gpu_by_process(gpu, procs, {self.own_pid}) if gpu is not None and procs is not None else None
        return sg.Snapshot(
            time=self.clock.now(),
            idle_seconds=idle_seconds(*idle) if idle else None,
            notification_state=notification_name(self._try(self.native.notification_state)),
            free_vram_bytes=free_vram,
            gpu_util_pct=util,
            other_gpu_process_bytes=other_gpu,
            free_ram_bytes=free_ram,
            total_vram_bytes=total_vram,
            total_ram_bytes=total_ram,
            other_cpu_pct=cpu,
            ollama_cpu_pct=self._ollama_pct,
            on_ac=self._try(self.native.on_ac),
            # A command line that cannot be read comes back None, which keeps the process busy.
            busy_processes=busy_processes(procs, self.own_pid,
                                          lambda pid: self._try(self.native.process_command_line, pid))
            if procs is not None else None,
        )


class Win32KeepAwake:
    """``scheduler.KeepAwake`` on Windows: system awake, display may sleep (D25)."""

    def __init__(self, kernel32=None):
        """*kernel32* is injectable so the cloud test can check the flags."""
        if kernel32 is None:
            import ctypes  # noqa: PLC0415
            kernel32 = ctypes.windll.kernel32
        self.k32 = kernel32

    def hold(self) -> None:
        """Keep the system awake until ``release`` (ES_DISPLAY_REQUIRED is not set)."""
        self.k32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)

    def release(self) -> None:
        """Back to normal sleep rules."""
        self.k32.SetThreadExecutionState(ES_CONTINUOUS)


class Win32Native:
    """The raw Windows calls (LOCAL-VERIFY: signatures checked against the SDK on the owner's PC)."""

    def __init__(self, monotonic=time.monotonic, sleep=time.sleep):
        """Load the libraries; refuses off Windows so a misuse fails at once.

        *monotonic* and *sleep* are injectable so a test can check the PDH
        interval without waiting.
        """
        if sys.platform != "win32":
            raise OSError("Win32Native needs Windows")
        self._mono, self._sleep = monotonic, sleep
        # Time of the last PDH collection; None until the query is primed.
        self._pdh_at: float | None = None
        # False after a failed collection: the counters then still hold older data.
        self._pdh_ok = True
        import ctypes  # noqa: PLC0415
        from ctypes import wintypes  # noqa: PLC0415
        self.ctypes, self.wt = ctypes, wintypes
        self.user32, self.kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        self.shell32 = ctypes.windll.shell32
        self._nvml = None
        self._nvml_tried = False
        # GPU 0's whole memory, from the same NVML call as the free figure; None until read.
        self._nvml_total: int | None = None
        self._pdh = None

    def idle_ticks(self) -> tuple[int, int]:
        """(last input tick, current tick), both from the 32-bit tick counter."""
        ct, wt = self.ctypes, self.wt

        class LASTINPUTINFO(ct.Structure):
            _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]

        info = LASTINPUTINFO(ct.sizeof(LASTINPUTINFO), 0)
        if not self.user32.GetLastInputInfo(ct.byref(info)):
            raise OSError("GetLastInputInfo failed")
        self.kernel32.GetTickCount.restype = wt.DWORD
        return info.dwTime, self.kernel32.GetTickCount()

    def notification_state(self) -> int:
        """The raw QUERY_USER_NOTIFICATION_STATE value."""
        state = self.ctypes.c_int(0)
        if self.shell32.SHQueryUserNotificationState(self.ctypes.byref(state)) != 0:
            raise OSError("SHQueryUserNotificationState failed")
        return state.value

    def on_ac(self) -> bool | None:
        """True on mains power, False on battery, None when Windows does not know (255)."""
        ct, wt = self.ctypes, self.wt

        class SYSTEM_POWER_STATUS(ct.Structure):
            _fields_ = [("ACLineStatus", wt.BYTE), ("BatteryFlag", wt.BYTE), ("BatteryLifePercent", wt.BYTE),
                        ("SystemStatusFlag", wt.BYTE), ("BatteryLifeTime", wt.DWORD),
                        ("BatteryFullLifeTime", wt.DWORD)]

        status = SYSTEM_POWER_STATUS()
        if not self.kernel32.GetSystemPowerStatus(ct.byref(status)):
            raise OSError("GetSystemPowerStatus failed")
        return {0: False, 1: True}.get(status.ACLineStatus)

    def nvml(self) -> tuple[int, float] | None:
        """(free VRAM bytes, utilization percent) of GPU 0 through NVML; None without NVML."""
        ct = self.ctypes
        if not self._nvml_tried:
            self._nvml_tried = True
            try:
                lib = ct.CDLL("nvml.dll")
                if lib.nvmlInit_v2() == 0:
                    self._nvml = lib
            except OSError:
                self._nvml = None
        if self._nvml is None:
            return None

        class Memory(ct.Structure):
            _fields_ = [("total", ct.c_ulonglong), ("free", ct.c_ulonglong), ("used", ct.c_ulonglong)]

        class Utilization(ct.Structure):
            _fields_ = [("gpu", ct.c_uint), ("memory", ct.c_uint)]

        handle = ct.c_void_p()
        if self._nvml.nvmlDeviceGetHandleByIndex_v2(0, ct.byref(handle)) != 0:
            return None
        mem, util = Memory(), Utilization()
        if self._nvml.nvmlDeviceGetMemoryInfo(handle, ct.byref(mem)) != 0:
            return None
        self._nvml_total = int(mem.total)
        if self._nvml.nvmlDeviceGetUtilizationRates(handle, ct.byref(util)) != 0:
            return int(mem.free), None
        return int(mem.free), float(util.gpu)

    def nvml_total(self) -> int | None:
        """GPU 0's total memory as of the last ``nvml`` read; None before one succeeded."""
        return self._nvml_total

    def _pdh_query(self):
        """Open the PDH query once with the CPU and GPU-process counters (English names)."""
        if self._pdh is None:
            ct, wt = self.ctypes, self.wt
            pdh = ct.windll.pdh
            query, cpu, gpu = wt.HANDLE(), wt.HANDLE(), wt.HANDLE()
            if pdh.PdhOpenQueryW(None, 0, ct.byref(query)) != 0:
                raise OSError("PdhOpenQueryW failed")
            pdh.PdhAddEnglishCounterW(query, "\\Processor(_Total)\\% Processor Time", 0, ct.byref(cpu))
            pdh.PdhAddEnglishCounterW(query, GPU_PROCESS_COUNTER, 0, ct.byref(gpu))
            # Rate counters need two collections; the first one primes them.
            self._pdh_ok = pdh.PdhCollectQueryData(query) == 0
            self._pdh = (pdh, query, cpu, gpu)
            # When the priming collection ran, so the next one can keep its distance.
            self._pdh_at = self._mono()
        return self._pdh

    def prime(self) -> None:
        """Open and prime the query if not done yet (starts the CPU counter's first interval)."""
        self._pdh_query()

    def _collect_rate(self, pdh, query) -> None:
        """Collect the query, first waiting until MIN_PDH_INTERVAL_S has passed since the last collection.

        Fix: the one-shot ``daemon signals`` primed the counter and collected
        again milliseconds later. Windows updates processor idle time on its
        clock tick, so a span that short reads 0 or 100 percent (or fails);
        on the owner's idle PC it gave other_cpu_pct 99.5 while Windows said
        6 to 8. In practice only the first reading after priming waits:
        ``WindowsSignals`` does not collect again within the interval.
        """
        if self._pdh_at is not None:
            gap = MIN_PDH_INTERVAL_S - (self._mono() - self._pdh_at)
            # Too soon after the last collection (normally just after priming): wait out the rest.
            if gap > 0:
                self._sleep(gap)
        status = pdh.PdhCollectQueryData(query)
        self._pdh_at = self._mono()
        # A failed collection leaves the old samples in place; reading them would pass old data as new.
        self._pdh_ok = status == 0
        if not self._pdh_ok:
            raise OSError("PdhCollectQueryData failed")

    def cpu_total_pct(self) -> float:
        """Total CPU percent since the previous collection (at least MIN_PDH_INTERVAL_S ago)."""
        ct, wt = self.ctypes, self.wt
        pdh, query, cpu, _ = self._pdh_query()

        class FMT(ct.Structure):
            _fields_ = [("CStatus", wt.DWORD), ("doubleValue", ct.c_double)]

        self._collect_rate(pdh, query)
        value = FMT()
        PDH_FMT_DOUBLE = 0x00000200
        if pdh.PdhGetFormattedCounterValue(cpu, PDH_FMT_DOUBLE, None, ct.byref(value)) != 0:
            raise OSError("PDH CPU counter failed")
        return float(value.doubleValue)

    def gpu_process_memory(self) -> dict[str, float]:
        """Instance name -> resident GPU bytes for every GPU process instance; raises when unreadable."""
        ct, wt = self.ctypes, self.wt
        pdh, _, _, gpu = self._pdh_query()
        if not self._pdh_ok:
            raise OSError("PDH data is stale: the last collection failed")
        PDH_FMT_LARGE = 0x00000400
        PDH_MORE_DATA = 0x800007D2

        class FMT(ct.Structure):
            _fields_ = [("CStatus", wt.DWORD), ("largeValue", ct.c_longlong)]

        class ITEM(ct.Structure):
            _fields_ = [("szName", wt.LPWSTR), ("FmtValue", FMT)]

        size, count = wt.DWORD(0), wt.DWORD(0)
        status = pdh.PdhGetFormattedCounterArrayW(gpu, PDH_FMT_LARGE, ct.byref(size), ct.byref(count), None)
        # Success with nothing to fetch: no process holds GPU memory.
        if status == 0 and count.value == 0:
            return {}
        # Fix: ctypes returns the status as a signed int, so 0x800007D2 never
        # compared equal and the list was always empty (no other GPU users).
        # Mask to 32 bits; any other status is an unknown reading, not an empty one.
        if status & 0xFFFFFFFF != PDH_MORE_DATA:
            raise OSError("PDH GPU counter failed")
        buf = ct.create_string_buffer(size.value)
        if pdh.PdhGetFormattedCounterArrayW(gpu, PDH_FMT_LARGE, ct.byref(size), ct.byref(count), buf) != 0:
            raise OSError("PDH GPU counter failed")
        items = ct.cast(buf, ct.POINTER(ITEM))
        return {items[i].szName: float(items[i].FmtValue.largeValue) for i in range(count.value)}

    def process_cpu_seconds(self, pid: int) -> float:
        """Kernel plus user CPU seconds process *pid* has used; raises when it cannot be opened."""
        ct, wt = self.ctypes, self.wt
        k32 = self.kernel32
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        k32.OpenProcess.restype = wt.HANDLE
        handle = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            raise OSError("OpenProcess failed")
        try:
            created, ended, kernel, user = (wt.FILETIME() for _ in range(4))
            if not k32.GetProcessTimes(wt.HANDLE(handle), ct.byref(created), ct.byref(ended),
                                       ct.byref(kernel), ct.byref(user)):
                raise OSError("GetProcessTimes failed")
        finally:
            k32.CloseHandle(wt.HANDLE(handle))
        # FILETIME counts 100-nanosecond units in two 32-bit halves.
        return sum((f.dwHighDateTime << 32) + f.dwLowDateTime for f in (kernel, user)) / 1e7

    def process_command_line(self, pid: int) -> str:
        """The command line of process *pid*; raises when it cannot be opened or queried.

        ``NtQueryInformationProcess`` with ProcessCommandLineInformation
        (Windows 8.1 and later) needs only the limited query right and returns
        a UNICODE_STRING with its text in the same buffer.
        """
        ct, wt = self.ctypes, self.wt
        k32 = self.kernel32
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        PROCESS_COMMAND_LINE_INFORMATION = 60

        class UNICODE_STRING(ct.Structure):
            _fields_ = [("Length", wt.USHORT), ("MaximumLength", wt.USHORT), ("Buffer", ct.c_void_p)]

        query = ct.windll.ntdll.NtQueryInformationProcess
        k32.OpenProcess.restype = wt.HANDLE
        handle = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        # Gone, or protected from this user.
        if not handle:
            raise OSError("OpenProcess failed")
        try:
            # First call only asks how large the buffer must be (it fails and sets the size).
            size = wt.ULONG(0)
            query(wt.HANDLE(handle), PROCESS_COMMAND_LINE_INFORMATION, None, 0, ct.byref(size))
            if not size.value:
                raise OSError("NtQueryInformationProcess gave no size")
            buf = ct.create_string_buffer(size.value)
            # A negative NTSTATUS is an error.
            if query(wt.HANDLE(handle), PROCESS_COMMAND_LINE_INFORMATION, buf, size, ct.byref(size)) < 0:
                raise OSError("NtQueryInformationProcess failed")
        finally:
            k32.CloseHandle(wt.HANDLE(handle))
        text = UNICODE_STRING.from_buffer(buf)
        # Length is in bytes; the text is not necessarily null terminated.
        return ct.wstring_at(text.Buffer, text.Length // 2) if text.Buffer else ""

    def processes(self) -> list[Proc]:
        """Every process: id, parent id, image name (Toolhelp32 snapshot)."""
        ct, wt = self.ctypes, self.wt

        class PROCESSENTRY32W(ct.Structure):
            _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                        ("th32DefaultHeapID", ct.c_void_p), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                        ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ct.c_long), ("dwFlags", wt.DWORD),
                        ("szExeFile", ct.c_wchar * 260)]

        TH32CS_SNAPPROCESS = 0x00000002
        k32 = self.kernel32
        k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
        snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snap in (None, wt.HANDLE(-1).value):
            raise OSError("CreateToolhelp32Snapshot failed")
        out = []
        try:
            entry = PROCESSENTRY32W()
            entry.dwSize = ct.sizeof(PROCESSENTRY32W)
            ok = k32.Process32FirstW(snap, ct.byref(entry))
            while ok:
                out.append(Proc(entry.th32ProcessID, entry.th32ParentProcessID, entry.szExeFile))
                ok = k32.Process32NextW(snap, ct.byref(entry))
        finally:
            k32.CloseHandle(snap)
        return out


def default_signals(clock: _clock.Clock):
    """The platform's signals: ``WindowsSignals`` on Windows, None elsewhere (admission then blocks)."""
    if sys.platform != "win32":
        return None
    from hub.pc_profile.live import SystemResources  # noqa: PLC0415
    from hub.pc_profile.probes_common import Context  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415
    ctx = Context(platform_name="windows", env=dict(os.environ), home=Path.home())
    return WindowsSignals(clock, resources=SystemResources(ctx))
