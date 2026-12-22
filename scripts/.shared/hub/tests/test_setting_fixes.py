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
from hub.configcheck import rules_code  # noqa: E402
from hub.issues import setting_fixes, sync  # noqa: E402
from hub.l10n import t  # noqa: E402
from hub.settings import register, registry  # noqa: E402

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

    def test_portuguese_name_leaves_unreported_lines(self):
        """A matching pair quoted in a comment is not reported, so it is not rewritten."""
        text = b'# old value: "pt": "Portuguese"\nNAMES = {"pt": "Portuguese"}\n'
        self.put("names.py", text)
        made = setting_fixes.plan(self.project, setting_fixes.PT_VARIANT, "br")
        self.assertEqual([c["line"] for c in made.changes], [2])
        self.assertTrue(made.writes["names.py"].startswith(b'# old value: "pt": "Portuguese"\n'))

    def test_no_vscodeignore_beside_a_files_list(self):
        """vsce refuses both, so a package.json "files" list gets no new .vscodeignore."""
        manifest = {"name": "x", "engines": {"vscode": "^1.0.0"}, "files": ["out", "l10n"]}
        self.put("extension/package.json", json.dumps(manifest).encode())
        self.put("extension/l10n/bundle.l10n.json", b"{}")
        self.put("extension/tools/write.py", b'tmp = path.with_suffix(".tmp")\n')
        made = setting_fixes.plan(self.project, setting_fixes.TMP_IGNORED, "apply")
        self.assertEqual(sorted(made.writes), [".gitignore"])
        setting_fixes.apply(self.project, made, "my_app", "run-1", self.backups)
        with self.assertRaises(setting_fixes.FixError) as caught:
            setting_fixes.plan(self.project, setting_fixes.TMP_IGNORED, "apply")
        self.assertEqual(caught.exception.key, "issues.fix_error.files_list")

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
        # Plan 9.8: the document names the run whose Undo puts the old file back.
        self.assertTrue(doc["backup_run"].startswith("issue-fix-"))

    def test_undo_of_a_fix_puts_the_file_back(self):
        """restore --run of the named run is a whole-file Undo: the old file returns; a second Undo refuses."""
        from hub.write import file_undo  # noqa: PLC0415
        self.put("names.py", _TABLE)
        made = setting_fixes.plan(self.project, setting_fixes.PT_VARIANT, "br")
        run = file_undo.new_run_id("issue-fix")
        folder = setting_fixes.apply(self.project, made, "my_app", run, self.backups)
        self.assertTrue(setting_fixes.undo_recorded(folder))
        done = file_undo.undo(self.backups, "my_app", self.project, run, apply=True)
        self.assertIsNone(done.refused)
        self.assertEqual((self.project / "names.py").read_bytes(), _TABLE)
        self.assertEqual(file_undo.undo(self.backups, "my_app", self.project, run, apply=True).refused, file_undo.ALREADY)

    def test_undo_refuses_after_a_later_change(self):
        """A file changed after the fix is never overwritten by its Undo."""
        from hub.write import file_undo  # noqa: PLC0415
        self.put("names.py", _TABLE)
        made = setting_fixes.plan(self.project, setting_fixes.PT_VARIANT, "br")
        run = file_undo.new_run_id("issue-fix")
        setting_fixes.apply(self.project, made, "my_app", run, self.backups)
        later = (self.project / "names.py").read_bytes() + b"# edited\n"
        self.put("names.py", later)
        self.assertEqual(file_undo.undo(self.backups, "my_app", self.project, run, apply=True).refused, file_undo.CHANGED)
        self.assertEqual((self.project / "names.py").read_bytes(), later)

    def test_apply_refuses_a_change_nobody_previewed(self):
        """A file that changed after the preview is not written with the old preview's digest."""
        self.listed()
        _code, preview = self.run_cli("--preview", "--choice=br")
        changed = _TABLE + b'MORE = {"pt": "Portuguese"}\r\n'
        self.put("names.py", changed)
        target = mock.Mock()
        target.name = "my_app"
        with mock.patch.object(_common, "resolve_project", return_value=target), \
                mock.patch.object(_common, "write_refusal", return_value=None):
            code, doc = self.run_cli("--apply", "--choice=br", "--expect=" + preview["digest"])
            self.assertEqual((code, doc["applied"]), (1, False))
            self.assertEqual((self.project / "names.py").read_bytes(), changed)
            _code, again = self.run_cli("--preview", "--choice=br")
            code, doc = self.run_cli("--apply", "--choice=br", "--expect=" + again["digest"])
        self.assertEqual((code, doc["applied"]), (0, True))

    def test_registered_name_wins_over_a_folder_of_that_name(self):
        """A registered name plans on that project, not on a same-named folder under the working directory."""
        self.listed()
        elsewhere = Path(self._tmp.name) / "cwd"
        # The decoy: a folder under the working directory that shares the registered name.
        (elsewhere / "my_name").mkdir(parents=True)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(elsewhere)
        entry = mock.Mock(path=str(self.project))
        out = io.StringIO()
        with mock.patch.object(registry, "find", return_value=entry), contextlib.redirect_stdout(out):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "issues", "fix", "my_name", "1",
                             "--json", "--preview", "--choice=br"])
        self.assertEqual((code, json.loads(out.getvalue())["changes"][0]["file"]), (0, "names.py"))

    def test_failed_backup_says_nothing_changed(self):
        """A backup that cannot be made is not reported as a partial write."""
        self.listed()
        target = mock.Mock()
        target.name = "my_app"
        self.backups.write_bytes(b"a file where the backup folder should be")
        with mock.patch.object(_common, "resolve_project", return_value=target), \
                mock.patch.object(_common, "write_refusal", return_value=None):
            code, doc = self.run_cli("--apply", "--choice=br")
        self.assertEqual((code, doc["reason"], doc["backup"]), (1, t("issues.fix_error.backup"), None))
        self.assertEqual((self.project / "names.py").read_bytes(), _TABLE)

    def test_skipped_settings_still_recheck_listed_issues(self):
        """The hub's own folder: the listed issue stays while it is found and closes once fixed."""
        self.listed()
        skipped = self.doc([], hub_repo=True)
        sync.sync(self.hub, self.project, skipped, at="2026-12-01T11:00:00Z")
        self.assertEqual([r["status"] for r in sync.list_issues(self.hub, self.project)], ["open"])
        self.put("names.py", _TABLE.replace(b'"Portuguese",', b'"Brazilian Portuguese",'))
        sync.sync(self.hub, self.project, skipped, at="2026-12-01T12:00:00Z")
        self.assertEqual([r["status"] for r in sync.list_issues(self.hub, self.project)], ["closed"])

    def test_failed_write_names_the_backup(self):
        """A file that cannot be written is reported with the folder holding the earlier copy."""
        self.listed()
        target = mock.Mock()
        target.name = "my_app"
        with mock.patch.object(_common, "resolve_project", return_value=target), \
                mock.patch.object(_common, "write_refusal", return_value=None), \
                mock.patch.object(setting_fixes, "atomic_write_bytes", side_effect=PermissionError("held")):
            code, doc = self.run_cli("--apply", "--choice=br")
        self.assertEqual((code, doc["ok"], doc["applied"]), (1, False, False))
        self.assertTrue(Path(doc["backup"]).is_dir())
        self.assertEqual(doc["reason"], t("issues.fix_error.write", folder=doc["backup"]))
        self.assertTrue(any(Path(doc["backup"]).rglob("names.py")))
        self.assertEqual((self.project / "names.py").read_bytes(), _TABLE)

    def test_error_lines_exist(self):
        """Every refusal of a fix has its catalog line."""
        for key in ("no_fix", "nothing", "unreadable", "write", "backup", "changed", "files_list", "files_left",
                    "no_digest"):
            self.assertNotEqual(t(f"issues.fix_error.{key}", folder="x", files="x"), f"issues.fix_error.{key}")


class FilesListCardTests(_Base):
    """A package.json "files" list: the card explains the edit instead of offering a button that refuses."""

    def extension(self, ignored: bool) -> None:
        """An extension packed by a "files" list that writes temp files; *ignored*: git already skips them."""
        manifest = {"name": "x", "engines": {"vscode": "^1.0.0"}, "files": ["out", "l10n"]}
        self.put("extension/package.json", json.dumps(manifest).encode())
        self.put("extension/l10n/bundle.l10n.json", b"{}")
        self.put("extension/tools/write.py", b'tmp = path.with_suffix(".tmp")\n')
        if ignored:
            self.put(".gitignore", b"extension/l10n/*.tmp\n")
        note = {"rule_id": setting_fixes.TMP_IGNORED, "severity": "low", "evidence": "extension/l10n"}
        doc = {"schema": "project-check.v1", "state": "ok", "project": {"folder": str(self.project)},
               "settings_notes": [note]}
        sync.sync(self.hub, self.project, doc, at="2026-12-01T10:00:00Z")

    def listed_issue(self) -> dict:
        """The one issue as ``issues list --json`` prints it."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "issues", "list", str(self.project),
                      "--json"])
        return next(i for i in json.loads(out.getvalue())["issues"] if i["rule"] == setting_fixes.TMP_IGNORED)

    def test_refusing_button_becomes_instructions(self):
        """Only the files list is left: no choices, the file to edit named and linked."""
        self.extension(ignored=True)
        issue = self.listed_issue()
        self.assertEqual((issue["fix_choices"], issue["fix_file"]), ([], "extension/package.json"))
        self.assertIn("extension/package.json", issue["fix"])
        self.assertIn("l10n/*.json", issue["fix"])

    def test_following_the_instruction_clears_the_rule(self):
        """A "files" list that names only the l10n JSON files packs no temp file: nothing is reported."""
        self.extension(ignored=True)
        self.assertEqual(len(rules_code.TMP_IGNORED.check(self.project)), 1)
        manifest = {"name": "x", "engines": {"vscode": "^1.0.0"}, "files": ["out", "l10n/*.json"]}
        self.put("extension/package.json", json.dumps(manifest).encode())
        self.assertEqual(rules_code.TMP_IGNORED.check(self.project), [])

    def test_item_with_one_of_two_files_written_is_partial(self):
        """Fix All names what was and was not written, and still exits as a failure."""
        self.put("extension/package.json", b'{"name": "x", "engines": {"vscode": "^1.0.0"}}')
        self.put("extension/l10n/bundle.l10n.json", b"{}")
        self.put("extension/tools/write.py", b'tmp = path.with_suffix(".tmp")\n')
        note = {"rule_id": setting_fixes.TMP_IGNORED, "severity": "low", "evidence": "extension/l10n"}
        doc = {"schema": "project-check.v1", "state": "ok", "project": {"folder": str(self.project)},
               "settings_notes": [note]}
        sync.sync(self.hub, self.project, doc, at="2026-12-01T10:00:00Z")
        real = setting_fixes.atomic_write_bytes

        def held(path, data):
            """.vscodeignore is held open by another program."""
            if Path(path).name == ".vscodeignore":
                raise PermissionError("held")
            real(path, data)

        target = mock.Mock()
        target.name = "my_app"

        def run_all(*argv: str) -> tuple[int, dict]:
            """One ``fix-all`` call with the write gate open."""
            out = io.StringIO()
            with mock.patch.object(_common, "resolve_project", return_value=target), \
                    mock.patch.object(_common, "write_refusal", return_value=None), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "issues", "fix-all",
                                 str(self.project), "--backup-root", str(self.backups), "--json", *argv])
            return code, json.loads(out.getvalue())

        digest = run_all("--preview")[1]["digest"]
        with mock.patch.object(setting_fixes, "atomic_write_bytes", side_effect=held):
            code, result = run_all("--apply", f"--expect={digest}")
        item = result["items"][0]
        self.assertEqual((code, item["status"]), (1, "partial"))
        self.assertIn(".gitignore", item["reason"])
        self.assertIn("extension/.vscodeignore", item["reason"])

    def test_button_stays_while_it_can_write(self):
        """.gitignore still lacks the line: the button works, and the plan says the step it leaves."""
        self.extension(ignored=False)
        issue = self.listed_issue()
        self.assertEqual((issue["fix_choices"], issue["fix_file"]), (["apply"], None))
        made = setting_fixes.plan(self.project, setting_fixes.TMP_IGNORED, "apply")
        self.assertEqual((made.left, made.left_files), ("issues.fix_error.files_left", ("extension/package.json",)))


class FixAllTests(_Base):
    """``issues fix-all``: one preview, one gate, one digest, a result per issue."""

    def setUp(self):
        """Two fixable file issues (Portuguese name, undeclared package) and one without a fix."""
        super().setUp()
        self.put("names.py", _TABLE)
        self.put("tool.py", b"import ctranslate2\n")
        self.put("requirements.txt", b"requests\n")
        notes = [{"rule_id": setting_fixes.PT_VARIANT, "severity": "low", "evidence": "names.py:2"},
                 {"rule_id": setting_fixes.UNDECLARED, "severity": "low", "evidence": "tool.py:1"},
                 {"rule_id": "engine.num_ctx_missing", "severity": "low", "evidence": "tool.py:1"}]
        doc = {"schema": "project-check.v1", "state": "ok", "project": {"folder": str(self.project)},
               "settings_notes": notes}
        sync.sync(self.hub, self.project, doc, at="2026-12-01T10:00:00Z")
        self.numbers = {r["rule"]: r["number"] for r in sync.list_issues(self.hub, self.project)}

    def line(self, *argv: str) -> tuple[int, str]:
        """One ``issues fix-all`` command line: exit code and stdout."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "issues", "fix-all", *argv])
        return code, out.getvalue()

    def run_all(self, *argv: str, allowed: bool = False) -> tuple[int, dict]:
        """``fix-all`` on the project folder as JSON; *allowed* opens the write gate."""
        words = [str(self.project), "--backup-root", str(self.backups), "--json", *argv]
        if not allowed:
            code, out = self.line(*words)
            return code, json.loads(out)
        target = mock.Mock()
        target.name = "my_app"
        with mock.patch.object(_common, "resolve_project", return_value=target), \
                mock.patch.object(_common, "write_refusal", return_value=None):
            code, out = self.line(*words)
        return code, json.loads(out)

    def snapshot(self) -> tuple[bytes, bytes]:
        """The two files a fix of this project touches."""
        return (self.project / "names.py").read_bytes(), (self.project / "requirements.txt").read_bytes()

    def test_preview_lists_only_the_fixable_and_writes_nothing(self):
        """Both file fixes with their lines and the default variant; the other rule is not part of it."""
        before = self.snapshot()
        code, doc = self.run_all("--preview")
        self.assertEqual((code, doc["schema"], doc["applied"]), (0, "issues-fix-all.v1", False))
        self.assertEqual(sorted(i["rule"] for i in doc["items"]),
                         sorted([setting_fixes.PT_VARIANT, setting_fixes.UNDECLARED]))
        pt = next(i for i in doc["items"] if i["rule"] == setting_fixes.PT_VARIANT)
        self.assertEqual((pt["choice"], pt["status"]), ("br", "planned"))
        self.assertTrue(doc["digest"])
        self.assertEqual(self.snapshot(), before)

    def test_apply_needs_the_previewed_digest_and_the_gate(self):
        """No digest, another choice or an unapproved project: nothing changes."""
        before = self.snapshot()
        digest = self.run_all("--preview")[1]["digest"]
        pt = f"--choice={self.numbers[setting_fixes.PT_VARIANT]}=pt"
        for argv, allowed, reason in (((), True, t("issues.fix_error.no_digest")),
                                      ((f"--expect={digest}", pt), True, t("issues.fix_error.changed")),
                                      ((f"--expect={digest}",), False, None)):
            with self.subTest(argv=argv):
                code, doc = self.run_all("--apply", *argv, allowed=allowed)
                self.assertEqual((code, doc["ok"], doc["applied"], doc["items"]), (1, False, False, []))
                if reason:
                    self.assertEqual(doc["reason"], reason)
                self.assertEqual(self.snapshot(), before)

    def test_protected_project_is_refused(self):
        """An approved project inside a protected folder gets no change."""
        register.add(self.hub, self.project, "my_app", hub_config=True)
        register.set_approval(self.hub, "my_app", True)
        before = self.snapshot()
        with mock.patch.dict(os.environ, {"SAROPA_TRANSLATE_PROTECTED": str(self.project)}):
            digest = json.loads(self.line("my_app", "--preview", "--json")[1])["digest"]
            code, out = self.line("my_app", "--apply", f"--expect={digest}", "--json")
        self.assertEqual((code, json.loads(out)["applied"]), (1, False))
        self.assertEqual(self.snapshot(), before)

    def test_apply_writes_each_and_backs_up(self):
        """Both files change in one run with the picked variant; each issue has its result."""
        pt = f"--choice={self.numbers[setting_fixes.PT_VARIANT]}=pt"
        digest = self.run_all("--preview", pt)[1]["digest"]
        code, doc = self.run_all("--apply", pt, f"--expect={digest}", allowed=True)
        self.assertEqual((code, doc["applied"], [i["status"] for i in doc["items"]]), (0, True, ["fixed", "fixed"]))
        self.assertIn(b"European Portuguese", self.snapshot()[0])
        self.assertIn(b"ctranslate2", self.snapshot()[1])
        self.assertEqual(sorted(p.name for p in Path(doc["backup"]).rglob("*") if p.suffix in (".py", ".txt")),
                         ["names.py", "requirements.txt"])

    def test_undo_puts_both_files_back_and_refuses_after_a_later_edit(self):
        """Plan 9.8: one Undo of the batch run restores both files; a file edited since makes it refuse, unchanged."""
        before = self.snapshot()
        digest = self.run_all("--preview")[1]["digest"]
        doc = self.run_all("--apply", f"--expect={digest}", allowed=True)[1]
        self.assertTrue(doc["backup_run"].startswith("issue-fix-all-"))
        # A batch of file fixes alone keeps no copy of the tool's settings (it does not change them).
        self.assertFalse((Path(doc["backup"]) / "_outside").exists())
        edited = self.project / "requirements.txt"
        edited.write_bytes(edited.read_bytes() + b"later\n")
        undo = ["restore", "my_app", "--run", doc["backup_run"], "--apply", "--json", "--backup-root", str(self.backups)]
        register.add(self.hub, self.project, "my_app", hub_config=True)
        register.set_approval(self.hub, "my_app", True)

        def restore() -> dict:
            """The restore document of one Undo."""
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), *undo])
            return json.loads(out.getvalue())

        self.assertEqual(restore()["refused_reason"], "changed")
        self.assertIn(b"later", edited.read_bytes())
        # The later edit taken out again: the files are as the batch left them, so Undo goes ahead.
        edited.write_bytes(edited.read_bytes().replace(b"later\n", b""))
        self.assertEqual(restore()["refused_reason"], None)
        self.assertEqual(self.snapshot(), before)

    def test_one_unwritable_file_fails_only_its_issue(self):
        """The other issue is still fixed; the failed one names the backup."""
        real = setting_fixes.atomic_write_bytes

        def held(path, data):
            """names.py is held open by another program."""
            if Path(path).name == "names.py":
                raise PermissionError("held")
            real(path, data)

        digest = self.run_all("--preview")[1]["digest"]
        with mock.patch.object(setting_fixes, "atomic_write_bytes", side_effect=held):
            code, doc = self.run_all("--apply", f"--expect={digest}", allowed=True)
        results = {i["rule"]: i for i in doc["items"]}
        self.assertEqual((code, results[setting_fixes.PT_VARIANT]["status"],
                          results[setting_fixes.UNDECLARED]["status"]), (1, "failed", "fixed"))
        self.assertIn(doc["backup"], results[setting_fixes.PT_VARIANT]["reason"])
        self.assertEqual(self.snapshot()[0], _TABLE)

    def test_two_fixes_of_one_file_add_up(self):
        """A later plan reads what an earlier one planned, so neither undoes the other."""
        first = setting_fixes.plan(self.project, setting_fixes.UNDECLARED, "apply")
        held = {"requirements.txt": first.writes["requirements.txt"] + b"extra\n"}
        again = setting_fixes.plan(self.project, setting_fixes.UNDECLARED, "apply", over=held)
        self.assertTrue(again.writes["requirements.txt"].startswith(held["requirements.txt"]))

    def test_bad_choice_is_a_usage_error(self):
        """A choice that is not NUMBER=ID never falls back to the default variant."""
        self.assertEqual(self.line(str(self.project), "--preview", "--choice=pt", "--json"), (2, ""))


class FixAllManifestTests(_Base):
    """The left-out manifest in a batch: only the tool's copy changes, and a save still due is said."""

    def test_manifest_item_is_unsaved_for_a_project_with_a_settings_file(self):
        """The preview writes nothing; the apply adds the file to the copy and reports it as not saved."""
        manifest = json.dumps({"name": "x", "engines": {"vscode": "^1.90.0"}, "displayName": "%n%"}).encode()
        self.put("package.json", manifest)
        for name in ("package.nls.json", "package.nls.de.json", "l10n/bundle.l10n.json", "l10n/bundle.l10n.de.json"):
            self.put(name, b'{"n": "Name"}')
        config = {"schema": "project-config.v1", "name": "my_app", "locales": ["de"], "resources": [
            {"name": "bundle", "adapter": "vscode_l10n_bundle", "source": "l10n/bundle.l10n.json",
             "pattern": "l10n/bundle.l10n.{file_tag}.json"}]}
        saved = self.put(".saropa/translate/config.yaml", json.dumps(config).encode()).read_bytes()
        note = {"rule_id": "settings.manifest_not_listed", "severity": "high", "evidence": "package.nls.json"}
        doc = {"schema": "project-check.v1", "state": "ok", "project": {"folder": str(self.project)},
               "settings_notes": [note]}
        sync.sync(self.hub, self.project, doc, at="2026-12-01T10:00:00Z")
        register.add(self.hub, self.project, "my_app", hub_config=True)
        register.set_approval(self.hub, "my_app", True)

        def line(*argv: str) -> dict:
            """One ``issues fix-all my_app ... --json`` document."""
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "issues", "fix-all", "my_app",
                          "--json", "--backup-root", str(self.backups), *argv])
            return json.loads(out.getvalue())

        preview = line("--preview")
        self.assertEqual([(i["kind"], i["status"], i["settings_files"]) for i in preview["items"]],
                         [("settings", "planned", ["package.nls.json"])])
        done = line("--apply", "--expect=" + preview["digest"])
        self.assertEqual([i["status"] for i in done["items"]], ["unsaved"])
        # The project's own settings file is never written by Fix All; the tool's copy is, with its backup.
        self.assertEqual((self.project / ".saropa/translate/config.yaml").read_bytes(), saved)
        self.assertTrue(done["backup"])
        # Asked again: nothing to add, and the step left is still said.
        self.assertEqual([i["status"] for i in line("--preview")["items"]], ["skipped"])
        # Plan 9.8: the batch names its run, and its Undo puts the tool's copy back, so the file is left out again.
        self.assertTrue(done["backup_run"].startswith("issue-fix-all-"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "restore", "my_app", "--run",
                             done["backup_run"], "--apply", "--json", "--backup-root", str(self.backups)])
        self.assertEqual((code, json.loads(out.getvalue())["refused_reason"]), (0, None))
        self.assertEqual([(i["status"], i["settings_files"]) for i in line("--preview")["items"]],
                         [("planned", ["package.nls.json"])])


class FixedRulesPinTests(unittest.TestCase):
    """The rules the tool fixes itself, pinned for the screens' write declaration."""

    def test_only_the_four_known_rules_are_fixed(self):
        """The Issues tab declares no translation file for a fix (extension screens/tabs/issues.ts).

        These fixes write ignore files, requirements.txt and the "pt" label in source or config
        files; only the ARB line-ending fix writes translation files, and the Issues tab declares
        every language for it (setting_fixes.TRANSLATION_FILE_FIXES, generated into the extension). A new fixable rule must say
        which translation files it writes there before this list grows.
        """
        self.assertEqual(set(setting_fixes.CHOICES),
                         {setting_fixes.TMP_IGNORED, setting_fixes.UNDECLARED, setting_fixes.PT_VARIANT,
                          setting_fixes.ARB_CRLF})


if __name__ == "__main__":
    unittest.main()
