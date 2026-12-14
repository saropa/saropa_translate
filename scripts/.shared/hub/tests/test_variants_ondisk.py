"""Regional English found on disk but missing from the settings (``hub.variants.ondisk``).

Synthetic projects in a temp folder with invented folder and file names, so the
detection is shown to depend on nothing but what is on disk and in the settings.
No model, no network, no engine.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.project_config import schema  # noqa: E402
from hub.variants import ondisk  # noqa: E402


def _touch(root: Path, rel: str) -> None:
    """Write a minimal catalog file at *rel* (the content is not read by detection)."""
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"hello": "Hello"}), encoding="utf-8")


def _config(resources: list[dict], locales: list[str], **extra) -> schema.ProjectConfig:
    """A validated config for the given resources and languages."""
    data = {"schema": "project-config.v1", "name": "synthetic", "locales": locales, "resources": resources, **extra}
    return schema.parse(data, "synthetic")


class OnDiskTests(unittest.TestCase):
    """What ``found_regional`` reports in each state."""

    def setUp(self):
        """A temp project folder with one configured set and one extra set."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        # The configured set: a source, a German file and a regional file.
        for tag in ("en", "de", "en_GB"):
            _touch(self.root, f"one/words_{tag}.arb")
        self.resource = {"name": "one", "adapter": "arb", "source": "one/words_en.arb",
                         "pattern": "one/words_{file_tag}.arb"}

    def test_covered_set_reports_locale_not_in_settings(self):
        """A set the settings read, with a regional file not in locales: covered, adding the language is enough."""
        config = _config([self.resource], ["de"])
        found = ondisk.found_regional(self.root, config)
        self.assertEqual([(f.locale, f.folder, f.covered) for f in found], [("en-GB", "one", True)])

    def test_uncovered_folder_reported_as_not_covered(self):
        """A folder no resource reads: found, not covered, whatever the folder or file prefix is called."""
        for tag in ("en", "en_AU", "en_CA"):
            _touch(self.root, f"elsewhere/deep/msgs_{tag}.arb")
        config = _config([self.resource], ["de", "en-GB"])
        found = ondisk.found_regional(self.root, config)
        self.assertEqual({(f.locale, f.folder, f.covered) for f in found},
                         {("en-AU", "elsewhere/deep", False), ("en-CA", "elsewhere/deep", False)})

    def test_folder_without_english_source_is_found_by_file_name_shape(self):
        """Regional files in a folder with no English file are found by the configured pattern's name shape."""
        for tag in ("en_NZ", "en_IE", "de"):
            _touch(self.root, f"lonely/words_{tag}.arb")
        config = _config([self.resource], ["de", "en-GB"])
        found = ondisk.found_regional(self.root, config)
        self.assertEqual({(f.locale, f.folder, f.covered) for f in found},
                         {("en-NZ", "lonely", False), ("en-IE", "lonely", False)})

    def test_file_name_shape_of_another_resource_does_not_make_a_folder_covered(self):
        """A file matching resource A's name shape inside resource B's folder is not covered by A or B."""
        other = {"name": "two", "adapter": "arb", "source": "two/other_en.arb", "pattern": "two/other_{file_tag}.arb"}
        _touch(self.root, "two/other_en.arb")
        _touch(self.root, "two/words_en_AU.arb")
        config = _config([self.resource, other], ["de", "en-GB"])
        found = ondisk.found_regional(self.root, config)
        self.assertEqual([(f.locale, f.folder, f.covered) for f in found], [("en-AU", "two", False)])

    def test_configured_locale_is_not_reported(self):
        """A regional locale already in the settings is not a finding (case and separator folded)."""
        config = _config([self.resource], ["de", "en-gb"])
        self.assertEqual(ondisk.found_regional(self.root, config), ())

    def test_nothing_on_disk_reports_nothing(self):
        """No regional file anywhere: empty, so the card keeps its plain Not set up."""
        (self.root / "one" / "words_en_GB.arb").unlink()
        config = _config([self.resource], ["de"])
        self.assertEqual(ondisk.found_regional(self.root, config), ())

    def test_non_rule_locale_is_ignored(self):
        """A language the spelling rules do not make (German) is not regional English."""
        config = _config([self.resource], ["de"])
        self.assertEqual([f.locale for f in ondisk.found_regional(self.root, config)], ["en-GB"])

    def test_regional_english_switched_off_reports_nothing(self):
        """With english_variants disabled the rules make no locale, so no finding is offered."""
        config = _config([self.resource], ["de"], english_variants={"enabled": False})
        self.assertEqual(ondisk.found_regional(self.root, config), ())

    def test_same_locale_in_two_uncovered_folders_is_reported_for_each(self):
        """One regional language in two unread folders is two findings, so each folder can be set up."""
        for folder in ("alpha/msgs", "beta/msgs"):
            _touch(self.root, f"{folder}/words_en_AU.arb")
        config = _config([self.resource], ["de", "en-GB"])
        found = ondisk.found_regional(self.root, config)
        self.assertEqual(sorted((f.locale, f.folder, f.covered) for f in found),
                         [("en-AU", "alpha/msgs", False), ("en-AU", "beta/msgs", False)])

    def test_configured_locale_in_a_second_unread_folder_is_still_reported(self):
        """A language already in the settings is a finding in a folder no resource reads, not in the read folder."""
        _touch(self.root, "second/words_en_GB.arb")
        config = _config([self.resource], ["de", "en-GB"])
        found = ondisk.found_regional(self.root, config)
        self.assertEqual([(f.locale, f.folder, f.covered) for f in found], [("en-GB", "second", False)])

    def test_set_up_of_the_second_folder_does_not_duplicate_the_language(self):
        """folder_set offers the configured tag for the second folder; the settings list stays free of duplicates."""
        _touch(self.root, "second/words_en_GB.arb")
        config = _config([self.resource], ["de", "en-GB"])
        spec = ondisk.folder_set(self.root, config, "second")
        self.assertEqual((spec.folder, spec.locales), ("second", ("en-GB",)))

    def test_folder_set_borrows_the_shape_and_english_file_of_the_matching_resource(self):
        """A folder with only regional files becomes a set with the resource's adapter, English file and name shape."""
        for tag in ("en_NZ", "en_IE"):
            _touch(self.root, f"lonely/words_{tag}.arb")
        config = _config([self.resource], ["de", "en-GB"])
        spec = ondisk.folder_set(self.root, config, "lonely")
        self.assertEqual((spec.adapter, spec.source, spec.pattern, spec.folder),
                         ("arb", "one/words_en.arb", "lonely/words_{file_tag}.arb", "lonely"))
        self.assertEqual(set(spec.locales), {"en-NZ", "en-IE"})
        self.assertEqual(spec.file_tags["en-NZ"], "en_NZ")

    def test_folder_set_uses_a_detected_set_with_its_own_english_file(self):
        """A folder holding its own English file keeps that file and its detected pattern."""
        for tag in ("en", "en_AU"):
            _touch(self.root, f"deep/msgs_{tag}.arb")
        config = _config([self.resource], ["de", "en-GB"])
        spec = ondisk.folder_set(self.root, config, "deep")
        self.assertEqual((spec.source, spec.pattern), ("deep/msgs_en.arb", "deep/msgs_{file_tag}.arb"))

    def test_folder_set_refuses_covered_unknown_and_root_escape_folders(self):
        """Only a folder reported as found and uncovered gives a set."""
        config = _config([self.resource], ["de"])
        for folder in ("one", "nowhere", "../x"):
            self.assertIsNone(ondisk.folder_set(self.root, config, folder), folder)


if __name__ == "__main__":
    unittest.main()
