"""Tests for ``build.py screens`` (``commands/cmd_screens.py``).

No VS Code, no window and no capture here: only the decisions around them (which
tabs and states, file names, what reaches the child's environment, which window
may be touched, the PNG written) and the dispatch from ``build.py``.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule).
_SHARED = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401

import importlib.util  # noqa: E402
import re  # noqa: E402
import struct  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
import zlib  # noqa: E402
from datetime import datetime  # noqa: E402
from unittest import mock  # noqa: E402

sys.path.insert(0, str(_SHARED / "commands"))
import cmd_screens  # noqa: E402


def _build_module():
    """Import scripts/build.py without writing bytecode into the scripts root."""
    spec = importlib.util.spec_from_file_location("build_for_screens", _SHARED.parent / "build.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    saved, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = saved
    return module


class ChoiceTests(unittest.TestCase):
    """Tabs, themes, widths and states."""

    def test_tabs_come_from_the_extension_source(self):
        """The real protocol.ts gives a tab list that holds the audit tabs."""
        source = cmd_screens.PROTOCOL.read_text(encoding="utf-8")
        ids = cmd_screens.tab_ids(source)
        self.assertTrue({"problems", "issues", "reports"} <= set(ids))
        # Overview stopped being a tab (UX redesign W9; its links open Translate), so it must not be captured.
        self.assertNotIn("overview", ids)
        # Every tab a screen shows must be parsed: an id the parser skips would silently get no screenshot.
        # The same file's SECTION_TABS is the second list to compare against.
        sections = source.split("export const SECTION_TABS", 1)[1].split("= {", 1)[1].split("};", 1)[0]
        shown = [tab for group in re.findall(r"\[([^\]]*)\]", sections) for tab in re.findall(r'"([^"]+)"', group)]
        self.assertEqual(sorted(ids), sorted(shown))
        with self.assertRaises(cmd_screens.ScreensError):
            cmd_screens.tab_ids("nothing here")

    def test_pick_defaults_to_all_and_refuses_unknown_names(self):
        """No value means everything; a typo is an error, not an empty run."""
        self.assertEqual(cmd_screens.pick(None, ["a", "b"], "tab"), ["a", "b"])
        self.assertEqual(cmd_screens.pick("b, a", ["a", "b"], "tab"), ["b", "a"])
        for bad in ("c", " , "):
            with self.assertRaises(cmd_screens.ScreensError):
                cmd_screens.pick(bad, ["a", "b"], "tab")

    def test_fixture_states(self):
        """One folder of fixtures is one state; otherwise each fixture subfolder is one."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "states"
            (root / "not_checked" / "tabs").mkdir(parents=True)
            (root / "empty").mkdir()
            # The underscore separates file name parts, so it is replaced.
            self.assertEqual(list(cmd_screens.fixture_states(root)), ["not-checked"])
            self.assertEqual(list(cmd_screens.fixture_states(root / "not_checked")), ["not-checked"])
            for bad in (root / "empty", root / "absent"):
                with self.assertRaises(cmd_screens.ScreensError):
                    cmd_screens.fixture_states(bad)

    def test_states_may_be_asked_by_their_folder_name(self):
        # "--states engine_missing" names the same state as the file names' "engine-missing".
        self.assertEqual(cmd_screens.state_name("engine_missing"), "engine-missing")
        self.assertEqual(cmd_screens.state_name("engine_missing,ready"), "engine-missing,ready")

    def test_names_and_output_folder(self):
        """The documented file name, and a second run in the same second gets its own folder."""
        self.assertEqual(cmd_screens.shot_name("overview", "default", "dark", "380", False), "overview_default_dark_380.png")
        self.assertIn("default-reducemotion_", cmd_screens.shot_name("overview", "default", "hc", "1280", True))
        with tempfile.TemporaryDirectory() as tmp:
            now = datetime(2026, 1, 2, 15, 4, 5)
            first, second = (cmd_screens.output_folder(Path(tmp), now) for _ in range(2))
            self.assertEqual((first.name, second.name), ("20260102_150405", "20260102_150405_2"))


class IsolationTests(unittest.TestCase):
    """What the child VS Code gets, and which window may be touched."""

    def test_environment_drops_go_ahead_and_parent_vscode(self):
        """No owner go-ahead, and nothing that would hand the launch to the owner's window."""
        env = {"PATH": "x", "SAROPA_TRANSLATE_OWNER_GO": "set", "VSCODE_IPC_HOOK_CLI": "pipe",
               "ELECTRON_RUN_AS_NODE": "1", "NODE_OPTIONS": "-r x"}
        self.assertEqual(cmd_screens.clean_env(env), {"PATH": "x"})

    def test_launch_uses_the_throwaway_profile(self):
        """User data and extensions are inside the temporary folder."""
        work = Path("work")
        args = cmd_screens.launch_args("code.cmd", work, work / "p")
        self.assertIn(f"--user-data-dir={work / 'user-data'}", args)
        self.assertIn(f"--extensions-dir={work / 'extensions'}", args)
        self.assertIn(f"--extensionDevelopmentPath={cmd_screens.EXTENSION}", args)

    def test_only_the_marked_window_is_ours(self):
        """The owner's windows are never in the list that is resized or closed."""
        windows = [(1, "main.py - Visual Studio Code"), (2, "[Extension Development Host] SaropaScreens-abc")]
        self.assertEqual(cmd_screens.own_windows(windows, "SaropaScreens-abc"), [2])
        self.assertEqual(cmd_screens.own_windows(windows, "SaropaScreens-zzz"), [])

    def test_finish_closes_only_its_own_window(self):
        """A window that ignores the quit command gets WM_CLOSE; no other handle does."""

        class FakeWin:
            """Window 7 stays open until close() names it."""

            def __init__(self):
                self.closed = []

            def exists(self, handle):
                return handle not in self.closed

            def close(self, handle):
                self.closed.append(handle)

        with tempfile.TemporaryDirectory() as tmp:
            session = cmd_screens.Session.__new__(cmd_screens.Session)
            session.win, session.comm, session.handle, session.step, session.marker = FakeWin(), Path(tmp), 7, 0, "m"
            with mock.patch.object(cmd_screens, "CLOSE_LIMIT", 0.2):
                session.finish()
            self.assertEqual(session.win.closed, [7])
            self.assertIn('"quit": true', (Path(tmp) / "cmd.json").read_text(encoding="utf-8"))


class StartRetryTests(unittest.TestCase):
    """A window that does not start in time is closed and tried once more."""

    def run_with(self, failures: int):
        """open_session over a fake Session whose first *failures* starts time out."""
        made, closed = [], []

        class FakeSession:
            def __init__(self, *_args):
                made.append(self)

            def start(self):
                if len(made) <= failures:
                    raise cmd_screens.ScreensError("timed out waiting for VS Code to start")

            def finish(self):
                closed.append(self)

        with mock.patch.object(cmd_screens, "Session", FakeSession), mock.patch("builtins.print"):
            try:
                _session, work = cmd_screens.open_session(None, "code", lambda folder: folder, "t", False)
                cmd_screens.remove_work(work)
            except cmd_screens.ScreensError:
                return len(made), len(closed), False
        return len(made), len(closed), True

    def test_one_retry_and_the_failed_window_is_closed(self):
        self.assertEqual(self.run_with(0), (1, 0, True))
        self.assertEqual(self.run_with(1), (2, 1, True))
        self.assertEqual(self.run_with(2), (2, 2, False))


class OutputTests(unittest.TestCase):
    """The PNG and the score sheet."""

    def test_png_reorders_channels(self):
        """Blue-green-red input comes out as red-green-blue rows with filter byte 0."""
        data = cmd_screens.png_bytes(2, 1, bytes([1, 2, 3, 255, 4, 5, 6, 255]))
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(struct.unpack(">II", data[16:24]), (2, 1))
        start = data.index(b"IDAT")
        length = struct.unpack(">I", data[start - 4:start])[0]
        self.assertEqual(zlib.decompress(data[start + 4:start + 4 + length]), bytes([0, 3, 2, 1, 6, 5, 4]))

    def test_blank_pictures_are_detected(self):
        """One color everywhere means nothing was drawn."""
        self.assertTrue(cmd_screens.is_blank(bytes([9, 9, 9, 255]) * 4))
        self.assertFalse(cmd_screens.is_blank(bytes([9, 9, 9, 255, 9, 8, 9, 255])))

    def test_score_sheet_lists_shots_by_tab(self):
        """The real template is kept and each tab gets its files."""
        template = cmd_screens.SCORE_SHEET.read_text(encoding="utf-8")
        sheet = cmd_screens.score_sheet(template, ["overview_default_dark_1280.png", "review_default_dark_380.png"])
        self.assertTrue(sheet.startswith(template.rstrip()))
        self.assertIn("### overview", sheet)
        self.assertIn("- `review_default_dark_380.png`", sheet)


class DispatchTests(unittest.TestCase):
    """``build.py screens`` hands its options to the step."""

    def test_options_reach_the_step(self):
        """Options are not mistaken for suite names, and a failure exits 5."""
        build = _build_module()
        with mock.patch.object(build, "run_step", return_value=(0, 0.0)) as step, mock.patch("builtins.print"):
            self.assertEqual(build.main(["screens", "--tabs", "overview"]), 0)
        step.assert_called_once_with("screens", ["--tabs", "overview"])
        # No console, so the failure is not asked about (a console run would prompt Ignore/Retry/Abort).
        with mock.patch.object(build, "run_step", return_value=(1, 0.0)), mock.patch("builtins.print"), \
                mock.patch.object(build, "stdin_is_console", return_value=False):
            self.assertEqual(build.main(["screens"]), 5)

    def test_bad_choice_stops_before_anything_opens(self):
        """An unknown theme exits 1 without compiling or starting VS Code."""
        with mock.patch.object(cmd_screens.shutil, "which", return_value="code.cmd"), \
                mock.patch.object(cmd_screens, "compile_extension") as compile_step, \
                mock.patch.object(cmd_screens.subprocess, "Popen") as popen, mock.patch("builtins.print"):
            self.assertEqual(cmd_screens.main(["--themes", "pink"]), 1)
        compile_step.assert_not_called()
        popen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
