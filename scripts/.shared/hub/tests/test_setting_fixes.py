"""The tool's own fixes of settings issues (``hub.issues.setting_fixes``, ``issues fix``).

Why these tests: each fix button on the Issues screen writes into a project. They prove that a preview
writes nothing, that a fix changes only the lines the rule reports today (newline style kept, backup
made), that an unapproved project is never written, that every rule has a plain title, and that a folder
whose settings the check skips still rechecks the issues already listed, so a fix can close them.

Synthetic data only; the tool data folder, the backups and every project are temp folders.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import cli  # noqa: E402
from hub.cli import _common  # noqa: E402
from hub.configcheck import notefix, runner  # noqa: E402
from hub.issues import setting_fixes, sync  # noqa: E402
from hub.l10n import t  # noqa: E402

# A language table that names pt without saying which Portuguese, in a CRLF file.
_TABLE = b'NAMES = {\r\n    "pt": "Portuguese",\r\n    "de": "German",\r\n}\r\n# Portuguese stays here\r\n'


class _Base(unittest.TestCase):
    """A temp tool data folder and a temp project folder."""

    def setUp(self):
        """Empty folders; the settings variable points at the temp tool folder."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_fix_test_")
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.hub, self.project, self.backups = base / "hub", base / "my_app", base / "backups"
        self.hub.mkdir()
        self.project.mkdir()
        patcher = mock.patch.dict(os.environ, {"SAROPA_TRANSLATE_SETTINGS_DIR": str(self.hub)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def put(self, rel: str, data: bytes) -> Path:
        """Write one project file."""
        path = self.project / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path


class TitleTests(unittest.TestCase):
    """No card shows a raw rule id."""

    def test_every_rule_has_a_plain_title(self):
        """Each registered rule has its own title, without the id or "does not pass"."""
        for rule in runner.all_rules():
            title = notefix.title_for(rule.rule_id, {})
            self.assertNotEqual(title, rule.rule_id)
            self.assertNotIn(rule.rule_id, title)
            self.assertNotIn("does not pass", title)
            self.assertNotEqual(title, f"health.title.{rule.rule_id}")


class PlanTests(_Base):
    """What each fix would write."""

    def test_portuguese_name_changes_only_the_pair(self):
        """The chosen variant replaces the name inside the pt pair; CRLF and other uses stay."""
        table = self.put("names.py", _TABLE)
        made = setting_fixes.plan(self.project, setting_fixes.PT_VARIANT, "br")
        self.assertEqual([(c["file"], c["line"]) for c in made.changes], [("names.py", 2)])
        self.assertEqual(table.read_bytes(), _TABLE, "planning writes nothing")
        folder = setting_fixes.apply(self.project, made, "my_app", "run-1", self.backups)
        self.assertEqual(table.read_bytes(), _TABLE.replace(b'"Portuguese",', b'"Brazilian Portuguese",'))
        self.assertTrue(any(folder.rglob("names.py")), "the old file is backed up")
        # Fixed now: asking again says there is nothing left, never an empty write.
        with self.assertRaises(setting_fixes.FixError) as caught:
            setting_fixes.plan(self.project, setting_fixes.PT_VARIANT, "pt")
        self.assertEqual(caught.exception.key, "issues.fix_error.nothing")

    def test_unknown_choice_or_rule(self):
        """An unknown choice or a rule without a fix never falls through to an edit."""
        for rule, choice in ((setting_fixes.PT_VARIANT, "apply"), ("code.load_error_returns_empty", "apply")):
            with self.assertRaises(setting_fixes.FixError) as caught:
                setting_fixes.plan(self.project, rule, choice)
            self.assertEqual(caught.exception.key, "issues.fix_error.no_fix")

    def test_requirements_lists_the_imported_package(self):
        """An imported translation package is appended to requirements.txt."""
        self.put("tool.py", b"import ctranslate2\n")
        self.put("requirements.txt", b"requests")
        made = setting_fixes.plan(self.project, setting_fixes.UNDECLARED, "apply")
        self.assertEqual(made.writes["requirements.txt"], b"requests\nctranslate2\n")

    def test_temp_files_are_added_to_both_ignore_lists(self):
        """Both .gitignore and the extension's .vscodeignore get the temp-file line."""
        self.put("extension/package.json", json.dumps({"name": "x", "engines": {"vscode": "^1.0.0"}}).encode())
        self.put("extension/l10n/bundle.l10n.json", b"{}")
        self.put("extension/tools/write.py", b'tmp = path.with_suffix(".tmp")\n')
        made = setting_fixes.plan(self.project, setting_fixes.TMP_IGNORED, "apply")
        self.assertEqual(sorted(made.writes), [".gitignore", "extension/.vscodeignore"])
        self.assertEqual(made.writes["extension/.vscodeignore"], b"l10n/*.tmp\n")


class CommandTests(_Base):
    """``issues fix`` and the recheck of a folder the settings check skips."""

    def doc(self, notes: list[dict], **extra) -> dict:
        """A minimal ``project-check.v1`` document with the given settings notes."""
        return {"schema": "project-check.v1", "state": "ok", "project": {"folder": str(self.project)},
                "problems": [], "problems_truncated": False, "settings_notes": notes,
                "totals": {"unused": 0, "unused_pending": False}, "unused": [],
                "extra_keys": {"count": 0, "items": []}, "saved_translations": {"checked": 0, "found": 0}, **extra}

    def listed(self) -> None:
        """One open pt issue on record, with the file it names."""
        self.put("names.py", _TABLE)
        note = {"rule_id": setting_fixes.PT_VARIANT, "severity": "low", "evidence": "names.py:2"}
        sync.sync(self.hub, self.project, self.doc([note]), at="2026-12-01T10:00:00Z")

    def run_cli(self, *argv: str) -> tuple[int, dict]:
        """One ``issues fix ... --json`` command line: exit code and document."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "issues", "fix",
                             str(self.project), "1", "--backup-root", str(self.backups), "--json", *argv])
        return code, json.loads(out.getvalue())

    def test_preview_writes_nothing_and_unapproved_is_refused(self):
        """A preview lists the line; an apply on an unregistered project changes nothing and says why."""
        self.listed()
        code, doc = self.run_cli("--preview", "--choice=pt")
        self.assertEqual((code, doc["schema"], doc["ok"], doc["applied"]), (0, "issues-fix.v1", True, False))
        self.assertIn("European Portuguese", doc["changes"][0]["after"])
        code, doc = self.run_cli("--apply", "--choice=pt")
        self.assertEqual((code, doc["ok"], doc["applied"]), (1, False, False))
        self.assertTrue(doc["reason"])
        self.assertEqual((self.project / "names.py").read_bytes(), _TABLE)

    def test_apply_writes_when_allowed(self):
        """With the write gate open the file changes and the backup is named."""
        self.listed()
        target = mock.Mock()
        target.name = "my_app"
        with mock.patch.object(_common, "resolve_project", return_value=target), \
                mock.patch.object(_common, "write_refusal", return_value=None):
            code, doc = self.run_cli("--apply", "--choice=br")
        self.assertEqual((code, doc["applied"]), (0, True))
        self.assertTrue(Path(doc["backup"]).is_dir())
        self.assertIn(b"Brazilian Portuguese", (self.project / "names.py").read_bytes())

    def test_skipped_settings_still_recheck_listed_issues(self):
        """The hub's own folder: the listed issue stays while it is found and closes once fixed."""
        self.listed()
        skipped = self.doc([], hub_repo=True)
        sync.sync(self.hub, self.project, skipped, at="2026-12-01T11:00:00Z")
        self.assertEqual([r["status"] for r in sync.list_issues(self.hub, self.project)], ["open"])
        self.put("names.py", _TABLE.replace(b'"Portuguese",', b'"Brazilian Portuguese",'))
        sync.sync(self.hub, self.project, skipped, at="2026-12-01T12:00:00Z")
        self.assertEqual([r["status"] for r in sync.list_issues(self.hub, self.project)], ["closed"])

    def test_error_lines_exist(self):
        """Every refusal of a fix has its catalog line."""
        for key in ("no_fix", "nothing", "unreadable", "write"):
            self.assertNotEqual(t(f"issues.fix_error.{key}"), f"issues.fix_error.{key}")


if __name__ == "__main__":
    unittest.main()
