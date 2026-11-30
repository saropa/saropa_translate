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
SETTINGS = ".saropa-translate/config.yaml"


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

    def test_detected_view_writes_nothing(self):
        """Nothing saved: the view is what is on disk, and neither folder changes."""
        before = _snapshot(self.project)
        doc = self.show()
        self.assertEqual(sorted(doc), sorted(_fixture("project-config.ok.json")))
        self.assertEqual(doc["saved"], {"exists": False, "file": None, "in_hub": False})
        self.assertEqual(doc["config"], {"locales": ["de", "pt-BR"], "dnt_terms": [], "english_only": []})
        self.assertEqual(doc["detected"]["resources"][0],
                         {"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
                          "pattern": "lib/l10n/app_{file_tag}.arb", "locales": ["de", "pt-BR"]})
        self.assertEqual(doc["names"], {"de": "German", "pt-BR": "Portuguese (Brazil)"})
        self.assertEqual((doc["detected"]["candidates"], doc["disagreements"], doc["approved"]), ([], [], False))
        self.assertEqual(_snapshot(self.project), before)
        self.assertFalse(self.hub.exists())

    def test_available_matches_the_fixture(self):
        """The pick list is the one the screens were built against."""
        self.assertEqual(self.show()["available"], _fixture("project-config.ok.json")["available"])
        self.assertEqual(len(LANGUAGE_NAMES), 27)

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

    def test_english_only_project_gets_its_first_language(self):
        """No translation files yet: adding a language builds the settings."""
        (self.l10n / "app_de.arb").unlink()
        (self.l10n / "app_pt_BR.arb").unlink()
        self.assertEqual(self.show()["detected"]["resources"][0]["locales"], [])
        code, doc = self.change("add-locale", "fr")
        self.assertEqual((code, doc["view"]["config"]["locales"]), (0, ["fr"]))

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

    def test_nothing_to_write(self):
        """No change and no file but an empty folder: an empty document, exit 0."""
        empty = Path(self._tmp.name) / "empty"
        empty.mkdir()
        code, doc, _err = self.cli("save", "--apply", "--json", folder=empty)
        self.assertEqual((code, doc), (0, _fixture("project-config-save.empty.json")))
        self.assertEqual(list(empty.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
