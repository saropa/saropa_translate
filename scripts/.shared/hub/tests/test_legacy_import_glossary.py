"""``legacy_import --kind glossary``: the old concept terms become glossary entries of the project."""
from __future__ import annotations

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

from hub.imports import glossary  # noqa: E402
from hub.settings import fields  # noqa: E402

NOTE = "professional emergency personnel - police, fire and ambulance crews - collectively"


class GlossaryImportTests(ls.LegacyCase):
    """The fixture: one real concept (five good terms and one bad tag) and one concept with no phrase."""

    def edit_project_settings(self, **extra) -> None:
        """Add keys to the target's own settings file."""
        path = Path(self.project.root) / ".saropa" / "translate" / "config.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data.update(extra)
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_source_path_is_the_contacts_path(self):
        """The importer reads the file where contacts keeps it."""
        self.assertEqual(glossary.SOURCE, ls.FILES["glossary"])

    def test_preview_counts_and_reasons(self):
        """One entry to add (five terms), two entries left out with reasons; nothing written."""
        _code, _doc, row = self.only("preview", "glossary")
        self.assertEqual(row["entries"], 2)
        self.assertEqual(row["counts"], {"add": 1, "already": 0, "skipped": 2, "unreadable": 0})
        self.assertEqual({g["reason"] for g in row["groups"]}, {"term_invalid", "concept_no_phrase"})
        added = next(i for i in row["items"] if i["status"] == "add")
        self.assertEqual((added["label"], added["detail"]), ("first responder", "5"))
        for item in row["items"]:
            if item["status"] == "skipped":
                self.assertTrue(item["what"] and item["why"] and item["do"], item)
        self.assertIsNone(self.settings_copy())

    def test_apply_writes_an_entry_the_settings_accept(self):
        """The phrase is the term, every language term a translation, the concept the note."""
        code, _doc, row = self.only("apply", "glossary")
        self.assertEqual(code, 0)
        self.assertEqual(row["written"], 1)
        entries = self.settings_copy()["glossary"]
        self.assertEqual(entries, [{"term": "first responder", "note": NOTE, "translations": {
            "ar": "المستجيبون الأوائل", "de": "Rettungskräfte", "fr": "Premiers intervenants", "ja": "初動対応者",
            "zh": "应急救援人员"}}])
        # The one definition of a glossary entry accepts it.
        self.assertEqual(fields._glossary(entries, "glossary"), [])

    def test_projects_own_terms_win_and_only_new_languages_are_added(self):
        """A language the glossary already has a different term for is kept; the others are added."""
        self.edit_project_settings(glossary=[{"term": "first responder", "translations": {"de": "Ersthelfer"}}])
        _code, _doc, row = self.only("apply", "glossary")
        self.assertEqual(row["counts"]["add"], 1)
        entry = self.settings_copy()["glossary"][0]
        self.assertEqual(entry["translations"]["de"], "Ersthelfer")
        self.assertEqual(sorted(entry["translations"]), ["ar", "de", "fr", "ja", "zh"])
        self.assertEqual(entry["note"], NOTE)

    def test_only_conflicting_terms_are_reported_with_the_fix(self):
        """When every language already has the project's own different term, nothing changes and it is said."""
        own = {"ar": "x", "de": "y", "fr": "z", "ja": "w", "zh": "v"}
        self.edit_project_settings(glossary=[{"term": "first responder", "translations": own}])
        _code, _doc, row = self.only("apply", "glossary")
        self.assertEqual(row["counts"]["add"], 0)
        group = next(g for g in row["groups"] if g["reason"] == "glossary_differs")
        self.assertTrue(group["what"] and group["why"] and group["do"])
        self.assertIsNone(self.settings_copy())

    def test_second_apply_adds_nothing(self):
        """Idempotent: the entry is already there."""
        self.only("apply", "glossary")
        copy = self.hub / "project_configs" / f"{self.name}.json"
        first = copy.read_bytes()
        _code, _doc, row = self.only("apply", "glossary")
        self.assertEqual((row["counts"]["add"], row["counts"]["already"]), (0, 1))
        self.assertIsNone(row["run_id"])
        self.assertEqual(copy.read_bytes(), first)

    def test_a_concept_with_several_phrases_makes_one_entry_per_phrase(self):
        """Each ``match`` phrase is a term of its own, with the same translations."""
        data = {"concepts": [{"id": "x", "match": ["first aid", "first-aid"], "concept": "help",
                              "terms": {"de": "Erste Hilfe"}}]}
        ls.put(self.old, ls.FILES["glossary"], json.dumps(data))
        self.before = ls.snapshot(self.old)
        _code, _doc, row = self.only("apply", "glossary")
        self.assertEqual(row["counts"]["add"], 2)
        self.assertEqual([e["term"] for e in self.settings_copy()["glossary"]], ["first aid", "first-aid"])

    def test_missing_and_damaged_files(self):
        """Missing: exit 0 in plain words. A file with no concepts list: unreadable with its fix."""
        (Path(self.old) / ls.FILES["glossary"]).unlink()
        self.before = ls.snapshot(self.old)
        code, _doc, row = self.only("apply", "glossary")
        self.assertEqual((code, row["state"]), (0, "missing"))
        ls.put(self.old, ls.FILES["glossary"], json.dumps({"_readme": []}))
        self.before = ls.snapshot(self.old)
        code, _doc, row = self.only("apply", "glossary")
        self.assertEqual((code, row["files"][0]["reason"]), (1, "concepts_not_list"))


if __name__ == "__main__":
    unittest.main()
