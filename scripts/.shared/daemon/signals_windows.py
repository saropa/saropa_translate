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
| other GPU processes | PDH ``\\GPU Process Memory(*)\\Dedicated Usage`` (per-process memory; ``nvidia-smi`` shows N/A under WDDM) |
| CPU | PDH ``\\Processor(_Total)\\% Processor Time`` minus the daemon's own (``time.process_time``) |
| power | ``kernel32.GetSystemPowerStatus`` |
| busy processes | Toolhelp32 snapshot: image name and parent of every process |
| keep awake | ``kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)`` (display may sleep, D25) |
"""
from __future__ import annotations

import os
import re
import sys
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from . import clock as _clock
from . import signals as sg

# SHQueryUserNotificationState result values (QUERY_USER_NOTIFICATION_STATE, shellapi.h).
QUNS = {1: sg.NOTIFY_NOT_PRESENT, 2: sg.NOTIFY_BUSY, 3: sg.NOTIFY_D3D_FULLSCREEN, 4: sg.NOTIFY_PRESENTATION,
        5: sg.NOTIFY_ACCEPTS, 6: sg.NOTIFY_QUIET_TIME, 7: sg.NOTIFY_APP}
# SetThreadExecutionState flags (winbase.h).
# Shortest span between two PDH collections for a rate counter such as
# % Processor Time. Shorter spans read 0 or 100 percent, or fail, because
# Windows updates idle time on its clock tick (measured on the owner's PC).
MIN_PDH_INTERVAL_S = 1.0
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
# Images whose GPU memory is ours: the daemon itself and the Ollama server it owns.
OWN_GPU_IMAGES = frozenset({"ollama.exe", "ollama app.exe", "llama-server.exe", "ollama_llama_server.exe"})
# Busy processes (plan 6.4: flutter, dart analyze, dart test, npm run compile,
# publish scripts) are found by image and parent chain, never by command
# line (V7): one of these images whose ancestors include a shell was started
# from a terminal (a build, test or publish). The same image under the editor
# (the Dart analysis server under Code.exe) is not a build.
TOOL_IMAGES = frozenset({"dart.exe", "dartaotruntime.exe", "flutter.exe", "node.exe", "npm.exe", "npx.exe",
                         "python.exe", "py.exe", "pythonw.exe", "msbuild.exe", "gradle.exe", "java.exe"})
SHELL_IMAGES = frozenset({"cmd.exe", "powershell.exe", "pwsh.exe", "bash.exe", "wsl.exe", "windowsterminal.exe"})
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
    """Dedicated GPU bytes per other process image (summed over adapters), ours excluded."""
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


def busy_processes(procs: Iterable[Proc], own_pid: int) -> tuple[str, ...]:
    """Tool processes started from a terminal, excluding the daemon's own tree (sorted image names)."""
    table = {p.pid: p for p in procs}
    own = {own_pid} | {p.pid for p in ancestors(own_pid, table)}
    found = set()
    for proc in table.values():
        if proc.pid in own or proc.image.lower() not in TOOL_IMAGES:
            continue
        chain = ancestors(proc.pid, table)
        # Started under a shell, and not one of the daemon's own ancestors' children chain.
        if any(a.image.lower() in SHELL_IMAGES for a in chain) and not any(a.pid == own_pid for a in chain):
            found.add(proc.image)
    return tuple(sorted(found))


class CpuMeter:
    """Other processes' CPU: total minus the daemon's own share since the last reading."""

    def __init__(self, cpus: int | None = None, process_time=time.process_time, monotonic=time.monotonic):
        """*cpus* defaults to ``os.cpu_count()``; the time functions are injectable for tests."""
        self.cpus = cpus or os.cpu_count() or 1
        self._pt, self._mono = process_time, monotonic
        self._last = (process_time(), monotonic())

    def other(self, total_pct: float | None) -> float | None:
        """*total_pct* (PDH, all CPUs) minus the daemon's own percent over the same interval."""
        pt, mono = self._pt(), self._mono()
        used, wall = pt - self._last[0], mono - self._last[1]
        self._last = (pt, mono)
        if total_pct is None:
            return None
        own = 100.0 * used / (wall * self.cpus) if wall > 0 else 0.0
        return max(0.0, total_pct - own)


class WindowsSignals:
    """``signals.Signals`` from a native layer (``Win32Native`` on the owner's PC)."""

    def __init__(self, clock: _clock.Clock, native=None, resources=None, own_pid: int | None = None,
                 cpu: CpuMeter | None = None):
        """*native* and *resources* default to the real Windows readers."""
        self.clock = clock
        self.native = native if native is not None else Win32Native()
        self.resources = resources
        self.own_pid = own_pid or os.getpid()
        self.cpu = cpu or CpuMeter()

    def _try(self, fn, *args):
        """Call one reader; any failure is an unknown reading (``None``)."""
        try:
            return fn(*args)
        except Exception:  # noqa: BLE001 - one failed reader must not stop the others
            return None

    def _free_ram(self) -> int | None:
        """Free RAM from the WS18 live reader."""
        if self.resources is None:
            return None
        reading = self.resources.free_ram()
        return reading.free

    def _vram(self) -> tuple[int | None, float | None]:
        """(free VRAM, utilization): NVML first; VRAM from WS18's nvidia-smi query otherwise."""
        nvml = self._try(self.native.nvml)
        if nvml is not None:
            return nvml
        if self.resources is None:
            return None, None
        readings = self._try(self.resources.free_vram) or []
        free = [r.free for r in readings if r.free is not None]
        return (max(free) if free else None), None

    def read(self) -> sg.Snapshot:
        """Every reading now; unknown values are None."""
        procs = self._try(self.native.processes) or []
        idle = self._try(self.native.idle_ticks)
        free_vram, util = self._vram()
        gpu = self._try(self.native.gpu_process_memory)
        return sg.Snapshot(
            time=self.clock.now(),
            idle_seconds=idle_seconds(*idle) if idle else None,
            notification_state=notification_name(self._try(self.native.notification_state)),
            free_vram_bytes=free_vram,
            gpu_util_pct=util,
            other_gpu_process_bytes=gpu_by_process(gpu, procs, {self.own_pid}) if gpu is not None else {},
            free_ram_bytes=self._try(self._free_ram),
            other_cpu_pct=self.cpu.other(self._try(self.native.cpu_total_pct)),
            on_ac=self._try(self.native.on_ac),
            busy_processes=busy_processes(procs, self.own_pid) if procs else (),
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
        import ctypes  # noqa: PLC0415
        from ctypes import wintypes  # noqa: PLC0415
        self.ctypes, self.wt = ctypes, wintypes
        self.user32, self.kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        self.shell32 = ctypes.windll.shell32
        self._nvml = None
        self._nvml_tried = False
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
        if self._nvml.nvmlDeviceGetUtilizationRates(handle, ct.byref(util)) != 0:
            return int(mem.free), None
        return int(mem.free), float(util.gpu)

    def _pdh_query(self):
        """Open the PDH query once with the CPU and GPU-process counters (English names)."""
        if self._pdh is None:
            ct, wt = self.ctypes, self.wt
            pdh = ct.windll.pdh
            query, cpu, gpu = wt.HANDLE(), wt.HANDLE(), wt.HANDLE()
            if pdh.PdhOpenQueryW(None, 0, ct.byref(query)) != 0:
                raise OSError("PdhOpenQueryW failed")
            pdh.PdhAddEnglishCounterW(query, "\\Processor(_Total)\\% Processor Time", 0, ct.byref(cpu))
            pdh.PdhAddEnglishCounterW(query, "\\GPU Process Memory(*)\\Dedicated Usage", 0, ct.byref(gpu))
            # Rate counters need two collections; the first one primes them.
            pdh.PdhCollectQueryData(query)
            self._pdh = (pdh, query, cpu, gpu)
            # When the priming collection ran, so the next one can keep its distance.
            self._pdh_at = self._mono()
        return self._pdh

    def _collect_rate(self, pdh, query) -> None:
        """Collect the query, first waiting until MIN_PDH_INTERVAL_S has passed since the last collection.

        Fix: the one-shot ``daemon signals`` primed the counter and collected
        again milliseconds later. Windows updates processor idle time on its
        clock tick, so a span that short reads 0 or 100 percent (or fails);
        on the owner's idle PC it gave other_cpu_pct 99.5 while Windows said
        6 to 8. ``daemon serve`` reads seconds apart and never waits here.
        """
        if self._pdh_at is not None:
            gap = MIN_PDH_INTERVAL_S - (self._mono() - self._pdh_at)
            # Only the first reading after priming (or a burst of reads) waits.
            if gap > 0:
                self._sleep(gap)
        pdh.PdhCollectQueryData(query)
        self._pdh_at = self._mono()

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
        """Instance name -> dedicated bytes for every GPU process instance."""
        ct, wt = self.ctypes, self.wt
        pdh, query, _, gpu = self._pdh_query()
        PDH_FMT_LARGE = 0x00000400
        PDH_MORE_DATA = 0x800007D2

        class FMT(ct.Structure):
            _fields_ = [("CStatus", wt.DWORD), ("largeValue", ct.c_longlong)]

        class ITEM(ct.Structure):
            _fields_ = [("szName", wt.LPWSTR), ("FmtValue", FMT)]

        size, count = wt.DWORD(0), wt.DWORD(0)
        status = pdh.PdhGetFormattedCounterArrayW(gpu, PDH_FMT_LARGE, ct.byref(size), ct.byref(count), None)
        if status != PDH_MORE_DATA:
            return {}
        buf = ct.create_string_buffer(size.value)
        if pdh.PdhGetFormattedCounterArrayW(gpu, PDH_FMT_LARGE, ct.byref(size), ct.byref(count), buf) != 0:
            raise OSError("PDH GPU counter failed")
        items = ct.cast(buf, ct.POINTER(ITEM))
        return {items[i].szName: float(items[i].FmtValue.largeValue) for i in range(count.value)}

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
