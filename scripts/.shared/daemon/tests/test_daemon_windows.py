"""Tests for the Windows signals and the locks, with fake Win32 layers (WS11 tasks 4 and 5).

Why: the Win32 calls can run only on the owner's PC (LOCAL-VERIFY), but
everything around them can be checked here: QUNS values by name, the idle
tick wrap, PDH instance names to processes with our own and Ollama's memory
excluded, the busy-process rule (image and parent chain, with editor
background servers let through by command line), CPU minus the daemon's own, unknown readings as None, the
keep-awake flags (system only, D25), a second instance refused (with a real
``flock`` on Linux), PID reuse detection by start time, the abandoned GPU
mutex, and the Job Object's kill-on-close flag.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests")]
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env as env  # noqa: E402

import ctypes  # noqa: E402
import unittest  # noqa: E402

from daemon import locks  # noqa: E402
from daemon import signals as sg  # noqa: E402
from daemon import signals_windows as sw  # noqa: E402

P = sw.Proc

# SDK program path used by the command lines below (shape as seen with VS Code open).
_DART = r"D:\tools\flutter\bin\cache\dart-sdk\bin\dart.exe"
_SNAPSHOT = f'"{_DART}" ' r'"D:\tools\flutter\bin\cache\flutter_tools.snapshot" '
# Command lines of background servers an editor starts on its own: never busy.
EDITOR_BACKGROUND = (
    _DART + " --old_gen_heap_size=3072 language-server --protocol=lsp --client-id=VS-Code --client-version=3.146.0",
    _DART + " tooling-daemon --machine",
    _DART + " devtools --machine --allow-embedding --dtd-uri ws://127.0.0.1:59892/abc=",
    _DART + " devtools --no-launch-browser",
    f'"{_DART}"  ' r'--packages="D:\tools\flutter\packages\flutter_tools\.dart_tool\package_config.json"  '
    r'"D:\tools\flutter\bin\cache\flutter_tools.snapshot" "daemon" ',
    f'"{_DART}"  ' r"--packages=d:\src\saropa_lints\.dart_tool\package_config.json "
    r"d:\src\saropa_lints\bin\lsp_server.dart ",
    f'"{_DART}"  ' r"--packages=d:\src\app\.dart_tool\package_config.json "
    r"D:\tools\Pub\Cache\hosted\pub.dev\saropa_lints-17.2.0\bin\lsp_server.dart",
)
# Real work, and look-alikes of the signatures above: all stay busy.
STILL_BUSY = (
    _DART + " test",
    _DART + " analyze",
    _DART + " run build_runner build",
    _DART + r" test test\language-server\tooling-daemon_test.dart",
    _SNAPSHOT + '"build" "apk"',
    _SNAPSHOT + '"test"',
    _SNAPSHOT + '"analyze"',
    _SNAPSHOT + '"pub" "publish"',
    _DART + " devtools",
    _DART + " language-server",
    _DART + " tooling-daemon",
    _DART + r" run d:\src\saropa_lints\bin\lsp_server.dart",
    _DART + r" d:\src\saropa_lints\bin\lsp_server.dart --extra",
    _DART + r" d:\src\other\bin\lsp_server.dart",
    _DART + r" d:\src\saropa_lints\bin\publish.dart",
    _DART,
    "",
    None,
)


class FakeNative:
    """Raw readings a test sets; a value that is an exception is raised."""

    def __init__(self, **values):
        self.values = {"idle_ticks": (1000, 401000), "notification_state": 5, "on_ac": True,
                       "nvml": (8 * 1024 ** 3, 3.0), "gpu_process_memory": {}, "processes": [],
                       "cpu_total_pct": 20.0, "prime": None}
        self.values.update(values)

    def __getattr__(self, name):
        def call():
            value = self.values[name]
            if isinstance(value, Exception):
                raise value
            return value
        return call


class HelperTests(unittest.TestCase):
    """Pure conversions."""

    def test_notification_names(self):
        self.assertEqual(sw.notification_name(3), sg.NOTIFY_D3D_FULLSCREEN)
        self.assertEqual(sw.notification_name(5), sg.NOTIFY_ACCEPTS)
        self.assertIsNone(sw.notification_name(99))
        self.assertEqual(set(sw.QUNS.values()), set(sg.NOTIFY_STATES))

    def test_idle_tick_wrap(self):
        self.assertEqual(sw.idle_seconds(1000, 6000), 5.0)
        self.assertEqual(sw.idle_seconds(0xFFFFFF00, 0x00000100), 0.512)

    def test_gpu_by_process(self):
        procs = [P(10, 1, "chrome.exe"), P(11, 1, "ollama.exe"), P(12, 1, "python.exe")]
        inst = {"pid_10_luid_0x1_phys_0": 1.0e9, "pid_10_luid_0x2_phys_0": 0.4e9, "pid_11_luid_0x1_phys_0": 6e9,
                "pid_12_luid_0x1_phys_0": 2e9, "pid_99_luid_0x1_phys_0": 5.0, "_Total": 9e9}
        self.assertEqual(sw.gpu_by_process(inst, procs, {12}), {"chrome.exe": 1_400_000_000, "pid 99": 5})

    def test_busy_processes(self):
        procs = [P(1, 0, "explorer.exe"), P(2, 1, "WindowsTerminal.exe"), P(3, 2, "cmd.exe"),
                 P(4, 3, "flutter.exe"), P(5, 4, "dart.exe"),            # flutter build in a terminal
                 P(6, 1, "Code.exe"), P(7, 6, "dart.exe"),               # analysis server: not a build
                 P(8, 3, "python.exe"), P(9, 8, "python.exe")]           # the daemon (8) and its child (9)
        self.assertEqual(sw.busy_processes(procs, own_pid=8), ("dart.exe", "flutter.exe"))
        # PID loops and gaps end the chain instead of hanging.
        loop = [P(20, 21, "dart.exe"), P(21, 20, "cmd.exe")]
        self.assertEqual(sw.busy_processes(loop, own_pid=1), ("dart.exe",))

    def test_editor_background_signatures(self):
        """Editor servers are recognized; real work, look-alikes and unreadable lines are not."""
        for line in EDITOR_BACKGROUND:
            with self.subTest(line=line):
                self.assertTrue(sw.is_editor_background("dart.exe", line))
        for line in STILL_BUSY:
            with self.subTest(line=line):
                self.assertFalse(sw.is_editor_background("dart.exe", line))
        # Only dart.exe: the same words on another program change nothing.
        self.assertFalse(sw.is_editor_background("python.exe", EDITOR_BACKGROUND[1]))

    def test_busy_processes_skips_editor_background(self):
        """The VS Code tree: servers under cmd.exe pass; a build in its terminal still blocks."""
        editor = [P(1, 0, "Code.exe"), P(2, 1, "cmd.exe"), P(3, 2, "dart.exe")]
        # A command typed in the integrated terminal: Code.exe, then the terminal's shell.
        terminal = [P(4, 1, "pwsh.exe"), P(5, 4, "dart.exe")]
        for line in EDITOR_BACKGROUND:
            with self.subTest(line=line):
                self.assertEqual(sw.busy_processes(editor, 99, {3: line}.get), ())
                # An editor server beside a real test run does not hide the test run.
                lines = {3: line, 5: _DART + " test"}
                self.assertEqual(sw.busy_processes(editor + terminal, 99, lines.get), ("dart.exe",))
        for line in STILL_BUSY:
            with self.subTest(line=line):
                self.assertEqual(sw.busy_processes(editor, 99, {3: line}.get), ("dart.exe",))
        # No reader at all: nothing can be proven, so it blocks.
        self.assertEqual(sw.busy_processes(editor, 99), ("dart.exe",))
        # A child of an ignored server is judged on its own command line.
        child = editor + [P(6, 3, "dart.exe")]
        lines = {3: EDITOR_BACKGROUND[4], 6: _DART + " analyze"}
        self.assertEqual(sw.busy_processes(child, 99, lines.get), ("dart.exe",))
        # Only dart.exe and node.exe command lines are ever read (never python.exe's).
        asked: list[int] = []
        sw.busy_processes([P(1, 0, "cmd.exe"), P(2, 1, "python.exe"), P(3, 1, "node.exe")], 99, asked.append)
        self.assertEqual(asked, [3])

    def test_snapshot_reads_command_lines(self):
        """``read`` passes the native reader through; a reader that fails leaves the process busy."""
        procs = [P(1, 0, "cmd.exe"), P(2, 1, "dart.exe")]
        rows = [(EDITOR_BACKGROUND[1], ()), (_DART + " test", ("dart.exe",)), (OSError("denied"), ("dart.exe",))]
        for line, busy in rows:
            with self.subTest(line=line):

                class Native(FakeNative):
                    """The base fake's readers take no argument; this one takes the process id."""

                    def process_command_line(self, pid):
                        if isinstance(line, Exception):
                            raise line
                        return line

                snap = sw.WindowsSignals(env.fake_clock(), native=Native(processes=procs), own_pid=77).read()
                self.assertEqual(snap.busy_processes, busy)

    def test_cpu_meter_subtracts_own_share(self):
        times = iter([(0.0, 0.0), (1.0, 2.0)])   # 1 s of own CPU over 2 s wall on 2 CPUs = 25%
        state = {}

        def pt():
            state["now"] = next(times)
            return state["now"][0]

        meter = sw.CpuMeter(cpus=2, process_time=pt, monotonic=lambda: state["now"][1])
        self.assertEqual(meter.other(60.0), 35.0)
        self.assertIsNone(sw.CpuMeter(cpus=1).other(None))


class WindowsSignalsTests(unittest.TestCase):
    """The snapshot from a fake native layer."""

    def test_snapshot(self):
        procs = [P(1, 0, "cmd.exe"), P(2, 1, "npm.exe"), P(3, 0, "game.exe")]
        native = FakeNative(processes=procs, gpu_process_memory={"pid_3_luid_0x1_phys_0": 3e9})
        snap = sw.WindowsSignals(env.fake_clock(), native=native, own_pid=77,
                                 cpu=sw.CpuMeter(cpus=1, process_time=lambda: 0.0, monotonic=lambda: 1.0)).read()
        self.assertEqual(snap.idle_seconds, 400.0)
        self.assertEqual(snap.notification_state, sg.NOTIFY_ACCEPTS)
        self.assertEqual((snap.free_vram_bytes, snap.gpu_util_pct), (8 * 1024 ** 3, 3.0))
        self.assertEqual(snap.other_gpu_process_bytes, {"game.exe": 3_000_000_000})
        self.assertEqual(snap.busy_processes, ("npm.exe",))
        self.assertTrue(snap.on_ac)
        self.assertIsNone(snap.free_ram_bytes)   # no resources reader given

    def test_failed_readers_are_unknown(self):
        boom = OSError("no")
        native = FakeNative(idle_ticks=boom, notification_state=boom, on_ac=boom, nvml=boom,
                            gpu_process_memory=boom, processes=boom, cpu_total_pct=boom)
        snap = sw.WindowsSignals(env.fake_clock(), native=native, own_pid=1).read()
        for field in ("idle_seconds", "notification_state", "free_vram_bytes", "gpu_util_pct", "other_cpu_pct",
                      "on_ac", "other_gpu_process_bytes", "busy_processes"):
            self.assertIsNone(getattr(snap, field), field)

    def test_unreadable_lists_are_unknown_not_empty(self):
        """A failed GPU counter or process listing must not look like "nobody else is running"."""
        procs = [P(3, 0, "game.exe")]
        gpu = {"pid_3_luid_0x1_phys_0": 3e9}
        rows = [
            # (native values, expected other GPU memory, expected busy list)
            ({"processes": procs, "gpu_process_memory": OSError("PDH")}, None, ()),
            ({"processes": OSError("snapshot"), "gpu_process_memory": gpu}, None, None),
            ({"processes": [], "gpu_process_memory": gpu}, None, None),
            ({"processes": procs, "gpu_process_memory": {}}, {}, ()),
        ]
        for values, other_gpu, busy in rows:
            with self.subTest(values=values):
                snap = sw.WindowsSignals(env.fake_clock(), native=FakeNative(**values), own_pid=1).read()
                self.assertEqual(snap.other_gpu_process_bytes, other_gpu)
                self.assertEqual(snap.busy_processes, busy)

    def test_gpu_is_read_after_the_cpu_collection(self):
        """The GPU figures come from the collection the CPU read makes, so CPU goes first."""
        order: list[str] = []

        class Native(FakeNative):
            """Records the order of the readers that matter."""

            def prime(self):
                order.append("prime")

            def cpu_total_pct(self):
                order.append("cpu")
                return 1.0

            def processes(self):
                order.append("processes")
                return [P(1, 0, "x.exe")]

            def gpu_process_memory(self):
                order.append("gpu")
                return {}

        sw.WindowsSignals(env.fake_clock(), native=Native(), own_pid=1).read()
        # Priming first, and the GPU figures only after the CPU collection and a fresh listing.
        self.assertEqual(order[0], "prime")
        self.assertLess(order.index("cpu"), order.index("gpu"))
        self.assertEqual(order[-2:], ["processes", "gpu"])

    def test_own_cpu_interval_starts_when_the_counter_is_primed(self):
        """Own CPU used before priming is not subtracted from the first reading; priming happens once."""
        now, own, primed = [0.0], [0.0], []

        class Native(FakeNative):
            """Priming happens now; the first collection takes one second."""

            def prime(self):
                primed.append(now[0])

            def cpu_total_pct(self):
                now[0] += 1.0
                own[0] += 0.1
                return 50.0

        meter = sw.CpuMeter(cpus=1, process_time=lambda: own[0], monotonic=lambda: now[0])
        signals = sw.WindowsSignals(env.fake_clock(), native=Native(), own_pid=1, cpu=meter,
                                    monotonic=lambda: now[0])
        # Startup work after the meter was made: 5 s of own CPU in 10 s.
        now[0], own[0] = 10.0, 5.0
        # Only the 0.1 s used in the 1 s since priming is subtracted: 50 - 10.
        self.assertAlmostEqual(signals.read().other_cpu_pct, 40.0)
        now[0] += 2.0
        signals.read()
        self.assertEqual(primed, [10.0])

    @unittest.skipUnless(sys.platform == "win32", "Win32Native loads Windows libraries")
    def test_failed_pdh_collection_is_unknown_for_cpu_and_gpu(self):
        """A failed collection leaves old samples behind; neither counter may be read from them."""

        class FakePdh:
            """Every collection fails; formatted reads would still answer."""

            def PdhCollectQueryData(self, query):
                return -2147481643  # PDH_NO_DATA as ctypes returns it

        native = sw.Win32Native(monotonic=lambda: 10.0, sleep=lambda s: None)
        native._pdh = (FakePdh(), None, None, None)
        with self.assertRaises(OSError):
            native.cpu_total_pct()
        with self.assertRaises(OSError):
            native.gpu_process_memory()

    @unittest.skipUnless(sys.platform == "win32", "Win32Native loads Windows libraries")
    def test_gpu_counter_status_is_compared_unsigned(self):
        """ctypes returns PDH_MORE_DATA as a negative int; other statuses are unknown, not "no users"."""
        # (size query status, instance count, expected result; None means it must raise)
        more_data = -2147481646  # 0x800007D2 as a signed 32-bit int, as measured on the owner's PC
        rows = [(0, 0, {}), (-1073738824, 0, None), (more_data, 0, {})]
        for status, items, expected in rows:
            fetched: list[bool] = []
            class FakePdh:
                """The size query returns *status*; the fetch succeeds with no items."""

                def PdhGetFormattedCounterArrayW(self, counter, fmt, size, count, buf, status=status,
                                                 fetched=fetched):
                    if buf is None:
                        size._obj.value, count._obj.value = 64, items
                        return status
                    # Reached only when PDH_MORE_DATA was recognized.
                    fetched.append(True)
                    count._obj.value = items
                    return 0

            native = sw.Win32Native()
            native._pdh = (FakePdh(), None, None, None)
            with self.subTest(status=status):
                if expected is None:
                    with self.assertRaises(OSError):
                        native.gpu_process_memory()
                else:
                    self.assertEqual(native.gpu_process_memory(), expected)
                # The old signed comparison returned {} without ever fetching the list.
                self.assertEqual(bool(fetched), status == more_data)

    def test_vram_falls_back_to_ws18(self):
        class Reading:
            def __init__(self, free):
                self.free = free

        class Resources:
            def free_vram(self):
                return [Reading(5), Reading(None), Reading(9)]

            def free_ram(self):
                return Reading(123)

        native = FakeNative(nvml=None)
        snap = sw.WindowsSignals(env.fake_clock(), native=native, resources=Resources(), own_pid=1).read()
        self.assertEqual((snap.free_vram_bytes, snap.gpu_util_pct, snap.free_ram_bytes), (9, None, 123))

    def test_native_refuses_off_windows(self):
        if sys.platform != "win32":
            with self.assertRaises(OSError):
                sw.Win32Native()
            self.assertIsNone(sw.default_signals(env.fake_clock()))

    @unittest.skipUnless(sys.platform == "win32", "Win32Native loads Windows libraries")
    def test_cpu_reading_waits_for_a_full_pdh_interval(self):
        """Bug infra_daemon_signals_other_cpu_near_100: no CPU reading spans less than the minimum interval.

        A collection milliseconds after the priming one read 0 or 100 percent
        on the owner's PC; the native layer must wait out the rest of
        MIN_PDH_INTERVAL_S first, and must not wait when readings are far apart.
        """
        now = [100.0]
        slept: list[float] = []
        collected: list[float] = []

        def sleep(seconds):
            # Fake time moves only when the code sleeps.
            slept.append(seconds)
            now[0] += seconds

        class FakePdh:
            """PDH stand-in: records collection times, returns 7 percent."""

            def PdhCollectQueryData(self, query):
                collected.append(now[0])
                return 0

            def PdhGetFormattedCounterValue(self, counter, fmt, kind, ref):
                ref._obj.doubleValue = 7.0
                return 0

        native = sw.Win32Native(monotonic=lambda: now[0], sleep=sleep)
        # Primed just now (as gpu_process_memory does first in read()).
        native._pdh = (FakePdh(), None, None, None)
        native._pdh_at = now[0]
        now[0] += 0.004
        self.assertEqual(native.cpu_total_pct(), 7.0)
        self.assertAlmostEqual(slept[0], sw.MIN_PDH_INTERVAL_S - 0.004)
        self.assertGreaterEqual(collected[-1] - 100.0, sw.MIN_PDH_INTERVAL_S)
        # Readings seconds apart (daemon serve's idle poll) never wait.
        now[0] += 5.0
        native.cpu_total_pct()
        self.assertEqual(len(slept), 1)

    def test_close_reads_repeat_the_cpu_value_without_collecting(self):
        """Reads before every string must not collect again, wait, or shorten the own-CPU interval."""
        now = [0.0]
        own = [0.0]
        totals = [60.0, 30.0]
        calls: list[float] = []

        class Native(FakeNative):
            """Counts CPU collections; each real one returns the next total."""

            def cpu_total_pct(self):
                calls.append(now[0])
                return totals.pop(0)

        meter = sw.CpuMeter(cpus=1, process_time=lambda: own[0], monotonic=lambda: now[0])
        signals = sw.WindowsSignals(env.fake_clock(), native=Native(), own_pid=1, cpu=meter,
                                    monotonic=lambda: now[0])
        now[0] = 2.0
        self.assertEqual(signals.read().other_cpu_pct, 60.0)
        # Half a second later: same value, no collection.
        now[0], own[0] = 2.5, 0.2
        self.assertEqual(signals.read().other_cpu_pct, 60.0)
        self.assertEqual(calls, [2.0])
        # Two seconds after the real reading: own CPU (0.4 s over 2 s = 20%) covers the whole span.
        now[0], own[0] = 4.0, 0.4
        self.assertEqual(signals.read().other_cpu_pct, 10.0)
        self.assertEqual(calls, [2.0, 4.0])

    def test_close_reads_keep_an_unknown_cpu_unknown(self):
        """A failed reading repeats as None (blocks admission), then is retried after the interval."""
        now = [0.0]
        native = FakeNative(cpu_total_pct=OSError("PDH"))
        signals = sw.WindowsSignals(env.fake_clock(), native=native, own_pid=1, monotonic=lambda: now[0])
        self.assertIsNone(signals.read().other_cpu_pct)
        native.values["cpu_total_pct"] = 20.0
        self.assertIsNone(signals.read().other_cpu_pct)
        now[0] = sw.MIN_PDH_INTERVAL_S
        self.assertIsNotNone(signals.read().other_cpu_pct)

    def test_gpu_counter_is_resident_memory(self):
        """The dedicated-usage counter reported more than the whole card held; the resident one is read."""
        self.assertEqual(sw.GPU_PROCESS_COUNTER, "\\GPU Process Memory(*)\\Local Usage")

    def test_ollama_cpu_share(self):
        """Same scale as other_cpu_pct; anything unmeasurable is unknown, never 0."""
        self.assertEqual(sw.ollama_cpu_pct({1: 1.0, 2: 0.0}, {1: 2.0, 2: 1.0}, 2.0, 4), 25.0)
        self.assertEqual(sw.ollama_cpu_pct({}, {}, 2.0, 4), 0.0)
        # A process started inside the interval (a model load) counts all its CPU time.
        self.assertEqual(sw.ollama_cpu_pct({1: 1.0}, {1: 2.0, 2: 1.0}, 2.0, 4), 25.0)
        for before, after, wall in ((None, {}, 1.0), ({}, None, 1.0), ({}, {}, 0.0), ({1: 1.0}, {}, 1.0),
                                    ({1: 1.0}, {2: 1.0}, 1.0), ({1: 5.0}, {1: 1.0}, 1.0)):
            with self.subTest(before=before, after=after, wall=wall):
                self.assertIsNone(sw.ollama_cpu_pct(before, after, wall, 4))

    def test_ollama_cpu_uses_the_cpu_interval(self):
        """Measured between collections, repeated on close reads, unknown when a process cannot be read."""
        now, used, denied, asked = [0.0], [10.0], [False], []

        class Native(FakeNative):
            """One Ollama process and one other; a collection takes one second."""

            def processes(self):
                return [P(5, 1, "Ollama.exe"), P(6, 1, "chrome.exe")]

            def process_cpu_seconds(self, pid):
                asked.append(pid)
                if denied[0]:
                    raise OSError("access denied")
                return used[0]

            def cpu_total_pct(self):
                now[0] += 1.0
                used[0] += 0.5
                return 80.0

        meter = sw.CpuMeter(cpus=2, process_time=lambda: 0.0, monotonic=lambda: now[0])
        signals = sw.WindowsSignals(env.fake_clock(), native=Native(), own_pid=1, cpu=meter,
                                    monotonic=lambda: now[0])
        snap = signals.read()
        # 0.5 s over 1 s on 2 CPUs; the total keeps including it.
        self.assertEqual((snap.ollama_cpu_pct, snap.other_cpu_pct), (25.0, 80.0))
        count = len(asked)
        self.assertEqual(signals.read().ollama_cpu_pct, 25.0)
        self.assertEqual((len(asked), set(asked)), (count, {5}))
        now[0] += 5.0
        denied[0] = True
        self.assertIsNone(signals.read().ollama_cpu_pct)

    @unittest.skipUnless(sys.platform == "win32", "Win32Native loads Windows libraries")
    def test_process_cpu_seconds_reads_this_process(self):
        """The ctypes call returns this process's own CPU time, close to Python's figure."""
        import os
        import time
        self.assertAlmostEqual(sw.Win32Native().process_cpu_seconds(os.getpid()), time.process_time(), delta=0.5)

    def test_signals_command_prints_the_verdict(self):
        """``daemon signals`` adds the admission verdict to the readings."""
        import contextlib
        import io
        import json
        from unittest import mock
        from commands import cmd_daemon
        fake = sg.FakeSignals(env.fake_clock(), busy_processes=("dart.exe",), ollama_cpu_pct=None)
        out = io.StringIO()
        with mock.patch.object(cmd_daemon.signals_windows, "default_signals", return_value=fake), \
                contextlib.redirect_stdout(out):
            self.assertEqual(cmd_daemon.main(["--settings-dir", str(env.temp_dir(self)), "signals"]), 0)
        doc = json.loads(out.getvalue())
        self.assertIsNone(doc["ollama_cpu_pct"])
        self.assertFalse(doc["would_run"])
        self.assertEqual([(b["rule"], b["process"]) for b in doc["blocked_by"]], [("busy_process", "dart.exe")])
        self.assertIn("backoff", doc["not_judged"])
        self.assertIn("300 s", doc["judged_on_one_sample"]["cpu"])
        self.assertIn("gpu_lock", doc["not_judged"])

    def test_signals_command_writes_nothing(self):
        """The read-only command leaves the hub folder as it found it: no log, status or journal."""
        import contextlib
        import io
        from unittest import mock
        from commands import cmd_daemon
        root = env.temp_dir(self)
        fake = sg.FakeSignals(env.fake_clock(), notification_state=sg.NOTIFY_D3D_FULLSCREEN)
        with mock.patch.object(cmd_daemon.signals_windows, "default_signals", return_value=fake), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cmd_daemon.main(["--settings-dir", str(root), "signals"]), 0)
        self.assertEqual(list(root.rglob("*")), [])

    def test_keep_awake_flags(self):
        calls = []

        class K32:
            def SetThreadExecutionState(self, flags):
                calls.append(flags)

        awake = sw.Win32KeepAwake(K32())
        awake.hold()
        awake.release()
        self.assertEqual(calls, [0x80000001, 0x80000000])   # no ES_DISPLAY_REQUIRED (0x2): display may sleep


class FakeMutex:
    """A named-mutex stand-in shared by two "processes"."""

    held: set = set()

    def __init__(self, name):
        self.name = name

    def create_exclusive(self):
        if self.name in FakeMutex.held:
            return False
        FakeMutex.held.add(self.name)
        return True

    def release(self):
        FakeMutex.held.discard(self.name)


class LockTests(unittest.TestCase):
    """Task 5: single instance, PID reuse, GPU mutex, Job Object."""

    def setUp(self):
        FakeMutex.held = set()
        self.folder = env.temp_dir(self)

    def test_second_instance_refused_with_flock(self):
        if sys.platform == "win32":
            self.skipTest("flock path is the non-Windows stand-in")
        first = locks.InstanceLock(self.folder)
        first.acquire()
        second = locks.InstanceLock(self.folder, pid=first.pid + 1)
        with self.assertRaises(locks.AlreadyRunning) as ctx:
            second.acquire()
        self.assertEqual(ctx.exception.holder["pid"], first.pid)
        self.assertTrue(ctx.exception.holder["alive"])
        first.release()
        self.assertFalse((self.folder / locks.LOCK_FILE).exists())
        second.acquire()
        second.release()

    def test_pid_reuse_is_not_alive(self):
        lock = locks.InstanceLock(self.folder, mutex=FakeMutex("d"), pid=4242, start_of=lambda pid: "T1")
        lock.acquire()
        holder = locks.read_holder(self.folder / locks.LOCK_FILE)
        self.assertTrue(holder.alive(lambda pid: "T1"))
        self.assertFalse(holder.alive(lambda pid: "T2"))    # same PID, another process
        self.assertFalse(holder.alive(lambda pid: None))    # gone
        lock.release()

    def test_release_keeps_another_holders_file(self):
        lock = locks.InstanceLock(self.folder, mutex=FakeMutex("d"), pid=1, start_of=lambda pid: "x")
        lock.acquire()
        (self.folder / locks.LOCK_FILE).write_text('{"pid": 2, "start": "y"}', encoding="utf-8")
        lock.release()
        self.assertTrue((self.folder / locks.LOCK_FILE).exists())

    def test_own_start_time_is_readable_on_linux(self):
        import os
        if sys.platform.startswith("linux"):
            self.assertIsNotNone(locks.process_start_time(os.getpid()))
            self.assertIsNone(locks.process_start_time(2 ** 22 + 12345))

    def test_win32_mutex_calls(self):
        class K32:
            def __init__(self, err):
                self.err, self.calls = err, []

            def CreateMutexW(self, sec, own, name):
                self.calls.append(("create", own, name))
                return 7

            def last_error(self):
                return self.err

            def CloseHandle(self, h):
                self.calls.append(("close", h))

            def ReleaseMutex(self, h):
                self.calls.append(("release", h))

            def WaitForSingleObject(self, h, ms):
                return self.wait

        ok = locks._Win32Mutex(locks.DAEMON_MUTEX, K32(0))
        self.assertTrue(ok.create_exclusive())
        taken = locks._Win32Mutex(locks.DAEMON_MUTEX, K32(locks.ERROR_ALREADY_EXISTS))
        self.assertFalse(taken.create_exclusive())
        self.assertIn(("close", 7), taken.k32.calls)
        for code, word in ((locks.WAIT_OBJECT_0, "acquired"), (locks.WAIT_ABANDONED, "abandoned"),
                           (locks.WAIT_TIMEOUT, "timeout")):
            k = K32(0)
            k.wait = code
            gpu = locks.GpuLock(locks._Win32Mutex(locks.GPU_MUTEX, k))
            self.assertEqual(gpu.acquire(), word != "timeout")
            self.assertEqual(gpu.last, word)
        self.assertEqual(locks.DAEMON_MUTEX, "Local\\saropa-translate-daemon")
        self.assertEqual(locks.GPU_MUTEX, "Local\\saropa-gpu-llm")

    def test_gpu_lock_off_windows_always_succeeds(self):
        if sys.platform != "win32":
            self.assertTrue(locks.GpuLock().acquire())

    def test_job_object_sets_kill_on_close(self):
        seen = {}

        class K32:
            def CreateJobObjectW(self, a, b):
                return 5

            def SetInformationJobObject(self, handle, cls, ptr, size):
                seen["cls"], seen["size"] = cls, size
                return 1

            def AssignProcessToJobObject(self, job, proc):
                seen["assigned"] = proc
                return 1

            def CloseHandle(self, h):
                seen["closed"] = h

        job = locks.JobObject(K32())
        self.assertEqual(seen["cls"], locks.JobObjectExtendedLimitInformation)
        self.assertEqual(job._info.BasicLimitInformation.LimitFlags, locks.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE)
        self.assertEqual(seen["size"], ctypes.sizeof(job._info))
        job.assign(99)
        job.close()
        self.assertEqual((seen["assigned"], seen["closed"]), (99, 5))


if __name__ == "__main__":
    unittest.main()
