"""Tests for the live free VRAM, RAM and disk readers (WS18 task 11).

Why these tests: WS11 admission and the WS10 client decide whether to load a
model from these readings, so a reading must be fresh on every call, an
unknown value must never admit a job, and each platform path must parse its
source correctly. Every command output and file here is synthetic; no test
starts a process, opens a socket or reads the real machine's counters.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment (WS01).
_TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(_TESTS.parents[1] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(_TESTS))
import _hub_env  # noqa: E402,F401  (after _isolation)

import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.pc_profile import live  # noqa: E402
from hub.pc_profile.probes_common import Context  # noqa: E402

FIX = _hub_env.fixture_dir("pcprofile")
NOW = "2026-01-01T10:00:00+00:00"
MIB = live.MIB
GIB = 1024 * MIB


class SequenceRunner:
    """Runner that replays one queued output per call and records argv."""

    def __init__(self, *outputs):
        """Queue (exit code, stdout) answers in call order."""
        self.outputs = list(outputs)
        self.calls = []

    def __call__(self, argv, timeout):
        """Record the call; answer with the next queued output, else a missing tool."""
        self.calls.append(list(argv))
        # An exhausted queue behaves like the tool disappearing.
        return self.outputs.pop(0) if self.outputs else (-1, "not found")


def ctx(platform_name="windows", runner=None, root=Path("/")) -> Context:
    """A context with a fixed clock and an injected runner."""
    return Context(platform_name=platform_name, env={}, home=Path("/nonexistent-home"),
                   runner=runner or SequenceRunner(), root=root, now=lambda: NOW)


class ParserTests(unittest.TestCase):
    """Pure parsers on synthetic text."""

    def test_vram_query_per_gpu_and_unknowns(self):
        """MiB become bytes; [N/A] stays None; junk lines are skipped."""
        rows = live.parse_vram_query("Fake GPU A, 6000, 8192\nWARNING: x\n"
                                     "Fake GPU B, [N/A], 4096\n")
        self.assertEqual(rows, [("Fake GPU A", 6000 * MIB, 8192 * MIB),
                                ("Fake GPU B", None, 4096 * MIB)])

    def test_meminfo(self):
        """MemAvailable and MemTotal in kB become bytes."""
        text = "MemTotal:       32000000 kB\nMemFree:  1000 kB\nMemAvailable:   12000000 kB\n"
        self.assertEqual(live.parse_meminfo(text), (12000000 * 1024, 32000000 * 1024))

    def test_meminfo_without_available(self):
        """An old kernel without MemAvailable leaves free unknown."""
        self.assertEqual(live.parse_meminfo("MemTotal: 1024 kB\n"), (None, 1024 * 1024))


class SystemResourcesTests(unittest.TestCase):
    """SystemResources through injected runners, files and the RAM call."""

    def test_vram_read_fresh_on_every_call(self):
        """Two calls run the query twice and report the new free value (no cache)."""
        runner = SequenceRunner((0, "Fake GPU, 6000, 8192\n"), (0, "Fake GPU, 1000, 8192\n"))
        res = live.SystemResources(ctx(runner=runner))
        first, second = res.free_vram()[0], res.free_vram()[0]
        self.assertEqual((first.free, second.free), (6000 * MIB, 1000 * MIB))
        self.assertEqual(runner.calls, [live.VRAM_QUERY, live.VRAM_QUERY])
        self.assertEqual((first.measured, first.source), (NOW, " ".join(live.VRAM_QUERY)))

    def test_vram_tool_missing_gives_error_reading(self):
        """No nvidia-smi: one error reading, not an exception and not an empty success."""
        readings = live.SystemResources(ctx(runner=SequenceRunner((-1, "FileNotFoundError")))).free_vram()
        self.assertEqual(len(readings), 1)
        self.assertFalse(readings[0].ok)
        self.assertIn("nvidia-smi unavailable", readings[0].error)

    def test_vram_not_reported(self):
        """A GPU whose free value is [N/A] is listed with an error."""
        readings = live.SystemResources(ctx(runner=SequenceRunner((0, "Fake GPU, [N/A], 8192\n")))).free_vram()
        self.assertEqual(readings[0].error, "free value not reported")

    def test_windows_ram_uses_memory_status_each_call(self):
        """Windows RAM comes from the GlobalMemoryStatusEx probe, read per call."""
        values = iter([{"available_bytes": 9 * GIB, "visible_total_bytes": 32 * GIB},
                       {"available_bytes": 3 * GIB, "visible_total_bytes": 32 * GIB}])
        res = live.SystemResources(ctx("windows"), memory_status=lambda: next(values))
        self.assertEqual([res.free_ram().free, res.free_ram().free], [9 * GIB, 3 * GIB])
        # A third call finds the source failing: an error reading, never a raise.
        self.assertFalse(res.free_ram().ok)

    def test_linux_ram_from_proc_meminfo(self):
        """Linux reads /proc/meminfo under the context root."""
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "proc").mkdir()
            (Path(t) / "proc" / "meminfo").write_text(
                "MemTotal: 2048 kB\nMemAvailable: 1024 kB\n", encoding="ascii")
            reading = live.SystemResources(ctx("other", root=Path(t))).free_ram()
        self.assertEqual((reading.free, reading.total, reading.source),
                         (1024 * 1024, 2048 * 1024, "/proc/meminfo"))

    def test_linux_ram_missing_file_is_error(self):
        """No /proc/meminfo: an error reading."""
        with tempfile.TemporaryDirectory() as t:
            reading = live.SystemResources(ctx("other", root=Path(t))).free_ram()
        self.assertFalse(reading.ok)
        self.assertIn("FileNotFoundError", reading.error)

    def test_macos_ram_and_unified_vram(self):
        """macOS: vm_stat free + inactive + speculative pages; VRAM is the same unified pool."""
        sysctl = (0, (FIX / "macos_sysctl_arm64.txt").read_text(encoding="utf-8"))
        vm = (0, (FIX / "macos_vm_stat.txt").read_text(encoding="utf-8"))
        runner = SequenceRunner(sysctl, vm, sysctl, vm)
        res = live.SystemResources(ctx("macos", runner=runner))
        ram = res.free_ram()
        expected = (100000 + 200000 + 50000) * 16384
        self.assertEqual((ram.free, ram.total), (expected, 34359738368))
        vram = res.free_vram()
        self.assertEqual([(v.target, v.free) for v in vram], [("unified memory", expected)])
        self.assertTrue(vram[0].source.startswith("unified memory"))

    def test_macos_vm_stat_failure(self):
        """A failing vm_stat gives an error reading."""
        sysctl = (0, (FIX / "macos_sysctl_arm64.txt").read_text(encoding="utf-8"))
        reading = live.SystemResources(ctx("macos", runner=SequenceRunner(sysctl, (1, "boom")))).free_ram()
        self.assertIn("vm_stat failed", reading.error)

    def test_disk_existing_and_missing_folder(self):
        """Disk is read for a temp folder and, for a missing child, at its anchor."""
        res = live.SystemResources(ctx("other"))
        with tempfile.TemporaryDirectory() as t:
            here = res.free_disk(t)
            missing = res.free_disk(Path(t) / "not-created-yet")
        self.assertTrue(here.ok and missing.ok)
        self.assertGreater(here.total, 0)
        self.assertEqual(here.kind, live.KIND_DISK)


class HasRoomTests(unittest.TestCase):
    """has_room(): fails closed on unknown values."""

    def reading(self, free):
        """A RAM reading with *free* bytes (None for unknown)."""
        return live.LiveReading(live.KIND_RAM, "system", free, None, NOW, "test",
                                None if free is not None else "unknown")

    def test_enough_and_not_enough(self):
        """Need plus headroom is compared with free, boundary included."""
        self.assertTrue(live.has_room(self.reading(10 * GIB), 8 * GIB, 2 * GIB))
        self.assertFalse(live.has_room(self.reading(10 * GIB - 1), 8 * GIB, 2 * GIB))

    def test_unknown_never_admits(self):
        """An error reading is never enough, even for a zero need."""
        self.assertFalse(live.has_room(self.reading(None), 0))


class FakeResourcesTests(unittest.TestCase):
    """FakeResources: what WS11 and WS10 tests will use."""

    def test_values_reads_and_changes(self):
        """Reads are counted in order and a changed value shows on the next read."""
        fake = live.FakeResources(disk={"D:\\cache": (5 * GIB, 100 * GIB)})
        self.assertEqual(fake.free_vram()[0].free, 6 * 1024 * MIB)
        self.assertEqual(fake.free_disk("D:\\cache").free, 5 * GIB)
        self.assertEqual(fake.free_disk("E:\\other").free, fake.disk_default[0])
        fake.ram = (1 * GIB, 32 * GIB)
        self.assertEqual(fake.free_ram().free, 1 * GIB)
        self.assertEqual(fake.reads, ["vram", "disk", "disk", "ram"])

    def test_failure_on_demand(self):
        """A kind in fail gives error readings that has_room refuses."""
        fake = live.FakeResources(fail={live.KIND_VRAM})
        reading = fake.free_vram()[0]
        self.assertFalse(reading.ok)
        self.assertFalse(live.has_room(reading, 0))

    def test_to_dict_carries_provenance(self):
        """The dict form keeps measured and source, like a profile section."""
        d = live.FakeResources().free_ram().to_dict()
        self.assertEqual((d["measured"], d["source"], d["kind"]), (live.FAKE_NOW, "fake", "ram"))

    def test_fake_satisfies_interface(self):
        """Both implementations expose the three LiveResources methods."""
        for impl in (live.FakeResources, live.SystemResources):
            for name in ("free_vram", "free_ram", "free_disk"):
                self.assertTrue(callable(getattr(impl, name)), (impl, name))


if __name__ == "__main__":
    unittest.main()
