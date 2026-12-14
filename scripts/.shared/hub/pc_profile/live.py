"""Live readers for free GPU memory, free RAM and free disk (WS18 task 11).

Why this module: free VRAM, free RAM and free disk change from second to
second. ``profile.json`` keeps them only as a dated snapshot (see
``schema.POINT_IN_TIME``), and the WS18 ruling and hub plan 5.2 say every
consumer measures them again right before acting ("measure free VRAM before
every load"). The daemon's admission check (WS11, plan 6.4) and the engine
client (WS10) call one of the readers here instead of opening the profile.

Two implementations share one interface (``LiveResources``):

* ``SystemResources`` reads the machine on every call, never caches, and
  never runs or contacts Ollama. VRAM comes from the read-only
  ``nvidia-smi`` query (Windows and Linux) or from unified memory on macOS;
  RAM from ``GlobalMemoryStatusEx`` (Windows), ``vm_stat`` (macOS) or
  ``/proc/meminfo`` (Linux); disk from ``shutil.disk_usage``.
* ``FakeResources`` holds values a test sets, counts the reads, and can
  fail on demand, so WS11 and WS10 test their logic with no machine access.

Every reading carries ``measured`` and ``source`` like a profile section,
and a failure gives a reading with ``error`` and ``free`` set to None, never
an exception: an unknown value must make the caller refuse (``has_room``),
not crash the daemon.
"""
from __future__ import annotations

import os
import re
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Protocol

from hub.pc_profile.probes_common import Context
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

MIB = 1024 * 1024

# The VRAM query: free and total per GPU, no header, no units. Same command
# on Windows and Linux; read-only.
VRAM_QUERY = ["nvidia-smi", "--query-gpu=name,memory.free,memory.total",
              "--format=csv,noheader,nounits"]

KIND_VRAM, KIND_RAM, KIND_DISK = "vram", "ram", "disk"


@dataclass(frozen=True)
class LiveReading:
    """One live measurement of free and total bytes for one resource.

    ``target`` names what was measured: the GPU name, ``system`` for RAM, or
    the folder for disk. ``free`` and ``total`` are bytes, None when unknown.
    """

    kind: str
    target: str
    free: int | None
    total: int | None
    measured: str
    source: str
    error: str | None = None

    @property
    def ok(self) -> bool:
        """True when the free value was read."""
        return self.error is None and self.free is not None

    def to_dict(self) -> dict:
        """Plain dict for status.json and the live dashboard (WS11)."""
        return asdict(self)


def has_room(reading: LiveReading, need_bytes: int, headroom_bytes: int = 0) -> bool:
    """True only when *reading* is known and free covers need plus headroom.

    Fails closed: an unread or failed value never admits a job, because
    starting a model load on a guess is what out-of-memory spills come from
    (plan 6.4, 6.7).
    """
    # Unknown free memory is not "enough" memory.
    if not reading.ok:
        return False
    return reading.free >= need_bytes + headroom_bytes


class LiveResources(Protocol):
    """What WS11 admission and the WS10 client may ask; each call reads anew."""

    def free_vram(self) -> list[LiveReading]:
        """One reading per GPU; empty when the machine has no readable GPU."""

    def free_ram(self) -> LiveReading:
        """Available system RAM."""

    def gpu_apps(self) -> list[tuple[str, int]] | None:
        """(app, bytes) of apps the person can close to free graphics memory; None when unreadable."""

    def ram_apps(self) -> list[tuple[str, int]] | None:
        """(app, bytes) of apps the person can close to free system memory; None when unreadable."""

    def free_disk(self, folder: Path | str) -> LiveReading:
        """Free space on the volume holding *folder*."""


# ---------------------------------------------------------------------------
# Parsers (pure; tested with synthetic text).
# ---------------------------------------------------------------------------

def parse_vram_query(text: str) -> list[tuple[str, int | None, int | None]]:
    """(name, free bytes, total bytes) per line of the VRAM query output."""
    rows = []
    for line in text.splitlines():
        cells = [c.strip() for c in line.split(",")]
        # Warning lines and blank lines do not have three cells: skip them.
        if len(cells) != 3:
            continue
        name, free, total = cells
        # "[N/A]" or "[Not Supported]" stays unknown rather than zero.
        rows.append((name, int(free) * MIB if free.isdigit() else None,
                     int(total) * MIB if total.isdigit() else None))
    return rows


def parse_meminfo(text: str) -> tuple[int | None, int | None]:
    """(MemAvailable, MemTotal) in bytes from ``/proc/meminfo`` text."""
    values = {}
    for key in ("MemAvailable", "MemTotal"):
        hit = re.search(rf"^{key}:\s+(\d+)\s*kB", text, re.MULTILINE)
        # A kernel without MemAvailable (before 3.14) leaves it unknown.
        values[key] = int(hit.group(1)) * 1024 if hit else None
    return values["MemAvailable"], values["MemTotal"]


# ---------------------------------------------------------------------------
# Real machine.
# ---------------------------------------------------------------------------

def _windows_memory() -> dict:
    """GlobalMemoryStatusEx through the profile probe (Windows only)."""
    from hub.pc_profile import probes_windows
    return probes_windows._memory()


class SystemResources:
    """Reads this machine on every call; nothing is cached between calls.

    *ctx* supplies the platform name, the command runner, the clock and the
    filesystem root, so tests replay synthetic output. *memory_status*
    replaces the Windows RAM call in tests.
    """

    def __init__(self, ctx: Context, memory_status: Callable[[], dict] | None = None):
        """Keep the context; the Windows RAM call is looked up only when used."""
        self._ctx = ctx
        self._memory_status = memory_status or _windows_memory

    def _reading(self, kind: str, target: str, source: str, probe: Callable[[], tuple]) -> LiveReading:
        """Run *probe* for (free, total); any failure becomes an error reading."""
        now = self._ctx.now()
        try:
            free, total = probe()
        except Exception as exc:  # noqa: BLE001  a failed read must not stop the caller
            return LiveReading(kind, target, None, None, now, source, f"{type(exc).__name__}: {exc}")
        # A probe that ran but could not find the number reports that plainly.
        error = None if free is not None else "free value not reported"
        return LiveReading(kind, target, free, total, now, source, error)

    def free_vram(self) -> list[LiveReading]:
        """Per-GPU free VRAM; unified memory on macOS."""
        # Apple Silicon has no separate VRAM: the GPU draws on free RAM.
        if self._ctx.platform_name == "macos":
            ram = self.free_ram()
            return [LiveReading(KIND_VRAM, "unified memory", ram.free, ram.total, ram.measured,
                                f"unified memory: {ram.source}", ram.error)]
        now = self._ctx.now()
        source = " ".join(VRAM_QUERY)
        code, out = self._ctx.run(VRAM_QUERY)
        # No NVIDIA driver or tool: one error reading so the caller sees why.
        if code != 0:
            return [LiveReading(KIND_VRAM, "gpu", None, None, now, source,
                                f"nvidia-smi unavailable: {out.strip()[:200]}")]
        readings = []
        for name, free, total in parse_vram_query(out):
            readings.append(LiveReading(KIND_VRAM, name, free, total, now, source,
                                        None if free is not None else "free value not reported"))
        return readings

    def gpu_apps(self) -> list[tuple[str, int]] | None:
        """Closable apps holding graphics memory, largest first; None when it cannot be read."""
        # Only Windows reports graphics memory per process this way.
        if self._ctx.platform_name != "windows":
            return None
        from hub.pc_profile import gpu_apps  # noqa: PLC0415 - needed only when memory is short
        code, out = self._ctx.run(gpu_apps.QUERY)
        return gpu_apps.parse(out) if code == 0 else None

    def ram_apps(self) -> list[tuple[str, int]] | None:
        """Closable apps holding system memory, largest first; None when it cannot be read.

        Read only when a model is refused for too little free memory, so the refusal names what to close.
        """
        # Only the Windows reader exists; elsewhere the refusal keeps its general sentence.
        if self._ctx.platform_name != "windows":
            return None
        from hub.pc_profile import ram_apps  # noqa: PLC0415 - needed only when memory is short
        code, out = self._ctx.run(ram_apps.QUERY)
        return ram_apps.parse(out) if code == 0 else None

    def free_ram(self) -> LiveReading:
        """Available RAM through the platform's own counter."""
        name = self._ctx.platform_name
        # Windows: one kernel32 call, no process.
        if name == "windows":
            def probe() -> tuple:
                """Available and visible RAM from GlobalMemoryStatusEx."""
                mem = self._memory_status()
                return mem.get("available_bytes"), mem.get("visible_total_bytes")
            return self._reading(KIND_RAM, "system", "GlobalMemoryStatusEx", probe)
        # macOS: the same vm_stat arithmetic as the profile probe.
        if name == "macos":
            from hub.pc_profile import probes_macos

            def probe() -> tuple:
                """Free + inactive + speculative pages; total from hw.memsize."""
                facts = probes_macos.sysctl(self._ctx)
                code, out = self._ctx.run(["vm_stat"])
                # vm_stat failing leaves the free value unknown.
                if code != 0:
                    raise OSError(f"vm_stat failed: {out.strip()[:200]}")
                page = int(facts.get("hw.pagesize") or 4096)
                total = facts.get("hw.memsize", "")
                return (probes_macos.parse_vm_stat(out, page),
                        int(total) if total.isdigit() else None)
            return self._reading(KIND_RAM, "system", "sysctl hw.memsize; vm_stat", probe)

        # Linux and others: the kernel's own estimate of allocatable memory.
        def probe() -> tuple:
            """MemAvailable and MemTotal from /proc/meminfo."""
            text = safe_read.read_text(self._ctx.abs_path("/proc/meminfo"), "live.probe", encoding="ascii", errors="replace")
            return parse_meminfo(text)
        return self._reading(KIND_RAM, "system", "/proc/meminfo", probe)

    def free_disk(self, folder: Path | str) -> LiveReading:
        """Free space where *folder* lives; a missing folder is read at its anchor."""
        path = Path(folder)

        def probe() -> tuple:
            """shutil.disk_usage on the folder or, if absent, its drive root."""
            # A folder not created yet still has a volume worth reading.
            usage = shutil.disk_usage(path if path.exists() else (path.anchor or os.sep))
            return usage.free, usage.total
        return self._reading(KIND_DISK, str(path), "shutil.disk_usage", probe)


# ---------------------------------------------------------------------------
# Fake for consumer tests (WS11, WS10).
# ---------------------------------------------------------------------------

FAKE_NOW = "2026-01-01T10:00:00+00:00"


@dataclass
class FakeResources:
    """Test double: values set by the test, reads counted, failures on demand.

    ``vram`` maps GPU name to (free, total) bytes; ``ram`` is (free, total);
    ``disk`` maps a folder string to (free, total), with ``disk_default``
    for any other folder. A kind listed in ``fail`` returns an error reading.
    ``reads`` records each call in order, so a test can prove a consumer
    measured again before acting.
    """

    vram: dict = field(default_factory=lambda: {"Fake GPU": (6 * 1024 * MIB, 8 * 1024 * MIB)})
    ram: tuple = (16 * 1024 * MIB, 32 * 1024 * MIB)
    disk: dict = field(default_factory=dict)
    disk_default: tuple = (100 * 1024 * MIB, 500 * 1024 * MIB)
    fail: set = field(default_factory=set)
    reads: list = field(default_factory=list)
    now: str = FAKE_NOW
    apps: list | None = None
    # Apps holding system memory (ram_apps); None stands for an unreadable reading.
    memory_apps: list | None = None

    def _make(self, kind: str, target: str, pair: tuple) -> LiveReading:
        """A fake reading, or an error reading when *kind* is set to fail."""
        # Simulate a broken probe so callers' fail-closed paths get tested.
        if kind in self.fail:
            return LiveReading(kind, target, None, None, self.now, "fake", "fake failure")
        return LiveReading(kind, target, pair[0], pair[1], self.now, "fake")

    def free_vram(self) -> list[LiveReading]:
        """One reading per configured GPU."""
        self.reads.append(KIND_VRAM)
        return [self._make(KIND_VRAM, name, pair) for name, pair in self.vram.items()]

    def gpu_apps(self) -> list[tuple[str, int]] | None:
        """The configured apps; None stands for an unreadable counter."""
        self.reads.append("apps")
        return self.apps

    def ram_apps(self) -> list[tuple[str, int]] | None:
        """The configured system-memory apps; None stands for an unreadable reading."""
        self.reads.append("ram_apps")
        return self.memory_apps

    def free_ram(self) -> LiveReading:
        """The configured RAM pair."""
        self.reads.append(KIND_RAM)
        return self._make(KIND_RAM, "system", self.ram)

    def free_disk(self, folder: Path | str) -> LiveReading:
        """The pair for *folder*, else the default pair."""
        self.reads.append(KIND_DISK)
        return self._make(KIND_DISK, str(folder), self.disk.get(str(folder), self.disk_default))


def real_resources() -> "SystemResources":
    """SystemResources bound to this machine's real context.

    Bug fixed: backend builders called ``SystemResources()`` with no context,
    which raised TypeError and crashed every real run. One builder keeps the
    context choice in a single place for run, redo and daemon jobs.
    """
    # Lazy import: collect pulls in the probes; only real runs need them.
    from hub.pc_profile import collect  # noqa: PLC0415
    return SystemResources(collect.default_context())
