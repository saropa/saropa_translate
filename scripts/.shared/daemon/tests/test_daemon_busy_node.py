"""node.exe is busy only when it is a real build, test or publish; a busy block is capped.

Why: every node.exe on the PC (Claude Code, language servers, npm helpers) used to block idle jobs, so a
download waited 11+ minutes. These tests check the command-line classification, the process rule and the
cap, and the wording of the wait (names the process, says how to clear it). No model, socket or real
process is touched.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests")]
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env as env  # noqa: E402

import unittest  # noqa: E402
from datetime import timedelta  # noqa: E402

from daemon import admission as adm  # noqa: E402
from daemon import signals as sg  # noqa: E402
from daemon import signals_windows as sw  # noqa: E402
from daemon import waits  # noqa: E402

NODE = '"C:\\Program Files\\nodejs\\node.exe"'
BUILDS = {
    NODE + ' C:\\p\\node_modules\\typescript\\bin\\tsc -p ./': "node.exe (tsc)",
    NODE + ' "C:\\p\\node_modules\\@vscode\\vsce\\vsce" package': "node.exe (vsce)",
    NODE + ' C:\\p\\node_modules\\jest\\bin\\jest.js': "node.exe (jest)",
    NODE + ' C:\\nodejs\\node_modules\\npm\\bin\\npm-cli.js run compile': "node.exe (npm run)",
    NODE + ' C:\\nodejs\\node_modules\\npm\\bin\\npm-cli.js publish': "node.exe (npm publish)",
}
NOT_BUILDS = [
    NODE + ' C:\\Users\\u\\AppData\\Roaming\\npm\\node_modules\\@anthropic-ai\\claude-code\\cli.js',
    NODE + ' C:\\p\\node_modules\\typescript\\lib\\tsserver.js --stdio',
    NODE + ' C:\\ext\\server\\out\\server.js --node-ipc --clientProcessId=1234',
    NODE + ' C:\\p\\node_modules\\typescript\\bin\\tsc --watch',
    NODE + ' C:\\nodejs\\node_modules\\npm\\bin\\npm-cli.js run watch',
    NODE + ' C:\\nodejs\\node_modules\\npm\\bin\\npm-cli.js config get prefix',
    NODE + ' C:\\p\\script.js',
    NODE,
    "",
    None,
]


class P(sw.Proc):
    """Short constructor for a process row."""


class NodeClassification(unittest.TestCase):
    """``node_build_label`` on command lines."""

    def test_builds_are_named(self):
        for line, label in BUILDS.items():
            with self.subTest(line=line):
                self.assertEqual(sw.node_build_label(line), label)

    def test_everything_else_is_not_busy(self):
        for line in NOT_BUILDS:
            with self.subTest(line=line):
                self.assertIsNone(sw.node_build_label(line))

    def test_busy_processes_judges_node_by_command_line(self):
        """Under a shell: a build blocks and is named; Claude Code and an unreadable line do not."""
        procs = [P(1, 0, "cmd.exe"), P(2, 1, "node.exe"), P(3, 1, "node.exe")]
        lines = {2: NODE + ' C:\\p\\node_modules\\typescript\\bin\\tsc', 3: NOT_BUILDS[0]}
        self.assertEqual(sw.busy_processes(procs, 99, lines.get), ("node.exe (tsc)",))
        # A reader that cannot read, or no reader: node is never assumed busy.
        self.assertEqual(sw.busy_processes(procs, 99, lambda pid: None), ())
        self.assertEqual(sw.busy_processes(procs, 99), ())
        # Not started under a shell (an editor host's own node): never busy even if it looks like tsc.
        self.assertEqual(sw.busy_processes([P(2, 0, "node.exe")], 99, lines.get), ())


# Real-shaped Windows command lines: (arguments after node.exe, expected label; None = not a build).
# "{nm}" is a project's node_modules, "{g}" the global one, "{npm}" npm's own CLI script.
_PATHS = {"nm": "C:\\src\\app\\node_modules", "g": "C:\\Users\\u\\AppData\\Roaming\\npm\\node_modules",
          "npm": '"C:\\Program Files\\nodejs\\node_modules\\npm\\bin\\npm-cli.js"'}
TABLE = [
    # Builds, tests and publishes.
    ("{nm}\\typescript\\bin\\tsc -p .", "node.exe (tsc)"),
    ('"{nm}\\.bin\\\\..\\typescript\\bin\\tsc" -p .', "node.exe (tsc)"),
    ("{nm}\\jest\\bin\\jest.js", "node.exe (jest)"),
    ("--experimental-vm-modules {nm}\\jest\\bin\\jest.js -w 4", "node.exe (jest)"),
    ("--require {nm}\\dotenv\\config.js {nm}\\mocha\\bin\\mocha.js", "node.exe (mocha)"),
    ("{nm}\\jest\\bin\\jest.js --watchAll=false dev", "node.exe (jest)"),
    ("{nm}\\vitest\\vitest.mjs run", "node.exe (vitest)"),
    ("{nm}\\@vscode\\vsce\\vsce package", "node.exe (vsce)"),
    ("{nm}\\@vscode\\vsce\\vsce publish --pre-release --out dev", "node.exe (vsce)"),
    ("{nm}\\webpack\\bin\\webpack.js --mode production", "node.exe (webpack)"),
    ("{nm}\\webpack-cli\\bin\\cli.js --mode production", "node.exe (webpack)"),
    ("{npm} run build", "node.exe (npm run)"),
    ("{npm} run build:dev", "node.exe (npm run)"),
    ("{npm} run build -w packages/core", "node.exe (npm run)"),
    ("{npm} test", "node.exe (npm test)"),
    ("{npm} publish --tag dev", "node.exe (npm publish)"),
    # Assistant, language servers and editor hosts.
    ("{g}\\@anthropic-ai\\claude-code\\cli.js", None),
    ("{g}\\@anthropic-ai\\claude-code\\cli.js --output-format stream-json --verbose", None),
    ("{nm}\\typescript\\lib\\tsserver.js --useInferredProjectPerProjectRoot", None),
    ("{nm}\\typescript\\lib\\typingsInstaller.js --globalTypingsCacheLocation C:\\c", None),
    ("{g}\\typescript-language-server\\lib\\cli.mjs --stdio", None),
    ("C:\\ext\\dbaeumer.vscode-eslint\\server\\out\\eslintServer.js --node-ipc --clientProcessId=12", None),
    ("{g}\\eslint_d\\dist\\daemon.js", None),
    ("C:\\VSCode\\resources\\app\\out\\bootstrap-fork.js --type=extensionHost", None),
    # Watchers and dev servers: they never end by themselves.
    ("{nm}\\typescript\\bin\\tsc --watch -p .", None),
    ("{nm}\\typescript\\bin\\tsc -w", None),
    ("{nm}\\esbuild\\bin\\esbuild src\\a.ts --bundle --watch", None),
    ("{nm}\\esbuild\\bin\\esbuild src\\a.ts --bundle --watch=forever", None),
    ("{nm}\\esbuild\\bin\\esbuild src\\a.ts --bundle --serve=8000", None),
    ("{nm}\\vite\\bin\\vite.js dev", None),
    ("{nm}\\vitest\\vitest.mjs watch", None),
    ("{nm}\\vitest\\vitest.mjs dev", None),
    ("{nm}\\jest\\bin\\jest.js --watchAll", None),
    ("{nm}\\webpack\\bin\\webpack.js --mode development serve", None),
    ("{nm}\\webpack-cli\\bin\\cli.js serve", None),
    ("{npm} run watch", None),
    ("{npm} run watch:ts", None),
    ("{npm} run dev:server", None),
    ("{npm} run test:watch", None),
    ("{npm} start", None),
    ("{npm} test -- --watch", None),
    ("{npm} exec vite dev", None),
]


class CommandLineTable(unittest.TestCase):
    """Each table row, as written and with the project inside folders whose names must not matter."""

    def test_table(self):
        for args, label in TABLE:
            line = NODE + " " + args.format(**_PATHS)
            # The same row from projects in "build", "test" and "dist" folders must read the same.
            for folder in ("src", "build", "test", "dist"):
                moved = line.replace("C:\\src\\", f"C:\\{folder}\\")
                with self.subTest(line=moved):
                    self.assertEqual(sw.node_build_label(moved), label)


class Cap(unittest.TestCase):
    """A busy block ends after ``busy_cap_seconds``; an unreadable list never does."""

    def _history(self, busy, seconds):
        """History of readings every 10 s over *seconds*, all with the same busy value."""
        clock = env.fake_clock()
        history = sg.SignalHistory()
        start = clock.now()
        for i in range(0, int(seconds) + 1, 10):
            history.add(sg.Snapshot(time=start + timedelta(seconds=i), busy_processes=busy))
        return history

    def test_cap(self):
        th = adm.Thresholds()
        for busy, seconds, blocked in [(("node.exe (tsc)",), 60, True), (("node.exe (tsc)",), 400, False),
                                       (None, 400, True)]:
            with self.subTest(busy=busy, seconds=seconds):
                history = self._history(busy, seconds)
                decision = adm.decide(history.last(), history, adm.Context(owner_ok=True), th)
                self.assertEqual("busy_process" in decision.reasons, blocked)


class CapSurvivesFlips(unittest.TestCase):
    """Readings that flip between busy and idle still reach the cap; the PC-in-use wait is capped too."""

    def _flipping(self, seconds):
        """A reading every 2 s; every 5th one (never the newest) is idle and empty, the rest are busy and in use."""
        clock = env.fake_clock()
        history = sg.SignalHistory()
        start = clock.now()
        for n, i in enumerate(range(0, int(seconds) + 1, 2)):
            # Offset 1 keeps the newest reading (n = 200 or 30) busy, so the rule itself is exercised.
            flip = n % 5 == 1
            snap = sg.Snapshot(time=start + timedelta(seconds=i), idle_seconds=4000.0 if flip else 5.0,
                               busy_processes=() if flip else ("node.exe (tsc)",))
            history.add(snap)
        return history

    def test_flipping_busy_readings_hit_the_cap(self):
        history = self._flipping(400)
        decision = adm.decide(history.last(), history, adm.Context(owner_ok=True), adm.Thresholds())
        self.assertNotIn("busy_process", decision.reasons)
        # Not yet covered by 60 s of history: still blocked.
        short = self._flipping(60)
        blocked = adm.decide(short.last(), short, adm.Context(owner_ok=True), adm.Thresholds())
        self.assertIn("busy_process", blocked.reasons)

    def test_mostly_idle_readings_do_not_count_as_busy(self):
        clock = env.fake_clock()
        history = sg.SignalHistory()
        for n, i in enumerate(range(0, 401, 2)):
            history.add(sg.Snapshot(time=clock.now() + timedelta(seconds=i),
                                    busy_processes=("x",) if n % 5 == 0 else ()))
        self.assertFalse(history.busy_for(300.0))

    def test_user_input_wait_is_capped_when_busy_flips_it(self):
        # Latest reading is "in use" (idle 5 s); most readings in the last 300 s were too.
        history = self._flipping(401)
        history.add(sg.Snapshot(time=history.last().time + timedelta(seconds=2), idle_seconds=5.0))
        decision = adm.decide(history.last(), history, adm.Context(owner_ok=True), adm.Thresholds(idle_seconds=300.0))
        self.assertNotIn("user_input", decision.reasons)
        short = self._flipping(60)
        short.add(sg.Snapshot(time=short.last().time + timedelta(seconds=2), idle_seconds=5.0))
        self.assertIn("user_input", adm.decide(short.last(), short, adm.Context(owner_ok=True),
                                               adm.Thresholds(idle_seconds=300.0)).reasons)

    def test_run_now_exempts_busy_process_and_user_input(self):
        snap = sg.Snapshot(time=env.fake_clock().now(), idle_seconds=1.0, busy_processes=("flutter.exe",))
        history = sg.SignalHistory()
        history.add(snap)
        decision = adm.decide(snap, history, adm.Context(owner_ok=True, run_now=True),
                              adm.Thresholds(idle_seconds=300.0))
        self.assertNotIn("busy_process", decision.reasons)
        self.assertNotIn("user_input", decision.reasons)

    def test_python_under_a_shell_is_not_busy(self):
        procs = [P(1, 0, "cmd.exe"), P(2, 1, "python.exe"), P(3, 1, "py.exe"), P(4, 1, "pythonw.exe")]
        self.assertEqual(sw.busy_processes(procs, 99), ())


class FullWindow(unittest.TestCase):
    """The cap needs the block to span the whole window; a folder name never decides a node build."""

    def _history(self, busy_from, seconds=400, flip_every=0):
        """Readings every 2 s; busy from *busy_from* s on; every *flip_every*-th busy one reads idle."""
        history = sg.SignalHistory()
        start = env.fake_clock().now()
        for n, i in enumerate(range(0, seconds + 1, 2)):
            flip = flip_every and n % flip_every == 1
            busy = i >= busy_from and not flip
            history.add(sg.Snapshot(time=start + timedelta(seconds=i), busy_processes=("x",) if busy else ()))
        return history

    def test_partial_window_does_not_release(self):
        # Busy only for the last 150 s of a 300 s window: 50% share, but the block began mid-window.
        self.assertFalse(self._history(busy_from=250).busy_for(300.0))
        # Busy since before the window opened: released.
        self.assertTrue(self._history(busy_from=0).busy_for(300.0))

    def test_full_window_with_flips_releases(self):
        self.assertTrue(self._history(busy_from=0, flip_every=5).busy_for(300.0))

    def test_folder_named_build_or_test_does_not_block(self):
        for folder in ("build", "test", "lsp-tools", "claude-notes"):
            with self.subTest(folder=folder):
                # A plain script in such a folder is no build; a real tsc in it still is one.
                self.assertIsNone(sw.node_build_label(NODE + f' C:\\{folder}\\script.js'))
                self.assertEqual(sw.node_build_label(NODE + f' C:\\{folder}\\node_modules\\typescript\\bin\\tsc'),
                                 "node.exe (tsc)")


class RamHysteresis(unittest.TestCase):
    """A job starts at the threshold; a running job pauses only below the floor derived from it."""

    def _decide(self, free, running):
        snap = sg.Snapshot(time=env.fake_clock().now(), idle_seconds=4000.0, free_ram_bytes=free)
        history = sg.SignalHistory()
        history.add(snap)
        ctx = adm.Context(owner_ok=True, running=running, model_loaded=running)
        return adm.decide(snap, history, ctx, adm.Thresholds(busy_cap_seconds=3600.0))

    def test_running_above_floor_is_not_paused(self):
        # The Dec 20 case: 7.80 GB free against the 8 GB start threshold.
        self.assertNotIn("ram", self._decide(int(7.8 * adm.GB), running=True).reasons)
        self.assertIn("ram", self._decide(int(7.8 * adm.GB), running=False).reasons)

    def test_running_below_floor_pauses(self):
        floor = adm.Thresholds().running_ram_floor_bytes
        self.assertEqual(floor, 5 * adm.GB)
        decision = self._decide(floor - 1, running=True)
        self.assertIn("ram", decision.reasons)
        self.assertEqual(decision.params["ram"]["need"], floor)
        self.assertNotIn("ram", self._decide(floor, running=True).reasons)


class WaitText(unittest.TestCase):
    """The wait names the process and says how it clears (UI guide 7.11)."""

    def test_names_process_and_fix(self):
        text = waits.reason_detail("busy_process", {"process": "node.exe (tsc)"})
        self.assertIn("node.exe (tsc)", text)
        self.assertIn("Close it", text)
        self.assertIn("5 minutes", text)
        self.assertIn("Close", waits.reason_detail("busy_process", {"process": None}))

    def test_saved_thresholds_show_in_text(self):
        """The wait names the cap and idle time admission judged with, not the defaults."""
        th = adm.Thresholds(busy_cap_seconds=600.0, idle_seconds=120.0, user_input_cap_seconds=900.0)
        snap = sg.Snapshot(time=env.fake_clock().now(), idle_seconds=5.0, busy_processes=("node.exe (tsc)",))
        history = sg.SignalHistory()
        history.add(snap)
        decision = adm.decide(snap, history, adm.Context(owner_ok=True), th)
        self.assertIn("10 minutes", waits.reason_detail("busy_process", decision.params["busy_process"]))
        text = waits.reason_detail("user_input", decision.params["user_input"])
        self.assertIn("15 minutes", text)
        self.assertIn("2 minutes", text)


if __name__ == "__main__":
    unittest.main()
