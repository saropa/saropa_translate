"""Tests for the Windows signals and the locks, with fake Win32 layers (WS11 tasks 4 and 5).

Why: the Win32 calls can run only on the owner's PC (LOCAL-VERIFY), but
everything around them can be checked here: QUNS values by name, the idle
tick wrap, PDH instance names to processes with our own and Ollama's memory
excluded, the busy-process rule (image and parent chain, never command
line, V7), CPU minus the daemon's own, unknown readings as None, the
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


class FakeNative:
    """Raw readings a test sets; a value that is an exception is raised."""

    def __init__(self, **values):
        self.values = {"idle_ticks": (1000, 401000), "notification_state": 5, "on_ac": True,
                       "nvml": (8 * 1024 ** 3, 3.0), "gpu_process_memory": {}, "processes": [],
                       "cpu_total_pct": 20.0}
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
                      "on_ac"):
            self.assertIsNone(getattr(snap, field), field)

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
        # Readings seconds apart (daemon serve) never wait.
        now[0] += 5.0
        native.cpu_total_pct()
        self.assertEqual(len(slept), 1)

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
