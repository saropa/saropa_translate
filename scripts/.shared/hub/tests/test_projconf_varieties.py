"""``projconf`` regional variety ops (WS27 task 11; Design 6, 6b, 7, 8, 10).

A temporary Flutter project with bare Portuguese and European Portuguese
ARB files. The rules pinned here: every variety op changes only the tool's
copy until Save to Project; ``set-variety-base`` and
``set-variety-written-in`` are refused without Allow Changes and write the
``outdate_variety`` level rows when they take effect, never touching a text;
``show`` sends the per-language and per-resource variety settings.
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
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub import cli  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.memory.levels import LevelStore  # noqa: E402
from hub.settings import paths, register  # noqa: E402

SETTINGS = ".saropa-translate/config.yaml"
RESOURCE = {"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb", "pattern": "lib/l10n/app_{file_tag}.arb",
            "file_tags": {"pt-PT": "pt_PT"}}


def _write(path: Path, data: object) -> None:
    """A JSON file, parents created."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


class VarietyOpsTests(unittest.TestCase):
    """The variety ops on a project with pt and pt-PT."""

    def setUp(self):
        """Bare pt holds two Brazilian texts; pt-PT is empty."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_projconf_var_")
        base = Path(self._tmp.name).resolve()
        self.hub = base / "hub"
        self.project = base / "app"
        self.l10n = self.project / "lib" / "l10n"
        _write(self.l10n / "app_en.arb", {"@@locale": "en", "a": "Open the file", "b": "Open"})
        _write(self.l10n / "app_pt.arb", {"@@locale": "pt", "a": "Abra o arquivo", "b": "Abrir"})
        _write(self.l10n / "app_pt_PT.arb", {"@@locale": "pt_PT"})

    def tearDown(self):
        """Remove the folders."""
        self._tmp.cleanup()

    def settings_file(self, varieties: dict | None = None, **extra) -> dict:
        """Write the project's own settings file with *varieties*; returns what was written."""
        data = {"schema": "project-config.v1", "name": "my_app", "locales": ["pt", "pt-PT"],
                "resources": [dict(RESOURCE)], **extra}
        # No block at all is today's (inactive) state.
        if varieties is not None:
            data["varieties"] = varieties
        _write(self.project / SETTINGS, data)
        return data

    def cli(self, *argv: str) -> tuple[int, dict | None]:
        """``(exit code, document)`` of one projconf command line."""
        out, err = io.StringIO(), io.StringIO()
        # A save or an undoable change keeps its backup in the temp folder (plan 9.8), never under the real
        # LOCALAPPDATA.
        if argv[:1] in (("save",), ("change",)) and "--json" in argv and "--backup-root" not in argv:
            argv = (*argv, "--backup-root", str(self.hub.parent / "backups"))
        line = ["--ui-locale", "en", "--settings-dir", str(self.hub), "projconf", str(self.project), *argv]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(line)
        return code, json.loads(out.getvalue()) if out.getvalue() else None

    def change(self, op: str, value: str) -> tuple[int, dict]:
        """One change."""
        return self.cli("change", "--op", op, "--value", value, "--json")

    def approve(self) -> None:
        """Register the folder and record the owner's approval (Allow Changes)."""
        result = register.add(self.hub, self.project, "my_app", hub_config=True)
        register.set_approval(self.hub, result.name, True)

    def copy(self) -> dict:
        """The tool's copy of the settings."""
        return json.loads(paths.hub_config_file(self.hub, "my_app").read_text(encoding="utf-8"))

    def level(self, key: str) -> str:
        """The level of *key* in the bare pt file."""
        return LevelStore.for_project(self.project).level(StringId("lib/l10n/app_pt.arb", key, "pt"), "translated")

    def test_every_op_changes_the_copy_only(self):
        """Each op lands in the tool's copy; the project's file and texts are untouched until save."""
        self.settings_file({"pt": {"base": "pt-BR"}})
        self.approve()
        before = (self.project / SETTINGS).read_bytes()
        for op, value in (("set-variety-adapt", "pt=on"), ("set-variety-enabled", "pt=off"),
                          ("set-variety-enabled", "pt=on"), ("set-variety-fallback", "app=base"),
                          ("add-keep-base", "pt=brand*"), ("add-variety-phrase", "pt=Saropa Contacts"),
                          ("add-keep-base-many", "pt=a*, b*"), ("remove-keep-base", "pt=a*"),
                          ("add-variety-phrase-many", "pt=X\nY"), ("remove-variety-phrase", "pt=X"),
                          ("set-variety-written-in", "pt=pt-BR"), ("set-variety-written-in", "pt=")):
            code, doc = self.change(op, value)
            self.assertEqual((code, doc["refused"]), (0, []), (op, value))
        block = self.copy()["varieties"]["pt"]
        self.assertEqual((block["adapt"], block["enabled"], block["keep_base_keys"], block["protected_phrases"]),
                         (True, True, ["brand*", "b*"], ["Saropa Contacts", "Y"]))
        self.assertNotIn("written_in", block)
        self.assertEqual(self.copy()["resources"][0]["variety_fallback"], "base")
        self.assertEqual((self.project / SETTINGS).read_bytes(), before)

    def test_invalid_values_refused(self):
        """English, unknown languages, a base in another script, an unknown resource or word: refused."""
        self.settings_file({"pt": {"base": "pt-BR"}})
        self.approve()
        for op, value in (("set-variety-base", "en=en-GB"), ("set-variety-base", "xx=xx-YY"),
                          ("set-variety-base", "zh=zh-TW"), ("set-variety-base", "pt=pt-AO"),
                          ("set-variety-adapt", "pt=maybe"), ("set-variety-fallback", "nope=base"),
                          ("set-variety-fallback", "app=none"), ("add-keep-base", "pt")):
            code, doc = self.change(op, value)
            self.assertEqual((code, [r["reason_key"] for r in doc["refused"]]),
                             (1, ["projconf.refused.invalid_value"]), (op, value))

    def test_switch_ops_need_allow_changes(self):
        """set-variety-base and set-variety-written-in are refused on a project that does not allow changes."""
        self.settings_file({"pt": {"base": "pt-BR"}})
        for op, value in (("set-variety-base", "pt=pt-PT"), ("set-variety-written-in", "pt=pt-PT")):
            code, doc = self.change(op, value)
            self.assertEqual((code, [r["reason_key"] for r in doc["refused"]]),
                             (1, ["projconf.refused.not_approved"]), op)
        self.assertEqual((self.level("a"), self.level("b")), ("translated", "translated"))

    def test_base_switch_outdates_bare_texts_on_save(self):
        """The switch takes effect with the save, which marks the bare texts outdated (text unchanged)."""
        self.settings_file({"pt": {"base": "pt-BR"}})
        self.approve()
        code, doc = self.change("set-variety-base", "pt=pt-PT")
        self.assertEqual(code, 0)
        self.assertNotIn("outdated", doc)
        self.assertEqual(self.level("a"), "translated")
        bare = (self.l10n / "app_pt.arb").read_bytes()
        code, doc = self.cli("save", "--apply", "--json")
        self.assertEqual((code, doc["outdated"]), (0, 2))
        self.assertEqual((self.level("a"), self.level("b")), ("outdated", "outdated"))
        rec = LevelStore.for_project(self.project).history(StringId("lib/l10n/app_pt.arb", "a", "pt"))[-1]
        self.assertEqual((rec["action"], rec["variety_before"], rec["variety_after"]),
                         ("outdate_variety", "pt-BR", "pt-PT"))
        self.assertEqual((self.l10n / "app_pt.arb").read_bytes(), bare)
        # A first explicit base (the language was inactive) is not a switch: nothing outdated.
        self.assertEqual(self.cli("save", "--apply", "--json")[1].get("outdated"), None)

    def test_undo_of_a_save_that_outdated_texts(self):
        """Plan 9.8: Undo of the save puts the settings and the level history back, so the texts are current again."""
        self.settings_file({"pt": {"base": "pt-BR"}})
        self.approve()
        self.change("set-variety-base", "pt=pt-PT")
        code, doc = self.cli("save", "--apply", "--json")
        self.assertEqual((code, doc["outdated"]), (0, 2))
        code, result = self.cli_restore(doc["backup_run"])
        self.assertEqual((code, result["refused_reason"]), (0, None))
        self.assertEqual((self.level("a"), self.level("b")), ("translated", "translated"))

    def cli_restore(self, run: str) -> tuple[int, dict | None]:
        """``restore`` of one save run, with the backup folder the saves of this class use."""
        out, err = io.StringIO(), io.StringIO()
        line = ["--ui-locale", "en", "--settings-dir", str(self.hub), "restore", "my_app", "--run", run, "--apply", "--json",
                "--backup-root", str(self.hub.parent / "backups")]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(line)
        return code, json.loads(out.getvalue()) if out.getvalue() else None

    def test_first_base_is_not_a_switch(self):
        """Setting a base where none was set changes no level (written-in detection covers old texts)."""
        self.settings_file()
        self.approve()
        self.change("set-variety-base", "pt=pt-BR")
        code, doc = self.cli("save", "--apply", "--json")
        self.assertEqual((code, doc.get("outdated")), (0, None))
        self.assertEqual(self.level("a"), "translated")

    def test_written_in_other_variety_outdates_unstamped(self):
        """written_in naming another variety than the base marks the unstamped bare texts outdated."""
        self.settings_file({"pt": {"base": "pt-BR"}})
        self.approve()
        self.change("set-variety-written-in", "pt=pt-PT")
        code, doc = self.cli("save", "--apply", "--json")
        self.assertEqual((code, doc["outdated"]), (0, 2))
        self.assertEqual(self.level("b"), "outdated")

    def test_copy_in_force_writes_rows_with_the_change(self):
        """No settings file of its own: the copy is in force, so the change itself writes the rows."""
        self.approve()
        paths.hub_config_file(self.hub, "my_app").parent.mkdir(parents=True, exist_ok=True)
        _write(paths.hub_config_file(self.hub, "my_app"),
               {"schema": "project-config.v1", "name": "my_app", "locales": ["pt", "pt-PT"],
                "resources": [dict(RESOURCE)], "varieties": {"pt": {"base": "pt-BR"}}})
        code, doc = self.change("set-variety-base", "pt=pt-PT")
        self.assertEqual((code, doc["outdated"]), (0, 2))
        self.assertEqual(self.level("a"), "outdated")

    def test_language_name_moves_into_written_in(self):
        """A bare-tag name naming one variety becomes written_in and leaves; a hand-written name stays."""
        self.settings_file(language_names={"pt": "European Portuguese"})
        self.approve()
        self.change("set-variety-base", "pt=pt-BR")
        copy = self.copy()
        self.assertEqual((copy["varieties"]["pt"], copy["language_names"]),
                         ({"base": "pt-BR", "written_in": "pt-PT"}, {}))
        self.settings_file(language_names={"pt": "Portuguese for kiosks"})
        paths.hub_config_file(self.hub, "my_app").unlink()
        self.change("set-variety-base", "pt=pt-BR")
        self.assertEqual(self.copy()["language_names"], {"pt": "Portuguese for kiosks"})

    def stamp(self, key: str, value: str, variety: str) -> None:
        """Record that bare pt *key* was written as *value* for *variety* (as commit_value stamps it)."""
        from hub.memory import provenance as prov  # noqa: PLC0415

        provenance = prov.Provenance(tier="local_model", engine="qwen", model="m", model_digest=None,
                                     prompt_version="p", validator_version="v", actor="engine")
        prov.record(self.project, StringId("lib/l10n/app_pt.arb", key, "pt"), provenance, value, None, "run-1",
                    stamps=prov.stamps_of(variety=variety))

    def test_enabled_needs_allow_changes(self):
        """Task 12: set-variety-enabled is refused without Allow Changes, like the base and written-in ops."""
        self.settings_file({"pt": {"base": "pt-BR"}})
        code, doc = self.change("set-variety-enabled", "pt=off")
        self.assertEqual((code, [r["reason_key"] for r in doc["refused"]]), (1, ["projconf.refused.not_approved"]))

    def test_base_switched_while_off_outdates_on_reenable(self):
        """Fix (task 12): a base switched while the language was off marks the old-base texts when turned on."""
        self.settings_file({"pt": {"base": "pt-BR", "enabled": False}})
        self.approve()
        # Both texts were written while pt-BR was the active base.
        self.stamp("a", "Abra o arquivo", "pt-BR")
        self.stamp("b", "Abrir", "pt-BR")
        self.change("set-variety-base", "pt=pt-PT")
        code, doc = self.cli("save", "--apply", "--json")
        # Off: the switch alone writes nothing.
        self.assertEqual((code, doc.get("outdated")), (0, None))
        self.assertEqual(self.level("a"), "translated")
        self.change("set-variety-enabled", "pt=on")
        code, doc = self.cli("save", "--apply", "--json")
        self.assertEqual((code, doc["outdated"]), (0, 2))
        rec = LevelStore.for_project(self.project).history(StringId("lib/l10n/app_pt.arb", "a", "pt"))[-1]
        self.assertEqual((rec["variety_before"], rec["variety_after"]), ("pt-BR", "pt-PT"))

    def test_reenable_without_switch_marks_nothing(self):
        """Turning a language back on with the same base leaves texts stamped with that base alone."""
        self.settings_file({"pt": {"base": "pt-BR", "enabled": False}})
        self.approve()
        self.stamp("a", "Abra o arquivo", "pt-BR")
        self.change("set-variety-enabled", "pt=on")
        code, doc = self.cli("save", "--apply", "--json")
        self.assertEqual((code, doc.get("outdated")), (0, None))
        self.assertEqual(self.level("a"), "translated")

    def test_convert_single_name(self):
        """Convert (Design 10): one old name becomes the base and written_in; the name goes."""
        self.settings_file(language_names={"pt": "European Portuguese"})
        self.approve()
        view = self.cli("show", "--json")[1]["config"]["variety_settings"]["pt"]["name"]
        self.assertEqual((view["kind"], view["convert"]),
                         ("single", {"base": "pt-PT", "written_in": "pt-PT", "add_locales": []}))
        code, doc = self.change("convert-language-name", "pt")
        self.assertEqual((code, doc["refused"]), (0, []))
        copy = self.copy()
        self.assertEqual((copy["varieties"]["pt"], copy["language_names"]),
                         ({"base": "pt-PT", "written_in": "pt-PT"}, {}))

    def test_convert_joined_name_adds_tags(self):
        """A joined name: the first variety is the base, the others are added; written_in is left to detection."""
        _write(self.l10n / "app_fr.arb", {"@@locale": "fr", "a": "Ouvrir le fichier", "b": "Ouvrir"})
        self.settings_file(language_names={"fr": "European French and Canadian French"},
                           locales=["pt", "pt-PT", "fr"])
        self.approve()
        code, doc = self.change("convert-language-name", "fr")
        self.assertEqual((code, doc["refused"]), (0, []))
        copy = self.copy()
        self.assertEqual(copy["varieties"]["fr"], {"base": "fr-FR"})
        self.assertIn("fr-CA", copy["locales"])
        self.assertEqual(copy["language_names"], {})

    def test_convert_traditional_chinese_keeps_default_base(self):
        """'Traditional Chinese' on zh: zh-CN stays the base, zh-TW is added, written_in zh-TW (Design 10)."""
        _write(self.l10n / "app_zh.arb", {"@@locale": "zh", "a": "打開檔案", "b": "打開"})
        self.settings_file(language_names={"zh": "Traditional Chinese"}, locales=["pt", "pt-PT", "zh"])
        self.approve()
        code, doc = self.change("convert-language-name", "zh")
        self.assertEqual((code, doc["refused"]), (0, []))
        copy = self.copy()
        self.assertEqual(copy["varieties"]["zh"], {"base": "zh-CN", "written_in": "zh-TW"})
        self.assertIn("zh-TW", copy["locales"])

    def test_convert_refused_for_custom_name_and_without_allow(self):
        """A hand-written name is not converted (Remove Name is its fix); Convert needs Allow Changes."""
        self.settings_file(language_names={"pt": "Portuguese for kiosks"})
        code, doc = self.change("convert-language-name", "pt")
        self.assertEqual([r["reason_key"] for r in doc["refused"]], ["projconf.refused.not_approved"])
        self.approve()
        view = self.cli("show", "--json")[1]["config"]["variety_settings"]["pt"]["name"]
        self.assertEqual((view["kind"], view["convert"]), ("custom", None))
        code, doc = self.change("convert-language-name", "pt")
        self.assertEqual([r["reason_key"] for r in doc["refused"]], ["projconf.refused.invalid_value"])

    def test_offered_names_come_from_varieties_json(self):
        """Task 12: the old picker's names live in varieties.json; projconf reads them from there."""
        from hub.cli import projconf  # noqa: PLC0415
        from hub.variants import varieties  # noqa: PLC0415

        self.assertEqual(projconf.VARIETIES["pt"], varieties.language("pt").offered_names)
        self.assertEqual(varieties.language("en").offered_names, ())

    def test_show_sends_variety_settings(self):
        """show: per language base, choices, tags, detection; per resource fallback and default."""
        self.settings_file({"pt": {"base": "pt-BR", "adapt": True}})
        code, doc = self.cli("show", "--json")
        self.assertEqual(code, 0)
        pt = doc["config"]["variety_settings"]["pt"]
        self.assertEqual((pt["base"], pt["explicit"], pt["default"], pt["active"], pt["adapt"], pt["listed"]),
                         ("pt-BR", True, "pt-BR", True, True, ["pt", "pt-PT"]))
        self.assertIn("pt-PT", pt["choices"])
        self.assertEqual((pt["written_in"]["result"], pt["written_in"]["value"]), ("match", "pt-BR"))
        self.assertEqual(doc["config"]["variety_fallback"], [{"resource": "app", "value": None, "default": "full"}])


if __name__ == "__main__":
    unittest.main()
