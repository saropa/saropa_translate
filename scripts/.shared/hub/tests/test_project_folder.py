"""The hub's folder in a project (``.saropa/translate/``) and the move from ``.saropa-translate/``."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub import project_folder as pf  # noqa: E402


class ProjectFolderTest(unittest.TestCase):
    """Moving, merging and the ignore rules, on throwaway projects."""

    def setUp(self) -> None:
        """An empty project folder, removed afterwards."""
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "app"
        self.root.mkdir()
        self.old = self.root / ".saropa-translate"
        self.new = self.root / ".saropa" / "translate"
        # The move asks git about the throwaway project; hub tests block processes unless a file opts in.
        real = mock.patch.object(subprocess, "Popen", _hub_env.REAL_POPEN)
        real.start()
        self.addCleanup(real.stop)

    def put(self, relative: str, text: str) -> None:
        """Write one file of the project."""
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="")

    def read(self, relative: str) -> str:
        """The text of one file of the project."""
        return (self.root / relative).read_text(encoding="utf-8")

    def git(self, *args: str) -> str:
        """Run git in the project and return what it printed."""
        done = subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True, check=True)
        return done.stdout

    def test_new_project_uses_new_folder_and_creates_nothing(self) -> None:
        """Asking for the path writes nothing."""
        self.assertEqual(pf.project_folder(self.root), self.new)
        self.assertFalse((self.root / ".saropa").exists())

    def test_old_folder_is_moved_and_shared_folder_is_left_alone(self) -> None:
        """Every file arrives; other tools' files stay."""
        self.put(".saropa-translate/config.yaml", "c")
        self.put(".saropa-translate/provenance/fr.jsonl", "p")
        self.put(".saropa/diagnostics/lints.json", "l")
        self.assertEqual(pf.project_folder(self.root), self.new)
        self.assertEqual(self.read(".saropa/translate/config.yaml"), "c")
        self.assertEqual(self.read(".saropa/translate/provenance/fr.jsonl"), "p")
        self.assertEqual(self.read(".saropa/diagnostics/lints.json"), "l")
        self.assertFalse(self.old.exists())

    def stamp(self, relative: str, seconds: int) -> None:
        """Give one file a fixed modified time, so which copy is newer is not a race."""
        os.utime(self.root / relative, (seconds, seconds))

    def test_merge_keeps_the_newer_file_and_backs_up_the_other(self) -> None:
        """A name in both places: the newer copy stays, the other is kept inside the new folder, nothing is lost."""
        self.put(".saropa-translate/config.yaml", "old")
        self.put(".saropa-translate/levels.jsonl", "old-newer")
        self.put(".saropa-translate/provenance/fr.jsonl", "p")
        self.put(".saropa/translate/config.yaml", "new-newer")
        self.put(".saropa/translate/levels.jsonl", "new")
        self.stamp(".saropa-translate/config.yaml", 1000)
        self.stamp(".saropa/translate/config.yaml", 2000)
        self.stamp(".saropa-translate/levels.jsonl", 2000)
        self.stamp(".saropa/translate/levels.jsonl", 1000)
        report = pf.migrate_report(self.root)
        self.assertEqual(report.left_behind, [])
        self.assertEqual(self.read(".saropa/translate/config.yaml"), "new-newer")
        self.assertEqual(self.read(".saropa/translate/levels.jsonl"), "old-newer")
        self.assertEqual(self.read(".saropa/translate/merged-from-old-folder/config.yaml"), "old")
        self.assertEqual(self.read(".saropa/translate/merged-from-old-folder/levels.jsonl"), "new")
        self.assertEqual(self.read(".saropa/translate/provenance/fr.jsonl"), "p")
        self.assertEqual(sorted(report.backed_up), ["merged-from-old-folder/config.yaml",
                                                    "merged-from-old-folder/levels.jsonl"])
        # The old folder is removed only because it ended up empty.
        self.assertFalse(self.old.exists())

    def test_repeated_move_is_harmless(self) -> None:
        """A second call after a finished move changes nothing and a second conflict keeps the first backup."""
        self.put(".saropa-translate/config.yaml", "a")
        self.put(".saropa/translate/config.yaml", "b")
        self.stamp(".saropa-translate/config.yaml", 1000)
        self.stamp(".saropa/translate/config.yaml", 2000)
        pf.migrate_report(self.root)
        self.assertEqual(pf.migrate_report(self.root).moved, [])
        # A later stray old file of the same name does not overwrite the saved one.
        self.put(".saropa-translate/config.yaml", "c")
        self.stamp(".saropa-translate/config.yaml", 500)
        pf.migrate_report(self.root)
        self.assertEqual(self.read(".saropa/translate/merged-from-old-folder/config.yaml"), "a")
        self.assertEqual(self.read(".saropa/translate/merged-from-old-folder/config.yaml.2"), "c")

    def test_locked_file_stays_and_is_reported(self) -> None:
        """A file that cannot be renamed stays in the old folder, the others move, the reason is in_use."""
        self.put(".saropa-translate/config.yaml", "c")
        self.put(".saropa-translate/levels.jsonl", "l")
        self.put(".saropa/translate/other.txt", "o")
        real = os.rename

        def locked(src, dst, *a, **k):
            """Refuse only the config file, as a lock would."""
            if Path(src).name == "config.yaml":
                raise PermissionError("in use")
            return real(src, dst, *a, **k)

        with mock.patch("os.rename", side_effect=locked):
            report = pf.migrate_report(self.root)
        self.assertEqual(report.left_behind, ["config.yaml"])
        self.assertEqual(report.reason, "in_use")
        self.assertEqual(self.read(".saropa-translate/config.yaml"), "c")
        self.assertEqual(self.read(".saropa/translate/levels.jsonl"), "l")
        # The next call finishes the job.
        pf._REPORTS.clear()
        self.assertEqual(pf.migrate_report(self.root).left_behind, [])
        self.assertEqual(self.read(".saropa/translate/config.yaml"), "c")

    def test_failed_move_keeps_using_the_old_folder(self) -> None:
        """A file in use: nothing is lost and the settings are still found."""
        self.put(".saropa-translate/config.yaml", "c")
        with mock.patch("os.rename", side_effect=PermissionError):
            self.assertEqual(pf.project_folder(self.root), self.old)
        self.assertEqual(self.read(".saropa-translate/config.yaml"), "c")

    def test_protected_project_is_not_touched(self) -> None:
        """A read-only project keeps its old folder."""
        self.put(".saropa-translate/config.yaml", "c")
        with mock.patch.object(pf, "_protected", return_value=True):
            self.assertEqual(pf.project_folder(self.root), self.old)
        self.assertFalse((self.root / ".saropa").exists())

    def test_committed_folder_stays_visible_to_git(self) -> None:
        """``.saropa/`` ignored: only the hub's folder is let through."""
        self.git("init", "-q")
        self.put(".gitignore", "build/\r\n.saropa/\r\n")
        self.put(".saropa-translate/config.yaml", "c")
        self.git("add", ".gitignore")
        pf.migrate(self.root)
        self.put(".saropa/diagnostics/lints.json", "l")
        self.put("sub/.saropa/index.json", "i")
        listed = self.git("ls-files", "--others", "--exclude-standard").split()
        self.assertEqual(listed, [".saropa/translate/config.yaml"])
        self.assertIn(b"\r\n!/.saropa/translate/\r\n", (self.root / ".gitignore").read_bytes())

    def test_committed_old_folder_is_moved_with_git(self) -> None:
        """Contacts' case: committed old folder, new folder ignored. Files move as renames and stay tracked."""
        self.git("init", "-q")
        self.put(".gitignore", "**/.saropa/*\n!/.saropa/translate/\n/.saropa-translate\n/.saropa/translate\n")
        self.put(".saropa-translate/config.yaml", "c")
        self.put(".saropa-translate/provenance/fr.jsonl", "p")
        self.git("add", ".gitignore")
        self.git("add", "-f", ".saropa-translate")
        # A commit, so git can tell a rename from an add and a delete.
        self.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "x")
        self.assertEqual(pf.project_folder(self.root), self.new)
        self.assertFalse(self.old.exists())
        self.assertEqual(self.read(".saropa/translate/config.yaml"), "c")
        status = self.git("status", "--porcelain")
        self.assertIn("R  .saropa-translate/config.yaml -> .saropa/translate/config.yaml", status)
        self.assertNotIn(" D ", status)
        # A new history file is not hidden by the ignore rule that used to cover the folder.
        self.put(".saropa/translate/provenance/de.jsonl", "d")
        self.assertIn(".saropa/translate/provenance/de.jsonl",
                      self.git("ls-files", "--others", "--exclude-standard").split())
        self.assertTrue(pf.last_report(self.root).tracked)

    def test_moves_are_said_in_notes_with_a_fix(self) -> None:
        """The health check words a move and a locked file, each with its evidence path and a fix sentence."""
        from hub.configcheck import notefix  # noqa: PLC0415
        from hub.health import setupchecks  # noqa: PLC0415

        pf._REPORTS.clear()
        self.put(".saropa-translate/config.yaml", "c")
        done = setupchecks.folder_notes(self.root)
        self.assertEqual([n["rule_id"] for n in done], [setupchecks.RULE_FOLDER_MOVED])
        self.assertEqual(done[0]["evidence"], ".saropa/translate")
        pf._REPORTS.clear()
        self.put(".saropa-translate/config.yaml", "c")
        with mock.patch.object(pf, "_protected", return_value=True):
            left = setupchecks.folder_notes(self.root)
        self.assertEqual(left[0]["rule_id"], setupchecks.RULE_FOLDER_LEFT)
        self.assertEqual(left[0]["evidence"], ".saropa-translate/config.yaml")
        for rule in (setupchecks.RULE_FOLDER_MOVED, setupchecks.RULE_FOLDER_LEFT):
            self.assertNotIn("health.", notefix.fix_for(rule))

    def test_protected_report_names_the_reason(self) -> None:
        """A read-only project: nothing moves and the report says why."""
        self.put(".saropa-translate/config.yaml", "c")
        with mock.patch.object(pf, "_protected", return_value=True):
            report = pf.migrate_report(self.root)
        self.assertEqual((report.reason, report.left_behind), ("protected", ["config.yaml"]))

    def test_ignored_folder_stays_ignored_by_a_narrow_rule(self) -> None:
        """An ignored old folder gets a rule for ``.saropa/translate`` only."""
        self.git("init", "-q")
        self.put(".gitignore", "/.saropa-translate/\n")
        self.put(".saropa-translate/config.yaml", "c")
        pf.migrate(self.root)
        self.assertEqual(self.read(".gitignore"), "/.saropa-translate/\n/.saropa/translate/\n")

    def test_contents_pattern_does_not_hide_the_moved_files(self) -> None:
        """``.saropa/*`` and ``.saropa/**`` ignore the new folder too, so both get the keep line."""
        for pattern in (".saropa/*", ".saropa/**"):
            with self.subTest(pattern=pattern):
                self.setUp()
                self.git("init", "-q")
                self.put(".gitignore", f"{pattern}\n")
                self.put(".saropa-translate/config.yaml", "c")
                self.git("add", ".gitignore")
                pf.migrate(self.root)
                listed = self.git("ls-files", "--others", "--exclude-standard").split()
                self.assertEqual(listed, [".saropa/translate/config.yaml"])

    def test_first_history_write_keeps_the_folder_committed_once(self) -> None:
        """A store that creates its file adjusts an ignored ``.saropa/``; later files add no second line."""
        from hub.memory._jsonl import append_record  # noqa: PLC0415

        self.git("init", "-q")
        self.put(".gitignore", ".saropa/\n")
        append_record(self.new / "provenance" / "de.jsonl", {"a": 1})
        append_record(self.new / "levels.jsonl", {"a": 1})
        listed = self.git("ls-files", "--others", "--exclude-standard").split()
        self.assertIn(".saropa/translate/provenance/de.jsonl", listed)
        self.assertEqual(self.read(".gitignore").count("!/.saropa/translate/"), 1)

    def test_deliberately_ignored_folder_is_not_un_ignored(self) -> None:
        """The narrow ignore line a move wrote stays in charge."""
        self.git("init", "-q")
        text = ".saropa/\n/.saropa/translate/\n"
        self.put(".gitignore", text)
        self.put(".saropa/translate/config.yaml", "c")
        pf.keep_committed(self.root)
        self.assertEqual(self.read(".gitignore"), text)

    def test_keep_committed_leaves_unrelated_ignore_files_alone(self) -> None:
        """Nothing ignores the folder: ``.gitignore`` is not rewritten."""
        self.git("init", "-q")
        self.put(".gitignore", "build/\n")
        self.put(".saropa/translate/config.yaml", "c")
        pf.keep_committed(self.root)
        self.assertEqual(self.read(".gitignore"), "build/\n")


if __name__ == "__main__":
    unittest.main()
