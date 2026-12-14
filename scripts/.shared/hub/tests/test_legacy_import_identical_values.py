"""``legacy_import --kind identical_values``: the old allowed-identical texts become ``identical_allowed_values``."""
from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
sys.path.insert(0, str(_hub_env.fixture_dir("legacy_import")))
import unittest  # noqa: E402

import legacy_source as ls  # noqa: E402

from hub import cli, project_config  # noqa: E402
from hub.imports import identical_values  # noqa: E402
from hub.project_config import schema  # noqa: E402


class IdenticalValuesImportTests(ls.LegacyCase):
    """The fixture lists 12 entries: 5 new universal, 1 repeat, 1 not text, 4 for languages, 1 bad tag."""

    def test_source_path_is_the_contacts_path(self):
        """The importer reads the file where contacts keeps it."""
        self.assertEqual(identical_values.SOURCE, ls.FILES["identical"])

    def test_preview_counts_and_writes_nothing(self):
        """Nine to add, one repeat, two left out with reasons; no settings copy, no change in the project."""
        project_before = self.project_state()
        code, doc, row = self.only("preview", "identical_values")
        self.assertEqual(code, 0)
        self.assertEqual(row["entries"], 12)
        self.assertEqual(row["counts"], {"add": 9, "already": 1, "skipped": 2, "unreadable": 0})
        self.assertEqual({g["reason"] for g in row["groups"]},
                         {"duplicate_in_source", "value_not_text", "locale_tag_invalid"})
        self.assertIsNone(self.settings_copy())
        self.assertEqual(self.project_state(), project_before)
        self.assertEqual(doc["runs"], [])
        for item in row["items"]:
            if item["status"] == "skipped":
                self.assertTrue(item["what"] and item["why"] and item["do"], item)

    def test_apply_writes_the_value_lists_into_the_settings_copy_only(self):
        """Texts are trimmed and kept by scope; the project's own file is not touched; Undo is offered."""
        project_before = self.project_state()
        code, doc, row = self.only("apply", "identical_values")
        self.assertEqual(code, 0)
        self.assertTrue(row["applied"] and row["written"] == 9 and row["run_id"])
        self.assertEqual(doc["runs"][0]["run_id"], row["run_id"])
        # The project has its own settings file, so the change waits for Save to Project.
        self.assertTrue(row["needs_save"])
        self.assertEqual(self.settings_copy()["identical_allowed_values"], {
            "universal": ["(DiceBear)", "+12h", "BCC", "BRICS", "Padded"],
            "by_locale": {"ar": ["JSON"], "de": ["Adverb", "Alias", "Matcher v{version}"]}})
        self.assertEqual(self.project_state(), project_before)

    def test_second_apply_adds_nothing_and_keeps_the_copy(self):
        """Idempotent: no new write, no new run, the same bytes."""
        self.only("apply", "identical_values")
        copy = (self.hub / "project_configs" / f"{self.name}.json")
        first = copy.read_bytes()
        code, _doc, row = self.only("apply", "identical_values")
        self.assertEqual(code, 0)
        self.assertEqual(row["counts"], {"add": 0, "already": 10, "skipped": 2, "unreadable": 0})
        self.assertIsNone(row["run_id"])
        self.assertEqual(copy.read_bytes(), first)

    def test_save_to_project_carries_the_texts_and_the_checks_honor_them(self):
        """After Save to Project the project's settings hold the field and ``identical_ok`` answers by text."""
        self.only("apply", "identical_values")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["--settings-dir", str(self.hub), "--ui-locale", "en", "projconf", str(self.project.root),
                             "save", "--apply", "--json", "--backup-root", str(self.backups)])
        self.assertEqual(code, 0, out.getvalue())
        config = project_config.load(self.project.root, self.name)
        # Universal text: allowed in any language, whatever the key.
        self.assertTrue(config.identical_ok("bundle", "anyKey", "fr", "BCC"))
        self.assertTrue(config.identical_ok("bundle", "anyKey", "de", " BCC "))
        # A text listed for one language is allowed there only.
        self.assertTrue(config.identical_ok("bundle", "anyKey", "de", "Adverb"))
        self.assertFalse(config.identical_ok("bundle", "anyKey", "fr", "Adverb"))
        self.assertFalse(config.identical_ok("bundle", "anyKey", "de", "Unlisted"))
        # Callers without the English text keep the key-only answer.
        self.assertFalse(config.identical_ok("bundle", "anyKey", "de"))

    def test_undo_puts_the_old_settings_back(self):
        """``restore --run`` removes the copy the import made."""
        _code, _doc, row = self.only("apply", "identical_values")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["--settings-dir", str(self.hub), "--ui-locale", "en", "restore", self.name,
                             "--run", row["run_id"], "--apply", "--json", "--backup-root", str(self.backups)])
        self.assertEqual(code, 0, out.getvalue())
        self.assertIsNone(self.settings_copy())

    def test_missing_and_damaged_files_are_reported(self):
        """Missing: plain words, exit 0. Not JSON: unreadable with its fix, exit 1 on apply."""
        (Path(self.old) / ls.FILES["identical"]).unlink()
        self.before = ls.snapshot(self.old)
        code, _doc, row = self.only("apply", "identical_values")
        self.assertEqual((code, row["state"]), (0, "missing"))
        ls.put(self.old, ls.FILES["identical"], "[1, 2")
        self.before = ls.snapshot(self.old)
        code, _doc, row = self.only("apply", "identical_values")
        self.assertEqual((code, row["state"], row["files"][0]["reason"]), (1, "unreadable", "file_not_json"))
        self.assertIsNone(self.settings_copy())

    def test_flat_values_shape_is_read_as_universal(self):
        """The older ``{"values": [...]}`` shape still imports, as the old tool read it."""
        ls.put(self.old, ls.FILES["identical"], json.dumps({"values": ["OK", "GPS"]}))
        self.before = ls.snapshot(self.old)
        _code, _doc, row = self.only("apply", "identical_values")
        self.assertEqual(row["counts"]["add"], 2)
        self.assertEqual(self.settings_copy()["identical_allowed_values"], {"universal": ["OK", "GPS"]})


class IdenticalValuesSettingTests(unittest.TestCase):
    """The ``identical_allowed_values`` setting itself: validated, strict about typos."""

    @staticmethod
    def parse(extra: dict):
        """A minimal valid config with *extra* keys."""
        base = {"schema": schema.SCHEMA, "name": "p", "locales": ["de"],
                "resources": [{"name": "r", "adapter": "vscode_l10n_bundle", "source": "l10n/bundle.l10n.json",
                               "pattern": "l10n/bundle.l10n.{file_tag}.json"}]}
        return schema.parse({**base, **extra}, "p")

    def test_valid_setting_is_read(self):
        """Universal and per-language lists load."""
        config = self.parse({"identical_allowed_values": {"universal": ["A"], "by_locale": {"de": ["B"]}}})
        self.assertTrue(config.identical_values.allows("de", "B"))
        self.assertTrue(config.identical_values.allows("DE", "A"))
        self.assertFalse(config.identical_values.allows("de", ""))

    def test_typos_and_bad_shapes_are_refused(self):
        """An unknown field, a non-text entry or a bad tag refuses the whole config with a named problem."""
        for bad in ({"universals": []}, {"universal": [1]}, {"by_locale": {"x y": []}}, {"by_locale": {"de": "B"}}):
            with self.assertRaises(schema.ConfigError, msg=bad):
                self.parse({"identical_allowed_values": bad})
        with self.assertRaises(schema.ConfigError):
            self.parse({"identical_allowed_values": []})


if __name__ == "__main__":
    unittest.main()
