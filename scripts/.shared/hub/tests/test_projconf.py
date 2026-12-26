"""``projconf``: show, change and save of one project's settings.

Why: this command is the only one that edits a project's settings file, so
the rules are pinned on temporary folders: show writes nothing; change
writes only the tool's data folder; save writes into the project only after
approval, never into a protected folder, keeps the keys it does not manage,
and the documents match the shapes of the screen fixtures.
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

from hub import cli, project_config  # noqa: E402
from hub.project_config.schema import LANGUAGE_NAMES  # noqa: E402
from hub.settings import paths, register, registry  # noqa: E402

FIXTURES = _hub_env.REPO / "extension" / "test" / "fixtures" / "screens"
SETTINGS = ".saropa/translate/config.yaml"


def _write(path: Path, data: object) -> None:
    """A JSON file, parents created."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _snapshot(folder: Path) -> dict[str, bytes]:
    """Every file under *folder* with its bytes, to prove nothing was written."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def _fixture(name: str) -> dict:
    """One screen fixture."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class _Case(unittest.TestCase):
    """A temporary data folder and a Flutter project with German and Brazilian Portuguese."""

    def setUp(self):
        """Create both."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_projconf_test_")
        base = Path(self._tmp.name).resolve()
        self.hub = base / "hub"
        self.project = base / "my app"
        self.l10n = self.project / "lib" / "l10n"
        for tag in ("en", "de", "pt_BR"):
            _write(self.l10n / f"app_{tag}.arb", {"@@locale": tag, "hello": "Hello"})

    def tearDown(self):
        """Remove them."""
        self._tmp.cleanup()

    def cli(self, *argv: str, folder: Path | None = None) -> tuple[int, dict | None, str]:
        """``(exit code, document, stderr)`` of one projconf command line."""
        out, err = io.StringIO(), io.StringIO()
        # A save or an undoable change keeps its backup in the temp folder (plan 9.8), never under the real
        # LOCALAPPDATA.
        if argv[:1] in (("save",), ("change",)) and "--json" in argv and "--backup-root" not in argv:
            argv = (*argv, "--backup-root", str(self.hub.parent / "backups"))
        line = ["--ui-locale", "en", "--settings-dir", str(self.hub), "projconf", str(folder or self.project), *argv]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(line)
        text = out.getvalue()
        return code, json.loads(text) if text else None, err.getvalue()

    def show(self) -> dict:
        """The view, which must succeed."""
        code, doc, _err = self.cli("show", "--json")
        self.assertEqual(code, 0)
        return doc

    def change(self, op: str, value: str) -> tuple[int, dict]:
        """One change."""
        code, doc, _err = self.cli("change", "--op", op, "--value", value, "--json")
        return code, doc

    def save(self, mode: str = "--apply") -> tuple[int, dict]:
        """Preview or apply."""
        code, doc, _err = self.cli("save", mode, "--json")
        return code, doc

    def approve(self) -> None:
        """Register (as health does) and record the owner's approval in the temporary registry."""
        result = register.add(self.hub, self.project, "my_app", hub_config=True)
        register.set_approval(self.hub, result.name, True)

    def settings(self) -> dict:
        """The project's settings file."""
        return json.loads((self.project / SETTINGS).read_text(encoding="utf-8"))

    def copy_file(self, name: str = "my_app") -> Path:
        """The tool's copy."""
        return paths.hub_config_file(self.hub, name)


class ShowTests(_Case):
    """``show`` reads only."""

    def test_view_lists_the_files_of_settings_detection_cannot_guess(self):
        """A set listed by hand is in ``config.resources``, so Finish can list its changed files."""
        _write(self.project / "web" / "strings.en.json", {"hello": "Hello"})
        _write(self.project / SETTINGS, {"schema": "project-config.v1", "name": "my_app", "locales": ["de"], "resources": [
            {"name": "web", "adapter": "web_json", "source": "web/strings.en.json",
             "pattern": "web/strings.{file_tag}.json"}]})
        doc = self.show()
        self.assertEqual(doc["config"]["resources"], [{"name": "web", "adapter": "web_json",
                                                       "source": "web/strings.en.json",
                                                       "pattern": "web/strings.{file_tag}.json"}])
        # Detection alone does not find this layout.
        self.assertNotIn("web/strings.{file_tag}.json", [r["pattern"] for r in doc["detected"]["resources"]])

    def test_view_error_names_the_damaged_copy(self):
        """Only the tool's damaged copy is sent as a path; the project's own file is named in ``saved``."""
        from hub.cli import projconf
        folder = self.project
        # Nothing damaged: no error at all.
        self.assertIsNone(projconf._view_error(projconf._State(folder, self.hub, None)))
        project_file = projconf._State(folder, self.hub, None, unreadable=True)
        self.assertNotIn("copy_path", projconf._view_error(project_file))
        copy = self.hub / "project_configs" / "my_app.json"
        damaged = projconf._State(folder, self.hub, None, unreadable=True, damaged_copy=copy)
        self.assertEqual(projconf._view_error(damaged)["copy_path"], str(copy))

    def test_load_tells_which_settings_file_is_damaged(self):
        """A damaged project file leaves the copy unnamed; a damaged copy beside a good file names the copy."""
        from unittest import mock
        from hub.cli import projconf
        from hub.settings import paths
        entry = mock.Mock()
        entry.name = "my_app"
        copy = paths.hub_config_file(self.hub, "my_app")
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_text("{broken", encoding="utf-8")
        with mock.patch.object(projconf, "_entry_for", return_value=entry):
            self.assertEqual(projconf._load(self.hub, self.project).damaged_copy, copy)
            (self.project / SETTINGS).parent.mkdir(parents=True, exist_ok=True)
            (self.project / SETTINGS).write_text("{broken", encoding="utf-8")
            state = projconf._load(self.hub, self.project)
        self.assertEqual((state.unreadable, state.damaged_copy), (True, None))

    def test_view_error_says_where_a_damaged_file_fails(self):
        """The JSON reader's line is sent; a schema problem or a file of the wrong shape has none, so none is sent."""
        path = self.project / SETTINGS
        path.parent.mkdir(parents=True, exist_ok=True)

        def error(text: str) -> dict:
            """The view's error for a settings file holding *text*."""
            path.write_text(text, encoding="utf-8")
            code, doc, _err = self.cli("show", "--json")
            self.assertEqual(code, 1)
            return doc["error"]

        # A missing comma: the reader names the line where it stopped.
        broken = error('{\n  "schema": "project-config.v1"\n  "locales": []\n}\n')
        self.assertEqual((broken["line"], broken["column"]), (3, 3))
        self.assertEqual(broken["problems"], ["Expecting ',' delimiter (the file is read as JSON)"])
        schema = error('{"schema": "project-config.v1", "locales": "fr", "resources": [], "typo": 1}')
        self.assertNotIn("line", schema)
        self.assertNotIn("column", schema)
        self.assertIn("typo: unknown key", schema["problems"])
        shape = error("[]")
        self.assertNotIn("line", shape)
        self.assertEqual(shape["problems"], ["expected a JSON object at the top level"])
        # A file that is not text: no line, and no absolute path in the words.
        path.write_bytes(b"\xff\xfe\x00")
        encoding = self.cli("show", "--json")[1]["error"]
        self.assertNotIn("line", encoding)
        self.assertTrue(encoding["problems"][0].startswith("cannot read: "))
        self.assertNotIn(str(self.project), encoding["problems"][0])

    def test_resources_view_skips_malformed_rows(self):
        """Hand-edited settings with broken rows still give a view."""
        from hub.cli import projconf
        self.assertEqual(projconf._resources_view({"resources": None}), [])
        self.assertEqual(projconf._resources_view({"resources": ["junk", {"name": "a"}, {"pattern": "x/{file_tag}.json"}]}),
                         [{"name": "", "adapter": "", "source": "", "pattern": "x/{file_tag}.json"}])

    def test_file_spellings_skip_malformed_settings(self):
        """Hand-edited settings with a broken resource list still give a view, with only real spellings."""
        from hub.cli import projconf
        # A non-list resource list: nothing to read, no crash.
        self.assertEqual(projconf._file_spellings({"resources": None}), {})
        # A non-mapping entry and an empty file tag are skipped; a real spelling stays.
        data = {"resources": ["junk", {"file_tags": {"pt-BR": "", "zh-TW": "zh_TW", "de": "de"}}]}
        self.assertEqual(projconf._file_spellings(data), {"zh-TW": ["zh_TW"]})

    def test_plural_checks_report_a_language_without_rules(self):
        """A tag the plural tables do not know is reported unchecked, without raising; prompt wording is not sent."""
        from hub.cli import projconf
        self.assertEqual(projconf._plural_checks("xx"), {"plural": False, "ordinal": False})
        self.assertEqual(projconf._plural_checks("fi"), {"plural": True, "ordinal": True})

    def test_detected_view_writes_nothing(self):
        """Nothing saved: the view is what is on disk, and neither folder changes."""
        before = _snapshot(self.project)
        doc = self.show()
        self.assertEqual(sorted(doc), sorted(_fixture("project-config.ok.json")))
        self.assertEqual(doc["saved"], {"exists": False, "file": None, "in_hub": False})
        self.assertEqual({k: doc["config"][k] for k in ("locales", "dnt_terms", "english_only")},
                         {"locales": ["de", "pt-BR"], "dnt_terms": [], "english_only": []})
        # Plan step 8: nothing chosen yet, so every project choice shows its default.
        self.assertEqual((doc["config"]["language_names"], doc["config"]["register"], doc["config"]["varieties"]),
                         ({}, {}, {}))
        self.assertEqual(doc["detected"]["resources"][0],
                         {"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
                          "pattern": "lib/l10n/app_{file_tag}.arb", "locales": ["de", "pt-BR"]})
        self.assertEqual(doc["names"], {"de": "German", "pt-BR": "Portuguese (Brazil)"})
        # Setup > Languages: both languages have plural and ordinal rules (pt-BR reads pt), one entry per name.
        self.assertEqual(doc["plural_checks"], {"de": {"plural": True, "ordinal": True},
                                                "pt-BR": {"plural": True, "ordinal": True}})
        # The file app_pt_BR.arb holds pt-BR: the extension needs the spelling to commit only written files.
        self.assertEqual(doc["config"]["file_tags"], {"pt-BR": ["pt_BR"]})
        self.assertEqual((doc["detected"]["candidates"], doc["disagreements"], doc["approved"]), ([], [], False))
        self.assertEqual(_snapshot(self.project), before)
        self.assertFalse(self.hub.exists())

    def test_available_matches_the_fixture(self):
        """The pick list is the one the screens were built against."""
        self.assertEqual(self.show()["available"], _fixture("project-config.ok.json")["available"])
        # One name per TARGET_LOCALES tag: 45 plus the eight WS27 region varieties.
        self.assertEqual(len(LANGUAGE_NAMES), 53)

    def test_disagreements_and_candidates(self):
        """A saved list that differs from disk is reported; two English files give one likely choice."""
        _write(self.project / SETTINGS, {"schema": "project-config.v1", "locales": ["de", "fr"], "resources": [
            {"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
             "pattern": "lib/l10n/app_{file_tag}.arb"}]})
        # A second set of the code's texts. Not the manifest: it is a companion of the code's texts,
        # never offered as the alternative English file (choosing it would drop the ARB set).
        _write(self.project / "l10n/bundle.l10n.json", {"Run": "Run"})
        _write(self.project / "l10n/bundle.l10n.fr.json", {"Run": "Lancer"})
        doc = self.show()
        self.assertEqual(doc["disagreements"], [{"kind": "on_disk_not_listed", "locale": "pt-BR"}])
        self.assertEqual([c["likely"] for c in doc["detected"]["candidates"]
                          if c["file"] == "lib/l10n/app_en.arb"], [True])
        self.assertEqual(sum(c["likely"] for c in doc["detected"]["candidates"]), 1)
        # The settings name app_en.arb, so that is why it is marked in use; the other file carries no reason.
        self.assertEqual({c["file"]: c["reason"] for c in doc["detected"]["candidates"]}.get("lib/l10n/app_en.arb"), "settings")
        self.assertEqual([c["reason"] for c in doc["detected"]["candidates"] if not c["likely"]], [""])

    def test_vendored_english_file_is_not_a_candidate(self):
        """An English file inside a dependency/example folder is not a second set; the warning needs two real sets."""
        _write(self.project / "dependency_overrides/arb_translate/example_l10n/app_en.arb", {"a": "A"})
        _write(self.project / "dependency_overrides/arb_translate/example_l10n/app_fr.arb", {"a": "A"})
        doc = self.show()
        self.assertEqual(doc["detected"]["candidates"], [])

    def test_empty_folder(self):
        """Nothing found: every list is empty, exit 0."""
        empty = Path(self._tmp.name) / "empty"
        empty.mkdir()
        code, doc, _err = self.cli("show", "--json", folder=empty)
        expected = _fixture("project-config.empty.json")
        self.assertEqual((code, doc), (0, expected))

    def test_unreadable_settings(self):
        """A damaged file: exit 1, the fixture's document, and no change or save over it."""
        path = self.project / SETTINGS
        path.parent.mkdir(parents=True)
        path.write_text("{ not json", encoding="utf-8")
        code, doc, _err = self.cli("show", "--json")
        self.assertEqual((code, doc), (1, _fixture("project-config.failed.json")))
        code, changed = self.change("add-dnt", "Saropa")
        self.assertEqual((code, changed["applied"], changed["refused"][0]["reason_key"]),
                         (1, False, "projconf.refused.unreadable"))
        self.assertEqual(self.save("--preview")[0], 0)
        self.assertEqual(self.save()[0], 1)
        self.assertEqual(path.read_text(encoding="utf-8"), "{ not json")

    def test_not_a_folder_is_usage(self):
        """Exit 2 and nothing on stdout."""
        code, doc, err = self.cli("show", "--json", folder=self.project / "absent")
        self.assertEqual((code, doc), (2, None))
        self.assertIn("absent", err)


class ChangeTests(_Case):
    """``change`` writes the tool's data folder only."""

    def test_add_locale_keeps_the_project_untouched(self):
        """The folder is registered unapproved; the copy gets the language with Flutter's file spelling."""
        before = _snapshot(self.project)
        code, doc = self.change("add-locale", "zh-tw")
        self.assertEqual((code, doc["applied"]), (0, True))
        self.assertEqual(sorted(doc), sorted(_fixture("project-config-change.ok.json")))
        # No settings file in the project: the check reads the tool's copy, so nothing waits for a save.
        self.assertFalse(doc["needs_save"])
        self.assertEqual(doc["view"]["config"]["locales"], ["de", "pt-BR", "zh-TW"])
        self.assertEqual(doc["view"]["saved"], {"exists": False, "file": None, "in_hub": True})
        held = json.loads(self.copy_file().read_text(encoding="utf-8"))
        self.assertEqual(held["resources"][0]["file_tags"], {"pt-BR": "pt_BR", "zh-TW": "zh_TW"})
        self.assertFalse(registry.find(registry.load(self.hub), "my_app").migration_approved)
        self.assertEqual(_snapshot(self.project), before)

    def test_already_so_and_invalid(self):
        """A repeat is exit 0 without a change; an unknown tag is refused; neither registers."""
        code, doc = self.change("add-locale", "de")
        self.assertEqual((code, doc["applied"], doc["refused"]), (0, False, []))
        for op, value in (("add-locale", "xx"), ("add-dnt", "  "), ("set-source", "../x_en.arb"),
                          ("set-source", "lib/l10n/missing_en.arb")):
            with self.subTest(op=op, value=value):
                code, doc = self.change(op, value)
                self.assertEqual((code, doc["applied"], doc["refused"][0]["reason_key"]),
                                 (1, False, "projconf.refused.invalid_value"))
        self.assertFalse(self.hub.exists())

    def test_last_language_cannot_be_removed(self):
        """A settings file with no language would be refused by the audit."""
        self.assertEqual(self.change("remove-locale", "de")[0], 0)
        code, doc = self.change("remove-locale", "pt-BR")
        self.assertEqual((code, doc["view"]["config"]["locales"]), (1, ["pt-BR"]))

    def test_words_and_keys(self):
        """Kept words and English-only keys are added once and removed."""
        self.change("add-dnt", "Saropa")
        self.change("add-english-only", "demo*")
        self.assertFalse(self.change("add-english-only", "demo*")[1]["applied"])
        config = self.show()["config"]
        self.assertEqual((config["dnt_terms"], config["english_only"]), (["Saropa"], ["demo*"]))
        self.change("remove-dnt", "Saropa")
        self.change("remove-english-only", "demo*")
        config = self.show()["config"]
        self.assertEqual((config["dnt_terms"], config["english_only"]), ([], []))

    def test_set_source(self):
        """The picked English file becomes the only set; the language list stays."""
        _write(self.project / "assets" / "en.json", {"a": "A"})
        code, doc = self.change("set-source", "assets\\en.json")
        self.assertEqual((code, doc["applied"]), (0, True))
        held = json.loads(self.copy_file().read_text(encoding="utf-8"))
        self.assertEqual([r["source"] for r in held["resources"]], ["assets/en.json"])
        self.assertEqual(held["locales"], ["de", "pt-BR"])

    def test_set_source_keeps_the_manifest(self):
        """Switching the English file drops the other English set only: package.nls.json stays listed."""
        _write(self.project / "package.json", {"name": "x", "engines": {"vscode": "^1.0.0"}})
        _write(self.project / "package.nls.json", {"t": "T"})
        _write(self.project / "package.nls.de.json", {"t": "T"})
        # The same texts as app_en.arb: two versions of one English file.
        _write(self.project / "assets" / "en.json", {"hello": "Hello"})
        # The manifest is listed first, as Add to Settings leaves it; then the English file is switched twice.
        self.assertEqual(self.change("add-resource", "package.nls.json")[0], 0)
        for picked in ("assets/en.json", "lib/l10n/app_en.arb"):
            with self.subTest(picked=picked):
                self.assertEqual(self.change("set-source", picked)[0], 0)
                held = json.loads(self.copy_file().read_text(encoding="utf-8"))
                self.assertEqual(sorted(r["source"] for r in held["resources"]), sorted([picked, "package.nls.json"]))
                self.assertEqual(len({r["name"] for r in held["resources"]}), 2)

    def test_set_source_judges_a_lone_english_file_by_its_texts(self):
        """A listed en.json with no translations is replaced only when it holds the same texts, not for its name."""
        _write(self.project / "assets" / "en.json", {"a": "A", "b": "B"})
        for keys, kept in (({"x": "X"}, True), ({"a": "A", "b": "B"}, False)):
            with self.subTest(kept=kept):
                _write(self.project / "other" / "en.json", keys)
                self.assertEqual(self.change("set-source", "other/en.json")[0], 0)
                self.assertEqual(self.change("set-source", "assets/en.json")[0], 0)
                held = json.loads(self.copy_file().read_text(encoding="utf-8"))
                self.assertEqual("other/en.json" in [r["source"] for r in held["resources"]], kept)

    def test_set_source_names_what_it_removed_and_can_be_undone(self):
        """A second English set never leaves the list silently: it is named, and the change has a backup run."""
        _write(self.project / "assets" / "en.json", {"a": "A"})
        _write(self.project / "assets" / "de.json", {"a": "A"})
        code, doc = self.change("set-source", "assets/en.json")
        self.assertEqual((code, doc["removed"]), (0, ["lib/l10n/app_en.arb"]))
        self.assertTrue(doc["backup_run"])

    def test_english_only_project_gets_its_first_language(self):
        """No translation files yet: adding a language builds the settings."""
        (self.l10n / "app_de.arb").unlink()
        (self.l10n / "app_pt_BR.arb").unlink()
        self.assertEqual(self.show()["detected"]["resources"][0]["locales"], [])
        code, doc = self.change("add-locale", "fr")
        self.assertEqual((code, doc["view"]["config"]["locales"]), (0, ["fr"]))


    def test_disk_only_language_added_without_touching_the_project(self):
        """Audit > Overview's Add to Project Languages: offered with no approval, so it must never write the project.

        The project has its own settings file listing German only, Portuguese (Brazil) is on disk and not
        listed (the "Not in project" row), and the project is not approved for changes. ``change`` adds the
        language to the tool's copy; every file of the project stays byte for byte the same. If this ever
        fails, Add has become a project write and the Overview row needs Allow Changes again
        (dashboard/js/screens/tabs/overview.js; overview.controller.test.ts pins the extension side).
        """
        _write(self.project / SETTINGS, {"schema": "project-config.v1", "locales": ["de"], "resources": [
            {"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
             "pattern": "lib/l10n/app_{file_tag}.arb"}]})
        self.assertEqual(self.show()["disagreements"], [{"kind": "on_disk_not_listed", "locale": "pt-BR"}])
        before = _snapshot(self.project)
        code, doc = self.change("add-locale", "pt-BR")
        self.assertEqual((code, doc["applied"], doc["refused"]), (0, True, []))
        self.assertEqual(doc["view"]["config"]["locales"], ["de", "pt-BR"])
        # The project file is behind the tool's copy now: only Save (with its own approval) writes it.
        self.assertTrue(doc["needs_save"])
        self.assertEqual(_snapshot(self.project), before)
        self.assertTrue(self.copy_file().is_file())
        self.assertFalse(registry.find(registry.load(self.hub), "my_app").migration_approved)

    def test_a_namesake_folder_does_not_share_the_copy(self):
        """Two folders with one name get two registry entries."""
        self.change("add-dnt", "One")
        other = Path(self._tmp.name) / "elsewhere" / "my app"
        _write(other / "lib/l10n/app_en.arb", {"a": "A"})
        _write(other / "lib/l10n/app_de.arb", {"a": "B"})
        code, doc, _err = self.cli("show", "--json", folder=other)
        self.assertEqual((code, doc["config"]["dnt_terms"]), (0, []))
        self.cli("change", "--op", "add-dnt", "--value", "Two", "--json", folder=other)
        self.assertEqual([p.name for p in registry.load(self.hub)], ["my_app", "my_app_2"])
        self.assertEqual(self.show()["config"]["dnt_terms"], ["One"])


class DefaultLanguagesTests(_Case):
    """UI plan 9.5: a new project's language list starts from the default languages (settings row B2).

    Why: B2 used to be read by nothing a run does. A project with nothing saved and no translation
    file but English must show the defaults as its starting list, a change must keep them with it,
    and a project with any list of its own must never be touched by them.
    """

    def setUp(self):
        """English only on disk, and the defaults German and Spanish."""
        super().setUp()
        (self.l10n / "app_de.arb").unlink()
        (self.l10n / "app_pt_BR.arb").unlink()
        from hub import settings as hub_settings  # noqa: PLC0415 - the shared settings writer

        result = hub_settings.apply_change({"scope": "shared", "path": "shared.languages",
                                            "value": ["de", "es"]}, self.hub)
        self.assertEqual(result.status, hub_settings.APPLIED, result.problems)

    def test_view_starts_from_the_defaults_and_writes_nothing(self):
        """Show proposes the defaults and says where they came from."""
        before = _snapshot(self.project)
        config = self.show()["config"]
        self.assertEqual((config["locales"], config["locales_from_defaults"]), (["de", "es"], True))
        self.assertEqual(_snapshot(self.project), before)
        self.assertFalse(self.copy_file().exists())

    def test_keep_and_change_keep_the_defaults(self):
        """use-default-languages keeps the list; a later add starts from it, not from nothing."""
        code, doc = self.change("use-default-languages", "")
        self.assertEqual((code, doc["applied"]), (0, True))
        self.assertEqual((doc["view"]["config"]["locales"], doc["view"]["config"]["locales_from_defaults"]),
                         (["de", "es"], False))
        self.assertTrue(self.copy_file().is_file())
        # Kept already: a second keep changes nothing and is not refused.
        code, doc = self.change("use-default-languages", "")
        self.assertEqual((code, doc["applied"]), (0, False))
        self.assertEqual(self.change("add-locale", "fr")[1]["view"]["config"]["locales"], ["de", "es", "fr"])

    def test_first_remove_keeps_the_other_defaults(self):
        """Removing one default on a new project saves the rest as the project's list."""
        code, doc = self.change("remove-locale", "es")
        self.assertEqual((code, doc["applied"], doc["view"]["config"]["locales"]), (0, True, ["de"]))

    def test_a_project_list_of_its_own_wins(self):
        """Languages found in the files are the project's list; the defaults are not added."""
        _write(self.l10n / "app_fr.arb", {"@@locale": "fr", "hello": "Bonjour"})
        config = self.show()["config"]
        self.assertEqual((config["locales"], config["locales_from_defaults"]), (["fr"], False))

    def test_no_defaults_keeps_an_empty_list(self):
        """With no default language the list stays empty and keeping it is refused."""
        from hub import settings as hub_settings  # noqa: PLC0415

        hub_settings.apply_change({"scope": "shared", "path": "shared.languages", "value": []}, self.hub)
        self.assertEqual(self.show()["config"]["locales_from_defaults"], False)
        code, doc = self.change("use-default-languages", "")
        self.assertEqual((code, doc["refused"][0]["reason_key"]), (1, "projconf.refused.invalid_value"))


class SaveTests(_Case):
    """``save`` is the one write into the project."""

    def test_refused_without_approval(self):
        """Preview says why and exits 0; apply refuses, exits 1 and writes nothing."""
        self.change("add-dnt", "Saropa")
        before = _snapshot(self.project)
        for mode, code in (("--preview", 0), ("--apply", 1)):
            with self.subTest(mode=mode):
                got, doc = self.save(mode)
                self.assertEqual((got, doc["written"]), (code, None))
                self.assertEqual(doc["refused"], _fixture("project-config-save.refused.json")["refused"])
                self.assertEqual(doc["diff"][0], {"field": "file", "before": [], "after": [SETTINGS]})
        self.assertEqual(_snapshot(self.project), before)
        self.assertTrue(self.copy_file().is_file())

    def test_approved_write_then_nothing_left(self):
        """The file is written, loads, the copy goes, and a second save has nothing to do."""
        self.approve()
        self.change("add-dnt", "Saropa")
        code, preview = self.save("--preview")
        self.assertEqual((code, preview["written"], preview["refused"]), (0, None, []))
        self.assertFalse((self.project / SETTINGS).exists())
        code, doc = self.save()
        self.assertEqual((code, doc["written"]), (0, SETTINGS))
        self.assertEqual(project_config.load(self.project, "my_app").dnt_terms, ("Saropa",))
        self.assertFalse(self.copy_file().exists())
        self.assertEqual(self.save(), (0, _fixture("project-config-save.empty.json")))

    def test_unmanaged_keys_survive(self):
        """Keys these commands do not edit stay as the project wrote them."""
        original = {"schema": "project-config.v1", "name": "my_app", "locales": ["de"], "register": "informal",
                    "identical_allowed": [{"key": "brand"}], "resources": [
                        {"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
                         "pattern": "lib/l10n/app_{file_tag}.arb"}]}
        _write(self.project / SETTINGS, original)
        self.approve()
        self.change("add-locale", "ar")
        code, doc = self.save()
        self.assertEqual((code, doc["diff"]), (0, [{"field": "locales", "before": ["de"], "after": ["de", "ar"]}]))
        self.assertEqual(self.settings(), {**original, "locales": ["de", "ar"]})

    def test_undoing_a_change_removes_the_copy(self):
        """A copy equal to the project's file is no unsaved change."""
        self.approve()
        self.change("add-dnt", "Saropa")
        self.save()
        self.change("add-dnt", "Extra")
        self.assertTrue(self.show()["saved"]["in_hub"])
        self.change("remove-dnt", "Extra")
        self.assertFalse(self.show()["saved"]["in_hub"])

    def test_protected_folder_is_never_written(self):
        """Approval does not open a protected folder."""
        self.approve()
        self.change("add-dnt", "Saropa")
        before = _snapshot(self.project)
        with mock.patch.dict(os.environ, {"SAROPA_TRANSLATE_PROTECTED": str(self.project)}):
            code, doc = self.save()
            self.assertFalse(self.show()["approved"])
        self.assertEqual((code, doc["written"], doc["refused"][0]["reason_key"]),
                         (1, None, "projconf.refused.protected"))
        self.assertEqual(_snapshot(self.project), before)

    def test_undo_puts_the_file_and_the_copy_back(self):
        """Plan 9.8: the save names its backup run; restore of it removes the new file and brings the copy back."""
        self.approve()
        self.change("add-dnt", "Saropa")
        copy_before = self.copy_file().read_bytes()
        code, doc = self.save()
        self.assertEqual((code, doc["written"]), (0, SETTINGS))
        self.assertTrue(doc["backup_run"].startswith("projconf-save-"))
        self.assertFalse(self.copy_file().exists())
        undo = ["--ui-locale", "en", "--settings-dir", str(self.hub), "restore", "my_app", "--run", doc["backup_run"],
                "--apply", "--json", "--backup-root", str(self.hub.parent / "backups")]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(undo)
        self.assertEqual(code, 0, err.getvalue())
        self.assertEqual(json.loads(out.getvalue())["refused_reason"], None)
        # The project has no settings file again, and the tool's copy holds the unsaved change as before.
        self.assertFalse((self.project / SETTINGS).exists())
        self.assertEqual(self.copy_file().read_bytes(), copy_before)
        self.assertTrue(self.show()["saved"]["in_hub"])

    def test_undo_refused_after_a_later_change(self):
        """A settings change after the save owns the files: Undo refuses and changes nothing."""
        self.approve()
        self.change("add-dnt", "Saropa")
        _code, doc = self.save()
        self.change("add-dnt", "Later")
        before = _snapshot(self.project)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "restore", "my_app", "--run",
                             doc["backup_run"], "--apply", "--json", "--backup-root", str(self.hub.parent / "backups")])
        self.assertEqual((code, json.loads(out.getvalue())["refused_reason"]), (1, "changed"))
        self.assertEqual(_snapshot(self.project), before)

    def test_no_backup_no_write(self):
        """Without a place for the backup the save writes nothing and says why."""
        self.approve()
        self.change("add-dnt", "Saropa")
        before = _snapshot(self.project)
        from hub.write.backup import BackupError  # noqa: PLC0415

        # A backup that cannot be made (a full or locked backup folder) stands in for every such cause.
        with mock.patch("hub.cli.projconf.file_undo.start", side_effect=BackupError("disk full")):
            code, doc = self.save()
        self.assertEqual((code, doc["written"], doc["refused"][0]["reason_key"]), (1, None, "projconf.refused.no_backup"))
        self.assertEqual(_snapshot(self.project), before)

    def test_remove_language_undo_brings_the_copy_back(self):
        """Plan 9.8: Remove Language names its backup run; its Undo puts the tool's copy back, unapproved too."""
        self.change("add-dnt", "Saropa")
        before = self.copy_file().read_bytes()
        code, doc = self.change("remove-locale", "de")
        self.assertEqual((code, doc["applied"]), (0, True))
        self.assertTrue(doc["backup_run"].startswith("projconf-change-"))
        self.assertNotIn("de", self.show()["config"]["locales"])
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "restore", "my_app", "--run",
                             doc["backup_run"], "--apply", "--json", "--backup-root", str(self.hub.parent / "backups")])
        # The project was never approved: the Undo writes only the tool's copy, so the write gate does not apply.
        self.assertEqual((code, json.loads(out.getvalue())["refused_reason"]), (0, None), err.getvalue())
        self.assertEqual(self.copy_file().read_bytes(), before)
        self.assertIn("de", self.show()["config"]["locales"])

    def test_nothing_to_write(self):
        """No change and no file but an empty folder: an empty document, exit 0."""
        empty = Path(self._tmp.name) / "empty"
        empty.mkdir()
        code, doc, _err = self.cli("save", "--apply", "--json", folder=empty)
        self.assertEqual((code, doc), (0, _fixture("project-config-save.empty.json")))
        self.assertEqual(list(empty.iterdir()), [])


class ChoiceTests(_Case):
    """Settings UI plan step 8: the project choices placed where they are used, kept in the tool's copy.

    Why: each op changes only the tool's copy (the project is never written by ``change``), refuses a value
    the screen could not have offered, and Save to Project writes the result into an approved project.
    """

    def test_language_name_tone_and_varieties(self):
        """A variety name and a tone per listed language; empty goes back to Not set."""
        before = _snapshot(self.project)
        self.assertEqual(self.change("add-locale", "pt")[0], 0)
        self.assertEqual(self.show()["config"]["varieties"]["pt"], ["Brazilian Portuguese", "European Portuguese"])
        code, doc = self.change("set-language-name", "pt=Brazilian Portuguese")
        self.assertEqual((code, doc["applied"]), (0, True))
        self.assertEqual(doc["view"]["config"]["language_names"], {"pt": "Brazilian Portuguese"})
        self.assertEqual(self.change("set-register", "de=formal")[0], 0)
        self.assertEqual(self.change("set-register", "pt=informal")[0], 0)
        self.assertEqual(self.show()["config"]["register"], {"de": "formal", "pt": "informal"})
        self.assertEqual(self.change("set-register", "pt=")[0], 0)
        self.assertEqual(self.change("set-register", "de=")[0], 0)
        self.assertEqual(self.show()["config"]["register"], {})
        self.assertEqual(self.change("set-language-name", "pt=")[0], 0)
        self.assertEqual(self.show()["config"]["language_names"], {})
        self.assertEqual(_snapshot(self.project), before)

    def test_values_a_screen_never_offers_are_refused(self):
        """Unlisted language, unknown tone, a name with a line break, a JSON value that is not an entry."""
        # A tone in the project's own words is taken now; one with a line break or over the limit is not.
        for op, value in (("set-language-name", "ja=Japanese"), ("set-register", "de=ca\nsual"),
                          ("set-register", "de=" + "x" * 601), ("fill-register", "everything"),
                          ("set-register", "de"), ("set-language-name", "de=Ger\nman"),
                          ("english-variants", "explode"), ("add-parity-exception", '{"key": "a"}'),
                          ("add-parity-exception", '{"key": "a", "reason": "r", "scope": "x"}'),
                          ("add-identical-allowed", "[1]"), ("add-glossary", '{"term": ""}')):
            with self.subTest(op=op, value=value):
                code, doc = self.change(op, value)
                self.assertEqual((code, doc["applied"]), (1, False))
                self.assertEqual(doc["refused"][0]["reason_key"], "projconf.refused.invalid_value")
        self.assertFalse(self.copy_file().exists())

    def test_hand_written_tone_rules_are_kept(self):
        """A general tone stays the first rule; a per-language pick is added after it and removed again."""
        _write(self.project / SETTINGS, {"schema": "project-config.v1", "name": "my_app", "locales": ["de"],
                                         "register": "informal", "resources": [
                                             {"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
                                              "pattern": "lib/l10n/app_{file_tag}.arb"}]})
        self.approve()
        self.change("set-register", "de=formal")
        config = self.show()["config"]
        self.assertEqual((config["register_all"], config["register"]), ("informal", {"de": "formal"}))
        self.change("set-register", "de=")
        self.assertEqual(self.show()["config"]["register_all"], "informal")
        self.assertEqual(self.save()[0], 0)
        self.assertEqual(self.settings()["register"], "informal")

    def test_project_wide_tone_with_language_exceptions(self):
        """UI plan 9.4: one tone for the project, per-language picks as exceptions, and the run reads both."""
        self.assertEqual(self.change("set-register", "de=informal")[0], 0)
        code, doc = self.change("set-register-all", "formal")
        self.assertEqual((code, doc["applied"]), (0, True))
        config = doc["view"]["config"]
        self.assertEqual((config["register_all"], config["register"]), ("formal", {"de": "informal"}))
        # The run's prompt reads the tone per text: German keeps its exception, the rest takes the project's.
        loaded = project_config.parse(json.loads(self.copy_file().read_text(encoding="utf-8")), "my_app")
        self.assertEqual((loaded.register_for("app", "hello", "de"), loaded.register_for("app", "hello", "pt-BR")),
                         ("informal", "formal"))
        # A second project-wide tone replaces the first instead of adding a hidden one.
        self.change("set-register-all", "informal")
        self.assertEqual(self.show()["config"]["register_all"], "informal")
        # Not set removes only the project tone; the exception stays.
        self.change("set-register-all", "")
        config = self.show()["config"]
        self.assertEqual((config["register_all"], config["register"]), (None, {"de": "informal"}))
        # A tone no screen offers is refused.
        self.assertEqual(self.change("set-register-all", "casual")[1]["refused"][0]["reason_key"],
                         "projconf.refused.invalid_value")

    def _tone_project(self, register) -> None:
        """Settings like the owner's tablet app: hand-written tones for some languages, none for others."""
        _write(self.project / SETTINGS, {"schema": "project-config.v1", "name": "my_app",
                                         "locales": ["de", "es", "fr", "ar", "he", "es-MX"],
                                         "register": register, "resources": [
                                             {"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
                                              "pattern": "lib/l10n/app_{file_tag}.arb"}]})

    def test_every_language_shows_its_tone_in_force(self):
        """Hand-written text is shown as written; a region inherits its base; languages with none are counted."""
        self._tone_project([{"value": "informal, du, never Sie", "locales": ["de"]},
                            {"value": "informal (tú), never usted", "locales": ["es"]},
                            {"value": "by audience: tu for children, vous for parents", "locales": ["fr"]},
                            {"value": "formal", "key": "legal_*"}])
        config = self.show()["config"]
        tones = config["register_languages"]
        self.assertEqual((tones["de"]["value"], tones["de"]["source"], tones["de"]["own"]),
                         ("informal, du, never Sie", "own", "informal, du, never Sie"))
        # Fix: es-MX got no tone because the es rule matched only its exact tag; it now inherits it.
        self.assertEqual((tones["es-MX"]["value"], tones["es-MX"]["source"], tones["es-MX"]["from"]),
                         ("informal (tú), never usted", "base", "es"))
        self.assertEqual((tones["ar"]["source"], tones["ar"]["default"], tones["he"]["default"]), ("none", "formal", "informal"))
        # The key-scoped rule touches every language and is counted, never called the language's tone.
        self.assertEqual(tones["fr"]["some_texts"], 1)
        self.assertEqual(config["register_missing"], {"ar": "formal", "he": "informal"})
        # Every one-language rule (hand-written text too) is listed, so no screen shows it as Not set.
        self.assertEqual(config["register"]["fr"], "by audience: tu for children, vous for parents")

    def test_fill_missing_tones_keeps_every_existing_rule(self):
        """One change gives languages with none their default; hand-written rules and inheritance stay."""
        rules = [{"value": "informal (tú), never usted", "locales": ["es"]},
                 {"value": "formal", "key": "legal_*"}]
        self._tone_project(rules)
        self.approve()
        code, doc = self.change("fill-register", "missing")
        self.assertEqual((code, doc["applied"]), (0, True))
        config = doc["view"]["config"]
        self.assertEqual(config["register_missing"], {})
        self.assertEqual({tag: row["source"] for tag, row in config["register_languages"].items()},
                         {"de": "own", "es": "own", "fr": "own", "ar": "own", "he": "own", "es-MX": "base"})
        # Nothing left to fill: the second click changes nothing.
        self.assertEqual(self.change("fill-register", "missing")[1]["applied"], False)
        self.assertEqual(self.save()[0], 0)
        written = self.settings()["register"]
        # The existing rules come first and unchanged; the fills follow as one-language rules.
        self.assertEqual(written[:2], rules)
        self.assertEqual(written[2:], [{"value": "formal", "locales": ["de"]}, {"value": "formal", "locales": ["fr"]},
                                       {"value": "formal", "locales": ["ar"]}, {"value": "informal", "locales": ["he"]}])

    def test_own_words_and_region_override(self):
        """A tone in own words is stored as written; a region's own tone wins over its base's."""
        self._tone_project([{"value": "informal (tú), never usted", "locales": ["es"]}])
        self.assertEqual(self.change("set-register", "es-MX=formal (usted)")[0], 0)
        loaded = project_config.parse(json.loads(self.copy_file().read_text(encoding="utf-8")), "my_app")
        self.assertEqual((loaded.register_for("app", "hi", "es"), loaded.register_for("app", "hi", "es-MX")),
                         ("informal (tú), never usted", "formal (usted)"))
        row = self.show()["config"]["register_languages"]["es-MX"]
        # Without its own tone the region would take the base's again: the screen names that choice.
        self.assertEqual((row["source"], row["unset"], row["unset_from"]), ("own", "base", "es"))
        self.change("set-register", "es-MX=")
        self.assertEqual(self.show()["config"]["register_languages"]["es-MX"]["source"], "base")

    def test_many_us_spelling_entries_in_one_call(self):
        """A list (lines, commas, or standard input) is added in one call, deduplicated, with counts."""
        # Comma form: one line, duplicates inside the paste and an entry already listed.
        self.change("english-variants", "add-keep:brand_*")
        code, doc = self.change("english-variants", "add-keep-many:brand_*, a_*, a_* ,b_*")
        self.assertEqual((code, doc["counts"]), (0, {"added": 2, "already": 2, "skipped": 0}))
        self.assertEqual(doc["view"]["config"]["english_variants"]["keep_us_keys"], ["brand_*", "a_*", "b_*"])
        # Line form keeps a phrase that holds a comma whole; a too-long line is skipped and counted.
        text = "Labor Day, observed\nMemorial Day\n\n" + "x" * 500
        code, doc = self.change("english-variants", "add-phrase-many:" + text)
        self.assertEqual(doc["counts"], {"added": 2, "already": 0, "skipped": 1})
        self.assertEqual(doc["view"]["config"]["english_variants"]["protected_phrases"],
                         ["Labor Day, observed", "Memorial Day"])
        # Standard input: thousands of entries in one process; the document does not echo them back.
        many = "\n".join(f"key_{i}_*" for i in range(3000))
        with mock.patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(many.encode("utf-8")))):
            code, doc, _err = self.cli("change", "--op", "english-variants", "--value", "add-keep-many:-", "--json")
        self.assertEqual((code, doc["counts"]["added"], doc["value"]), (0, 3000, "add-keep-many:-"))
        self.assertEqual(len(doc["view"]["config"]["english_variants"]["keep_us_keys"]), 3003)

    def test_differences_english_variants_and_glossary_save_into_the_project(self):
        """Allowed differences are dated by the tool; the save writes every choice into the approved project."""
        self.approve()
        code, doc = self.change("add-parity-exception", '{"key": "hello", "reason": "a link is dropped on purpose"}')
        self.assertEqual((code, doc["applied"]), (0, True))
        self.assertEqual(self.change("add-parity-exception", '{"key": "hello", "reason": "again"}')[1]["applied"], False)
        self.change("add-identical-allowed", '{"key": "brand", "locales": ["de"]}')
        self.change("english-variants", "add-keep:brand_*")
        self.change("english-variants", "add-phrase:Labor Day")
        self.change("english-variants", "disable")
        self.change("add-glossary", '{"term": "Saropa", "translations": {"de": "Saropa"}}')
        self.change("add-glossary", '{"term": "Saropa", "translations": {"pt-BR": "Saropa"}, "note": "brand"}')
        code, preview = self.save("--preview")
        fields = {row["field"] for row in preview["diff"]}
        self.assertTrue({"parity_exceptions", "identical_allowed", "english_variants", "glossary"} <= fields, fields)
        self.assertEqual(self.save()[0], 0)
        written = self.settings()
        self.assertEqual(written["parity_exceptions"][0]["key"], "hello")
        self.assertRegex(written["parity_exceptions"][0]["approved_on"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertEqual(written["identical_allowed"], [{"key": "brand", "locales": ["de"]}])
        self.assertEqual(written["english_variants"],
                         {"keep_us_keys": ["brand_*"], "protected_phrases": ["Labor Day"], "enabled": False})
        self.assertEqual(written["glossary"], [{"term": "Saropa", "translations": {"de": "Saropa", "pt-BR": "Saropa"},
                                                "note": "brand"}])
        loaded = project_config.load(self.project, "my_app")
        self.assertTrue(loaded.parity_exception("app", "hello", "de"))
        self.assertFalse(loaded.english_variants.enabled)



class AppContextTests(_Case):
    """``set-app-description`` / ``set-app-audience`` and the suggestion ``show`` sends."""

    def test_suggestion_then_set_and_clear(self):
        """A suggestion from pubspec until a description is set; one-line text; empty clears the key."""
        (self.project / "pubspec.yaml").write_text("name: my_app\ndescription: A notes app.\n", encoding="utf-8")
        context = self.show()["config"]["context"]
        self.assertEqual((context["description"], context["suggestion"]),
                         ("", {"text": "A notes app.", "source": "pubspec.yaml"}))
        # A pasted line break becomes a space: the text is one line of every request.
        code, doc = self.change("set-app-description", "A notes app\nfor students.")
        self.assertEqual((code, doc["applied"]), (0, True))
        context = doc["view"]["config"]["context"]
        self.assertEqual((context["description"], context["suggestion"]), ("A notes app for students.", None))
        self.change("set-app-audience", "Students")
        loaded = project_config.parse(json.loads(self.copy_file().read_text(encoding="utf-8")), "my_app")
        self.assertEqual((loaded.app_description, loaded.app_audience), ("A notes app for students.", "Students"))
        # Too long is refused, and nothing changes.
        code, doc = self.change("set-app-audience", "x" * 201)
        self.assertEqual(doc["refused"][0]["reason_key"], "projconf.refused.invalid_value")
        # Both cleared: no empty block is kept.
        self.change("set-app-description", "")
        self.change("set-app-audience", "")
        self.assertNotIn("context", json.loads(self.copy_file().read_text(encoding="utf-8")))

    def test_save_writes_and_removes_the_block(self):
        """Save to Project writes the description; clearing it later removes the key from the file."""
        self.approve()
        self.change("set-app-description", "A notes app.")
        code, preview = self.save("--preview")
        self.assertIn("context", {row["field"] for row in preview["diff"]})
        self.assertEqual(self.save()[0], 0)
        self.assertEqual(self.settings()["context"], {"description": "A notes app."})
        self.assertEqual(project_config.load(self.project, "my_app").app_description, "A notes app.")
        self.change("set-app-description", "")
        _code, preview = self.save("--preview")
        self.assertIn("context", {row["field"] for row in preview["diff"]})
        self.assertEqual(self.save()[0], 0)
        self.assertNotIn("context", self.settings())

    def test_copy_without_the_files_tones_is_no_unsaved_change(self):
        """A copy made before the project's file gained its tones holds no change: no diff, tones still shown.

        Bug (owner report): the copy lacked the tones, so the save preview listed them as removed and the
        screen offered "1 change is not saved yet" with nothing changed.
        """
        self.approve()
        original = {"schema": "project-config.v1", "name": "my_app", "locales": ["de"],
                    "register": [{"value": "informal", "locales": ["de"]}],
                    "resources": [{"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
                                   "pattern": "lib/l10n/app_{file_tag}.arb"}]}
        _write(self.project / SETTINGS, original)
        stale = {k: v for k, v in original.items() if k != "register"}
        _write(self.copy_file(), stale)
        self.assertEqual(self.save("--preview")[1]["diff"], [])
        self.assertEqual(self.show()["config"]["register"], {"de": "informal"})

    def test_removing_the_last_tone_is_still_a_change(self):
        """A removal the person made is kept as such and saved: the tones leave the file."""
        self.approve()
        self.change("set-register", "de=formal")
        self.assertEqual(self.save()[0], 0)
        self.assertIn("register", self.settings())
        code, doc = self.change("set-register", "de=")
        self.assertEqual((code, doc["refused"]), (0, []))
        self.assertIn("register", {row["field"] for row in self.save("--preview")[1]["diff"]})
        self.assertEqual(self.save()[0], 0)
        self.assertNotIn("register", self.settings())


if __name__ == "__main__":
    unittest.main()
