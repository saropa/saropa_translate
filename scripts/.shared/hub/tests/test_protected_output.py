"""Logs and exports aimed into a protected project go to the tool's reports folder instead.

Defect: with saropa_lints open, a "Check Qwen" run wrote its log into saropa_lints/reports.
The "protected project" here is a folder named saropa_lints inside a temporary folder (the rule
matches by name); the real project is never touched, and the tool's reports folder is replaced by
a temporary one.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.cli import audit as cli_audit  # noqa: E402
from hub.engines import eventlog  # noqa: E402
from hub.engines.gate import _target_paths  # noqa: E402


class ProtectedOutputTests(unittest.TestCase):
    """One rule (target_paths.is_protected) for every log and export path."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name).resolve()
        self.lints = self.tmp / "saropa_lints"
        self.lints.mkdir()
        self.tool = self.tmp / "tool_reports"
        self.target_paths = _target_paths()
        patcher = mock.patch.object(self.target_paths, "TOOL_REPORTS", self.tool)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_redirect_moves_only_protected_paths(self):
        """A protected file or folder moves into the tool's reports; any other path is unchanged."""
        redirect = self.target_paths.redirect_output
        self.assertEqual(redirect(self.lints / "reports"), self.tool)
        self.assertEqual(redirect(self.lints / "out" / "audit.json"), self.tool / "audit.json")
        self.assertEqual(redirect(self.tmp / "other" / "audit.json"), self.tmp / "other" / "audit.json")

    def test_engine_log_never_lands_in_a_protected_project(self):
        """SAROPA_TRANSLATE_LOG_DIR pointing into the project is not obeyed."""
        with mock.patch.dict("os.environ", {eventlog.LOG_DIR_ENV: str(self.lints / "reports")}):
            written = eventlog.write("engines.status", {}, now=datetime(2026, 11, 29, 14, 0).astimezone())
        # The dated layout puts the day's file in a day folder under the redirected reports folder.
        self.assertEqual(written.parent.parent, self.tool)
        self.assertEqual(list(self.lints.iterdir()), [])

    def test_audit_out_is_redirected(self):
        """audit --out inside the project writes to the tool's reports."""
        args = SimpleNamespace(stdout=False, out=str(self.lints / "reports" / "a.json"))
        with mock.patch.object(cli_audit._audit.c5, "write") as write:
            out = cli_audit.emit({"generated_at": "x"}, args, self.tmp)
        self.assertEqual(out, self.tool / "a.json")
        write.assert_called_once()
        self.assertEqual(list(self.lints.iterdir()), [])

    def test_script_exit_codes(self):
        """The extension asks the rule by running the module: 0 writable, 3 protected, 2 usage.

        main() is called directly: hub tests start no processes.
        """
        with mock.patch.object(sys, "stderr"):
            for args, code in (([str(self.tmp / "other")], 0), ([str(self.lints)], 3), ([], 2)):
                self.assertEqual(self.target_paths.main(args), code, args)


class SettingsProtectedFoldersTests(unittest.TestCase):
    """Ruling O-S5 (plan step 9): folders added on Setup > Settings > Folders are protected too.

    Why: the list is read by the one rule every write path uses (target_paths.is_protected); it only adds
    protection, so saropa_lints stays protected whatever the list holds, and a damaged settings file never
    removes protection. All in a temporary tool data folder.
    """

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name).resolve()
        patcher = mock.patch.dict("os.environ", {"SAROPA_TRANSLATE_SETTINGS_DIR": str(self.tmp / "data")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.target_paths = _target_paths()
        self.shared = self.tmp / "data" / "settings" / "shared.json"

    def change(self, value) -> str:
        """``settings set shared shared.protected_folders`` through the store; returns its status."""
        from hub import settings  # noqa: PLC0415
        return settings.apply_change({"scope": "shared", "path": "shared.protected_folders", "value": value},
                                     self.tmp / "data").status

    def test_added_folder_is_protected_and_removable(self):
        """Saved through settings set, read by is_protected; removing it lifts only that protection."""
        mine = self.tmp / "mine"
        self.assertFalse(self.target_paths.is_protected(mine / "a.json"))
        self.assertEqual(self.change([str(mine)]), "applied")
        self.assertTrue(self.target_paths.is_protected(mine / "a.json"))
        self.assertEqual(self.change([]), "applied")
        self.assertFalse(self.target_paths.is_protected(mine / "a.json"))
        self.assertTrue(self.target_paths.is_protected(self.tmp / "saropa_lints" / "x"))

    def test_relative_or_repeated_folders_are_refused(self):
        """A relative path or the same folder twice is invalid; nothing is saved."""
        self.assertEqual(self.change(["relative/folder"]), "invalid")
        self.assertEqual(self.change([str(self.tmp / "a"), str(self.tmp / "A")]), "invalid")
        self.assertFalse(self.shared.exists())

    def test_damaged_file_keeps_saropa_lints_protected(self):
        """Unreadable settings add nothing and take nothing away."""
        self.shared.parent.mkdir(parents=True)
        self.shared.write_text("{ not json", encoding="utf-8")
        self.assertTrue(self.target_paths.is_protected(self.tmp / "saropa_lints"))
        self.assertFalse(self.target_paths.is_protected(self.tmp / "other"))


if __name__ == "__main__":
    unittest.main()
