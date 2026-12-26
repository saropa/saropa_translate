"""Shrink-only baseline, ``check --staged`` and ``--fail-on new`` (WS09 task 5, hub plan 3.10).

The git index is a fake (hub tests cannot start git): it maps staged paths
to the bytes the commit would hold.
"""
from __future__ import annotations

import json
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

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

from hub.cli import catalog_check as check_cli  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.memory.protected import ProtectedStore  # noqa: E402
from hub.write import baseline as bl  # noqa: E402
from hub.write import file_undo  # noqa: E402

ENGLISH = {"a": "Open {0}", "b": "Save", "c": "Close {0}"}


class FakeIndex:
    """Staged paths and index bytes; unstaged configured files come from the working tree."""

    def __init__(self, root: Path, staged: dict[str, bytes]) -> None:
        """*staged* maps project-relative paths to their staged bytes."""
        self.root = Path(root)
        self.files = staged

    def staged(self) -> set[str]:
        """The staged paths."""
        return set(self.files)

    def read(self, rel: str) -> bytes | None:
        """Staged bytes, else the committed (here: working tree) bytes."""
        if rel in self.files:
            return self.files[rel]
        path = self.root / rel
        return path.read_bytes() if path.is_file() else None

    def committed(self, rel: str) -> bytes | None:
        """No last commit: every text of a staged file is judged."""
        return None


class _Base(unittest.TestCase):
    """A project with one old damaged value (a: {0} dropped)."""

    def setUp(self):
        """Temp project with de damaged in key a and clean in b."""
        self._tmp = tempfile.TemporaryDirectory()
        self.project = wp.make_project(Path(self._tmp.name), ENGLISH,
                                       {"de": {"a": "Öffnen", "b": "Speichern"}, "fr": {"b": "Enregistrer"}})
        self.root = self.project.root
        self.bpath = bl.baseline_path(self.root)

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def run_check(self, *args, git=None) -> tuple[int, str]:
        """Run the check CLI on the project; returns (exit code, stdout and stderr)."""
        hub = Path(self._tmp.name) / "hub"
        project = str(self.root)
        # Writing the known-problems list needs an approved project named by its name
        # (hub.write.approval); the gate itself keeps reading the folder, as the commit hook calls it.
        if ("--init-baseline" in args or "--shrink-baseline" in args) and "--staged" not in args:
            project = wp.approve(hub, self.project)
        # The first list is backed up for Undo: into the temp folder, never the real LOCALAPPDATA.
        if "--init-baseline" in args and "--staged" not in args:
            args = (*args, "--backup-root", str(Path(self._tmp.name) / "backups"))
        with mock.patch.object(check_cli, "GIT_FACTORY", lambda root: git):
            code, out, err = wp.run_cli(check_cli, ["--settings-dir", str(hub), project, *args])
        return code, out + err


class BaselineTests(_Base):
    """The baseline file can only lose entries."""

    def test_new_damage_fails_with_old_present(self):
        """Old damage in the baseline passes; a new damaged value fails even next to it."""
        items = bl.scan(self.project)
        self.assertEqual([(i.key, i.finding.check_id) for i in items], [("a", "parity.count")])
        self.assertEqual(bl.init(self.bpath, items), 1)
        self.assertEqual(bl.new_items(bl.scan(self.project), bl.load(self.bpath)), [])
        de = self.root / wp.ref("de").path
        de.write_bytes(wp.dump({"a": "Öffnen", "b": "Speichern", "c": "Schließen"}))
        new = bl.new_items(bl.scan(self.project), bl.load(self.bpath))
        self.assertEqual([(i.key, i.finding.check_id) for i in new], [("c", "parity.count")])

    def test_changed_damaged_value_is_new(self):
        """A baseline entry covers one value hash; a different damaged value is checked again."""
        bl.init(self.bpath, bl.scan(self.project))
        (self.root / wp.ref("de").path).write_bytes(wp.dump({"a": "Öffnen!", "b": "Speichern"}))
        self.assertEqual(len(bl.new_items(bl.scan(self.project), bl.load(self.bpath))), 1)

    def test_shrink_only(self):
        """Fixing a value drops its entry; nothing can be added; init refuses an existing file."""
        bl.init(self.bpath, bl.scan(self.project))
        with self.assertRaises(bl.BaselineError):
            bl.init(self.bpath, [])
        with self.assertRaises(bl.BaselineError):
            bl.write(self.bpath, {("x", "k", "de", "empty", "sha256:0")}, bl.load(self.bpath))
        self.assertEqual(bl.shrink(self.bpath, bl.scan(self.project)), 0)
        (self.root / wp.ref("de").path).write_bytes(wp.dump({"a": "{0} öffnen", "b": "Speichern"}))
        self.assertEqual(bl.shrink(self.bpath, bl.scan(self.project)), 1)
        self.assertEqual(bl.load(self.bpath), frozenset())
        # A new damage after shrinking is not absorbed by shrink.
        (self.root / wp.ref("de").path).write_bytes(wp.dump({"a": "Öffnen", "b": "Speichern"}))
        self.assertEqual(bl.shrink(self.bpath, bl.scan(self.project)), 0)
        self.assertEqual(bl.load(self.bpath), frozenset())

    def test_damaged_baseline_is_loud(self):
        """An unreadable or incomplete baseline is an error, never empty."""
        self.bpath.write_text("{not json", encoding="utf-8")
        with self.assertRaises(bl.BaselineError):
            bl.load(self.bpath)
        self.bpath.write_text(json.dumps({"schema": bl.SCHEMA, "entries": [{"key": "a"}]}), encoding="utf-8")
        with self.assertRaises(bl.BaselineError):
            bl.load(self.bpath)

    def test_owner_override_not_reflagged(self):
        """Plan 3.11: an accepted finding on the exact value is not a gate finding."""
        sid = StringId(wp.ref("de").path, "a", "de")
        ProtectedStore.for_project(self.root).accept_finding(sid, "Öffnen", "parity.count", "label only", "owner")
        self.assertEqual(bl.scan(self.project), [])

    def test_missing_configured_file_fails(self):
        """A configured locale without its file stops the gate (plan 3.10 Q1/Q2)."""
        (self.root / wp.ref("fr").path).unlink()
        with self.assertRaises(bl.GateError):
            bl.scan(self.project)

    def test_unreadable_file_fails(self):
        """A catalog that does not parse stops the gate (invariant 3)."""
        (self.root / wp.ref("fr").path).write_bytes(b'{"b": "Enreg')
        with self.assertRaises(bl.GateError):
            bl.scan(self.project)


class CheckCliTests(_Base):
    """``check`` and ``check --staged``."""

    def test_full_check_fails_on_new_and_passes_with_baseline(self):
        """No baseline: the old damage is new; after init it passes; --fail-on any still fails."""
        code, out = self.run_check()
        self.assertEqual(code, check_cli.EXIT_FINDINGS)
        self.assertIn("parity.count", out)
        self.assertEqual(self.run_check("--init-baseline")[0], check_cli.EXIT_OK)
        self.assertEqual(self.run_check()[0], check_cli.EXIT_OK)
        self.assertEqual(self.run_check("--fail-on", "any")[0], check_cli.EXIT_FINDINGS)

    def test_first_list_can_be_undone_until_it_changes(self):
        """Plan 9.8: Remember Known Problems is a whole-file run; Undo removes the list, refused after a change."""
        code, out = self.run_check("--init-baseline", "--format", "json")
        doc = json.loads(out)
        run_id = doc["action"]["backup_run"]
        self.assertTrue(run_id.startswith(check_cli.INIT_RUN_PREFIX + "-"), doc)
        backups = Path(self._tmp.name) / "backups"
        name = self.project.name
        # A later tidy or edit owns the list: Undo would drop it, so it refuses and the list stays.
        written = self.bpath.read_bytes()
        self.bpath.write_bytes(written + b" ")
        self.assertEqual(file_undo.undo(backups, name, self.root, run_id, apply=True).refused, file_undo.CHANGED)
        self.assertTrue(self.bpath.exists())
        # As the write left it: Undo removes the list it created.
        self.bpath.write_bytes(written)
        self.assertIsNone(file_undo.undo(backups, name, self.root, run_id, apply=True).refused)
        self.assertFalse(self.bpath.exists())

    def test_staged_new_damage_blocks(self):
        """A staged damaged value fails although the old one is baselined; the working tree is ignored."""
        self.run_check("--init-baseline")
        rel = wp.ref("de").path
        staged = {rel: wp.dump({"a": "Öffnen", "b": "Speichern", "c": "Schließen"})}
        code, out = self.run_check("--staged", git=FakeIndex(self.root, staged))
        self.assertEqual(code, check_cli.EXIT_FINDINGS)
        # The line of key "c" is named with the file.
        self.assertIn(f"{rel}:4 c [de] parity.count", out)
        clean = {rel: wp.dump({"a": "Öffnen", "b": "Speichern", "c": "{0} schließen"})}
        self.assertEqual(self.run_check("--staged", git=FakeIndex(self.root, clean))[0], check_cli.EXIT_OK)

    def test_staged_english_checks_every_locale(self):
        """A staged English file checks every locale of that resource."""
        self.run_check("--init-baseline")
        staged = {wp.SOURCE: wp.dump({**ENGLISH, "b": "Save {0}"})}
        code, out = self.run_check("--staged", git=FakeIndex(self.root, staged))
        self.assertEqual(code, check_cli.EXIT_FINDINGS)
        self.assertIn("b [fr]", out)
        self.assertIn("b [de]", out)

    def test_nothing_staged_passes(self):
        """No staged catalog file: pass without reading catalogs."""
        code, out = self.run_check("--staged", git=FakeIndex(self.root, {"README.md": b"x"}))
        self.assertEqual(code, check_cli.EXIT_OK)
        self.assertIn("no staged catalog", out)

    def test_staged_cannot_change_baseline(self):
        """A commit cannot rewrite its own gate."""
        for flag in ("--init-baseline", "--shrink-baseline"):
            with self.subTest(flag=flag):
                self.assertEqual(self.run_check("--staged", flag, git=FakeIndex(self.root, {}))[0],
                                 check_cli.EXIT_ERROR)
        self.assertFalse(self.bpath.exists())

    def test_unapproved_or_folder_baseline_refused(self):
        """Fix: the known-problems list was written into any project; unapproved or by folder, it is refused."""
        hub = Path(self._tmp.name) / "hub"
        name = wp.approve(hub, self.project, approved=False)
        for project in (name, str(self.root)):
            with self.subTest(project=project):
                code, out, err = wp.run_cli(check_cli, ["--settings-dir", str(hub), project, "--init-baseline"])
                self.assertEqual(code, check_cli.EXIT_ERROR, out + err)
                self.assertIn("Nothing written", err)
        self.assertFalse(self.bpath.exists())

    def test_no_bypass_option(self):
        """The parser has no option that turns a failure into a pass (D18)."""
        import argparse  # noqa: PLC0415
        parser = argparse.ArgumentParser()
        check_cli.configure(parser)
        options = {o for a in parser._actions for o in a.option_strings}
        self.assertEqual(options, {"-h", "--help", "--staged", "--fail-on", "--fail-on-missing",
                                   "--fail-on-orphans",
                                   "--shrink-baseline", "--init-baseline",
                                   # Output form only; the verdict and exit code stay the same.
                                   "--format",
                                   # Where the first list's Undo backup goes; it changes no verdict.
                                   "--backup-root"})

    def test_older_damage_does_not_stop_a_commit(self):
        """Only texts changed since the last commit can stop it; "--fail-on any" still judges every text."""
        path = wp.ref("de").path
        old = (self.root / path).read_bytes()
        # The commit changes only the clean key b; key a was already damaged in the last commit.
        git = FakeIndex(self.root, {path: old.replace(b"Speichern", b"Sichern")})
        git.committed = lambda rel: (self.root / rel).read_bytes()
        code, out = self.run_check("--staged", git=git)
        self.assertEqual(code, check_cli.EXIT_OK, out)
        self.assertIn("changed since the last commit", out)
        self.assertEqual(self.run_check("--staged", "--fail-on", "any", git=git)[0], check_cli.EXIT_FINDINGS)

    def test_a_newly_damaged_text_still_stops_it(self):
        """A value this commit changes into a broken one blocks, last commit or not."""
        path = wp.ref("de").path
        old = (self.root / path).read_bytes()
        git = FakeIndex(self.root, {path: old.replace("Öffnen".encode("utf-8"), b"Auf")})
        git.committed = lambda rel: (self.root / rel).read_bytes()
        code, out = self.run_check("--staged", git=git)
        self.assertEqual(code, check_cli.EXIT_FINDINGS, out)
        self.assertIn(" a [de] parity.count", out)

    def test_cannot_judge_is_an_error(self):
        """Unreadable staged file or a broken config exit 2 (blocks the commit)."""
        staged = {wp.ref("de").path: b'{"a": '}
        self.assertEqual(self.run_check("--staged", git=FakeIndex(self.root, staged))[0], check_cli.EXIT_ERROR)
        (self.root / ".saropa/translate" / "config.json").write_text('{"schema": "project-config.v1"}',
                                                                      encoding="utf-8")
        self.assertEqual(self.run_check()[0], check_cli.EXIT_ERROR)


if __name__ == "__main__":
    unittest.main()
